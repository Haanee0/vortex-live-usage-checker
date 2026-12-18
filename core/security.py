import ipaddress
import socket
from urllib.parse import urlparse


def validate_panel_url(url, allowed_hosts):
    """
    Validate a configured 3X-UI panel URL.
    Only explicitly trusted hosts are accepted.
    """
    if not url:
        raise ValueError("Panel URL is required")

    parsed = urlparse(url)

    if parsed.scheme != "https":
        raise ValueError("HTTPS is required")

    if not parsed.hostname:
        raise ValueError("Invalid panel hostname")

    if parsed.username or parsed.password:
        raise ValueError("Credentials must not be in the URL")

    host = parsed.hostname.lower()

    if host not in {
        item.lower() for item in allowed_hosts
    }:
        raise ValueError("Panel host is not trusted")

    try:
        addresses = socket.getaddrinfo(
            host, None, type=socket.SOCK_STREAM
        )
    except socket.gaierror:
        raise ValueError("Cannot resolve panel hostname")

    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])

        if not ip.is_global:
            raise ValueError("Non-public panel address blocked")

    return url
