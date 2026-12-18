import hashlib
import hmac
import os
import time
import uuid
from datetime import datetime, timezone

from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, current_user
from ..extensions import db
from ..models import User, StudentProfile, InstitutionProfile, UserSettings, AdminLoginAttempt

bp = Blueprint("auth", __name__, url_prefix="/auth")


def uid():
    return str(uuid.uuid4())


def authenticate(email, password):
    user = User.query.filter_by(email=email.strip().lower()).first()
    if user and user.role != "admin" and user.check_password(password) and user.account_status == "active":
        user.last_login_at = datetime.now(timezone.utc)
        db.session.commit()
        return user
    return None


def _admin_attempt_key(email):
    remote = request.headers.get("X-Forwarded-For", request.remote_addr or "unknown")
    return hashlib.sha256(f"{email.strip().lower()}|{remote}".encode("utf-8")).hexdigest()


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("home"))
    if request.method == "POST":
        role = request.form.get("role", "student").strip()
        name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        import re
        valid_email = re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) is not None

        if role not in ("student", "institution"):
            flash("Choose a valid account type.", "danger")
        elif not name or len(name) > 140 or not valid_email:
            flash("Enter a valid name and email address.", "danger")
        elif len(password) < 12:
            flash("Your password must contain at least 12 characters.", "danger")
        elif password != confirm_password:
            flash("Your passwords do not match.", "danger")
        elif User.query.filter_by(email=email).first():
            flash("An account with that email already exists.", "danger")
        else:
            # Email verification is deliberately not required at this stage.
            # Keep the verification flag truthful; account_status controls access.
            user = User(
                id=uid(), full_name=name, email=email, role=role,
                account_status="active", email_verified=False
            )
            user.set_password(password)
            db.session.add(user)
            db.session.flush()
            if role == "student":
                db.session.add(StudentProfile(id=uid(), user_id=user.id))
            else:
                db.session.add(InstitutionProfile(
                    id=uid(), user_id=user.id, institution_name=name, official_email=email
                ))
            db.session.add(UserSettings(id=uid(), user_id=user.id))
            db.session.commit()
            login_user(user)
            if role == "institution":
                flash("Institution account created. Your profile is awaiting administrator approval.", "success")
                return redirect(url_for("institution.dashboard"))
            flash("Account created. You can now browse and apply for published scholarships.", "success")
            return redirect(url_for("student.dashboard"))
    return render_template("auth/register.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = authenticate(request.form.get("email", ""), request.form.get("password", ""))
        if user:
            login_user(user, remember=bool(request.form.get("remember")))
            endpoint = {
                "institution": "institution.dashboard",
                "student": "student.dashboard",
            }.get(user.role, "home")
            return redirect(url_for(endpoint))
        flash("Invalid credentials or inactive account.", "danger")
    return render_template("auth/login.html", admin_login=False)


@bp.route("/admin-login", methods=["GET", "POST"])
def admin_login():
    if current_user.is_authenticated and current_user.role == "admin":
        return redirect(url_for("admin.dashboard"))

    if request.method == "POST":
        pin = request.form.get("pin", "")
        expected_email = os.getenv("SCHOLARBOARD_ADMIN_EMAIL", "").strip().lower()
        expected_pin = os.getenv("SCHOLARBOARD_ADMIN_PIN", "")

        # The PIN page intentionally does not ask for an email. If an email is
        # configured, use that exact administrator; otherwise use the first
        # active administrator already provisioned in the database.
        admin_query = User.query.filter_by(role="admin", account_status="active")
        if expected_email:
            admin_user = admin_query.filter_by(email=expected_email).first()
        else:
            admin_user = admin_query.order_by(User.created_at.asc()).first()

        attempt_identity = admin_user.email if admin_user else (expected_email or "unconfigured-admin")
        attempt_key = _admin_attempt_key(attempt_identity)
        now = time.time()
        attempt = db.session.get(AdminLoginAttempt, attempt_key)

        if attempt and attempt.locked_until > now:
            flash("Too many failed attempts. Please try again later.", "danger")
        elif not expected_pin:
            flash("Administrator PIN is missing from the hosting environment. Set SCHOLARBOARD_ADMIN_PIN in Abasthan.", "danger")
        elif admin_user is None:
            flash("No active administrator account was found in the production database. Configure SCHOLARBOARD_ADMIN_EMAIL for an existing admin account or provision one.", "danger")
        else:
            valid = hmac.compare_digest(pin, expected_pin)
            if valid:
                if attempt:
                    db.session.delete(attempt)
                admin_user.last_login_at = datetime.now(timezone.utc)
                db.session.commit()
                login_user(admin_user, remember=bool(request.form.get("remember")))
                return redirect(url_for("admin.dashboard"))

            if attempt is None:
                attempt = AdminLoginAttempt(id=attempt_key, failed_attempts=0, locked_until=0)
                db.session.add(attempt)
            attempt.failed_attempts += 1
            if attempt.failed_attempts >= 5:
                attempt.failed_attempts = 0
                attempt.locked_until = now + 900
            db.session.commit()
            flash("Incorrect administrator PIN.", "danger")

    return render_template("auth/login.html", admin_login=True)


@bp.post("/logout")
def logout():
    logout_user()
    return redirect(url_for("home"))
