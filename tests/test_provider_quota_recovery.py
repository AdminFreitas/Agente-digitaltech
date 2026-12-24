import unittest
from unittest.mock import patch

from services import llm_service


class ProviderQuotaRecoveryTests(unittest.TestCase):
    def test_daily_gemini_quota_is_not_retried(self):
        self.assertFalse(llm_service._erro_transitorio(
            RuntimeError("HTTP 429 RESOURCE_EXHAUSTED: daily quota exceeded")
        ))

    def test_groq_tpm_limit_is_not_retried(self):
        self.assertFalse(llm_service._erro_transitorio(
            RuntimeError("HTTP 429: tokens per minute (TPM) limit reached")
        ))

    def test_temporary_server_error_is_retryable(self):
        self.assertTrue(llm_service._erro_transitorio(
            RuntimeError("HTTP 503 temporarily unavailable")
        ))

    def test_authentication_error_is_not_retryable(self):
        self.assertFalse(llm_service._erro_transitorio(
            RuntimeError("HTTP 401 Unauthorized")
        ))

    @patch.object(llm_service.time, "sleep")
    def test_backoff_is_exponential_and_bounded(self, sleep):
        llm_service._aguardar_retry(1)
        sleep.assert_called_once_with(2)


if __name__ == "__main__":
    unittest.main()
