"""Read and normalize the STRUCTLOG_KIT settings dict."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from django.conf import settings

_DJANGO_LOG_LEVEL_DEFAULTS = {
    "django": "INFO",
    "django.server": "CRITICAL",
    "django.request": "WARNING",
    "django.security": "WARNING",
    "django.db.backends": "WARNING",
}


def _raw() -> dict[str, Any]:
    return getattr(settings, "STRUCTLOG_KIT", {}) or {}


def get_options() -> dict[str, Any]:
    """Return the fully-resolved options with defaults applied."""
    raw = _raw()

    json_output = raw.get("JSON_OUTPUT", not settings.DEBUG)

    base_dir = Path(getattr(settings, "BASE_DIR", os.getcwd()))
    log_dir = Path(raw.get("LOG_DIR", base_dir / "log"))

    django_levels = {**_DJANGO_LOG_LEVEL_DEFAULTS, **raw.get("DJANGO_LOG_LEVELS", {})}

    return {
        "json_output": json_output,
        "slim_exceptions": raw.get("SLIM_EXCEPTIONS", json_output),
        "compose_message": raw.get("COMPOSE_MESSAGE", json_output),
        "level": raw.get("LEVEL", "INFO"),
        "log_dir": log_dir,
        "log_file": raw.get("LOG_FILE", "root.log"),
        "handler_class": raw.get("HANDLER_CLASS", "logging.handlers.WatchedFileHandler"),
        "handler_options": raw.get("HANDLER_OPTIONS", {}),
        "app_loggers": raw.get("APP_LOGGERS", {}),
        "third_party_loggers": raw.get("THIRD_PARTY_LOGGERS", {}),
        "django_log_levels": django_levels,
        "fields": raw.get("FIELDS", None),            # None → keep all optional fields
        "extra_fields": raw.get("EXTRA_FIELDS", {}),
        "extra_processors": raw.get("EXTRA_PROCESSORS", []),
        "message_priority": raw.get("MESSAGE_PRIORITY", None),  # None → processor default
    }
