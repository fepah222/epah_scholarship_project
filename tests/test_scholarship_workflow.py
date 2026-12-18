import uuid
from datetime import date, timedelta

from app.extensions import db
from app.models import User, StudentProfile, InstitutionProfile, Scholarship, Application, SavedScholarship, Conversation, ConversationParticipant, Message, Post, PostReaction, PostComment, InstitutionFollow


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
    student = StudentProfile(id=str(uuid.uuid4()), user_id=student_user.id)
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
        assert Application.query.filter_by(scholarship_id=scholarship.id, student_id=student.id).count() == 1


def test_institution_only_sees_its_own_applications(client, app):
    with app.app_context():
        institution_user, _, _, student, scholarship = scholarship_setup()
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
        assert client.get("/institutions/applications").status_code == 403


def test_public_can_browse_published_scholarships(client, app):
    with app.app_context():
        _, _, _, _, scholarship = scholarship_setup()
        response = client.get("/scholarships/")
        assert response.status_code == 200
        assert scholarship.title.encode() in response.data


def test_student_dashboard_lists_only_approved_institution_scholarships(client, app):
    with app.app_context():
        _, institution, student_user, _, first = scholarship_setup()
        second = Scholarship(
            id=str(uuid.uuid4()), institution_id=first.institution_id,
            title="Second Public Scholarship", slug="second-public-scholarship",
            description="Another public opportunity.",
            approval_status="approved", publication_status="published",
        )
        unverified_user = make_user("institution", "Unverified Institution", "unverified@example.test")
        unverified = InstitutionProfile(
            id=str(uuid.uuid4()), user_id=unverified_user.id,
            institution_name="Unverified Institution", verification_status="pending",
        )
        hidden = Scholarship(
            id=str(uuid.uuid4()), institution_id=unverified.id,
            title="Hidden Scholarship", slug="hidden-scholarship",
            description="This should not appear to students.",
            approval_status="approved", publication_status="published",
        )
        db.session.add_all([second, unverified, hidden])
        db.session.commit()
        login_as(client, student_user)
        response = client.get("/student/dashboard")
        assert response.status_code == 200
        assert first.title.encode() in response.data
        assert second.title.encode() in response.data
        assert b"Hidden Scholarship" not in response.data


def test_admin_login_requires_pin_and_regular_login_rejects_admin(client, app, monkeypatch):
    monkeypatch.setenv("SCHOLARBOARD_ADMIN_PIN", "2026")
    monkeypatch.delenv("SCHOLARBOARD_ADMIN_EMAIL", raising=False)
    with app.app_context():
        admin = make_user("admin", "Site Administrator", "admin@example.test")
        admin.set_password("StrongAdminPassword123!")
        admin_email = admin.email
        student = make_user("student", "Ordinary Student", "ordinary@example.test")
        student.set_password("StudentPassword123!")
        db.session.commit()

    regular_login = client.post(
        "/auth/login",
        data={"email": admin_email, "password": "StrongAdminPassword123!"},
        follow_redirects=True,
    )
    assert b"Invalid credentials or inactive account." in regular_login.data

    student_admin_login = client.post(
        "/auth/admin-login", data={"pin": "1111"}, follow_redirects=True
    )
    assert b"Incorrect administrator PIN." in student_admin_login.data

    valid_admin_login = client.post("/auth/admin-login", data={"pin": "2026"})
    assert valid_admin_login.status_code == 302
    assert valid_admin_login.headers["Location"].endswith("/admin/")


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
        invalid = FileStorage(stream=BytesIO(b"this is not a png"), filename="not-an-image.png", content_type="image/png")
        try:
            save_public_image(invalid, "test")
            assert False, "Invalid image content should be rejected"
        except ValueError:
            pass


def test_profile_image_upload_accepts_png_signature(app):
    from io import BytesIO
    from pathlib import Path
    from werkzeug.datastructures import FileStorage
    from app.uploads import save_public_image
    with app.app_context():
        image = FileStorage(stream=BytesIO(b"\x89PNG\r\n\x1a\n" + b"test-image-data"), filename="profile.png", content_type="image/png")
        saved = save_public_image(image, "test")
        assert saved.startswith("test/")
        assert (Path(app.config["PUBLIC_UPLOAD"]) / saved).is_file()


