import pytest
from werkzeug.security import generate_password_hash

from app.extensions import db
from app.models import User


def create_admin():
    admin = User(
        id="test-admin-id",
        full_name="Test Administrator",
        email="admin@example.com",
        password_hash=generate_password_hash("unused-test-password"),
        role="admin",
        account_status="active",
        email_verified=True,
    )
    db.session.add(admin)
    db.session.commit()
    return admin


def test_admin_pin_login_does_not_require_email(client, app, monkeypatch):
    monkeypatch.setenv("SCHOLARBOARD_ADMIN_PIN", "2026")
    monkeypatch.delenv("SCHOLARBOARD_ADMIN_EMAIL", raising=False)
    with app.app_context():
        create_admin()

    response = client.post("/auth/admin-login", data={"pin": "2026"})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/")


def test_admin_pin_login_rejects_wrong_pin(client, app, monkeypatch):
    monkeypatch.setenv("SCHOLARBOARD_ADMIN_PIN", "2026")
    monkeypatch.delenv("SCHOLARBOARD_ADMIN_EMAIL", raising=False)
    with app.app_context():
        create_admin()

    response = client.post("/auth/admin-login", data={"pin": "1111"})
    assert response.status_code == 200
    assert b"Incorrect administrator PIN." in response.data


def test_configured_admin_email_selects_matching_account(client, app, monkeypatch):
    monkeypatch.setenv("SCHOLARBOARD_ADMIN_PIN", "2026")
    monkeypatch.setenv("SCHOLARBOARD_ADMIN_EMAIL", "admin@example.com")
    with app.app_context():
        create_admin()

    response = client.post("/auth/admin-login", data={"pin": "2026"})
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/")
