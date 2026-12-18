
import os
from dotenv import load_dotenv

load_dotenv()


class Config:

    APP_NAME = os.getenv(
        "APP_NAME",
        "VORTEX VPN LIVE USAGE CHECKER"
    )

    SECRET_KEY = os.getenv("SECRET_KEY", "")

    DATABASE_PATH = os.getenv(
        "DATABASE_PATH",
        "database/vortex_usage.db"
    )

    # Optional default panel configuration.
    # Customer-specific panels must be stored securely
    # using the application's encrypted credential storage.
    XUI_BASE_URL = os.getenv("XUI_BASE_URL", "")
    XUI_USERNAME = os.getenv("XUI_USERNAME", "")
    XUI_PASSWORD = os.getenv("XUI_PASSWORD", "")
    XUI_INBOUND_ID = os.getenv("XUI_INBOUND_ID", "")

    TELEGRAM_CONTACT = os.getenv(
        "TELEGRAM_CONTACT",
        "@VORTEX_VPN_AD"
    )

    REFRESH_INTERVAL = 3
    HISTORY_HOURS = 24

    REQUEST_TIMEOUT = int(
        os.getenv("REQUEST_TIMEOUT", "15")
    )

    MAX_SUBSCRIPTION_SIZE = int(
        os.getenv("MAX_SUBSCRIPTION_SIZE", "1048576")
    )

    MAX_CONFIGS_PER_SUBSCRIPTION = int(
        os.getenv("MAX_CONFIGS_PER_SUBSCRIPTION", "100")
    )

    DEBUG = os.getenv("DEBUG", "false").lower() == "true"

    @staticmethod
    def validate_production():
        if not Config.SECRET_KEY or Config.SECRET_KEY == "development-only-change-this":
            raise RuntimeError(
                "Set a strong SECRET_KEY in production .env"
            )
            
