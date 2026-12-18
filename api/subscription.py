
import os
import sqlite3
import uuid
from urllib.parse import urlsplit

from flask import Blueprint, jsonify, request

from config import Config

from core.subscription_fetcher import (
    subscription_fetcher,
    SubscriptionFetchError,
)

from core.subscription_store import subscription_store
from core.access_tokens import access_token_store


subscription_bp = Blueprint(
    "subscription",
    __name__,
    url_prefix="/api/subscription",
)


def _error(message, status):
    return jsonify({
        "status": "error",
        "message": message,
    }), status


def _public_base_url():
    """
    Use a configured public URL instead of trusting
    the incoming HTTP Host header.
    """

    value = os.getenv("PUBLIC_BASE_URL", "").strip()

    if not value:
        raise RuntimeError(
            "PUBLIC_BASE_URL is not configured"
        )

    parsed = urlsplit(value)

    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError(
            "PUBLIC_BASE_URL must be a valid HTTPS origin"
        )

    if parsed.path not in ("", "/"):
        raise RuntimeError(
            "PUBLIC_BASE_URL must not contain a path"
        )

    return value.rstrip("/")


def _attach_token(
    subscription_id,
    customer_id,
    token_id,
):
    connection = sqlite3.connect(
        Config.DATABASE_PATH,
        timeout=15,
    )

    try:
        cursor = connection.execute(
            """
            UPDATE subscriptions
            SET token_id = ?,
                status = ?,
                updated_at = ?
            WHERE id = ?
              AND customer_id = ?
            """,
            (
                token_id,
                "active",
                subscription_store._now(),
                subscription_id,
                customer_id,
            ),
        )

        connection.commit()

        if cursor.rowcount != 1:
            raise RuntimeError(
                "Unable to attach access token"
            )

    finally:
        connection.close()


@subscription_bp.route(
    "/connect",
    methods=["POST"],
)
def connect_subscription():

    if not request.is_json:
        return _error(
            "JSON request required",
            400,
        )

    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return _error(
            "Invalid JSON payload",
            400,
        )

    subscription_url = payload.get(
        "subscription_url",
        "",
    )

    label = payload.get("label")

    expires_in_days = payload.get(
        "expires_in_days",
        365,
    )

    if not isinstance(subscription_url, str):
        return _error(
            "Invalid subscription URL",
            400,
        )

    subscription_url = subscription_url.strip()

    if not subscription_url or len(subscription_url) > 8192:
        return _error(
            "Subscription URL is missing or too long",
            400,
        )

    if label is not None:
        if not isinstance(label, str):
            return _error(
                "Invalid subscription label",
                400,
            )

        label = label.strip()[:100] or None

    if (
        isinstance(expires_in_days, bool)
        or not isinstance(expires_in_days, int)
        or not 1 <= expires_in_days <= 3650
    ):
        return _error(
            "Expiry must be between 1 and 3650 days",
            400,
        )

    subscription_id = None
    customer_id = str(uuid.uuid4())
    token_id = None

    try:
        # Validate configured public URL before creating records.
        base_url = _public_base_url()

        # Fetch and parse the subscription.
        fetched = subscription_fetcher.fetch(
            subscription_url
        )

        if not fetched.get("total_configs"):
            return _error(
                "No supported VPN configurations were found",
                400,
            )

        # Store the subscription URL encrypted.
        subscription = subscription_store.create_subscription(
            customer_id=customer_id,
            subscription_url=subscription_url,
            token_id=None,
            label=label,
        )

        subscription_id = subscription["id"]

        # Create a passwordless secret access token.
        token = access_token_store.create_token(
            customer_id=customer_id,
            resource_id=subscription_id,
            expires_in_days=expires_in_days,
            label=label or "VORTEX Usage Access",
        )

        token_id = token["id"]

        _attach_token(
            subscription_id,
            customer_id,
            token_id,
        )

        access_url = (
            f"{base_url}/usage/{token['token']}"
        )

        return jsonify({
            "status": "success",
            "message": "Subscription connected successfully",

            "subscription": {
                "id": subscription_id,
                "label": label,
                "status": "active",
                "total_configs": fetched["total_configs"],
                "hostname": fetched["hostname"],
            },

            "access": {
                "url": access_url,
                "expires_at": token["expires_at"],
                "expires_in_days": expires_in_days,
            },

            "security": {
                "login_required": False,
                "token_type": "secret_bearer_url",
                "share_warning": (
                    "Anyone with this secret URL can access "
                    "your usage dashboard."
                ),
            },
        }), 201

    except SubscriptionFetchError as exc:
        return _error(
            str(exc),
            400,
        )

    except Exception:
        if token_id:
            try:
                access_token_store.revoke_token(
                    token_id,
                    customer_id,
                )
            except Exception:
                pass

        if subscription_id:
            try:
                subscription_store.delete_subscription(
                    subscription_id,
                    customer_id,
                )
            except Exception:
                pass

        return _error(
            "Unable to connect subscription. Check server configuration.",
            500,
        )
        
