from io import BytesIO
from pathlib import Path

from app.models import InstitutionProfile, User
from app.routes import auth


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"test-image-content"


def test_institution_registration_saves_logo_and_cover(client, app, monkeypatch):
    monkeypatch.setattr(auth, "send_mail", lambda *args, **kwargs: True)

    response = client.post(
        "/auth/register",
        data={
            "role": "institution",
            "full_name": "Example Secondary School",
            "email": "school@example.test",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
            "institution_logo": (BytesIO(PNG_BYTES), "school-logo.png"),
            "institution_cover": (BytesIO(PNG_BYTES), "school-campus.png"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 302
    with app.app_context():
        user = User.query.filter_by(email="school@example.test").one()
        profile = InstitutionProfile.query.filter_by(user_id=user.id).one()
        assert profile.logo_path.startswith("institution-logos/")
        assert profile.cover_photo_path.startswith("institution-covers/")
        assert (Path(app.config["PUBLIC_UPLOAD"]) / profile.logo_path).is_file()
        assert (Path(app.config["PUBLIC_UPLOAD"]) / profile.cover_photo_path).is_file()


def test_institution_registration_rejects_invalid_school_image(client, app, monkeypatch):
    monkeypatch.setattr(auth, "send_mail", lambda *args, **kwargs: True)

    response = client.post(
        "/auth/register",
        data={
            "role": "institution",
            "full_name": "Invalid Image School",
            "email": "invalid-image-school@example.test",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
            "institution_logo": (BytesIO(b"not an image"), "school.png"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 400
    with app.app_context():
        assert User.query.filter_by(email="invalid-image-school@example.test").count() == 0
        assert InstitutionProfile.query.count() == 0
