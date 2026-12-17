import pytest
from pydantic import ValidationError

from messaging.omnichannel import CHANNELS, STATUSES, ConversationUpdate, InternalNote, ReplyInput


def test_omnichannel_supports_required_channels():
    assert set(CHANNELS) == {"whatsapp", "instagram", "facebook", "tiktok", "email"}


def test_conversation_statuses_keep_read_state_separate():
    assert {"new", "pending", "in_progress", "waiting_customer", "resolved", "archived"} == set(STATUSES)
    update = ConversationUpdate(status="pending", is_read=True)
    assert update.status == "pending"
    assert update.is_read is True


def test_invalid_status_is_rejected():
    with pytest.raises(ValidationError):
        ConversationUpdate(status="unread")


def test_internal_note_requires_non_empty_body():
    with pytest.raises(ValidationError):
        InternalNote(body=" ")


def test_reply_requires_explicit_whatsapp_consent_flag_by_default():
    reply = ReplyInput(body="Olá")
    assert reply.consent_confirmed is False
