
import os
import sqlite3
import uuid

from flask import (
    Blueprint,
    jsonify,
    request,
)

from config import Config

from core.subscription_fetcher import (
    subscription_fetcher,
    SubscriptionFetchError,
)

from core.subscription_store import (
    subscription_store,
)

from core.access_tokens import (
    access_token_store,
)


subscription_bp = Blueprint(
    "subscription",
    __name__,
    url_prefix="/api/subscription",
)


def _json_error(message, status_code):
    return jsonify({
        "status": "error",
        "message": message,
    }), status_code


def _attach_token_to_subscription(
    subscription_id,
    customer_id,
    token_id,
):
    """
    Attach the newly created access token to its subscription.

    Both IDs are generated and controlled by the backend.
    """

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
    """
    Anonymous subscription connection.

    No login or registration is required.

    The generated secret URL acts as the customer's
    bearer credential.
    """

    if not request.is_json:
        return _json_error(
            "JSON request required",
            400,
        )

    payload = request.get_json(silent=True)

    if not isinstance(payload, dict):
        return _json_error(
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
        return _json_error(
            "Invalid subscription URL",
            400,
        )

    subscription_url = subscription_url.strip()

    if not subscription_url:
        return _json_error(
            "Subscription URL is required",
            400,
        )

    if len(subscription_url) > 8192:
        return _json_error(
            "Subscription URL is too long",
            400,
        )

    if label is not None:
        if not isinstance(label, str):
            return _json_error(
                "Invalid subscription label",
                400,
            )

        label = label.strip()[:100] or None

    if (
        isinstance(expires_in_days, bool)
        or not isinstance(expires_in_days, int)
        or not 1 <= expires_in_days <= 3650
    ):
        return _json_error(
            "Expiry must be between 1 and 3650 days",
            400,
        )

    customer_id = str(uuid.uuid4())

    subscription_id = None
    token_id = None

    try:
        # Step 1: Fetch and validate subscription.
        fetched = subscription_fetcher.fetch(
            subscription_url
        )

        # Step 2: Store encrypted subscription URL.
        subscription = (
            subscription_store.create_subscription(
                customer_id=customer_id,
                subscription_url=subscription_url,
                token_id=None,
                label=label,
            )
        )

        subscription_id = subscription["id"]

        # Step 3: Create unique passwordless access token.
        token = access_token_store.create_token(
            customer_id=customer_id,
            resource_id=subscription_id,
            expires_in_days=expires_in_days,
            label=label or "VORTEX Usage Access",
        )

        token_id = token["id"]

        # Step 4: Attach token to subscription.
        _attach_token_to_subscription(
            subscription_id=subscription_id,
            customer_id=customer_id,
            token_id=token_id,
        )

        # Step 5: Build the direct usage URL.
        # Configure trusted reverse-proxy host handling
        # before production deployment.
        base_url = request.host_url.rstrip("/")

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

            "configs": fetched["configs"],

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
        return _json_error(
            str(exc),
            400,
        )

    except Exception:
        # Roll back partially created records.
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

        return _json_error(
            "Unable to connect subscription. Check server configuration.",
            500,
        )
        
