"""Domain services: schedule generation, compliance maths, stock and safety checks."""
import re
from datetime import date, datetime, time, timedelta

from flask_login import current_user

from extensions import db
from models import (
    ROLE_CAREGIVER,
    AdministrationLog,
    AppSetting,
    AuditLog,
    Inventory,
    Medicine,
    Notification,
    Prescription,
    Resident,
    Schedule,
    User,
)

# Medicines that warrant a vitals check before administration.
VITALS_REQUIRED_MEDS = {
    "insulin glargine",
    "furosemide",
    "metformin",
    "amlodipine",
    "digoxin",
    "warfarin",
}

SHIFTS = {
    "morning": {"label": "Morning", "short": "Morning", "start": 5, "end": 12, "icon": "fa-sun"},
    "afternoon": {
        "label": "Afternoon",
        "short": "Afternoon",
        "start": 12,
        "end": 17,
        "icon": "fa-cloud-sun",
    },
    "evening": {
        "label": "Evening",
        "short": "Evening",
        "start": 17,
        "end": 21,
        "icon": "fa-cloud-moon",
    },
    "night": {"label": "Night", "short": "Night", "start": 21, "end": 5, "icon": "fa-moon"},
}

ALLERGY_FAMILIES = {
    "penicillin": [
        "penicillin",
        "amoxicillin",
        "ampicillin",
        "augmentin",
        "amoxil",
        "cloxacillin",
        "piperacillin",
    ],
    "sulfa": [
        "sulfa",
        "sulfamethoxazole",
        "cotrimoxazole",
        "co-trimoxazole",
        "bactrim",
        "sulfadiazine",
    ],
    "nsaid": ["ibuprofen", "diclofenac", "naproxen", "ketorolac", "mefenamic"],
    "aspirin": ["aspirin", "ecosprin", "disprin", "acetylsalicylic"],
    "cephalosporin": ["cephalexin", "cefixime", "ceftriaxone", "cefuroxime", "cefazolin"],
    "codeine": ["codeine", "tramadol", "morphine"],
    "statin": ["atorvastatin", "simvastatin", "rosuvastatin", "statin"],
    "iodine": ["iodine", "contrast", "povidone"],
    "latex": ["latex"],
}


# --------------------------------------------------------------------------- #
# Formatting / timing helpers
# --------------------------------------------------------------------------- #
def parse_hhmm(value):
    """Convert 'HH:MM' (or 'H:MM') into a ``time`` object; returns None when invalid."""
    if isinstance(value, time):
        return value
    if not value:
        return None
    try:
        hours, minutes = str(value).strip().split(":")[:2]
        return time(int(hours), int(minutes))
    except (ValueError, TypeError):
        return None


def time_label(value):
    if not value:
        return "—"
    return value.strftime("%I:%M %p").lstrip("0")


def normalize_timings(values):
    """Clean a list of raw form values into unique, sorted 'HH:MM' strings."""
    cleaned = set()
    for raw in values:
        parsed = parse_hhmm(raw)
        if parsed:
            cleaned.add(f"{parsed.hour:02d}:{parsed.minute:02d}")
    return sorted(cleaned)


def get_setting(key, default=None):
    """Read a configurable operational setting, falling back to the given default."""
    row = db.session.get(AppSetting, key)
    return row.value if row else default


def set_setting(key, value):
    row = db.session.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value=str(value))
        db.session.add(row)
    else:
        row.value = str(value)
    return row


def escalation_minutes():
    """Minutes an emergency alert may stay unacknowledged before escalation (1-60)."""
    from flask import current_app

    raw = get_setting("emergency_escalation_minutes")
    if raw is None:
        raw = current_app.config.get("EMERGENCY_ESCALATION_MINUTES", 3)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = 3
    return max(1, min(value, 60))


def current_shift(now=None):
    """Return the shift key that covers the current hour."""
    hour = (now or datetime.now()).hour
    for key, spec in SHIFTS.items():
        start, end = spec["start"], spec["end"]
        if start < end and start <= hour < end:
            return key
        if start > end and (hour >= start or hour < end):
            return key
    return "morning"


def shift_label(key):
    return SHIFTS.get(key, {}).get("label", key.title())


