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
