"""Government schemes module for the resident portal.

Residents are represented by their authorised family accounts (``ResidentAccess``),
exactly as elsewhere in the portal. Every route scopes to a resident the signed-in
user may see, and all writes are recorded in the audit trail.

Nothing here applies for a scheme: the resident is linked to the official government
portal and can keep their own application notes and checklist.
"""
import os
import secrets
from datetime import date, datetime

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from decorators import admin_required
from extensions import db
from models import (
    SCHEME_APPLICATION_STATUSES,
    SCHEME_CATEGORIES,
    SCHEME_LEVELS,
    GovernmentScheme,
    Resident,
    SchemeApplication,
    SchemeDocumentCheck,
    SchemeEligibilityProfile,
)
from utils import log_audit

schemes_bp = Blueprint("schemes", __name__, url_prefix="/schemes")

ELIGIBILITY_BUCKETS = {
    "eligible": ("Potentially Eligible", "success"),
    "more_info": ("More Information Required", "warning"),
    "not_eligible": ("Appears Not Eligible", "danger"),
}

INDIAN_STATES = [
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Delhi",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jammu and Kashmir",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Ladakh",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Puducherry",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
    "Other State / Union Territory",
]

ALLOWED_DOCUMENT_TYPES = {"pdf", "jpg", "jpeg", "png"}
MAGIC_SIGNATURES = {
    "pdf": (b"%PDF-", "application/pdf"),
    "jpg": (b"\xff\xd8\xff", "image/jpeg"),
    "jpeg": (b"\xff\xd8\xff", "image/jpeg"),
    "png": (b"\x89PNG\r\n\x1a\n", "image/png"),
}


# --------------------------------------------------------------------------- #
# Access helpers
# --------------------------------------------------------------------------- #
def _portal_guard():
    """The schemes portal is for residents (family accounts) and administrators."""
    if not (current_user.is_admin or current_user.is_family):
        abort(403)


def _portal_residents():
    if current_user.is_admin:
        return (
            Resident.query.filter_by(is_active=True)
            .order_by(Resident.room_number.asc(), Resident.full_name.asc())
            .all()
        )
    return current_user.accessible_residents


def _requested_resident_id():
    raw = request.values.get("resident_id")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _resolve_resident():
    """Pick the resident whose schemes are being viewed, refusing foreign records."""
    _portal_guard()
    residents = _portal_residents()
    if not residents:
        return None, residents
    wanted = _requested_resident_id()
    if wanted is not None:
        chosen = next((r for r in residents if r.id == wanted), None)
        if chosen is None:
            abort(403)
        return chosen, residents
    return residents[0], residents


def _active_schemes():
    return (
        GovernmentScheme.query.filter_by(is_active=True)
        .order_by(GovernmentScheme.level.asc(), GovernmentScheme.name.asc())
        .all()
    )


def _scheme_or_404(slug):
    scheme = (
        GovernmentScheme.query.filter_by(slug=slug, is_active=True).first()
    )
    if scheme is None:
        abort(404)
    return scheme


def _application_for(resident, scheme):
    return SchemeApplication.query.filter_by(
        resident_id=resident.id, scheme_id=scheme.id
    ).first()


def _application_map(resident_id):
    rows = SchemeApplication.query.filter_by(resident_id=resident_id).all()
    return {row.scheme_id: row for row in rows}


def _profile_for(resident_id):
    return SchemeEligibilityProfile.query.filter_by(resident_id=resident_id).first()


