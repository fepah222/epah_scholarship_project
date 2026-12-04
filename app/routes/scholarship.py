import re
import uuid
from datetime import date
from urllib.parse import urlparse

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import (
    Application,
    InstitutionProfile,
    SavedScholarship,
    Scholarship,
    StudentProfile,
)

bp = Blueprint("scholarships", __name__, url_prefix="/scholarships")


def uid():
    return str(uuid.uuid4())


def slugify(value):
    base = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return f"{base or 'scholarship'}-{uuid.uuid4().hex[:6]}"


def parse_optional_date(value, label):
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{label} must be a valid date.")


def public_scholarships_query():
    return Scholarship.query.join(InstitutionProfile).filter(
        Scholarship.approval_status == "approved",
        Scholarship.publication_status == "published",
        InstitutionProfile.verification_status == "approved",
    )


def missing_student_profile_fields(profile, user):
    required = {
        "Phone number": user.phone,
        "Country": profile.country,
        "Region": profile.region,
        "City": profile.city,
        "Current institution": profile.current_institution,
        "Education level": profile.education_level,
        "Field of study": profile.field_of_study,
    }
    return [label for label, value in required.items() if not (value or "").strip()]


@bp.get("/")
def index():
    search = request.args.get("q", "").strip()
    query = public_scholarships_query()
    if search:
        query = query.filter(Scholarship.title.ilike(f"%{search}%"))
    scholarships = query.order_by(Scholarship.created_at.desc()).all()
    return render_template("scholarships/index.html", scholarships=scholarships, q=search)


@bp.get("/<slug>")
def detail(slug):
    scholarship = public_scholarships_query().filter(Scholarship.slug == slug).first_or_404()
    already_applied = False
    is_saved = False
    if current_user.is_authenticated and current_user.role == "student":
        profile = StudentProfile.query.filter_by(user_id=current_user.id).first()
        if profile:
            already_applied = Application.query.filter_by(
                scholarship_id=scholarship.id, student_id=profile.id
            ).first() is not None
            is_saved = SavedScholarship.query.filter_by(
                scholarship_id=scholarship.id, student_id=profile.id
            ).first() is not None
    return render_template(
        "scholarships/detail.html",
        scholarship=scholarship,
        already_applied=already_applied,
        is_saved=is_saved,
        today=date.today(),
    )


@bp.route("/create", methods=["GET", "POST"])
@login_required
def create():
    if current_user.role != "institution":
        abort(403)
    institution = InstitutionProfile.query.filter_by(user_id=current_user.id).first_or_404()
    if institution.verification_status != "approved":
        flash("Your institution must be approved by an administrator before publishing scholarships.", "warning")
        return redirect(url_for("institution.dashboard"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        external_url = request.form.get("external_application_url", "").strip()
        try:
            opening_date = parse_optional_date(request.form.get("application_open_date"), "Opening date")
            deadline = parse_optional_date(request.form.get("application_deadline"), "Deadline")
            positions_raw = request.form.get("available_positions", "").strip()
            positions = int(positions_raw) if positions_raw else None
            if not title or not description:
                raise ValueError("Title and description are required.")
            if opening_date and deadline and opening_date > deadline:
                raise ValueError("The application opening date cannot be after the deadline.")
            if positions is not None and positions < 1:
                raise ValueError("Available positions must be at least 1.")
            if external_url:
                parsed = urlparse(external_url)
                if parsed.scheme not in ("http", "https") or not parsed.netloc:
                    raise ValueError("The external application link must be a valid http or https URL.")
        except ValueError as error:
            flash(str(error), "danger")
            return render_template("scholarships/create.html"), 400

        scholarship = Scholarship(
            id=uid(),
            institution_id=institution.id,
            title=title,
            slug=slugify(title),
            description=description,
            category=request.form.get("category", "").strip() or None,
            funding_type=request.form.get("funding_type", "").strip() or None,
            benefits=request.form.get("benefits", "").strip() or None,
            eligibility=request.form.get("eligibility", "").strip() or None,
            academic_requirements=request.form.get("academic_requirements", "").strip() or None,
            country_eligibility=request.form.get("country_eligibility", "").strip() or None,
            application_open_date=opening_date,
            application_deadline=deadline,
            available_positions=positions,
            application_method="external" if external_url else "platform",
            external_application_url=external_url or None,
            approval_status="pending",
            publication_status="draft",
        )
        db.session.add(scholarship)
        db.session.commit()
        flash("Your scholarship has been submitted for administrator review. It will become public after approval.", "success")
        return redirect(url_for("institution.dashboard"))

    return render_template("scholarships/create.html")


@bp.post("/<scholarship_id>/apply")
@login_required
def apply(scholarship_id):
    if current_user.role != "student":
        abort(403)
    scholarship = public_scholarships_query().filter(Scholarship.id == scholarship_id).first_or_404()
    profile = StudentProfile.query.filter_by(user_id=current_user.id).first_or_404()

    missing = missing_student_profile_fields(profile, current_user)
    if missing:
        flash("Complete your student profile before applying. Missing: " + ", ".join(missing), "warning")
        return redirect(url_for("student.edit_profile", next=url_for("scholarships.detail", slug=scholarship.slug)))

    today = date.today()
    if scholarship.application_open_date and scholarship.application_open_date > today:
        flash("Applications for this scholarship have not opened yet.", "warning")
    elif scholarship.application_deadline and scholarship.application_deadline < today:
        flash("This scholarship deadline has passed.", "warning")
    elif scholarship.application_method == "external":
        flash("This scholarship uses an external application process. Use the institution's application link.", "info")
    elif scholarship.available_positions is not None and Application.query.filter_by(scholarship_id=scholarship.id).count() >= scholarship.available_positions:
        flash("All available positions for this scholarship have been filled.", "warning")
    elif Application.query.filter_by(scholarship_id=scholarship.id, student_id=profile.id).first():
        flash("You have already applied for this scholarship.", "info")
    else:
        application = Application(
            id=uid(),
            scholarship_id=scholarship.id,
            student_id=profile.id,
            application_reference="EN-" + uuid.uuid4().hex[:10].upper(),
            cover_letter=request.form.get("cover_letter", "").strip(),
            application_status="submitted",
        )
        db.session.add(application)
        try:
            db.session.commit()
            flash("Your application has been submitted successfully.", "success")
        except Exception:
            db.session.rollback()
            flash("Your application could not be saved. Please try again.", "danger")

    return redirect(url_for("scholarships.detail", slug=scholarship.slug))


@bp.post("/<scholarship_id>/save")
@login_required
def save(scholarship_id):
    if current_user.role != "student":
        abort(403)
    profile = StudentProfile.query.filter_by(user_id=current_user.id).first_or_404()
    scholarship = public_scholarships_query().filter(Scholarship.id == scholarship_id).first_or_404()

    existing = SavedScholarship.query.filter_by(
        student_id=profile.id, scholarship_id=scholarship.id
    ).first()
    if existing:
        db.session.delete(existing)
        flash("Scholarship removed from your saved list.", "success")
    else:
        db.session.add(SavedScholarship(
            id=uid(), student_id=profile.id, scholarship_id=scholarship.id
        ))
        flash("Scholarship saved to your account.", "success")
    db.session.commit()
    return redirect(url_for("scholarships.detail", slug=scholarship.slug))
