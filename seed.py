"""Deterministic demo data for ElderMed.

Run via ``python seed.py`` or through Settings -> Reset / Re-seed Demo Data.
Everything is wiped and rebuilt so a viva demonstration always starts identically.
"""
import os
import random
from datetime import date, datetime, time, timedelta

from flask import current_app

from extensions import db
from models import (
    AdministrationLog,
    AuditLog,
    EmergencyAlert,
    Inventory,
    Medicine,
    Notification,
    Prescription,
    PrescriptionDocument,
    Resident,
    ResidentAccess,
    Schedule,
    User,
)
from utils import generate_schedules_for_prescription, log_audit

HISTORY_DAYS = 7
FORECAST_DAYS = 7

MISS_REASONS = [
    "Resident refused the dose",
    "Resident asleep and could not be roused",
    "Hospital appointment / off-site",
    "NPO for fasting blood test",
    "Vomiting episode, dose withheld",
]
DELAY_REASONS = [
    "Resident at physiotherapy session",
    "Resident in the bathroom at dose time",
    "Waiting for doctor's call-back",
]


def _clear_all():
    """Delete rows children-first so foreign keys stay satisfied."""
    upload_root = current_app.config.get("PRESCRIPTION_UPLOAD_FOLDER")
    if upload_root and os.path.isdir(upload_root):
        for folder, _dirs, files in os.walk(upload_root):
            for name in files:
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:  # pragma: no cover - best effort cleanup
                    pass

    for model in (
        Notification,
        EmergencyAlert,
        PrescriptionDocument,
        ResidentAccess,
        AdministrationLog,
        Schedule,
        Prescription,
        Inventory,
        Medicine,
        AuditLog,
        Resident,
        User,
    ):
        db.session.query(model).delete()
    db.session.commit()


def _create_users():
    admin = User(
        username="admin",
        email="admin@eldermed.care",
        full_name="Dr. Aisha Verma",
        role="admin",
        phone="+1 415 555 0100",
    )
    admin.set_password("Admin@123")

    caregiver1 = User(
        username="caregiver1",
        email="caregiver1@eldermed.care",
        full_name="Nurse Daniel Okoro",
        role="caregiver",
        phone="+1 415 555 0111",
    )
    caregiver1.set_password("Care@123")

    caregiver2 = User(
        username="caregiver2",
        email="caregiver2@eldermed.care",
        full_name="Nurse Lucia Moreau",
        role="caregiver",
        phone="+1 415 555 0112",
    )
    caregiver2.set_password("Care@123")

    db.session.add_all([admin, caregiver1, caregiver2])
    db.session.flush()
    return admin, caregiver1, caregiver2


def _create_family_users(residents):
    """Demo family accounts linked to existing resident records (no duplicates)."""
    margaret = next(r for r in residents if r.resident_code == "RES-101")
    harold = next(r for r in residents if r.resident_code == "RES-102")

    daniel = User(
        username="family1",
        email="daniel.whitfield@example.com",
        full_name="Daniel Whitfield",
        role="family",
        phone="+1 415 555 0132",
    )
    daniel.set_password("Family@123")

    susan = User(
        username="family2",
        email="susan.bennett@example.com",
        full_name="Susan Bennett",
        role="family",
        phone="+1 415 555 0133",
    )
    susan.set_password("Family@123")

    db.session.add_all([daniel, susan])
    db.session.flush()
    db.session.add_all(
        [
            ResidentAccess(
                user_id=daniel.id,
                resident_id=margaret.id,
                relationship_label="Son",
                can_upload=True,
            ),
            ResidentAccess(
                user_id=susan.id,
                resident_id=harold.id,
                relationship_label="Daughter",
                can_upload=True,
            ),
        ]
    )
    return daniel, susan


