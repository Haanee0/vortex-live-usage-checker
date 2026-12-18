
import hashlib
import os
import secrets
import sqlite3
import uuid

from datetime import datetime, timedelta, timezone

from config import Config


class AccessTokenError(Exception):
    """Base exception for VORTEX access-token errors."""


class AccessTokenStore:
    """
    VORTEX passwordless direct-access token manager.

    - Generates cryptographically secure bearer tokens.
    - Stores only SHA-256 token hashes.
    - Supports expiry and revocation.
    - Associates each token with a customer and resource.
    - Never stores the original token.
    """

    def __init__(self, database_path=None):
        self.database_path = (
            database_path or Config.DATABASE_PATH
        )

        self._initialize_database()

    @staticmethod
    def _now():
        return datetime.now(timezone.utc)

    @staticmethod
    def _timestamp(value):
        return value.isoformat()

    @staticmethod
    def _hash_token(token):
        return hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()

    @staticmethod
    def _validate_identifier(value, field_name):
        if not isinstance(value, str):
            raise ValueError(f"Invalid {field_name}")

        value = value.strip()

        if not value or len(value) > 128:
            raise ValueError(f"Invalid {field_name}")

        return value

    def _connect(self):
        """
        Connect to SQLite and automatically create
        the database parent directory if missing.
        """

        database_path = os.path.abspath(
            self.database_path
        )

        database_dir = os.path.dirname(
            database_path
        )

        os.makedirs(
            database_dir,
            exist_ok=True
        )

        connection = sqlite3.connect(
            database_path,
            timeout=30
        )

        connection.row_factory = sqlite3.Row

        return connection

    def _initialize_database(self):
        connection = self._connect()

        try:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS access_tokens (
                    id TEXT PRIMARY KEY,
                    token_hash TEXT NOT NULL UNIQUE,
                    customer_id TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    label TEXT,
                    created_at TEXT NOT NULL,
                    expires_at TEXT,
                    revoked_at TEXT,
                    last_used_at TEXT
                )
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_access_tokens_customer
                ON access_tokens(customer_id)
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_access_tokens_resource
                ON access_tokens(resource_id)
            """)

            connection.commit()

        finally:
            connection.close()

    def create_token(
        self,
        customer_id,
        resource_id,
        expires_in_days=None,
        label=None
    ):
        """
        Create a new direct-access token.

        Returns the raw token only once.
        """

        customer_id = self._validate_identifier(
            customer_id,
            "customer ID"
        )

        resource_id = self._validate_identifier(
            resource_id,
            "resource ID"
        )

        if expires_in_days is not None:
            if (
                isinstance(expires_in_days, bool)
                or not isinstance(expires_in_days, int)
                or not 1 <= expires_in_days <= 3650
            ):
                raise ValueError(
                    "Expiry must be between 1 and 3650 days"
                )

        if label is not None:
            if not isinstance(label, str):
                raise ValueError("Invalid token label")

            label = label.strip()[:100] or None

        raw_token = secrets.token_urlsafe(32)

        token_hash = self._hash_token(raw_token)

        token_id = str(uuid.uuid4())

        now = self._now()

        expires_at = None

        if expires_in_days is not None:
            expires_at = self._timestamp(
                now + timedelta(days=expires_in_days)
            )

        connection = self._connect()

        try:
            connection.execute("""
                INSERT INTO access_tokens (
                    id,
                    token_hash,
                    customer_id,
                    resource_id,
                    label,
                    created_at,
                    expires_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                token_id,
                token_hash,
                customer_id,
                resource_id,
                label,
                self._timestamp(now),
                expires_at
            ))

            connection.commit()

        except sqlite3.IntegrityError as exc:
            raise AccessTokenError(
                "Unable to create access token"
            ) from exc

        finally:
            connection.close()

        return {
            "id": token_id,
            "token": raw_token,
            "customer_id": customer_id,
            "resource_id": resource_id,
            "created_at": self._timestamp(now),
            "expires_at": expires_at,
            "label": label
        }

    def resolve_token(self, token):
        """
        Validate a secret URL token.

        Returns trusted ownership metadata.
        Returns None for invalid, expired or revoked tokens.
        """

        if not isinstance(token, str):
            return None

        token = token.strip()

        if not token or len(token) > 256:
            return None

        token_hash = self._hash_token(token)

        connection = self._connect()

        try:
            row = connection.execute("""
                SELECT
                    id,
                    customer_id,
                    resource_id,
                    label,
                    created_at,
                    expires_at,
                    revoked_at
                FROM access_tokens
                WHERE token_hash = ?
                LIMIT 1
            """, (token_hash,)).fetchone()

            if row is None:
                return None

            if row["revoked_at"] is not None:
                return None

            now = self._now()

            if row["expires_at"]:
                try:
                    expiry = datetime.fromisoformat(
                        row["expires_at"]
                    )

                    if expiry.tzinfo is None:
                        expiry = expiry.replace(
                            tzinfo=timezone.utc
                        )

                    if now >= expiry:
                        return None

                except ValueError:
                    return None

            connection.execute("""
                UPDATE access_tokens
                SET last_used_at = ?
                WHERE id = ?
            """, (
                self._timestamp(now),
                row["id"]
            ))

            connection.commit()

            return {
                "id": row["id"],
                "customer_id": row["customer_id"],
                "resource_id": row["resource_id"],
                "label": row["label"],
                "created_at": row["created_at"],
                "expires_at": row["expires_at"]
            }

        finally:
            connection.close()

    def revoke_token(self, token_id, customer_id):
        """
        Revoke a token belonging to the specified customer.
        """

        token_id = self._validate_identifier(
            token_id,
            "token ID"
        )

        customer_id = self._validate_identifier(
            customer_id,
            "customer ID"
        )

        connection = self._connect()

        try:
            cursor = connection.execute("""
                UPDATE access_tokens
                SET revoked_at = ?
                WHERE id = ?
                  AND customer_id = ?
                  AND revoked_at IS NULL
            """, (
                self._timestamp(self._now()),
                token_id,
                customer_id
            ))

            connection.commit()

            return cursor.rowcount == 1

        finally:
            connection.close()

    def list_tokens(self, customer_id):
        """
        List token metadata.

        Raw tokens and token hashes are never returned.
        """

        customer_id = self._validate_identifier(
            customer_id,
            "customer ID"
        )

        connection = self._connect()

        try:
            rows = connection.execute("""
                SELECT
                    id,
                    resource_id,
                    label,
                    created_at,
                    expires_at,
                    revoked_at,
                    last_used_at
                FROM access_tokens
                WHERE customer_id = ?
                ORDER BY created_at DESC
            """, (customer_id,)).fetchall()

            return [
                dict(row)
                for row in rows
            ]

        finally:
            connection.close()


# Shared application instance.
access_token_store = AccessTokenStore()
                  