# --------------------------------------------------------------------------- #
# Eligibility matching
# --------------------------------------------------------------------------- #
def evaluate_scheme(scheme, profile):
    """Compare published criteria with the saved answers.

    Returns ``(bucket, reasons)``. This is deliberately conservative guidance, not a
    decision: anything unknown is sent to "More Information Required" rather than
    being treated as eligible.
    """
    blocks = []
    unknown = []
    age = profile.age if profile else None
    state = (profile.state or "").strip() if profile else ""
    income = profile.annual_income if profile else None
    pension = (profile.receives_pension or "").strip() if profile else ""
    disability = (profile.disability_status or "").strip() if profile else ""

    if scheme.min_age:
        if age is None:
            unknown.append(f"Age is needed (minimum age {scheme.min_age}).")
        elif age < scheme.min_age:
            blocks.append(f"Publishes a minimum age of {scheme.min_age} years.")
    if scheme.max_age:
        if age is None:
            unknown.append(f"Age is needed (maximum age {scheme.max_age}).")
        elif age > scheme.max_age:
            blocks.append(f"Publishes a maximum age of {scheme.max_age} years.")
    if scheme.applies_to_state:
        if not state:
            unknown.append(f"State of residence is needed (only for {scheme.applies_to_state}).")
        elif state.strip().lower() != scheme.applies_to_state.strip().lower():
            blocks.append(f"Only for residents of {scheme.applies_to_state}.")
    if scheme.max_annual_income:
        if income is None:
            unknown.append("Annual family income is needed for the income limit.")
        elif income > scheme.max_annual_income:
            blocks.append(f"Income limit is ₹{scheme.max_annual_income:,} a year.")
    if scheme.requires_no_pension:
        if not pension:
            unknown.append("Existing pension status is needed.")
        elif pension == "yes":
            blocks.append("For people who are not already receiving another pension.")
    if scheme.requires_disability:
        if not disability:
            unknown.append("Disability status is needed.")
        elif disability == "none":
            blocks.append("Requires an age-related disability or infirmity.")

    if blocks:
        return "not_eligible", blocks + unknown
    if unknown:
        return "more_info", unknown
    return "eligible", []


def _grouped_by_eligibility(schemes, profile):
    groups = {"eligible": [], "more_info": [], "not_eligible": []}
    for scheme in schemes:
        bucket, reasons = evaluate_scheme(scheme, profile)
        groups[bucket].append({"scheme": scheme, "reasons": reasons})
    return groups


# --------------------------------------------------------------------------- #
# File helpers for acknowledgement documents
# --------------------------------------------------------------------------- #
def _upload_folder(resident_id):
    folder = os.path.join(
        current_app.config["SCHEME_UPLOAD_FOLDER"], str(resident_id)
    )
    os.makedirs(folder, exist_ok=True)
    return folder


def _inspect_upload(storage):
    if storage is None or not storage.filename:
        return None, None
    name = storage.filename
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in ALLOWED_DOCUMENT_TYPES:
        return None, "Upload the acknowledgement as a PDF, JPG or PNG file."
    data = storage.stream.read()
    storage.stream.seek(0)
    limit = current_app.config.get("SCHEME_MAX_BYTES", 5 * 1024 * 1024)
    if len(data) > limit:
        return None, f"The file must be {limit // (1024 * 1024)} MB or smaller."
    signature, mime = MAGIC_SIGNATURES[ext]
    if not data.startswith(signature):
        return None, "That file does not look like a valid PDF, JPG or PNG document."
    return {"ext": ext, "mime": mime, "size": len(data), "original": name[:255]}, None


def _store_upload(resident_id, storage, meta):
    folder = _upload_folder(resident_id)
    stored = f"{datetime.now():%Y%m%d%H%M%S}-{secrets.token_hex(8)}.{meta['ext']}"
    storage.save(os.path.join(folder, stored))
    return stored


