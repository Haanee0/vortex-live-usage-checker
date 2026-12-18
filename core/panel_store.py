
import json
import os
import sqlite3
import uuid

from datetime import datetime, timezone
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

from config import Config
from core.security import validate_panel_url


class PanelStoreError(Exception):
    """Base exception for VORTEX panel storage errors."""


class PanelStore:
    """
    Secure multi-customer 3X-UI panel storage.

    Panel URL, username, password and inbound ID are encrypted.
    Only trusted backend code should call get_panel().
    """

    def __init__(self, database_path=None, encryption_key=None):
        self.database_path = (
            database_path or Config.DATABASE_PATH
        )

        self.encryption_key = (
            encryption_key
            or os.getenv("PANEL_ENCRYPTION_KEY", "")
        )

        os.makedirs(
            os.path.dirname(
                os.path.abspath(self.database_path)
            ),
            exist_ok=True
        )

        self._initialize_database()

    def _get_fernet(self):
        if not self.encryption_key:
            raise PanelStoreError(
                "PANEL_ENCRYPTION_KEY is not configured"
            )

        try:
            key = (
                self.encryption_key.encode("utf-8")
                if isinstance(self.encryption_key, str)
                else self.encryption_key
            )

            return Fernet(key)

        except (ValueError, TypeError) as exc:
            raise PanelStoreError(
                "Invalid panel encryption key"
            ) from exc

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _validate_id(value, field_name):
        if not isinstance(value, str):
            raise ValueError(f"Invalid {field_name}")

        value = value.strip()

        if not value or len(value) > 128:
            raise ValueError(f"Invalid {field_name}")

        return value

    @staticmethod
    def _validate_credentials(
        base_url,
        username,
        password,
        inbound_id=None
    ):
        if not isinstance(username, str) or not username.strip():
            raise ValueError("Panel username is required")

        if not isinstance(password, str) or not password:
            raise ValueError("Panel password is required")

        if len(username) > 256 or len(password) > 2048:
            raise ValueError("Panel credentials are too long")

        if inbound_id is not None:
            if isinstance(inbound_id, bool):
                raise ValueError("Invalid inbound ID")

            if not isinstance(inbound_id, (str, int)):
                raise ValueError("Invalid inbound ID")

            inbound_id = str(inbound_id).strip()

            if not inbound_id or len(inbound_id) > 128:
                raise ValueError("Invalid inbound ID")

        # Initial HTTPS/public-IP/port validation.
        panel = validate_panel_url(base_url)

        return {
            "base_url": panel["url"],
            "hostname": panel["hostname"],
            "username": username.strip(),
            "password": password,
            "inbound_id": inbound_id
        }

    def _encrypt(self, credentials):
        try:
            payload = json.dumps(
                credentials,
                separators=(",", ":")
            ).encode("utf-8")

            return self._get_fernet().encrypt(payload)

        except (TypeError, ValueError) as exc:
            raise PanelStoreError(
                "Unable to encrypt panel credentials"
            ) from exc

    def _decrypt(self, encrypted_data):
        try:
            payload = self._get_fernet().decrypt(
                bytes(encrypted_data)
            )

            credentials = json.loads(
                payload.decode("utf-8")
            )

            if not isinstance(credentials, dict):
                raise ValueError("Invalid credential data")

            return credentials

        except (InvalidToken, UnicodeDecodeError, ValueError) as exc:
            raise PanelStoreError(
                "Unable to decrypt panel credentials"
            ) from exc

    def _connect(self):
        connection = sqlite3.connect(
            self.database_path,
            timeout=15
        )

        connection.row_factory = sqlite3.Row

        return connection

    def _initialize_database(self):
        connection = self._connect()

        try:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS panels (
                    id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    encrypted_credentials BLOB NOT NULL,
                    hostname TEXT NOT NULL,
                    label TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_panels_customer
                ON panels(customer_id)
            """)

            connection.commit()

        finally:
            connection.close()

    def create_panel(
        self,
        customer_id,
        base_url,
        username,
        password,
        inbound_id=None,
        label=None
    ):
        """
        Register a panel for a customer.

        Raw credentials are encrypted before database storage.
        """

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        credentials = self._validate_credentials(
            base_url,
            username,
            password,
            inbound_id
        )

        if label is not None:
            if not isinstance(label, str):
                raise ValueError("Invalid panel label")

            label = label.strip()[:100] or None

        encrypted_credentials = self._encrypt(credentials)

        panel_id = str(uuid.uuid4())
        now = self._now()

        connection = self._connect()

        try:
            connection.execute("""
                INSERT INTO panels (
                    id,
                    customer_id,
                    encrypted_credentials,
                    hostname,
                    label,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                panel_id,
                customer_id,
                encrypted_credentials,
                credentials["hostname"],
                label,
                "pending",
                now,
                now
            ))

            connection.commit()

        finally:
            connection.close()

        return {
            "id": panel_id,
            "customer_id": customer_id,
            "hostname": credentials["hostname"],
            "label": label,
            "status": "pending",
            "created_at": now
        }

    def get_panel(self, panel_id, customer_id):
        """
        Retrieve panel credentials for trusted backend use.

        IMPORTANT:
        Never return this result directly from a public API.
        """

        panel_id = self._validate_id(
            panel_id,
            "panel ID"
        )

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        connection = self._connect()

        try:
            row = connection.execute("""
                SELECT *
                FROM panels
                WHERE id = ?
                  AND customer_id = ?
                LIMIT 1
            """, (
                panel_id,
                customer_id
            )).fetchone()

            if row is None:
                return None

            credentials = self._decrypt(
                row["encrypted_credentials"]
            )

            return {
                "id": row["id"],
                "customer_id": row["customer_id"],
                "hostname": row["hostname"],
                "label": row["label"],
                "status": row["status"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                **credentials
            }

        finally:
            connection.close()

    def list_panels(self, customer_id):
        """
        List panel metadata without exposing credentials.
        """

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        connection = self._connect()

        try:
            rows = connection.execute("""
                SELECT
                    id,
                    customer_id,
                    hostname,
                    label,
                    status,
                    created_at,
                    updated_at
                FROM panels
                WHERE customer_id = ?
                ORDER BY created_at DESC
            """, (customer_id,)).fetchall()

            return [dict(row) for row in rows]

        finally:
            connection.close()

    def update_panel(
        self,
        panel_id,
        customer_id,
        base_url,
        username,
        password,
        inbound_id=None,
        label=None
    ):
        """
        Replace panel credentials after validating the new details.
        """

        panel_id = self._validate_id(
            panel_id,
            "panel ID"
        )

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        credentials = self._validate_credentials(
            base_url,
            username,
            password,
            inbound_id
        )

        if label is not None:
            if not isinstance(label, str):
                raise ValueError("Invalid panel label")

            label = label.strip()[:100] or None

        encrypted_credentials = self._encrypt(credentials)

        connection = self._connect()

        try:
            cursor = connection.execute("""
                UPDATE panels
                SET encrypted_credentials = ?,
                    hostname = ?,
                    label = ?,
                    status = 'pending',
                    updated_at = ?
                WHERE id = ?
                  AND customer_id = ?
            """, (
                encrypted_credentials,
                credentials["hostname"],
                label,
                self._now(),
                panel_id,
                customer_id
            ))

            connection.commit()

            return cursor.rowcount == 1

        finally:
            connection.close()

    def update_status(
        self,
        panel_id,
        customer_id,
        status
    ):
        allowed_statuses = {
            "pending",
            "connected",
            "disconnected",
            "error",
            "disabled"
        }

        if status not in allowed_statuses:
            raise ValueError("Invalid panel status")

        panel_id = self._validate_id(
            panel_id,
            "panel ID"
        )

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        connection = self._connect()

        try:
            cursor = connection.execute("""
                UPDATE panels
                SET status = ?,
                    updated_at = ?
                WHERE id = ?
                  AND customer_id = ?
            """, (
                status,
                self._now(),
                panel_id,
                customer_id
            ))

            connection.commit()

            return cursor.rowcount == 1

        finally:
            connection.close()

    def delete_panel(self, panel_id, customer_id):
        """
        Delete a panel belonging to the specified customer.
        """

        panel_id = self._validate_id(
            panel_id,
            "panel ID"
        )

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        connection = self._connect()

        try:
            cursor = connection.execute("""
                DELETE FROM panels
                WHERE id = ?
                  AND customer_id = ?
            """, (
                panel_id,
                customer_id
            ))

            connection.commit()

            return cursor.rowcount == 1

        finally:
            connection.close()


# Shared application instance.
panel_store = PanelStore()
  
