import uuid
from datetime import date, timedelta

from app.extensions import db
from app.models import User, StudentProfile, InstitutionProfile, Scholarship, Application, SavedScholarship


def make_user(role, name, email):
    user = User(
        id=str(uuid.uuid4()), full_name=name, email=email,
        password_hash="test-hash", role=role, account_status="active",
        email_verified=True,
    )
    db.session.add(user)
    db.session.flush()
    return user


def login_as(client, user):
    with client.session_transaction() as session:
        session["_user_id"] = user.id
        session["_fresh"] = True


def scholarship_setup():
    institution_user = make_user("institution", "Test Institution", "institution@example.test")
    institution = InstitutionProfile(
        id=str(uuid.uuid4()), user_id=institution_user.id,
        institution_name="Test Institution", official_email=institution_user.email,
        verification_status="approved",
    )
    student_user = make_user("student", "Test Student", "student@example.test")
    student_user.phone = "+237600000000"
    student = StudentProfile(
        id=str(uuid.uuid4()), user_id=student_user.id,
        country="Cameroon", region="Littoral", city="Douala",
        current_institution="Test University", education_level="HND",
        field_of_study="Software Engineering",
    )
    scholarship = Scholarship(
        id=str(uuid.uuid4()), institution_id=institution.id,
        title="Test Scholarship", slug="test-scholarship",
        description="A scholarship used for workflow tests.",
        approval_status="approved", publication_status="published",
        application_deadline=date.today() + timedelta(days=30),
        application_method="platform",
    )
    db.session.add_all([institution, student, scholarship])
    db.session.commit()
    return institution_user, institution, student_user, student, scholarship


def test_student_can_apply_once(client, app):
    with app.app_context():
        _, _, student_user, student, scholarship = scholarship_setup()
        login_as(client, student_user)

        first = client.post(f"/scholarships/{scholarship.id}/apply", data={"cover_letter": "I am interested."})
        second = client.post(f"/scholarships/{scholarship.id}/apply", data={"cover_letter": "Duplicate."})

        assert first.status_code == 302
        assert second.status_code == 302
        assert Application.query.filter_by(
            scholarship_id=scholarship.id, student_id=student.id
        ).count() == 1


def test_institution_only_sees_its_own_applications(client, app):
    with app.app_context():
        institution_user, _, student_user, student, scholarship = scholarship_setup()
        application = Application(
            id=str(uuid.uuid4()), scholarship_id=scholarship.id,
            student_id=student.id, application_reference="EN-TEST123456",
            application_status="submitted",
        )
        db.session.add(application)
        db.session.commit()
        login_as(client, institution_user)

        response = client.get("/institutions/applications")

        assert response.status_code == 200
        assert b"Test Student" in response.data
        assert b"EN-TEST123456" in response.data


def test_student_cannot_access_institution_application_review(client, app):
    with app.app_context():
        _, _, student_user, _, _ = scholarship_setup()
        login_as(client, student_user)

        response = client.get("/institutions/applications")

        assert response.status_code == 403


def test_public_can_browse_published_scholarships(client, app):
    with app.app_context():
        _, _, _, _, scholarship = scholarship_setup()
        response = client.get("/scholarships/")
        assert response.status_code == 200
        assert scholarship.title.encode() in response.data


def test_student_dashboard_lists_all_published_scholarships(client, app):
    with app.app_context():
        _, _, student_user, _, first = scholarship_setup()
        second = Scholarship(
            id=str(uuid.uuid4()), institution_id=first.institution_id,
            title="Second Public Scholarship", slug="second-public-scholarship",
            description="Another public opportunity.",
            approval_status="approved", publication_status="published",
        )
        db.session.add(second)
        db.session.commit()
        login_as(client, student_user)
        response = client.get("/student/dashboard")
        assert response.status_code == 200
        assert first.title.encode() in response.data
        assert second.title.encode() in response.data


def test_admin_login_is_role_restricted(client, app):
    with app.app_context():
        admin = make_user("admin", "Site Administrator", "admin@example.test")
        admin.set_password("StrongAdminPassword123!")
        db.session.commit()
        response = client.post(
            "/auth/admin-login",
            data={"email": admin.email, "password": "StrongAdminPassword123!"},
            follow_redirects=True,
        )
        assert response.status_code == 200
        assert b"Admin" in response.data or b"Pending" in response.data

        client.post("/auth/logout")
        student = make_user("student", "Ordinary Student", "ordinary@example.test")
        student.set_password("StudentPassword123!")
        db.session.commit()
        response = client.post(
            "/auth/admin-login",
            data={"email": student.email, "password": "StudentPassword123!"},
            follow_redirects=True,
        )
        assert b"Invalid administrator credentials" in response.data


