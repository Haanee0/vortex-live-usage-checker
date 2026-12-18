
from flask import (
    Blueprint,
    make_response,
    render_template,
)

from core.access_tokens import access_token_store
from core.subscription_store import subscription_store


access_bp = Blueprint(
    "access",
    __name__,
)


def _invalid_access():
    """
    Use the same response for invalid, expired,
    revoked and unavailable subscription links.
    """
    response = make_response(
        "VORTEX access link is invalid or unavailable.",
        404,
    )

    response.headers["Cache-Control"] = (
        "no-store, no-cache, must-revalidate, max-age=0"
    )
    response.headers["Pragma"] = "no-cache"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["X-Content-Type-Options"] = "nosniff"

    return response


@access_bp.route(
    "/usage/<string:token>",
    methods=["GET"],
)
def direct_usage_dashboard(token):
    """
    Passwordless VORTEX dashboard access.

    The secret URL token is the bearer credential.
    Customer identity and subscription ownership
    are always resolved from server-side storage.
    """

    if (
        not isinstance(token, str)
        or not token
        or len(token) > 256
    ):
        return _invalid_access()

    # Step 1: Validate the secret access token.
    token_data = access_token_store.resolve_token(token)

    if token_data is None:
        return _invalid_access()

    customer_id = token_data["customer_id"]
    subscription_id = token_data["resource_id"]

    # Step 2: Verify subscription ownership.
    try:
        subscription = subscription_store.get_subscription(
            subscription_id,
            customer_id,
        )

    except Exception:
        return _invalid_access()

    if subscription is None:
        return _invalid_access()

    # Step 3: Verify token-to-subscription relationship.
    if subscription.get("token_id") != token_data["id"]:
        return _invalid_access()

    # Step 4: Only active subscriptions can open dashboard.
    if subscription.get("status") != "active":
        return _invalid_access()

    # Step 5: Render the dashboard.
    # The frontend integration will use this token
    # to request usage data from protected API endpoints.
    response = make_response(
        render_template(
            "dashboard.html",
            access_token=token,
            subscription_label=subscription.get("label"),
        )
    )

    # Prevent browser and intermediary caching.
    response.headers["Cache-Control"] = (
        "no-store, no-cache, must-revalidate, max-age=0"
    )
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"

    # Reduce accidental token leakage.
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["X-Content-Type-Options"] = "nosniff"

    return response
  
