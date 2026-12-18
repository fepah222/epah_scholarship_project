import csv
import io
import uuid
from pathlib import Path
from datetime import datetime, timezone, timedelta

from flask import Blueprint, render_template, abort, redirect, url_for, request, flash, Response, send_file, current_app
from flask_login import login_required, current_user
from sqlalchemy import or_, func

from ..extensions import db
from ..models import (
    User, StudentProfile, InstitutionProfile, InstitutionDocument,
    Scholarship, Application, ApplicationDocument, Report, AdminAction,
    Post, PostComment,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")


def require_admin():
    if not current_user.is_authenticated or current_user.role != "admin":
        abort(403)


def log_action(action_type, entity_type=None, entity_id=None, reason=None, data=None):
    db.session.add(AdminAction(
        id=str(uuid.uuid4()), admin_id=current_user.id,
        action_type=action_type, target_entity_type=entity_type,
        target_entity_id=entity_id, reason=reason, action_data=data,
    ))


def _date_window():
    period = request.args.get("period", "30d")
    days = {"7d": 7, "30d": 30, "90d": 90}.get(period, 30)
    return period, datetime.now(timezone.utc) - timedelta(days=days)


@bp.get("/")
@login_required
def dashboard():
    require_admin()
    period, since = _date_window()
    counts = {
        "users": User.query.count(),
        "students": User.query.filter_by(role="student").count(),
        "institutions": InstitutionProfile.query.count(),
        "institution_accounts": User.query.filter_by(role="institution").count(),
        "admins": User.query.filter_by(role="admin").count(),
        "active_users": User.query.filter_by(account_status="active").count(),
        "suspended_users": User.query.filter_by(account_status="suspended").count(),
        "new_users": User.query.filter(User.created_at >= since).count(),
        "approved_institutions": InstitutionProfile.query.filter_by(verification_status="approved").count(),
        "pending_institutions": InstitutionProfile.query.filter_by(verification_status="pending").count(),
        "rejected_institutions": InstitutionProfile.query.filter_by(verification_status="rejected").count(),
        "pending_documents": InstitutionDocument.query.filter_by(review_status="pending").count(),
        "scholarships": Scholarship.query.count(),
        "pending_scholarships": Scholarship.query.filter_by(approval_status="pending").count(),
        "approved_scholarships": Scholarship.query.filter_by(approval_status="approved").count(),
        "rejected_scholarships": Scholarship.query.filter_by(approval_status="rejected").count(),
        "published_scholarships": Scholarship.query.filter_by(publication_status="published").count(),
        "draft_scholarships": Scholarship.query.filter_by(publication_status="draft").count(),
        "applications": Application.query.count(),
        "pending_applications": Application.query.filter(Application.application_status.in_(["submitted", "pending", "under_review"])).count(),
        "accepted_applications": Application.query.filter(Application.application_status.in_(["accepted", "approved"])).count(),
        "rejected_applications": Application.query.filter(Application.application_status.in_(["rejected", "declined"])).count(),
        "reports": Report.query.count(),
        "pending_reports": Report.query.filter_by(report_status="pending").count(),
        "posts": Post.query.count(),
        "comments": PostComment.query.filter(PostComment.deleted_at.is_(None)).count(),
    }
    recent_users = User.query.order_by(User.created_at.desc()).limit(6).all()
    recent_actions = AdminAction.query.order_by(AdminAction.created_at.desc()).limit(8).all()
    return render_template("admin/dashboard.html", counts=counts, period=period,
                           recent_users=recent_users, recent_actions=recent_actions)


@bp.get("/users")
@login_required
def users():
    require_admin()
    query = User.query
    term = request.args.get("q", "").strip()
    role = request.args.get("role", "").strip()
    status = request.args.get("status", "").strip()
    if term:
        pattern = f"%{term}%"
        query = query.filter(or_(User.full_name.ilike(pattern), User.email.ilike(pattern)))
    if role in ("student", "institution", "admin"):
        query = query.filter_by(role=role)
    if status in ("active", "pending", "inactive", "suspended"):
        query = query.filter_by(account_status=status)
    records = query.order_by(User.created_at.desc()).limit(250).all()
    return render_template("admin/users.html", users=records, q=term, role=role, status=status)


@bp.get("/users/<user_id>")
@login_required
def user_detail(user_id):
    require_admin()
    user = db.session.get(User, user_id)
    if not user:
        abort(404)
    return render_template("admin/user_detail.html", user=user)


@bp.post("/users/<user_id>/status")
@login_required
def update_user_status(user_id):
    require_admin()
    user = db.session.get(User, user_id)
    if not user:
        abort(404)
    status = request.form.get("status")
    if user.role == "admin":
        abort(403)
    if status not in ("active", "suspended"):
        abort(400)
    if status == "suspended" and user.id == current_user.id:
        abort(400)
    reason = request.form.get("reason", "").strip()[:2000]
    action_data = {}
    if user.role == "institution" and user.institution_profile:
        profile = user.institution_profile
        if status == "suspended":
            action_data["previous_verification_status"] = profile.verification_status
            profile.verification_status = "suspended"
        else:
            previous = AdminAction.query.filter_by(
                action_type="user_suspended", target_entity_type="user",
                target_entity_id=user.id,
            ).order_by(AdminAction.created_at.desc()).first()
            previous_status = (previous.action_data or {}).get("previous_verification_status") if previous else None
            profile.verification_status = previous_status if previous_status in ("pending", "approved", "rejected") else "pending"
    user.account_status = status
    log_action(f"user_{status}", "user", user.id, reason, action_data or None)
    db.session.commit()
    flash(f"Account {status}.", "success")
    return redirect(url_for("admin.users"))


@bp.get("/institutions")
@login_required
def institutions():
    require_admin()
    records = InstitutionProfile.query.order_by(InstitutionProfile.created_at.desc()).all()
    return render_template("admin/institutions.html", institutions=records)


@bp.post("/institutions/<institution_id>/review")
@login_required
def review_institution(institution_id):
    require_admin()
    profile = db.session.get(InstitutionProfile, institution_id)
    if not profile:
        abort(404)
    status = request.form.get("status")
    if status not in ("approved", "rejected", "pending"):
        abort(400)
    reason = request.form.get("reason", "").strip()[:2000]
    profile.verification_status = status
    profile.verification_reason = reason
    profile.verified_at = datetime.now(timezone.utc) if status == "approved" else None
    log_action(f"institution_{status}", "institution", profile.id, reason)
    db.session.commit()
    flash("Institution review saved.", "success")
    return redirect(url_for("admin.institutions"))


@bp.get("/documents")
@login_required
def documents():
    require_admin()
    records = InstitutionDocument.query.order_by(InstitutionDocument.uploaded_at.desc()).limit(300).all()
    institutions_by_id = {p.id: p for p in InstitutionProfile.query.filter(
        InstitutionProfile.id.in_([d.institution_id for d in records])
    ).all()} if records else {}
    return render_template("admin/documents.html", documents=records, institutions=institutions_by_id)


@bp.get("/documents/<document_id>/file")
@login_required
def institution_document_file(document_id):
    require_admin()
    document = db.session.get(InstitutionDocument, document_id)
    if not document:
        abort(404)
    private_root = Path(current_app.config["PRIVATE_UPLOAD"]).expanduser().resolve()
    stored_path = Path(document.storage_path)
    candidate = stored_path.resolve() if stored_path.is_absolute() else (private_root / stored_path).resolve()
    if private_root not in candidate.parents or not candidate.is_file():
        abort(404)
    return send_file(candidate, as_attachment=False,
                     download_name=document.original_filename or "institution-document")


@bp.post("/documents/<document_id>/review")
@login_required
def review_document(document_id):
    require_admin()
    document = db.session.get(InstitutionDocument, document_id)
    if not document:
        abort(404)
    status = request.form.get("status")
    if status not in ("approved", "rejected", "pending"):
        abort(400)
    document.review_status = status
    document.admin_comment = request.form.get("comment", "").strip()[:2000]
    document.reviewed_by = current_user.id
    document.reviewed_at = datetime.now(timezone.utc)
    log_action(f"institution_document_{status}", "institution_document", document.id,
               document.admin_comment, {"institution_id": document.institution_id})
    db.session.commit()
    flash("Institution document review saved.", "success")
    return redirect(url_for("admin.documents"))


@bp.get("/scholarships")
@login_required
def scholarships():
    require_admin()
    records = Scholarship.query.order_by(Scholarship.created_at.desc()).all()
    return render_template("admin/scholarships.html", scholarships=records)


@bp.post("/scholarships/<scholarship_id>/review")
@login_required
def review_scholarship(scholarship_id):
    require_admin()
    scholarship = db.session.get(Scholarship, scholarship_id)
    if not scholarship:
        abort(404)
    status = request.form.get("status")
    if status not in ("approved", "rejected"):
        abort(400)
    if status == "approved" and scholarship.institution.verification_status != "approved":
        flash("Verify the institution before approving its scholarship.", "warning")
        return redirect(url_for("admin.scholarships"))
    reason = request.form.get("reason", "").strip()[:2000]
    scholarship.approval_status = status
    scholarship.publication_status = "published" if status == "approved" else "draft"
    scholarship.rejection_reason = reason
    scholarship.approved_by = current_user.id if status == "approved" else None
    scholarship.approved_at = datetime.now(timezone.utc) if status == "approved" else None
    log_action(f"scholarship_{status}", "scholarship", scholarship.id, reason)
    db.session.commit()
    flash("Scholarship review saved.", "success")
    return redirect(url_for("admin.scholarships"))


@bp.post("/scholarships/<scholarship_id>/publication")
@login_required
def update_scholarship_publication(scholarship_id):
    require_admin()
    scholarship = db.session.get(Scholarship, scholarship_id)
    if not scholarship:
        abort(404)
    status = request.form.get("status")
    if status not in ("published", "draft", "closed"):
        abort(400)
    if status == "published" and (
        scholarship.approval_status != "approved"
        or scholarship.institution.verification_status != "approved"
    ):
        flash("Only approved scholarships from verified institutions can be published.", "warning")
        return redirect(url_for("admin.scholarships"))
    scholarship.publication_status = status
    log_action(f"scholarship_{status}", "scholarship", scholarship.id,
               request.form.get("reason", "").strip()[:2000])
    db.session.commit()
    flash("Scholarship publication status updated.", "success")
    return redirect(url_for("admin.scholarships"))


@bp.get("/applications")
@login_required
def applications():
    require_admin()
    query = Application.query.join(Scholarship).join(StudentProfile).join(User, StudentProfile.user_id == User.id)
    term = request.args.get("q", "").strip()
    status = request.args.get("status", "").strip()
    if term:
        pattern = f"%{term}%"
        query = query.filter(or_(Application.application_reference.ilike(pattern),
                                 Scholarship.title.ilike(pattern), User.full_name.ilike(pattern),
                                 User.email.ilike(pattern)))
    if status:
        query = query.filter(Application.application_status == status)
    records = query.order_by(Application.submitted_at.desc()).limit(300).all()
    statuses = [row[0] for row in db.session.query(Application.application_status).distinct().all() if row[0]]
    return render_template("admin/applications.html", applications=records, q=term,
                           status=status, statuses=statuses)


@bp.get("/reports")
@login_required
def reports():
    require_admin()
    records = Report.query.order_by(Report.created_at.desc()).limit(300).all()
    reporters = {u.id: u for u in User.query.filter(User.id.in_([r.reporter_id for r in records])).all()} if records else {}
    return render_template("admin/reports.html", reports=records, reporters=reporters)


@bp.post("/reports/<report_id>/review")
@login_required
def review_report(report_id):
    require_admin()
    report = db.session.get(Report, report_id)
    if not report:
        abort(404)
    status = request.form.get("status")
    if status not in ("under_review", "resolved", "dismissed", "pending"):
        abort(400)
    report.report_status = status
    report.admin_notes = request.form.get("notes", "").strip()[:4000]
    report.reviewed_by = current_user.id
    report.reviewed_at = datetime.now(timezone.utc)
    log_action(f"report_{status}", "report", report.id, report.admin_notes)
    db.session.commit()
    flash("Report review saved.", "success")
    return redirect(url_for("admin.reports"))


@bp.post("/content/comments/<comment_id>/hide")
@login_required
def hide_comment(comment_id):
    require_admin()
    comment = db.session.get(PostComment, comment_id)
    if not comment:
        abort(404)
    comment.deleted_at = datetime.now(timezone.utc)
    reason = request.form.get("reason", "").strip()[:2000]
    log_action("comment_hidden", "comment", comment.id, reason)
    db.session.commit()
    flash("Comment hidden from public view.", "success")
    return redirect(url_for("admin.reports"))


@bp.get("/activity")
@login_required
def activity():
    require_admin()
    records = AdminAction.query.order_by(AdminAction.created_at.desc()).limit(300).all()
    admin_ids = {a.admin_id for a in records}
    admins = {u.id: u for u in User.query.filter(User.id.in_(admin_ids)).all()} if admin_ids else {}
    return render_template("admin/activity.html", actions=records, admins=admins)


@bp.get("/export/<dataset>.csv")
@login_required
def export_csv(dataset):
    require_admin()
    output = io.StringIO()
    writer = csv.writer(output)
    if dataset == "users":
        writer.writerow(["id", "name", "email", "role", "account_status", "created_at", "last_login_at"])
        for u in User.query.order_by(User.created_at.desc()).all():
            writer.writerow([u.id, u.full_name, u.email, u.role, u.account_status, u.created_at, u.last_login_at])
    elif dataset == "institutions":
        writer.writerow(["id", "institution", "country", "city", "verification_status", "created_at"])
        for i in InstitutionProfile.query.order_by(InstitutionProfile.created_at.desc()).all():
            writer.writerow([i.id, i.institution_name, i.country, i.city, i.verification_status, i.created_at])
    elif dataset == "scholarships":
        writer.writerow(["id", "title", "institution", "approval_status", "publication_status", "created_at", "deadline"])
        for s in Scholarship.query.order_by(Scholarship.created_at.desc()).all():
            writer.writerow([s.id, s.title, s.institution.institution_name, s.approval_status, s.publication_status, s.created_at, s.application_deadline])
    elif dataset == "applications":
        writer.writerow(["reference", "scholarship", "student_profile_id", "status", "submitted_at"])
        for a in Application.query.order_by(Application.submitted_at.desc()).all():
            writer.writerow([a.application_reference, a.scholarship.title, a.student_id, a.application_status, a.submitted_at])
    else:
        abort(404)
    filename = f"scholarconnect-{dataset}-{datetime.now(timezone.utc).date().isoformat()}.csv"
    return Response("\ufeff" + output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@bp.get("/system")
@login_required
def system_status():
    require_admin()
    from sqlalchemy import text
    db.session.execute(text("SELECT 1"))
    return render_template("admin/system.html", database_status="Connected",
                           database_engine=db.engine.url.get_backend_name(),
                           users_count=User.query.count(),
                           latest_backup=None)


@bp.post("/content/posts/<post_id>/hide")
@login_required
def hide_post(post_id):
    require_admin()
    post = db.session.get(Post, post_id)
    if not post:
        abort(404)
    post.publication_status = "hidden"
    reason = request.form.get("reason", "").strip()[:2000]
    log_action("post_hidden", "post", post.id, reason)
    db.session.commit()
    flash("Post hidden from public feeds.", "success")
    return redirect(url_for("admin.reports"))