def test_guest_can_follow_external_application_link(client, app):
    with app.app_context():
        _, _, _, _, scholarship = scholarship_setup()
        scholarship.application_method = "external"
        scholarship.external_application_url = "https://example.org/apply"
        db.session.commit()
        response = client.get(f"/scholarships/{scholarship.slug}")
        assert response.status_code == 200
        assert b"https://example.org/apply" in response.data
        assert b"do not need an Epah Scholarship account" in response.data


def test_profile_image_upload_rejects_invalid_file(app):
    from io import BytesIO
    from werkzeug.datastructures import FileStorage
    from app.uploads import save_public_image

    with app.app_context():
        invalid = FileStorage(
            stream=BytesIO(b"this is not a png"),
            filename="not-an-image.png",
            content_type="image/png",
        )
        try:
            save_public_image(invalid, "test")
            assert False, "Invalid image content should be rejected"
        except ValueError:
            pass


def test_profile_image_upload_accepts_png_signature(app):
    from io import BytesIO
    from werkzeug.datastructures import FileStorage
    from pathlib import Path
    from app.uploads import save_public_image

    with app.app_context():
        image = FileStorage(
            stream=BytesIO(b"\x89PNG\r\n\x1a\n" + b"test-image-data"),
            filename="profile.png",
            content_type="image/png",
        )
        saved = save_public_image(image, "test")
        assert saved.startswith("test/")
        assert (Path(app.config["PUBLIC_UPLOAD"]) / saved).is_file()


def test_verified_institution_submits_scholarship_for_admin_review(client, app):
    with app.app_context():
        institution_user = make_user("institution", "Approved Institution", "approved@example.test")
        institution = InstitutionProfile(
            id=str(uuid.uuid4()), user_id=institution_user.id,
            institution_name="Approved Institution",
            verification_status="approved",
        )
        db.session.add(institution)
        db.session.commit()
        login_as(client, institution_user)

        response = client.post("/scholarships/create", data={
            "title": "Immediate Publication Award",
            "description": "A public scholarship opportunity.",
            "category": "Undergraduate",
            "funding_type": "Full funding",
        })

        scholarship = Scholarship.query.filter_by(title="Immediate Publication Award").one()
        assert response.status_code == 302
        assert scholarship.approval_status == "pending"
        assert scholarship.publication_status == "draft"
        guest = app.test_client()
        guest_response = guest.get(f"/scholarships/{scholarship.slug}")
        assert guest_response.status_code == 404


def test_unapproved_institution_cannot_publish_scholarship(client, app):
    with app.app_context():
        institution_user = make_user("institution", "Pending Institution", "pending@example.test")
        institution = InstitutionProfile(
            id=str(uuid.uuid4()), user_id=institution_user.id,
            institution_name="Pending Institution",
            verification_status="pending",
        )
        db.session.add(institution)
        db.session.commit()
        login_as(client, institution_user)

        response = client.post("/scholarships/create", data={
            "title": "Blocked Scholarship",
            "description": "Should not be published.",
        })

        assert response.status_code == 302
        assert Scholarship.query.filter_by(title="Blocked Scholarship").count() == 0


def test_public_posts_are_visible_to_guests_but_restricted_posts_are_not(client, app):
    from app.models import Post

    with app.app_context():
        _, institution, _, _, _ = scholarship_setup()
        public_post = Post(
            id=str(uuid.uuid4()), institution_id=institution.id,
            content="Public institution announcement", visibility="public",
            publication_status="published",
        )
        restricted_post = Post(
            id=str(uuid.uuid4()), institution_id=institution.id,
            content="Accepted applicants only announcement",
            visibility="accepted_applicants", publication_status="published",
        )
        db.session.add_all([public_post, restricted_post])
        db.session.commit()

        response = client.get(f"/institutions/{institution.id}")
        assert response.status_code == 200
        assert b"Public institution announcement" in response.data
        assert b"Accepted applicants only announcement" not in response.data