def _create_residents(caregiver1, caregiver2):
    rows = [
        (
            "RES-101",
            "Margaret Whitfield",
            82,
            "Female",
            "101-A",
            "Penicillin, Sulfa drugs",
            "Daniel Whitfield",
            "+1 415 555 0132",
            "Hypertension, Type 2 diabetes, mild osteoarthritis. Walks with a frame.",
            caregiver1,
        ),
        (
            "RES-102",
            "Harold Bennett",
            78,
            "Male",
            "102",
            "None known",
            "Susan Bennett",
            "+1 415 555 0133",
            "Ischaemic heart disease, hyperlipidaemia. Post angioplasty (2023).",
            caregiver1,
        ),
        (
            "RES-103",
            "Eleanor Nakamura",
            85,
            "Female",
            "103-A",
            "Aspirin, NSAIDs",
            "Kenji Nakamura",
            "+1 415 555 0134",
            "Chronic kidney disease stage 3, osteoporosis. Fluid intake monitored.",
            caregiver1,
        ),
        (
            "RES-104",
            "George Oyelaran",
            80,
            "Male",
            "104",
            "Codeine",
            "Bisi Oyelaran",
            "+1 415 555 0135",
            "COPD, benign prostatic hyperplasia. Uses supplemental oxygen at night.",
            caregiver2,
        ),
        (
            "RES-105",
            "Dorothy Alvarez",
            88,
            "Female",
            "105-B",
            "Sulfa drugs",
            "Maria Alvarez",
            "+1 415 555 0136",
            "Moderate dementia, atrial fibrillation. Requires supervision at meals.",
            caregiver1,
        ),
        (
            "RES-106",
            "Frank Delgado",
            76,
            "Male",
            "201",
            "None known",
            "Rosa Delgado",
            "+1 415 555 0137",
            "Parkinson's disease, chronic constipation. Tremor in right hand.",
            caregiver2,
        ),
        (
            "RES-107",
            "Iris Kowalski",
            90,
            "Female",
            "202",
            "Latex, Iodine",
            "Peter Kowalski",
            "+1 415 555 0138",
            "Osteoporosis, hypothyroidism. High falls risk - bed rails in use.",
            caregiver1,
        ),
        (
            "RES-108",
            "Samuel Adeyemi",
            74,
            "Male",
            "203",
            "Penicillin",
            "Grace Adeyemi",
            "+1 415 555 0139",
            "Type 2 diabetes, diabetic peripheral neuropathy. On pressure-relief mattress.",
            caregiver2,
        ),
    ]
    residents = []
    for code, name, age, gender, room, allergies, contact, phone, history, caregiver in rows:
        resident = Resident(
            resident_code=code,
            full_name=name,
            age=age,
            gender=gender,
            room_number=room,
            allergies=allergies,
            emergency_contact_name=contact,
            emergency_contact_phone=phone,
            medical_history=history,
            assigned_caregiver_id=caregiver.id if caregiver else None,
            is_active=True,
        )
        db.session.add(resident)
        residents.append(resident)
    db.session.flush()
    return residents


def _create_medicines():
    rows = [
        ("Amlodipine", "Norvasc", "tablet", "mg", "Take with water. Monitor blood pressure."),
        ("Metformin", "Glucophage", "tablet", "mg", "Take with or immediately after meals."),
        ("Atorvastatin", "Lipitor", "tablet", "mg", "Take in the evening. Report muscle pain."),
        ("Lisinopril", "Zestril", "tablet", "mg", "Monitor BP and potassium levels."),
        ("Aspirin", "Ecosprin", "tablet", "mg", "Take after food to reduce gastric upset."),
        ("Insulin Glargine", "Lantus", "injection", "units", "Subcutaneous at bedtime. Rotate sites."),
        ("Paracetamol", "Acetaminophen", "syrup", "ml", "Maximum 4 doses in 24 hours."),
        ("Amoxicillin", "Amoxil", "capsule", "mg", "Complete the full course. Check allergies."),
        ("Furosemide", "Lasix", "tablet", "mg", "Morning dose. Track fluid balance."),
        ("Vitamin D3", "Cholecalciferol", "capsule", "units", "Give with the evening meal."),
    ]
    medicines = {}
    for name, generic, form, unit, instructions in rows:
        medicine = Medicine(
            name=name,
            generic_name=generic,
            form=form,
            unit=unit,
            instructions=instructions,
        )
        db.session.add(medicine)
        medicines[name] = medicine
    db.session.flush()
    return medicines


def _create_inventory(medicines):
    today = date.today()
    rows = [
        ("Amlodipine", "AML-2401A", 420, 100, today + timedelta(days=400), "MediSource Ltd", 0.08),
        ("Amlodipine", "AML-2402B", 58, 100, today + timedelta(days=45), "MediSource Ltd", 0.08),
        ("Metformin", "MET-2409", 1240, 200, today + timedelta(days=300), "CureWell Pharma", 0.05),
        ("Atorvastatin", "ATV-2403", 34, 60, today + timedelta(days=210), "CureWell Pharma", 0.12),
        ("Lisinopril", "LSN-2401", 810, 100, today + timedelta(days=500), "MediSource Ltd", 0.07),
        ("Aspirin", "ASP-2307", 480, 100, today - timedelta(days=12), "NordCare Supplies", 0.03),
        ("Aspirin", "ASP-2405", 300, 100, today + timedelta(days=260), "NordCare Supplies", 0.03),
        ("Insulin Glargine", "INS-2402", 24, 10, today + timedelta(days=120), "ColdChain Bio", 3.45),
        ("Insulin Glargine", "INS-2403", 6, 10, today + timedelta(days=25), "ColdChain Bio", 3.45),
        ("Paracetamol", "PCM-2405", 940, 200, today + timedelta(days=150), "CureWell Pharma", 0.02),
        ("Amoxicillin", "AMX-2408", 320, 80, today + timedelta(days=200), "MediSource Ltd", 0.11),
        ("Amoxicillin", "AMX-2409", 0, 80, today + timedelta(days=260), "MediSource Ltd", 0.11),
        ("Furosemide", "FUR-2401", 150, 50, today + timedelta(days=330), "NordCare Supplies", 0.04),
        ("Vitamin D3", "VTD-2402", 92, 50, today + timedelta(days=420), "NordCare Supplies", 0.06),
    ]
    batches = []
    for name, batch, quantity, threshold, expiry, supplier, cost in rows:
        item = Inventory(
            medicine_id=medicines[name].id,
            batch_number=batch,
            current_quantity=quantity,
            min_threshold=threshold,
            expiry_date=expiry,
            supplier_name=supplier,
            unit_cost=cost,
        )
        db.session.add(item)
        batches.append(item)
    db.session.flush()
    return batches