def test_verified_institution_submits_scholarship_for_admin_review(client, app):
    with app.app_context():
        institution_user = make_user("institution", "Approved Institution", "approved@example.test")
        institution = InstitutionProfile(id=str(uuid.uuid4()), user_id=institution_user.id, institution_name="Approved Institution", verification_status="approved")
        db.session.add(institution)
        db.session.commit()
        login_as(client, institution_user)
        response = client.post("/scholarships/create", data={"title": "Review Required Award", "description": "A scholarship awaiting administrator review.", "category": "Undergraduate", "funding_type": "Full funding"})
        scholarship = Scholarship.query.filter_by(title="Review Required Award").one()
        assert response.status_code == 302
        assert scholarship.approval_status == "pending"
        assert scholarship.publication_status == "draft"
        guest_response = app.test_client().get(f"/scholarships/{scholarship.slug}")
        assert guest_response.status_code == 404


def test_admin_approval_publishes_submitted_scholarship(client, app):
    with app.app_context():
        institution_user = make_user("institution", "Approved Institution", "approved@example.test")
        institution = InstitutionProfile(id=str(uuid.uuid4()), user_id=institution_user.id, institution_name="Approved Institution", verification_status="approved")
        admin = make_user("admin", "Site Administrator", "admin-review@example.test")
        scholarship = Scholarship(
            id=str(uuid.uuid4()), institution_id=institution.id,
            title="Admin Approved Award", slug="admin-approved-award",
            description="Awaiting review.", approval_status="pending",
            publication_status="draft",
        )
        db.session.add_all([institution, scholarship])
        db.session.commit()
        login_as(client, admin)
        response = client.post(
            f"/admin/scholarships/{scholarship.id}/review",
            data={"status": "approved", "reason": "Verified submission."},
        )
        assert response.status_code == 302
        assert scholarship.approval_status == "approved"
        assert scholarship.publication_status == "published"
        assert app.test_client().get(f"/scholarships/{scholarship.slug}").status_code == 200


def test_unapproved_institution_cannot_publish_scholarship(client, app):
    with app.app_context():
        institution_user = make_user("institution", "Pending Institution", "pending@example.test")
        institution = InstitutionProfile(id=str(uuid.uuid4()), user_id=institution_user.id, institution_name="Pending Institution", verification_status="pending")
        db.session.add(institution)
        db.session.commit()
        login_as(client, institution_user)
        response = client.post("/scholarships/create", data={"title": "Blocked Scholarship", "description": "Should not be published."})
        assert response.status_code == 302
        assert Scholarship.query.filter_by(title="Blocked Scholarship").count() == 0


def test_public_posts_are_visible_to_guests_but_restricted_posts_are_not(client, app):
    from app.models import Post
    with app.app_context():
        _, institution, _, _, _ = scholarship_setup()
        public_post = Post(id=str(uuid.uuid4()), institution_id=institution.id, content="Public institution announcement", visibility="public", publication_status="published")
        restricted_post = Post(id=str(uuid.uuid4()), institution_id=institution.id, content="Accepted applicants only announcement", visibility="accepted_applicants", publication_status="published")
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
        application = Application(id=str(uuid.uuid4()), scholarship_id=scholarship.id, student_id=student.id, application_reference="EN-ACCEPTED001", application_status="accepted")
        restricted_post = Post(id=str(uuid.uuid4()), institution_id=institution.id, content="Welcome accepted scholars", visibility="accepted_applicants", publication_status="published")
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
        restricted_post = Post(id=str(uuid.uuid4()), institution_id=institution.id, content="Private accepted scholars update", visibility="accepted_applicants", publication_status="published")
        db.session.add(restricted_post)
        db.session.commit()
        login_as(client, student_user)
        response = client.get(f"/institutions/{institution.id}")
        assert response.status_code == 200
        assert b"Private accepted scholars update" not in response.data


def test_student_can_save_and_remove_a_scholarship(client, app):
    with app.app_context():
        _, _, student_user, student, scholarship = scholarship_setup()
        login_as(client, student_user)
        save_response = client.post(f"/scholarships/{scholarship.id}/save")
        assert save_response.status_code == 302
        assert SavedScholarship.query.filter_by(
            student_id=student.id, scholarship_id=scholarship.id
        ).count() == 1
        saved_page = client.get("/student/saved")
        assert saved_page.status_code == 200
        assert scholarship.title.encode() in saved_page.data
        remove_response = client.post(f"/scholarships/{scholarship.id}/save")
        assert remove_response.status_code == 302
        assert SavedScholarship.query.filter_by(
            student_id=student.id, scholarship_id=scholarship.id
        ).count() == 0


