
import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    APP_NAME = os.getenv(
        "APP_NAME",
        "VORTEX VPN LIVE USAGE CHECKER"
    )

    SECRET_KEY = os.getenv(
        "SECRET_KEY",
        "development-only-change-this"
    )

    DATABASE_PATH = os.getenv(
        "DATABASE_PATH",
        "database/vortex_usage.db"
    )

    XUI_BASE_URL = os.getenv("XUI_BASE_URL", "")
    XUI_USERNAME = os.getenv("XUI_USERNAME", "")
    XUI_PASSWORD = os.getenv("XUI_PASSWORD", "")
    XUI_INBOUND_ID = os.getenv("XUI_INBOUND_ID", "")

    TELEGRAM_CONTACT = os.getenv(
        "TELEGRAM_CONTACT",
        "@VORTEX_VPN_AD"
    )

    # HTTP request timeout in seconds.
    REQUEST_TIMEOUT = int(
        os.getenv("REQUEST_TIMEOUT", "15")
    )

    REFRESH_INTERVAL = 3
    HISTORY_HOURS = 24
    
