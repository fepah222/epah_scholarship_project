import uuid
from datetime import datetime, timezone

from flask import request
from flask_login import current_user
from flask_socketio import join_room, emit

from ..extensions import db
from ..models import ConversationParticipant, Message, Conversation, MessageReceipt


def utcnow():
    return datetime.now(timezone.utc)


def register_socket_events(socketio):
    @socketio.on("connect")
    def connected(auth=None):
        if not current_user.is_authenticated:
            return False

    @socketio.on("join_conversation")
    def join_conversation(data):
        if not current_user.is_authenticated:
            return
        cid = (data or {}).get("conversation_id")
        participant = ConversationParticipant.query.filter_by(
            conversation_id=cid, user_id=current_user.id, is_active=True
        ).first()
        if not participant:
            emit("socket_error", {"message": "Not authorized for this conversation."})
            return
        join_room(cid)
        incoming = Message.query.filter(
            Message.conversation_id == cid,
            Message.sender_id != current_user.id,
        ).all()
        now = utcnow()
        for message in incoming:
            receipt = MessageReceipt.query.filter_by(
                message_id=message.id, user_id=current_user.id
            ).first()
            if receipt and receipt.delivered_at is None:
                receipt.delivered_at = now
        db.session.commit()
        emit("joined_conversation", {"conversation_id": cid})

    @socketio.on("send_message")
    def send_message(data):
        if not current_user.is_authenticated:
            return
        data = data or {}
        cid = data.get("conversation_id")
        body = (data.get("message") or "").strip()
        participant = ConversationParticipant.query.filter_by(
            conversation_id=cid, user_id=current_user.id, is_active=True
        ).first()
        if not participant or not body or len(body) > 5000:
            emit("socket_error", {"message": "Message invalid or conversation access denied."})
            return
        conversation = db.session.get(Conversation, cid)
        if not conversation:
            emit("socket_error", {"message": "Conversation not found."})
            return
        message = Message(
            id=str(uuid.uuid4()), conversation_id=cid, sender_id=current_user.id,
            message_type="text", message_text=body,
        )
        conversation.last_message_at = utcnow()
        db.session.add(message)
        db.session.flush()
        recipients = ConversationParticipant.query.filter(
            ConversationParticipant.conversation_id == cid,
            ConversationParticipant.user_id != current_user.id,
            ConversationParticipant.is_active.is_(True),
        ).all()
        for recipient in recipients:
            db.session.add(MessageReceipt(
                id=str(uuid.uuid4()), message_id=message.id,
                user_id=recipient.user_id,
            ))
        db.session.commit()
        payload = {
            "id": message.id, "conversation_id": cid,
            "sender_id": current_user.id, "sender_name": current_user.full_name,
            "message": body, "sent_at": message.sent_at.isoformat(),
        }
        emit("new_message", payload, to=cid)

    @socketio.on("mark_read")
    def mark_read(data):
        if not current_user.is_authenticated:
            return
        cid = (data or {}).get("conversation_id")
        participant = ConversationParticipant.query.filter_by(
            conversation_id=cid, user_id=current_user.id, is_active=True
        ).first()
        if not participant:
            return
        now = utcnow()
        participant.last_read_at = now
        receipts = MessageReceipt.query.join(
            Message, MessageReceipt.message_id == Message.id
        ).filter(
            Message.conversation_id == cid,
            Message.sender_id != current_user.id,
            MessageReceipt.user_id == current_user.id,
            MessageReceipt.read_at.is_(None),
        ).all()
        for receipt in receipts:
            receipt.delivered_at = receipt.delivered_at or now
            receipt.read_at = now
        db.session.commit()
        emit("read_receipt", {
            "conversation_id": cid, "user_id": current_user.id,
            "read_at": now.isoformat(),
        }, to=cid, include_self=False)