def _delete_upload(resident_id, stored_name):
    if not stored_name:
        return
    path = os.path.join(_upload_folder(resident_id), os.path.basename(stored_name))
    try:
        os.remove(path)
    except OSError:
        pass


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _int_or_none(value, minimum=None, maximum=None):
    try:
        number = int(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if minimum is not None and number < minimum:
        return None
    if maximum is not None and number > maximum:
        return None
    return number


def _safe_redirect_target(value, fallback):
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return fallback


# --------------------------------------------------------------------------- #
# Resident portal — dashboard & directory
# --------------------------------------------------------------------------- #
@schemes_bp.route("/")
@login_required
def index():
    resident, residents = _resolve_resident()
    if resident is None:
        return render_template("resident/no_access.html")

    schemes = _active_schemes()
    applications = _application_map(resident.id)
    counts = {
        key: sum(1 for scheme in schemes if scheme.category == key)
        for key in SCHEME_CATEGORIES
    }
    senior_count = sum(1 for scheme in schemes if (scheme.min_age or 0) >= 60)
    profile = _profile_for(resident.id)
    groups = _grouped_by_eligibility(schemes, profile) if profile else None
    bucket_counts = (
        {key: len(rows) for key, rows in groups.items()} if groups else None
    )
    featured = (
        GovernmentScheme.query.filter_by(is_active=True)
        .order_by(GovernmentScheme.last_verified_on.desc(), GovernmentScheme.name.asc())
        .limit(4)
        .all()
    )
    tracked = [row for row in applications.values() if row.status != "not_applied"]

    return render_template(
        "schemes/index.html",
        resident=resident,
        residents=residents,
        schemes=schemes,
        counts=counts,
        total=len(schemes),
        senior_count=senior_count,
        categories=SCHEME_CATEGORIES,
        profile=profile,
        bucket_counts=bucket_counts,
        featured=featured,
        applications=applications,
        tracked=tracked,
        last_verified=max(
            (scheme.last_verified_on for scheme in schemes if scheme.last_verified_on),
            default=None,
        ),
    )


@schemes_bp.route("/directory")
@login_required
def directory():
    resident, residents = _resolve_resident()
    if resident is None:
        return render_template("resident/no_access.html")

    query_text = (request.args.get("q") or "").strip()
    category = request.args.get("category") or "all"
    if category not in SCHEME_CATEGORIES:
        category = "all"
    level = request.args.get("level") or "all"
    if level not in SCHEME_LEVELS:
        level = "all"

    query = GovernmentScheme.query.filter_by(is_active=True)
    if query_text:
        like = f"%{query_text}%"
        query = query.filter(
            or_(
                GovernmentScheme.name.ilike(like),
                GovernmentScheme.summary.ilike(like),
                GovernmentScheme.department.ilike(like),
                GovernmentScheme.benefits.ilike(like),
                GovernmentScheme.eligibility.ilike(like),
            )
        )
    if category != "all":
        query = query.filter(GovernmentScheme.category == category)
    if level != "all":
        query = query.filter(GovernmentScheme.level == level)

    schemes = query.order_by(
        GovernmentScheme.level.asc(), GovernmentScheme.name.asc()
    ).all()
    profile = _profile_for(resident.id)
    results = []
    for scheme in schemes:
        bucket, _reasons = evaluate_scheme(scheme, profile) if profile else (None, [])
        results.append(
            {
                "scheme": scheme,
                "bucket": bucket,
                "application": _application_for(resident, scheme),
            }
        )

    return render_template(
        "schemes/directory.html",
        resident=resident,
        residents=residents,
        results=results,
        q=query_text,
        category=category,
        level=level,
        categories=SCHEME_CATEGORIES,
        levels=SCHEME_LEVELS,
        profile=profile,
        total=GovernmentScheme.query.filter_by(is_active=True).count(),
    )


@schemes_bp.route("/<slug>")
@login_required
def detail(slug):
    resident, residents = _resolve_resident()
    if resident is None:
        return render_template("resident/no_access.html")
    scheme = _scheme_or_404(slug)

    profile = _profile_for(resident.id)
    bucket, reasons = evaluate_scheme(scheme, profile) if profile else (None, [])
    application = _application_for(resident, scheme)
    checks = {
        row.document_name: row
        for row in SchemeDocumentCheck.query.filter_by(
            resident_id=resident.id, scheme_id=scheme.id
        ).all()
    }
    documents = [
        {"name": name, "checked": bool(checks.get(name) and checks[name].is_checked)}
        for name in scheme.document_list
    ]
    checked_count = sum(1 for doc in documents if doc["checked"])

    return render_template(
        "schemes/detail.html",
        resident=resident,
        residents=residents,
        scheme=scheme,
        profile=profile,
        bucket=bucket,
        bucket_label=ELIGIBILITY_BUCKETS.get(bucket, (None, "neutral"))[0],
        bucket_tone=ELIGIBILITY_BUCKETS.get(bucket, (None, "neutral"))[1],
        reasons=reasons,
        application=application,
        documents=documents,
        checked_count=checked_count,
        statuses=SCHEME_APPLICATION_STATUSES,
    )


@schemes_bp.route("/<slug>/checklist", methods=["POST"])
@login_required
def toggle_checklist(slug):
    resident, _residents = _resolve_resident()
    if resident is None:
        abort(403)
    scheme = _scheme_or_404(slug)
    document = (request.form.get("document") or "").strip()
    if document not in scheme.document_list:
        abort(400)
    checked = request.form.get("checked") == "1"

    row = SchemeDocumentCheck.query.filter_by(
        resident_id=resident.id, scheme_id=scheme.id, document_name=document
    ).first()
    if row is None:
        row = SchemeDocumentCheck(
            resident_id=resident.id,
            scheme_id=scheme.id,
            document_name=document,
        )
        db.session.add(row)
    row.is_checked = checked
    row.updated_by_id = current_user.id
    log_audit(
        "SCHEME_CHECKLIST_UPDATE",
        f"{current_user.full_name} marked '{document}' as "
        f"{'ready' if checked else 'not ready'} for {scheme.name} "
        f"({resident.full_name}).",
        commit=False,
    )
    db.session.commit()
    return redirect(
        url_for("schemes.detail", slug=scheme.slug, resident_id=resident.id)
        + "#documents"
    )


# --------------------------------------------------------------------------- #
# Resident portal — eligibility check
# --------------------------------------------------------------------------- #
@schemes_bp.route("/eligibility", methods=["GET", "POST"])
@login_required
def eligibility():
    resident, residents = _resolve_resident()
    if resident is None:
        return render_template("resident/no_access.html")

    profile = _profile_for(resident.id)
    if request.method == "POST":
        age = _int_or_none(request.form.get("age"), 0, 120)
        state = (request.form.get("state") or "").strip()
        if state and state not in INDIAN_STATES:
            state = ""
        income_raw = (request.form.get("annual_income") or "").strip()
        income = _int_or_none(income_raw, 0, 100000000) if income_raw else None
        pension = request.form.get("receives_pension") or ""
        if pension not in ("yes", "no"):
            pension = ""
        disability = request.form.get("disability_status") or ""
        if disability not in ("none", "partial", "severe"):
            disability = ""

        if profile is None:
            profile = SchemeEligibilityProfile(resident_id=resident.id)
            db.session.add(profile)
        profile.age = age
        profile.state = state or None
        profile.annual_income = income
        profile.receives_pension = pension or None
        profile.disability_status = disability or None
        profile.updated_by_id = current_user.id
        log_audit(
            "SCHEME_ELIGIBILITY_SAVED",
            f"{current_user.full_name} updated the scheme eligibility details for "
            f"{resident.full_name}.",
            commit=False,
        )
        db.session.commit()
        flash(
            "Eligibility details saved. The results below are preliminary guidance only.",
            "success",
        )
        return redirect(
            url_for("schemes.eligibility", resident_id=resident.id)
        )

    schemes = _active_schemes()
    groups = _grouped_by_eligibility(schemes, profile)

    return render_template(
        "schemes/eligibility.html",
        resident=resident,
        residents=residents,
        profile=profile,
        groups=groups,
        buckets=ELIGIBILITY_BUCKETS,
        states=INDIAN_STATES,
        total=len(schemes),
    )


# --------------------------------------------------------------------------- #
# Resident portal — application tracking
# --------------------------------------------------------------------------- #
@schemes_bp.route("/applications")
@login_required
def applications():
    resident, residents = _resolve_resident()
    if resident is None:
        return render_template("resident/no_access.html")

    rows = (
        SchemeApplication.query.filter_by(resident_id=resident.id)
        .order_by(SchemeApplication.updated_at.desc())
        .all()
    )
    edit_row = None
    edit_id = _int_or_none(request.args.get("edit"))
    if edit_id:
        edit_row = next((row for row in rows if row.id == edit_id), None)
        if edit_row is None:
            abort(404)

    scheme_rows = _active_schemes()
    if edit_row and edit_row.scheme not in scheme_rows:
        scheme_rows = scheme_rows + [edit_row.scheme]

    applied_count = sum(1 for row in rows if row.status != "not_applied")
    approved_count = sum(1 for row in rows if row.status == "approved")

    return render_template(
        "schemes/applications.html",
        resident=resident,
        residents=residents,
        rows=rows,
        edit_row=edit_row,
        schemes=scheme_rows,
        statuses=SCHEME_APPLICATION_STATUSES,
        applied_count=applied_count,
        approved_count=approved_count,
    )


@schemes_bp.route("/applications/save", methods=["POST"])
@login_required
def save_application():
    resident, _residents = _resolve_resident()
    if resident is None:
        abort(403)

    scheme = db.session.get(GovernmentScheme, _int_or_none(request.form.get("scheme_id")) or 0)
    if scheme is None:
        abort(404)

    back = _safe_redirect_target(
        request.form.get("next"),
        url_for("schemes.applications", resident_id=resident.id),
    )
    status = request.form.get("status") or "planning"
    if status not in SCHEME_APPLICATION_STATUSES:
        flash("Choose a valid application status.", "danger")
        return redirect(back)

    reference = (request.form.get("reference_number") or "").strip()[:80]
    remarks = (request.form.get("remarks") or "").strip()[:2000]
    applied_on = _parse_date(request.form.get("application_date"))

    row = _application_for(resident, scheme)
    if row is None:
        row = SchemeApplication(
            resident_id=resident.id, scheme_id=scheme.id, created_by_id=current_user.id
        )
        db.session.add(row)

    meta = None
    storage = request.files.get("document")
    if storage is not None and storage.filename:
        meta, error = _inspect_upload(storage)
        if error:
            flash(error, "danger")
            return redirect(back)
        _delete_upload(resident.id, row.acknowledgement_stored)
        row.acknowledgement_stored = _store_upload(resident.id, storage, meta)
        row.acknowledgement_filename = meta["original"]
        row.acknowledgement_mime = meta["mime"]
        row.acknowledgement_size = meta["size"]

    row.status = status
    row.reference_number = reference or None
    row.application_date = applied_on
    row.remarks = remarks or None
    row.updated_at = datetime.now()
    row.created_by_id = row.created_by_id or current_user.id

    log_audit(
        "SCHEME_APPLICATION_SAVED",
        f"{current_user.full_name} recorded '{scheme.name}' for {resident.full_name} as "
        f"{row.status_label}."
        + (f" Reference: {reference}." if reference else "")
        + (" Acknowledgement document attached." if meta else ""),
        commit=False,
    )
    db.session.commit()
    flash(f"Application for {scheme.name} saved as {row.status_label}.", "success")
    return redirect(back)


@schemes_bp.route("/applications/<int:application_id>/delete", methods=["POST"])
@login_required
def delete_application(application_id):
    application = db.get_or_404(SchemeApplication, application_id)
    resident = application.resident
    if not resident or not any(
        row.id == resident.id for row in _portal_residents()
    ):
        abort(403)
    _portal_guard()

    label = application.scheme.name if application.scheme else "scheme"
    _delete_upload(resident.id, application.acknowledgement_stored)
    db.session.delete(application)
    log_audit(
        "SCHEME_APPLICATION_DELETED",
        f"{current_user.full_name} removed the recorded application for {label} "
        f"({resident.full_name}).",
        commit=False,
    )
    db.session.commit()
    flash("Recorded application removed.", "success")
    return redirect(url_for("schemes.applications", resident_id=resident.id))


@schemes_bp.route("/applications/<int:application_id>/document")
@login_required
def download_acknowledgement(application_id):
    application = db.get_or_404(SchemeApplication, application_id)
    resident = application.resident
    if not resident or not any(
        row.id == resident.id for row in _portal_residents()
    ):
        abort(403)
    _portal_guard()
    if not application.has_document:
        abort(404)
    folder = _upload_folder(resident.id)
    stored = os.path.basename(application.acknowledgement_stored)
    if not os.path.isfile(os.path.join(folder, stored)):
        abort(404)
    response = send_from_directory(
        folder,
        stored,
        mimetype=application.acknowledgement_mime or "application/octet-stream",
        as_attachment=request.args.get("download") == "1",
        download_name=application.acknowledgement_filename or stored,
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# --------------------------------------------------------------------------- #
# Administrator management
# --------------------------------------------------------------------------- #
def _unique_slug(name, scheme=None):
    base = "".join(
        character.lower() if character.isalnum() else "-" for character in name
    )
    base = "-".join(part for part in base.split("-") if part)[:90] or "scheme"
    candidate = base
    counter = 2
    while True:
        clash = GovernmentScheme.query.filter_by(slug=candidate).first()
        if clash is None or (scheme is not None and clash.id == scheme.id):
            return candidate
        candidate = f"{base}-{counter}"
        counter += 1


def _scheme_payload(scheme=None):
    """Read and validate the administrator's scheme form."""
    form = request.form
    name = (form.get("name") or "").strip()
    department = (form.get("department") or "").strip()
    summary = (form.get("summary") or "").strip()
    category = form.get("category") or "welfare"
    level = form.get("level") or "central"
    official_url = (form.get("official_url") or "").strip()

    if not name or not department or not summary:
        return None, "Scheme name, government department and a short description are required."
    if category not in SCHEME_CATEGORIES:
        return None, "Choose a valid scheme category."
    if level not in SCHEME_LEVELS:
        return None, "Choose whether the scheme is Central or State Government."
    if official_url and not official_url.startswith(("http://", "https://")):
        return None, "The official website must start with http:// or https://"

    min_age = _int_or_none(form.get("min_age"), 0, 120)
    max_age = _int_or_none(form.get("max_age"), 0, 120)
    if min_age is not None and max_age is not None and max_age < min_age:
        return None, "The maximum age cannot be lower than the minimum age."

    income_raw = (form.get("max_annual_income") or "").strip()
    max_income = _int_or_none(income_raw, 0, 100000000) if income_raw else None

    documents = [
        line.strip()
        for line in (form.get("required_documents") or "").splitlines()
        if line.strip()
    ]

    applies_to_state = ""
    if level == "state":
        applies_to_state = (form.get("applies_to_state") or "").strip()
        if not applies_to_state:
            return None, "A State Government scheme needs the state it applies to."

    payload = {
        "name": name[:180],
        "department": department[:220],
        "summary": summary[:400],
        "category": category,
        "level": level,
        "applies_to_state": applies_to_state or None,
        "purpose": (form.get("purpose") or "").strip() or None,
        "eligibility": (form.get("eligibility") or "").strip() or None,
        "min_age": min_age,
        "max_age": max_age,
        "max_annual_income": max_income,
        "income_note": (form.get("income_note") or "").strip()[:240] or None,
        "requires_no_pension": bool(form.get("requires_no_pension")),
        "requires_disability": bool(form.get("requires_disability")),
        "benefits": (form.get("benefits") or "").strip() or None,
        "benefit_amount": (form.get("benefit_amount") or "").strip()[:260] or None,
        "required_documents": documents[:30],
        "application_steps": (form.get("application_steps") or "").strip() or None,
        "official_url": official_url[:300] or None,
        "helpline": (form.get("helpline") or "").strip()[:220] or None,
        "verified_source": (form.get("verified_source") or "").strip()[:300] or None,
        "last_verified_on": _parse_date(form.get("last_verified_on")) or date.today(),
        "is_active": bool(form.get("is_active")),
    }
    if scheme is not None and name == scheme.name:
        payload["slug"] = scheme.slug
    else:
        payload["slug"] = _unique_slug(name, scheme)
    return payload, None


@schemes_bp.route("/manage")
@admin_required
def manage():
    query_text = (request.args.get("q") or "").strip()
    category = request.args.get("category") or "all"
    if category not in SCHEME_CATEGORIES:
        category = "all"
    level = request.args.get("level") or "all"
    if level not in SCHEME_LEVELS:
        level = "all"
    status = request.args.get("status") or "all"

    query = GovernmentScheme.query
    if query_text:
        like = f"%{query_text}%"
        query = query.filter(
            or_(
                GovernmentScheme.name.ilike(like),
                GovernmentScheme.department.ilike(like),
                GovernmentScheme.summary.ilike(like),
            )
        )
    if category != "all":
        query = query.filter(GovernmentScheme.category == category)
    if level != "all":
        query = query.filter(GovernmentScheme.level == level)
    if status == "active":
        query = query.filter(GovernmentScheme.is_active.is_(True))
    elif status == "inactive":
        query = query.filter(GovernmentScheme.is_active.is_(False))

    rows = query.order_by(
        GovernmentScheme.is_active.desc(),
        GovernmentScheme.level.asc(),
        GovernmentScheme.name.asc(),
    ).all()
    all_schemes = GovernmentScheme.query.all()
    usage = {
        scheme.id: SchemeApplication.query.filter_by(scheme_id=scheme.id).count()
        for scheme in all_schemes
    }

    return render_template(
        "admin/schemes.html",
        rows=rows,
        usage=usage,
        q=query_text,
        category=category,
        level=level,
        status=status,
        categories=SCHEME_CATEGORIES,
        levels=SCHEME_LEVELS,
        total=len(all_schemes),
        active_count=sum(1 for scheme in all_schemes if scheme.is_active),
        needs_review=[
            scheme
            for scheme in all_schemes
            if scheme.is_active
            and (
                scheme.last_verified_on is None
                or (date.today() - scheme.last_verified_on).days > 365
            )
        ],
    )


@schemes_bp.route("/manage/new", methods=["GET", "POST"])
@admin_required
def scheme_new():
    form = {}
    error = None
    if request.method == "POST":
        payload, error = _scheme_payload()
        if payload:
            scheme = GovernmentScheme(**payload)
            db.session.add(scheme)
            log_audit(
                "SCHEME_CREATE",
                f"{current_user.full_name} added the government scheme '{scheme.name}' "
                f"({scheme.category_label}, {scheme.level_label}).",
                commit=False,
            )
            db.session.commit()
            flash(f"{scheme.name} added to the resident scheme directory.", "success")
            return redirect(url_for("schemes.manage"))
        form = request.form

    return render_template(
        "admin/scheme_form.html",
        scheme=None,
        form=form,
        error=error,
        categories=SCHEME_CATEGORIES,
        levels=SCHEME_LEVELS,
        states=INDIAN_STATES,
    )


@schemes_bp.route("/manage/<int:scheme_id>/edit", methods=["GET", "POST"])
@admin_required
def scheme_edit(scheme_id):
    scheme = db.get_or_404(GovernmentScheme, scheme_id)
    form = {}
    error = None
    if request.method == "POST":
        payload, error = _scheme_payload(scheme)
        if payload:
            for field, value in payload.items():
                setattr(scheme, field, value)
            log_audit(
                "SCHEME_UPDATE",
                f"{current_user.full_name} updated the government scheme '{scheme.name}' "
                f"(last verified {scheme.last_verified_on}).",
                commit=False,
            )
            db.session.commit()
            flash(f"{scheme.name} updated.", "success")
            return redirect(url_for("schemes.manage"))
        form = request.form

    return render_template(
        "admin/scheme_form.html",
        scheme=scheme,
        form=form,
        error=error,
        categories=SCHEME_CATEGORIES,
        levels=SCHEME_LEVELS,
        states=INDIAN_STATES,
    )


@schemes_bp.route("/manage/<int:scheme_id>/toggle", methods=["POST"])
@admin_required
def scheme_toggle(scheme_id):
    scheme = db.get_or_404(GovernmentScheme, scheme_id)
    scheme.is_active = not scheme.is_active
    log_audit(
        "SCHEME_STATUS",
        f"{current_user.full_name} marked '{scheme.name}' as "
        f"{'active' if scheme.is_active else 'inactive'} for residents.",
        commit=False,
    )
    db.session.commit()
    flash(
        f"{scheme.name} is now {'visible to residents' if scheme.is_active else 'hidden from residents'}.",
        "success" if scheme.is_active else "warning",
    )
    return redirect(
        _safe_redirect_target(request.form.get("next"), url_for("schemes.manage"))
    )
