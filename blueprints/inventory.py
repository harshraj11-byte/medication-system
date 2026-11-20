"""Inventory: batch stock, low stock / expiry alerts and restocking."""
from datetime import date, datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required

from decorators import admin_required, caregiver_required
from extensions import db
from models import Inventory, Medicine
from utils import log_audit

inventory_bp = Blueprint("inventory", __name__, url_prefix="/inventory")


def _parse_date(value, fallback=None):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return fallback


def _float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


@inventory_bp.route("/")
@login_required
def index():
    status = request.args.get("status") or "all"
    query_text = (request.args.get("q") or "").strip()

    query = Inventory.query.join(Medicine, Inventory.medicine_id == Medicine.id)
    if query_text:
        like = f"%{query_text}%"
        query = query.filter(
            db.or_(
                Medicine.name.ilike(like),
                Medicine.generic_name.ilike(like),
                Inventory.batch_number.ilike(like),
                Inventory.supplier_name.ilike(like),
            )
        )
    batches = query.order_by(Inventory.expiry_date.asc()).all()

    if status == "low":
        batches = [b for b in batches if b.is_low_stock and not b.is_expired]
    elif status == "expiring":
        batches = [b for b in batches if b.is_expiring_soon]
    elif status == "expired":
        batches = [b for b in batches if b.is_expired]
    elif status == "out":
        batches = [b for b in batches if b.current_quantity <= 0]

    all_batches = Inventory.query.all()
    summary = {
        "batches": len(all_batches),
        "low": sum(1 for b in all_batches if b.is_low_stock and not b.is_expired),
        "expiring": sum(1 for b in all_batches if b.is_expiring_soon),
        "expired": sum(1 for b in all_batches if b.is_expired),
        "value": round(
            sum(b.current_quantity * (b.unit_cost or 0) for b in all_batches if not b.is_expired), 2
        ),
    }

    return render_template(
        "inventory/index.html",
        batches=batches,
        status=status,
        q=query_text,
        summary=summary,
        medicines=Medicine.query.order_by(Medicine.name.asc()).all(),
        today=date.today(),
    )


@inventory_bp.route("/restock", methods=["POST"])
@caregiver_required
def restock():
    medicine_id = request.form.get("medicine_id", type=int)
    medicine = db.session.get(Medicine, medicine_id) if medicine_id else None
    if medicine is None:
        flash("Select a valid medicine to restock.", "danger")
        return redirect(url_for("inventory.index"))

    quantity = _float(request.form.get("quantity"), 0)
    if quantity <= 0:
        flash("Restock quantity must be greater than zero.", "danger")
        return redirect(url_for("inventory.index"))

    expiry = _parse_date(request.form.get("expiry_date"))
    if expiry is None:
        flash("A valid expiry date is required for the stock batch.", "danger")
        return redirect(url_for("inventory.index"))

    batch_number = (request.form.get("batch_number") or "").strip()
    if not batch_number:
        batch_number = f"{medicine.name[:3].upper()}-{datetime.now().strftime('%y%m%d%H%M')}"

    supplier = (request.form.get("supplier_name") or "").strip() or None
    unit_cost = _float(request.form.get("unit_cost"), 0)
    threshold = _float(request.form.get("min_threshold"), 0)

    batch = Inventory.query.filter(
        Inventory.medicine_id == medicine.id,
        db.func.lower(Inventory.batch_number) == batch_number.lower(),
    ).first()

    if batch:
        batch.current_quantity = round(batch.current_quantity + quantity, 3)
        batch.expiry_date = expiry
        if supplier:
            batch.supplier_name = supplier
        if unit_cost:
            batch.unit_cost = unit_cost
        if threshold:
            batch.min_threshold = threshold
        action = "RESTOCK_BATCH"
    else:
        batch = Inventory(
            medicine_id=medicine.id,
            batch_number=batch_number,
            current_quantity=quantity,
            min_threshold=threshold,
            expiry_date=expiry,
            supplier_name=supplier,
            unit_cost=unit_cost,
        )
        db.session.add(batch)
        action = "STOCK_NEW_BATCH"

    db.session.commit()
    log_audit(
        action,
        f"{medicine.name}: +{quantity:g} {medicine.unit} into batch {batch.batch_number} "
        f"(expires {expiry.isoformat()}).",
    )
    flash(
        f"{quantity:g} {medicine.unit} of {medicine.name} added to batch {batch.batch_number}.",
        "success",
    )
    return redirect(url_for("inventory.index"))


@inventory_bp.route("/batches/<int:batch_id>/edit", methods=["POST"])
@admin_required
def edit_batch(batch_id):
    batch = db.get_or_404(Inventory, batch_id)
    quantity = _float(request.form.get("current_quantity"), batch.current_quantity)
    threshold = _float(request.form.get("min_threshold"), batch.min_threshold)
    expiry = _parse_date(request.form.get("expiry_date"), batch.expiry_date)

    batch.current_quantity = max(quantity, 0)
    batch.min_threshold = max(threshold, 0)
    batch.expiry_date = expiry
    batch.supplier_name = (request.form.get("supplier_name") or "").strip() or batch.supplier_name
    batch.unit_cost = _float(request.form.get("unit_cost"), batch.unit_cost or 0)
    db.session.commit()
    log_audit(
        "STOCK_ADJUST",
        f"Adjusted batch {batch.batch_number} ({batch.medicine.name}) to "
        f"{batch.current_quantity:g} {batch.medicine.unit}.",
    )
    flash(f"Batch {batch.batch_number} updated.", "success")
    return redirect(url_for("inventory.index"))


@inventory_bp.route("/batches/<int:batch_id>/delete", methods=["POST"])
@admin_required
def delete_batch(batch_id):
    batch = db.get_or_404(Inventory, batch_id)
    label = f"{batch.medicine.name} batch {batch.batch_number}"
    db.session.delete(batch)
    db.session.commit()
    log_audit("STOCK_DELETE", f"Removed stock batch {label}.")
    flash(f"{label} removed.", "success")
    return redirect(url_for("inventory.index"))
