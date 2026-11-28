"""Resident & family portal.

Family members sign in with their own account and are linked to existing resident
records through ``ResidentAccess``; resident profiles are never duplicated. Every
route re-checks access so one family can never read another resident's data.

The portal is read-only for clinical records: prescriptions uploaded here are held
for caregiver/administrator review and never change schedules or dosages.
"""
import os
import secrets
from datetime import date, datetime, timedelta

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required

from blueprints.notifications import alert_payload, sweep_emergency_escalations
from decorators import caregiver_required
from extensions import db
from models import (
    AdministrationLog,
    EmergencyAlert,
    Medicine,
    Notification,
    PrescriptionDocument,
    Resident,
    ResidentAccess,
    Schedule,
    User,
)
from utils import compliance_snapshot, escalation_minutes, log_audit

resident_bp = Blueprint("resident", __name__, url_prefix="/resident")

ALLOWED_DOCUMENT_TYPES = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
}
MAGIC_SIGNATURES = (
    (b"%PDF-", "pdf", "application/pdf"),
    (b"\xff\xd8\xff", "jpg", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "png", "image/png"),
)
HISTORY_PERIODS = {
    "daily": ("Today", 0),
    "weekly": ("Last 7 days", 6),
    "monthly": ("Last 30 days", 29),
}


# --------------------------------------------------------------------------- #
# Access helpers
# --------------------------------------------------------------------------- #
def visible_residents(user):
    """Residents a user may open the resident dashboard for."""
    if user.is_admin:
        return (
            Resident.query.filter_by(is_active=True)
            .order_by(Resident.room_number.asc(), Resident.full_name.asc())
            .all()
        )
    if user.is_caregiver:
        return (
            Resident.query.filter_by(assigned_caregiver_id=user.id, is_active=True)
            .order_by(Resident.room_number.asc(), Resident.full_name.asc())
            .all()
        )
    return user.accessible_residents


def access_grant(user, resident):
    if not getattr(user, "is_family", False):
        return None
    return ResidentAccess.query.filter_by(user_id=user.id, resident_id=resident.id).first()


def can_view_resident(user, resident):
    if resident is None:
        return False
    if user.is_admin:
        return True
    if user.is_caregiver:
        return resident.assigned_caregiver_id == user.id
    if user.is_family:
        return access_grant(user, resident) is not None
    return False


def can_request_emergency(user, resident):
    """Only residents (through their family portal) may initiate an alert."""
    return bool(
        getattr(user, "is_family", False)
        and resident is not None
        and access_grant(user, resident) is not None
    )


def can_upload_for(user, resident):
    if user.is_admin:
        return True
    grant = access_grant(user, resident)
    return bool(grant and grant.can_upload)


def can_review_for(user, resident):
    """Clinical verification stays with the administrator or assigned caregiver."""
    if user.is_admin:
        return True
    return user.is_caregiver and resident.assigned_caregiver_id == user.id


def _load_resident(resident_id):
    resident = db.session.get(Resident, resident_id)
    if resident is None:
        abort(404)
    if not can_view_resident(current_user, resident):
        abort(403)
    return resident


def _wants_json():
    return (
        request.headers.get("X-Requested-With") == "fetch"
        or "application/json" in (request.headers.get("Accept") or "")
    )


def _safe_next(value, fallback):
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return fallback


# --------------------------------------------------------------------------- #
# Portal entry & dashboard
# --------------------------------------------------------------------------- #
@resident_bp.route("/")
@login_required
def index():
    residents = visible_residents(current_user)
    if len(residents) == 1:
        return redirect(url_for("resident.dashboard", resident_id=residents[0].id))
    if current_user.is_family and not residents:
        return render_template("resident/no_access.html")
    return render_template(
        "resident/select.html",
        residents=residents,
        is_family=current_user.is_family,
    )


