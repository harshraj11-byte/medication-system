"""Caregiver workspace: shift board, dose administration, QR scanning."""
import re
from datetime import date, datetime, timedelta

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from decorators import caregiver_required
from extensions import db
from models import Medicine, Prescription, Resident, Schedule
from utils import (
    allergy_conflicts,
    compliance_snapshot,
    current_shift,
    find_resident,
    handover_items,
    in_shift,
    overdue_schedules,
    record_administration,
    shift_label,
    SHIFTS,
)

caregiver_bp = Blueprint("caregiver", __name__, url_prefix="/caregiver")

BP_PATTERN = re.compile(r"^\d{2,3}/\d{2,3}$")


def _wants_json():
    return (
        request.headers.get("X-Requested-With") == "fetch"
        or "application/json" in (request.headers.get("Accept") or "")
    )


def _parse_day(raw):
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return date.today()


def _scope_key():
    scope = request.args.get("scope")
    if scope in ("mine", "all"):
        return scope
    return "mine" if current_user.is_caregiver else "all"


def _resident_scope(schedules, scope):
    if scope == "mine" and current_user.is_caregiver:
        return [s for s in schedules if s.resident.assigned_caregiver_id == current_user.id]
    return schedules


def _counts(schedules):
    given = sum(1 for s in schedules if s.status == "given")
    missed = sum(1 for s in schedules if s.status == "missed")
    delayed = sum(1 for s in schedules if s.status == "delayed")
    overdue = sum(1 for s in schedules if s.is_overdue)
    pending = sum(1 for s in schedules if s.status == "scheduled" and not s.is_overdue)
    due = given + missed + overdue
    return {
        "given": given,
        "missed": missed,
        "delayed": delayed,
        "overdue": overdue,
        "pending": pending,
        "total": len(schedules),
        "rate": round(given * 100.0 / due, 1) if due else 0.0,
    }


@caregiver_bp.route("/dashboard")
@caregiver_required
def dashboard():
    today = date.today()
    now = datetime.now()
    shift = current_shift()
    scope = _scope_key()

    day_schedules = (
        Schedule.query.filter(Schedule.scheduled_date == today)
        .order_by(Schedule.scheduled_time.asc())
        .all()
    )
    scoped = _resident_scope(day_schedules, scope)
    shift_schedules = [s for s in scoped if in_shift(s.scheduled_time, shift)]
    upcoming = [s for s in shift_schedules if s.status == "scheduled" and s.scheduled_datetime >= now]
    overdue = [s for s in scoped if s.is_overdue]
    handover = handover_items(12)

    my_residents = (
        Resident.query.filter_by(assigned_caregiver_id=current_user.id, is_active=True).all()
        if current_user.is_caregiver
        else Resident.query.filter_by(is_active=True).all()
    )

    return render_template(
        "caregiver/dashboard.html",
        shift_key=shift,
        shift_spec=SHIFTS[shift],
        shift_label_text=shift_label(shift),
        scope=scope,
        counts=_counts(shift_schedules),
        day_counts=_counts(scoped),
        shift_schedules=shift_schedules,
        upcoming=upcoming,
        overdue=overdue,
        handover=handover,
        my_residents=my_residents,
        today=today,
        now=now,
    )


@caregiver_bp.route("/doses")
@caregiver_required
def doses():
    day = _parse_day(request.args.get("date"))
    shift = request.args.get("shift") or current_shift()
    if shift not in SHIFTS and shift != "all":
        shift = current_shift()
    scope = _scope_key()
    resident_code = (request.args.get("resident_code") or "").strip()
    resident_id = request.args.get("resident_id", type=int)
    resident = None
    if resident_code:
        resident = find_resident(resident_code)
        if resident is None:
            flash(f"No resident matched '{resident_code}'.", "warning")
    elif resident_id:
        resident = db.session.get(Resident, resident_id)

    schedules = (
        Schedule.query.filter(Schedule.scheduled_date == day)
        .order_by(Schedule.scheduled_time.asc(), Schedule.id.asc())
        .all()
    )
    schedules = _resident_scope(schedules, scope)
    if resident:
        schedules = [s for s in schedules if s.resident_id == resident.id]
    if shift != "all":
        schedules = [s for s in schedules if in_shift(s.scheduled_time, shift)]

    return render_template(
        "caregiver/doses.html",
        schedules=schedules,
        counts=_counts(schedules),
        day=day,
        today=date.today(),
        shift=shift,
        scope=scope,
        resident=resident,
        resident_code=resident_code,
        shifts=SHIFTS,
        current_shift_key=current_shift(),
        prev_day=day - timedelta(days=1),
        next_day=day + timedelta(days=1),
    )


