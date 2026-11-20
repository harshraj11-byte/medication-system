"""Route guards for role based access control."""
from functools import wraps

from flask import abort, flash, redirect, request, url_for
from flask_login import current_user


def _deny(message):
    flash(message, "danger")
    return redirect(url_for("auth.login", next=request.path))


def admin_required(view):
    """Allow administrators only."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return _deny("Please sign in to continue.")
        if getattr(current_user, "role", None) != "admin":
            abort(403)
        return view(*args, **kwargs)

    return wrapper


def caregiver_required(view):
    """Allow caregivers (and administrators, who supervise the floor)."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user.is_authenticated:
            return _deny("Please sign in to continue.")
        if getattr(current_user, "role", None) not in ("caregiver", "admin"):
            abort(403)
        return view(*args, **kwargs)

    return wrapper
