import structlog
from django.http import HttpResponse
from django.test import RequestFactory

from structlog_kit.middleware import RequestIDMiddleware


def _ok(request):
    return HttpResponse("ok")


def test_request_id_generated_and_returned():
    rf = RequestFactory()
    mw = RequestIDMiddleware(_ok)
    resp = mw(rf.get("/x"))
    assert resp["X-Request-ID"]            # a generated hex id
    assert len(resp["X-Request-ID"]) == 32


def test_request_id_roundtrip():
    rf = RequestFactory()
    mw = RequestIDMiddleware(_ok)
    resp = mw(rf.get("/x", HTTP_X_REQUEST_ID="abc123"))
    assert resp["X-Request-ID"] == "abc123"


def test_contextvars_cleared_between_requests():
    rf = RequestFactory()
    seen = {}

    def capture(request):
        seen.update(structlog.contextvars.get_contextvars())
        return HttpResponse("ok")

    mw = RequestIDMiddleware(capture)

    mw(rf.get("/first", HTTP_X_REQUEST_ID="first-id"))
    assert seen["request_id"] == "first-id"
    assert seen["path"] == "/first"

    seen.clear()
    mw(rf.get("/second", HTTP_X_REQUEST_ID="second-id"))
    # Fresh binding — no leakage of the first request's id/path.
    assert seen["request_id"] == "second-id"
    assert seen["path"] == "/second"


def test_client_ip_prefers_forwarded():
    rf = RequestFactory()
    req = rf.get("/x", HTTP_X_FORWARDED_FOR="1.1.1.1, 2.2.2.2", REMOTE_ADDR="9.9.9.9")
    assert RequestIDMiddleware._client_ip(req) == "1.1.1.1"


def test_client_ip_falls_back_to_real_ip():
    rf = RequestFactory()
    req = rf.get("/x", HTTP_X_REAL_IP="5.5.5.5", REMOTE_ADDR="9.9.9.9")
    assert RequestIDMiddleware._client_ip(req) == "5.5.5.5"


def test_client_ip_falls_back_to_remote_addr():
    rf = RequestFactory()
    req = rf.get("/x", REMOTE_ADDR="9.9.9.9")
    assert RequestIDMiddleware._client_ip(req) == "9.9.9.9"
