
import unittest

from core.usage_service import (
    UsageService,
    UsageAccessDenied,
    UsageConnectionError,
    UsageServiceError,
)


class FakeAccessTokens:
    def resolve_token(self, token):
        if token == "valid-token":
            return {
                "id": "token-1",
                "customer_id": "customer-1",
                "resource_id": "subscription-1",
            }
        return None


class FakeSubscriptions:
    def get_subscription(self, subscription_id, customer_id):
        if (
            subscription_id == "subscription-1"
            and customer_id == "customer-1"
        ):
            return {
                "id": "subscription-1",
                "token_id": "token-1",
                "status": "active",
            }
        return None


class FakePanels:
    def get_panel(self, panel_id, customer_id):
        if (
            panel_id == "panel-1"
            and customer_id == "customer-1"
        ):
            return {
                "id": "panel-1",
                "base_url": "https://panel.example.com",
                "hostname": "panel.example.com",
                "username": "admin",
                "password": "secret",
            }
        return None


class FakeClient:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.authenticated = False
        self.version = "2.6.0"
        self.closed = False

    def login(self, adapter):
        self.authenticated = True

    def close(self):
        self.closed = True


class FakeAdapter:
    name = "Fake3XUIAdapter"

    def get_client_traffic(self, client, identifier):
        return {
            "upload": 1000,
            "download": 2000,
        }

    def validate_traffic(self, traffic):
        return traffic


class FakeRegistry:
    def detect(self, client):
        return {
            "adapter": FakeAdapter(),
            "version": "2.6.0",
        }


class FakeMonitor:
    def __init__(self):
        self.updated = False
        self.key = None

    def update(
        self,
        key,
        upload_bytes,
        download_bytes,
        timestamp,
    ):
        self.updated = True
        self.key = key

    def get_latest(self, key):
        return {
            "upload_speed": {
                "bytes_per_second": 100,
            },
            "download_speed": {
                "bytes_per_second": 200,
            },
        }


class FakeHistory:
    def __init__(self):
        self.records_added = []
        self.history_requested = False

    def add_record(self, **kwargs):
        self.records_added.append(kwargs)

    def get_history(self, **kwargs):
        self.history_requested = True
        return [{"upload_bytes": 1000}]


class FakeClientResolver:
    def __call__(self, subscription, customer_id):
        return {
            "panel_id": "panel-1",
            "client_identifier": "client-uuid-1",
        }


class UsageServiceTests(unittest.TestCase):

    def setUp(self):
        self.monitor = FakeMonitor()
        self.history = FakeHistory()
        self.created_clients = []

        def client_factory(**kwargs):
            client = FakeClient(**kwargs)
            self.created_clients.append(client)
            return client

        self.service = UsageService(
            access_tokens=FakeAccessTokens(),
            subscriptions=FakeSubscriptions(),
            panels=FakePanels(),
            registry=FakeRegistry(),
            monitor=self.monitor,
            history=self.history,
            client_resolver=FakeClientResolver(),
            client_factory=client_factory,
        )

    def test_valid_token_returns_live_usage(self):
        result = self.service.get_live_usage("valid-token")

        self.assertEqual(result["status"], "success")
        self.assertEqual(
            result["usage"]["upload_bytes"],
            1000,
        )
        self.assertEqual(
            result["usage"]["download_bytes"],
            2000,
        )
        self.assertEqual(
            result["usage"]["total_used_bytes"],
            3000,
        )

    def test_live_usage_returns_speed_data(self):
        result = self.service.get_live_usage("valid-token")

        self.assertEqual(
            result["speed"]["upload_bytes_per_second"],
            100,
        )
        self.assertEqual(
            result["speed"]["download_bytes_per_second"],
            200,
        )
        self.assertEqual(
            result["speed"]["upload_mbps"],
            0.001,
        )
        self.assertEqual(
            result["speed"]["download_mbps"],
            0.002,
        )

    def test_live_usage_updates_monitor_and_history(self):
        self.service.get_live_usage("valid-token")

        self.assertTrue(self.monitor.updated)
        self.assertEqual(len(self.history.records_added), 1)

    def test_invalid_token_is_rejected(self):
        with self.assertRaises(UsageAccessDenied):
            self.service.get_live_usage("invalid-token")

    def test_missing_panel_is_rejected(self):
        self.service.panels = type(
            "MissingPanelStore",
            (),
            {
                "get_panel": lambda self, panel_id, customer_id: None
            },
        )()

        with self.assertRaises(UsageAccessDenied):
            self.service.get_live_usage("valid-token")

    def test_invalid_mapping_is_rejected(self):
        self.service.client_resolver = lambda subscription, customer_id: {
            "panel_id": "",
            "client_identifier": "client-1",
        }

        with self.assertRaises(UsageServiceError):
            self.service.get_live_usage("valid-token")

    def test_client_is_closed_after_success(self):
        self.service.get_live_usage("valid-token")

        self.assertEqual(len(self.created_clients), 1)
        self.assertTrue(self.created_clients[0].closed)

    def test_history_returns_customer_records(self):
        result = self.service.get_usage_history(
            "valid-token",
            hours=24,
        )

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["period_hours"], 24)
        self.assertEqual(len(result["records"]), 1)
        self.assertTrue(self.history.history_requested)

    def test_history_rejects_invalid_period(self):
        for hours in (0, 169, -1, True, "24"):
            with self.subTest(hours=hours):
                with self.assertRaises(ValueError):
                    self.service.get_usage_history(
                        "valid-token",
                        hours=hours,
                    )

    def test_inactive_subscription_is_rejected(self):
        self.service.subscriptions = type(
            "InactiveSubscriptionStore",
            (),
            {
                "get_subscription": lambda self, subscription_id, customer_id: {
                    "id": "subscription-1",
                    "token_id": "token-1",
                    "status": "expired",
                }
            },
        )()

        with self.assertRaises(UsageAccessDenied):
            self.service.get_live_usage("valid-token")


if __name__ == "__main__":
    unittest.main()
  