@resident_bp.route("/<int:resident_id>/")
@login_required
def dashboard(resident_id):
    resident = _load_resident(resident_id)
    now = datetime.now()
    today = date.today()

    schedules = (
        Schedule.query.filter(
            Schedule.resident_id == resident.id, Schedule.scheduled_date == today
        )
        .order_by(Schedule.scheduled_time.asc(), Schedule.id.asc())
        .all()
    )
    given_today = [s for s in schedules if s.status == "given"]
    missed_today = [s for s in schedules if s.status == "missed"]
    delayed_today = [s for s in schedules if s.status == "delayed"]
    overdue = [s for s in schedules if s.is_overdue]
    pending = [s for s in schedules if s.status == "scheduled"]
    upcoming = [s for s in pending if s.scheduled_datetime >= now]
    taken = [s for s in schedules if s.status == "given" and s.administration_log]

    if overdue:
        overall_status = "Needs attention"
        overall_tone = "danger"
        overall_note = f"{len(overdue)} dose(s) are overdue right now."
    elif missed_today:
        overall_status = "Missed doses today"
        overall_tone = "warning"
        overall_note = f"{len(missed_today)} dose(s) were recorded as missed."
    elif pending:
        overall_status = "On track"
        overall_tone = "success"
        overall_note = f"{len(pending)} dose(s) still to be recorded today."
    elif schedules:
        overall_status = "All doses recorded"
        overall_tone = "success"
        overall_note = "Every dose scheduled for today has an outcome."
    else:
        overall_status = "No doses today"
        overall_tone = "neutral"
        overall_note = "No medication is scheduled for today."

    recent_logs = (
        AdministrationLog.query.join(Schedule, AdministrationLog.schedule_id == Schedule.id)
        .filter(Schedule.resident_id == resident.id)
        .order_by(AdministrationLog.administered_at.desc())
        .limit(6)
        .all()
    )
    recent_notifications = (
        Notification.query.filter_by(resident_id=resident.id)
        .order_by(Notification.created_at.desc())
        .limit(5)
        .all()
    )
    recent_alerts = (
        EmergencyAlert.query.filter_by(resident_id=resident.id)
        .order_by(EmergencyAlert.created_at.desc())
        .limit(4)
        .all()
    )
    open_alert = next((a for a in recent_alerts if a.status == "pending"), None)
    active_prescriptions = resident.active_prescriptions
    documents = (
        PrescriptionDocument.query.filter_by(resident_id=resident.id)
        .order_by(PrescriptionDocument.uploaded_at.desc())
        .all()
    )

    adherence = compliance_snapshot(
        today - timedelta(days=6), today, resident_id=resident.id
    )

    return render_template(
        "resident/dashboard.html",
        resident=resident,
        schedules=schedules,
        given_today=given_today,
        missed_today=missed_today,
        delayed_today=delayed_today,
        pending=pending,
        overdue=overdue,
        upcoming=upcoming,
        taken=taken,
        active_prescriptions=active_prescriptions,
        recent_logs=recent_logs,
        recent_notifications=recent_notifications,
        recent_alerts=recent_alerts,
        open_alert=open_alert,
        documents=documents,
        adherence=adherence,
        overall_status=overall_status,
        overall_tone=overall_tone,
        overall_note=overall_note,
        can_upload=can_upload_for(current_user, resident),
        can_review=can_review_for(current_user, resident),
        is_family_view=current_user.is_family,
        today=today,
        now=now,
    )


# --------------------------------------------------------------------------- #
# Prescription documents
# --------------------------------------------------------------------------- #
@resident_bp.route("/<int:resident_id>/prescriptions")
@login_required
def prescriptions(resident_id):
    resident = _load_resident(resident_id)
    documents = (
        PrescriptionDocument.query.filter_by(resident_id=resident.id)
        .order_by(PrescriptionDocument.uploaded_at.desc())
        .all()
    )
    return render_template(
        "resident/prescriptions.html",
        resident=resident,
        documents=documents,
        can_upload=can_upload_for(current_user, resident),
        can_review=can_review_for(current_user, resident),
        max_mb=round(current_app.config.get("PRESCRIPTION_MAX_BYTES", 10 * 1024 * 1024) / (1024 * 1024)),
    )


def _inspect_upload(file_storage):
    """Validate type by extension *and* file signature. Returns (meta, error)."""
    if file_storage is None or not (file_storage.filename or "").strip():
        return None, "Choose a PDF, JPG or PNG prescription file to upload."

    original = os.path.basename(file_storage.filename)
    extension = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if extension not in ALLOWED_DOCUMENT_TYPES:
        return None, "Only PDF, JPG and PNG files are accepted."

    header = file_storage.stream.read(16)
    file_storage.stream.seek(0)
    detected = None
    for signature, kind, mime in MAGIC_SIGNATURES:
        if header.startswith(signature):
            detected = (kind, mime)
            break
    if detected is None:
        return None, "That file is not a valid PDF, JPG or PNG document."
    if (extension == "jpeg" and detected[0] != "jpg") or (
        extension != "jpeg" and extension != detected[0]
    ):
        return None, "The file extension does not match its contents. Please re-export and retry."

    file_storage.stream.seek(0, os.SEEK_END)
    size = file_storage.stream.tell()
    file_storage.stream.seek(0)
    limit = current_app.config.get("PRESCRIPTION_MAX_BYTES", 10 * 1024 * 1024)
    if size <= 0:
        return None, "The selected file is empty."
    if size > limit:
        return None, f"The file is larger than {limit // (1024 * 1024)} MB."

    canonical = "jpg" if detected[0] == "jpg" else detected[0]
    return {
        "extension": canonical,
        "mime": detected[1],
        "size": size,
        "original": original[:255],
    }, None


