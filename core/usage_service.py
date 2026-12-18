
import time

from datetime import datetime, timezone

from config import Config

from core.access_tokens import access_token_store
from core.subscription_store import subscription_store
from core.panel_store import panel_store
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

    Security rules:
    - Access token determines the customer.
    - Subscription ownership is verified server-side.
    - Panel ownership is verified server-side.
    - Client identifiers must come from a trusted resolver.
    - No fake traffic data is generated.

    client_resolver must be a trusted server-side function:

        client_resolver(subscription, customer_id)

    It must return:

        {
            "panel_id": "...",
            "client_identifier": "..."
        }

    Never build this mapping from untrusted request parameters.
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

        self.client_resolver = client_resolver
        self.client_factory = client_factory or XUIClient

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
            "client_identifier": client_identifier.strip()
        }

    def _resolve_customer_resource(self, token):
        """
        Resolve bearer token and verify subscription ownership.
        """

        token_data = self.access_tokens.resolve_token(token)

        if token_data is None:
            raise UsageAccessDenied(
                "Invalid, expired or revoked access link"
            )

        customer_id = token_data["customer_id"]
        subscription_id = token_data["resource_id"]

        subscription = self.subscriptions.get_subscription(
            subscription_id,
            customer_id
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
        customer_id
    ):
        """
        Obtain panel and client identifiers from trusted storage.

        This mapping must be implemented by the application
        after subscription-to-client ownership is stored.
        """

        if not callable(self.client_resolver):
            raise UsageServiceError(
                "Server-side subscription client mapping "
                "is not configured"
            )

        try:
            mapping = self.client_resolver(
                subscription,
                customer_id
            )
        except UsageServiceError:
            raise
        except Exception as exc:
            raise UsageServiceError(
                "Unable to resolve subscription client"
            ) from exc

        return self._validate_mapping(mapping)

    def _get_panel(self, panel_id, customer_id):
        panel = self.panels.get_panel(
            panel_id,
            customer_id
        )

        if panel is None:
            raise UsageAccessDenied(
                "Panel does not belong to this customer"
            )

        return panel

    def _fetch_traffic(
        self,
        panel,
        client_identifier
    ):
        """
        Connect using a registered adapter and fetch real counters.
        """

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
            adapter = detection["adapter"]

            # XUIClient performs its own version detection
            # and authenticates using the selected adapter.
            client.login(adapter)

            if not client.authenticated:
                raise UsageConnectionError(
                    "Panel authentication failed"
                )

            traffic = adapter.get_client_traffic(
                client,
                client_identifier
            )

            traffic = adapter.validate_traffic(traffic)

            return {
                "upload": traffic["upload"],
                "download": traffic["download"],
                "panel_version": str(detection["version"]),
                "adapter": adapter.name,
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
        """
        Get current usage for a valid direct-access token.

        All ownership decisions are made server-side.
        """

        token_data, subscription = (
            self._resolve_customer_resource(token)
        )

        customer_id = token_data["customer_id"]

        mapping = self._resolve_panel_and_client(
            subscription,
            customer_id
        )

        panel = self._get_panel(
            mapping["panel_id"],
            customer_id
        )

        traffic = self._fetch_traffic(
            panel,
            mapping["client_identifier"]
        )

        now = self._now()
        timestamp = now.timestamp()

        monitor_key = (
            f"{customer_id}:"
            f"{mapping['panel_id']}:"
            f"{mapping['client_identifier']}"
        )

        # Calculate speeds from real counter differences.
        self.monitor.update(
            monitor_key,
            upload_bytes=traffic["upload"],
            download_bytes=traffic["download"],
            timestamp=timestamp
        )

        # Persist the latest verified counters and speeds.
        live_data = self.monitor.get_latest(monitor_key)

        if not isinstance(live_data, dict):
            raise UsageServiceError(
                "Unable to calculate live traffic speeds"
            )

        upload_speed = float(
            live_data.get("upload_speed", 0)
        )

        download_speed = float(
            live_data.get("download_speed", 0)
        )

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
        hours=24
    ):
        """
        Retrieve history for the resource associated with the token.
        """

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
            customer_id
        )

        # Verify that the panel belongs to this customer.
        self._get_panel(
            mapping["panel_id"],
            customer_id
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


# Shared service instance.
# The trusted client resolver will be connected later.
usage_service = UsageService()
from core.client_mapping import client_mapping_store

usage_service = UsageService(
    client_resolver=client_mapping_store.resolve_client
)
      
