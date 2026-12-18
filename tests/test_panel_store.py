
import os
import tempfile
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from core.panel_store import PanelStore, PanelStoreError


class PanelStoreTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(
            self.temp_dir.name,
            "panels.db"
        )

        self.key = Fernet.generate_key().decode()

        self.store = PanelStore(
            database_path=self.db_path,
            encryption_key=self.key,
        )

        self.url_patch = patch(
            "core.panel_store.validate_panel_url",
            return_value={
                "url": "https://panel.example.com:2053",
                "hostname": "panel.example.com",
                "port": 2053,
                "resolved_ips": ["93.184.216.34"],
            },
        )
        self.url_patch.start()

    def tearDown(self):
        self.url_patch.stop()
        self.temp_dir.cleanup()

    def create_panel(self):
        return self.store.create_panel(
            customer_id="customer-1",
            base_url="https://panel.example.com:2053",
            username="test-user",
            password="test-password",
            inbound_id="1",
            label="Test Panel",
        )

    def test_create_panel(self):
        result = self.create_panel()

        self.assertTrue(result["id"])
        self.assertEqual(result["customer_id"], "customer-1")
        self.assertEqual(result["hostname"], "panel.example.com")
        self.assertEqual(result["status"], "pending")

    def test_credentials_are_encrypted(self):
        result = self.create_panel()

        connection = self.store._connect()

        try:
            row = connection.execute(
                """
                SELECT encrypted_credentials
                FROM panels
                WHERE id = ?
                """,
                (result["id"],),
            ).fetchone()

            encrypted = bytes(row["encrypted_credentials"])

            self.assertNotIn(b"test-password", encrypted)
            self.assertNotIn(b"test-user", encrypted)
        finally:
            connection.close()

    def test_get_panel_decrypts_credentials(self):
        result = self.create_panel()

        panel = self.store.get_panel(
            result["id"],
            "customer-1",
        )

        self.assertEqual(panel["username"], "test-user")
        self.assertEqual(panel["password"], "test-password")
        self.assertEqual(panel["inbound_id"], "1")

    def test_wrong_customer_cannot_read_panel(self):
        result = self.create_panel()

        panel = self.store.get_panel(
            result["id"],
            "customer-2",
        )

        self.assertIsNone(panel)

    def test_list_panels_hides_credentials(self):
        self.create_panel()

        panels = self.store.list_panels("customer-1")

        self.assertEqual(len(panels), 1)
        self.assertNotIn("username", panels[0])
        self.assertNotIn("password", panels[0])
        self.assertNotIn("encrypted_credentials", panels[0])

    def test_update_panel_status(self):
        result = self.create_panel()

        updated = self.store.update_status(
            result["id"],
            "customer-1",
            "connected",
        )

        self.assertTrue(updated)

        panel = self.store.get_panel(
            result["id"],
            "customer-1",
        )

        self.assertEqual(panel["status"], "connected")

    def test_invalid_status_is_rejected(self):
        result = self.create_panel()

        with self.assertRaises(ValueError):
            self.store.update_status(
                result["id"],
                "customer-1",
                "unknown",
            )

    def test_wrong_customer_cannot_update_status(self):
        result = self.create_panel()

        updated = self.store.update_status(
            result["id"],
            "customer-2",
            "connected",
        )

        self.assertFalse(updated)

    def test_update_panel_credentials(self):
        result = self.create_panel()

        updated = self.store.update_panel(
            panel_id=result["id"],
            customer_id="customer-1",
            base_url="https://panel.example.com:2053",
            username="new-user",
            password="new-password",
            inbound_id="2",
            label="Updated Panel",
        )

        self.assertTrue(updated)

        panel = self.store.get_panel(
            result["id"],
            "customer-1",
        )

        self.assertEqual(panel["username"], "new-user")
        self.assertEqual(panel["password"], "new-password")
        self.assertEqual(panel["inbound_id"], "2")

    def test_delete_panel(self):
        result = self.create_panel()

        deleted = self.store.delete_panel(
            result["id"],
            "customer-1",
        )

        self.assertTrue(deleted)

        self.assertIsNone(
            self.store.get_panel(
                result["id"],
                "customer-1",
            )
        )

    def test_wrong_customer_cannot_delete_panel(self):
        result = self.create_panel()

        deleted = self.store.delete_panel(
            result["id"],
            "customer-2",
        )

        self.assertFalse(deleted)

    def test_invalid_encryption_key(self):
        store = PanelStore(
            database_path=self.db_path,
            encryption_key="invalid-key",
        )

        with self.assertRaises(PanelStoreError):
            store.create_panel(
                customer_id="customer-1",
                base_url="https://panel.example.com:2053",
                username="test-user",
                password="test-password",
            )


if __name__ == "__main__":
    unittest.main()
      