def in_shift(value, shift_key):
    """Whether a ``time`` object falls inside a named shift (night wraps midnight)."""
    spec = SHIFTS.get(shift_key)
    if not spec:
        return True
    hour = value.hour
    if spec["start"] < spec["end"]:
        return spec["start"] <= hour < spec["end"]
    return hour >= spec["start"] or hour < spec["end"]


# --------------------------------------------------------------------------- #
# Audit trail
# --------------------------------------------------------------------------- #
def backfill_caregiver_codes():
    """Give caregiver accounts that predate caregiver IDs a stable, unique CG-#### code."""
    used = {
        row.caregiver_code
        for row in User.query.filter(User.caregiver_code.isnot(None)).all()
        if row.caregiver_code
    }
    number = 1
    changed = False
    for caregiver in User.query.filter_by(role=ROLE_CAREGIVER).order_by(User.id.asc()).all():
        if caregiver.caregiver_code:
            continue
        while f"CG-{number:04d}" in used:
            number += 1
        caregiver.caregiver_code = f"CG-{number:04d}"
        used.add(caregiver.caregiver_code)
        number += 1
        changed = True
    if changed:
        db.session.commit()


def log_audit(action, details="", user=None, commit=True):
    actor = user
    if actor is None:
        try:
            actor = current_user if getattr(current_user, "is_authenticated", False) else None
        except Exception:  # outside request/app context
            actor = None
    entry = AuditLog(user_id=getattr(actor, "id", None), action=action, details=details)
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry


# --------------------------------------------------------------------------- #
# Prescription -> schedule engine
# --------------------------------------------------------------------------- #
def generate_schedules_for_prescription(prescription, start=None, horizon_days=30):
    """Materialise schedule rows for the prescription's active date range.

    Existing dose slots are preserved (their status is never overwritten), so the
    engine is safe to run repeatedly - e.g. after a prescription edit.
    """
    if prescription.status != "active":
        return 0

    timings = prescription.effective_timings
    if not timings:  # PRN orders have no fixed slots
        return 0

    first_day = max(start or date.today(), prescription.start_date)
    last_day = min(prescription.end_date, date.today() + timedelta(days=horizon_days))
    if last_day < first_day:
        return 0

    medicine = prescription.medicine
    requires_vitals = medicine is not None and (
        medicine.name.lower() in VITALS_REQUIRED_MEDS or medicine.form == "injection"
    )

    existing = {
        (row.scheduled_date, row.scheduled_time)
        for row in Schedule.query.filter(Schedule.prescription_id == prescription.id).all()
    }

    created = 0
    day = first_day
    while day <= last_day:
        for hhmm in timings:
            slot = parse_hhmm(hhmm)
            if slot is None or (day, slot) in existing:
                continue
            db.session.add(
                Schedule(
                    prescription_id=prescription.id,
                    resident_id=prescription.resident_id,
                    medicine_id=prescription.medicine_id,
                    scheduled_date=day,
                    scheduled_time=slot,
                    status="scheduled",
                    requires_vitals=requires_vitals,
                )
            )
            existing.add((day, slot))
            created += 1
        day += timedelta(days=1)

    if created:
        db.session.flush()
    return created


def sync_prescription_schedules(prescription):
    """Rebuild untouched future doses after a prescription change.

    Completed history (given / missed / delayed) is never deleted. Only future or
    today's still-scheduled slots are regenerated so edited timings take effect.
    """
    Schedule.query.filter(
        Schedule.prescription_id == prescription.id,
        Schedule.scheduled_date >= date.today(),
        Schedule.status == "scheduled",
    ).delete(synchronize_session=False)
    db.session.flush()
    return generate_schedules_for_prescription(prescription, start=date.today())


def purge_schedules_for_prescription(prescription_id):
    Schedule.query.filter(
        Schedule.prescription_id == prescription_id,
        Schedule.scheduled_date >= date.today(),
        Schedule.status == "scheduled",
    ).delete(synchronize_session=False)