@caregiver_bp.route("/doses/<int:schedule_id>/action", methods=["POST"])
@caregiver_required
def dose_action(schedule_id):
    schedule = db.get_or_404(Schedule, schedule_id)
    wants_json = _wants_json()
    action = request.form.get("action") or "given"

    def fail(message, status_code=400):
        if wants_json:
            return jsonify({"ok": False, "message": message}), status_code
        flash(message, "danger")
        return redirect(
            url_for("caregiver.doses", date=schedule.scheduled_date.isoformat())
        )

    if action not in ("given", "missed", "delayed"):
        return fail("Unknown action.")
    if schedule.status == "given":
        return fail("This dose has already been recorded as given.", 409)
    if action != "given" and schedule.status == "missed":
        return fail("This dose is already recorded as missed.", 409)

    reason = (request.form.get("delay_reason") or "").strip()
    if action in ("missed", "delayed") and not reason:
        return fail("A reason is mandatory when marking a dose missed or delayed.")

    vitals = {}
    bp = (request.form.get("bp") or "").strip()
    pulse = (request.form.get("pulse") or "").strip()
    sugar = (request.form.get("sugar") or "").strip()
    temp = (request.form.get("temp") or "").strip()

    if bp and not BP_PATTERN.match(bp):
        return fail("Blood pressure must look like 120/80.")
    if pulse:
        if not pulse.isdigit() or not (25 <= int(pulse) <= 230):
            return fail("Pulse must be a number between 25 and 230 bpm.")
    if sugar:
        if not sugar.isdigit() or not (40 <= int(sugar) <= 600):
            return fail("Blood sugar must be between 40 and 600 mg/dL.")
    if action == "given" and schedule.requires_vitals and not bp:
        return fail(
            f"{schedule.medicine.name} requires a blood pressure reading before administration."
        )

    if bp:
        vitals["bp"] = bp
    if pulse:
        vitals["pulse"] = int(pulse)
    if sugar:
        vitals["sugar"] = int(sugar)
    if temp:
        vitals["temp"] = temp

    remarks = (request.form.get("caregiver_remarks") or "").strip() or None
    log, deducted = record_administration(
        schedule,
        action,
        current_user,
        delay_reason=reason or None,
        vitals=vitals,
        remarks=remarks,
    )

    if action == "given":
        message = f"{schedule.medicine.name} marked given for {schedule.resident.full_name}."
        if deducted:
            message += f" Stock deducted: {deducted:g} {schedule.medicine.unit}."
        dose_amount = schedule.prescription.dose_amount
        if deducted + 0.001 < dose_amount:
            message += (
                f" Warning: stock was short for this dose ({deducted:g} of "
                f"{dose_amount:g} {schedule.medicine.unit}). Restock required."
            )
    elif action == "missed":
        message = f"Dose marked missed. Reason logged: {reason}."
    else:
        message = f"Dose marked delayed. Reason logged: {reason}."

    if wants_json:
        card_html = render_template(
            "caregiver/_dose_card.html", sched=schedule, interactive=True
        )
        # Recompute the counters for the view the caregiver is looking at so the
        # dashboard metrics stay in step with the card that was just updated.
        view_scope = request.form.get("view_scope")
        if view_scope not in ("mine", "all"):
            view_scope = "mine" if current_user.is_caregiver else "all"
        view_shift = request.form.get("view_shift")
        if view_shift not in SHIFTS:
            view_shift = next(
                (key for key in SHIFTS if in_shift(schedule.scheduled_time, key)), current_shift()
            )
        view_day = _parse_day(request.form.get("view_date") or schedule.scheduled_date.isoformat())
        day_schedules = Schedule.query.filter(Schedule.scheduled_date == view_day).all()
        scoped = _resident_scope(day_schedules, view_scope)
        counts = _counts([s for s in scoped if in_shift(s.scheduled_time, view_shift)])
        counts["missed_total"] = counts["missed"] + counts["overdue"]
        return jsonify(
            {
                "ok": True,
                "message": message,
                "status": schedule.status,
                "status_label": schedule.status_label,
                "card_html": card_html,
                "counts": counts,
            }
        )

    flash(message, "success" if action == "given" else "warning")
    return redirect(url_for("caregiver.doses", date=schedule.scheduled_date.isoformat()))


@caregiver_bp.route("/notifications")
@caregiver_required
def notifications():
    from blueprints.notifications import (
        alert_history,
        notification_history,
        staff_feed_data,
    )

    feed = staff_feed_data(current_user)
    return render_template(
        "caregiver/notifications.html",
        feed=feed,
        alerts=alert_history(current_user, 40),
        history=notification_history(current_user, 60),
    )


@caregiver_bp.route("/scan")
@caregiver_required
def scan():
    residents = (
        Resident.query.filter_by(assigned_caregiver_id=current_user.id, is_active=True)
        .order_by(Resident.room_number.asc())
        .all()
        if current_user.is_caregiver
        else Resident.query.filter_by(is_active=True).order_by(Resident.room_number.asc()).all()
    )
    return render_template("caregiver/scan.html", residents=residents)


@caregiver_bp.route("/residents/<int:resident_id>")
@caregiver_required
def resident_view(resident_id):
    resident = db.get_or_404(Resident, resident_id)
    prescriptions = (
        Prescription.query.filter_by(resident_id=resident.id)
        .order_by(Prescription.status.asc(), Prescription.start_date.desc())
        .all()
    )
    conflicts = {
        p.id: allergy_conflicts(resident, p.medicine)
        for p in prescriptions
        if p.status == "active"
    }
    schedules = (
        Schedule.query.filter(
            Schedule.resident_id == resident.id, Schedule.scheduled_date == date.today()
        )
        .order_by(Schedule.scheduled_time.asc())
        .all()
    )
    adherence = compliance_snapshot(
        date.today() - timedelta(days=6), date.today(), resident_id=resident.id
    )
    return render_template(
        "caregiver/resident_view.html",
        resident=resident,
        prescriptions=prescriptions,
        conflicts=conflicts,
        schedules=schedules,
        adherence=adherence,
    )


@caregiver_bp.route("/api/resident/<code>")
@caregiver_required
def api_resident(code):
    resident = find_resident(code)
    if resident is None:
        return jsonify({"ok": False, "message": "Resident not found"}), 404
    return jsonify(
        {
            "ok": True,
            "id": resident.id,
            "code": resident.resident_code,
            "name": resident.full_name,
            "room": resident.room_number,
        }
    )
