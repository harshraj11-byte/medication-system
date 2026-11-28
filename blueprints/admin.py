"""Administrator workspace: residents, medicines, prescriptions, settings."""
import base64
import io
import secrets
from datetime import date, datetime, timedelta

import qrcode
import qrcode.image.svg
from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from decorators import admin_required
from extensions import db
from models import (
    DOCUMENT_STATUSES,
    ROLE_CAREGIVER,
    ROLE_FAMILY,
    AdministrationLog,
    AuditLog,
    Inventory,
    Medicine,
    Prescription,
    PrescriptionDocument,
    Resident,
    ResidentAccess,
    Schedule,
    User,
)
from seed import seed_database
from utils import (
    allergy_conflicts,
    backfill_caregiver_codes,
    compliance_snapshot,
    daily_trend,
    escalation_minutes,
    expired_batches,
    expiring_batches,
    generate_schedules_for_prescription,
    log_audit,
    low_stock_batches,
    normalize_timings,
    overdue_schedules,
    parse_hhmm,
    purge_schedules_for_prescription,
    set_setting,
    sync_prescription_schedules,
)

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _caregivers():
    return (
        User.query.filter_by(role="caregiver", is_active=True)
        .order_by(User.full_name.asc())
        .all()
    )


def _parse_date(value, fallback=None):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return fallback


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _qr_svg_bytes(payload, box_size=9):
    image = qrcode.make(
        payload,
        image_factory=qrcode.image.svg.SvgPathImage,
        box_size=box_size,
        border=2,
    )
    buffer = io.BytesIO()
    image.save(buffer)
    return buffer.getvalue()


def _qr_data_uri(payload):
    return "data:image/svg+xml;base64," + base64.b64encode(_qr_svg_bytes(payload)).decode()


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #
@admin_bp.route("/dashboard")
@admin_required
def dashboard():
    today = date.today()
    now = datetime.now()
    snapshot = compliance_snapshot(today, today)
    week = compliance_snapshot(today - timedelta(days=6), today)
    trend = daily_trend(7)
    today_schedules = (
        Schedule.query.filter(Schedule.scheduled_date == today)
        .order_by(Schedule.scheduled_time.asc())
        .all()
    )

    context = {
        "total_residents": Resident.query.filter_by(is_active=True).count(),
        "inactive_residents": Resident.query.filter_by(is_active=False).count(),
        "active_prescriptions": Prescription.query.filter_by(status="active").count(),
        "total_medicines": Medicine.query.count(),
        "low_stock": low_stock_batches(),
        "expiring": expiring_batches(),
        "expired": expired_batches(),
        "snapshot": snapshot,
        "week": week,
        "trend": trend,
        "trend_labels": [row["short_label"] for row in trend],
        "trend_rates": [row["rate"] for row in trend],
        "donut": {
            "given": snapshot["given"],
            "missed": snapshot["missed"] + snapshot["overdue"],
            "delayed": snapshot["delayed"],
            "pending": snapshot["pending"],
        },
        "overdue": overdue_schedules()[:6],
        "upcoming": [s for s in today_schedules if s.status == "scheduled" and s.scheduled_datetime >= now][:6],
        "today_total": len(today_schedules),
        "recent_logs": AdministrationLog.query.order_by(AdministrationLog.administered_at.desc()).limit(7).all(),
        "recent_audit": AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(6).all(),
    }
    return render_template("admin/dashboard.html", **context)


# --------------------------------------------------------------------------- #
# Residents
# --------------------------------------------------------------------------- #
@admin_bp.route("/residents")
@admin_required
def residents():
    query_text = (request.args.get("q") or "").strip()
    status = request.args.get("status") or "active"
    caregiver_id = _int_or_none(request.args.get("caregiver_id"))

    query = Resident.query
    if query_text:
        like = f"%{query_text}%"
        query = query.filter(
            db.or_(
                Resident.full_name.ilike(like),
                Resident.resident_code.ilike(like),
                Resident.room_number.ilike(like),
            )
        )
    if status == "active":
        query = query.filter(Resident.is_active.is_(True))
    elif status == "inactive":
        query = query.filter(Resident.is_active.is_(False))
    if caregiver_id:
        query = query.filter(Resident.assigned_caregiver_id == caregiver_id)

    rows = query.order_by(Resident.room_number.asc(), Resident.full_name.asc()).all()
    return render_template(
        "admin/residents.html",
        residents=rows,
        caregivers=_caregivers(),
        q=query_text,
        status=status,
        caregiver_id=caregiver_id,
    )


def _resident_payload():
    form = request.form
    errors = []
    code = (form.get("resident_code") or "").strip().upper()
    name = (form.get("full_name") or "").strip()
    room = (form.get("room_number") or "").strip()
    age = _int_or_none(form.get("age"))
    gender = (form.get("gender") or "Female").strip()

    if not code:
        errors.append("Resident ID / code is required.")
    if not name:
        errors.append("Full name is required.")
    if not room:
        errors.append("Room number is required.")
    if age is None or not (1 <= age <= 120):
        errors.append("Enter a valid age between 1 and 120.")

    caregiver_id = _int_or_none(form.get("assigned_caregiver_id"))
    if caregiver_id and not db.session.get(User, caregiver_id):
        errors.append("Selected caregiver does not exist.")

    data = {
        "resident_code": code,
        "full_name": name,
        "age": age or 0,
        "gender": gender,
        "room_number": room,
        "allergies": (form.get("allergies") or "").strip() or None,
        "emergency_contact_name": (form.get("emergency_contact_name") or "").strip() or None,
        "emergency_contact_phone": (form.get("emergency_contact_phone") or "").strip() or None,
        "medical_history": (form.get("medical_history") or "").strip() or None,
        "assigned_caregiver_id": caregiver_id or None,
        "is_active": form.get("is_active") == "on",
    }
    return data, errors


