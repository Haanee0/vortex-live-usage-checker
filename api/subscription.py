
from flask import Blueprint, jsonify, request, session

from core.subscription import parse_subscription


subscription_bp = Blueprint(
    "subscription",
    __name__,
    url_prefix="/api/subscription"
)


def get_authenticated_customer():
    customer_id = session.get("customer_id")

    if not customer_id:
        return None

    return str(customer_id)


@subscription_bp.route("/parse", methods=["POST"])
def parse():
    customer_id = get_authenticated_customer()

    if not customer_id:
        return jsonify({
            "status": "error",
            "message": "Authentication required"
        }), 401

    if not request.is_json:
        return jsonify({
            "status": "error",
            "message": "JSON request required"
        }), 400

    payload = request.get_json(silent=True) or {}

    subscription_data = payload.get("subscription", "")

    if not isinstance(subscription_data, str):
        return jsonify({
            "status": "error",
            "message": "Invalid subscription data"
        }), 400

    if not subscription_data.strip():
        return jsonify({
            "status": "error",
            "message": "Subscription data is required"
        }), 400

    if len(subscription_data) > 1024 * 1024:
        return jsonify({
            "status": "error",
            "message": "Subscription data is too large"
        }), 413

    try:
        result = parse_subscription(subscription_data)

    except ValueError as exc:
        return jsonify({
            "status": "error",
            "message": str(exc)
        }), 400

    return jsonify({
        "status": "success",
        "customer_id": customer_id,
        "total_configs": result["total_configs"],
        "configs": result["configs"]
    })
  
