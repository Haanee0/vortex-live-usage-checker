
import ipaddress
import socket

from urllib.parse import urlsplit

import requests

from core.subscription import parse_subscription


class SubscriptionFetchError(Exception):
    """Base exception for subscription fetching errors."""


class SubscriptionSecurityError(SubscriptionFetchError):
    """Raised when a subscription URL fails security validation."""


class SubscriptionFetcher:
    """
    Secure HTTPS subscription fetcher for VORTEX.

    Features:
    - HTTPS-only URLs.
    - Public IP validation.
    - Private and reserved IP blocking.
    - Redirect blocking.
    - Connection timeout.
    - Response size limits.
    - No environment proxy inheritance.
    - Subscription config parsing.

    Note:
    DNS validation before and after a request reduces risk,
    but does not replace connection-level IP pinning.
    """

    USER_AGENT = "VORTEX-Live-Usage-Checker/1.0"

    ALLOWED_PORTS = {443}

    def __init__(
        self,
        timeout=15,
        max_response_size=1024 * 1024,
        max_configs=100,
    ):
        self.timeout = max(3, min(int(timeout), 30))

        self.max_response_size = max(
            1024,
            min(int(max_response_size), 5 * 1024 * 1024)
        )

        self.max_configs = max(
            1,
            min(int(max_configs), 500)
        )

    @staticmethod
    def _validate_url(url):
        if not isinstance(url, str):
            raise SubscriptionSecurityError(
                "Subscription URL is required"
            )

        url = url.strip()

        if not url or len(url) > 8192:
            raise SubscriptionSecurityError(
                "Invalid subscription URL"
            )

        try:
            parsed = urlsplit(url)
        except ValueError as exc:
            raise SubscriptionSecurityError(
                "Invalid subscription URL"
            ) from exc

        if parsed.scheme.lower() != "https":
            raise SubscriptionSecurityError(
                "Only HTTPS subscription URLs are allowed"
            )

        if not parsed.hostname:
            raise SubscriptionSecurityError(
                "Subscription hostname is missing"
            )

        if parsed.username or parsed.password:
            raise SubscriptionSecurityError(
                "Credentials in subscription URL are not allowed"
            )

        if parsed.fragment:
            raise SubscriptionSecurityError(
                "URL fragments are not allowed"
            )

        try:
            port = parsed.port or 443
        except ValueError as exc:
            raise SubscriptionSecurityError(
                "Invalid subscription URL port"
            ) from exc

        if port not in SubscriptionFetcher.ALLOWED_PORTS:
            raise SubscriptionSecurityError(
                "Subscription URL port is not allowed"
            )

        hostname = parsed.hostname.rstrip(".").lower()

        if not hostname:
            raise SubscriptionSecurityError(
                "Invalid subscription hostname"
            )

        try:
            hostname = hostname.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise SubscriptionSecurityError(
                "Invalid subscription hostname"
            ) from exc

        return {
            "url": url,
            "hostname": hostname,
            "port": port,
            "scheme": "https",
        }

    @staticmethod
    def _resolve_public_ips(hostname, port):
        """
        Resolve the hostname and reject private/reserved addresses.

        Mixed public/private DNS answers are rejected.
        """

        try:
            results = socket.getaddrinfo(
                hostname,
                port,
                type=socket.SOCK_STREAM
            )
        except socket.gaierror as exc:
            raise SubscriptionSecurityError(
                "Unable to resolve subscription hostname"
            ) from exc

        if not results:
            raise SubscriptionSecurityError(
                "No subscription server IP was found"
            )

        resolved = set()

        for result in results:
            try:
                ip = ipaddress.ip_address(
                    result[4][0].split("%")[0]
                )
            except ValueError as exc:
                raise SubscriptionSecurityError(
                    "Invalid subscription server IP"
                ) from exc

            if not ip.is_global:
                raise SubscriptionSecurityError(
                    "Private or reserved IP addresses are blocked"
                )

            resolved.add(str(ip))

        return resolved

    def _validate_dns(self, hostname, port, original_ips=None):
        current_ips = self._resolve_public_ips(
            hostname,
            port
        )

        if original_ips is not None and current_ips != original_ips:
            raise SubscriptionSecurityError(
                "Subscription hostname DNS changed during request"
            )

        return current_ips

    def fetch(self, subscription_url):
        """
        Fetch and parse a subscription.

        Returns metadata and parsed configuration links.
        The raw subscription body is not returned.
        """

        target = self._validate_url(subscription_url)

        hostname = target["hostname"]
        port = target["port"]

        original_ips = self._validate_dns(
            hostname,
            port
        )

        session = requests.Session()

        # Do not inherit proxy settings from environment variables.
        session.trust_env = False

        session.headers.update({
            "User-Agent": self.USER_AGENT,
            "Accept": "text/plain, application/octet-stream, */*",
            "Accept-Encoding": "identity",
            "Connection": "close",
        })

        response = None

        try:
            response = session.get(
                target["url"],
                timeout=(
                    min(self.timeout, 10),
                    self.timeout
                ),
                allow_redirects=False,
                verify=True,
                stream=True,
            )

            # Reject redirects instead of following another URL.
            if 300 <= response.status_code < 400:
                raise SubscriptionSecurityError(
                    "Subscription redirects are not allowed"
                )

            if response.status_code != 200:
                raise SubscriptionFetchError(
                    f"Subscription server returned HTTP "
                    f"{response.status_code}"
                )

            # Ensure requests did not silently change the URL.
            final_url = urlsplit(response.url)

            if (
                final_url.scheme.lower() != "https"
                or final_url.hostname is None
                or final_url.hostname.lower().rstrip(".")
                != hostname
                or (final_url.port or 443) != port
            ):
                raise SubscriptionSecurityError(
                    "Subscription response origin mismatch"
                )

            content_length = response.headers.get(
                "Content-Length"
            )

            if content_length:
                try:
                    if int(content_length) > self.max_response_size:
                        raise SubscriptionFetchError(
                            "Subscription response is too large"
                        )
                except ValueError as exc:
                    raise SubscriptionFetchError(
                        "Invalid subscription response size"
                    ) from exc

            body = bytearray()

            for chunk in response.iter_content(
                chunk_size=8192
            ):
                if not chunk:
                    continue

                body.extend(chunk)

                if len(body) > self.max_response_size:
                    raise SubscriptionFetchError(
                        "Subscription response exceeded size limit"
                    )

            # Check DNS again after receiving the response.
            # This is an additional check, not full IP pinning.
            self._validate_dns(
                hostname,
                port,
                original_ips
            )

            try:
                text_data = bytes(body).decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise SubscriptionFetchError(
                    "Subscription response is not valid UTF-8"
                ) from exc

            if not text_data.strip():
                raise SubscriptionFetchError(
                    "Subscription response is empty"
                )

            try:
                parsed = parse_subscription(text_data)
            except ValueError as exc:
                raise SubscriptionFetchError(
                    "Unable to parse subscription configuration"
                ) from exc

            configs = parsed.get("configs", [])

            if len(configs) > self.max_configs:
                raise SubscriptionFetchError(
                    "Subscription contains too many configurations"
                )

            if not configs:
                raise SubscriptionFetchError(
                    "No supported VPN configurations were found"
                )

            return {
                "status": "success",
                "hostname": hostname,
                "total_configs": len(configs),
                "configs": configs,
            }

        except requests.Timeout as exc:
            raise SubscriptionFetchError(
                "Subscription request timed out"
            ) from exc

        except requests.RequestException as exc:
            raise SubscriptionFetchError(
                "Unable to connect to subscription server"
            ) from exc

        finally:
            if response is not None:
                response.close()

            session.close()


# Shared application instance.
subscription_fetcher = SubscriptionFetcher()
              
