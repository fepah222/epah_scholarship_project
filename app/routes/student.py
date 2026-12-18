import uuid

import pycountry
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, abort
from flask_login import login_required, current_user

from ..extensions import db
from ..models import (
    StudentProfile, StudentAcademicProfile, InstitutionProfile, Scholarship,
    Application, SavedScholarship,
)
from ..uploads import save_public_image, remove_public_image

bp = Blueprint("student", __name__, url_prefix="/student")

FIELDS = [
    ("agriculture", "Agriculture and Veterinary Sciences"),
    ("arts", "Arts and Humanities"),
    ("business", "Business, Administration and Law"),
    ("education", "Education"),
    ("engineering", "Engineering, Manufacturing and Construction"),
    ("health", "Health and Welfare"),
    ("ict", "Information and Communication Technologies"),
    ("services", "Services"),
    ("natural_sciences", "Natural Sciences, Mathematics and Statistics"),
    ("social_sciences", "Social Sciences, Journalism and Information"),
]
LEVELS = [
    ("primary", "Primary education"),
    ("lower_secondary", "Lower secondary education"),
    ("upper_secondary", "Upper secondary education"),
    ("post_secondary", "Post-secondary non-tertiary education"),
    ("short_cycle_tertiary", "Short-cycle tertiary education"),
    ("bachelor", "Bachelor's or equivalent"),
    ("master", "Master's or equivalent"),
    ("doctoral", "Doctoral or equivalent"),
    ("vocational", "Technical and vocational education"),
    ("other", "Other / not listed"),
]
QUALIFICATIONS = [
    "Secondary School Certificate", "GCE Ordinary Level", "GCE Advanced Level",
    "Baccalaureate", "BTS", "HND", "Associate Degree", "Diploma",
    "Higher National Diploma", "Bachelor's Degree", "Postgraduate Diploma",
    "Master's Degree", "Doctoral Degree", "Professional Certificate",
    "Technical/Vocational Certificate", "Other / not listed",
]
GENERIC_STAGES = {
    "primary": ["Grade 1", "Grade 2", "Grade 3", "Grade 4", "Grade 5", "Grade 6"],
    "lower_secondary": ["Year 1", "Year 2", "Year 3"],
    "upper_secondary": ["Year 1", "Year 2", "Year 3"],
    "post_secondary": ["Year 1", "Year 2"],
    "short_cycle_tertiary": ["Year 1", "Year 2", "Year 3"],
    "bachelor": ["Year 1", "Year 2", "Year 3", "Year 4", "Year 5", "Year 6"],
    "master": ["Year 1", "Year 2", "Year 3"],
    "doctoral": ["Year 1", "Year 2", "Year 3", "Year 4", "Year 5"],
    "vocational": ["Level 1", "Level 2", "Level 3", "Level 4", "Level 5"],
    "other": ["Other / not listed"],
}
COUNTRY_STAGES = {
    "CM": {
        "lower_secondary": ["Form 1", "Form 2", "Form 3", "6ème", "5ème", "4ème"],
        "upper_secondary": ["Form 4", "Form 5", "Lower Sixth", "Upper Sixth", "3ème", "Seconde", "Première", "Terminale"],
        "short_cycle_tertiary": ["HND Year 1", "HND Year 2", "BTS Year 1", "BTS Year 2"],
    },
    "NG": {
        "lower_secondary": ["JSS 1", "JSS 2", "JSS 3"],
        "upper_secondary": ["SS 1", "SS 2", "SS 3"],
    },
    "US": {
        "lower_secondary": ["Grade 6", "Grade 7", "Grade 8"],
        "upper_secondary": ["Grade 9", "Grade 10", "Grade 11", "Grade 12"],
        "bachelor": ["Freshman (Year 1)", "Sophomore (Year 2)", "Junior (Year 3)", "Senior (Year 4)"],
    },
    "GB": {
        "lower_secondary": ["Year 7", "Year 8", "Year 9"],
        "upper_secondary": ["Year 10", "Year 11", "Year 12", "Year 13"],
        "bachelor": ["Year 1", "Year 2", "Year 3", "Year 4"],
    },
    "FR": {
        "lower_secondary": ["Sixième", "Cinquième", "Quatrième", "Troisième"],
        "upper_secondary": ["Seconde", "Première", "Terminale"],
        "bachelor": ["Licence 1", "Licence 2", "Licence 3"],
        "master": ["Master 1", "Master 2"],
    },
}


