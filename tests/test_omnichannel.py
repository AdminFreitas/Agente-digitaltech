import unittest
from pydantic import ValidationError

from messaging.omnichannel import CHANNELS, STATUSES, ConversationUpdate, InternalNote, ReplyInput


class OmnichannelModelTests(unittest.TestCase):
    def test_required_channels_are_supported(self):
        self.assertEqual(set(CHANNELS), {"whatsapp", "instagram", "facebook", "tiktok", "email"})

    def test_read_state_is_independent_from_conversation_status(self):
        self.assertEqual(
            set(STATUSES),
            {"new", "pending", "in_progress", "waiting_customer", "resolved", "archived"},
        )
        update = ConversationUpdate(status="pending", is_read=True)
        self.assertEqual(update.status, "pending")
        self.assertTrue(update.is_read)

    def test_invalid_status_is_rejected(self):
        with self.assertRaises(ValidationError):
            ConversationUpdate(status="unread")

    def test_internal_note_rejects_whitespace_only(self):
        with self.assertRaises(ValidationError):
            InternalNote(body=" ")

    def test_reply_requires_explicit_whatsapp_consent_flag_by_default(self):
        reply = ReplyInput(body="Olá")
        self.assertFalse(reply.consent_confirmed)


if __name__ == "__main__":
    unittest.main()
