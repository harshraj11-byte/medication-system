"""Authentication: session login, logout and role aware redirects."""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from extensions import db
from models import User
from utils import log_audit

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _safe_next(target):
    """Only allow relative in-app redirect targets."""
    if target and target.startswith("/") and not target.startswith("//"):
        return target
    return None


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == "POST":
        identifier = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        remember = request.form.get("remember") == "on"

        user = (
            User.query.filter(
                db.or_(User.username.ilike(identifier), User.email.ilike(identifier))
            ).first()
            if identifier
            else None
        )

        if user is None or not user.check_password(password):
            flash("Invalid username or password. Please try again.", "danger")
            return render_template("auth/login.html", username=identifier), 401

        if not user.is_active:
            flash("This account has been deactivated. Contact the administrator.", "danger")
            return render_template("auth/login.html", username=identifier), 403

        login_user(user, remember=remember)
        log_audit("LOGIN", f"{user.full_name} signed in as {user.role}.", user=user)
        flash(f"Welcome back, {user.full_name}.", "success")

        target = _safe_next(request.args.get("next"))
        return redirect(target or url_for("index"))

    return render_template("auth/login.html", username="")


@auth_bp.route("/logout", methods=["POST", "GET"])
@login_required
def logout():
    log_audit("LOGOUT", f"{current_user.full_name} signed out.", user=current_user)
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
