import uuid
from datetime import datetime, timezone

from flask_login import current_user
from flask_socketio import emit, join_room

from ..extensions import db
from ..models import Conversation, ConversationParticipant, Message


def register_socket_events(socketio):
    @socketio.on("connect")
    def connected(auth=None):
        if not current_user.is_authenticated:
            return False

    @socketio.on("join_conversation")
    def join_conversation(data):
        if not current_user.is_authenticated:
            return
        conversation_id = (data or {}).get("conversation_id")
        participant = ConversationParticipant.query.filter_by(
            conversation_id=conversation_id,
            user_id=current_user.id,
            is_active=True,
        ).first()
        if participant:
            join_room(conversation_id)
            emit("joined_conversation", {"conversation_id": conversation_id})
        else:
            emit("socket_error", {"message": "You are not authorized for this conversation."})

    @socketio.on("send_message")
    def send_message(data):
        if not current_user.is_authenticated:
            emit("socket_error", {"message": "Please sign in again to send messages."})
            return

        data = data or {}
        conversation_id = data.get("conversation_id")
        body = (data.get("message") or "").strip()
        participant = ConversationParticipant.query.filter_by(
            conversation_id=conversation_id,
            user_id=current_user.id,
            is_active=True,
        ).first()
        conversation = db.session.get(Conversation, conversation_id) if conversation_id else None

        if not participant or not conversation or not body or len(body) > 5000:
            emit("socket_error", {"message": "Message invalid or conversation access denied."})
            return

        message = Message(
            id=str(uuid.uuid4()),
            conversation_id=conversation_id,
            sender_id=current_user.id,
            message_type="text",
            message_text=body,
        )
        conversation.last_message_at = datetime.now(timezone.utc)
        db.session.add(message)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
            emit("socket_error", {"message": "Your message could not be saved. Please try again."})
            return

        payload = {
            "id": message.id,
            "conversation_id": conversation_id,
            "sender_id": current_user.id,
            "sender_name": current_user.full_name,
            "message": body,
            "sent_at": message.sent_at.isoformat(),
        }
        emit("new_message", payload, to=conversation_id)
        emit("message_sent", {"id": message.id})

    @socketio.on("mark_read")
    def mark_read(data):
        if not current_user.is_authenticated:
            return
        conversation_id = (data or {}).get("conversation_id")
        participant = ConversationParticipant.query.filter_by(
            conversation_id=conversation_id,
            user_id=current_user.id,
            is_active=True,
        ).first()
        if not participant:
            return
        participant.last_read_at = datetime.now(timezone.utc)
        db.session.commit()
        emit(
            "read_receipt",
            {"conversation_id": conversation_id, "user_id": current_user.id},
            to=conversation_id,
            include_self=False,
        )
