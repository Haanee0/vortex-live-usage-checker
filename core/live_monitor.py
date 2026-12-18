
import threading
import time
from collections import defaultdict


class LiveMonitor:
    """
    VORTEX VPN live traffic monitor.

    Calculates upload/download speeds from traffic counter
    differences between polling intervals.

    Counters must be supplied by a verified 3X-UI adapter.
    """

    def __init__(self, history_limit=28800):
        self.history_limit = max(10, int(history_limit))

        self._lock = threading.RLock()

        self._previous = {}
        self._latest = {}
        self._history = defaultdict(list)

    @staticmethod
    def _validate_counter(value, name):
        if isinstance(value, bool):
            raise ValueError(f"Invalid {name} counter")

        try:
            value = int(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"Invalid {name} counter")

        if value < 0:
            raise ValueError(f"{name} counter cannot be negative")

        return value

    @staticmethod
    def _calculate_speed(previous, current, elapsed):
        if elapsed <= 0:
            return 0.0

        difference = current - previous

        # Counter reset or client recreation.
        if difference < 0:
            return 0.0

        return difference / elapsed

    @staticmethod
    def _format_speed(bytes_per_second):
        return {
            "bytes_per_second": round(bytes_per_second, 2),
            "kbps": round(bytes_per_second / 1024, 2),
            "mbps": round(
                bytes_per_second * 8 / 1_000_000, 3
            ),
        }

    def update(
        self,
        client_id,
        upload_bytes,
        download_bytes,
        timestamp=None,
    ):
        """
        Update one client's traffic counters.

        Args:
            client_id: Stable unique client identifier.
            upload_bytes: Cumulative uploaded bytes.
            download_bytes: Cumulative downloaded bytes.
            timestamp: Optional Unix timestamp.

        Returns:
            Current usage and calculated transfer speeds.
        """

        if not isinstance(client_id, str) or not client_id.strip():
            raise ValueError("Valid client ID is required")

        client_id = client_id.strip()

        upload_bytes = self._validate_counter(
            upload_bytes, "Upload"
        )

        download_bytes = self._validate_counter(
            download_bytes, "Download"
        )

        now = float(timestamp if timestamp is not None else time.time())

        if now <= 0:
            raise ValueError("Invalid timestamp")

        with self._lock:
            previous = self._previous.get(client_id)

            upload_speed = 0.0
            download_speed = 0.0

            if previous:
                elapsed = now - previous["timestamp"]

                if elapsed > 0:
                    upload_speed = self._calculate_speed(
                        previous["upload"],
                        upload_bytes,
                        elapsed,
                    )

                    download_speed = self._calculate_speed(
                        previous["download"],
                        download_bytes,
                        elapsed,
                    )

            self._previous[client_id] = {
                "upload": upload_bytes,
                "download": download_bytes,
                "timestamp": now,
            }

            result = {
                "client_id": client_id,
                "timestamp": now,
                "upload_bytes": upload_bytes,
                "download_bytes": download_bytes,
                "total_upload": upload_bytes,
                "total_download": download_bytes,
                "upload_speed": self._format_speed(
                    upload_speed
                ),
                "download_speed": self._format_speed(
                    download_speed
                ),
            }

            self._latest[client_id] = result

            history = self._history[client_id]

            history.append({
                "timestamp": now,
                "upload_bytes": upload_bytes,
                "download_bytes": download_bytes,
                "upload_speed": round(upload_speed, 2),
                "download_speed": round(download_speed, 2),
            })

            if len(history) > self.history_limit:
                del history[:-self.history_limit]

            return dict(result)

    def get_latest(self, client_id):
        """Get the latest usage information for one client."""

        with self._lock:
            result = self._latest.get(client_id)

            if result is None:
                return None

            return dict(result)

    def get_history(self, client_id, limit=100):
        """Return recent traffic history for one client."""

        limit = max(1, min(int(limit), self.history_limit))

        with self._lock:
            history = self._history.get(client_id, [])

            return [
                dict(item)
                for item in history[-limit:]
            ]

    def remove_client(self, client_id):
        """Remove cached information for a client."""

        with self._lock:
            self._previous.pop(client_id, None)
            self._latest.pop(client_id, None)
            self._history.pop(client_id, None)

    def clear(self):
        """Clear all in-memory monitoring data."""

        with self._lock:
            self._previous.clear()
            self._latest.clear()
            self._history.clear()

    def get_summary(self, client_id):
        """Get a simplified dashboard summary."""

        with self._lock:
            result = self._latest.get(client_id)

            if result is None:
                return {
                    "available": False,
                    "message": "No traffic data available yet",
                }

            return {
                "available": True,
                "client_id": client_id,
                "upload_speed": result["upload_speed"],
                "download_speed": result["download_speed"],
                "total_upload": result["total_upload"],
                "total_download": result["total_download"],
                "last_updated": result["timestamp"],
            }


# Shared monitor instance for application integration.
live_monitor = LiveMonitor()
  
