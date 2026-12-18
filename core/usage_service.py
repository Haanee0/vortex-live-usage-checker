
from datetime import datetime, timezone

from config import Config

from core.access_tokens import access_token_store
from core.subscription_store import subscription_store
from core.panel_store import panel_store
from core.client_mapping import client_mapping_store

from core.xui_api import XUIClient
from core.xui_adapters import (
    adapter_registry,
    XUIAdapterError,
    UnsupportedXUIVersion,
    XUIAdapterDetectionError,
)

from core.live_monitor import live_monitor
from core.traffic_history import traffic_history


class UsageServiceError(Exception):
    """Base exception for VORTEX usage service errors."""


class UsageAccessDenied(UsageServiceError):
    """Raised when access to a usage resource is denied."""


class UsageConnectionError(UsageServiceError):
    """Raised when the panel cannot provide usage data."""


class UsageService:
    """
    VORTEX passwordless live usage service.

    Security:
    - Access token determines customer identity.
    - Subscription ownership is verified.
    - Panel ownership is verified.
    - Client mapping comes from trusted server storage.
    - Only real panel traffic counters are used.
    """

    def __init__(
        self,
        access_tokens=None,
        subscriptions=None,
        panels=None,
        registry=None,
        monitor=None,
        history=None,
        client_resolver=None,
        client_factory=None,
    ):
        self.access_tokens = (
            access_tokens or access_token_store
        )

        self.subscriptions = (
            subscriptions or subscription_store
        )

        self.panels = panels or panel_store

        self.registry = (
            registry or adapter_registry
        )

        self.monitor = monitor or live_monitor
        self.history = history or traffic_history

        self.client_resolver = (
            client_resolver
            or client_mapping_store.resolve_client
        )

        self.client_factory = (
            client_factory or XUIClient
        )

    @staticmethod
    def _now():
        return datetime.now(timezone.utc)

    @staticmethod
    def _validate_mapping(mapping):
        if not isinstance(mapping, dict):
            raise UsageServiceError(
                "Invalid server-side client mapping"
            )

        panel_id = mapping.get("panel_id")
        client_identifier = mapping.get(
            "client_identifier"
        )

        if (
            not isinstance(panel_id, str)
            or not panel_id.strip()
            or len(panel_id) > 128
        ):
            raise UsageServiceError(
                "Invalid panel mapping"
            )

        if (
            not isinstance(client_identifier, str)
            or not client_identifier.strip()
            or len(client_identifier) > 256
        ):
            raise UsageServiceError(
                "Invalid client mapping"
            )

        return {
            "panel_id": panel_id.strip(),
            "client_identifier": client_identifier.strip(),
        }

    def _resolve_customer_resource(self, token):
        """Validate token and verify its subscription ownership."""

        if not isinstance(token, str) or not token:
            raise UsageAccessDenied(
                "Invalid or unavailable access link"
            )

        token_data = self.access_tokens.resolve_token(
            token
        )

        if token_data is None:
            raise UsageAccessDenied(
                "Invalid, expired or revoked access link"
            )

        customer_id = token_data["customer_id"]
        subscription_id = token_data["resource_id"]

        subscription = self.subscriptions.get_subscription(
            subscription_id,
            customer_id,
        )

        if subscription is None:
            raise UsageAccessDenied(
                "Subscription does not belong to this access link"
            )

        if subscription.get("token_id") != token_data["id"]:
            raise UsageAccessDenied(
                "Subscription and access token do not match"
            )

        if subscription.get("status") != "active":
            raise UsageAccessDenied(
                "Subscription is not active"
            )

        return token_data, subscription

    def _resolve_panel_and_client(
        self,
        subscription,
        customer_id,
    ):
        """Resolve the trusted panel/client mapping."""

        if not callable(self.client_resolver):
            raise UsageServiceError(
                "Subscription client mapping is not configured"
            )

        try:
            mapping = self.client_resolver(
                subscription,
                customer_id,
            )

        except Exception as exc:
            raise UsageServiceError(
                "Unable to resolve subscription client"
            ) from exc

        return self._validate_mapping(mapping)

    def _get_panel(self, panel_id, customer_id):
        """Retrieve a panel only if it belongs to this customer."""

        panel = self.panels.get_panel(
            panel_id,
            customer_id,
        )

        if panel is None:
            raise UsageAccessDenied(
                "Panel does not belong to this customer"
            )

        return panel

    def _fetch_traffic(
        self,
        panel,
        client_identifier,
    ):
        """Fetch verified cumulative counters from 3X-UI."""

        client = None

        try:
            client = self.client_factory(
                base_url=panel["base_url"],
                username=panel["username"],
                password=panel["password"],
                timeout=Config.REQUEST_TIMEOUT,
                allowed_hosts=[panel["hostname"]],
            )

            detection = self.registry.detect(client)

            if not isinstance(detection, dict):
                raise UsageConnectionError(
                    "Invalid 3X-UI adapter detection result"
                )

            adapter = detection.get("adapter")

            if adapter is None:
                raise UsageConnectionError(
                    "No compatible 3X-UI adapter found"
                )

            # Authenticate using the detected adapter.
            client.login(adapter)

            if not client.authenticated:
                raise UsageConnectionError(
                    "Panel authentication failed"
                )

            traffic = adapter.get_client_traffic(
                client,
                client_identifier,
            )

            traffic = adapter.validate_traffic(
                traffic
            )

            if not isinstance(traffic, dict):
                raise UsageConnectionError(
                    "Invalid traffic counter response"
                )

            return {
                "upload": traffic["upload"],
                "download": traffic["download"],
                "panel_version": str(
                    client.version or detection.get("version", "unknown")
                ),
                "adapter": getattr(
                    adapter,
                    "name",
                    adapter.__class__.__name__,
                ),
            }

        except (
            UnsupportedXUIVersion,
            XUIAdapterDetectionError,
        ) as exc:
            raise UsageConnectionError(
                "This 3X-UI version has no verified adapter"
            ) from exc

        except XUIAdapterError as exc:
            raise UsageConnectionError(
                "Unable to retrieve verified panel traffic"
            ) from exc

        except UsageServiceError:
            raise

        except Exception as exc:
            raise UsageConnectionError(
                "Unable to connect to the 3X-UI panel"
            ) from exc

        finally:
            if client is not None:
                client.close()

    def get_live_usage(self, token):
        """Return live usage for a valid direct-access token."""

        token_data, subscription = (
            self._resolve_customer_resource(token)
        )

        customer_id = token_data["customer_id"]

        mapping = self._resolve_panel_and_client(
            subscription,
            customer_id,
        )

        panel = self._get_panel(
            mapping["panel_id"],
            customer_id,
        )

        traffic = self._fetch_traffic(
            panel,
            mapping["client_identifier"],
        )

        now = self._now()
        timestamp = now.timestamp()

        monitor_key = (
            f"{customer_id}:"
            f"{mapping['panel_id']}:"
            f"{mapping['client_identifier']}"
        )

        # Calculate speed using real cumulative counter differences.
        self.monitor.update(
            monitor_key,
            upload_bytes=traffic["upload"],
            download_bytes=traffic["download"],
            timestamp=timestamp,
        )

        live_data = self.monitor.get_latest(
            monitor_key
        )

        if not isinstance(live_data, dict):
            raise UsageServiceError(
                "Unable to calculate live traffic speeds"
            )

        # LiveMonitor returns speed details as dictionaries.
        upload_speed_data = live_data.get(
            "upload_speed",
            {},
        )

        download_speed_data = live_data.get(
            "download_speed",
            {},
        )

        upload_speed = float(
            upload_speed_data.get(
                "bytes_per_second",
                0,
            )
        )

        download_speed = float(
            download_speed_data.get(
                "bytes_per_second",
                0,
            )
        )

        # Save verified traffic history.
        self.history.add_record(
            customer_id=customer_id,
            panel_id=mapping["panel_id"],
            client_id=mapping["client_identifier"],
            timestamp=timestamp,
            upload_bytes=traffic["upload"],
            download_bytes=traffic["download"],
            upload_speed=upload_speed,
            download_speed=download_speed,
        )

        total_used = (
            traffic["upload"] + traffic["download"]
        )

        return {
            "status": "success",
            "timestamp": now.isoformat(),

            "usage": {
                "upload_bytes": traffic["upload"],
                "download_bytes": traffic["download"],
                "total_used_bytes": total_used,
            },

            "speed": {
                "upload_bytes_per_second": upload_speed,
                "download_bytes_per_second": download_speed,
                "upload_mbps": round(
                    upload_speed * 8 / 1_000_000,
                    3,
                ),
                "download_mbps": round(
                    download_speed * 8 / 1_000_000,
                    3,
                ),
            },

            "panel": {
                "version": traffic["panel_version"],
                "adapter": traffic["adapter"],
                "status": "connected",
            },
        }

    def get_usage_history(
        self,
        token,
        hours=24,
    ):
        """Return customer-isolated traffic history."""

        if (
            isinstance(hours, bool)
            or not isinstance(hours, int)
            or not 1 <= hours <= 168
        ):
            raise ValueError(
                "History period must be between 1 and 168 hours"
            )

        token_data, subscription = (
            self._resolve_customer_resource(token)
        )

        customer_id = token_data["customer_id"]

        mapping = self._resolve_panel_and_client(
            subscription,
            customer_id,
        )

        # Verify panel ownership before reading history.
        self._get_panel(
            mapping["panel_id"],
            customer_id,
        )

        records = self.history.get_history(
            customer_id=customer_id,
            panel_id=mapping["panel_id"],
            client_id=mapping["client_identifier"],
            hours=hours,
        )

        return {
            "status": "success",
            "period_hours": hours,
            "records": records,
        }


# Shared VORTEX usage service.
usage_service = UsageService()
        
