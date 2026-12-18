
import sqlite3

from datetime import datetime, timezone

from config import Config


class ClientMappingError(Exception):
    """Base exception for VORTEX client mapping errors."""


class ClientMappingStore:
    """
    Secure mapping between:
        Customer -> Subscription -> Panel -> Client

    Each subscription has one active client mapping.

    Customer and panel ownership are verified using database records.
    """

    def __init__(self, database_path=None):
        self.database_path = (
            database_path or Config.DATABASE_PATH
        )

        self._initialize_database()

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
    def _validate_client_identifier(value):
        if not isinstance(value, str):
            raise ValueError("Invalid client identifier")

        value = value.strip()

        if not value or len(value) > 256:
            raise ValueError("Invalid client identifier")

        return value

    def _connect(self):
        connection = sqlite3.connect(
            self.database_path,
            timeout=15
        )

        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")

        return connection

    def _initialize_database(self):
        connection = self._connect()

        try:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS client_mappings (
                    id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL,
                    subscription_id TEXT NOT NULL UNIQUE,
                    panel_id TEXT NOT NULL,
                    client_identifier TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_client_mappings_customer
                ON client_mappings(customer_id)
            """)

            connection.execute("""
                CREATE INDEX IF NOT EXISTS
                idx_client_mappings_panel
                ON client_mappings(panel_id)
            """)

            connection.commit()

        finally:
            connection.close()

    def _verify_ownership(
        self,
        connection,
        subscription_id,
        panel_id,
        customer_id
    ):
        """
        Verify that both subscription and panel belong
        to the same customer.
        """

        subscription = connection.execute("""
            SELECT id
            FROM subscriptions
            WHERE id = ?
              AND customer_id = ?
            LIMIT 1
        """, (
            subscription_id,
            customer_id
        )).fetchone()

        if subscription is None:
            raise ClientMappingError(
                "Subscription does not belong to this customer"
            )

        panel = connection.execute("""
            SELECT id
            FROM panels
            WHERE id = ?
              AND customer_id = ?
            LIMIT 1
        """, (
            panel_id,
            customer_id
        )).fetchone()

        if panel is None:
            raise ClientMappingError(
                "Panel does not belong to this customer"
            )

    def create_mapping(
        self,
        customer_id,
        subscription_id,
        panel_id,
        client_identifier
    ):
        """
        Create a verified subscription-to-client mapping.
        """

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        subscription_id = self._validate_id(
            subscription_id,
            "subscription ID"
        )

        panel_id = self._validate_id(
            panel_id,
            "panel ID"
        )

        client_identifier = (
            self._validate_client_identifier(
                client_identifier
            )
        )

        mapping_id = __import__("uuid").uuid4().hex
        now = self._now()

        connection = self._connect()

        try:
            connection.execute("BEGIN IMMEDIATE")

            self._verify_ownership(
                connection,
                subscription_id,
                panel_id,
                customer_id
            )

            connection.execute("""
                INSERT INTO client_mappings (
                    id,
                    customer_id,
                    subscription_id,
                    panel_id,
                    client_identifier,
                    created_at,
                    updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                mapping_id,
                customer_id,
                subscription_id,
                panel_id,
                client_identifier,
                now,
                now
            ))

            connection.commit()

            return {
                "id": mapping_id,
                "customer_id": customer_id,
                "subscription_id": subscription_id,
                "panel_id": panel_id,
                "client_identifier": client_identifier,
                "created_at": now
            }

        except sqlite3.IntegrityError as exc:
            connection.rollback()

            raise ClientMappingError(
                "A mapping already exists for this subscription"
            ) from exc

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.close()

    def get_mapping(
        self,
        subscription_id,
        customer_id
    ):
        """
        Retrieve a mapping only when the customer owns it.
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
                SELECT
                    id,
                    customer_id,
                    subscription_id,
                    panel_id,
                    client_identifier,
                    created_at,
                    updated_at
                FROM client_mappings
                WHERE subscription_id = ?
                  AND customer_id = ?
                LIMIT 1
            """, (
                subscription_id,
                customer_id
            )).fetchone()

            if row is None:
                return None

            return dict(row)

        finally:
            connection.close()

    def resolve_client(
        self,
        subscription,
        customer_id
    ):
        """
        Resolver compatible with UsageService.client_resolver.

        UsageService calls:
            resolve_client(subscription, customer_id)

        The subscription ID and customer ID are checked again.
        """

        if not isinstance(subscription, dict):
            raise ClientMappingError(
                "Invalid subscription record"
            )

        subscription_id = subscription.get("id")

        subscription_id = self._validate_id(
            subscription_id,
            "subscription ID"
        )

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        mapping = self.get_mapping(
            subscription_id,
            customer_id
        )

        if mapping is None:
            raise ClientMappingError(
                "No client mapping exists for this subscription"
            )

        # Re-check ownership against current database records.
        connection = self._connect()

        try:
            self._verify_ownership(
                connection,
                subscription_id,
                mapping["panel_id"],
                customer_id
            )

        finally:
            connection.close()

        return {
            "panel_id": mapping["panel_id"],
            "client_identifier": mapping["client_identifier"]
        }

    def update_mapping(
        self,
        customer_id,
        subscription_id,
        panel_id,
        client_identifier
    ):
        """
        Update an existing mapping after ownership verification.
        """

        customer_id = self._validate_id(
            customer_id,
            "customer ID"
        )

        subscription_id = self._validate_id(
            subscription_id,
            "subscription ID"
        )

        panel_id = self._validate_id(
            panel_id,
            "panel ID"
        )

        client_identifier = (
            self._validate_client_identifier(
                client_identifier
            )
        )

        connection = self._connect()

        try:
            connection.execute("BEGIN IMMEDIATE")

            self._verify_ownership(
                connection,
                subscription_id,
                panel_id,
                customer_id
            )

            cursor = connection.execute("""
                UPDATE client_mappings
                SET panel_id = ?,
                    client_identifier = ?,
                    updated_at = ?
                WHERE subscription_id = ?
                  AND customer_id = ?
            """, (
                panel_id,
                client_identifier,
                self._now(),
                subscription_id,
                customer_id
            ))

            connection.commit()

            return cursor.rowcount == 1

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.close()

    def delete_mapping(
        self,
        subscription_id,
        customer_id
    ):
        """
        Delete a mapping belonging to the specified customer.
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
                DELETE FROM client_mappings
                WHERE subscription_id = ?
                  AND customer_id = ?
            """, (
                subscription_id,
                customer_id
            ))

            connection.commit()

            return cursor.rowcount == 1

        finally:
            connection.close()

    def list_mappings(self, customer_id):
        """
        List mappings belonging to one customer.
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
                    subscription_id,
                    panel_id,
                    client_identifier,
                    created_at,
                    updated_at
                FROM client_mappings
                WHERE customer_id = ?
                ORDER BY created_at DESC
            """, (customer_id,)).fetchall()

            return [dict(row) for row in rows]

        finally:
            connection.close()


# Shared application instance.
client_mapping_store = ClientMappingStore()
      