@admin_bp.route("/residents/new", methods=["GET", "POST"])
@admin_required
def resident_new():
    caregivers = _caregivers()
    if request.method == "POST":
        data, errors = _resident_payload()
        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template(
                "admin/resident_form.html", resident=None, caregivers=caregivers, form=request.form
            )
        resident = Resident(**data)
        db.session.add(resident)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("That resident code is already in use.", "danger")
            return render_template(
                "admin/resident_form.html", resident=None, caregivers=caregivers, form=request.form
            )
        log_audit("RESIDENT_CREATE", f"Created resident {resident.full_name} ({resident.resident_code}).")
        flash(f"{resident.full_name} added to the register.", "success")
        return redirect(url_for("admin.resident_detail", resident_id=resident.id))

    return render_template(
        "admin/resident_form.html", resident=None, caregivers=caregivers, form={}
    )


@admin_bp.route("/residents/<int:resident_id>/edit", methods=["GET", "POST"])
@admin_required
def resident_edit(resident_id):
    resident = db.get_or_404(Resident, resident_id)
    caregivers = _caregivers()
    if request.method == "POST":
        data, errors = _resident_payload()
        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template(
                "admin/resident_form.html", resident=resident, caregivers=caregivers, form=request.form
            )
        for key, value in data.items():
            setattr(resident, key, value)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("That resident code is already in use.", "danger")
            return render_template(
                "admin/resident_form.html", resident=resident, caregivers=caregivers, form=request.form
            )
        log_audit("RESIDENT_UPDATE", f"Updated resident {resident.full_name} ({resident.resident_code}).")
        flash("Resident record updated.", "success")
        return redirect(url_for("admin.resident_detail", resident_id=resident.id))

    return render_template(
        "admin/resident_form.html", resident=resident, caregivers=caregivers, form={}
    )


@admin_bp.route("/residents/<int:resident_id>")
@admin_required
def resident_detail(resident_id):
    resident = db.get_or_404(Resident, resident_id)
    prescriptions = (
        Prescription.query.filter_by(resident_id=resident.id)
        .order_by(Prescription.status.asc(), Prescription.start_date.desc())
        .all()
    )
    conflicts = {p.id: allergy_conflicts(resident, p.medicine) for p in prescriptions}
    today_schedules = (
        Schedule.query.filter(
            Schedule.resident_id == resident.id, Schedule.scheduled_date == date.today()
        )
        .order_by(Schedule.scheduled_time.asc())
        .all()
    )
    adherence = compliance_snapshot(
        date.today() - timedelta(days=29), date.today(), resident_id=resident.id
    )
    logs = (
        AdministrationLog.query.join(Schedule, AdministrationLog.schedule_id == Schedule.id)
        .filter(Schedule.resident_id == resident.id)
        .order_by(AdministrationLog.administered_at.desc())
        .limit(10)
        .all()
    )
    return render_template(
        "admin/resident_detail.html",
        resident=resident,
        prescriptions=prescriptions,
        conflicts=conflicts,
        today_schedules=today_schedules,
        adherence=adherence,
        logs=logs,
        qr_data_uri=_qr_data_uri(resident.resident_code),
    )


@admin_bp.route("/residents/<int:resident_id>/delete", methods=["POST"])
@admin_required
def resident_delete(resident_id):
    resident = db.get_or_404(Resident, resident_id)
    label = f"{resident.full_name} ({resident.resident_code})"
    db.session.delete(resident)
    db.session.commit()
    log_audit("RESIDENT_DELETE", f"Deleted resident {label} with all prescriptions and dose history.")
    flash(f"{label} and all linked records were deleted.", "success")
    return redirect(url_for("admin.residents"))


@admin_bp.route("/residents/<int:resident_id>/badge")
@admin_required
def resident_badge(resident_id):
    resident = db.get_or_404(Resident, resident_id)
    return render_template(
        "admin/resident_badge.html",
        resident=resident,
        qr_data_uri=_qr_data_uri(resident.resident_code),
    )


@admin_bp.route("/residents/<int:resident_id>/qr.svg")
@admin_required
def resident_qr(resident_id):
    resident = db.get_or_404(Resident, resident_id)
    return Response(
        _qr_svg_bytes(resident.resident_code, box_size=12),
        mimetype="image/svg+xml",
        headers={"Cache-Control": "no-store"},
    )


# --------------------------------------------------------------------------- #
# Medicines
# --------------------------------------------------------------------------- #
@admin_bp.route("/medicines")
@admin_required
def medicines():
    query_text = (request.args.get("q") or "").strip()
    query = Medicine.query
    if query_text:
        like = f"%{query_text}%"
        query = query.filter(
            db.or_(
                Medicine.name.ilike(like),
                Medicine.generic_name.ilike(like),
            )
        )
    return render_template(
        "admin/medicines.html",
        medicines=query.order_by(Medicine.name.asc()).all(),
        q=query_text,
    )


