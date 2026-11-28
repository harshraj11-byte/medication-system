"""Authentication: session login, logout and role aware redirects."""
from datetime import datetime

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

        if user.must_change_password:
            flash(
                "This is a temporary password. Choose your own password to continue.",
                "warning",
            )
            return redirect(url_for("auth.change_password"))

        flash(f"Welcome back, {user.full_name}.", "success")

        target = _safe_next(request.args.get("next"))
        return redirect(target or url_for("index"))

    return render_template("auth/login.html", username="")


@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    """Force a new password after an administrator issues a temporary one."""
    if request.method == "POST":
        current_password = request.form.get("current_password") or ""
        new_password = request.form.get("new_password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        errors = []
        if not current_user.check_password(current_password):
            errors.append("Your current password is not correct.")
        if len(new_password) < 8:
            errors.append("The new password must be at least 8 characters.")
        if new_password != confirm_password:
            errors.append("The new password and its confirmation do not match.")
        if new_password and new_password == current_password:
            errors.append("Choose a password different from the temporary one.")

        if errors:
            for message in errors:
                flash(message, "danger")
            return render_template(
                "auth/change_password.html", temporary=current_user.must_change_password
            )

        current_user.set_password(new_password)
        current_user.must_change_password = False
        current_user.password_changed_at = datetime.now()
        log_audit(
            "PASSWORD_CHANGED",
            f"{current_user.full_name} replaced the temporary password.",
            user=current_user,
            commit=False,
        )
        db.session.commit()
        flash("Your password has been updated.", "success")
        return redirect(url_for("index"))

    return render_template(
        "auth/change_password.html", temporary=current_user.must_change_password
    )


@auth_bp.route("/logout", methods=["POST", "GET"])
@login_required
def logout():
    log_audit("LOGOUT", f"{current_user.full_name} signed out.", user=current_user)
    logout_user()
    flash("You have been signed out.", "info")
    return redirect(url_for("auth.login"))
