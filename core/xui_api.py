
import ipaddress
import socket
from urllib.parse import urlsplit

import requests

from core.security import validate_panel_url


class XUIError(Exception):
    """Base exception for VORTEX 3X-UI errors."""


class XUISecurityError(XUIError):
    """Raised when a panel connection fails security checks."""


class XUIConnectionError(XUIError):
    """Raised when the panel cannot be reached."""


class XUIClient:
    """
    Secure HTTP transport foundation for 3X-UI panels.

    API endpoints must be implemented by tested version-specific
    adapters. This class does not assume one universal API format.
    """

    USER_AGENT = "VORTEX-Live-Usage-Checker/1.0"

    def __init__(
        self,
        base_url,
        username,
        password,
        timeout=15,
        allowed_hosts=None,
    ):
        if not username or not password:
            raise ValueError("Panel username and password are required")

        self.username = username
        self.password = password
        self.timeout = max(3, min(int(timeout), 30))

        self.panel = validate_panel_url(
            base_url,
            allowed_hosts=allowed_hosts,
        )

        self.base_url = self.panel["url"]
        self.hostname = self.panel["hostname"]
        self.port = self.panel["port"]
        self.original_ips = set(self.panel["resolved_ips"])

        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": self.USER_AGENT,
            "Accept": "application/json",
        })

        self.version = None
        self.adapter = None
        self.authenticated = False

    def _check_dns(self):
        """Check DNS again to reduce DNS rebinding risk."""

        try:
            results = socket.getaddrinfo(
                self.hostname,
                self.port,
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as exc:
            raise XUISecurityError(
                "Panel hostname could not be resolved"
            ) from exc

        current_ips = set()

        for result in results:
            ip = ipaddress.ip_address(result[4][0])

            if not ip.is_global:
                raise XUISecurityError(
                    "Panel resolved to a private or reserved IP"
                )

            current_ips.add(str(ip))

        if not current_ips:
            raise XUISecurityError("No public panel IP found")

        if current_ips != self.original_ips:
            raise XUISecurityError(
                "Panel DNS changed. Re-register and verify the panel."
            )

    def request(
        self,
        method,
        path,
        *,
        params=None,
        data=None,
        json=None,
        headers=None,
    ):
        """
        Send a request only to the registered panel origin.

        Redirects are disabled and TLS verification stays enabled.
        """

        if not isinstance(path, str) or not path.strip():
            raise ValueError("API path is required")

        if path.startswith("//") or "://" in path:
            raise XUISecurityError("External request URLs are blocked")

        if path.startswith("/"):
            path = path[1:]

        if any(part in (".", "..") for part in path.split("/")):
            raise XUISecurityError("Invalid API path")

        url = f"{self.base_url}/{path}"

        parsed = urlsplit(url)

        if (
            parsed.scheme != "https"
            or parsed.hostname != self.hostname
            or parsed.port != self.port
        ):
            raise XUISecurityError("Request origin mismatch")

        self._check_dns()

        try:
            response = self.session.request(
                method=method.upper(),
                url=url,
                params=params,
                data=data,
                json=json,
                headers=headers,
                timeout=self.timeout,
                verify=True,
                allow_redirects=False,
                stream=True,
            )

            if 300 <= response.status_code < 400:
                response.close()
                raise XUISecurityError(
                    "Panel redirects are not allowed"
                )

            max_size = 2 * 1024 * 1024
            content_length = response.headers.get("Content-Length")

            if content_length:
                try:
                    if int(content_length) > max_size:
                        response.close()
                        raise XUIError(
                            "Panel response is too large"
                        )
                except ValueError:
                    response.close()
                    raise XUIError("Invalid response size")

            body = bytearray()

            for chunk in response.iter_content(16384):
                body.extend(chunk)

                if len(body) > max_size:
                    response.close()
                    raise XUIError(
                        "Panel response exceeded size limit"
                    )

            status_code = response.status_code
            content_type = response.headers.get(
                "Content-Type", ""
            )

            response.close()

            return {
                "status_code": status_code,
                "content_type": content_type,
                "body": bytes(body),
            }

        except requests.RequestException as exc:
            raise XUIConnectionError(
                "Unable to communicate with the 3X-UI panel"
            ) from exc

    def login(self, adapter):
        """
        Authenticate through a verified version-specific adapter.

        Adapter must implement:
            adapter.login(client)
            adapter.detect_version(client)
        """

        if adapter is None:
            raise XUIError(
                "No verified 3X-UI API adapter is available"
            )

        if not callable(getattr(adapter, "login", None)):
            raise XUIError("Invalid adapter: login() missing")

        if not callable(
            getattr(adapter, "detect_version", None)
        ):
            raise XUIError(
                "Invalid adapter: detect_version() missing"
            )

        self.adapter = adapter

        try:
            self.version = adapter.detect_version(self)

            if not self.version:
                raise XUIError(
                    "Unable to identify supported panel version"
                )

            result = adapter.login(self)

            if result is not True:
                raise XUIError("Panel authentication failed")

            self.authenticated = True
            return True

        except XUIError:
            raise

        except Exception as exc:
            self.authenticated = False
            raise XUIError(
                "Panel adapter authentication failed"
            ) from exc

    def get_panel_version(self):
        if not self.version:
            return {
                "detected": False,
                "version": None,
                "adapter": None,
            }

        return {
            "detected": True,
            "version": str(self.version),
            "adapter": self.adapter.__class__.__name__,
        }

    def close(self):
        self.authenticated = False
        self.session.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
          