def profile():
    return StudentProfile.query.filter_by(user_id=current_user.id).first()


def require_student():
    if current_user.role != "student":
        abort(403)


@bp.get("/academic/countries")
@login_required
def academic_countries():
    require_student()
    return jsonify([
        {"code": country.alpha_2, "name": country.name}
        for country in sorted(pycountry.countries, key=lambda item: item.name)
    ])


@bp.get("/academic/options")
@login_required
def academic_options():
    require_student()
    country_code = request.args.get("country", "").upper()
    level = request.args.get("level", "")
    country = pycountry.countries.get(alpha_2=country_code)
    if not country:
        return jsonify({"error": "Choose a valid country."}), 400
    systems = ["National education system", "International curriculum", "Other / not listed"]
    if country_code == "CM":
        systems = ["English-speaking subsystem", "French-speaking subsystem", "Technical / vocational", "International curriculum", "Other / not listed"]
    stages = COUNTRY_STAGES.get(country_code, {}).get(level, GENERIC_STAGES.get(level, []))
    return jsonify({"systems": systems, "stages": stages, "fields": [{"code": code, "name": name} for code, name in FIELDS], "qualifications": QUALIFICATIONS})


@bp.get("/dashboard")
@login_required
def dashboard():
    if current_user.role != "student":
        return redirect(url_for("home"))
    student = profile()
    saved = SavedScholarship.query.filter_by(student_id=student.id).count() if student else 0
    applications = Application.query.filter_by(student_id=student.id).count() if student else 0
    scholarships = (
        Scholarship.query.join(InstitutionProfile)
        .filter(
            Scholarship.approval_status == "approved",
            Scholarship.publication_status == "published",
            InstitutionProfile.verification_status == "approved",
        )
        .order_by(Scholarship.created_at.desc()).all()
    )
    return render_template(
        "student/dashboard.html", profile=student, scholarships=scholarships,
        saved=saved, applications=applications
    )


@bp.get("/saved")
@login_required
def saved_scholarships():
    if current_user.role != "student":
        return redirect(url_for("home"))
    student = profile()
    scholarships = []
    if student:
        scholarships = (
            Scholarship.query.join(
                SavedScholarship,
                SavedScholarship.scholarship_id == Scholarship.id,
            )
            .join(InstitutionProfile)
            .filter(
                SavedScholarship.student_id == student.id,
                Scholarship.approval_status == "approved",
                Scholarship.publication_status == "published",
                InstitutionProfile.verification_status == "approved",
            )
            .order_by(SavedScholarship.created_at.desc())
            .all()
        )
    return render_template("student/saved.html", scholarships=scholarships)


