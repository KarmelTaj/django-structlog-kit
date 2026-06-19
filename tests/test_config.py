import logging.config

from django.test import override_settings

from structlog_kit import config


def test_build_logging_config_is_dictconfig_compatible():
    cfg = config.build_logging_config()
    # Should not raise.
    logging.config.dictConfig(cfg)
    assert cfg["version"] == 1
    assert "root_handler" in cfg["handlers"]


def test_handler_class_matches_default():
    cfg = config.build_logging_config()
    assert cfg["handlers"]["root_handler"]["class"] == "logging.handlers.WatchedFileHandler"


@override_settings(STRUCTLOG_KIT={
    "HANDLER_CLASS": "logging.FileHandler",
    "HANDLER_OPTIONS": {"delay": True},
})
def test_handler_class_and_options_override():
    cfg = config.build_logging_config()
    handler = cfg["handlers"]["root_handler"]
    assert handler["class"] == "logging.FileHandler"
    assert handler["delay"] is True


@override_settings(STRUCTLOG_KIT={
    "APP_LOGGERS": {"myapp": "DEBUG"},
    "THIRD_PARTY_LOGGERS": {"celery": "INFO"},
})
def test_app_and_third_party_loggers_present():
    cfg = config.build_logging_config()
    loggers = cfg["loggers"]
    assert loggers["myapp"]["level"] == "DEBUG"
    assert loggers["celery"]["level"] == "INFO"
    assert loggers["myapp"]["handlers"] == ["root_handler"]


def test_django_server_silenced_with_empty_handlers():
    cfg = config.build_logging_config()
    assert cfg["loggers"]["django.server"]["handlers"] == []


def test_configure_structlog_is_idempotent(monkeypatch):
    # Reset the guard, then count structlog.configure calls.
    monkeypatch.setattr(config, "_STRUCTLOG_CONFIGURED", False)

    calls = {"n": 0}
    real_configure = config.structlog.configure

    def counting_configure(*args, **kwargs):
        calls["n"] += 1
        return real_configure(*args, **kwargs)

    monkeypatch.setattr(config.structlog, "configure", counting_configure)

    config.configure_structlog()
    config.configure_structlog()

    assert calls["n"] == 1
    assert config._STRUCTLOG_CONFIGURED is True