def _create_prescriptions(residents, medicines):
    today = date.today()
    by_code = {r.resident_code: r for r in residents}
    rows = [
        # code, medicine, dosage, frequency, timings, doctor, days_back, days_ahead, status, instructions
        ("RES-101", "Amlodipine", "5 mg", "once_daily", ["08:00"], "Dr. Priya Raman", 30, 60, "active", "Check BP before the morning dose."),
        ("RES-101", "Metformin", "500 mg", "twice_daily", ["08:00", "20:00"], "Dr. Alan Cho", 30, 60, "active", "Give with meals."),
        ("RES-102", "Aspirin", "75 mg", "once_daily", ["09:00"], "Dr. Priya Raman", 45, 90, "active", "After breakfast."),
        ("RES-102", "Atorvastatin", "20 mg", "once_daily", ["21:00"], "Dr. Priya Raman", 45, 90, "active", ""),
        ("RES-103", "Amlodipine", "10 mg", "once_daily", ["08:00"], "Dr. Miriam Osei", 20, 40, "active", "BP must be below 160/100 before giving."),
        ("RES-103", "Paracetamol", "10 ml", "as_needed", [], "Dr. Miriam Osei", 20, 40, "active", "PRN for joint pain, max 4 doses/day."),
        ("RES-104", "Lisinopril", "10 mg", "once_daily", ["07:00"], "Dr. Alan Cho", 60, 120, "active", ""),
        ("RES-104", "Furosemide", "40 mg", "once_daily", ["07:00"], "Dr. Alan Cho", 60, 120, "active", "Record fluid intake and output."),
        ("RES-105", "Insulin Glargine", "18 units", "once_daily", ["21:00"], "Dr. Priya Raman", 90, 180, "active", "Bedtime dose. Vitals required before giving."),
        ("RES-105", "Metformin", "500 mg", "twice_daily", ["08:00", "20:00"], "Dr. Priya Raman", 90, 180, "active", "Monitor for hypoglycaemia."),
        ("RES-105", "Atorvastatin", "20 mg", "once_daily", ["21:00"], "Dr. Priya Raman", 90, 180, "active", ""),
        ("RES-106", "Vitamin D3", "1000 units", "once_daily", ["19:00"], "Dr. Miriam Osei", 30, 60, "active", ""),
        ("RES-106", "Paracetamol", "10 ml", "as_needed", [], "Dr. Miriam Osei", 30, 60, "active", "PRN for back pain."),
        ("RES-107", "Atorvastatin", "10 mg", "once_daily", ["21:00"], "Dr. Alan Cho", 15, 45, "active", ""),
        ("RES-107", "Vitamin D3", "1000 units", "once_daily", ["19:00"], "Dr. Alan Cho", 15, 45, "active", ""),
        ("RES-108", "Lisinopril", "20 mg", "once_daily", ["08:00"], "Dr. Alan Cho", 40, 80, "active", "Monitor BP - risk of postural hypotension."),
        ("RES-108", "Amoxicillin", "500 mg", "thrice_daily", ["08:00", "14:00", "20:00"], "Dr. Miriam Osei", 3, 4, "active", "Chest infection - check allergy record before giving."),
        ("RES-104", "Paracetamol", "10 ml", "as_needed", [], "Dr. Alan Cho", 60, 120, "active", "PRN for knee pain."),
    ]

    prescriptions = []
    for (
        code,
        med_name,
        dosage,
        frequency,
        timings,
        doctor,
        back,
        ahead,
        status,
        instructions,
    ) in rows:
        pres = Prescription(
            resident_id=by_code[code].id,
            medicine_id=medicines[med_name].id,
            dosage=dosage,
            frequency=frequency,
            specific_timings=timings,
            start_date=today - timedelta(days=back),
            end_date=today + timedelta(days=ahead),
            prescribing_doctor=doctor,
            status=status,
            special_instructions=instructions,
        )
        db.session.add(pres)
        prescriptions.append(pres)
    db.session.flush()
    return prescriptions


