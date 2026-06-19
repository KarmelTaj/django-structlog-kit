# Build Spec — `django-structlog-kit`: a reusable structured-logging package for Django

> **How to use this document.** You are an engineer (or an AI assistant) in a **fresh
> repository** with no access to the original project this was extracted from. This file is
> self-contained: it embeds the original source, the generalized target source, the
> packaging files, the wiring instructions, and the tests. Build the package from it
> top-to-bottom. Where the original hardcoded a value, this spec turns it into a documented
> setting — follow the **Configuration reference** (§5) as the contract.

---

## 1. Purpose & background

A production Django LMS evolved a small, well-shaped **structured-logging** system built on
[`structlog`](https://www.structlog.org/) layered over the Python stdlib `logging` module.
It gives every log line a consistent JSON shape, automatically attaches per-request context
(request id, client IP, user, path, timing), renders human-friendly colorized output in
development, and exposes a DRF exception handler that ties API errors back to a request id.

That system lives as three loose files inside one project (`main/logging.py`,
`main/middleware.py`, `main/exception_handler.py`). The goal of this package is to **extract
it into a private, pip-installable Django app** so it can be dropped on top of *any* Django
project — "add to `INSTALLED_APPS`, get structured logging."

**One-line value prop:** *Drop-in structured JSON logging for Django, with request-scoped
context binding and an optional DRF exception handler, configurable through a single
settings dict.*

---

## 2. Goals / non-goals

### Goals
- Reusable Django app installable into any project (private distribution).
- structlog configured over stdlib `logging`, bridged via `ProcessorFormatter`.
- JSON output for production; colorized `ConsoleRenderer` for development.
- Per-request context: `request_id`, `path`, `method`, `client_ip`, then `user`,
  `status_code`, `duration_ms` — via `RequestIDMiddleware`.
- **Field selection:** each project picks which optional fields land in its logs via a
  `FIELDS` allowlist (default = all). Core fields (`event`, `level`, `timestamp`, `message`)
  are always present.
- **Per-project logger routing:** `APP_LOGGERS` (the project's own apps) and
  `THIRD_PARTY_LOGGERS` (any external packages the project uses — `requests`, `celery`,
  `boto3`, etc.) are open dicts, so each install configures exactly the loggers it has.
- **Scalable custom fields:** projects can add their own fields without forking — `EXTRA_FIELDS`
  for static key/values (service name, environment) and `EXTRA_PROCESSORS` for dynamic ones.
- **Two wiring modes:** a zero-config Django app (`AppConfig.ready()` configures structlog)
  *and* an explicit `build_logging_config()` builder for manual `settings.LOGGING`.
- Everything that was hardcoded becomes a documented `STRUCTLOG_KIT` setting.

### Non-goals (explicitly excluded)
- **No in-app log rotation.** Rotation is handled by the **server** (logrotate). The package
  defaults to `logging.handlers.WatchedFileHandler` so a long-running process reopens the
  file after logrotate moves it (see §10). It does *not* ship `RotatingFileHandler` /
  `TimedRotatingFileHandler` config.
- **No stdout-only handler** as a feature (it can be achieved by overriding `HANDLER_CLASS`,
  but is not a first-class mode).
- **No content-security / request-body-scanning middleware.** The original project had a
  `ContentSecurityMiddleware` next to `RequestIDMiddleware`; it is a *security* concern, not
  logging, and is out of scope.
- **No shipped DRF exception handler.** Most projects already set their own
  `REST_FRAMEWORK["EXCEPTION_HANDLER"]`; shipping one would force a conflict or an awkward
  "wrap ours around yours" dance. Instead the package leaves the project's handler untouched
  and the README shows a ~3-line snippet to surface `request_id` from an *existing* handler
  (§9.3). The original handler is kept in §6.3 purely as the reference that snippet derives
  from. (`structlog` is all the snippet needs — DRF is **not** a package dependency.)
- **No public PyPI release.** Private/internal distribution only.

---

## 3. Targets & dependencies

| Item | Requirement |
|---|---|
| Python | ≥ 3.11 (uses `str \| None` union syntax) |
| Django | 4.2 LTS **and** 5.x |
| structlog | ≥ 24.4 |
| DRF | **Not a dependency.** The package ships no DRF code; the README only shows a structlog-only snippet for projects that want `request_id` in their own handler (§9.3). |
| Distribution | Private: install from Git URL or a private package index. No public PyPI. |
| Layout | `src/` layout, `pyproject.toml`, PEP 621 metadata |

---

## 4. Package layout

```
django-structlog-kit/
├── pyproject.toml
├── README.md
├── LICENSE
├── src/
│   └── structlog_kit/
│       ├── __init__.py        # public exports + version
│       ├── apps.py            # AppConfig.ready() → zero-config structlog setup
│       ├── conf.py            # reads the STRUCTLOG_KIT settings dict, applies defaults
│       ├── processors.py      # slim_exception, combine_callsite, compose_message, prune_fields, bind_extra_fields, shared_processors
│       ├── config.py          # build_logging_config() + configure_structlog()
│       └── middleware.py      # RequestIDMiddleware
└── tests/
    ├── settings.py            # minimal Django settings for pytest-django
    ├── conftest.py
    ├── test_conf.py
    ├── test_config.py
    ├── test_processors.py
    └── test_middleware.py
```

> **Naming is a placeholder.** This spec uses distribution name **`django-structlog-kit`**
> and import name **`structlog_kit`**. Rename both to your org convention (e.g.
> `gh-django-logging` / `gh_logging`) before the first build — see §15.

---

## 5. Configuration reference — the `STRUCTLOG_KIT` settings dict

The package reads **one** dict from Django settings: `STRUCTLOG_KIT`. Every key is optional;
defaults reproduce the original project's behavior. The settings reader lives in `conf.py`.

| Key | Type | Default | Purpose / replaces |
|---|---|---|---|
| `JSON_OUTPUT` | `bool` | `not settings.DEBUG` | JSON renderer (prod) vs colorized `ConsoleRenderer` (dev). Replaces the original `hide_treceback_logs` flag. |
| `SLIM_EXCEPTIONS` | `bool` | `= JSON_OUTPUT` | Use `_slim_exception` (type+message only) instead of full `format_exc_info` traceback. |
| `COMPOSE_MESSAGE` | `bool` | `= JSON_OUTPUT` | Fold the event dict into a single `message` string (Graylog single-row display). |
| `LEVEL` | `str` | `"INFO"` | Level for the filtering bound logger **and** the root logger. |
| `LOG_DIR` | `str`/`Path` | `<BASE_DIR>/log` | Directory for the log file. `BASE_DIR` resolved from `settings.BASE_DIR`. Created on startup. |
| `LOG_FILE` | `str` | `"root.log"` | Log filename within `LOG_DIR`. |
| `HANDLER_CLASS` | `str` | `"logging.handlers.WatchedFileHandler"` | Dotted path of the stdlib handler class. logrotate-friendly default. |
| `HANDLER_OPTIONS` | `dict` | `{}` | Extra kwargs merged into the handler config (e.g. `{"delay": True}`). |
| `APP_LOGGERS` | `dict[str,str]` | `{}` | The **project's own** app loggers → level, e.g. `{"myapp": "DEBUG"}`. Replaces the original hardcoded `tw_lms`. |
| `THIRD_PARTY_LOGGERS` | `dict[str,str]` | `{}` | **External-package** loggers → level, e.g. `{"celery": "INFO", "requests": "WARNING", "boto3": "ERROR"}`. Mechanically identical to `APP_LOGGERS`; separate key so each install names exactly the third-party packages it actually uses (Arena used `apscheduler`/`weasyprint`; yours will differ). Merged into the same logger block. |
| `DJANGO_LOG_LEVELS` | `dict[str,str]` | see below | Override levels for the `django.*` logger block. |
| `FIELDS` | `list[str]` \| `None` | `None` (= all) | **Allowlist of optional fields** to keep in each record. `None` keeps everything. When a list, only the named optional fields survive; the rest are pruned by `prune_fields`. Selectable names: `request_id`, `path`, `method`, `client_ip`, `user`, `status_code`, `duration_ms`, `location`, `func_name`. **Protected (never pruned):** `event`, `level`, `timestamp`, `message`, plus any `EXTRA_FIELDS`, custom-processor fields, and per-call kwargs. |
| `EXTRA_FIELDS` | `dict[str,Any]` | `{}` | **Static** key/values stamped onto every record, e.g. `{"service": "billing-api", "env": "prod"}`. Never pruned by `FIELDS`. |
| `EXTRA_PROCESSORS` | `list` | `[]` | **Dynamic** fields / behavior: structlog processors appended to the shared chain. The open extension point for fields computed per-record (e.g. a trace id pulled from a contextvar). Run before `prune_fields`, so they may be made prunable by naming them in the allowlist set — see §7.2. |
| `MESSAGE_PRIORITY` | `tuple[str,...]` | see `processors.py` default | Field ordering inside the folded `message`. |

**`DJANGO_LOG_LEVELS` defaults** (merged over these; set a value to override one):

```python
{
    "django": "INFO",
    "django.server": "CRITICAL",     # silence dev autoreload request spam
    "django.request": "WARNING",
    "django.security": "WARNING",
    "django.db.backends": "WARNING", # set "DEBUG" to log all SQL
}
```

> **Coupling note.** In the original, one flag (`hide_treceback_logs`) drove three behaviors
> at once (renderer, exception slimming, message folding). This spec splits them into
> `JSON_OUTPUT`, `SLIM_EXCEPTIONS`, `COMPOSE_MESSAGE` but **defaults the latter two to track
> `JSON_OUTPUT`**, so out-of-the-box behavior is identical. Implement the defaulting in
> `conf.py` (read `JSON_OUTPUT` first, then fall back to it for the other two).

---

## 6. Source — the original code (verbatim, for reference)

This is the code being extracted. **Do not ship these files as-is** — they hardcode project
specifics. Generalize them per §7. They are included so you can see exactly what behavior
must be preserved.

### 6.1 `main/logging.py` (original)

```python
import logging
import os
import sys

import structlog

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(BASE_DIR, "log")
os.makedirs(LOG_DIR, exist_ok=True)


def _slim_exception(_logger, _method, event_dict):
    """Replace full traceback with exc_type and exc_message fields."""
    exc_info = event_dict.pop("exc_info", None)
    if not exc_info:
        return event_dict
    if isinstance(exc_info, BaseException):
        event_dict["exc_type"] = type(exc_info).__name__
        event_dict["exc_message"] = str(exc_info)
    else:
        if exc_info is True:
            exc_info = sys.exc_info()
        exc_type, exc_value, _ = exc_info
        if exc_type is not None:
            event_dict["exc_type"] = exc_type.__name__
            event_dict["exc_message"] = str(exc_value)
    return event_dict


def _combine_callsite(_logger, _method, event_dict):
    """Merge pathname + lineno into one clickable `location` field, e.g.
    `/Projects/Arena-TW/main/middleware.py:118`."""
    pathname = event_dict.pop("pathname", None)
    lineno = event_dict.pop("lineno", None)
    if pathname is not None and lineno is not None:
        event_dict["location"] = f"{pathname}:{lineno}"
    elif pathname is not None:
        event_dict["location"] = str(pathname)
    return event_dict


# Keys Graylog already surfaces as their own columns — kept out of the summary.
_MESSAGE_SKIP = {"event", "message", "timestamp", "level"}
# Fields shown first in the summary so the line reads naturally; the rest follow.
_MESSAGE_PRIORITY = (
    "method",
    "path",
    "status_code",
    "duration_ms",
    "exc_type",
    "exc_message",
    "user",
    "request_id",
    "location",
    "func_name",
)


def _compose_message(_logger, _method, event_dict):
    """Fold the whole event into one ``message`` string for Graylog's result row.

    Graylog renders a single field per row; without this, every structured key
    sits behind a click. We keep the original keys (still filterable) and add a
    ``message`` = "<event> key=value ..." so the full context shows on one line.
    """
    event = str(event_dict.get("event", ""))
    ordered = [k for k in _MESSAGE_PRIORITY if k in event_dict]
    ordered += [
        k
        for k in event_dict
        # ``_record`` / ``_from_structlog`` etc. are ProcessorFormatter internals.
        if k not in _MESSAGE_SKIP and not k.startswith("_") and k not in ordered
    ]
    extras = " ".join(f"{k}={event_dict[k]}" for k in ordered)
    event_dict["message"] = f"{event} {extras}" if extras else event
    return event_dict


def _shared_processors(exception_processor):
    return [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.CallsiteParameterAdder(
            {
                structlog.processors.CallsiteParameter.PATHNAME,
                structlog.processors.CallsiteParameter.FUNC_NAME,
                structlog.processors.CallsiteParameter.LINENO,
            }
        ),
        _combine_callsite,
        structlog.processors.StackInfoRenderer(),
        exception_processor,
    ]


def build_logging_config(hide_treceback_logs: bool = True) -> dict:
    exception_processor = (
        _slim_exception
        if hide_treceback_logs
        else structlog.processors.format_exc_info
    )

    # Only the JSON path gets the folded ``message``; the dev ConsoleRenderer
    # already prints every key inline, so it would only add noise there.
    message_processors = [_compose_message] if hide_treceback_logs else []

    structlog.configure(
        processors=[
            *_shared_processors(exception_processor),
            *message_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        cache_logger_on_first_use=True,
    )

    renderer = (
        structlog.processors.JSONRenderer()
        if hide_treceback_logs
        else structlog.dev.ConsoleRenderer(colors=False)
    )

    foreign_pre_chain = [
        *_shared_processors(exception_processor),
        *message_processors,
    ]

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "structlog": {
                "()": structlog.stdlib.ProcessorFormatter,
                "processor": renderer,
                "foreign_pre_chain": foreign_pre_chain,
            },
        },
        "handlers": {
            "root_handler": {
                "level": "DEBUG",
                "class": "logging.FileHandler",
                "filename": os.path.join(LOG_DIR, "root.log"),
                "formatter": "structlog",
                "encoding": "utf-8",
            },
        },
        "loggers": {
            "django": {"handlers": ["root_handler"], "level": "INFO", "propagate": False},
            "django.server": {"handlers": [], "level": "CRITICAL", "propagate": False},
            "django.request": {"handlers": ["root_handler"], "level": "WARNING", "propagate": False},
            "django.security": {"handlers": ["root_handler"], "level": "WARNING", "propagate": False},
            "django.db.backends": {"handlers": ["root_handler"], "level": "WARNING", "propagate": False},
            "tw_lms": {"handlers": ["root_handler"], "level": "DEBUG", "propagate": False},
            "apscheduler": {"handlers": ["root_handler"], "level": "INFO", "propagate": False},
            "weasyprint": {"handlers": ["root_handler"], "level": "ERROR", "propagate": False},
        },
        "root": {"handlers": ["root_handler"], "level": "INFO"},
    }
```

### 6.2 `main/middleware.py` — `RequestIDMiddleware` (original, relevant class only)

```python
import time
import uuid
from typing import Callable

import structlog
from django.http import HttpRequest, HttpResponse


class RequestIDMiddleware:
    """Bind a request_id to structlog contextvars for the duration of the request."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            path=request.path,
            method=request.method,
            client_ip=self._client_ip(request),
        )
        start = time.perf_counter()
        response = self.get_response(request)
        structlog.contextvars.bind_contextvars(
            user=getattr(getattr(request, "user", None), "email", None),
            status_code=response.status_code,
            duration_ms=round((time.perf_counter() - start) * 1000, 2),
        )
        structlog.get_logger(__name__).info("http.request")
        response["X-Request-ID"] = request_id
        return response

    @staticmethod
    def _client_ip(request: HttpRequest) -> str | None:
        """Return the originating client IP, honouring a reverse proxy.

        Prefer the first address in ``X-Forwarded-For`` (the client as seen by
        the proxy), then ``X-Real-IP``, and finally fall back to ``REMOTE_ADDR``
        for direct connections.
        """
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR")
```

### 6.3 `main/exception_handler.py` (original — **reference only, NOT shipped**)

> The package does **not** ship this. It is reproduced so you can derive the README snippet
> in §9.3 (surfacing `request_id` from a project's *own* handler). Do not create a `drf.py`.

```python
from __future__ import annotations

import structlog
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = structlog.get_logger(__name__)


def logging_exception_handler(exc: Exception, context: dict) -> Response | None:
    """
    Wraps DRF's default handler so every handled exception is logged
    with the view, request path, user, and full traceback.
    """
    response = drf_exception_handler(exc, context)

    request = context.get("request")
    view = context.get("view")

    request_id = structlog.contextvars.get_contextvars().get("request_id")

    user = getattr(getattr(request, "user", None), "email", None)
    # Update the shared context so Django's own "Forbidden:" / access log
    # entries (which fire after this handler returns) also carry user.
    structlog.contextvars.bind_contextvars(user=user)

    log = logger.bind(
        view=view.__class__.__name__ if view else None,
        path=getattr(request, "path", None),
        method=getattr(request, "method", None),
        user=user,
        exc_type=exc.__class__.__name__,
    )

    if response is None:
        # Unhandled exception — DRF will let it bubble to Django's 500 handler.
        log.exception("api_unhandled_exception", exc_info=exc)
        return None

    # Surface the request_id to the client so it can be quoted in bug reports
    # and cross-referenced against the structured logs.
    if request_id:
        if isinstance(response.data, dict):
            response.data.setdefault("request_id", request_id)
        response["X-Request-ID"] = request_id

    if response.status_code >= 500:
        log.error("api_server_error", status=response.status_code, detail=response.data, exc_info=exc)
    else:
        # 4xx — log at warning, no traceback noise
        log.warning("api_client_error", status=response.status_code, detail=response.data)

    return response
```

---

## 7. Source — the generalized target modules (write these)

These are the files to actually ship. They preserve the original behavior but read every
project-specific value from `STRUCTLOG_KIT` (§5). Adjust the package name if you renamed it.

### 7.1 `src/structlog_kit/conf.py`

```python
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
```

### 7.2 `src/structlog_kit/processors.py`

Port the three processors + `_shared_processors` verbatim from §6.1, with two changes:
`_compose_message` reads its priority tuple from a module-level default that can be
overridden, and `_shared_processors` accepts the extra-processors list.

```python
"""Custom structlog processors (extracted, unchanged behavior)."""
from __future__ import annotations

import sys

import structlog

DEFAULT_MESSAGE_SKIP = {"event", "message", "timestamp", "level"}
DEFAULT_MESSAGE_PRIORITY = (
    "method", "path", "status_code", "duration_ms",
    "exc_type", "exc_message", "user", "request_id", "location", "func_name",
)

# The only fields FIELDS can toggle. Everything else — event/level/timestamp/
# message, EXTRA_FIELDS, custom-processor output, per-call kwargs — is never pruned,
# which is what keeps custom fields scalable.
OPTIONAL_FIELDS = frozenset({
    "request_id", "path", "method", "client_ip", "user",
    "status_code", "duration_ms", "location", "func_name",
})


def slim_exception(_logger, _method, event_dict):
    """Replace full traceback with exc_type and exc_message fields."""
    exc_info = event_dict.pop("exc_info", None)
    if not exc_info:
        return event_dict
    if isinstance(exc_info, BaseException):
        event_dict["exc_type"] = type(exc_info).__name__
        event_dict["exc_message"] = str(exc_info)
    else:
        if exc_info is True:
            exc_info = sys.exc_info()
        exc_type, exc_value, _ = exc_info
        if exc_type is not None:
            event_dict["exc_type"] = exc_type.__name__
            event_dict["exc_message"] = str(exc_value)
    return event_dict


def combine_callsite(_logger, _method, event_dict):
    """Merge pathname + lineno into one clickable ``location`` field."""
    pathname = event_dict.pop("pathname", None)
    lineno = event_dict.pop("lineno", None)
    if pathname is not None and lineno is not None:
        event_dict["location"] = f"{pathname}:{lineno}"
    elif pathname is not None:
        event_dict["location"] = str(pathname)
    return event_dict


def make_compose_message(priority=DEFAULT_MESSAGE_PRIORITY):
    """Build a ``_compose_message`` processor with a configurable field order."""
    def compose_message(_logger, _method, event_dict):
        event = str(event_dict.get("event", ""))
        ordered = [k for k in priority if k in event_dict]
        ordered += [
            k for k in event_dict
            if k not in DEFAULT_MESSAGE_SKIP and not k.startswith("_") and k not in ordered
        ]
        extras = " ".join(f"{k}={event_dict[k]}" for k in ordered)
        event_dict["message"] = f"{event} {extras}" if extras else event
        return event_dict
    return compose_message


def shared_processors(exception_processor, extra=()):
    return [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.CallsiteParameterAdder(
            {
                structlog.processors.CallsiteParameter.PATHNAME,
                structlog.processors.CallsiteParameter.FUNC_NAME,
                structlog.processors.CallsiteParameter.LINENO,
            }
        ),
        combine_callsite,
        structlog.processors.StackInfoRenderer(),
        exception_processor,
        *extra,
    ]


def make_bind_extra_fields(extra_fields):
    """Stamp static key/values (service, env, ...) onto every record.

    ``setdefault`` so a per-call kwarg of the same name always wins.
    """
    if not extra_fields:
        return lambda _logger, _method, event_dict: event_dict

    def bind_extra_fields(_logger, _method, event_dict):
        for key, value in extra_fields.items():
            event_dict.setdefault(key, value)
        return event_dict
    return bind_extra_fields


def make_prune_fields(fields):
    """Drop optional fields the project did not allowlist.

    ``fields=None`` keeps everything (no-op). Only names in OPTIONAL_FIELDS are
    ever removed, so EXTRA_FIELDS / custom-processor fields / per-call kwargs are
    untouched. Listing a non-optional name in ``fields`` simply has no effect.
    """
    if fields is None:
        return lambda _logger, _method, event_dict: event_dict

    drop = OPTIONAL_FIELDS - set(fields)

    def prune_fields(_logger, _method, event_dict):
        for key in drop:
            event_dict.pop(key, None)
        return event_dict
    return prune_fields
```

### 7.3 `src/structlog_kit/config.py`

This is the generalized `build_logging_config()`. Two important changes vs. the original:

1. **`structlog.configure()` is split into its own idempotent `configure_structlog()`**, so
   the zero-config AppConfig can call it without building the whole dict, and so calling it
   twice is harmless. Guard it with a module flag.
2. **All hardcoded values come from `conf.get_options()`**; the log dir is created here.

```python
"""Build Django's LOGGING dict and configure structlog."""
from __future__ import annotations

import logging
import os

import structlog

from . import conf, processors

_STRUCTLOG_CONFIGURED = False


def _exception_processor(slim: bool):
    return processors.slim_exception if slim else structlog.processors.format_exc_info


def _message_processors(opts):
    if not opts["compose_message"]:
        return []
    priority = opts["message_priority"] or processors.DEFAULT_MESSAGE_PRIORITY
    return [processors.make_compose_message(priority)]


def _processor_chain(opts):
    """The ordered chain shared by structlog.configure() and foreign_pre_chain.

    Order matters:
      1. bind_extra_fields  — static fields first (so kwargs can still override)
      2. shared_processors  — contextvars, level, timestamp, callsite, exc, EXTRA_PROCESSORS
      3. prune_fields       — drop deselected optional fields AFTER they exist...
      4. message_processors — ...so the folded `message` reflects the pruned set
    """
    exc = _exception_processor(opts["slim_exceptions"])
    return [
        processors.make_bind_extra_fields(opts["extra_fields"]),
        *processors.shared_processors(exc, opts["extra_processors"]),
        processors.make_prune_fields(opts["fields"]),
        *_message_processors(opts),
    ]


def configure_structlog(opts=None) -> None:
    """Configure structlog's global pipeline. Idempotent."""
    global _STRUCTLOG_CONFIGURED
    if _STRUCTLOG_CONFIGURED:
        return
    opts = opts or conf.get_options()

    structlog.configure(
        processors=[
            *_processor_chain(opts),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.make_filtering_bound_logger(
            logging.getLevelName(opts["level"])
        ),
        cache_logger_on_first_use=True,
    )
    _STRUCTLOG_CONFIGURED = True


def build_logging_config() -> dict:
    """Return a dictConfig-compatible LOGGING dict, configuring structlog en route."""
    opts = conf.get_options()
    configure_structlog(opts)

    os.makedirs(opts["log_dir"], exist_ok=True)

    renderer = (
        structlog.processors.JSONRenderer()
        if opts["json_output"]
        else structlog.dev.ConsoleRenderer(colors=True)
    )

    # Same chain as structlog.configure(), minus the wrap_for_formatter terminator —
    # this is what renders log records that came from stdlib loggers (Django, third party).
    foreign_pre_chain = _processor_chain(opts)

    handler = {
        "level": "DEBUG",
        "class": opts["handler_class"],
        "filename": os.path.join(opts["log_dir"], opts["log_file"]),
        "formatter": "structlog",
        "encoding": "utf-8",
        **opts["handler_options"],
    }

    loggers = {
        name: {"handlers": ["root_handler"] if level != "CRITICAL" else [],
               "level": level, "propagate": False}
        for name, level in opts["django_log_levels"].items()
    }
    for name, level in {**opts["app_loggers"], **opts["third_party_loggers"]}.items():
        loggers[name] = {"handlers": ["root_handler"], "level": level, "propagate": False}

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "structlog": {
                "()": structlog.stdlib.ProcessorFormatter,
                "processor": renderer,
                "foreign_pre_chain": foreign_pre_chain,
            },
        },
        "handlers": {"root_handler": handler},
        "loggers": loggers,
        "root": {"handlers": ["root_handler"], "level": opts["level"]},
    }
```

> **Note on `django.server`.** The original gives it an empty handler list to silence it.
> The dict comprehension above reproduces that by special-casing `CRITICAL`. If you prefer,
> keep an explicit `{"handlers": [], ...}` for `django.server` — match the original.
> Keep `ConsoleRenderer(colors=True)` for dev (the original used `colors=False`; color is
> nicer for local dev — your call, document whichever you pick).

### 7.4 `src/structlog_kit/middleware.py`

Port `RequestIDMiddleware` from §6.2 **verbatim** (it has no project-specific dependencies).
The only consideration: the `user` field reads `request.user.email`. Keep that, but document
that projects whose user model has no `email` simply get `None`. (If you want it
configurable, add a `USER_FIELD` option to `STRUCTLOG_KIT` defaulting to `"email"` and
`getattr` it — optional.)

### 7.5 DRF exception handler — **not shipped**

Do **not** create a `drf.py`. The package leaves each project's `EXCEPTION_HANDLER` alone to
avoid conflicts. The README instead documents a 3-line addition projects can paste into the
handler they already have — see §9.3. (`request_id` is read straight from structlog
contextvars, which `RequestIDMiddleware` populates, so no DRF dependency is introduced.)

### 7.6 `src/structlog_kit/apps.py`

```python
from django.apps import AppConfig


class StructlogKitConfig(AppConfig):
    name = "structlog_kit"
    verbose_name = "Structured Logging Kit"

    def ready(self) -> None:
        # Zero-config path: ensure structlog is configured even if the project
        # did not call build_logging_config() to populate settings.LOGGING.
        from .config import configure_structlog
        configure_structlog()
```

> **Timing caveat to document.** Django applies `settings.LOGGING` (via `dictConfig`) during
> settings load, *before* `AppConfig.ready()`. So:
> - **Mode B (explicit builder):** `LOGGING = build_logging_config()` in settings configures
>   *both* the stdlib handlers *and* structlog at settings-load time. Fully wired.
>   `apps.ready()` then no-ops (idempotent guard).
> - **Mode A (zero-config app):** if the project does **not** set `LOGGING`, `apps.ready()`
>   configures structlog, but **there are no stdlib handlers** unless the project also gives
>   Django a `LOGGING` dict. Therefore the README must tell zero-config users to *still* set
>   `LOGGING = build_logging_config()` (one line) to get file output — the AppConfig only
>   guarantees structlog's *pipeline* is configured, not that Django has handlers. In other
>   words: the truly "add one app and done" experience still needs the one-line `LOGGING`
>   assignment because Django owns handler config. Make this explicit in the README so the
>   two modes aren't misunderstood.

### 7.7 `src/structlog_kit/__init__.py`

```python
from .config import build_logging_config, configure_structlog

__all__ = ["build_logging_config", "configure_structlog"]
__version__ = "0.1.0"

default_app_config = "structlog_kit.apps.StructlogKitConfig"  # harmless on Django 4.2/5.x
```

---

## 8. `pyproject.toml`

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "django-structlog-kit"            # rename to your org convention
version = "0.1.0"
description = "Drop-in structured (structlog) logging for Django with request-scoped context and an optional DRF exception handler."
readme = "README.md"
requires-python = ">=3.11"
license = { text = "Proprietary" }
authors = [{ name = "Your Org" }]
dependencies = [
    "Django>=4.2",
    "structlog>=24.4",
]
classifiers = [
    "Private :: Do Not Upload",          # blocks accidental upload to public PyPI
    "Framework :: Django",
    "Framework :: Django :: 4.2",
    "Framework :: Django :: 5.0",
    "Programming Language :: Python :: 3.11",
]

[project.optional-dependencies]
dev = [
    "pytest>=8",
    "pytest-django>=4.8",
]

[tool.hatch.build.targets.wheel]
packages = ["src/structlog_kit"]

[tool.pytest.ini_options]
DJANGO_SETTINGS_MODULE = "tests.settings"
python_files = ["test_*.py"]
```

---

## 9. Wiring into a Django project

### Mode A — zero-config app (least boilerplate)

```python
# settings.py
INSTALLED_APPS = [
    # ...
    "structlog_kit",
]

# Still required for file output (Django owns handler config — see §7.6 caveat):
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

> **DRF:** the package deliberately does **not** set `EXCEPTION_HANDLER`. Keep using your own.
> If you want the `request_id` in API error responses, see §9.3.

### 9.3 README snippet — surface `request_id` from your *own* exception handler

The package never touches `REST_FRAMEWORK["EXCEPTION_HANDLER"]`. If a project wants the same
"client gets the request_id" behavior the origin project had, it adds these lines to the
handler it **already** has — no dependency on this package's internals, just structlog
contextvars that `RequestIDMiddleware` already populated:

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

That is the whole integration. Projects that also want the 4xx-warning / 5xx-error logging
split from the origin handler (§6.3) can copy that logic too, but it is optional and theirs
to own.

**Middleware placement — why after `AuthenticationMiddleware`:** `RequestIDMiddleware` reads
`request.user.email` on the way out to bind the `user` field. `request.user` is only
populated once `AuthenticationMiddleware` has run. Place `RequestIDMiddleware` **after** it.
(It still binds `request_id`/`path`/`method`/`client_ip` on the way in regardless of
position, but to capture `user` it must sit after auth.)

---

## 10. Server-side log rotation (logrotate)

The package intentionally does **not** rotate logs in-process. Rotation is the server's job.
The critical detail: a long-running Django/gunicorn process keeps the log file's file handle
open. If logrotate `mv`s the file and creates a new one, the process keeps writing to the
old (now-renamed) inode — the new file stays empty. Two correct fixes; the package defaults
to the first:

1. **`WatchedFileHandler` (default `HANDLER_CLASS`).** It checks the file's device/inode
   before each emit and reopens when they change — exactly the logrotate case. No signal
   needed. This is why it's the default instead of plain `FileHandler`.

2. **`copytruncate` in logrotate.** If you must keep plain `FileHandler`, tell logrotate to
   copy-then-truncate the existing file in place (a tiny race window can drop lines).

Sample `/etc/logrotate.d/<app>` for the `WatchedFileHandler` default:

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

> With `WatchedFileHandler` you do **not** need `copytruncate` and do **not** need to signal
> the app. Document both options in the README.

---

## 11. Log schema reference

Every emitted record (JSON mode) carries this shape. Not all keys appear on every line;
request-scoped keys appear only within a request handled by `RequestIDMiddleware`.

| Field | Source | Example |
|---|---|---|
| `event` | the log call's first arg | `"http.request"`, `"api_server_error"` |
| `level` | `add_log_level` | `"info"`, `"error"` |
| `timestamp` | `TimeStamper(iso, utc)` | `"2026-06-19T10:12:33.481Z"` |
| `location` | `combine_callsite` | `"/app/views.py:142"` |
| `func_name` | `CallsiteParameterAdder` | `"create"` |
| `request_id` | middleware (contextvar) | `"9f2c…"` |
| `path` / `method` | middleware | `"/api/x"` / `"POST"` |
| `client_ip` | middleware (`_client_ip`) | `"203.0.113.7"` |
| `user` | middleware / DRF handler | `"a@b.com"` or `null` |
| `status_code` / `duration_ms` | middleware (post-response) | `200` / `48.12` |
| `exc_type` / `exc_message` | `slim_exception` | `"ValidationError"` / `"…"` |
| `message` | `compose_message` (JSON mode) | `"http.request POST /api/x status_code=200 …"` |
| *(your fields)* | `EXTRA_FIELDS` / `EXTRA_PROCESSORS` | `"service": "billing-api"`, `"env": "prod"` |

**Which fields appear is project-controlled.** The optional rows above
(`request_id`…`func_name`) are kept only if listed in `FIELDS` (default: all). The protected
rows (`event`, `level`, `timestamp`, `message`) always appear. Anything a project adds via
`EXTRA_FIELDS`/`EXTRA_PROCESSORS` also always appears (never pruned). So a minimal install
might emit just `event/level/timestamp/message`, while a rich one adds tracing ids and
service metadata.

Sample JSON line (folded `message` included):

```json
{"event": "http.request", "level": "info", "timestamp": "2026-06-19T10:12:33.481Z",
 "request_id": "9f2c4e1a8b...", "path": "/api/courses", "method": "GET",
 "client_ip": "203.0.113.7", "user": "a@b.com", "status_code": 200,
 "duration_ms": 48.12, "location": "/app/main/middleware.py:119",
 "func_name": "__call__",
 "message": "http.request GET /api/courses status_code=200 duration_ms=48.12 user=a@b.com request_id=9f2c4e1a8b... location=/app/main/middleware.py:119 func_name=__call__"}
```

**JSON vs console:** in dev (`JSON_OUTPUT=False`) the `ConsoleRenderer` prints each key
inline with color and there is **no** folded `message` (it would be redundant) and
exceptions render as full tracebacks (`SLIM_EXCEPTIONS=False`).

---

## 12. Tests (pytest-django)

`tests/settings.py` — a minimal Django settings module: `DEBUG=False`, `BASE_DIR=<tmp>`,
`INSTALLED_APPS=["structlog_kit"]`, an in-memory SQLite db, `USE_TZ=True`, a dummy
`SECRET_KEY`, and `STRUCTLOG_KIT={"LOG_DIR": <tmp>}`.

Cover at least:

- **`test_conf.py`** — `get_options()` defaults: `json_output == (not DEBUG)`;
  `slim_exceptions`/`compose_message` track `JSON_OUTPUT` unless overridden; `DJANGO_LOG_LEVELS`
  merge keeps unspecified defaults; `APP_LOGGERS` flows through.
- **`test_config.py`** — `build_logging_config()` returns a dict that
  `logging.config.dictConfig()` accepts without error; the handler class matches
  `HANDLER_CLASS`; both `APP_LOGGERS` **and** `THIRD_PARTY_LOGGERS` appear in `loggers`;
  `configure_structlog()` is idempotent (call twice, assert structlog only configured once —
  spy or assert the module flag).
- **`test_processors.py`** — the new field machinery, tested directly on `event_dict`:
  - `make_prune_fields(["request_id"])` drops `path`/`user`/etc. but keeps `request_id`,
    `event`, and any non-optional key (e.g. a custom `trace_id`); `make_prune_fields(None)`
    is a no-op.
  - `make_bind_extra_fields({"service": "x"})` stamps `service` and does **not** clobber a
    key already present in the event dict (`setdefault` semantics).
  - end-to-end via `structlog.testing.capture_logs` or a `ConsoleRenderer` round-trip:
    with `FIELDS=["request_id"]` + `EXTRA_FIELDS={"env":"test"}`, a logged event keeps
    `request_id` + `env`, drops `path`, and the folded `message` excludes the pruned field.
- **`test_middleware.py`** — use Django `RequestFactory`; assert response carries
  `X-Request-ID`; assert an inbound `X-Request-ID` is echoed back; assert contextvars are
  cleared between requests (capture via `structlog.testing.capture_logs` or
  `structlog.contextvars.get_contextvars()` inside a fake `get_response`); assert
  `_client_ip` precedence: `X-Forwarded-For` (first hop) → `X-Real-IP` → `REMOTE_ADDR`.

Representative middleware test:

```python
from django.test import RequestFactory
from structlog_kit.middleware import RequestIDMiddleware


def test_request_id_roundtrip():
    rf = RequestFactory()
    mw = RequestIDMiddleware(lambda r: _FakeResponse())
    resp = mw(rf.get("/x", HTTP_X_REQUEST_ID="abc123"))
    assert resp["X-Request-ID"] == "abc123"


def test_client_ip_prefers_forwarded():
    rf = RequestFactory()
    req = rf.get("/x", HTTP_X_FORWARDED_FOR="1.1.1.1, 2.2.2.2", REMOTE_ADDR="9.9.9.9")
    assert RequestIDMiddleware._client_ip(req) == "1.1.1.1"
```

---

## 13. Adopt-it-back guide (make the origin project the first consumer)

Once the package exists, the original project should drop its three local files and depend on
the package — this is the best end-to-end validation:

1. `pip install` the package (Git URL) and add `structlog_kit` to `INSTALLED_APPS`.
2. In settings, replace `from main.logging import build_logging_config` with
   `from structlog_kit import build_logging_config`. Keep `LOGGING = build_logging_config()`.
3. Move the old per-logger config into the two keys: `STRUCTLOG_KIT["APP_LOGGERS"] =
   {"tw_lms": "DEBUG"}` and `STRUCTLOG_KIT["THIRD_PARTY_LOGGERS"] = {"apscheduler": "INFO",
   "weasyprint": "ERROR"}`.
4. Point `MIDDLEWARE` at `structlog_kit.middleware.RequestIDMiddleware` (keep its position
   after `AuthenticationMiddleware`). Keep `ContentSecurityMiddleware` where it is — it is
   **not** part of this package.
5. **Leave `main/exception_handler.py` and the DRF `EXCEPTION_HANDLER` setting as they are** —
   the package ships no handler. Arena's handler already does the `request_id` surfacing
   (§9.3), so nothing changes here.
6. Delete only `main/logging.py` and the `RequestIDMiddleware` class from
   `main/middleware.py`. **Keep** `main/exception_handler.py` (it's Arena's own handler).
7. Run the project's test suite; confirm `log/root.log` still fills with identical JSON.

---

## 14. Build & install (private)

```bash
# Build
python -m build            # produces dist/*.whl and *.tar.gz

# Install into a consuming project — pick one:
pip install git+https://github.com/<org>/django-structlog-kit.git@v0.1.0
pip install django-structlog-kit --index-url https://<your-private-index>/simple/
pip install ./django-structlog-kit          # local editable: pip install -e .
```

Version bumps: bump `__version__` in `__init__.py` and `version` in `pyproject.toml`
together; tag the repo (`vX.Y.Z`) so Git-URL installs can pin a tag. The
`Private :: Do Not Upload` classifier prevents `twine upload` to public PyPI.

---

## 15. Open items (decide before first build)

1. **Package name.** This spec uses `django-structlog-kit` / `structlog_kit` as placeholders.
   Rename consistently in: `pyproject.toml` (`name`, wheel `packages`), the `src/` directory,
   every import in the modules and tests, and the wiring snippets. Pick your org convention
   (e.g. `gh-django-logging` / `gh_logging`).
2. **Private index URL.** Decide Git-URL vs. private PyPI index and put the real URL in §14
   and the README.
3. **Console color in dev.** The original used `ConsoleRenderer(colors=False)`; this spec
   suggests `colors=True` for local dev. Pick one and document it.
4. **`USER_FIELD` option.** Decide whether to keep `user = request.user.email` hardcoded or
   make it a `STRUCTLOG_KIT["USER_FIELD"]` setting (default `"email"`).
```
