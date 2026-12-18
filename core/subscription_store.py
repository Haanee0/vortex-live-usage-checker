
import os
import sqlite3
import uuid

from datetime import datetime, timezone
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken

from config import Config


class SubscriptionStoreError(Exception):
    """Base exception for subscription storage errors."""


class SubscriptionStore:
    """
    Secure VORTEX subscription storage.

    Subscription URLs are encrypted before being stored.
    The encryption key must be provided through the environment.
    """

    def __init__(self, database_path=None, encryption_key=None):
        self.database_path = (
            database_path or Config.DATABASE_PATH
        )

        self.encryption_key = (
            encryption_key
            or os.getenv("SUBSCRIPTION_ENCRYPTION_KEY", "")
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
            raise SubscriptionStoreError(
                "SUBSCRIPTION_ENCRYPTION_KEY is not configured"
            )

        try:
            return Fernet(
                self.encryption_key.encode("utf-8")
                if isinstance(self.encryption_key, str)
                else self.encryption_key
            )
        except (ValueError, TypeError) as exc:
            raise SubscriptionStoreError(
                "Invalid subscription encryption key"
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
    def _validate_url(url):
        if not isinstance(url, str):
            raise ValueError("Subscription URL is required")

        url = url.strip()

        if not url or len(url) > 8192:
            raise ValueError("Invalid subscription URL")

        parsed = urlparse(url)

        if parsed.scheme.lower() != "https":
            raise ValueError(
                "Only HTTPS subscription URLs are supported"
            )

        if not parsed.hostname:
            raise ValueError("Invalid subscription URL")

        if parsed.username or parsed.password:
            raise ValueError(
                "Credentials must not be embedded in the URL"
            )

        try:
            parsed.port
        except ValueError as exc:
            raise ValueError("Invalid subscription URL port") from exc

        return url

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
                CREATE TABLE IF NOT EXISTS subscriptions (
                    id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    token_id TEXT,
                    encrypted_url BLOB NOT NULL,
                    label TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_subscriptions_customer
                ON subscriptions(customer_id)
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_subscriptions_token
                ON subscriptions(token_id)
            """)

            connection.commit()

        finally:
            connection.close()

    def create_subscription(
        self,
        customer_id,
        subscription_url,
        token_id=None,
        label=None
    ):
        """
        Create a subscription record.

        The URL is encrypted before it reaches SQLite.
        """

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        subscription_url = self._validate_url(
            subscription_url
        )

        if token_id is not None:
            token_id = self._validate_id(
                token_id,
                "token ID"
            )

        if label is not None:
            if not isinstance(label, str):
                raise ValueError("Invalid subscription label")

            label = label.strip()[:100] or None

        fernet = self._get_fernet()

        encrypted_url = fernet.encrypt(
            subscription_url.encode("utf-8")
        )

        subscription_id = str(uuid.uuid4())
        now = self._now()

        connection = self._connect()

        try:
            connection.execute("""
                INSERT INTO subscriptions (
                    id,
                    customer_id,
                    token_id,
                    encrypted_url,
                    label,
                    status,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                subscription_id,
                customer_id,
                token_id,
                encrypted_url,
                label,
                "pending",
                now,
                now
            ))

            connection.commit()

        finally:
            connection.close()

        return {
            "id": subscription_id,
            "customer_id": customer_id,
            "token_id": token_id,
            "label": label,
            "status": "pending",
            "created_at": now
        }

    def get_subscription(self, subscription_id, customer_id):
        """
        Retrieve one subscription owned by the specified customer.

        The URL is decrypted only for trusted backend operations.
        """

        subscription_id = self._validate_id(
            subscription_id,
            "subscription ID"
        )

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        connection = self._connect()

        try:
            row = connection.execute("""
                SELECT *
                FROM subscriptions
                WHERE id = ?
                  AND customer_id = ?
                LIMIT 1
            """, (
                subscription_id,
                customer_id
            )).fetchone()

            if row is None:
                return None

            try:
                subscription_url = self._get_fernet().decrypt(
                    bytes(row["encrypted_url"])
                ).decode("utf-8")

            except (InvalidToken, UnicodeDecodeError) as exc:
                raise SubscriptionStoreError(
                    "Unable to decrypt subscription URL"
                ) from exc

            return {
                "id": row["id"],
                "customer_id": row["customer_id"],
                "token_id": row["token_id"],
                "subscription_url": subscription_url,
                "label": row["label"],
                "status": row["status"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"]
            }

        finally:
            connection.close()

    def list_subscriptions(self, customer_id):
        """
        List subscription metadata.

        Encrypted URLs and decrypted URLs are not returned.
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
                    token_id,
                    label,
                    status,
                    created_at,
                    updated_at
                FROM subscriptions
                WHERE customer_id = ?
                ORDER BY created_at DESC
            """, (customer_id,)).fetchall()

            return [dict(row) for row in rows]

        finally:
            connection.close()

    def update_status(
        self,
        subscription_id,
        customer_id,
        status
    ):
        allowed_statuses = {
            "pending",
            "active",
            "expired",
            "disabled",
            "error"
        }

        if status not in allowed_statuses:
            raise ValueError("Invalid subscription status")

        subscription_id = self._validate_id(
            subscription_id,
            "subscription ID"
        )

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        connection = self._connect()

        try:
            cursor = connection.execute("""
                UPDATE subscriptions
                SET status = ?,
                    updated_at = ?
                WHERE id = ?
                  AND customer_id = ?
            """, (
                status,
                self._now(),
                subscription_id,
                customer_id
            ))

            connection.commit()

            return cursor.rowcount == 1

        finally:
            connection.close()

    def delete_subscription(
        self,
        subscription_id,
        customer_id
    ):
        """
        Delete a subscription owned by the specified customer.
        """

        subscription_id = self._validate_id(
            subscription_id,
            "subscription ID"
        )

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        connection = self._connect()

        try:
            cursor = connection.execute("""
                DELETE FROM subscriptions
                WHERE id = ?
                  AND customer_id = ?
            """, (
                subscription_id,
                customer_id
            ))

            connection.commit()

            return cursor.rowcount == 1

        finally:
            connection.close()


# Shared application instance.
subscription_store = SubscriptionStore()
      
