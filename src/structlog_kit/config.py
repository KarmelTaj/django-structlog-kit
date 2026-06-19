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
        else structlog.dev.ConsoleRenderer(colors=False)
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
