
import os
import tempfile
import unittest

from cryptography.fernet import Fernet

from core.subscription_store import (
    SubscriptionStore,
    SubscriptionStoreError,
)


class SubscriptionStoreTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.db_path = os.path.join(
            self.temp_dir.name,
            "subscriptions.db"
        )

        self.key = Fernet.generate_key().decode()

        self.store = SubscriptionStore(
            database_path=self.db_path,
            encryption_key=self.key,
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_test_subscription(self):
        return self.store.create_subscription(
            customer_id="customer-1",
            subscription_url="https://example.com/subscription",
            label="Test Subscription",
        )

    def test_create_subscription(self):
        result = self.create_test_subscription()

        self.assertTrue(result["id"])
        self.assertEqual(result["customer_id"], "customer-1")
        self.assertEqual(result["status"], "pending")

    def test_subscription_url_is_encrypted(self):
        result = self.create_test_subscription()

        connection = self.store._connect()

        try:
            row = connection.execute(
                """
                SELECT encrypted_url
                FROM subscriptions
                WHERE id = ?
                """,
                (result["id"],),
            ).fetchone()

            self.assertIsNotNone(row)

            encrypted = bytes(row["encrypted_url"])

            self.assertNotIn(
                b"https://example.com/subscription",
                encrypted,
            )
        finally:
            connection.close()

    def test_get_subscription_decrypts_url(self):
        result = self.create_test_subscription()

        subscription = self.store.get_subscription(
            result["id"],
            "customer-1",
        )

        self.assertEqual(
            subscription["subscription_url"],
            "https://example.com/subscription",
        )

    def test_wrong_customer_cannot_read_subscription(self):
        result = self.create_test_subscription()

        subscription = self.store.get_subscription(
            result["id"],
            "customer-2",
        )

        self.assertIsNone(subscription)

    def test_list_subscriptions_hides_urls(self):
        self.create_test_subscription()

        subscriptions = self.store.list_subscriptions(
            "customer-1"
        )

        self.assertEqual(len(subscriptions), 1)
        self.assertNotIn(
            "subscription_url",
            subscriptions[0],
        )
        self.assertNotIn(
            "encrypted_url",
            subscriptions[0],
        )

    def test_update_subscription_status(self):
        result = self.create_test_subscription()

        updated = self.store.update_status(
            result["id"],
            "customer-1",
            "active",
        )

        self.assertTrue(updated)

        subscription = self.store.get_subscription(
            result["id"],
            "customer-1",
        )

        self.assertEqual(subscription["status"], "active")

    def test_invalid_status_is_rejected(self):
        result = self.create_test_subscription()

        with self.assertRaises(ValueError):
            self.store.update_status(
                result["id"],
                "customer-1",
                "unknown",
            )

    def test_wrong_customer_cannot_update_status(self):
        result = self.create_test_subscription()

        updated = self.store.update_status(
            result["id"],
            "customer-2",
            "active",
        )

        self.assertFalse(updated)

    def test_delete_subscription(self):
        result = self.create_test_subscription()

        deleted = self.store.delete_subscription(
            result["id"],
            "customer-1",
        )

        self.assertTrue(deleted)

        self.assertIsNone(
            self.store.get_subscription(
                result["id"],
                "customer-1",
            )
        )

    def test_wrong_customer_cannot_delete(self):
        result = self.create_test_subscription()

        deleted = self.store.delete_subscription(
            result["id"],
            "customer-2",
        )

        self.assertFalse(deleted)

    def test_http_subscription_url_is_rejected(self):
        with self.assertRaises(ValueError):
            self.store.create_subscription(
                "customer-1",
                "http://example.com/subscription",
            )

    def test_invalid_encryption_key_is_rejected(self):
        store = SubscriptionStore(
            database_path=self.db_path,
            encryption_key="invalid-key",
        )

        with self.assertRaises(SubscriptionStoreError):
            store.create_subscription(
                "customer-1",
                "https://example.com/subscription",
            )


if __name__ == "__main__":
    unittest.main()
  
