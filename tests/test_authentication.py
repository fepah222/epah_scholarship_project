import uuid

import pytest

from app.extensions import db
from app.models import User
from app.routes.auth import authenticate


def make_user(email, password, status="active", role="student"):
    user = User(
        id=str(uuid.uuid4()),
        full_name="Test User",
        email=email,
        password_hash="",
        role=role,
        account_status=status,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def test_active_user_can_sign_in_with_correct_email_and_password(app):
    with app.app_context():
        user = make_user("active@example.com", "correct-password")
        assert authenticate("active@example.com", "correct-password").id == user.id


def test_pending_user_can_sign_in_with_correct_email_and_password(app):
    with app.app_context():
        user = make_user("pending@example.com", "correct-password", status="pending")
        authenticated = authenticate("pending@example.com", "correct-password")
        assert authenticated is not None
        assert authenticated.id == user.id
        assert user.is_active is True


def test_email_matching_is_case_insensitive(app):
    with app.app_context():
        user = make_user("mixedcase@example.com", "correct-password")
        authenticated = authenticate("  MIXEDCASE@EXAMPLE.COM  ", "correct-password")
        assert authenticated is not None
        assert authenticated.id == user.id


def test_incorrect_password_is_rejected(app):
    with app.app_context():
        make_user("wrong@example.com", "correct-password")
        assert authenticate("wrong@example.com", "incorrect-password") is None


def test_suspended_user_is_rejected(app):
    with app.app_context():
        user = make_user("suspended@example.com", "correct-password", status="suspended")
        assert authenticate("suspended@example.com", "correct-password") is None
        assert user.is_active is False


def test_admin_cannot_use_standard_email_password_login(app):
    with app.app_context():
        make_user("admin@example.com", "correct-password", role="admin")
        assert authenticate("admin@example.com", "correct-password") is None
