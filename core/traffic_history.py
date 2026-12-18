
import os
import sqlite3
import threading
import time
from contextlib import contextmanager


class TrafficHistory:
    """
    VORTEX VPN traffic history storage.

    Stores customer-isolated traffic records in SQLite.
    """

    def __init__(self, database_path=None):
        self.database_path = database_path or os.getenv(
            "DATABASE_PATH",
            "database/vortex_usage.db"
        )

        self.lock = threading.RLock()

        directory = os.path.dirname(self.database_path)

        if directory:
            os.makedirs(directory, exist_ok=True)

        self.initialize()

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(
            self.database_path,
            timeout=15
        )

        connection.row_factory = sqlite3.Row

        try:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("PRAGMA busy_timeout = 15000")
            yield connection
            connection.commit()

        except Exception:
            connection.rollback()
            raise

        finally:
            connection.close()

    @staticmethod
    def _validate_identifier(value, field_name):
        if not isinstance(value, str):
            raise ValueError(f"Invalid {field_name}")

        value = value.strip()

        if not value or len(value) > 128:
            raise ValueError(f"Invalid {field_name}")

        return value

    @staticmethod
    def _validate_counter(value, field_name):
        if isinstance(value, bool):
            raise ValueError(f"Invalid {field_name}")

        try:
            value = int(value)
        except (ValueError, TypeError, OverflowError):
            raise ValueError(f"Invalid {field_name}")

        if value < 0:
            raise ValueError(f"{field_name} cannot be negative")

        return value

    def initialize(self):
        """Create the traffic history table and indexes."""

        with self.lock:
            with self._connection() as connection:

                connection.execute("""
                    CREATE TABLE IF NOT EXISTS traffic_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,

                        customer_id TEXT NOT NULL,
                        panel_id TEXT NOT NULL,
                        client_id TEXT NOT NULL,

                        timestamp REAL NOT NULL,

                        upload_bytes INTEGER NOT NULL DEFAULT 0,
                        download_bytes INTEGER NOT NULL DEFAULT 0,

                        upload_speed REAL NOT NULL DEFAULT 0,
                        download_speed REAL NOT NULL DEFAULT 0
                    )
                """)

                connection.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_traffic_customer_time
                    ON traffic_history (
                        customer_id,
                        timestamp
                    )
                """)

                connection.execute("""
                    CREATE INDEX IF NOT EXISTS
                    idx_traffic_client_time
                    ON traffic_history (
                        customer_id,
                        panel_id,
                        client_id,
                        timestamp
                    )
                """)

    def add_record(
        self,
        customer_id,
        panel_id,
        client_id,
        upload_bytes,
        download_bytes,
        upload_speed=0,
        download_speed=0,
        timestamp=None,
    ):
        """Save one traffic history record."""

        customer_id = self._validate_identifier(
            customer_id, "customer ID"
        )

        panel_id = self._validate_identifier(
            panel_id, "panel ID"
        )

        client_id = self._validate_identifier(
            client_id, "client ID"
        )

        upload_bytes = self._validate_counter(
            upload_bytes, "upload bytes"
        )

        download_bytes = self._validate_counter(
            download_bytes, "download bytes"
        )

        upload_speed = max(0.0, float(upload_speed))
        download_speed = max(0.0, float(download_speed))

        timestamp = (
            float(timestamp)
            if timestamp is not None
            else time.time()
        )

        if timestamp <= 0:
            raise ValueError("Invalid timestamp")

        with self.lock:
            with self._connection() as connection:

                cursor = connection.execute("""
                    INSERT INTO traffic_history (
                        customer_id,
                        panel_id,
                        client_id,
                        timestamp,
                        upload_bytes,
                        download_bytes,
                        upload_speed,
                        download_speed
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    customer_id,
                    panel_id,
                    client_id,
                    timestamp,
                    upload_bytes,
                    download_bytes,
                    upload_speed,
                    download_speed,
                ))

                return cursor.lastrowid

    def get_history(
        self,
        customer_id,
        panel_id,
        client_id,
        hours=24,
        limit=1000,
    ):
        """Get history for a specific customer, panel and client."""

        customer_id = self._validate_identifier(
            customer_id, "customer ID"
        )

        panel_id = self._validate_identifier(
            panel_id, "panel ID"
        )

        client_id = self._validate_identifier(
            client_id, "client ID"
        )

        hours = max(1, min(int(hours), 720))
        limit = max(1, min(int(limit), 10000))

        since = time.time() - (hours * 3600)

        with self.lock:
            with self._connection() as connection:

                rows = connection.execute("""
                    SELECT
                        timestamp,
                        upload_bytes,
                        download_bytes,
                        upload_speed,
                        download_speed

                    FROM traffic_history

                    WHERE customer_id = ?
                      AND panel_id = ?
                      AND client_id = ?
                      AND timestamp >= ?

                    ORDER BY timestamp ASC

                    LIMIT ?
                """, (
                    customer_id,
                    panel_id,
                    client_id,
                    since,
                    limit,
                )).fetchall()

                return [dict(row) for row in rows]

    def get_latest(
        self,
        customer_id,
        panel_id,
        client_id,
    ):
        """Get the most recent record for one customer client."""

        customer_id = self._validate_identifier(
            customer_id, "customer ID"
        )

        panel_id = self._validate_identifier(
            panel_id, "panel ID"
        )

        client_id = self._validate_identifier(
            client_id, "client ID"
        )

        with self.lock:
            with self._connection() as connection:

                row = connection.execute("""
                    SELECT *
                    FROM traffic_history

                    WHERE customer_id = ?
                      AND panel_id = ?
                      AND client_id = ?

                    ORDER BY timestamp DESC, id DESC
                    LIMIT 1
                """, (
                    customer_id,
                    panel_id,
                    client_id,
                )).fetchone()

                return dict(row) if row else None

    def delete_old_records(self, days=7):
        """Delete records older than the specified retention period."""

        days = max(1, min(int(days), 3650))

        cutoff = time.time() - (days * 86400)

        with self.lock:
            with self._connection() as connection:

                cursor = connection.execute("""
                    DELETE FROM traffic_history
                    WHERE timestamp < ?
                """, (cutoff,))

                return cursor.rowcount

    def delete_client_history(
        self,
        customer_id,
        panel_id,
        client_id,
    ):
        """Delete history belonging to one specific client."""

        customer_id = self._validate_identifier(
            customer_id, "customer ID"
        )

        panel_id = self._validate_identifier(
            panel_id, "panel ID"
        )

        client_id = self._validate_identifier(
            client_id, "client ID"
        )

        with self.lock:
            with self._connection() as connection:

                cursor = connection.execute("""
                    DELETE FROM traffic_history

                    WHERE customer_id = ?
                      AND panel_id = ?
                      AND client_id = ?
                """, (
                    customer_id,
                    panel_id,
                    client_id,
                ))

                return cursor.rowcount


# Shared history storage instance.
traffic_history = TrafficHistory()
              
