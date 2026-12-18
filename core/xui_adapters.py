
from abc import ABC, abstractmethod
from threading import RLock
from urllib.parse import quote
import json


class XUIAdapterError(Exception):
    """Base exception for VORTEX adapter errors."""


class UnsupportedXUIVersion(XUIAdapterError):
    """Raised when no verified adapter supports the panel."""


class XUIAdapterDetectionError(XUIAdapterError):
    """Raised when adapter detection cannot complete."""


class XUIAdapter(ABC):
    name = "base"
    supported_versions = ()

    @abstractmethod
    def detect_version(self, client):
        raise NotImplementedError

    @abstractmethod
    def login(self, client):
        raise NotImplementedError

    @abstractmethod
    def get_client_traffic(self, client, client_identifier):
        raise NotImplementedError

    def probe(self, client):
        version = self.detect_version(client)

        if not version:
            return None

        return str(version)

    @staticmethod
    def validate_traffic(data):
        if not isinstance(data, dict):
            raise XUIAdapterError(
                "Invalid traffic response"
            )

        normalized = {}

        for field in ("upload", "download"):
            value = data.get(field)

            if isinstance(value, bool):
                raise XUIAdapterError(
                    f"Invalid {field} counter"
                )

            try:
                value = int(value)
            except (TypeError, ValueError, OverflowError):
                raise XUIAdapterError(
                    f"Invalid {field} counter"
                )

            if value < 0:
                raise XUIAdapterError(
                    f"Negative {field} counter"
                )

            normalized[field] = value

        return normalized


class MHSanaei3XUIAdapter(XUIAdapter):
    """
    MHSanaei 3X-UI API compatibility adapter.

    Detects the documented API endpoint family.
    It does not claim to identify the exact release version.
    """

    name = "mhsanaei-3x-ui-api"
    supported_versions = (
        "legacy-api-compatible",
        "modern-api-compatible",
    )

    def detect_version(self, client):
        result = client.request(
            "GET",
            "panel/api/inbounds/list",
        )

        status = result["status_code"]

        if status not in (200, 401, 403):
            return None

        if status == 200:
            try:
                payload = json.loads(
                    result["body"].decode("utf-8")
                )
            except (ValueError, UnicodeDecodeError):
                return None

            if not isinstance(payload, dict):
                return None

            # Require a recognizable 3X-UI API envelope.
            if not (
                "success" in payload
                or "obj" in payload
            ):
                return None

        # Exact panel version is not reliably exposed
        # by this endpoint. Report compatibility family.
        return "3x-ui-api-compatible"

    def login(self, client):
        result = client.request(
            "POST",
            "login",
            json={
                "username": client.username,
                "password": client.password,
            },
        )

        if result["status_code"] != 200:
            raise XUIAdapterError(
                "3X-UI login request failed"
            )

        try:
            payload = json.loads(
                result["body"].decode("utf-8")
            )
        except (ValueError, UnicodeDecodeError):
            raise XUIAdapterError(
                "Invalid 3X-UI login response"
            )

        if not isinstance(payload, dict):
            raise XUIAdapterError(
                "Invalid 3X-UI login response"
            )

        if payload.get("success") is not True:
            raise XUIAdapterError(
                "3X-UI authentication failed"
            )

        return True

    @staticmethod
    def _extract_traffic(payload):
        if not isinstance(payload, dict):
            raise XUIAdapterError(
                "Invalid traffic response"
            )

        if payload.get("success") is False:
            raise XUIAdapterError(
                "3X-UI rejected traffic request"
            )

        obj = payload.get("obj", payload)

        if isinstance(obj, list):
            if len(obj) != 1:
                raise XUIAdapterError(
                    "Unexpected traffic result count"
                )
            obj = obj[0]

        if not isinstance(obj, dict):
            raise XUIAdapterError(
                "Traffic data not found"
            )

        upload = obj.get("up", obj.get("upload"))
        download = obj.get("down", obj.get("download"))

        return {
            "upload": upload,
            "download": download,
        }

    def get_client_traffic(
        self,
        client,
        client_identifier,
    ):
        if (
            not isinstance(client_identifier, str)
            or not client_identifier.strip()
            or len(client_identifier) > 256
        ):
            raise ValueError(
                "Invalid client identifier"
            )

        identifier = quote(
            client_identifier.strip(),
            safe="",
        )

        # Newer documented traffic endpoint.
        endpoints = [
            f"panel/api/clients/traffic/{identifier}",

            # Legacy 3X-UI traffic endpoint.
            f"panel/api/inbounds/getClientTraffics/{identifier}",
        ]

        last_error = None

        for endpoint in endpoints:
            result = client.request(
                "GET",
                endpoint,
            )

            status = result["status_code"]

            if status in (404, 405):
                continue

            if status != 200:
                last_error = XUIAdapterError(
                    f"Traffic endpoint returned HTTP {status}"
                )
                continue

            try:
                payload = json.loads(
                    result["body"].decode("utf-8")
                )

                traffic = self._extract_traffic(
                    payload
                )

                return self.validate_traffic(
                    traffic
                )

            except (
                ValueError,
                UnicodeDecodeError,
                XUIAdapterError,
            ) as exc:
                last_error = exc

        raise XUIAdapterError(
            "No supported 3X-UI traffic endpoint returned valid counters"
        ) from last_error


