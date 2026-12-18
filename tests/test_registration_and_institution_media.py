import uuid
from io import BytesIO
from pathlib import Path

from app.extensions import db
from app.models import User, StudentProfile, InstitutionProfile


def make_user(role, name, email):
    user = User(
        id=str(uuid.uuid4()),
        full_name=name,
        email=email,
        password_hash="test-hash",
        role=role,
        account_status="active",
        email_verified=False,
    )
    db.session.add(user)
    db.session.flush()
    return user


def login_as(client, user):
    with client.session_transaction() as session:
        session["_user_id"] = user.id
        session["_fresh"] = True


def test_student_registration_does_not_require_email_verification(client, app):
    response = client.post(
        "/auth/register",
        data={
            "role": "student",
            "full_name": "New Student",
            "email": "new.student@example.test",
            "password": "StrongStudentPassword123!",
            "confirm_password": "StrongStudentPassword123!",
        },
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/student/dashboard")
    with app.app_context():
        user = User.query.filter_by(email="new.student@example.test").one()
        assert user.account_status == "active"
        assert user.email_verified is True
        assert StudentProfile.query.filter_by(user_id=user.id).count() == 1


def test_institution_registration_is_active_but_still_requires_admin_approval(client, app):
    response = client.post(
        "/auth/register",
        data={
            "role": "institution",
            "full_name": "New Institution",
            "email": "new.institution@example.test",
            "password": "StrongInstitutionPassword123!",
            "confirm_password": "StrongInstitutionPassword123!",
        },
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/institutions/dashboard")
    with app.app_context():
        user = User.query.filter_by(email="new.institution@example.test").one()
        profile = InstitutionProfile.query.filter_by(user_id=user.id).one()
        assert user.account_status == "active"
        assert user.email_verified is True
        assert profile.verification_status == "pending"


def test_institution_logo_and_cover_uploads_are_saved_and_displayed(client, app):
    with app.app_context():
        user = make_user("institution", "Image Test Institute", "images@example.test")
        profile = InstitutionProfile(
            id=str(uuid.uuid4()),
            user_id=user.id,
            institution_name="Image Test Institute",
            verification_status="approved",
        )
        db.session.add(profile)
        db.session.commit()
        profile_id = profile.id
        login_as(client, user)

    png_bytes = b"\x89PNG\r\n\x1a\n" + b"test-image-data"
    response = client.post(
        "/institutions/edit",
        data={
            "institution_name": "Image Test Institute",
            "institution_type": "University",
            "country": "Cameroon",
            "region": "Littoral",
            "city": "Douala",
            "physical_address": "Test address",
            "phone_number": "+237600000000",
            "website": "https://example.test",
            "description": "Test description",
            "history": "",
            "mission": "",
            "vision": "",
            "academic_programmes": "",
            "logo_image": (BytesIO(png_bytes), "logo.png", "image/png"),
            "cover_image": (BytesIO(png_bytes), "cover.png", "image/png"),
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == 302

    with app.app_context():
        profile = db.session.get(InstitutionProfile, profile_id)
        assert profile.logo_path.startswith("institution-logos/")
        assert profile.cover_photo_path.startswith("institution-covers/")
        logo_path = profile.logo_path
        cover_path = profile.cover_photo_path

    dashboard = client.get("/institutions/dashboard")
    assert dashboard.status_code == 200
    assert logo_path.encode() in dashboard.data
    assert cover_path.encode() in dashboard.data

    public_profile = client.get(f"/institutions/{profile_id}")
    assert public_profile.status_code == 200
    assert logo_path.encode() in public_profile.data
    assert cover_path.encode() in public_profile.data

    logo_response = client.get(f"/media/{logo_path}")
    cover_response = client.get(f"/media/{cover_path}")
    assert logo_response.status_code == 200
    assert cover_response.status_code == 200
    assert logo_response.data == png_bytes
    assert cover_response.data == png_bytes


def test_admin_can_approve_institution_registration(client, app):
    with app.app_context():
        institution_user = make_user("institution", "Pending Institute", "pending-institute@example.test")
        institution = InstitutionProfile(
            id=str(uuid.uuid4()),
            user_id=institution_user.id,
            institution_name="Pending Institute",
            verification_status="pending",
        )
        admin = make_user("admin", "Administrator", "reviewer@example.test")
        db.session.add(institution)
        db.session.commit()
        institution_id = institution.id
        login_as(client, admin)

    response = client.post(
        f"/admin/institutions/{institution_id}/review",
        data={"status": "approved", "reason": "Registration documents checked."},
    )
    assert response.status_code == 302
    with app.app_context():
        institution = db.session.get(InstitutionProfile, institution_id)
        assert institution.verification_status == "approved"
        assert institution.verification_reason == "Registration documents checked."
        assert institution.verified_at is not None