def test_accepted_applicant_can_view_restricted_institution_post(client, app):
    from app.models import Post

    with app.app_context():
        _, institution, student_user, student, scholarship = scholarship_setup()
        application = Application(
            id=str(uuid.uuid4()), scholarship_id=scholarship.id,
            student_id=student.id, application_reference="EN-ACCEPTED001",
            application_status="accepted",
        )
        restricted_post = Post(
            id=str(uuid.uuid4()), institution_id=institution.id,
            content="Welcome accepted scholars", visibility="accepted_applicants",
            publication_status="published",
        )
        db.session.add_all([application, restricted_post])
        db.session.commit()
        login_as(client, student_user)

        response = client.get(f"/institutions/{institution.id}")
        assert response.status_code == 200
        assert b"Welcome accepted scholars" in response.data


def test_non_accepted_student_cannot_view_restricted_institution_post(client, app):
    from app.models import Post

    with app.app_context():
        _, institution, student_user, _, _ = scholarship_setup()
        restricted_post = Post(
            id=str(uuid.uuid4()), institution_id=institution.id,
            content="Private accepted scholars update", visibility="accepted_applicants",
            publication_status="published",
        )
        db.session.add(restricted_post)
        db.session.commit()
        login_as(client, student_user)

        response = client.get(f"/institutions/{institution.id}")
        assert response.status_code == 200
        assert b"Private accepted scholars update" not in response.data



def test_incomplete_student_profile_is_redirected_before_applying(client, app):
    with app.app_context():
        _, _, student_user, student, scholarship = scholarship_setup()
        student.city = ""
        db.session.commit()
        login_as(client, student_user)

        response = client.post(f"/scholarships/{scholarship.id}/apply", data={"cover_letter": "I am interested."})

        assert response.status_code == 302
        assert "/student/profile" in response.headers["Location"]
        assert Application.query.filter_by(scholarship_id=scholarship.id, student_id=student.id).count() == 0


def test_student_can_save_and_unsave_scholarship(client, app):
    with app.app_context():
        _, _, student_user, student, scholarship = scholarship_setup()
        login_as(client, student_user)

        saved = client.post(f"/scholarships/{scholarship.id}/save")
        assert saved.status_code == 302
        assert SavedScholarship.query.filter_by(student_id=student.id, scholarship_id=scholarship.id).count() == 1

        removed = client.post(f"/scholarships/{scholarship.id}/save")
        assert removed.status_code == 302
        assert SavedScholarship.query.filter_by(student_id=student.id, scholarship_id=scholarship.id).count() == 0


def test_scholarship_requires_admin_approval_and_records_audit_action(client, app):
    from app.models import AdminAction

    with app.app_context():
        institution_user, institution, _, _, _ = scholarship_setup()
        scholarship = Scholarship(
            id=str(uuid.uuid4()), institution_id=institution.id,
            title="Pending Award", slug="pending-award",
            description="Awaiting administrator review.",
            approval_status="pending", publication_status="draft",
        )
        admin = make_user("admin", "Site Administrator", "audit-admin@example.test")
        admin.set_password("AdminPassword123!")
        db.session.add(scholarship)
        db.session.commit()
        login_as(client, admin)

        response = client.post(
            f"/admin/scholarships/{scholarship.id}/review",
            data={"status": "approved", "reason": "Eligibility checked."},
        )

        assert response.status_code == 302
        assert scholarship.approval_status == "approved"
        assert scholarship.publication_status == "published"
        action = AdminAction.query.filter_by(
            target_entity_id=scholarship.id, action_type="scholarship_approved"
        ).one()
        assert action.admin_id == admin.id


def test_student_dashboard_hides_scholarships_from_unverified_institutions(client, app):
    with app.app_context():
        _, _, student_user, _, _ = scholarship_setup()
        pending_user = make_user("institution", "Pending School", "pending-school@example.test")
        pending = InstitutionProfile(
            id=str(uuid.uuid4()), user_id=pending_user.id,
            institution_name="Pending School", verification_status="pending",
        )
        hidden = Scholarship(
            id=str(uuid.uuid4()), institution_id=pending.id,
            title="Unverified Award", slug="unverified-award",
            description="Must not appear on the student dashboard.",
            approval_status="approved", publication_status="published",
        )
        db.session.add_all([pending, hidden])
        db.session.commit()
        login_as(client, student_user)

        response = client.get("/student/dashboard")

        assert response.status_code == 200
        assert b"Unverified Award" not in response.data
