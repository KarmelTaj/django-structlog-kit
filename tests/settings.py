"""Minimal Django settings for the pytest-django suite."""
import tempfile
from pathlib import Path

BASE_DIR = Path(tempfile.mkdtemp(prefix="structlog_kit_tests_"))

DEBUG = False
SECRET_KEY = "test-secret-key-not-for-production"

INSTALLED_APPS = [
    "structlog_kit",
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

USE_TZ = True

STRUCTLOG_KIT = {
    "LOG_DIR": str(BASE_DIR / "log"),
}
