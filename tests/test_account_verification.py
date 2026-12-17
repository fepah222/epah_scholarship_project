import uuid
from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models import User, EmailVerificationToken
from app.routes import auth


def test_registration_requires_email_verification(client, app, monkeypatch):
    monkeypatch.setattr(auth, "send_mail", lambda *args, **kwargs: True)
    response = client.post("/auth/register", data={
        "role": "student", "full_name": "New Student",
        "email": "new-student@example.test",
        "password": "StrongPassword123!", "confirm_password": "StrongPassword123!",
    })
    assert response.status_code == 302
    with app.app_context():
        user = User.query.filter_by(email="new-student@example.test").one()
        assert user.email_verified is False
        assert user.account_status == "pending"
        assert EmailVerificationToken.query.filter_by(user_id=user.id).count() == 1
    login_response = client.post("/auth/login", data={
        "email": "new-student@example.test", "password": "StrongPassword123!",
    }, follow_redirects=True)
    assert b"unverified email" in login_response.data


def test_email_verification_activates_account_once(client, app, monkeypatch):
    with app.app_context():
        user = User(
            id=str(uuid.uuid4()), full_name="Pending Student",
            email="pending@example.test", role="student",
            account_status="pending", email_verified=False,
        )
        user.set_password("StrongPassword123!")
        raw = "single-use-verification-token"
        record = EmailVerificationToken(
            id=str(uuid.uuid4()), user_id=user.id,
            token_hash=auth.digest(raw),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.session.add_all([user, record])
        db.session.commit()

    response = client.get("/auth/verify-email/single-use-verification-token")
    assert response.status_code == 302
    with app.app_context():
        user = User.query.filter_by(email="pending@example.test").one()
        record = EmailVerificationToken.query.filter_by(user_id=user.id).one()
        assert user.email_verified is True
        assert user.account_status == "active"
        assert record.used_at is not None
    second = client.get("/auth/verify-email/single-use-verification-token", follow_redirects=True)
    assert b"invalid or already used" in second.data


def test_expired_verification_token_does_not_activate_user(client, app):
    with app.app_context():
        user = User(
            id=str(uuid.uuid4()), full_name="Expired Student",
            email="expired@example.test", role="student",
            account_status="pending", email_verified=False,
        )
        user.set_password("StrongPassword123!")
        record = EmailVerificationToken(
            id=str(uuid.uuid4()), user_id=user.id,
            token_hash=auth.digest("expired-token"),
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        )
        db.session.add_all([user, record])
        db.session.commit()
    response = client.get("/auth/verify-email/expired-token", follow_redirects=True)
    assert b"expired" in response.data.lower()
    with app.app_context():
        user = User.query.filter_by(email="expired@example.test").one()
        assert user.email_verified is False
        assert user.account_status == "pending"