def test_student_can_start_only_one_conversation_with_an_institution(client, app):
    with app.app_context():
        institution_user, institution, student_user, _, _ = scholarship_setup()
        login_as(client, student_user)
        first = client.post(f"/messages/start/institution/{institution.id}")
        assert first.status_code == 302
        conversation_count = Conversation.query.count()
        second = client.post(f"/messages/start/institution/{institution.id}")
        assert second.status_code == 302
        assert Conversation.query.count() == conversation_count == 1
        participants = ConversationParticipant.query.filter_by(
            conversation_id=Conversation.query.first().id, is_active=True
        ).count()
        assert participants == 2
        assert client.get(f"/messages/{Conversation.query.first().id}").status_code == 200


def test_conversation_socket_sends_and_persists_messages(client, app):
    from app.extensions import socketio

    with app.app_context():
        _, institution, student_user, _, _ = scholarship_setup()
        login_as(client, student_user)
        client.post(f"/messages/start/institution/{institution.id}")
        conversation = Conversation.query.one()

        socket_client = socketio.test_client(app, flask_test_client=client)
        assert socket_client.is_connected()
        socket_client.emit(
            "join_conversation", {"conversation_id": conversation.id}
        )
        joined_events = socket_client.get_received()
        assert any(event["name"] == "joined_conversation" for event in joined_events)

        socket_client.emit(
            "send_message",
            {"conversation_id": conversation.id, "message": "Hello institution"},
        )
        sent_events = socket_client.get_received()
        assert any(event["name"] == "new_message" for event in sent_events)
        assert any(event["name"] == "message_sent" for event in sent_events)
        saved_message = Message.query.filter_by(
            conversation_id=conversation.id
        ).one()
        assert saved_message.message_text == "Hello institution"
        socket_client.disconnect()


def test_student_follow_reaction_and_comment_buttons_update_database(client, app):
    with app.app_context():
        _, institution, student_user, student, _ = scholarship_setup()
        post = Post(
            id=str(uuid.uuid4()), institution_id=institution.id,
            content="Institution update", visibility="public",
            publication_status="published",
        )
        db.session.add(post)
        db.session.commit()
        login_as(client, student_user)

        follow = client.post(f"/social/institutions/{institution.id}/follow")
        assert follow.status_code == 302
        assert InstitutionFollow.query.filter_by(
            student_id=student.id, institution_id=institution.id
        ).count() == 1
        client.post(f"/social/institutions/{institution.id}/follow")
        assert InstitutionFollow.query.filter_by(
            student_id=student.id, institution_id=institution.id
        ).count() == 0

        react = client.post(
            f"/social/posts/{post.id}/react", data={"reaction_type": "like"}
        )
        assert react.status_code == 302
        assert PostReaction.query.filter_by(post_id=post.id, user_id=student_user.id).count() == 1
        client.post(
            f"/social/posts/{post.id}/react", data={"reaction_type": "like"}
        )
        assert PostReaction.query.filter_by(post_id=post.id, user_id=student_user.id).count() == 0

        comment = client.post(
            f"/social/posts/{post.id}/comments",
            data={"comment_text": "Thank you for the update."},
        )
        assert comment.status_code == 302
        assert PostComment.query.filter_by(post_id=post.id).count() == 1


def test_institution_can_review_its_own_student_application(client, app):
    with app.app_context():
        institution_user, _, _, student, scholarship = scholarship_setup()
        application = Application(
            id=str(uuid.uuid4()), scholarship_id=scholarship.id,
            student_id=student.id, application_reference="EN-REVIEW12345",
            application_status="submitted",
        )
        db.session.add(application)
        db.session.commit()
        login_as(client, institution_user)
        response = client.post(
            f"/institutions/applications/{application.id}/review",
            data={"status": "accepted", "reviewer_comment": "Congratulations."},
        )
        assert response.status_code == 302
        assert application.application_status == "accepted"
        assert application.reviewer_comment == "Congratulations."


def test_scholarship_search_filters_by_title(client, app):
    with app.app_context():
        _, _, _, _, scholarship = scholarship_setup()
        response = client.get("/scholarships/?q=Test")
        assert response.status_code == 200
        assert scholarship.title.encode() in response.data
        missing = client.get("/scholarships/?q=NoMatchingScholarship")
        assert missing.status_code == 200
        assert scholarship.title.encode() not in missing.data