# --------------------------------------------------------------------------- #
# Inventory
# --------------------------------------------------------------------------- #
def deduct_inventory(medicine_id, amount):
    """Consume stock first-expiry-first-out. Returns the quantity actually deducted."""
    if amount is None or amount <= 0:
        return 0.0
    remaining = float(amount)
    batches = (
        Inventory.query.filter(Inventory.medicine_id == medicine_id, Inventory.current_quantity > 0)
        .order_by(Inventory.expiry_date.asc())
        .all()
    )
    deducted = 0.0
    for batch in batches:
        if remaining <= 0:
            break
        take = min(batch.current_quantity, remaining)
        batch.current_quantity = round(batch.current_quantity - take, 3)
        deducted += take
        remaining -= take
    return round(deducted, 3)


def low_stock_batches():
    return (
        Inventory.query.filter(Inventory.current_quantity <= Inventory.min_threshold)
        .order_by(Inventory.current_quantity.asc())
        .all()
    )


def expiring_batches(days=30):
    today = date.today()
    return (
        Inventory.query.filter(
            Inventory.expiry_date >= today,
            Inventory.expiry_date <= today + timedelta(days=days),
        )
        .order_by(Inventory.expiry_date.asc())
        .all()
    )


def expired_batches():
    return (
        Inventory.query.filter(Inventory.expiry_date < date.today())
        .order_by(Inventory.expiry_date.asc())
        .all()
    )


def low_stock_count():
    return len(low_stock_batches())


# --------------------------------------------------------------------------- #
# Allergy safety
# --------------------------------------------------------------------------- #
def _allergy_terms(resident):
    return [term.lower().strip() for term in (resident.allergy_list if resident else [])]


def allergy_conflicts(resident, medicine):
    """Return human readable conflict descriptions between resident allergies and a medicine."""
    if resident is None or medicine is None:
        return []
    terms = _allergy_terms(resident)
    if not terms:
        return []

    names = {n.lower() for n in (medicine.name, medicine.generic_name) if n}
    hits = []
    for term in terms:
        family = next((key for key in ALLERGY_FAMILIES if key in term or term in key), None)
        candidates = set(ALLERGY_FAMILIES.get(family, [])) | {term}
        for name in names:
            if any(candidate in name or name in candidate for candidate in candidates if candidate):
                hits.append(f"{medicine.name} conflicts with recorded allergy '{term}'")
                break
    # de-duplicate while preserving order
    seen, unique = set(), []
    for hit in hits:
        if hit not in seen:
            seen.add(hit)
            unique.append(hit)
    return unique


# --------------------------------------------------------------------------- #
# Compliance analytics
# --------------------------------------------------------------------------- #
def _schedule_scope(start_date, end_date, resident_id=None, caregiver_id=None):
    query = Schedule.query.filter(
        Schedule.scheduled_date >= start_date, Schedule.scheduled_date <= end_date
    )
    if resident_id:
        query = query.filter(Schedule.resident_id == resident_id)
    if caregiver_id:
        query = query.join(Resident, Schedule.resident_id == Resident.id).filter(
            Resident.assigned_caregiver_id == caregiver_id
        )
    return query


def compliance_snapshot(start_date, end_date, resident_id=None, caregiver_id=None, now=None):
    """Count dose outcomes in a range. Only doses whose time has passed count as due."""
    now = now or datetime.now()
    given = missed = delayed = pending = overdue = 0
    for sched in _schedule_scope(start_date, end_date, resident_id, caregiver_id).all():
        if sched.status == "given":
            given += 1
        elif sched.status == "missed":
            missed += 1
        elif sched.status == "delayed":
            delayed += 1
        elif sched.scheduled_datetime <= now:
            overdue += 1
        else:
            pending += 1

    due = given + missed + overdue
    rate = round(given * 100.0 / due, 1) if due else 0.0
    return {
        "given": given,
        "missed": missed,
        "delayed": delayed,
        "pending": pending,
        "overdue": overdue,
        "due": due,
        "total": given + missed + delayed + pending + overdue,
        "rate": rate,
        "start_date": start_date,
        "end_date": end_date,
    }


def daily_trend(days=7, resident_id=None):
    today = date.today()
    trend = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        snapshot = compliance_snapshot(day, day, resident_id=resident_id)
        trend.append(
            {
                "date": day,
                "label": day.strftime("%a %d"),
                "short_label": day.strftime("%a"),
                "rate": snapshot["rate"],
                "given": snapshot["given"],
                "missed": snapshot["missed"],
                "due": snapshot["due"],
            }
        )
    return trend


