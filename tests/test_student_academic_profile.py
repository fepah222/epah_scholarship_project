import uuid

from app.extensions import db
from app.models import User, StudentProfile, StudentAcademicProfile


def make_student():
    user = User(
        id=str(uuid.uuid4()), full_name="Academic Test Student",
        email=f"academic-{uuid.uuid4().hex[:8]}@example.test",
        password_hash="test-hash", role="student",
        account_status="active", email_verified=True,
    )
    db.session.add(user)
    db.session.flush()
    profile = StudentProfile(id=str(uuid.uuid4()), user_id=user.id)
    db.session.add(profile)
    db.session.commit()
    return user, profile


def login_as(client, user):
    with client.session_transaction() as session:
        session["_user_id"] = user.id
        session["_fresh"] = True


def test_academic_country_list_includes_international_options(client, app):
    with app.app_context():
        student, _profile = make_student()
        login_as(client, student)
        response = client.get("/student/academic/countries")
        assert response.status_code == 200
        countries = response.get_json()
        assert any(item["code"] == "CM" and item["name"] == "Cameroon" for item in countries)
        assert any(item["code"] == "US" for item in countries)
        assert len(countries) >= 240


def test_academic_options_are_country_and_level_dependent(client, app):
    with app.app_context():
        student, _profile = make_student()
        login_as(client, student)
        response = client.get("/student/academic/options?country=CM&level=upper_secondary")
        assert response.status_code == 200
        payload = response.get_json()
        assert "English-speaking subsystem" in payload["systems"]
        assert "Upper Sixth" in payload["stages"]
        assert payload["fields"]


def test_profile_saves_structured_academic_data_without_losing_legacy_fields(client, app):
    with app.app_context():
        student, profile = make_student()
        profile.biography = "Existing biography"
        profile.region = "Littoral"
        db.session.commit()
        login_as(client, student)
        response = client.post("/student/profile", data={
            "country_code": "CM",
            "education_system": "English-speaking subsystem",
            "education_level_code": "short_cycle_tertiary",
            "academic_stage": "HND Year 2",
            "qualification": "HND",
            "field_of_study_code": "ict",
            "programme_name": "Software Engineering",
            "academic_institution": "FOMIC Polytechnic University Institute",
            "region": "Littoral",
            "city": "Douala",
            "biography": "Existing biography",
        })
        assert response.status_code == 302
        saved = StudentAcademicProfile.query.filter_by(student_id=profile.id).one()
        assert saved.country_code == "CM"
        assert saved.academic_stage == "HND Year 2"
        assert saved.programme_name == "Software Engineering"
        assert profile.country == "Cameroon"
        assert profile.region == "Littoral"
        assert profile.biography == "Existing biography"


def test_invalid_country_code_is_rejected(client, app):
    with app.app_context():
        student, _profile = make_student()
        login_as(client, student)
        response = client.post("/student/profile", data={
            "country_code": "ZZ",
            "education_level_code": "bachelor",
        })
        assert response.status_code == 400


def test_non_student_cannot_read_academic_catalogue(client, app):
    with app.app_context():
        user = User(
            id=str(uuid.uuid4()), full_name="Institution Account",
            email="academic-institution@example.test", password_hash="test-hash",
            role="institution", account_status="active", email_verified=True,
        )
        db.session.add(user)
        db.session.commit()
        login_as(client, user)
        assert client.get("/student/academic/countries").status_code == 403
