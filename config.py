"""Application configuration.

Defaults to SQLite so the project runs with zero setup. To use MySQL, set
DATABASE_URL, e.g.:
    mysql+pymysql://user:password@localhost:3306/digital_bus_pass
"""
import os
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")


def _secret_key():
    """Use SECRET_KEY from env, else a persisted random key in instance/."""
    env_key = os.environ.get("SECRET_KEY")
    if env_key:
        return env_key
    os.makedirs(INSTANCE_DIR, exist_ok=True)
    key_file = os.path.join(INSTANCE_DIR, "secret.key")
    if not os.path.exists(key_file):
        with open(key_file, "w") as f:
            f.write(secrets.token_hex(32))
    with open(key_file) as f:
        return f.read().strip()


class Config:
    SECRET_KEY = _secret_key()
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", "sqlite:///" + os.path.join(INSTANCE_DIR, "buspass.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {"pool_pre_ping": True}

    # Uploaded documents live outside /static so they can only be served
    # through an access-checked route.
    UPLOAD_FOLDER = os.path.join(INSTANCE_DIR, "uploads")
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024          # whole request
    MAX_FILE_SIZE = 5 * 1024 * 1024                # each file
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "pdf"}
    IMAGE_EXTENSIONS = {"png", "jpg", "jpeg"}

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 8       # 8 hours

    # Online fare payment. Switched OFF: approving an application issues the pass directly.
    # To turn it back on, set PAYMENTS_ENABLED = True here (or the env var PAYMENTS_ENABLED=1).
    PAYMENTS_ENABLED = os.environ.get("PAYMENTS_ENABLED") == "1"

    # Payment gateway (Razorpay). Leave the keys unset to use the built-in test mode.
    # Get test keys from https://dashboard.razorpay.com → Account & Settings → API Keys.
    RAZORPAY_KEY_ID = os.environ.get("RAZORPAY_KEY_ID", "")
    RAZORPAY_KEY_SECRET = os.environ.get("RAZORPAY_KEY_SECRET", "")
    RAZORPAY_WEBHOOK_SECRET = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
    PAYMENT_CURRENCY = "INR"

    VALIDITY_DAYS = {"Monthly": 30, "Quarterly": 90, "Yearly": 365}
    PASS_TYPES = ["Regular", "Concession", "Express"]