def _seed_history(prescriptions, caregiver1, caregiver2, rng):
    """Create schedules for the demo window and fill in realistic past outcomes."""
    now = datetime.now()
    today = date.today()
    window_start = today - timedelta(days=HISTORY_DAYS)

    for pres in prescriptions:
        generate_schedules_for_prescription(
            pres, start=window_start, horizon_days=HISTORY_DAYS + FORECAST_DAYS
        )
    db.session.flush()

    schedules = Schedule.query.order_by(Schedule.scheduled_date, Schedule.scheduled_time).all()
    for sched in schedules:
        moment = sched.scheduled_datetime
        if moment > now:
            continue
        # Keep the most recent half hour untouched so the dashboard shows live overdue alerts.
        if moment > now - timedelta(minutes=30):
            continue

        nurse = (
            caregiver1
            if sched.resident.assigned_caregiver_id == caregiver1.id
            else caregiver2
            if sched.resident.assigned_caregiver_id == caregiver2.id
            else caregiver1
        )
        roll = rng.random()
        if roll < 0.87:
            outcome = "given"
        elif roll < 0.95:
            outcome = "missed"
        else:
            outcome = "delayed" if sched.scheduled_date == today else "missed"

        if outcome == "given":
            given_at = moment + timedelta(minutes=rng.randint(1, 22))
            sched.status = "given"
            log = AdministrationLog(
                schedule_id=sched.id,
                administered_by_id=nurse.id,
                status="given",
                administered_at=given_at,
                caregiver_remarks=rng.choice(
                    ["Taken without difficulty.", "Dose accepted well.", "", "Resident alert and cooperative."]
                )
                or None,
            )
            if sched.requires_vitals:
                log.vitals_recorded = {
                    "bp": f"{rng.randint(112, 142)}/{rng.randint(68, 88)}",
                    "pulse": rng.randint(62, 92),
                    "sugar": rng.randint(96, 168),
                }
            db.session.add(log)
        elif outcome == "missed":
            sched.status = "missed"
            db.session.add(
                AdministrationLog(
                    schedule_id=sched.id,
                    administered_by_id=nurse.id,
                    status="missed",
                    administered_at=moment + timedelta(minutes=rng.randint(30, 70)),
                    delay_reason=rng.choice(MISS_REASONS),
                    caregiver_remarks="Caregiver notified the shift supervisor.",
                )
            )
        else:  # delayed - still actionable
            sched.status = "delayed"
            db.session.add(
                AdministrationLog(
                    schedule_id=sched.id,
                    administered_by_id=nurse.id,
                    status="delayed",
                    administered_at=moment + timedelta(minutes=rng.randint(10, 25)),
                    delay_reason=rng.choice(DELAY_REASONS),
                    caregiver_remarks="Rescheduled later in the shift.",
                )
            )
    db.session.flush()


def seed_database():
    """Wipe and rebuild the whole demo dataset. Returns summary counts."""
    _clear_all()

    admin, caregiver1, caregiver2 = _create_users()
    residents = _create_residents(caregiver1, caregiver2)
    _create_family_users(residents)
    medicines = _create_medicines()
    _create_inventory(medicines)
    prescriptions = _create_prescriptions(residents, medicines)
    rng = random.Random(2024)
    _seed_history(prescriptions, caregiver1, caregiver2, rng)

    db.session.add_all(
        [
            AuditLog(
                user_id=admin.id,
                action="SEED_DATA",
                details="Demo dataset re-seeded: 8 residents, 10 medicines, 18 prescriptions.",
                timestamp=datetime.now() - timedelta(minutes=5),
            ),
            AuditLog(
                user_id=caregiver1.id,
                action="SHIFT_START",
                details="Morning shift started, handover received from night shift.",
                timestamp=datetime.now() - timedelta(hours=3),
            ),
            AuditLog(
                user_id=admin.id,
                action="PRESCRIPTION_CREATE",
                details="Amoxicillin 500 mg thrice daily started for Samuel Adeyemi (RES-108).",
                timestamp=datetime.now() - timedelta(days=3),
            ),
        ]
    )
    db.session.commit()

    return {
        "users": User.query.count(),
        "residents": Resident.query.count(),
        "medicines": Medicine.query.count(),
        "batches": Inventory.query.count(),
        "prescriptions": Prescription.query.count(),
        "schedules": Schedule.query.count(),
        "logs": AdministrationLog.query.count(),
    }


if __name__ == "__main__":
    from app import create_app

    application = create_app(seed=False)
    with application.app_context():
        summary = seed_database()
        print("ElderMed demo data seeded:", summary)
