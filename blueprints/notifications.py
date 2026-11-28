"""Notification centre API and emergency alert handling.

The browser polls these endpoints from any signed-in staff page. Medication due
reminders are derived from the real ``schedules`` table, while prescription,
missed-dose and emergency records are persisted so they can be acknowledged,
resolved and audited.
"""
from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, jsonify, redirect, request, url_for
from flask_login import current_user

from decorators import caregiver_required
from extensions import db
from models import AuditLog, EmergencyAlert, Notification, Resident, Schedule, User
from utils import escalation_minutes, expiring_batches, low_stock_batches, overdue_schedules, time_label

notifications_bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")


def _wants_json():
    return (
        request.headers.get("X-Requested-With") == "fetch"
        or "application/json" in (request.headers.get("Accept") or "")
    )


def _stamp(value):
    if not value:
        return "—"
    return value.strftime("%d %b %Y, %I:%M %p").replace(" 0", " ")


# --------------------------------------------------------------------------- #
# Emergency alerts
# --------------------------------------------------------------------------- #
def alert_payload(alert, now=None):
    now = now or datetime.now()
    return {
        "id": alert.id,
        "resident_name": alert.resident.full_name if alert.resident else "Resident",
        "resident_code": alert.resident.resident_code if alert.resident else "",
        "room": alert.resident.room_number if alert.resident else "",
        "message": alert.message,
        "status": alert.status,
        "status_label": alert.status_label,
        "created_at": alert.created_at.isoformat(timespec="seconds"),
        "created_at_label": _stamp(alert.created_at),
        "age_minutes": max(0, int((now - alert.created_at).total_seconds() // 60)),
        "escalated": bool(alert.escalated_at),
        "escalated_at_label": _stamp(alert.escalated_at) if alert.escalated_at else None,
        "escalated_to": alert.escalated_to.full_name if alert.escalated_to else None,
        "assigned_caregiver": (
            alert.assigned_caregiver.full_name if alert.assigned_caregiver else "Administrator"
        ),
        "requested_by": alert.requested_by.full_name if alert.requested_by else "Resident portal",
        "acknowledged_by": (
            alert.acknowledged_by.full_name if alert.acknowledged_by else None
        ),
        "acknowledged_at_label": _stamp(alert.acknowledged_at) if alert.acknowledged_at else None,
        "attended_by": alert.attended_by.full_name if alert.attended_by else None,
        "attended_at_label": _stamp(alert.attended_at) if alert.attended_at else None,
        "response_notes": alert.response_notes,
        "acknowledge_url": url_for(
            "notifications.emergency_acknowledge", alert_id=alert.id
        ),
        "attend_url": url_for("notifications.emergency_attend", alert_id=alert.id),
        "history_url": url_for("caregiver.notifications"),
    }


def can_action_alert(user, alert):
    if user.is_admin:
        return True
    if alert.assigned_caregiver_id == user.id:
        return True
    if alert.escalated_to_id == user.id:
        return True
    # An escalated alert is visible to the wider authorised staff pool, so any
    # caregiver on duty may acknowledge or attend it.
    return bool(alert.escalated_at)


def _visible_alerts(user):
    query = EmergencyAlert.query.filter(
        EmergencyAlert.status.in_(("pending", "acknowledged"))
    )
    if not user.is_admin:
        query = query.filter(
            db.or_(
                EmergencyAlert.assigned_caregiver_id == user.id,
                EmergencyAlert.escalated_to_id == user.id,
                EmergencyAlert.escalated_at.isnot(None),
            )
        )
    return query.order_by(EmergencyAlert.created_at.desc()).all()


def sweep_emergency_escalations(now=None):
    """Escalate unacknowledged alerts after the configurable timeout.

    Runs whenever staff poll the notification feed (or open the notification
    centre), so no separate worker is required. The alert stays open and audible;
    the administrator (or another caregiver when no administrator exists) is added
    as the escalation recipient and the event is written to the audit trail.
    """
    now = now or datetime.now()
    cutoff = now - timedelta(minutes=escalation_minutes())
    stale = (
        EmergencyAlert.query.filter(
            EmergencyAlert.status == "pending",
            EmergencyAlert.escalated_at.is_(None),
            EmergencyAlert.created_at <= cutoff,
        )
        .order_by(EmergencyAlert.created_at.asc())
        .all()
    )
    if not stale:
        return 0

    admin = (
        User.query.filter_by(role="admin", is_active=True)
        .order_by(User.id.asc())
        .first()
    )
    fallback_caregiver = (
        User.query.filter_by(role="caregiver", is_active=True)
        .order_by(User.id.asc())
        .first()
    )

    for alert in stale:
        target = admin or fallback_caregiver
        if target and target.id == alert.assigned_caregiver_id and not admin:
            target = (
                User.query.filter(
                    User.role == "caregiver",
                    User.is_active.is_(True),
                    User.id != alert.assigned_caregiver_id,
                )
                .order_by(User.id.asc())
                .first()
            ) or target
        alert.escalated_at = now
        alert.escalated_to_id = target.id if target else None
        db.session.add(
            AuditLog(
                user_id=None,
                action="EMERGENCY_ESCALATE",
                details=(
                    f"Emergency alert #{alert.id} for "
                    f"{alert.resident.full_name if alert.resident else 'resident'} was not "
                    f"acknowledged within {escalation_minutes()} minute(s); escalated to "
                    f"{target.full_name if target else 'no available staff'}."
                ),
                timestamp=now,
            )
        )
    db.session.commit()
    return len(stale)


@notifications_bp.route("/emergency/<int:alert_id>/acknowledge", methods=["POST"])
@caregiver_required
def emergency_acknowledge(alert_id):
    alert = db.get_or_404(EmergencyAlert, alert_id)
    if not can_action_alert(current_user, alert):
        abort(403)

    now = datetime.now()
    if alert.status == "pending":
        alert.status = "acknowledged"
        alert.acknowledged_at = now
        alert.acknowledged_by_id = current_user.id
        db.session.add(
            AuditLog(
                user_id=current_user.id,
                action="EMERGENCY_ACKNOWLEDGE",
                details=(
                    f"{current_user.full_name} acknowledged emergency alert #{alert.id} for "
                    f"{alert.resident.full_name} (Room {alert.resident.room_number})."
                ),
                timestamp=now,
            )
        )
        db.session.commit()
        message = "Emergency alert acknowledged. The alert sound has stopped."
    else:
        message = f"This alert is already marked {alert.status_label.lower()}."

    if _wants_json():
        return jsonify(
            {
                "ok": True,
                "message": message,
                "alert": alert_payload(alert, now),
            }
        )
    flash(message, "success")
    return redirect(url_for("caregiver.notifications"))


@notifications_bp.route("/emergency/<int:alert_id>/attend", methods=["POST"])
@caregiver_required
def emergency_attend(alert_id):
    alert = db.get_or_404(EmergencyAlert, alert_id)
    if not can_action_alert(current_user, alert):
        abort(403)

    notes = (request.form.get("response_notes") or "").strip()
    if not notes:
        message = "Add a short note describing the response before marking the alert attended."
        if _wants_json():
            return jsonify({"ok": False, "message": message}), 400
        flash(message, "danger")
        return redirect(url_for("caregiver.notifications"))

    now = datetime.now()
    alert.status = "attended"
    alert.attended_at = now
    alert.attended_by_id = current_user.id
    alert.response_notes = notes
    if not alert.acknowledged_at:
        alert.acknowledged_at = now
        alert.acknowledged_by_id = current_user.id
    db.session.add(
        AuditLog(
            user_id=current_user.id,
            action="EMERGENCY_ATTEND",
            details=(
                f"{current_user.full_name} attended emergency alert #{alert.id} for "
                f"{alert.resident.full_name} (Room {alert.resident.room_number}). "
                f"Response: {notes}"
            ),
            timestamp=now,
        )
    )
    db.session.commit()
    message = "Emergency alert marked attended and the response was saved."

    if _wants_json():
        return jsonify({"ok": True, "message": message, "alert": alert_payload(alert, now)})
    flash(message, "success")
    return redirect(url_for("caregiver.notifications"))


# --------------------------------------------------------------------------- #
# Persisted staff notifications
# --------------------------------------------------------------------------- #
def _visible_notifications(user, statuses=("pending", "acknowledged")):
    query = Notification.query
    if statuses:
        query = query.filter(Notification.status.in_(statuses))
    query = query.filter(
        db.or_(Notification.user_id.is_(None), Notification.user_id == user.id)
    )
    if not user.is_admin:
        query = query.filter(
            db.or_(
                Notification.resident_id.is_(None),
                Notification.resident.has(Resident.assigned_caregiver_id == user.id),
            )
        )
    return query


def alert_history(user, limit=40):
    """Every emergency record this staff member is authorised to review."""
    query = EmergencyAlert.query
    if not user.is_admin:
        query = query.filter(
            db.or_(
                EmergencyAlert.assigned_caregiver_id == user.id,
                EmergencyAlert.escalated_to_id == user.id,
                EmergencyAlert.escalated_at.isnot(None),
            )
        )
    return query.order_by(EmergencyAlert.created_at.desc()).limit(limit).all()


def notification_history(user, limit=60):
    return (
        _visible_notifications(user, statuses=None)
        .order_by(Notification.created_at.desc())
        .limit(limit)
        .all()
    )


def notification_payload(note):
    return {
        "id": note.id,
        "kind": note.kind,
        "title": note.title,
        "message": note.message,
        "priority": note.priority,
        "status": note.status,
        "status_label": note.status_label,
        "created_at_label": _stamp(note.created_at),
        "resident_name": note.resident.full_name if note.resident else None,
        "room": note.resident.room_number if note.resident else None,
        "link_url": note.link_url,
        "acknowledge_url": url_for(
            "notifications.notification_acknowledge", notification_id=note.id
        ),
        "resolve_url": url_for(
            "notifications.notification_resolve", notification_id=note.id
        ),
    }


def _can_action_notification(user, note):
    if note.user_id is not None and note.user_id != user.id:
        return False
    if note.resident_id is not None and user.is_caregiver:
        return (
            note.resident is not None
            and note.resident.assigned_caregiver_id == user.id
        )
    return True


@notifications_bp.route("/<int:notification_id>/acknowledge", methods=["POST"])
@caregiver_required
def notification_acknowledge(notification_id):
    note = db.get_or_404(Notification, notification_id)
    if not _can_action_notification(current_user, note):
        abort(403)
    if note.status == "pending":
        note.status = "acknowledged"
        note.acknowledged_at = datetime.now()
        note.acknowledged_by_id = current_user.id
        db.session.commit()
        message = "Notification acknowledged."
    else:
        message = f"This notification is already {note.status_label.lower()}."
    if _wants_json():
        return jsonify({"ok": True, "message": message})
    flash(message, "success")
    return redirect(url_for("caregiver.notifications"))


@notifications_bp.route("/<int:notification_id>/resolve", methods=["POST"])
@caregiver_required
def notification_resolve(notification_id):
    note = db.get_or_404(Notification, notification_id)
    if not _can_action_notification(current_user, note):
        abort(403)
    now = datetime.now()
    note.status = "resolved"
    note.resolved_at = now
    note.resolved_by_id = current_user.id
    if not note.acknowledged_at:
        note.acknowledged_at = now
        note.acknowledged_by_id = current_user.id
    db.session.commit()
    message = "Notification marked resolved."
    if _wants_json():
        return jsonify({"ok": True, "message": message})
    flash(message, "success")
    return redirect(url_for("caregiver.notifications"))


# --------------------------------------------------------------------------- #
# Combined staff feed
# --------------------------------------------------------------------------- #
def staff_feed_data(user):
    """Everything the notification panel needs for the signed-in staff member."""
    now = datetime.now()
    sweep_emergency_escalations(now)

    alerts = _visible_alerts(user)
    notes = (
        _visible_notifications(user)
        .order_by(Notification.created_at.desc())
        .limit(12)
        .all()
    )
    low_stock = low_stock_batches()[:5]
    expiring = expiring_batches(days=30)[:5]
    overdue = overdue_schedules()

    pending_alerts = [a for a in alerts if a.status == "pending"]
    payload_alerts = [alert_payload(a, now) for a in alerts]

    watch = []
    for batch in low_stock:
        watch.append(
            {
                "kind": "low_stock",
                "title": f"{batch.medicine.name} stock low",
                "message": (
                    f"Batch {batch.batch_number}: {batch.current_quantity:g} "
                    f"{batch.medicine.unit} left (minimum {batch.min_threshold:g})."
                ),
                "link_url": url_for("inventory.index", status="low"),
            }
        )
    for batch in expiring:
        watch.append(
            {
                "kind": "expiry",
                "title": f"{batch.medicine.name} expiring soon",
                "message": (
                    f"Batch {batch.batch_number} expires "
                    f"{batch.expiry_date.strftime('%d %b %Y')}."
                ),
                "link_url": url_for("inventory.index", status="expiring"),
            }
        )

    return {
        "server_time": now.isoformat(timespec="seconds"),
        "escalation_minutes": escalation_minutes(),
        "alerts": payload_alerts,
        "notifications": [notification_payload(n) for n in notes],
        "watch": watch[:6],
        "summary": {
            "emergency": len(alerts),
            "emergency_pending": len(pending_alerts),
            "notifications": sum(1 for n in notes if n.status == "pending"),
            "overdue": len(overdue),
            "low_stock": len(low_stock),
            "expiring": len(expiring),
        },
        "urls": {
            "all": url_for("caregiver.notifications"),
            "doses": url_for("caregiver.doses", shift="all"),
            "inventory": url_for("inventory.index"),
        },
    }


@notifications_bp.route("/feed")
@caregiver_required
def feed():
    data = staff_feed_data(current_user)
    response = jsonify({"ok": True, **data})
    response.headers["Cache-Control"] = "no-store"
    return response


@notifications_bp.route("/due")
@caregiver_required
def due_doses():
    """Today's due, unactioned doses for the medication reminder cards."""
    now = datetime.now()
    schedules = (
        Schedule.query.filter(
            Schedule.scheduled_date == date.today(),
            Schedule.status == "scheduled",
        )
        .order_by(Schedule.scheduled_time.asc(), Schedule.id.asc())
        .all()
    )

    doses = []
    for schedule in schedules:
        moment = schedule.scheduled_datetime
        if moment > now:
            continue
        resident = schedule.resident
        if resident is None or not resident.is_active:
            continue

        prescription = schedule.prescription
        doses.append(
            {
                "id": schedule.id,
                "resident_name": resident.full_name,
                "resident_code": resident.resident_code,
                "room": resident.room_number,
                "medicine": schedule.medicine.name,
                "dosage": prescription.dosage if prescription else "",
                "scheduled_time_label": time_label(schedule.scheduled_time),
                "scheduled_at": moment.isoformat(timespec="minutes"),
                "minutes_overdue": int((now - moment).total_seconds() // 60),
                "action_url": url_for(
                    "caregiver.doses",
                    date=schedule.scheduled_date.isoformat(),
                    resident_id=resident.id,
                ),
            }
        )

    response = jsonify({"ok": True, "doses": doses})
    response.headers["Cache-Control"] = "no-store"
    return response
