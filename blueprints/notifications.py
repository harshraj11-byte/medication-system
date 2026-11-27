"""Dose due notification API.

The browser polls this endpoint so a caregiver keeps receiving reminders while
working anywhere in the application. It reads the real ``schedules`` table and
only reports today's doses that are still waiting for an outcome, which means a
dose disappears from the feed the moment it is marked given, missed or delayed.
"""
from datetime import date, datetime

from flask import Blueprint, jsonify, url_for
from flask_login import login_required

from models import Schedule
from utils import time_label

notifications_bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")


@notifications_bp.route("/due")
@login_required
def due_doses():
    """Return today's due, unactioned doses ordered by scheduled time."""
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
