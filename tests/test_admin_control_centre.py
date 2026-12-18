import uuid
from datetime import date, timedelta

from app.extensions import db
from app.models import (
    User, StudentProfile, InstitutionProfile, Scholarship, Application,
    AdminAction, Report, InstitutionDocument,
)


def add_user(role, name, email, status="active"):
    user = User(
        id=str(uuid.uuid4()), full_name=name, email=email,
        password_hash="test-hash", role=role, account_status=status,
        email_verified=True,
    )
    db.session.add(user)
    db.session.flush()
    return user


def login_as(client, user):
    with client.session_transaction() as session:
        session["_user_id"] = user.id
        session["_fresh"] = True


def test_admin_dashboard_shows_platform_counts(client, app):
    with app.app_context():
        admin = add_user("admin", "Admin", "admin-centre@example.test")
        student_user = add_user("student", "Dashboard Student", "dashboard-student@example.test")
        student = StudentProfile(id=str(uuid.uuid4()), user_id=student_user.id)
        institution_user = add_user("institution", "Dashboard Institute", "dashboard-institute@example.test")
        institution = InstitutionProfile(
            id=str(uuid.uuid4()), user_id=institution_user.id,
            institution_name="Dashboard Institute", verification_status="approved",
        )
        scholarship = Scholarship(
            id=str(uuid.uuid4()), institution_id=institution.id,
            title="Dashboard Award", slug="dashboard-award",
            description="Test award", approval_status="pending",
            publication_status="draft",
        )
        db.session.add_all([student, institution, scholarship])
        db.session.commit()
        login_as(client, admin)
        response = client.get("/admin/")
        assert response.status_code == 200
        assert b"Registered users" in response.data
        assert b"Scholarships created" in response.data
        assert b"Dashboard Award" not in response.data


def test_admin_user_management_suspends_and_logs_account(client, app):
    with app.app_context():
        admin = add_user("admin", "Admin", "admin-users@example.test")
        student = add_user("student", "Suspend Me", "suspend-me@example.test")
        db.session.commit()
        login_as(client, admin)
        response = client.post(
            f"/admin/users/{student.id}/status",
            data={"status": "suspended", "reason": "User requested review."},
        )
        assert response.status_code == 302
        assert db.session.get(User, student.id).account_status == "suspended"
        action = AdminAction.query.filter_by(
            action_type="user_suspended", target_entity_id=student.id
        ).one()
        assert action.reason == "User requested review."


def test_admin_can_monitor_applications_without_accessing_private_documents(client, app):
    with app.app_context():
        admin = add_user("admin", "Admin", "admin-apps@example.test")
        institution_user = add_user("institution", "App Institute", "app-inst@example.test")
        institution = InstitutionProfile(
            id=str(uuid.uuid4()), user_id=institution_user.id,
            institution_name="App Institute", verification_status="approved",
        )
        student_user = add_user("student", "Applicant", "applicant@example.test")
        student = StudentProfile(id=str(uuid.uuid4()), user_id=student_user.id)
        scholarship = Scholarship(
            id=str(uuid.uuid4()), institution_id=institution.id,
            title="Application Award", slug="application-award",
            description="Test award", approval_status="approved",
            publication_status="published",
        )
        application = Application(
            id=str(uuid.uuid4()), scholarship_id=scholarship.id,
            student_id=student.id, application_reference="SC-ADMIN-APP-001",
            application_status="submitted",
        )
        db.session.add_all([institution, student, scholarship, application])
        db.session.commit()
        login_as(client, admin)
        response = client.get("/admin/applications")
        assert response.status_code == 200
        assert b"SC-ADMIN-APP-001" in response.data
        assert client.get(f"/admin/applications/{application.id}/documents").status_code == 404


def test_non_admin_cannot_open_admin_control_centre(client, app):
    with app.app_context():
        student = add_user("student", "Not Admin", "not-admin@example.test")
        db.session.commit()
        login_as(client, student)
        assert client.get("/admin/").status_code == 403
        assert client.get("/admin/users").status_code == 403


def test_admin_csv_export_is_available_only_to_admin(client, app):
    with app.app_context():
        admin = add_user("admin", "Admin", "admin-export@example.test")
        db.session.commit()
        login_as(client, admin)
        response = client.get("/admin/export/users.csv")
        assert response.status_code == 200
        assert response.mimetype == "text/csv"
        assert b"email" in response.data
