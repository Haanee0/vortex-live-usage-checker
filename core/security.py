
import ipaddress
import socket
from urllib.parse import urlparse


ALLOWED_SCHEMES = {"https"}
ALLOWED_PORTS = {443, 2053, 2083, 2087, 8443}


def validate_panel_url(url, allowed_hosts=None):
    """
    Validate a customer-registered 3X-UI panel URL.
    Public HTTPS endpoints only.
    """

    if not isinstance(url, str) or not url.strip():
        raise ValueError("Panel URL is required")

    parsed = urlparse(url.strip())

    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise ValueError("Only HTTPS panel URLs are supported")

    if not parsed.hostname:
        raise ValueError("Invalid panel hostname")

    if parsed.username or parsed.password:
        raise ValueError("Credentials must not be embedded in URLs")

    if parsed.query or parsed.fragment:
        raise ValueError("Query strings and fragments are not allowed")

    host = parsed.hostname.lower().rstrip(".")

    if not host:
        raise ValueError("Invalid hostname")

    if allowed_hosts is not None:
        trusted = {item.lower().rstrip(".") for item in allowed_hosts}

        if host not in trusted:
            raise ValueError("Panel host is not registered")

    try:
        port = parsed.port or 443
    except ValueError:
        raise ValueError("Invalid panel port")

    if port not in ALLOWED_PORTS:
        raise ValueError("Panel port is not allowed")

    try:
        addresses = socket.getaddrinfo(
            host,
            port,
            type=socket.SOCK_STREAM
        )
    except socket.gaierror:
        raise ValueError("Unable to resolve panel hostname")

    if not addresses:
        raise ValueError("No panel IP address found")

    resolved = set()

    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])

        if not ip.is_global:
            raise ValueError("Private or reserved IP addresses are blocked")

        resolved.add(str(ip))

    return {
        "url": url.strip().rstrip("/"),
        "hostname": host,
        "port": port,
        "resolved_ips": sorted(resolved)
    }


def validate_customer_id(customer_id):
    if not isinstance(customer_id, str):
        raise ValueError("Invalid customer ID")

    customer_id = customer_id.strip()

    if not customer_id or len(customer_id) > 128:
        raise ValueError("Invalid customer ID")

    return customer_id
    
