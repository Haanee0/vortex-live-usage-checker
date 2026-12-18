
import os

from flask import Flask, jsonify, render_template

from config import Config

from api.usage import usage_bp
from api.subscription import subscription_bp
from api.access import access_bp
from api.panel import panel_bp


def create_app():
    app = Flask(__name__)

    app.config.from_object(Config)

    app_env = os.getenv(
        "APP_ENV",
        "development"
    ).lower()

    if app_env == "production":
        Config.validate_production()

    elif not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = os.urandom(32)

    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024

    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        app_env == "production"
    )

    os.makedirs("database", exist_ok=True)

    # Register VORTEX API blueprints.
    app.register_blueprint(usage_bp)
    app.register_blueprint(subscription_bp)
    app.register_blueprint(access_bp)
    app.register_blueprint(panel_bp)

    @app.route("/")
    def dashboard():
        return render_template("dashboard.html")

    @app.route("/api/health")
    def health():
        return jsonify({
            "status": "ok",
            "application": app.config["APP_NAME"],
            "message": "VORTEX backend is running",
            "version": "1.0.0"
        })

    @app.route("/api/config")
    def public_config():
        return jsonify({
            "app_name": app.config["APP_NAME"],
            "refresh_interval": app.config["REFRESH_INTERVAL"],
            "history_hours": app.config["HISTORY_HOURS"],
            "telegram_contact": app.config["TELEGRAM_CONTACT"]
        })

    @app.errorhandler(404)
    def not_found(error):
        return jsonify({
            "status": "error",
            "message": "Endpoint not found"
        }), 404

    @app.errorhandler(413)
    def request_too_large(error):
        return jsonify({
            "status": "error",
            "message": "Request payload is too large"
        }), 413

    @app.errorhandler(500)
    def internal_error(error):
        app.logger.exception(
            "VORTEX internal server error"
        )

        return jsonify({
            "status": "error",
            "message": "Internal server error"
        }), 500

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
    