def overdue_schedules(resident_id=None, lookback_days=2):
    start = date.today() - timedelta(days=lookback_days)
    query = Schedule.query.filter(
        Schedule.status == "scheduled",
        Schedule.scheduled_date >= start,
        Schedule.scheduled_date <= date.today(),
    )
    if resident_id:
        query = query.filter(Schedule.resident_id == resident_id)
    items = [s for s in query.all() if s.is_overdue]
    items.sort(key=lambda s: s.scheduled_datetime)
    return items


def handover_items(hours=12, now=None):
    """Doses from the last N hours that need attention in shift handover."""
    now = now or datetime.now()
    window_start = now - timedelta(hours=hours)
    start_day = window_start.date()
    query = Schedule.query.filter(
        Schedule.scheduled_date >= start_day, Schedule.scheduled_date <= now.date()
    )
    unresolved, resolved = [], []
    for sched in query.all():
        moment = sched.scheduled_datetime
        if moment > now or moment < window_start:
            continue
        if sched.status == "missed" or sched.is_overdue or sched.status == "delayed":
            unresolved.append(sched)
        elif sched.status == "given":
            resolved.append(sched)
    unresolved.sort(key=lambda s: s.scheduled_datetime)
    resolved.sort(key=lambda s: s.scheduled_datetime, reverse=True)
    return {
        "unresolved": unresolved,
        "resolved": resolved,
        "hours": hours,
        "window_start": window_start,
        "now": now,
    }


def find_resident(raw_query):
    """Resolve a resident from a QR payload, resident code, room number or name."""
    if not raw_query:
        return None
    needle = str(raw_query).strip()
    if not needle:
        return None
    upper = needle.upper()
    resident = Resident.query.filter(db.func.upper(Resident.resident_code) == upper).first()
    if resident:
        return resident
    if needle.isdigit():
        resident = Resident.query.get(int(needle))
        if resident:
            return resident
    return (
        Resident.query.filter(Resident.is_active.is_(True))
        .filter(
            db.or_(
                db.func.upper(Resident.room_number) == upper,
                Resident.full_name.ilike(f"%{needle}%"),
            )
        )
        .order_by(Resident.full_name.asc())
        .first()
    )


def record_administration(
    schedule,
    status,
    user,
    *,
    delay_reason=None,
    vitals=None,
    remarks=None,
    administered_at=None,
    deduct_stock=True,
):
    """Persist the outcome of a dose and all of its side effects."""
    occurred_at = administered_at or datetime.now()
    schedule.status = status

    log = schedule.administration_log or AdministrationLog(schedule_id=schedule.id)
    log.administered_by_id = getattr(user, "id", None)
    log.status = status
    log.administered_at = occurred_at
    log.delay_reason = delay_reason
    log.vitals_recorded = vitals or None
    log.caregiver_remarks = remarks
    db.session.add(log)

    deducted = 0.0
    if status == "given" and deduct_stock:
        deducted = deduct_inventory(schedule.medicine_id, schedule.prescription.dose_amount)

    resident = schedule.resident
    medicine = schedule.medicine
    detail = (
        f"{resident.full_name} ({resident.resident_code}) - {medicine.name} "
        f"{schedule.prescription.dosage} at {time_label(schedule.scheduled_time)} on "
        f"{schedule.scheduled_date.strftime('%d %b %Y')} marked {status}"
    )
    if delay_reason:
        detail += f"; reason: {delay_reason}"
    log_audit(f"DOSE_{status.upper()}", detail, user=user, commit=False)

    if status == "missed":
        db.session.add(
            Notification(
                kind="missed_dose",
                title="Missed dose",
                message=(
                    f"{resident.full_name} (Room {resident.room_number}) missed "
                    f"{medicine.name} {schedule.prescription.dosage} due at "
                    f"{time_label(schedule.scheduled_time)} on "
                    f"{schedule.scheduled_date.strftime('%d %b %Y')}."
                ),
                priority="high",
                resident_id=resident.id,
                related_id=schedule.id,
                link_url=(
                    f"/caregiver/doses?date={schedule.scheduled_date.isoformat()}"
                    f"&resident_id={resident.id}"
                ),
            )
        )

    db.session.commit()
    return log, deducted


def seed_guard():
    """Small helper used by templates to know whether demo data exists."""
    return Resident.query.count() > 0
