
import os
import sqlite3
import tempfile
import unittest

from core.client_mapping import (
    ClientMappingStore,
    ClientMappingError,
)


class ClientMappingTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.db_path = os.path.join(
            self.temp_dir.name,
            "mapping_test.db"
        )

        self.store = ClientMappingStore(
            database_path=self.db_path
        )

        connection = sqlite3.connect(self.db_path)

        try:
            connection.execute("""
                CREATE TABLE subscriptions (
                    id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL
                )
            """)

            connection.execute("""
                CREATE TABLE panels (
                    id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL
                )
            """)

            connection.executemany(
                "INSERT INTO subscriptions VALUES (?, ?)",
                [
                    ("sub-1", "customer-1"),
                    ("sub-2", "customer-2"),
                ],
            )

            connection.executemany(
                "INSERT INTO panels VALUES (?, ?)",
                [
                    ("panel-1", "customer-1"),
                    ("panel-2", "customer-2"),
                ],
            )

            connection.commit()

        finally:
            connection.close()

    def tearDown(self):
        self.temp_dir.cleanup()

    def create_mapping(self):
        return self.store.create_mapping(
            customer_id="customer-1",
            subscription_id="sub-1",
            panel_id="panel-1",
            client_identifier="client-uuid-123",
        )

    def test_create_mapping(self):
        result = self.create_mapping()

        self.assertTrue(result["id"])
        self.assertEqual(
            result["customer_id"],
            "customer-1",
        )
        self.assertEqual(
            result["subscription_id"],
            "sub-1",
        )

    def test_get_mapping(self):
        self.create_mapping()

        result = self.store.get_mapping(
            "sub-1",
            "customer-1",
        )

        self.assertIsNotNone(result)
        self.assertEqual(
            result["client_identifier"],
            "client-uuid-123",
        )

    def test_wrong_customer_cannot_read_mapping(self):
        self.create_mapping()

        result = self.store.get_mapping(
            "sub-1",
            "customer-2",
        )

        self.assertIsNone(result)

    def test_mapping_rejects_foreign_subscription(self):
        with self.assertRaises(ClientMappingError):
            self.store.create_mapping(
                customer_id="customer-1",
                subscription_id="sub-2",
                panel_id="panel-1",
                client_identifier="client-123",
            )

    def test_mapping_rejects_foreign_panel(self):
        with self.assertRaises(ClientMappingError):
            self.store.create_mapping(
                customer_id="customer-1",
                subscription_id="sub-1",
                panel_id="panel-2",
                client_identifier="client-123",
            )

    def test_duplicate_subscription_mapping_is_rejected(self):
        self.create_mapping()

        with self.assertRaises(ClientMappingError):
            self.create_mapping()

    def test_resolve_client(self):
        self.create_mapping()

        result = self.store.resolve_client(
            {"id": "sub-1"},
            "customer-1",
        )

        self.assertEqual(
            result["panel_id"],
            "panel-1",
        )
        self.assertEqual(
            result["client_identifier"],
            "client-uuid-123",
        )

    def test_resolve_missing_mapping(self):
        with self.assertRaises(ClientMappingError):
            self.store.resolve_client(
                {"id": "sub-1"},
                "customer-1",
            )

    def test_update_mapping(self):
        self.create_mapping()

        updated = self.store.update_mapping(
            customer_id="customer-1",
            subscription_id="sub-1",
            panel_id="panel-1",
            client_identifier="new-client-456",
        )

        self.assertTrue(updated)

        result = self.store.get_mapping(
            "sub-1",
            "customer-1",
        )

        self.assertEqual(
            result["client_identifier"],
            "new-client-456",
        )

    def test_wrong_customer_cannot_update_mapping(self):
        self.create_mapping()

        with self.assertRaises(ClientMappingError):
            self.store.update_mapping(
                customer_id="customer-2",
                subscription_id="sub-1",
                panel_id="panel-2",
                client_identifier="another-client",
            )

    def test_delete_mapping(self):
        self.create_mapping()

        deleted = self.store.delete_mapping(
            "sub-1",
            "customer-1",
        )

        self.assertTrue(deleted)

        self.assertIsNone(
            self.store.get_mapping(
                "sub-1",
                "customer-1",
            )
        )

    def test_wrong_customer_cannot_delete_mapping(self):
        self.create_mapping()

        deleted = self.store.delete_mapping(
            "sub-1",
            "customer-2",
        )

        self.assertFalse(deleted)

    def test_list_mappings(self):
        self.create_mapping()

        mappings = self.store.list_mappings(
            "customer-1"
        )

        self.assertEqual(len(mappings), 1)
        self.assertEqual(
            mappings[0]["panel_id"],
            "panel-1",
        )

    def test_invalid_client_identifier(self):
        with self.assertRaises(ValueError):
            self.store.create_mapping(
                customer_id="customer-1",
                subscription_id="sub-1",
                panel_id="panel-1",
                client_identifier="",
            )


if __name__ == "__main__":
    unittest.main()
    
