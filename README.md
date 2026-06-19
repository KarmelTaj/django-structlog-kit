# django-structlog-kit

Drop-in structured (JSON) logging for Django, built on
[`structlog`](https://www.structlog.org/) over the stdlib `logging` module.

- Consistent JSON log shape for production; colorized `ConsoleRenderer` for dev.
- Per-request context (`request_id`, `path`, `method`, `client_ip`, then `user`,
  `status_code`, `duration_ms`) via `RequestIDMiddleware`.
- Field allowlist, static extra fields, and custom processors — all from one settings dict.
- No in-app log rotation (server's job — see [Log rotation](#log-rotation)); no shipped DRF
  handler (a 3-line snippet is provided instead).

> **Naming.** Distribution name `django-structlog-kit`, import name `structlog_kit` are
> placeholders. Rename to your org convention before the first build.

## Install (private)

```bash
pip install git+https://github.com/<org>/django-structlog-kit.git@v0.1.0
# or from a private index:
pip install django-structlog-kit --index-url https://<your-private-index>/simple/
# or local editable:
pip install -e .
```

## Wiring

### Mode A — zero-config app (least boilerplate)

```python
# settings.py
INSTALLED_APPS = [
    # ...
    "structlog_kit",
]

# Still required for file output (Django owns handler config):
from structlog_kit import build_logging_config
LOGGING = build_logging_config()

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "structlog_kit.middleware.RequestIDMiddleware",   # AFTER auth — see below
    # ...
]
```

> **Why `LOGGING` is still needed.** Django applies `settings.LOGGING` (via `dictConfig`)
> during settings load, *before* `AppConfig.ready()`. The AppConfig only guarantees
> structlog's *pipeline* is configured; Django owns *handler* config. So even the
> "add one app and done" path needs the one-line `LOGGING = build_logging_config()` to get
> file output. In Mode B, that single line wires both structlog and the stdlib handlers, and
> `apps.ready()` then no-ops (idempotent guard).

### Mode B — explicit builder, fully tuned

```python
# settings.py
from structlog_kit import build_logging_config

STRUCTLOG_KIT = {
    "JSON_OUTPUT": not DEBUG,
    "APP_LOGGERS": {"myapp": "DEBUG"},                       # your own apps
    "THIRD_PARTY_LOGGERS": {"celery": "INFO", "requests": "WARNING"},  # packages you use
    "EXTRA_FIELDS": {"service": "myapp-api", "env": "prod"},  # static, on every line
    # "FIELDS": ["request_id", "path", "method", "status_code", "duration_ms"],  # keep only these
    # "DJANGO_LOG_LEVELS": {"django.db.backends": "DEBUG"},   # log SQL
    # "LOG_FILE": "app.log",
}

LOGGING = build_logging_config()

MIDDLEWARE = [..., "structlog_kit.middleware.RequestIDMiddleware"]
```

**Middleware placement — after `AuthenticationMiddleware`.** `RequestIDMiddleware` reads
`request.user.email` on the way out to bind the `user` field, and `request.user` is only
populated once `AuthenticationMiddleware` has run. It still binds
`request_id`/`path`/`method`/`client_ip` on the way in regardless of position. Projects whose
user model has no `email` simply get `user = None`.

## Configuration reference — the `STRUCTLOG_KIT` dict

Every key is optional; defaults reproduce the origin project's behavior.

| Key | Type | Default | Purpose |
|---|---|---|---|
| `JSON_OUTPUT` | `bool` | `not settings.DEBUG` | JSON renderer (prod) vs colorized `ConsoleRenderer` (dev). |
| `SLIM_EXCEPTIONS` | `bool` | `= JSON_OUTPUT` | `exc_type`+`exc_message` instead of full traceback. |
| `COMPOSE_MESSAGE` | `bool` | `= JSON_OUTPUT` | Fold the event dict into one `message` string. |
| `LEVEL` | `str` | `"INFO"` | Level for the filtering bound logger and the root logger. |
| `LOG_DIR` | `str`/`Path` | `<BASE_DIR>/log` | Log directory. Created on startup. |
| `LOG_FILE` | `str` | `"root.log"` | Filename within `LOG_DIR`. |
| `HANDLER_CLASS` | `str` | `"logging.handlers.WatchedFileHandler"` | Stdlib handler class (logrotate-friendly). |
| `HANDLER_OPTIONS` | `dict` | `{}` | Extra kwargs merged into the handler (e.g. `{"delay": True}`). |
| `APP_LOGGERS` | `dict[str,str]` | `{}` | Your own app loggers → level, e.g. `{"myapp": "DEBUG"}`. |
| `THIRD_PARTY_LOGGERS` | `dict[str,str]` | `{}` | External-package loggers → level, e.g. `{"celery": "INFO"}`. |
| `DJANGO_LOG_LEVELS` | `dict[str,str]` | see below | Overrides for the `django.*` logger block. |
| `FIELDS` | `list[str]` \| `None` | `None` (all) | Allowlist of optional fields to keep. |
| `EXTRA_FIELDS` | `dict[str,Any]` | `{}` | Static key/values on every record. Never pruned. |
| `EXTRA_PROCESSORS` | `list` | `[]` | Extra structlog processors appended to the shared chain. |
| `MESSAGE_PRIORITY` | `tuple[str,...]` | processor default | Field order inside the folded `message`. |

`FIELDS` selectable names: `request_id`, `path`, `method`, `client_ip`, `user`,
`status_code`, `duration_ms`, `location`, `func_name`. **Protected (never pruned):** `event`,
`level`, `timestamp`, `message`, all `EXTRA_FIELDS`, custom-processor fields, and per-call kwargs.

`DJANGO_LOG_LEVELS` defaults (set a value to override one):

```python
{
    "django": "INFO",
    "django.server": "CRITICAL",     # silence dev autoreload request spam
    "django.request": "WARNING",
    "django.security": "WARNING",
    "django.db.backends": "WARNING", # set "DEBUG" to log all SQL
}
```

> **Coupling note.** In the origin project a single flag drove three behaviors. Here they are
> split into `JSON_OUTPUT`, `SLIM_EXCEPTIONS`, `COMPOSE_MESSAGE`, but the latter two default
> to track `JSON_OUTPUT`, so out-of-the-box behavior is identical.

> **Console color in dev.** This package uses `ConsoleRenderer(colors=False)` for dev output.

## Surface `request_id` from your *own* DRF exception handler

The package never touches `REST_FRAMEWORK["EXCEPTION_HANDLER"]` and has **no DRF dependency**.
To return the `request_id` to API clients, add these lines to the handler you already have —
they read straight from the structlog contextvars `RequestIDMiddleware` populates:

```python
import structlog
from rest_framework.views import exception_handler as drf_exception_handler


def my_exception_handler(exc, context):
    response = drf_exception_handler(exc, context)  # or your existing logic

    # --- add this block ---
    request_id = structlog.contextvars.get_contextvars().get("request_id")
    if response is not None and request_id:
        if isinstance(response.data, dict):
            response.data.setdefault("request_id", request_id)
        response["X-Request-ID"] = request_id
    # --- end block ---

    return response
```

## Log rotation

The package does **not** rotate logs in-process — that's the server's job (logrotate). The
default `HANDLER_CLASS` is `logging.handlers.WatchedFileHandler`, which checks the file's
device/inode before each emit and reopens when logrotate moves it. No signal or
`copytruncate` needed.

Sample `/etc/logrotate.d/<app>`:

```
/path/to/project/log/root.log {
    daily
    rotate 14
    missingok
    notifempty
    compress
    delaycompress
    create 0640 appuser appuser
}
```

If you must keep a plain `logging.FileHandler` (`HANDLER_CLASS`), use `copytruncate` in
logrotate instead (a tiny race window can drop lines).

## Development

```bash
pip install -e ".[dev]"
pytest
```
