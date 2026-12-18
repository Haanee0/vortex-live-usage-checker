
from flask import Blueprint, jsonify, request, session

from core.live_monitor import live_monitor
from core.traffic_history import traffic_history


usage_bp = Blueprint("usage", __name__, url_prefix="/api/usage")


def authenticated_customer():
    """
    Get customer identity from the server-side session.

    Never trust customer IDs supplied by browser requests.
    """

    customer_id = session.get("customer_id")

    if not customer_id:
        return None

    return str(customer_id)


def require_customer():
    customer_id = authenticated_customer()

    if not customer_id:
        return None, (
            jsonify({
                "status": "error",
                "message": "Authentication required",
            }),
            401,
        )

    return customer_id, None


@usage_bp.route("/live", methods=["GET"])
def live_usage():
    customer_id, error = require_customer()

    if error:
        return error

    panel_id = request.args.get("panel_id", "").strip()
    client_id = request.args.get("client_id", "").strip()

    if not panel_id or not client_id:
        return jsonify({
            "status": "error",
            "message": "Panel ID and client ID are required",
        }), 400

    # The panel/client ownership must be verified against
    # the authenticated customer's database records before
    # returning any usage information.
    #
    # Ownership verification will be connected when the
    # customer/panel database module is implemented.

    result = live_monitor.get_latest(
        f"{customer_id}:{panel_id}:{client_id}"
    )

    if result is None:
        return jsonify({
            "status": "success",
            "available": False,
            "message": "No live traffic data available",
        })

    return jsonify({
        "status": "success",
        "available": True,
        "data": result,
    })


@usage_bp.route("/history", methods=["GET"])
def usage_history():
    customer_id, error = require_customer()

    if error:
        return error

    panel_id = request.args.get("panel_id", "").strip()
    client_id = request.args.get("client_id", "").strip()

    if not panel_id or not client_id:
        return jsonify({
            "status": "error",
            "message": "Panel ID and client ID are required",
        }), 400

    try:
        hours = int(request.args.get("hours", 24))
        limit = int(request.args.get("limit", 1000))

    except (ValueError, TypeError):
        return jsonify({
            "status": "error",
            "message": "Invalid history parameters",
        }), 400

    records = traffic_history.get_history(
        customer_id=customer_id,
        panel_id=panel_id,
        client_id=client_id,
        hours=hours,
        limit=limit,
    )

    return jsonify({
        "status": "success",
        "customer_id": customer_id,
        "panel_id": panel_id,
        "client_id": client_id,
        "hours": max(1, min(hours, 720)),
        "records": records,
        "total_records": len(records),
    })


@usage_bp.route("/summary", methods=["GET"])
def usage_summary():
    customer_id, error = require_customer()

    if error:
        return error

    panel_id = request.args.get("panel_id", "").strip()
    client_id = request.args.get("client_id", "").strip()

    if not panel_id or not client_id:
        return jsonify({
            "status": "error",
            "message": "Panel ID and client ID are required",
        }), 400

    result = live_monitor.get_summary(
        f"{customer_id}:{panel_id}:{client_id}"
    )

    return jsonify({
        "status": "success",
        "data": result,
    })
  
