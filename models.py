"""SQLAlchemy models for the ElderMed medication management system.

Every relationship declares an explicit foreign key, an index on the FK column and a
database level ``ON DELETE`` rule so SQLite (with PRAGMA foreign_keys=ON) and the ORM
agree about cascades.
"""
from datetime import date, datetime, time, timedelta

from flask_login import UserMixin

from extensions import db
from security import hash_password, verify_password

ROLE_ADMIN = "admin"
ROLE_CAREGIVER = "caregiver"
ROLES = (ROLE_ADMIN, ROLE_CAREGIVER)

MEDICINE_FORMS = ("tablet", "syrup", "injection", "capsule", "topical")
MEDICINE_UNITS = ("mg", "ml", "units")
FREQUENCIES = ("once_daily", "twice_daily", "thrice_daily", "as_needed")
PRESCRIPTION_STATUSES = ("active", "completed", "discontinued")
SCHEDULE_STATUSES = ("scheduled", "given", "missed", "delayed")

OVERDUE_GRACE_MINUTES = 30


class User(UserMixin, db.Model):
    """Staff account: administrators manage data, caregivers administer doses."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=ROLE_CAREGIVER, index=True)
    phone = db.Column(db.String(30))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.now)

    assigned_residents = db.relationship(
        "Resident",
        back_populates="caregiver",
        foreign_keys="Resident.assigned_caregiver_id",
    )
    administration_logs = db.relationship("AdministrationLog", back_populates="administered_by")
    audit_logs = db.relationship("AuditLog", back_populates="user")

    # -- credentials ------------------------------------------------------
    def set_password(self, password):
        self.password_hash = hash_password(password)

    def check_password(self, password):
        return verify_password(self.password_hash, password)

    # -- helpers ----------------------------------------------------------
    @property
    def is_admin(self):
        return self.role == ROLE_ADMIN

    @property
    def is_caregiver(self):
        return self.role == ROLE_CAREGIVER

    @property
    def initials(self):
        parts = [p for p in (self.full_name or self.username or "?").split() if p]
        return "".join(p[0].upper() for p in parts[:2]) or "?"

    def __repr__(self):
        return f"<User {self.username} ({self.role})>"


class Resident(db.Model):
    """An old-age home resident receiving medication."""

    __tablename__ = "residents"

    id = db.Column(db.Integer, primary_key=True)
    resident_code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False, index=True)
    age = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(20), nullable=False, default="Female")
    room_number = db.Column(db.String(20), nullable=False, index=True)
    allergies = db.Column(db.Text)
    emergency_contact_name = db.Column(db.String(120))
    emergency_contact_phone = db.Column(db.String(30))
    medical_history = db.Column(db.Text)
    assigned_caregiver_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)

    caregiver = db.relationship(
        "User", back_populates="assigned_residents", foreign_keys=[assigned_caregiver_id]
    )
    prescriptions = db.relationship(
        "Prescription",
        back_populates="resident",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    schedules = db.relationship(
        "Schedule",
        back_populates="resident",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def active_prescriptions(self):
        return [p for p in self.prescriptions if p.status == "active" and p.covers(date.today())]

    @property
    def allergy_list(self):
        if not self.allergies:
            return []
        raw = self.allergies.replace(";", ",").replace("/", ",")
        return [part.strip() for part in raw.split(",") if part.strip()]

    @property
    def status_label(self):
        return "Active" if self.is_active else "Discharged"

    def __repr__(self):
        return f"<Resident {self.resident_code} {self.full_name}>"


class Medicine(db.Model):
    """Medicine master record (catalogue entry, not stock)."""

    __tablename__ = "medicines"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    generic_name = db.Column(db.String(120))
    form = db.Column(db.String(20), nullable=False, default="tablet", index=True)
    unit = db.Column(db.String(20), nullable=False, default="mg")
    instructions = db.Column(db.Text)

    batches = db.relationship(
        "Inventory",
        back_populates="medicine",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    prescriptions = db.relationship("Prescription", back_populates="medicine")

    @property
    def total_stock(self):
        return round(sum(b.current_quantity for b in self.batches), 2)

    @property
    def label(self):
        return f"{self.name} ({self.generic_name})" if self.generic_name else self.name

    def __repr__(self):
        return f"<Medicine {self.name}>"


class Inventory(db.Model):
    """A physical stock batch of a medicine, with expiry tracking."""

    __tablename__ = "inventory"

    id = db.Column(db.Integer, primary_key=True)
    medicine_id = db.Column(
        db.Integer, db.ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_number = db.Column(db.String(60), nullable=False, index=True)
    current_quantity = db.Column(db.Float, nullable=False, default=0)
    min_threshold = db.Column(db.Float, nullable=False, default=0)
    expiry_date = db.Column(db.Date, nullable=False, index=True)
    supplier_name = db.Column(db.String(120))
    unit_cost = db.Column(db.Float, default=0.0)

    medicine = db.relationship("Medicine", back_populates="batches")

    __table_args__ = (
        db.Index("ix_inventory_medicine_expiry", "medicine_id", "expiry_date"),
    )

    @property
    def is_low_stock(self):
        return self.current_quantity <= self.min_threshold

    @property
    def is_expired(self):
        return self.expiry_date < date.today()

    @property
    def days_to_expiry(self):
        return (self.expiry_date - date.today()).days

    @property
    def is_expiring_soon(self):
        return 0 <= self.days_to_expiry <= 30

    @property
    def stock_status(self):
        if self.is_expired:
            return "expired"
        if self.current_quantity <= 0:
            return "out"
        if self.is_low_stock:
            return "low"
        if self.is_expiring_soon:
            return "expiring"
        return "ok"

    @property
    def stock_label(self):
        return {
            "expired": "Expired",
            "out": "Out of stock",
            "low": "Low stock",
            "expiring": "Expiring soon",
            "ok": "In stock",
        }[self.stock_status]

    def __repr__(self):
        return f"<Inventory {self.batch_number} {self.medicine_id}>"


class Prescription(db.Model):
    """A doctor's order linking a resident to a medicine and a dosing schedule."""

    __tablename__ = "prescriptions"

    id = db.Column(db.Integer, primary_key=True)
    resident_id = db.Column(
        db.Integer, db.ForeignKey("residents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medicine_id = db.Column(
        db.Integer, db.ForeignKey("medicines.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    dosage = db.Column(db.String(60), nullable=False)
    frequency = db.Column(db.String(30), nullable=False, default="once_daily", index=True)
    specific_timings = db.Column(db.JSON, nullable=False, default=list)
    start_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    end_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    prescribing_doctor = db.Column(db.String(120))
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    special_instructions = db.Column(db.Text)

    resident = db.relationship("Resident", back_populates="prescriptions")
    medicine = db.relationship("Medicine", back_populates="prescriptions")
    schedules = db.relationship(
        "Schedule",
        back_populates="prescription",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        db.Index("ix_prescriptions_resident_status", "resident_id", "status"),
    )

    DEFAULT_TIMINGS = {
        "once_daily": ["08:00"],
        "twice_daily": ["08:00", "20:00"],
        "thrice_daily": ["08:00", "14:00", "20:00"],
        "as_needed": [],
    }

    @property
    def effective_timings(self):
        """Timings explicitly chosen on the order, else the frequency default."""
        raw = self.specific_timings or []
        if isinstance(raw, str):
            return [t for t in raw.split(",") if t.strip()]
        cleaned = sorted({str(t).strip() for t in raw if str(t).strip()})
        if cleaned:
            return cleaned
        return list(self.DEFAULT_TIMINGS.get(self.frequency, []))

    @property
    def frequency_label(self):
        return {
            "once_daily": "Once daily",
            "twice_daily": "Twice daily",
            "thrice_daily": "Thrice daily",
            "as_needed": "As needed (PRN)",
        }.get(self.frequency, self.frequency)

    @property
    def dose_amount(self):
        """Numeric quantity of medicine units consumed per dose (e.g. 500 mg)."""
        import re

        match = re.search(r"(\d+(?:\.\d+)?)", self.dosage or "")
        return float(match.group(1)) if match else 1.0

    def covers(self, day):
        return self.start_date <= day <= self.end_date

    @property
    def days_remaining(self):
        return (self.end_date - date.today()).days

    def __repr__(self):
        return f"<Prescription {self.id} resident={self.resident_id} med={self.medicine_id}>"


class Schedule(db.Model):
    """One concrete dose slot that a caregiver must action."""

    __tablename__ = "schedules"

    id = db.Column(db.Integer, primary_key=True)
    prescription_id = db.Column(
        db.Integer, db.ForeignKey("prescriptions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    resident_id = db.Column(
        db.Integer, db.ForeignKey("residents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    medicine_id = db.Column(
        db.Integer, db.ForeignKey("medicines.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    scheduled_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    scheduled_time = db.Column(db.Time, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="scheduled", index=True)
    requires_vitals = db.Column(db.Boolean, nullable=False, default=False)

    prescription = db.relationship("Prescription", back_populates="schedules")
    resident = db.relationship("Resident", back_populates="schedules")
    medicine = db.relationship("Medicine")
    administration_log = db.relationship(
        "AdministrationLog",
        back_populates="schedule",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    __table_args__ = (
        db.UniqueConstraint(
            "prescription_id", "scheduled_date", "scheduled_time", name="uq_schedule_slot"
        ),
        db.Index("ix_schedules_date_status", "scheduled_date", "status"),
        db.Index("ix_schedules_resident_date", "resident_id", "scheduled_date"),
    )

    @property
    def scheduled_datetime(self):
        return datetime.combine(self.scheduled_date, self.scheduled_time)

    @property
    def is_overdue(self):
        return (
            self.status == "scheduled"
            and self.scheduled_datetime < datetime.now() - timedelta(minutes=OVERDUE_GRACE_MINUTES)
        )

    @property
    def status_key(self):
        """Display status, folding 'scheduled but late' into 'overdue'."""
        if self.is_overdue:
            return "overdue"
        return self.status

    @property
    def status_label(self):
        return {
            "given": "Given",
            "missed": "Missed",
            "delayed": "Delayed",
            "scheduled": "Upcoming",
            "overdue": "Overdue",
        }.get(self.status_key, self.status_key.title())

    @property
    def can_administer(self):
        return self.status in ("scheduled", "delayed")

    @property
    def is_due_today(self):
        return self.scheduled_date == date.today()

    def __repr__(self):
        return f"<Schedule {self.id} {self.scheduled_date} {self.scheduled_time} {self.status}>"


class AdministrationLog(db.Model):
    """Immutable record of what happened to a dose."""

    __tablename__ = "administration_logs"

    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(
        db.Integer, db.ForeignKey("schedules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    administered_by_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    status = db.Column(db.String(20), nullable=False, index=True)
    administered_at = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)
    delay_reason = db.Column(db.Text)
    vitals_recorded = db.Column(db.JSON)
    caregiver_remarks = db.Column(db.Text)

    schedule = db.relationship("Schedule", back_populates="administration_log")
    administered_by = db.relationship("User", back_populates="administration_logs")

    @property
    def vitals_text(self):
        data = self.vitals_recorded or {}
        bits = []
        if data.get("bp"):
            bits.append(f"BP {data['bp']}")
        if data.get("pulse"):
            bits.append(f"Pulse {data['pulse']} bpm")
        if data.get("sugar"):
            bits.append(f"Sugar {data['sugar']} mg/dL")
        if data.get("temp"):
            bits.append(f"Temp {data['temp']} F")
        return ", ".join(bits) or "—"

    def __repr__(self):
        return f"<AdministrationLog schedule={self.schedule_id} {self.status}>"


class AuditLog(db.Model):
    """Security and clinical audit trail."""

    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action = db.Column(db.String(80), nullable=False, index=True)
    details = db.Column(db.Text)
    timestamp = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)

    user = db.relationship("User", back_populates="audit_logs")

    @property
    def actor(self):
        return self.user.full_name if self.user else "System"

    def __repr__(self):
        return f"<AuditLog {self.action}>"


# Re-export the time type for convenience in other modules.
__all__ = [
    "User",
    "Resident",
    "Medicine",
    "Inventory",
    "Prescription",
    "Schedule",
    "AdministrationLog",
    "AuditLog",
    "time",
]
