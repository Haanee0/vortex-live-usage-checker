
from flask import Blueprint, jsonify, request

from core.usage_service import (
    usage_service,
    UsageAccessDenied,
    UsageConnectionError,
    UsageServiceError,
)


usage_bp = Blueprint(
    "usage",
    __name__,
    url_prefix="/api/usage",
)


def _json_response(data, status=200):
    response = jsonify(data)
    response.status_code = status

    response.headers["Cache-Control"] = (
        "no-store, no-cache, must-revalidate, max-age=0"
    )
    response.headers["Pragma"] = "no-cache"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"

    return response


def _error(message, status):
    return _json_response({
        "status": "error",
        "message": message,
    }, status)


def _validate_token(token):
    if (
        not isinstance(token, str)
        or not token
        or len(token) > 256
    ):
        return False

    return True


@usage_bp.route(
    "/<string:token>/live",
    methods=["GET"],
)
def live_usage(token):
    """
    Retrieve live traffic using a secret access token.

    No login or customer ID is required.
    Customer ownership is resolved by UsageService.
    """

    if not _validate_token(token):
        return _error(
            "Invalid access link",
            404,
        )

    try:
        result = usage_service.get_live_usage(token)

        return _json_response(result)

    except UsageAccessDenied:
        return _error(
            "Access link is invalid, expired or revoked",
            404,
        )

    except UsageConnectionError as exc:
        return _error(
            str(exc),
            503,
        )

    except UsageServiceError:
        return _error(
            "Unable to retrieve usage information",
            503,
        )

    except Exception:
        return _error(
            "Internal usage service error",
            500,
        )


@usage_bp.route(
    "/<string:token>/history",
    methods=["GET"],
)
def usage_history(token):
    """
    Retrieve traffic history using a secret access token.

    Customer, panel and client ownership are verified
    inside the usage service.
    """

    if not _validate_token(token):
        return _error(
            "Invalid access link",
            404,
        )

    raw_hours = request.args.get(
        "hours",
        "24",
    )

    try:
        hours = int(raw_hours)

    except (ValueError, TypeError):
        return _error(
            "Invalid history period",
            400,
        )

    if not 1 <= hours <= 168:
        return _error(
            "History period must be between 1 and 168 hours",
            400,
        )

    try:
        result = usage_service.get_usage_history(
            token=token,
            hours=hours,
        )

        return _json_response(result)

    except UsageAccessDenied:
        return _error(
            "Access link is invalid, expired or revoked",
            404,
        )

    except ValueError as exc:
        return _error(
            str(exc),
            400,
        )

    except UsageServiceError:
        return _error(
            "Unable to retrieve usage history",
            503,
        )

    except Exception:
        return _error(
            "Internal usage service error",
            500,
        )
        
