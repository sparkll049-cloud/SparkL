import unittest

from app.core.idle_session import idle_session_error


class IdleSessionPolicyTests(unittest.TestCase):
    def setUp(self):
        self.now_ms = 1_800_000_000_000

    def test_missing_header_preserves_external_client_compatibility(self):
        self.assertIsNone(idle_session_error(None, now_ms=self.now_ms))

    def test_recent_activity_is_valid(self):
        self.assertIsNone(
            idle_session_error(str(self.now_ms - 59 * 60 * 1000), now_ms=self.now_ms)
        )

    def test_exactly_one_hour_is_expired(self):
        self.assertEqual(
            idle_session_error(str(self.now_ms - 60 * 60 * 1000), now_ms=self.now_ms),
            "inactivity_timeout",
        )

    def test_malformed_timestamp_is_rejected(self):
        self.assertEqual(
            idle_session_error("not-a-timestamp", now_ms=self.now_ms),
            "invalid_activity_timestamp",
        )

    def test_timestamp_far_in_future_is_rejected(self):
        self.assertEqual(
            idle_session_error(str(self.now_ms + 61_000), now_ms=self.now_ms),
            "invalid_activity_timestamp",
        )


if __name__ == "__main__":
    unittest.main()
