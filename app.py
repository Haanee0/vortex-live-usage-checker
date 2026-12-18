from flask import Flask, render_template, jsonify
from config import Config
import os

app = Flask(__name__)
app.config.from_object(Config)


@app.route("/")
def dashboard():
    return render_template("dashboard.html")


@app.route("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "application": app.config["APP_NAME"],
        "message": "VORTEX backend is running"
    })


@app.route("/api/config")
def public_config():
    return jsonify({
        "app_name": app.config["APP_NAME"],
        "refresh_interval": app.config["REFRESH_INTERVAL"],
        "history_hours": app.config["HISTORY_HOURS"],
        "telegram_contact": app.config["TELEGRAM_CONTACT"]
    })


if __name__ == "__main__":
    os.makedirs("database", exist_ok=True)
    app.run(host="127.0.0.1", port=5000, debug=False)