def _medicine_payload():
    form = request.form
    errors = []
    name = (form.get("name") or "").strip()
    form_type = (form.get("form") or "tablet").strip()
    unit = (form.get("unit") or "mg").strip()
    if not name:
        errors.append("Medicine name is required.")
    if form_type not in ("tablet", "syrup", "injection", "capsule", "topical"):
        errors.append("Choose a valid dosage form.")
    if unit not in ("mg", "ml", "units"):
        errors.append("Choose a valid unit.")
    data = {
        "name": name,
        "generic_name": (form.get("generic_name") or "").strip() or None,
        "form": form_type,
        "unit": unit,
        "instructions": (form.get("instructions") or "").strip() or None,
    }
    return data, errors


@admin_bp.route("/medicines/new", methods=["GET", "POST"])
@admin_required
def medicine_new():
    if request.method == "POST":
        data, errors = _medicine_payload()
        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template("admin/medicine_form.html", medicine=None, form=request.form)
        medicine = Medicine(**data)
        db.session.add(medicine)
        db.session.commit()
        log_audit("MEDICINE_CREATE", f"Added medicine {medicine.label}.")
        flash(f"{medicine.name} added to the formulary.", "success")
        return redirect(url_for("admin.medicines"))
    return render_template("admin/medicine_form.html", medicine=None, form={})


@admin_bp.route("/medicines/<int:medicine_id>/edit", methods=["GET", "POST"])
@admin_required
def medicine_edit(medicine_id):
    medicine = db.get_or_404(Medicine, medicine_id)
    if request.method == "POST":
        data, errors = _medicine_payload()
        if errors:
            for error in errors:
                flash(error, "danger")
            return render_template("admin/medicine_form.html", medicine=medicine, form=request.form)
        for key, value in data.items():
            setattr(medicine, key, value)
        db.session.commit()
        log_audit("MEDICINE_UPDATE", f"Updated medicine {medicine.label}.")
        flash("Medicine updated.", "success")
        return redirect(url_for("admin.medicines"))
    return render_template("admin/medicine_form.html", medicine=medicine, form={})


@admin_bp.route("/medicines/<int:medicine_id>/delete", methods=["POST"])
@admin_required
def medicine_delete(medicine_id):
    medicine = db.get_or_404(Medicine, medicine_id)
    if medicine.prescriptions:
        flash(
            f"{medicine.name} is linked to {len(medicine.prescriptions)} prescription(s). "
            "Discontinue those orders before deleting.",
            "danger",
        )
        return redirect(url_for("admin.medicines"))
    name = medicine.name
    db.session.delete(medicine)
    db.session.commit()
    log_audit("MEDICINE_DELETE", f"Deleted medicine {name} and its stock batches.")
    flash(f"{name} deleted.", "success")
    return redirect(url_for("admin.medicines"))


# --------------------------------------------------------------------------- #
# Prescriptions
# --------------------------------------------------------------------------- #
@admin_bp.route("/prescriptions")
@admin_required
def prescriptions():
    status = request.args.get("status") or "active"
    query_text = (request.args.get("q") or "").strip()

    query = Prescription.query.join(Resident, Prescription.resident_id == Resident.id).join(
        Medicine, Prescription.medicine_id == Medicine.id
    )
    if status in ("active", "completed", "discontinued"):
        query = query.filter(Prescription.status == status)
    if query_text:
        like = f"%{query_text}%"
        query = query.filter(
            db.or_(
                Resident.full_name.ilike(like),
                Resident.resident_code.ilike(like),
                Medicine.name.ilike(like),
            )
        )
    rows = query.order_by(Prescription.start_date.desc(), Prescription.id.desc()).all()
    return render_template(
        "admin/prescriptions.html",
        prescriptions=rows,
        status=status,
        q=query_text,
        active_count=Prescription.query.filter_by(status="active").count(),
    )


def _prescription_context():
    return {
        "residents": Resident.query.filter_by(is_active=True)
        .order_by(Resident.full_name.asc())
        .all(),
        "medicines": Medicine.query.order_by(Medicine.name.asc()).all(),
    }


def _prescription_payload():
    form = request.form
    errors = []
    resident = db.session.get(Resident, _int_or_none(form.get("resident_id")) or 0)
    medicine = db.session.get(Medicine, _int_or_none(form.get("medicine_id")) or 0)
    if resident is None:
        errors.append("Select a resident.")
    if medicine is None:
        errors.append("Select a medicine.")

    dosage = (form.get("dosage") or "").strip()
    if not dosage:
        errors.append("Dosage is required (e.g. 5 mg).")

    frequency = form.get("frequency") or "once_daily"
    if frequency not in ("once_daily", "twice_daily", "thrice_daily", "as_needed"):
        errors.append("Select a valid frequency.")

    start_date = _parse_date(form.get("start_date"))
    end_date = _parse_date(form.get("end_date"))
    if start_date is None:
        errors.append("Start date is required.")
    if end_date is None:
        errors.append("End date is required.")
    if start_date and end_date and end_date < start_date:
        errors.append("End date cannot be before the start date.")

    timings = normalize_timings([form.get(f"timing_{i}") for i in range(1, 5)])
    if frequency == "as_needed":
        timings = []

    conflicts = allergy_conflicts(resident, medicine) if resident and medicine else []
    acknowledged = form.get("acknowledge_allergy") == "on"
    if conflicts and not acknowledged:
        errors.extend(conflicts)
        errors.append("Tick the allergy override box to proceed with clinical justification.")

    data = {
        "resident_id": resident.id if resident else None,
        "medicine_id": medicine.id if medicine else None,
        "dosage": dosage,
        "frequency": frequency,
        "specific_timings": timings,
        "start_date": start_date,
        "end_date": end_date,
        "prescribing_doctor": (form.get("prescribing_doctor") or "").strip() or None,
        "status": form.get("status") or "active",
        "special_instructions": (form.get("special_instructions") or "").strip() or None,
    }
    meta = {
        "resident": resident,
        "medicine": medicine,
        "conflicts": conflicts,
        "timings": timings,
    }
    return data, errors, meta


