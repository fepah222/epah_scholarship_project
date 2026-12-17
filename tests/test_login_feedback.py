import uuid

from app.extensions import db
from app.models import User


def create_active_user(email, role="student"):
    user = User(
        id=str(uuid.uuid4()),
        full_name="Test Account",
        email=email,
        role=role,
        account_status="active",
        email_verified=True,
    )
    user.set_password("StrongPassword123!")
    db.session.add(user)
    db.session.commit()
    return user.id


def test_wrong_login_shows_error_and_keeps_account(client, app):
    with app.app_context():
        user_id = create_active_user("still-here@example.test")

    response = client.post(
        "/auth/login",
        data={"email": "still-here@example.test", "password": "WrongPassword123!"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"Your account and data have not been deleted" in response.data
    with app.app_context():
        user = db.session.get(User, user_id)
        assert user is not None
        assert user.email == "still-here@example.test"


def test_non_admin_cannot_use_admin_login_and_account_is_preserved(client, app):
    with app.app_context():
        user_id = create_active_user("student@example.test", role="student")

    response = client.post(
        "/auth/admin-login",
        data={"email": "student@example.test", "password": "StrongPassword123!"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"No account or data has been deleted" in response.data
    with app.app_context():
        user = db.session.get(User, user_id)
        assert user is not None
        assert user.role == "student"
