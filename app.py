"""ElderMed application factory."""
import os
from datetime import date, datetime, timedelta

from flask import Flask, flash, redirect, render_template, request, url_for
from flask_login import current_user, logout_user
from sqlalchemy import inspect

from config import Config
from extensions import db, login_manager
from models import PrescriptionDocument, User
from schemes_data import sync_government_schemes
from security import generate_csrf_token, validate_csrf
from utils import (
    backfill_caregiver_codes,
    current_shift,
    low_stock_count,
    overdue_schedules,
)


# Columns added after the first release of the schema. The project has no migration
# tool, so they are added in place; existing staff accounts and records are untouched.
USER_COLUMN_UPGRADES = {
    "caregiver_code": "VARCHAR(20)",
    "joining_date": "DATE",
    "must_change_password": "BOOLEAN NOT NULL DEFAULT 0",
    "temp_password_issued_at": "DATETIME",
    "password_changed_at": "DATETIME",
}


def upgrade_user_table():
    """Bring an existing database up to date with the caregiver account columns."""
    inspector = inspect(db.engine)
    if not inspector.has_table("users"):
        return
    existing = {column["name"] for column in inspector.get_columns("users")}
    with db.engine.begin() as connection:
        for name, ddl in USER_COLUMN_UPGRADES.items():
            if name not in existing:
                connection.execute(db.text(f"ALTER TABLE users ADD COLUMN {name} {ddl}"))
        connection.execute(
            db.text(
                "CREATE UNIQUE INDEX IF NOT EXISTS ix_users_caregiver_code "
                "ON users (caregiver_code)"
            )
        )


def create_app(config_class=Config, seed=True):
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(config_class)

    os.makedirs(os.path.join(os.path.dirname(__file__), "instance"), exist_ok=True)
    os.makedirs(app.config.get("PRESCRIPTION_UPLOAD_FOLDER"), exist_ok=True)
    os.makedirs(app.config.get("SCHEME_UPLOAD_FOLDER"), exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    app.before_request(validate_csrf)

    @app.before_request
    def _enforce_account_state():
        """Deactivated accounts lose access at once; temporary passwords must be replaced."""
        if not current_user.is_authenticated:

            return None
        if not current_user.is_active:
            logout_user()
            flash("This account has been deactivated. Contact the administrator.", "danger")
            return redirect(url_for("auth.login"))
        if getattr(current_user, "must_change_password", False):
            allowed = {"auth.change_password", "auth.logout", "static"}
            if request.endpoint not in allowed:
                flash(
                    "Choose a new password to finish setting up your account.", "warning"
                )
                return redirect(url_for("auth.change_password"))
        return None

    @app.after_request
    def _private_pages(response):
        """Never let a shared browser cache pages containing resident information."""
        if (
            current_user.is_authenticated
            and request.method == "GET"
            and response.mimetype == "text/html"
        ):
            response.headers["Cache-Control"] = "no-store"
        return response

    from blueprints.admin import admin_bp
    from blueprints.auth import auth_bp
    from blueprints.caregiver import caregiver_bp
    from blueprints.inventory import inventory_bp
    from blueprints.notifications import notifications_bp
    from blueprints.reports import reports_bp
    from blueprints.resident import resident_bp
    from blueprints.schemes import schemes_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(caregiver_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(resident_bp)
    app.register_blueprint(schemes_bp)

    register_cli(app)
    register_template_helpers(app)
    register_error_handlers(app)
    register_routes(app)

    with app.app_context():
        db.create_all()
        upgrade_user_table()
        if seed and not inspect(db.engine).has_table("users"):
            from seed import seed_database

            seed_database()
        elif seed and User.query.count() == 0:
            from seed import seed_database

            seed_database()
        backfill_caregiver_codes()
        # Publish the verified scheme catalogue once; administrator edits are kept.
        sync_government_schemes()

    return app


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (TypeError, ValueError):
        return None


def register_routes(app):
    @app.route("/")
    def index():
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login"))
        if current_user.is_admin:
            return redirect(url_for("admin.dashboard"))
        if current_user.is_family:
            return redirect(url_for("resident.index"))
        return redirect(url_for("caregiver.dashboard"))

    @app.route("/health")
    def health():
        return {"status": "ok", "app": "ElderMed"}


def register_template_helpers(app):
    from utils import time_label

    @app.template_filter("time12")
    def time12(value):
        return time_label(value)

    @app.template_filter("nice_date")
    def nice_date(value, fmt="%d %b %Y"):
        if not value:
            return "—"
        return value.strftime(fmt)

    @app.template_filter("datetime12")
    def datetime12(value):
        if not value:
            return "—"
        return value.strftime("%d %b %Y, %I:%M %p").replace(" 0", " ")

    @app.template_filter("money")
    def money(value):
        try:
            return f"${float(value or 0):,.2f}"
        except (TypeError, ValueError):
            return "$0.00"

    @app.context_processor
    def inject_globals():
        data = {
            "now": datetime.now(),
            "today": date.today(),
            "current_shift_key": current_shift(),
            "csrf_token": generate_csrf_token,
            "timedelta": timedelta,
        }
        if current_user.is_authenticated:
            try:
                data["nav_low_stock"] = low_stock_count()
                data["nav_overdue"] = len(overdue_schedules())
                if current_user.is_family:
                    family_residents = current_user.accessible_residents
                    active_id = (request.view_args or {}).get("resident_id")
                    active = next(
                        (r for r in family_residents if r.id == active_id), None
                    )
                    data["nav_family_residents"] = family_residents
                    data["nav_primary_resident"] = (
                        active or (family_residents[0] if family_residents else None)
                    )
                if current_user.is_staff:
                    data["nav_pending_documents"] = PrescriptionDocument.query.filter_by(
                        review_status="pending"
                    ).count()
            except Exception:  # pragma: no cover - defensive on empty db
                data["nav_low_stock"] = 0
                data["nav_overdue"] = 0
                data["nav_family_residents"] = []
                data["nav_primary_resident"] = None
                data["nav_pending_documents"] = 0
        return data


def register_error_handlers(app):
    @app.errorhandler(413)
    def request_too_large(error):
        return (
            render_template(
                "error.html",
                code=413,
                title="File is too large",
                message="The uploaded file exceeds the 10 MB limit. Please upload a smaller PDF or image.",
            ),
            413,
        )

    @app.errorhandler(400)
    def bad_request(error):
        return (
            render_template(
                "error.html",
                code=400,
                title="Request could not be processed",
                message=getattr(error, "description", "Invalid request. Please reload and try again."),
            ),
            400,
        )

    @app.errorhandler(403)
    def forbidden(error):
        return (
            render_template(
                "error.html",
                code=403,
                title="Access denied",
                message="Your role does not allow this action. Please contact the administrator.",
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(error):
        return (
            render_template(
                "error.html",
                code=404,
                title="Page not found",
                message="The page or record you requested does not exist.",
            ),
            404,
        )

    @app.errorhandler(500)
    def server_error(error):  # pragma: no cover
        db.session.rollback()
        return (
            render_template(
                "error.html",
                code=500,
                title="Something went wrong",
                message="The action could not be completed. Please try again.",
            ),
            500,
        )


def register_cli(app):
    @app.cli.command("seed")
    def seed_command():
        """Reset the database and load the demo dataset."""
        from seed import seed_database

        summary = seed_database()
        print("Seeded ElderMed demo data:", summary)

    @app.cli.command("init-db")
    def init_db_command():
        """Create all database tables."""
        db.create_all()
        print("Database tables created.")


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