@bp.get("/applications")
@login_required
def applications():
    if current_user.role != "student":
        return redirect(url_for("home"))
    student = profile()
    records = (
        Application.query.filter_by(student_id=student.id)
        .order_by(Application.submitted_at.desc()).all()
        if student else []
    )
    return render_template("student/applications.html", applications=records)


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def edit_profile():
    student = profile()
    if current_user.role != "student" or not student:
        flash("Student profile not found.", "danger")
        return redirect(url_for("home"))

    academic = StudentAcademicProfile.query.filter_by(student_id=student.id).first()
    if request.method == "POST":
        for field in ("region", "city", "biography", "current_institution"):
            setattr(student, field, request.form.get(field, "").strip())

        country_code = request.form.get("country_code", "").upper().strip()
        country = pycountry.countries.get(alpha_2=country_code)
        level = request.form.get("education_level_code", "").strip()
        valid_levels = {code for code, _label in LEVELS}
        field_code = request.form.get("field_of_study_code", "").strip()
        valid_fields = {code for code, _label in FIELDS}

        if country_code and not country:
            flash("Please choose a valid country of study.", "danger")
            return render_template("student/profile.html", profile=student, academic=academic,
                                   countries=sorted(pycountry.countries, key=lambda item: item.name),
                                   levels=LEVELS, fields=FIELDS), 400
        if level and level not in valid_levels:
            flash("Please choose a valid education level.", "danger")
            return render_template("student/profile.html", profile=student, academic=academic,
                                   countries=sorted(pycountry.countries, key=lambda item: item.name),
                                   levels=LEVELS, fields=FIELDS), 400
        if field_code and field_code not in valid_fields:
            flash("Please choose a valid field of study.", "danger")
            return render_template("student/profile.html", profile=student, academic=academic,
                                   countries=sorted(pycountry.countries, key=lambda item: item.name),
                                   levels=LEVELS, fields=FIELDS), 400

        if country and level:
            allowed_systems = ["National education system", "International curriculum", "Other / not listed"]
            if country_code == "CM":
                allowed_systems = ["English-speaking subsystem", "French-speaking subsystem", "Technical / vocational", "International curriculum", "Other / not listed"]
            selected_system = request.form.get("education_system", "").strip()
            selected_stage = request.form.get("academic_stage", "").strip()
            selected_qualification = request.form.get("qualification", "").strip()
            allowed_stages = COUNTRY_STAGES.get(country_code, {}).get(level, GENERIC_STAGES.get(level, [])) + ["Other / not listed"]
            if selected_system and selected_system not in allowed_systems:
                flash("Please choose a valid education system.", "danger")
                return render_template("student/profile.html", profile=student, academic=academic, countries=sorted(pycountry.countries, key=lambda item: item.name), levels=LEVELS, fields=FIELDS), 400
            if selected_stage and selected_stage not in allowed_stages:
                flash("Please choose a valid academic stage.", "danger")
                return render_template("student/profile.html", profile=student, academic=academic, countries=sorted(pycountry.countries, key=lambda item: item.name), levels=LEVELS, fields=FIELDS), 400
            if selected_qualification and selected_qualification not in QUALIFICATIONS:
                flash("Please choose a valid qualification.", "danger")
                return render_template("student/profile.html", profile=student, academic=academic, countries=sorted(pycountry.countries, key=lambda item: item.name), levels=LEVELS, fields=FIELDS), 400
            if academic is None:
                academic = StudentAcademicProfile(
                    id=str(uuid.uuid4()), student_id=student.id,
                    country_code=country_code, education_level_code=level,
                )
                db.session.add(academic)
            academic.country_code = country_code
            academic.education_system = selected_system[:120]
            academic.education_level_code = level
            academic.academic_stage = request.form.get("academic_stage_other", "").strip()[:100] if selected_stage == "Other / not listed" else selected_stage[:100]
            academic.qualification = request.form.get("qualification_other", "").strip()[:100] if selected_qualification == "Other / not listed" else selected_qualification[:100]
            academic.field_of_study_code = field_code or None
            academic.programme_name = request.form.get("programme_name", "").strip()[:180]
            academic.institution_name = request.form.get("academic_institution", "").strip()[:180]
            student.current_institution = academic.institution_name
            student.country = country.name
            student.education_level = dict(LEVELS).get(level, level)
            student.field_of_study = dict(FIELDS).get(field_code, request.form.get("field_of_study_other", "").strip())

        photo = request.files.get("profile_photo")
        if photo and photo.filename:
            try:
                new_path = save_public_image(photo, "students")
            except ValueError as error:
                flash(str(error), "danger")
                return render_template("student/profile.html", profile=student, academic=academic,
                                       countries=sorted(pycountry.countries, key=lambda item: item.name),
                                       levels=LEVELS, fields=FIELDS), 400
            remove_public_image(current_user.profile_photo)
            current_user.profile_photo = new_path
        db.session.commit()
        flash("Profile updated.", "success")
        return redirect(url_for("student.dashboard"))

    return render_template(
        "student/profile.html", profile=student, academic=academic,
        countries=sorted(pycountry.countries, key=lambda item: item.name),
        levels=LEVELS, fields=FIELDS,
    )
