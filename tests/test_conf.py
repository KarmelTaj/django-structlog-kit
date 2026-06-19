from django.test import override_settings

from structlog_kit import conf


def test_json_output_tracks_debug():
    # tests/settings has DEBUG=False → json_output is True.
    opts = conf.get_options()
    assert opts["json_output"] is True


def test_slim_and_compose_track_json_output_by_default():
    opts = conf.get_options()
    assert opts["slim_exceptions"] == opts["json_output"]
    assert opts["compose_message"] == opts["json_output"]


@override_settings(STRUCTLOG_KIT={"JSON_OUTPUT": False})
def test_slim_and_compose_follow_explicit_json_output():
    opts = conf.get_options()
    assert opts["json_output"] is False
    assert opts["slim_exceptions"] is False
    assert opts["compose_message"] is False


@override_settings(STRUCTLOG_KIT={"JSON_OUTPUT": True, "COMPOSE_MESSAGE": False})
def test_compose_can_be_overridden_independently():
    opts = conf.get_options()
    assert opts["json_output"] is True
    assert opts["slim_exceptions"] is True       # still tracks json_output
    assert opts["compose_message"] is False      # explicit override wins


@override_settings(STRUCTLOG_KIT={"DJANGO_LOG_LEVELS": {"django.db.backends": "DEBUG"}})
def test_django_log_levels_merge_keeps_defaults():
    opts = conf.get_options()
    levels = opts["django_log_levels"]
    assert levels["django.db.backends"] == "DEBUG"   # overridden
    assert levels["django"] == "INFO"                # default preserved
    assert levels["django.server"] == "CRITICAL"     # default preserved


@override_settings(STRUCTLOG_KIT={"APP_LOGGERS": {"myapp": "DEBUG"}})
def test_app_loggers_flow_through():
    opts = conf.get_options()
    assert opts["app_loggers"] == {"myapp": "DEBUG"}


@override_settings(STRUCTLOG_KIT={})
def test_defaults_when_dict_empty():
    opts = conf.get_options()
    assert opts["level"] == "INFO"
    assert opts["log_file"] == "root.log"
    assert opts["handler_class"] == "logging.handlers.WatchedFileHandler"
    assert opts["fields"] is None
    assert opts["extra_fields"] == {}
    assert opts["extra_processors"] == []
