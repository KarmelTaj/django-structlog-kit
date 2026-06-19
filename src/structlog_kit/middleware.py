"""Request-scoped context binding for structlog."""
from __future__ import annotations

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
