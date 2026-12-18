import uuid

from app.extensions import db
from app.models import User


def create_active_user(email="student@example.com", password="CorrectPassword123"):
    user = User(
        id=str(uuid.uuid4()),
        full_name="Test Student",
        email=email,
        role="student",
        account_status="active",
        email_verified=True,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def test_standard_login_form_requests_email_and_password(client):
    response = client.get("/auth/login")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'type="email" name="email"' in page
    assert 'type="password" name="password"' in page


def test_standard_login_requires_email_and_password(client, app):
    with app.app_context():
        create_active_user()

    # A password alone must not authenticate a student or institution.
    response = client.post(
        "/auth/login",
        data={"password": "CorrectPassword123"},
        follow_redirects=False,
    )
    assert response.status_code == 200
    assert b"Invalid credentials or inactive account." in response.data

    # The same account can sign in when both required credentials are supplied.
    response = client.post(
        "/auth/login",
        data={"email": "student@example.com", "password": "CorrectPassword123"},
        follow_redirects=False,
    )
    assert response.status_code == 302
    assert "/student/" in response.headers["Location"]


def test_admin_login_remains_pin_only(client):
    response = client.get("/auth/admin-login")
    page = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'name="pin"' in page
    assert 'name="email"' not in page