@admin_bp.route("/prescriptions/new", methods=["GET", "POST"])
@admin_required
def prescription_new():
    context = _prescription_context()
    context["prescription"] = None
    context["resident_preselect"] = _int_or_none(request.args.get("resident_id"))

    if request.method == "POST":
        data, errors, meta = _prescription_payload()
        if errors:
            for error in errors:
                flash(error, "danger")
            context.update(
                form=request.form,
                conflicts=meta["conflicts"],
                timings=meta["timings"],
                selected_resident=meta["resident"],
                selected_medicine=meta["medicine"],
            )
            return render_template("admin/prescription_form.html", **context)

        prescription = Prescription(**data)
        db.session.add(prescription)
        db.session.flush()
        generated = generate_schedules_for_prescription(
            prescription, start=max(date.today(), prescription.start_date)
        )
        db.session.commit()
        log_audit(
            "PRESCRIPTION_CREATE",
            f"{prescription.medicine.name} {prescription.dosage} started for "
            f"{prescription.resident.full_name}; {generated} dose slots generated.",
        )
        flash(
            f"Prescription saved - {generated} dose slot(s) scheduled automatically.", "success"
        )
        return redirect(url_for("admin.prescriptions"))

    context["form"] = {}
    context["timings"] = []
    context["conflicts"] = []
    return render_template("admin/prescription_form.html", **context)


@admin_bp.route("/prescriptions/<int:prescription_id>/edit", methods=["GET", "POST"])
@admin_required
def prescription_edit(prescription_id):
    prescription = db.get_or_404(Prescription, prescription_id)
    context = _prescription_context()
    context["prescription"] = prescription

    if request.method == "POST":
        data, errors, meta = _prescription_payload()
        if errors:
            for error in errors:
                flash(error, "danger")
            context.update(
                form=request.form,
                conflicts=meta["conflicts"],
                timings=meta["timings"],
                selected_resident=meta["resident"],
                selected_medicine=meta["medicine"],
            )
            return render_template("admin/prescription_form.html", **context)

        for key, value in data.items():
            setattr(prescription, key, value)
        db.session.flush()
        generated = sync_prescription_schedules(prescription)
        db.session.commit()
        log_audit(
            "PRESCRIPTION_UPDATE",
            f"Updated prescription #{prescription.id} for {prescription.resident.full_name}; "
            f"{generated} new dose slot(s).",
        )
        flash("Prescription updated and future doses re-scheduled.", "success")
        return redirect(url_for("admin.prescriptions"))

    context["form"] = {}
    context["timings"] = prescription.effective_timings if prescription.frequency != "as_needed" else []
    context["conflicts"] = allergy_conflicts(prescription.resident, prescription.medicine)
    return render_template("admin/prescription_form.html", **context)


@admin_bp.route("/prescriptions/<int:prescription_id>/status", methods=["POST"])
@admin_required
def prescription_status(prescription_id):
    prescription = db.get_or_404(Prescription, prescription_id)
    new_status = request.form.get("status")
    if new_status not in ("active", "completed", "discontinued"):
        flash("Invalid prescription status.", "danger")
        return redirect(url_for("admin.prescriptions"))
    prescription.status = new_status
    if new_status != "active":
        purge_schedules_for_prescription(prescription.id)
    else:
        generate_schedules_for_prescription(prescription, start=max(date.today(), prescription.start_date))
    db.session.commit()
    log_audit(
        "PRESCRIPTION_STATUS",
        f"Prescription #{prescription.id} ({prescription.medicine.name}) marked {new_status}.",
    )
    flash(f"Prescription marked {new_status}.", "success")
    return redirect(url_for("admin.prescriptions"))


@admin_bp.route("/prescriptions/<int:prescription_id>/delete", methods=["POST"])
@admin_required
def prescription_delete(prescription_id):
    prescription = db.get_or_404(Prescription, prescription_id)
    detail = (
        f"Deleted prescription #{prescription.id}: {prescription.medicine.name} for "
        f"{prescription.resident.full_name} (all dose history removed)."
    )
    db.session.delete(prescription)
    db.session.commit()
    log_audit("PRESCRIPTION_DELETE", detail)
    flash("Prescription deleted with its schedules.", "success")
    return redirect(url_for("admin.prescriptions"))


# --------------------------------------------------------------------------- #
# Settings, audit trail, demo reset
# --------------------------------------------------------------------------- #
@admin_bp.route("/settings")
@admin_required
def settings():
    counts = {
        "residents": Resident.query.count(),
        "medicines": Medicine.query.count(),
        "batches": Inventory.query.count(),
        "prescriptions": Prescription.query.count(),
        "schedules": Schedule.query.count(),
        "logs": AdministrationLog.query.count(),
    }
    audit_rows = AuditLog.query.order_by(AuditLog.timestamp.desc()).limit(100).all()
    staff = (
        User.query.filter(User.role != ROLE_FAMILY)
        .order_by(User.role.asc(), User.full_name.asc())
        .all()
    )
    return render_template(
        "admin/settings.html",
        counts=counts,
        audit_rows=audit_rows,
        staff=staff,
        db_uri=db.engine.url.database,
        escalation_minutes=escalation_minutes(),
        family_count=User.query.filter_by(role=ROLE_FAMILY).count(),
        pending_documents=PrescriptionDocument.query.filter_by(
            review_status="pending"
        ).count(),
    )


