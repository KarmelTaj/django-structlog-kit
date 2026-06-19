from structlog_kit import processors


def test_prune_fields_drops_deselected_optional_keeps_rest():
    prune = processors.make_prune_fields(["request_id"])
    event = {
        "event": "hi",
        "request_id": "abc",
        "path": "/x",
        "user": "a@b.com",
        "trace_id": "t-1",   # non-optional custom field — must survive
    }
    out = prune(None, None, dict(event))
    assert out["request_id"] == "abc"
    assert out["event"] == "hi"
    assert out["trace_id"] == "t-1"
    assert "path" not in out
    assert "user" not in out


def test_prune_fields_none_is_noop():
    prune = processors.make_prune_fields(None)
    event = {"event": "hi", "path": "/x", "user": "a@b.com"}
    out = prune(None, None, dict(event))
    assert out == event


def test_prune_fields_nonoptional_name_has_no_effect():
    # Listing a non-optional name doesn't accidentally prune optional ones beyond the set.
    prune = processors.make_prune_fields(["trace_id"])
    event = {"event": "hi", "request_id": "abc", "trace_id": "t"}
    out = prune(None, None, dict(event))
    assert "request_id" not in out      # not allowlisted → dropped
    assert out["trace_id"] == "t"       # protected
    assert out["event"] == "hi"


def test_bind_extra_fields_stamps_values():
    bind = processors.make_bind_extra_fields({"service": "x", "env": "prod"})
    out = bind(None, None, {"event": "hi"})
    assert out["service"] == "x"
    assert out["env"] == "prod"


def test_bind_extra_fields_setdefault_does_not_clobber():
    bind = processors.make_bind_extra_fields({"service": "default"})
    out = bind(None, None, {"event": "hi", "service": "per-call"})
    assert out["service"] == "per-call"


def test_bind_extra_fields_empty_is_noop():
    bind = processors.make_bind_extra_fields({})
    event = {"event": "hi"}
    assert bind(None, None, dict(event)) == event


def test_slim_exception_from_exception_instance():
    exc = ValueError("boom")
    out = processors.slim_exception(None, None, {"event": "e", "exc_info": exc})
    assert out["exc_type"] == "ValueError"
    assert out["exc_message"] == "boom"
    assert "exc_info" not in out


def test_combine_callsite_merges_path_and_line():
    out = processors.combine_callsite(None, None, {"pathname": "/a/b.py", "lineno": 42})
    assert out["location"] == "/a/b.py:42"
    assert "pathname" not in out and "lineno" not in out


def test_compose_message_orders_priority_first():
    compose = processors.make_compose_message()
    out = compose(None, None, {
        "event": "http.request",
        "user": "a@b.com",
        "method": "GET",
        "status_code": 200,
    })
    # method/status_code come before user per DEFAULT_MESSAGE_PRIORITY.
    assert out["message"] == "http.request method=GET status_code=200 user=a@b.com"


def test_end_to_end_prune_and_extra_via_capture_logs():
    """FIELDS=['request_id'] + EXTRA_FIELDS keeps request_id + env, drops path,
    and the folded message excludes the pruned field."""
    bind = processors.make_bind_extra_fields({"env": "test"})
    prune = processors.make_prune_fields(["request_id"])
    compose = processors.make_compose_message()

    event = {"event": "evt", "request_id": "r1", "path": "/x", "env_override": None}
    out = bind(None, None, event)
    out = prune(None, None, out)
    out = compose(None, None, out)

    assert out["request_id"] == "r1"
    assert out["env"] == "test"
    assert "path" not in out
    assert "path" not in out["message"]
    assert "request_id=r1" in out["message"]
    assert "env=test" in out["message"]
