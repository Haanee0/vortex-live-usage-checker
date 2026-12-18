
from abc import ABC, abstractmethod
from threading import RLock


class XUIAdapterError(Exception):
    """Base exception for VORTEX adapter errors."""


class UnsupportedXUIVersion(XUIAdapterError):
    """Raised when no verified adapter supports the panel."""


class XUIAdapterDetectionError(XUIAdapterError):
    """Raised when adapter detection cannot complete."""


class XUIAdapter(ABC):
    """
    Base interface for verified 3X-UI API adapters.

    Every concrete adapter must implement its own tested API
    detection, authentication and traffic-counter methods.

    Do not assume API endpoints are identical across versions.
    """

    name = "base"
    supported_versions = ()

    @abstractmethod
    def detect_version(self, client):
        """
        Detect the actual panel version.

        Return a version string when identified.
        Return None when this adapter cannot identify the panel.
        """
        raise NotImplementedError

    @abstractmethod
    def login(self, client):
        """
        Authenticate with the panel.

        Return True only after successful authentication.
        """
        raise NotImplementedError

    @abstractmethod
    def get_client_traffic(self, client, client_identifier):
        """
        Return verified traffic counters.

        Required format:

        {
            "upload": 12345,
            "download": 67890
        }

        Both values must be non-negative byte counters.
        """
        raise NotImplementedError

    def probe(self, client):
        """
        Check whether this adapter can identify the panel.

        Override this method when a tested adapter requires
        additional capability checks.
        """

        version = self.detect_version(client)

        if not version:
            return None

        return str(version)

    @staticmethod
    def validate_traffic(data):
        """Validate and normalize traffic counters."""

        if not isinstance(data, dict):
            raise XUIAdapterError(
                "Invalid traffic response from panel adapter"
            )

        normalized = {}

        for field in ("upload", "download"):
            value = data.get(field)

            if isinstance(value, bool):
                raise XUIAdapterError(
                    f"Invalid {field} traffic counter"
                )

            try:
                value = int(value)
            except (TypeError, ValueError, OverflowError):
                raise XUIAdapterError(
                    f"Invalid {field} traffic counter"
                )

            if value < 0:
                raise XUIAdapterError(
                    f"Negative {field} traffic counter"
                )

            normalized[field] = value

        return normalized


class XUIAdapterRegistry:
    """
    Thread-safe registry for verified 3X-UI adapters.

    Only explicitly registered adapters can be selected.
    """

    def __init__(self):
        self._adapters = []
        self._lock = RLock()

    def register(self, adapter_class):
        """
        Register a concrete adapter class.

        The class must implement XUIAdapter.
        """

        if not isinstance(adapter_class, type):
            raise TypeError("Adapter must be a class")

        if not issubclass(adapter_class, XUIAdapter):
            raise TypeError(
                "Adapter must inherit from XUIAdapter"
            )

        if adapter_class is XUIAdapter:
            raise TypeError(
                "Base XUIAdapter cannot be registered"
            )

        if not adapter_class.name or adapter_class.name == "base":
            raise ValueError("Adapter must have a valid name")

        with self._lock:
            for existing in self._adapters:
                if existing.name == adapter_class.name:
                    raise ValueError(
                        "Adapter name is already registered"
                    )

            self._adapters.append(adapter_class)

    def unregister(self, adapter_name):
        """Remove a registered adapter by name."""

        with self._lock:
            original_count = len(self._adapters)

            self._adapters = [
                adapter
                for adapter in self._adapters
                if adapter.name != adapter_name
            ]

            return len(self._adapters) < original_count

    def get_registered_adapters(self):
        """Return adapter metadata without credentials."""

        with self._lock:
            return [
                {
                    "name": adapter.name,
                    "supported_versions": list(
                        adapter.supported_versions
                    )
                }
                for adapter in self._adapters
            ]

    def detect(self, client):
        """
        Find the first verified adapter that identifies the panel.

        Detection failures are not silently treated as support.
        """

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
                        "adapter_name": adapter.name
                    }

            except XUIAdapterError as exc:
                errors.append(
                    f"{adapter.name}: {str(exc)}"
                )

            except Exception as exc:
                errors.append(
                    f"{adapter.name}: detection failed "
                    f"({type(exc).__name__})"
                )

        if errors:
            raise XUIAdapterDetectionError(
                "3X-UI adapter detection failed: "
                + "; ".join(errors)
            )

        raise UnsupportedXUIVersion(
            "This 3X-UI version is not supported by "
            "the installed verified adapters"
        )


class XUICompatibilityManager:
    """
    Main compatibility manager used by VORTEX.

    Workflow:
        1. Detect a verified adapter.
        2. Authenticate with that adapter.
        3. Retrieve client traffic counters.
        4. Normalize and validate the counters.
    """

    def __init__(self, registry=None):
        self.registry = registry or adapter_registry

    def connect(self, client):
        """Detect and authenticate the panel."""

        detection = self.registry.detect(client)

        adapter = detection["adapter"]
        version = detection["version"]

        try:
            authenticated = client.login(adapter)

            if authenticated is not True:
                raise XUIAdapterError(
                    "Panel authentication failed"
                )

        except XUIAdapterError:
            raise

        except Exception as exc:
            raise XUIAdapterError(
                "Unable to authenticate with the panel"
            ) from exc

        return {
            "status": "connected",
            "version": version,
            "adapter": adapter.name
        }

    def get_client_traffic(
        self,
        client,
        client_identifier
    ):
        """
        Fetch actual traffic counters from an authenticated panel.

        No synthetic or estimated traffic data is generated.
        """

        if not getattr(client, "authenticated", False):
            raise XUIAdapterError(
                "Panel authentication is required"
            )

        adapter = getattr(client, "adapter", None)

        if not isinstance(adapter, XUIAdapter):
            raise XUIAdapterError(
                "No verified panel adapter is attached"
            )

        if (
            not isinstance(client_identifier, str)
            or not client_identifier.strip()
            or len(client_identifier) > 256
        ):
            raise ValueError("Invalid client identifier")

        try:
            traffic = adapter.get_client_traffic(
                client,
                client_identifier.strip()
            )

            return adapter.validate_traffic(traffic)

        except XUIAdapterError:
            raise

        except Exception as exc:
            raise XUIAdapterError(
                "Unable to retrieve verified traffic counters"
            ) from exc


# Shared adapter registry and compatibility manager.
adapter_registry = XUIAdapterRegistry()

xui_compatibility = XUICompatibilityManager(
    adapter_registry
              )
      