@admin_bp.route("/settings/escalation", methods=["POST"])
@admin_required
def escalation_setting():
    raw = request.form.get("escalation_minutes")
    try:
        value = max(1, min(int(raw), 60))
    except (TypeError, ValueError):
        flash("Escalation time must be a whole number of minutes between 1 and 60.", "danger")
        return redirect(url_for("admin.settings"))
    set_setting("emergency_escalation_minutes", value)
    log_audit(
        "SETTING_EMERGENCY_ESCALATION",
        f"Unacknowledged emergency alerts now escalate after {value} minute(s).",
    )
    flash(f"Emergency escalation set to {value} minute(s).", "success")
    return redirect(url_for("admin.settings"))


@admin_bp.route("/settings/reseed", methods=["POST"])
@admin_required
def reseed():
    summary = seed_database()
    backfill_caregiver_codes()
    fresh_admin = User.query.filter_by(username="admin").first()
    logout_user()
    login_user(fresh_admin)
    log_audit(
        "SEED_DATA",
        f"Demo data reset by administrator: {summary['residents']} residents, "
        f"{summary['prescriptions']} prescriptions, {summary['schedules']} dose slots.",
    )
    flash(
        "Demo data reset. "
        f"{summary['residents']} residents, {summary['medicines']} medicines, "
        f"{summary['prescriptions']} prescriptions and {summary['schedules']} dose slots loaded.",
        "success",
    )
    return redirect(url_for("admin.dashboard"))


# --------------------------------------------------------------------------- #
# Family access (resident-linked accounts)
# --------------------------------------------------------------------------- #
@admin_bp.route("/family-access")
@admin_required
def family_access():
    families = (
        User.query.filter_by(role=ROLE_FAMILY)
        .order_by(User.full_name.asc())
        .all()
    )
    residents = (
        Resident.query.order_by(Resident.room_number.asc(), Resident.full_name.asc()).all()
    )
    grants = ResidentAccess.query.order_by(ResidentAccess.created_at.desc()).all()
    return render_template(
        "admin/family_access.html",
        families=families,
        residents=residents,
        grants=grants,
    )


