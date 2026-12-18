import uuid

from flask import Blueprint, render_template, abort, redirect, url_for, flash
from flask_login import login_required, current_user

from ..extensions import db
from ..models import (
    Conversation, ConversationParticipant, Message, InstitutionProfile,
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
        .order_by(Conversation.last_message_at.desc().nullslast())
        .all()
        if ids else []
    )
    return render_template("messaging/inbox.html", conversations=conversations)


@bp.post("/start/institution/<institution_id>")
@login_required
def start_institution_conversation(institution_id):
    if current_user.role != "student":
        abort(403)

    institution = db.session.get(InstitutionProfile, institution_id)
    if not institution or institution.verification_status != "approved":
        abort(404)

    existing_parts = ConversationParticipant.query.filter_by(
        user_id=current_user.id, is_active=True
    ).all()
    for part in existing_parts:
        other_participant = ConversationParticipant.query.filter_by(
            conversation_id=part.conversation_id,
            user_id=institution.user_id,
            is_active=True,
        ).first()
        if other_participant:
            return redirect(url_for(
                "messaging.conversation", conversation_id=part.conversation_id
            ))

    conversation = Conversation(
        id=str(uuid.uuid4()), conversation_type="student_institution"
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
            user_id=institution.user_id, is_active=True,
        ),
    ])
    db.session.commit()
    flash("Conversation started. You can now message the institution.", "success")
    return redirect(url_for(
        "messaging.conversation", conversation_id=conversation.id
    ))


@bp.get("/<conversation_id>")
@login_required
def conversation(conversation_id):
    part = ConversationParticipant.query.filter_by(
        conversation_id=conversation_id, user_id=current_user.id, is_active=True
    ).first()
    if not part:
        abort(403)
    messages = (
        Message.query.filter_by(conversation_id=conversation_id)
        .order_by(Message.sent_at.asc()).limit(200).all()
    )
    return render_template(
        "messaging/conversation.html",
        conversation_id=conversation_id, messages=messages,
    )
