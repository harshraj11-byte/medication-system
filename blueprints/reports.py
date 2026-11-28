"""Reports: compliance summaries, CSV exports, printable sheets, shift handover."""
import csv
import io
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, render_template, request
from decorators import caregiver_required

from models import AdministrationLog, Resident, Schedule
from utils import compliance_snapshot, handover_items

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")

MAX_RANGE_DAYS = 92


def _parse_date(value, fallback):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return fallback


def _range():
    today = date.today()
    start = _parse_date(request.args.get("start"), today - timedelta(days=6))
    end = _parse_date(request.args.get("end"), today)
    if end < start:
        start, end = end, start
    if (end - start).days > MAX_RANGE_DAYS:
        start = end - timedelta(days=MAX_RANGE_DAYS)
    resident_id = request.args.get("resident_id", type=int)
    return start, end, resident_id


def _report_context():
    start, end, resident_id = _range()
    residents = Resident.query.order_by(Resident.full_name.asc()).all()
    selected = next((r for r in residents if r.id == resident_id), None)

    snapshot = compliance_snapshot(start, end, resident_id=resident_id)
    per_resident = []
    for resident in residents:
        if not resident.is_active and resident.id != resident_id:
            continue
        row = compliance_snapshot(start, end, resident_id=resident.id)
        row["resident"] = resident
        per_resident.append(row)

    daily = []
    day = start
    while day <= end:
        row = compliance_snapshot(day, day, resident_id=resident_id)
        row["label"] = day.strftime("%a %d %b")
        daily.append(row)
        day += timedelta(days=1)

    # The trend follows the selected report range so the chart matches the tables.
    trend = [
        {
            "date": row["start_date"],
            "label": row["start_date"].strftime("%d %b"),
            "rate": row["rate"],
        }
        for row in daily
    ]

    return {
        "start": start,
        "end": end,
        "resident_id": resident_id,
        "resident": selected,
        "residents": residents,
        "snapshot": snapshot,
        "per_resident": per_resident,
        "daily": daily,
        "trend": trend,
        "trend_labels": [row["label"] for row in trend],
        "trend_rates": [row["rate"] for row in trend],
        "generated_at": datetime.now(),
    }


@reports_bp.route("/")
@caregiver_required
def index():
    return render_template("reports/index.html", **_report_context())


@reports_bp.route("/print")
@caregiver_required
def print_view():
    return render_template("reports/print.html", **_report_context())


@reports_bp.route("/handover")
@caregiver_required
def handover():
    hours = request.args.get("hours", type=int) or 12
    hours = max(1, min(hours, 48))
    data = handover_items(hours)
    return render_template("reports/handover.html", **data, generated_at=datetime.now())


def _csv_response(rows, filename):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerows(rows)
    payload = "\ufeff" + buffer.getvalue()
    return Response(
        payload,
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@reports_bp.route("/export.csv")
@caregiver_required
def export_csv():
    kind = request.args.get("kind") or "summary"
    start, end, resident_id = _range()
    stamp = f"{start.isoformat()}_to_{end.isoformat()}"

    if kind == "doses":
        rows = [
            [
                "Date",
                "Scheduled time",
                "Resident code",
                "Resident",
                "Room",
                "Medicine",
                "Dosage",
                "Status",
                "Recorded at",
                "Recorded by",
                "Vitals",
                "Reason / remarks",
            ]
        ]
        query = (
            Schedule.query.filter(
                Schedule.scheduled_date >= start, Schedule.scheduled_date <= end
            )
            .order_by(Schedule.scheduled_date.asc(), Schedule.scheduled_time.asc())
        )
        if resident_id:
            query = query.filter(Schedule.resident_id == resident_id)
        for sched in query.all():
            log = sched.administration_log
            rows.append(
                [
                    sched.scheduled_date.isoformat(),
                    sched.scheduled_time.strftime("%H:%M"),
                    sched.resident.resident_code,
                    sched.resident.full_name,
                    sched.resident.room_number,
                    sched.medicine.name,
                    sched.prescription.dosage,
                    sched.status_key,
                    log.administered_at.strftime("%Y-%m-%d %H:%M") if log else "",
                    log.administered_by.full_name if log and log.administered_by else "",
                    log.vitals_text if log else "",
                    (log.delay_reason if log else "") or (log.caregiver_remarks if log else ""),
                ]
            )
        return _csv_response(rows, f"eldermed_dose_log_{stamp}.csv")

    if kind == "daily":
        rows = [["Date", "Given", "Missed", "Overdue", "Delayed", "Upcoming", "Due", "Compliance %"]]
        day = start
        while day <= end:
            snap = compliance_snapshot(day, day, resident_id=resident_id)
            rows.append(
                [
                    day.isoformat(),
                    snap["given"],
                    snap["missed"],
                    snap["overdue"],
                    snap["delayed"],
                    snap["pending"],
                    snap["due"],
                    snap["rate"],
                ]
            )
            day += timedelta(days=1)
        return _csv_response(rows, f"eldermed_daily_compliance_{stamp}.csv")

    rows = [
        [
            "Resident code",
            "Resident",
            "Room",
            "Caregiver",
            "Given",
            "Missed",
            "Overdue",
            "Delayed",
            "Upcoming",
            "Due",
            "Compliance %",
        ]
    ]
    for resident in Resident.query.order_by(Resident.full_name.asc()).all():
        if not resident.is_active and resident.id != resident_id:
            continue
        if resident_id and resident.id != resident_id:
            continue
        snap = compliance_snapshot(start, end, resident_id=resident.id)
        rows.append(
            [
                resident.resident_code,
                resident.full_name,
                resident.room_number,
                resident.caregiver.full_name if resident.caregiver else "Unassigned",
                snap["given"],
                snap["missed"],
                snap["overdue"],
                snap["delayed"],
                snap["pending"],
                snap["due"],
                snap["rate"],
            ]
        )
    overall = compliance_snapshot(start, end, resident_id=resident_id)
    rows.append([])
    rows.append(
        ["OVERALL", "", "", "", overall["given"], overall["missed"], overall["overdue"],
         overall["delayed"], overall["pending"], overall["due"], overall["rate"]]
    )
    return _csv_response(rows, f"eldermed_compliance_{stamp}.csv")


@reports_bp.route("/export-handover.csv")
@caregiver_required
def export_handover():
    data = handover_items(request.args.get("hours", type=int) or 12)
    rows = [
        [
            "Date",
            "Time",
            "Resident code",
            "Resident",
            "Medicine",
            "Dosage",
            "Status",
            "Recorded by",
            "Reason",
        ]
    ]
    for sched in data["unresolved"]:
        log = sched.administration_log
        rows.append(
            [
                sched.scheduled_date.isoformat(),
                sched.scheduled_time.strftime("%H:%M"),
                sched.resident.resident_code,
                sched.resident.full_name,
                sched.medicine.name,
                sched.prescription.dosage,
                sched.status_label,
                log.administered_by.full_name if log and log.administered_by else "",
                (log.delay_reason if log else "") or "Not yet recorded",
            ]
        )
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    return _csv_response(rows, f"eldermed_handover_{stamp}.csv")
