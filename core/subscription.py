
import base64
import binascii

SUPPORTED_SCHEMES = (
    "vless://",
    "vmess://",
    "trojan://",
    "ss://",
)


def decode_subscription(data):
    if not isinstance(data, str):
        raise ValueError("Invalid subscription data")

    data = data.strip()

    if not data:
        return ""

    # Already decoded configuration links
    if any(
        scheme in data.lower()
        for scheme in SUPPORTED_SCHEMES
    ):
        return data

    # Try standard Base64 decoding
    try:
        padded = data + "=" * (-len(data) % 4)

        decoded = base64.b64decode(
            padded,
            validate=True,
        ).decode("utf-8")

        return decoded

    except (
        ValueError,
        UnicodeDecodeError,
        binascii.Error,
    ) as exc:
        raise ValueError(
            "Unable to decode subscription"
        ) from exc


def parse_subscription(data):
    decoded = decode_subscription(data)

    configs = []

    for line in decoded.splitlines():
        line = line.strip()

        if not line:
            continue

        for scheme in SUPPORTED_SCHEMES:
            if line.lower().startswith(scheme):
                configs.append({
                    "protocol": scheme[:-3].upper(),
                    "config": line,
                })
                break

    return {
        "total_configs": len(configs),
        "configs": configs,
    }
    