def _resident_folder(resident_id):
    folder = os.path.join(
        current_app.config["PRESCRIPTION_UPLOAD_FOLDER"], str(resident_id)
    )
    os.makedirs(folder, exist_ok=True)
    return folder


def _store_upload(resident_id, file_storage, meta):
    folder = _resident_folder(resident_id)
    stored_name = f"{secrets.token_hex(16)}.{meta['extension']}"
    file_storage.save(os.path.join(folder, stored_name))
    return stored_name


def _delete_upload(resident_id, stored_name):
    if not stored_name:
        return
    folder = _resident_folder(resident_id)
    target = os.path.join(folder, os.path.basename(stored_name))
    try:
        if os.path.isfile(target):
            os.remove(target)
    except OSError:  # pragma: no cover - best effort cleanup
        current_app.logger.warning("Could not remove prescription file %s", target)


def _notify_upload(document):
    resident = document.resident
    uploader = document.uploaded_by
    db.session.add(
        Notification(
            kind="prescription_upload",
            title="New prescription uploaded",
            message=(
                f"{uploader.full_name if uploader else 'A family member'} uploaded "
                f"'{document.title}' for {resident.full_name} (Room {resident.room_number}). "
                "A caregiver must review it before medication records change."
            ),
            priority="normal",
            resident_id=resident.id,
            related_id=document.id,
            link_url=url_for("resident.prescriptions", resident_id=resident.id),
        )
    )


@resident_bp.route("/<int:resident_id>/prescriptions/upload", methods=["POST"])
@login_required
def upload_prescription(resident_id):
    resident = _load_resident(resident_id)
    if not can_upload_for(current_user, resident):
        abort(403)

    title = (request.form.get("title") or "").strip()
    description = (request.form.get("description") or "").strip()
    errors = []
    if not title:
        errors.append("Give the prescription a short title (for example 'Cardiology review - November').")
    elif len(title) > 160:
        errors.append("The title must be 160 characters or fewer.")

    meta, error = _inspect_upload(request.files.get("document"))
    if error:
        errors.append(error)

    if errors:
        for message in errors:
            flash(message, "danger")
        return redirect(url_for("resident.prescriptions", resident_id=resident.id))

    stored_name = _store_upload(resident.id, request.files["document"], meta)
    document = PrescriptionDocument(
        resident_id=resident.id,
        uploaded_by_id=current_user.id,
        title=title,
        description=description or None,
        original_filename=meta["original"],
        stored_name=stored_name,
        mime_type=meta["mime"],
        size_bytes=meta["size"],
        review_status="pending",
    )
    db.session.add(document)
    db.session.flush()
    _notify_upload(document)
    log_audit(
        "PRESCRIPTION_UPLOAD",
        f"{current_user.full_name} uploaded '{title}' for {resident.full_name} "
        f"({resident.resident_code}); awaiting clinical review.",
        commit=False,
    )
    db.session.commit()
    flash(
        "Prescription uploaded. A caregiver or administrator must verify it before any "
        "medication record changes.",
        "success",
    )
    return redirect(url_for("resident.prescriptions", resident_id=resident.id))


@resident_bp.route("/documents/<int:document_id>/replace", methods=["POST"])
@login_required
def replace_document(document_id):
    document = db.get_or_404(PrescriptionDocument, document_id)
    resident = document.resident
    if not can_upload_for(current_user, resident):
        abort(403)
    if not (current_user.is_admin or document.uploaded_by_id == current_user.id):
        abort(403)

    meta, error = _inspect_upload(request.files.get("document"))
    if error:
        flash(error, "danger")
        return redirect(url_for("resident.prescriptions", resident_id=resident.id))

    title = (request.form.get("title") or "").strip() or document.title
    if len(title) > 160:
        flash("The title must be 160 characters or fewer.", "danger")
        return redirect(url_for("resident.prescriptions", resident_id=resident.id))

    previous = document.stored_name
    document.stored_name = _store_upload(resident.id, request.files["document"], meta)
    document.original_filename = meta["original"]
    document.mime_type = meta["mime"]
    document.size_bytes = meta["size"]
    document.title = title
    document.description = (request.form.get("description") or "").strip() or document.description
    document.uploaded_by_id = current_user.id
    document.uploaded_at = datetime.now()
    document.review_status = "pending"
    document.reviewed_by_id = None
    document.reviewed_at = None
    document.review_notes = None
    _delete_upload(resident.id, previous)
    _notify_upload(document)
    log_audit(
        "PRESCRIPTION_REPLACE",
        f"{current_user.full_name} replaced document '{document.title}' for "
        f"{resident.full_name}; review reset to pending.",
        commit=False,
    )
    db.session.commit()
    flash("Prescription document replaced and sent back for review.", "success")
    return redirect(url_for("resident.prescriptions", resident_id=resident.id))