class XUIAdapterRegistry:
    def __init__(self):
        self._adapters = []
        self._lock = RLock()

    def register(self, adapter_class):
        if not isinstance(adapter_class, type):
            raise TypeError("Adapter must be a class")

        if not issubclass(adapter_class, XUIAdapter):
            raise TypeError(
                "Adapter must inherit from XUIAdapter"
            )

        if adapter_class is XUIAdapter:
            raise TypeError(
                "Base adapter cannot be registered"
            )

        if not adapter_class.name or adapter_class.name == "base":
            raise ValueError(
                "Adapter must have a valid name"
            )

        with self._lock:
            for existing in self._adapters:
                if existing.name == adapter_class.name:
                    raise ValueError(
                        "Adapter name already registered"
                    )

            self._adapters.append(adapter_class)

    def unregister(self, adapter_name):
        with self._lock:
            original_count = len(self._adapters)

            self._adapters = [
                adapter
                for adapter in self._adapters
                if adapter.name != adapter_name
            ]

            return len(self._adapters) < original_count

    def get_registered_adapters(self):
        with self._lock:
            return [
                {
                    "name": adapter.name,
                    "supported_versions": list(
                        adapter.supported_versions
                    ),
                }
                for adapter in self._adapters
            ]

    def detect(self, client):
        with self._lock:
            adapter_classes = list(self._adapters)

        if not adapter_classes:
            raise UnsupportedXUIVersion(
                "No verified 3X-UI adapters are installed"
            )

        errors = []

        for adapter_class in adapter_classes:
            adapter = adapter_class()

            try:
                version = adapter.probe(client)

                if version:
                    return {
                        "adapter": adapter,
                        "version": str(version),
                        "adapter_name": adapter.name,
                    }

            except XUIAdapterError as exc:
                errors.append(
                    f"{adapter.name}: {str(exc)}"
                )

            except Exception as exc:
                errors.append(
                    f"{adapter.name}: {type(exc).__name__}"
                )

        if errors:
            raise XUIAdapterDetectionError(
                "3X-UI adapter detection failed: "
                + "; ".join(errors)
            )

        raise UnsupportedXUIVersion(
            "No compatible 3X-UI API was detected"
        )


class XUICompatibilityManager:
    def __init__(self, registry=None):
        self.registry = registry or adapter_registry

    def connect(self, client):
        detection = self.registry.detect(client)

        adapter = detection["adapter"]
        version = detection["version"]

        authenticated = client.login(adapter)

        if authenticated is not True:
            raise XUIAdapterError(
                "Panel authentication failed"
            )

        return {
            "status": "connected",
            "version": version,
            "adapter": adapter.name,
        }

    def get_client_traffic(
        self,
        client,
        client_identifier,
    ):
        if not getattr(client, "authenticated", False):
            raise XUIAdapterError(
                "Panel authentication required"
            )

        adapter = getattr(client, "adapter", None)

        if not isinstance(adapter, XUIAdapter):
            raise XUIAdapterError(
                "No verified adapter attached"
            )

        traffic = adapter.get_client_traffic(
            client,
            client_identifier,
        )

        return adapter.validate_traffic(traffic)


# Shared VORTEX adapter registry.
adapter_registry = XUIAdapterRegistry()

# Register the first MHSanaei 3X-UI compatibility adapter.
adapter_registry.register(MHSanaei3XUIAdapter)

xui_compatibility = XUICompatibilityManager(
    adapter_registry
        )
