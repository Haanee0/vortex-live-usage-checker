
import os
import tempfile
import unittest

from core.access_tokens import AccessTokenStore


class AccessTokenTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(
            self.temp_dir.name,
            "test_tokens.db"
        )

        self.store = AccessTokenStore(
            database_path=self.db_path
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_create_token(self):
        result = self.store.create_token(
            customer_id="customer-1",
            resource_id="subscription-1",
        )

        self.assertTrue(result["token"])
        self.assertEqual(
            result["customer_id"],
            "customer-1",
        )

    def test_token_is_stored_as_hash(self):
        result = self.store.create_token(
            "customer-1",
            "subscription-1",
        )

        connection = self.store._connect()

        try:
            row = connection.execute(
                "SELECT token_hash FROM access_tokens"
            ).fetchone()

            self.assertNotEqual(
                row["token_hash"],
                result["token"],
            )

            self.assertEqual(
                len(row["token_hash"]),
                64,
            )
        finally:
            connection.close()

    def test_resolve_valid_token(self):
        result = self.store.create_token(
            "customer-1",
            "subscription-1",
        )

        resolved = self.store.resolve_token(
            result["token"]
        )

        self.assertIsNotNone(resolved)
        self.assertEqual(
            resolved["customer_id"],
            "customer-1",
        )

    def test_invalid_token_is_rejected(self):
        self.assertIsNone(
            self.store.resolve_token("invalid-token")
        )

    def test_revoked_token_is_rejected(self):
        result = self.store.create_token(
            "customer-1",
            "subscription-1",
        )

        revoked = self.store.revoke_token(
            result["id"],
            "customer-1",
        )

        self.assertTrue(revoked)

        self.assertIsNone(
            self.store.resolve_token(result["token"])
        )

    def test_wrong_customer_cannot_revoke_token(self):
        result = self.store.create_token(
            "customer-1",
            "subscription-1",
        )

        revoked = self.store.revoke_token(
            result["id"],
            "customer-2",
        )

        self.assertFalse(revoked)

        self.assertIsNotNone(
            self.store.resolve_token(result["token"])
        )

    def test_expired_token_is_rejected(self):
        result = self.store.create_token(
            "customer-1",
            "subscription-1",
            expires_in_days=1,
        )

        from datetime import timedelta

        expired_time = (
            self.store._now() - timedelta(days=1)
        )

        connection = self.store._connect()

        try:
            connection.execute(
                """
                UPDATE access_tokens
                SET expires_at = ?
                WHERE id = ?
                """,
                (
                    expired_time.isoformat(),
                    result["id"],
                ),
            )
            connection.commit()
        finally:
            connection.close()

        self.assertIsNone(
            self.store.resolve_token(result["token"])
        )

    def test_list_tokens_does_not_expose_secrets(self):
        self.store.create_token(
            "customer-1",
            "subscription-1",
        )

        tokens = self.store.list_tokens("customer-1")

        self.assertEqual(len(tokens), 1)
        self.assertNotIn("token", tokens[0])
        self.assertNotIn("token_hash", tokens[0])


if __name__ == "__main__":
    unittest.main()
  
