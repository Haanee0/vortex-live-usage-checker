
from flask import Blueprint, jsonify, request

from core.access_tokens import access_token_store
from core.subscription_store import subscription_store
from core.panel_store import panel_store
from core.client_mapping import client_mapping_store


panel_bp = Blueprint(
    "panel",
    __name__,
    url_prefix="/api/panel",
)


def _response(data, status=200):
    response = jsonify(data)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def _error(message, status):
    return _response({
        "status": "error",
        "message": message,
    }, status)


def _resolve_subscription(token):
    if (
        not isinstance(token, str)
        or not token
        or len(token) > 256
    ):
        return None

    token_data = access_token_store.resolve_token(token)

    if token_data is None:
        return None

    customer_id = token_data["customer_id"]
    subscription_id = token_data["resource_id"]

    subscription = subscription_store.get_subscription(
        subscription_id,
        customer_id,
    )

    if subscription is None:
        return None

    if subscription.get("token_id") != token_data["id"]:
        return None

    if subscription.get("status") != "active":
        return None

    return token_data, subscription


@panel_bp.route(
    "/connect/<string:token>",
    methods=["POST"],
)
def connect_panel(token):
    """
    Connect a customer's own 3X-UI panel.

    The secret access token identifies the customer.
    Panel credentials are encrypted before storage.
    """

    resolved = _resolve_subscription(token)

    if resolved is None:
        return _error(
            "Invalid or unavailable access link",
            404,
        )

    token_data, subscription = resolved
    customer_id = token_data["customer_id"]
    subscription_id = subscription["id"]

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

    base_url = payload.get("base_url")
    username = payload.get("username")
    password = payload.get("password")
    client_identifier = payload.get("client_identifier")
    inbound_id = payload.get("inbound_id")
    label = payload.get("label")

    if not all(
        isinstance(value, str) and value.strip()
        for value in (
            base_url,
            username,
            password,
            client_identifier,
        )
    ):
        return _error(
            "Panel URL, username, password and client identifier are required",
            400,
        )

    if len(base_url) > 2048:
        return _error("Panel URL is too long", 400)

    if len(username) > 256:
        return _error("Username is too long", 400)

    if len(password) > 2048:
        return _error("Password is too long", 400)

    if len(client_identifier) > 256:
        return _error("Client identifier is too long", 400)

    if inbound_id is not None:
        if (
            isinstance(inbound_id, bool)
            or not isinstance(inbound_id, (str, int))
            or len(str(inbound_id)) > 128
        ):
            return _error("Invalid inbound ID", 400)

    if label is not None and not isinstance(label, str):
        return _error("Invalid panel label", 400)

    panel_id = None

    try:
        # Prevent duplicate mappings for the same subscription.
        existing = client_mapping_store.get_mapping(
            subscription_id,
            customer_id,
        )

        if existing is not None:
            return _error(
                "A panel is already connected to this subscription",
                409,
            )

        # Store panel credentials encrypted.
        panel = panel_store.create_panel(
            customer_id=customer_id,
            base_url=base_url.strip(),
            username=username.strip(),
            password=password,
            inbound_id=inbound_id,
            label=label,
        )

        panel_id = panel["id"]

        # Link the subscription to its selected panel client.
        client_mapping_store.create_mapping(
            customer_id=customer_id,
            subscription_id=subscription_id,
            panel_id=panel_id,
            client_identifier=client_identifier.strip(),
        )

        return _response({
            "status": "success",
            "message": "3X-UI panel saved successfully",
            "panel": {
                "id": panel["id"],
                "hostname": panel["hostname"],
                "label": panel["label"],
                "status": panel["status"],
            },
            "mapping": {
                "subscription_id": subscription_id,
                "client_connected": True,
            },
            "security": {
                "credentials_encrypted": True,
                "credentials_returned": False,
            },
        }, 201)

    except ValueError as exc:
        return _error(str(exc), 400)

    except Exception:
        # Remove a partially created panel if mapping failed.
        if panel_id:
            try:
                panel_store.delete_panel(
                    panel_id,
                    customer_id,
                )
            except Exception:
                pass

        return _error(
            "Unable to save panel connection",
            500,
      )
      