@admin_bp.route("/family-access/create", methods=["POST"])
@admin_required
def family_access_create():
    form = request.form
    full_name = (form.get("full_name") or "").strip()
    username = (form.get("username") or "").strip().lower()
    email = (form.get("email") or "").strip().lower()
    phone = (form.get("phone") or "").strip()
    password = form.get("password") or ""
    relationship = (form.get("relationship_label") or "Family member").strip()
    can_upload = form.get("can_upload") == "on"
    resident_id = _int_or_none(form.get("resident_id"))
    resident = db.session.get(Resident, resident_id) if resident_id else None

    errors = []
    if not full_name:
        errors.append("Enter the family member's full name.")
    if not username:
        errors.append("Choose a username for signing in.")
    if not email or "@" not in email:
        errors.append("Enter a valid email address.")
    if len(password) < 8:
        errors.append("The temporary password must be at least 8 characters.")
    if resident is None:
        errors.append("Select the resident this family member is authorised to monitor.")
    if " " in username:
        errors.append("Usernames cannot contain spaces.")
    if not errors:
        duplicate = User.query.filter(
            db.or_(User.username == username, User.email == email)
        ).first()
        if duplicate:
            errors.append("That username or email address is already in use.")

    if errors:
        for message in errors:
            flash(message, "danger")
        return redirect(url_for("admin.family_access"))

    user = User(
        username=username,
        email=email,
        full_name=full_name,
        phone=phone or None,
        role=ROLE_FAMILY,
        is_active=True,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.flush()
    db.session.add(
        ResidentAccess(
            user_id=user.id,
            resident_id=resident.id,
            relationship_label=relationship or "Family member",
            can_upload=can_upload,
        )
    )
    log_audit(
        "FAMILY_ACCOUNT_CREATE",
        f"Family account '{username}' created for {resident.full_name} "
        f"({resident.resident_code}); upload permission: {can_upload}.",
        commit=False,
    )
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("That username or email address is already in use.", "danger")
        return redirect(url_for("admin.family_access"))

    flash(
        f"Family account created for {full_name}. Share the username and temporary "
        "password with them securely and ask them to keep it private.",
        "success",
    )
    return redirect(url_for("admin.family_access"))


@admin_bp.route("/family-access/<int:user_id>/grant", methods=["POST"])
@admin_required
def family_access_grant(user_id):
    user = db.session.get(User, user_id)
    if user is None or user.role != ROLE_FAMILY:
        flash("Family account not found.", "danger")
        return redirect(url_for("admin.family_access"))
    resident_id = _int_or_none(request.form.get("resident_id"))
    resident = db.session.get(Resident, resident_id) if resident_id else None
    if resident is None:
        flash("Select a resident to grant access to.", "danger")
        return redirect(url_for("admin.family_access"))
    existing = ResidentAccess.query.filter_by(
        user_id=user.id, resident_id=resident.id
    ).first()
    if existing:
        flash("That family member already has access to this resident.", "info")
        return redirect(url_for("admin.family_access"))
    db.session.add(
        ResidentAccess(
            user_id=user.id,
            resident_id=resident.id,
            relationship_label=(
                (request.form.get("relationship_label") or "Family member").strip()
            ),
            can_upload=request.form.get("can_upload") == "on",
        )
    )
    log_audit(
        "FAMILY_ACCESS_GRANT",
        f"{user.full_name} was granted dashboard access to {resident.full_name} "
        f"({resident.resident_code}).",
        commit=False,
    )
    db.session.commit()
    flash(f"Access granted to {resident.full_name}.", "success")
    return redirect(url_for("admin.family_access"))


@admin_bp.route("/family-access/grants/<int:grant_id>/revoke", methods=["POST"])
@admin_required
def family_access_revoke(grant_id):
    grant = db.session.get(ResidentAccess, grant_id)
    if grant is None:
        flash("Access grant not found.", "danger")
        return redirect(url_for("admin.family_access"))
    label = (
        f"{grant.user.full_name if grant.user else grant.user_id} / "
        f"{grant.resident.full_name if grant.resident else grant.resident_id}"
    )
    db.session.delete(grant)
    log_audit(
        "FAMILY_ACCESS_REVOKE",
        f"Dashboard access revoked for {label}.",
        commit=False,
    )
    db.session.commit()
    flash("Access revoked immediately.", "success")
    return redirect(url_for("admin.family_access"))


@admin_bp.route("/family-access/grants/<int:grant_id>/upload", methods=["POST"])
@admin_required
def family_access_upload_permission(grant_id):
    grant = db.session.get(ResidentAccess, grant_id)
    if grant is None:
        flash("Access grant not found.", "danger")
        return redirect(url_for("admin.family_access"))
    grant.can_upload = not grant.can_upload
    log_audit(
        "FAMILY_ACCESS_UPLOAD_PERMISSION",
        f"Prescription upload permission for {grant.user.full_name} on "
        f"{grant.resident.full_name} set to {grant.can_upload}.",
        commit=False,
    )
    db.session.commit()
    flash("Upload permission updated.", "success")
    return redirect(url_for("admin.family_access"))


@admin_bp.route("/family-access/<int:user_id>/toggle", methods=["POST"])
@admin_required
def family_access_toggle(user_id):
    user = db.session.get(User, user_id)
    if user is None or user.role != ROLE_FAMILY:
        flash("Family account not found.", "danger")
        return redirect(url_for("admin.family_access"))
    user.is_active = not user.is_active
    log_audit(
        "FAMILY_ACCOUNT_TOGGLE",
        f"Family account '{user.username}' set to "
        f"{'active' if user.is_active else 'deactivated'}.",
        commit=False,
    )
    db.session.commit()
    flash(
        f"Account {user.full_name} is now "
        f"{'active' if user.is_active else 'deactivated'}.",
        "success",
    )
    return redirect(url_for("admin.family_access"))


# --------------------------------------------------------------------------- #
# Uploaded prescription review queue
# --------------------------------------------------------------------------- #
@admin_bp.route("/prescription-documents")
@admin_required
def prescription_documents():
    status = request.args.get("status") or "pending"
    if status not in DOCUMENT_STATUSES + ("all",):
        status = "pending"
    query = PrescriptionDocument.query
    if status != "all":
        query = query.filter(PrescriptionDocument.review_status == status)
    documents = query.order_by(PrescriptionDocument.uploaded_at.desc()).limit(200).all()
    counts = {key: PrescriptionDocument.query.filter_by(review_status=key).count() for key in DOCUMENT_STATUSES}
    counts["all"] = PrescriptionDocument.query.count()
    return render_template(
        "admin/prescription_documents.html",
        documents=documents,
        counts=counts,
        status=status,
    )


@admin_bp.route("/audit-logs")
@admin_required
def audit_logs():
    page = max(_int_or_none(request.args.get("page")) or 1, 1)
    pagination = AuditLog.query.order_by(AuditLog.timestamp.desc()).paginate(
        page=page, per_page=40, error_out=False
    )
    return render_template("admin/audit_logs.html", pagination=pagination)


# --------------------------------------------------------------------------- #
# Caregiver accounts (onboarding for newly joined caregivers)
# --------------------------------------------------------------------------- #
CAREGIVER_MIN_PASSWORD = 8


def _next_caregiver_code():
    """Lowest free sequential caregiver ID, e.g. CG-0004."""
    used = {
        row.caregiver_code
        for row in User.query.filter(User.caregiver_code.isnot(None)).all()
        if row.caregiver_code
    }
    number = 1
    while f"CG-{number:04d}" in used:
        number += 1
    return f"CG-{number:04d}"


def _generate_temp_password(length=10):
    """Strong, readable temporary password revealed to the administrator once."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    core = "".join(secrets.choice(alphabet) for _ in range(length))
    return f"Care-{core}!"


def _caregiver_or_404(user_id):
    caregiver = db.session.get(User, user_id)
    if caregiver is None or caregiver.role != ROLE_CAREGIVER:
        abort(404)
    return caregiver


def _resident_options():
    return (
        Resident.query.filter(Resident.is_active.is_(True))
        .order_by(Resident.room_number.asc(), Resident.full_name.asc())
        .all()
    )


def _selected_resident_ids(form):
    ids = []
    for raw in form.getlist("resident_ids"):
        value = _int_or_none(raw)
        if value and value not in ids:
            ids.append(value)
    return ids


def _caregiver_payload(editing=None):
    """Validate the caregiver form; returns (data, errors, selected residents)."""
    form = request.form
    errors = []
    full_name = (form.get("full_name") or "").strip()
    username = (form.get("username") or "").strip().lower()
    email = (form.get("email") or "").strip().lower()
    phone = (form.get("phone") or "").strip()
    password = form.get("password") or ""
    joining_date = _parse_date(form.get("joining_date"), date.today())

    if not full_name:
        errors.append("Enter the caregiver's full name.")
    if len(username) < 3:
        errors.append("Enter a username of at least 3 characters.")
    elif " " in username:
        errors.append("Usernames cannot contain spaces.")
    if not email or "@" not in email:
        errors.append("Enter a valid email address.")
    if phone and not any(character.isdigit() for character in phone):
        errors.append("Enter a phone number that contains digits.")
    if editing is None and len(password) < CAREGIVER_MIN_PASSWORD:
        errors.append(
            f"The temporary password must be at least {CAREGIVER_MIN_PASSWORD} characters."
        )

    if username:
        duplicate = User.query.filter(db.func.lower(User.username) == username).first()
        if duplicate and (editing is None or duplicate.id != editing.id):
            errors.append(f"The username '{username}' is already taken. Choose another.")
    if email:
        duplicate = User.query.filter(db.func.lower(User.email) == email).first()
        if duplicate and (editing is None or duplicate.id != editing.id):
            errors.append("That email address is already linked to another account.")

    selected = []
    if editing is None:
        ids = _selected_resident_ids(form)
        if ids:
            selected = Resident.query.filter(Resident.id.in_(ids)).all()
            if len(selected) != len(ids):
                errors.append("One of the selected residents no longer exists.")

    data = {
        "full_name": full_name,
        "username": username,
        "email": email,
        "phone": phone or None,
        "password": password,
        "joining_date": joining_date,
        "is_active": form.get("is_active") == "on",
    }
    return data, errors, selected


@admin_bp.route("/caregivers")
@admin_required
def caregivers():
    query_text = (request.args.get("q") or "").strip()
    status = request.args.get("status") or "all"
    if status not in ("all", "active", "inactive"):
        status = "all"

    query = User.query.filter_by(role=ROLE_CAREGIVER)
    if query_text:
        like = f"%{query_text}%"
        query = query.filter(
            db.or_(
                User.full_name.ilike(like),
                User.username.ilike(like),
                User.caregiver_code.ilike(like),
                User.phone.ilike(like),
                User.email.ilike(like),
            )
        )
    if status == "active":
        query = query.filter(User.is_active.is_(True))
    elif status == "inactive":
        query = query.filter(User.is_active.is_(False))

    rows = query.order_by(User.full_name.asc()).all()
    return render_template(
        "admin/caregivers.html",
        caregivers=rows,
        q=query_text,
        status=status,
        total=User.query.filter_by(role=ROLE_CAREGIVER).count(),
        active_count=User.query.filter_by(role=ROLE_CAREGIVER, is_active=True).count(),
        next_code=_next_caregiver_code(),
    )


@admin_bp.route("/caregivers/new", methods=["GET", "POST"])
@admin_required
def caregiver_new():
    if request.method == "POST":
        data, errors, selected = _caregiver_payload()
        if errors:
            for message in errors:
                flash(message, "danger")
            return render_template(
                "admin/caregiver_form.html",
                caregiver=None,
                form=request.form,
                residents=_resident_options(),
                selected_ids=set(_selected_resident_ids(request.form)),
                next_code=_next_caregiver_code(),
            )

        caregiver = User(
            caregiver_code=_next_caregiver_code(),
            full_name=data["full_name"],
            username=data["username"],
            email=data["email"],
            phone=data["phone"],
            role=ROLE_CAREGIVER,
            joining_date=data["joining_date"],
            is_active=data["is_active"],
            must_change_password=True,
            temp_password_issued_at=datetime.now(),
        )
        caregiver.set_password(data["password"])
        db.session.add(caregiver)
        try:
            db.session.flush()
            for resident in selected:
                resident.assigned_caregiver_id = caregiver.id
            log_audit(
                "CAREGIVER_CREATE",
                f"Caregiver account '{caregiver.username}' ({caregiver.caregiver_code}) "
                f"created for {caregiver.full_name}; joined {caregiver.joining_date}; "
                f"{len(selected)} resident(s) assigned; "
                f"{'active' if caregiver.is_active else 'inactive'}. "
                "Temporary password issued (change required at first login).",
                commit=False,
            )
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash(
                "That username, email address or caregiver ID is already in use.",
                "danger",
            )
            return render_template(
                "admin/caregiver_form.html",
                caregiver=None,
                form=request.form,
                residents=_resident_options(),
                selected_ids=set(_selected_resident_ids(request.form)),
                next_code=_next_caregiver_code(),
            )

        return render_template(
            "admin/caregiver_credentials.html",
            caregiver=caregiver,
            temporary_password=data["password"],
            assigned=selected,
            reset=False,
        )

    return render_template(
        "admin/caregiver_form.html",
        caregiver=None,
        form={},
        residents=_resident_options(),
        selected_ids=set(),
        next_code=_next_caregiver_code(),
    )


@admin_bp.route("/caregivers/<int:user_id>")
@admin_required
def caregiver_detail(user_id):
    caregiver = _caregiver_or_404(user_id)
    assigned = (
        Resident.query.filter_by(assigned_caregiver_id=caregiver.id)
        .order_by(Resident.room_number.asc(), Resident.full_name.asc())
        .all()
    )
    today_schedules = []
    if assigned:
        today_schedules = (
            Schedule.query.filter(
                Schedule.resident_id.in_([resident.id for resident in assigned]),
                Schedule.scheduled_date == date.today(),
            )
            .order_by(Schedule.scheduled_time.asc())
            .all()
        )
    recent_logs = (
        AdministrationLog.query.filter_by(administered_by_id=caregiver.id)
        .order_by(AdministrationLog.administered_at.desc())
        .limit(8)
        .all()
    )
    counts = {
        "given": sum(1 for row in today_schedules if row.status == "given"),
        "missed": sum(1 for row in today_schedules if row.status == "missed"),
        "delayed": sum(1 for row in today_schedules if row.status == "delayed"),
        "pending": sum(1 for row in today_schedules if row.status == "scheduled"),
        "total": len(today_schedules),
    }
    return render_template(
        "admin/caregiver_detail.html",
        caregiver=caregiver,
        assigned=assigned,
        assigned_ids={resident.id for resident in assigned},
        residents=_resident_options(),
        today_counts=counts,
        recent_logs=recent_logs,
    )


@admin_bp.route("/caregivers/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def caregiver_edit(user_id):
    caregiver = _caregiver_or_404(user_id)
    if request.method == "POST":
        data, errors, _selected = _caregiver_payload(editing=caregiver)
        if errors:
            for message in errors:
                flash(message, "danger")
            return render_template(
                "admin/caregiver_form.html",
                caregiver=caregiver,
                form=request.form,
                residents=_resident_options(),
                selected_ids=set(),
                next_code=caregiver.display_code,
            )

        caregiver.full_name = data["full_name"]
        caregiver.username = data["username"]
        caregiver.email = data["email"]
        caregiver.phone = data["phone"]
        caregiver.joining_date = data["joining_date"]
        log_audit(
            "CAREGIVER_UPDATE",
            f"Caregiver details updated for {caregiver.full_name} "
            f"({caregiver.display_code}, username '{caregiver.username}').",
            commit=False,
        )
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("That username or email address is already in use.", "danger")
            return render_template(
                "admin/caregiver_form.html",
                caregiver=caregiver,
                form=request.form,
                residents=_resident_options(),
                selected_ids=set(),
                next_code=caregiver.display_code,
            )
        flash(f"{caregiver.full_name}'s details were updated.", "success")
        return redirect(url_for("admin.caregiver_detail", user_id=caregiver.id))

    return render_template(
        "admin/caregiver_form.html",
        caregiver=caregiver,
        form={},
        residents=_resident_options(),
        selected_ids=set(),
        next_code=caregiver.display_code,
    )


@admin_bp.route("/caregivers/<int:user_id>/reset-password", methods=["POST"])
@admin_required
def caregiver_reset_password(user_id):
    caregiver = _caregiver_or_404(user_id)
    temporary_password = _generate_temp_password()
    caregiver.set_password(temporary_password)
    caregiver.must_change_password = True
    caregiver.temp_password_issued_at = datetime.now()
    log_audit(
        "CAREGIVER_PASSWORD_RESET",
        f"Temporary password issued for {caregiver.full_name} "
        f"({caregiver.display_code}). Change required at next sign-in.",
        commit=False,
    )
    db.session.commit()
    return render_template(
        "admin/caregiver_credentials.html",
        caregiver=caregiver,
        temporary_password=temporary_password,
        assigned=caregiver.assigned_residents,
        reset=True,
    )


@admin_bp.route("/caregivers/<int:user_id>/assign", methods=["POST"])
@admin_required
def caregiver_assign(user_id):
    caregiver = _caregiver_or_404(user_id)
    wanted = set(_selected_resident_ids(request.form))
    selected = Resident.query.filter(Resident.id.in_(wanted)).all() if wanted else []

    added = []
    for resident in selected:
        if resident.assigned_caregiver_id != caregiver.id:
            resident.assigned_caregiver_id = caregiver.id
            added.append(resident.full_name)

    removed = []
    for resident in Resident.query.filter_by(assigned_caregiver_id=caregiver.id).all():
        if resident.id not in wanted:
            resident.assigned_caregiver_id = None
            removed.append(resident.full_name)

    detail = (
        f"Resident assignments for {caregiver.full_name} ({caregiver.display_code}): "
        f"{len(added)} added, {len(removed)} removed."
    )
    if added:
        detail += " Added: " + ", ".join(added[:6]) + ("." if len(added) <= 6 else ", …")
    if removed:
        detail += " Removed: " + ", ".join(removed[:6]) + ("." if len(removed) <= 6 else ", …")
    log_audit("CAREGIVER_ASSIGN_RESIDENTS", detail, commit=False)
    db.session.commit()

    total = Resident.query.filter_by(assigned_caregiver_id=caregiver.id).count()
    flash(
        f"Assignments saved — {caregiver.full_name} is now responsible for {total} resident(s).",
        "success",
    )
    return redirect(url_for("admin.caregiver_detail", user_id=caregiver.id) + "#assign-residents")


@admin_bp.route("/caregivers/<int:user_id>/toggle", methods=["POST"])
@admin_required
def caregiver_toggle(user_id):
    caregiver = _caregiver_or_404(user_id)
    caregiver.is_active = not caregiver.is_active
    log_audit(
        "CAREGIVER_ACCOUNT_TOGGLE",
        f"Caregiver account '{caregiver.username}' ({caregiver.display_code}) set to "
        f"{'active' if caregiver.is_active else 'deactivated'}.",
        commit=False,
    )
    db.session.commit()
    flash(
        f"{caregiver.full_name}'s account is now "
        f"{'active' if caregiver.is_active else 'deactivated'}.",
        "success" if caregiver.is_active else "info",
    )
    if request.form.get("return_to") == "profile":
        return redirect(url_for("admin.caregiver_detail", user_id=caregiver.id))
    return redirect(url_for("admin.caregivers"))

