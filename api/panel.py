from flask import Blueprint, jsonify, request

from core.access_tokens import access_token_store
from core.subscription_store import subscription_store
from core.panel_store import panel_store
from core.client_mapping import client_mapping_store

from core.security import validate_panel_url
from core.xui_api import XUIClient, XUIError
from core.xui_adapters import (
    adapter_registry,
    XUIAdapterError,
    UnsupportedXUIVersion,
    XUIAdapterDetectionError,
)

from config import Config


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


def _verify_panel(base_url, username, password):
    """
    Verify HTTPS panel connectivity, adapter detection
    and authentication before saving credentials.
    """

    validated = validate_panel_url(base_url)

    client = None

    try:
        client = XUIClient(
            base_url=validated["url"],
            username=username,
            password=password,
            timeout=Config.REQUEST_TIMEOUT,
            allowed_hosts=[validated["hostname"]],
        )

        detection = adapter_registry.detect(client)

        adapter = detection.get("adapter")

        if adapter is None:
            raise XUIAdapterDetectionError(
                "No compatible adapter detected"
            )

        client.login(adapter)

        if not client.authenticated:
            raise XUIAdapterError(
                "Panel authentication failed"
            )

        return {
            "version": str(
                client.version or detection.get("version", "unknown")
            ),
            "adapter": adapter.name,
            "hostname": validated["hostname"],
        }

    finally:
        if client is not None:
            client.close()


@panel_bp.route(
    "/connect/<string:token>",
    methods=["POST"],
)
def connect_panel(token):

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
        existing = client_mapping_store.get_mapping(
            subscription_id,
            customer_id,
        )

        if existing is not None:
            return _error(
                "A panel is already connected to this subscription",
                409,
            )

        # Verify panel before saving credentials.
        verification = _verify_panel(
            base_url.strip(),
            username.strip(),
            password,
        )

        # Save credentials using encrypted panel storage.
        panel = panel_store.create_panel(
            customer_id=customer_id,
            base_url=base_url.strip(),
            username=username.strip(),
            password=password,
            inbound_id=inbound_id,
            label=label,
        )

        panel_id = panel["id"]

        # Create customer-owned subscription mapping.
        client_mapping_store.create_mapping(
            customer_id=customer_id,
            subscription_id=subscription_id,
            panel_id=panel_id,
            client_identifier=client_identifier.strip(),
        )

        return _response({
            "status": "success",
            "message": "3X-UI panel verified and connected",

            "panel": {
                "id": panel["id"],
                "hostname": panel["hostname"],
                "label": panel["label"],
                "status": panel["status"],
                "version": verification["version"],
                "adapter": verification["adapter"],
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

    except UnsupportedXUIVersion:
        return _error(
            "This 3X-UI API version is not currently supported",
            422,
        )

    except XUIAdapterDetectionError:
        return _error(
            "Unable to detect a compatible 3X-UI API",
            422,
        )

    except (XUIAdapterError, XUIError):
        return _error(
            "Panel verification failed. Check panel credentials and API access.",
            422,
        )

    except ValueError as exc:
        return _error(str(exc), 400)

    except Exception:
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
    