@resident_bp.route("/documents/<int:document_id>/delete", methods=["POST"])
@login_required
def delete_document(document_id):
    document = db.get_or_404(PrescriptionDocument, document_id)
    resident = document.resident
    if not can_view_resident(current_user, resident):
        abort(403)
    if not (
        current_user.is_admin
        or (
            document.uploaded_by_id == current_user.id
            and can_upload_for(current_user, resident)
        )
    ):
        abort(403)

    label = document.title
    stored_name = document.stored_name
    Notification.query.filter_by(kind="prescription_upload", related_id=document.id).delete(
        synchronize_session=False
    )
    db.session.delete(document)
    db.session.flush()
    _delete_upload(resident.id, stored_name)
    log_audit(
        "PRESCRIPTION_DELETE_DOCUMENT",
        f"{current_user.full_name} removed uploaded prescription '{label}' for "
        f"{resident.full_name}.",
        commit=False,
    )
    db.session.commit()
    flash("Prescription document removed.", "success")
    return redirect(url_for("resident.prescriptions", resident_id=resident.id))


@resident_bp.route("/documents/<int:document_id>/file")
@login_required
def download_document(document_id):
    document = db.get_or_404(PrescriptionDocument, document_id)
    resident = document.resident
    if not can_view_resident(current_user, resident):
        abort(403)
    folder = _resident_folder(resident.id)
    if not os.path.isfile(os.path.join(folder, os.path.basename(document.stored_name))):
        abort(404)
    response = send_from_directory(
        folder,
        os.path.basename(document.stored_name),
        mimetype=document.mime_type,
        as_attachment=request.args.get("download") == "1",
        download_name=document.original_filename or document.stored_name,
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@resident_bp.route("/documents/<int:document_id>/review", methods=["POST"])
@caregiver_required
def review_document(document_id):
    document = db.get_or_404(PrescriptionDocument, document_id)
    resident = document.resident
    if not can_review_for(current_user, resident):
        abort(403)

    decision = request.form.get("status")
    if decision not in ("verified", "rejected"):
        flash("Choose whether to verify or reject this document.", "danger")
        return redirect(
            _safe_next(
                request.form.get("next"),
                url_for("resident.prescriptions", resident_id=resident.id),
            )
        )

    document.review_status = decision
    document.reviewed_by_id = current_user.id
    document.reviewed_at = datetime.now()
    document.review_notes = (request.form.get("review_notes") or "").strip() or None

    Notification.query.filter_by(
        kind="prescription_upload", related_id=document.id
    ).update(
        {
            "status": "resolved",
            "resolved_at": datetime.now(),
            "resolved_by_id": current_user.id,
        },
        synchronize_session=False,
    )

    log_audit(
        "PRESCRIPTION_REVIEW",
        f"{current_user.full_name} marked uploaded prescription '{document.title}' "
        f"for {resident.full_name} as {decision}. Medication records were not changed.",
        commit=False,
    )
    db.session.commit()
    flash(
        f"Document marked {decision}. No medication schedule was changed - update the "
        "prescription separately if the doctor's order has changed.",
        "success" if decision == "verified" else "warning",
    )
    return redirect(
        _safe_next(
            request.form.get("next"),
            url_for("resident.prescriptions", resident_id=resident.id),
        )
    )


# --------------------------------------------------------------------------- #
# Medication history (read-only for family)
# --------------------------------------------------------------------------- #
@resident_bp.route("/<int:resident_id>/history")
@login_required
def history(resident_id):
    resident = _load_resident(resident_id)
    period = request.args.get("period") or "weekly"
    if period not in HISTORY_PERIODS:
        period = "weekly"
    status_filter = request.args.get("status") or "all"
    if status_filter not in ("all", "given", "missed", "delayed", "scheduled"):
        status_filter = "all"
    query_text = (request.args.get("q") or "").strip()

    today = date.today()
    period_label, days_back = HISTORY_PERIODS[period]
    start = today - timedelta(days=days_back)
    end = today

    base = Schedule.query.filter(
        Schedule.resident_id == resident.id,
        Schedule.scheduled_date >= start,
        Schedule.scheduled_date <= end,
    )
    all_rows = base.all()
    counts = {
        "given": sum(1 for s in all_rows if s.status == "given"),
        "missed": sum(1 for s in all_rows if s.status == "missed"),
        "delayed": sum(1 for s in all_rows if s.status == "delayed"),
        "scheduled": sum(1 for s in all_rows if s.status == "scheduled"),
        "total": len(all_rows),
    }

    query = base
    if status_filter != "all":
        query = query.filter(Schedule.status == status_filter)
    if query_text:
        like = f"%{query_text}%"
        query = query.filter(
            db.or_(
                Schedule.medicine.has(Medicine.name.ilike(like)),
                Schedule.medicine.has(Medicine.generic_name.ilike(like)),
            )
        )
    rows = (
        query.order_by(Schedule.scheduled_date.desc(), Schedule.scheduled_time.desc())
        .limit(400)
        .all()
    )

    return render_template(
        "resident/history.html",
        resident=resident,
        rows=rows,
        counts=counts,
        period=period,
        period_label=period_label,
        period_days=days_back + 1,
        status_filter=status_filter,
        q=query_text,
        start=start,
        end=end,
        is_family_view=current_user.is_family,
    )


# --------------------------------------------------------------------------- #
# Emergency call button
# --------------------------------------------------------------------------- #
@resident_bp.route("/<int:resident_id>/emergency", methods=["POST"])
@login_required
def emergency(resident_id):
    # Staff may receive, acknowledge and manage alerts from their own dashboards,
    # but they must never be able to initiate one from the resident button/API.
    if not current_user.is_family:
        message = (
            "Only a resident or an authorised family member can request "
            "emergency assistance."
        )
        if _wants_json():
            return jsonify({"ok": False, "message": message}), 403
        abort(403)

    resident = _load_resident(resident_id)
    if not can_request_emergency(current_user, resident):
        abort(403)

    now = datetime.now()
    window = current_app.config.get("EMERGENCY_DUPLICATE_WINDOW_SECONDS", 120)
    recent = (
        EmergencyAlert.query.filter(
            EmergencyAlert.resident_id == resident.id,
            EmergencyAlert.created_at >= now - timedelta(seconds=window),
            EmergencyAlert.status.in_(("pending", "acknowledged")),
        )
        .order_by(EmergencyAlert.created_at.desc())
        .first()
    )
    if recent:
        return (
            jsonify(
                {
                    "ok": False,
                    "message": (
                        "A caregiver was already alerted moments ago. Please stay with the "
                        "resident; the alert is still active."
                    ),
                    "alert": alert_payload(recent, now),
                }
            ),
            409,
        )

    caregiver = resident.caregiver
    message = (
        f"Resident {resident.full_name} in Room {resident.room_number} is not feeling well "
        "and is requesting assistance. Please attend immediately."
    )
    alert = EmergencyAlert(
        resident_id=resident.id,
        requested_by_id=current_user.id,
        assigned_caregiver_id=caregiver.id if caregiver else None,
        message=message,
        status="pending",
        created_at=now,
    )
    if caregiver is None:
        admin = (
            User.query.filter_by(role="admin", is_active=True)
            .order_by(User.id.asc())
            .first()
        )
        if admin:
            alert.escalated_at = now
            alert.escalated_to_id = admin.id
    db.session.add(alert)
    db.session.flush()
    log_audit(
        "EMERGENCY_REQUEST",
        f"{current_user.full_name} raised an emergency alert for {resident.full_name} "
        f"(Room {resident.room_number}); assigned caregiver: "
        f"{caregiver.full_name if caregiver else 'administrator'}.",
        commit=False,
    )
    db.session.commit()
    sweep_emergency_escalations(now)

    return jsonify(
        {
            "ok": True,
            "message": (
                f"{caregiver.full_name if caregiver else 'The administrator'} has been alerted. "
                "Please stay with the resident."
            ),
            "alert": alert_payload(alert, now),
        }
    )


@resident_bp.route("/<int:resident_id>/alerts")
@login_required
def alerts(resident_id):
    """Family-facing status feed for the resident's recent emergency requests."""
    resident = _load_resident(resident_id)
    now = datetime.now()
    rows = (
        EmergencyAlert.query.filter_by(resident_id=resident.id)
        .order_by(EmergencyAlert.created_at.desc())
        .limit(5)
        .all()
    )
    response = jsonify({"ok": True, "alerts": [alert_payload(row, now) for row in rows]})
    response.headers["Cache-Control"] = "no-store"
    return response
