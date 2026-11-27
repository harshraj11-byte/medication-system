"""ElderMed application factory."""
import os
from datetime import date, datetime, timedelta

from flask import Flask, redirect, render_template, url_for
from flask_login import current_user
from sqlalchemy import inspect

from config import Config
from extensions import db, login_manager
from models import User
from security import generate_csrf_token, validate_csrf
from utils import current_shift, low_stock_count, overdue_schedules


def create_app(config_class=Config, seed=True):
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_object(config_class)

    os.makedirs(os.path.join(os.path.dirname(__file__), "instance"), exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    app.before_request(validate_csrf)

    from blueprints.admin import admin_bp
    from blueprints.auth import auth_bp
    from blueprints.caregiver import caregiver_bp
    from blueprints.inventory import inventory_bp
    from blueprints.notifications import notifications_bp
    from blueprints.reports import reports_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(caregiver_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(notifications_bp)
    app.register_blueprint(reports_bp)

    register_cli(app)
    register_template_helpers(app)
    register_error_handlers(app)
    register_routes(app)

    with app.app_context():
        db.create_all()
        if seed and not inspect(db.engine).has_table("users"):
            from seed import seed_database

            seed_database()
        elif seed and User.query.count() == 0:
            from seed import seed_database

            seed_database()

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
            except Exception:  # pragma: no cover - defensive on empty db
                data["nav_low_stock"] = 0
                data["nav_overdue"] = 0
        return data


def register_error_handlers(app):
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
