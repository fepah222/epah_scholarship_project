import uuid
from datetime import datetime, timezone

from flask import Blueprint, render_template, abort, redirect, url_for, flash
from flask_login import login_required, current_user

from ..extensions import db
from ..models import (
    Conversation, ConversationParticipant, Message,
    InstitutionProfile, StudentProfile,
)

bp = Blueprint("messaging", __name__, url_prefix="/messages")


@bp.get("/")
@login_required
def inbox():
    parts = ConversationParticipant.query.filter_by(
        user_id=current_user.id, is_active=True
    ).all()
    ids = [part.conversation_id for part in parts]
    conversations = (
        Conversation.query.filter(Conversation.id.in_(ids))
        .order_by(Conversation.last_message_at.desc())
        .all()
        if ids else []
    )
    return render_template("messaging/inbox.html", conversations=conversations)


@bp.post("/start/<institution_id>")
@login_required
def start_with_institution(institution_id):
    if current_user.role != "student":
        abort(403)
    student = StudentProfile.query.filter_by(user_id=current_user.id).first()
    institution = db.session.get(InstitutionProfile, institution_id)
    if not student or not institution or institution.verification_status != "approved":
        abort(404)

    institution_user_id = institution.user_id
    existing = (
        Conversation.query
        .join(ConversationParticipant, ConversationParticipant.conversation_id == Conversation.id)
        .filter(ConversationParticipant.user_id == current_user.id)
        .filter(Conversation.id.in_(
            db.session.query(ConversationParticipant.conversation_id).filter(
                ConversationParticipant.user_id == institution_user_id,
                ConversationParticipant.is_active.is_(True),
            )
        ))
        .first()
    )
    if existing:
        return redirect(url_for("messaging.conversation", conversation_id=existing.id))

    conversation = Conversation(
        id=str(uuid.uuid4()),
        conversation_type="student_institution",
        last_message_at=datetime.now(timezone.utc),
    )
    db.session.add(conversation)
    db.session.flush()
    db.session.add_all([
        ConversationParticipant(
            id=str(uuid.uuid4()), conversation_id=conversation.id,
            user_id=current_user.id, is_active=True,
        ),
        ConversationParticipant(
            id=str(uuid.uuid4()), conversation_id=conversation.id,
            user_id=institution_user_id, is_active=True,
        ),
    ])
    db.session.commit()
    flash("Conversation started. You can now send a message.", "success")
    return redirect(url_for("messaging.conversation", conversation_id=conversation.id))


@bp.get("/<conversation_id>")
@login_required
def conversation(conversation_id):
    part = ConversationParticipant.query.filter_by(
        conversation_id=conversation_id,
        user_id=current_user.id,
        is_active=True,
    ).first()
    if not part:
        abort(403)
    messages = (
        Message.query.filter_by(conversation_id=conversation_id)
        .order_by(Message.sent_at.asc()).limit(200).all()
    )
    part.last_read_at = datetime.now(timezone.utc)
    db.session.commit()
    return render_template(
        "messaging/conversation.html",
        conversation_id=conversation_id,
        messages=messages,
    )
