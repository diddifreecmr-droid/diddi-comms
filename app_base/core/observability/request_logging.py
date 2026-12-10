"""P1: pure ASGI middleware. Reads, validates and returns the request id; one SERVER span;
one access line per request (`http.request.completed` / `http.request.failed`)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI
from opentelemetry import trace
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app_base.core.observability.context import bind_request_id, new_request_id, reset_request_id
from app_base.core.observability.tracing import extract

logger = logging.getLogger("svc.http")
_tracer = trace.get_tracer("svc.http")
_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})


class RequestLoggingMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        request_id = new_request_id(headers.get("x-request-id"), headers.get("x-correlation-id"))
        token = bind_request_id(request_id)
        method = scope.get("method", "GET")
        method = method if method in _METHODS else "OTHER"
        state: dict[str, Any] = {"status": 500, "failed": False}
        started = time.perf_counter()

        async def observed_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                state["status"] = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            with _tracer.start_as_current_span(
                "HTTP",
                context=extract(dict(headers)),
                kind=trace.SpanKind.SERVER,
                record_exception=False,
                set_status_on_exception=False,
            ) as span:
                try:
                    await self.app(scope, receive, observed_send)
                except BaseException:
                    state["failed"] = True
                    raise
                finally:
                    self._finish(span, scope, method, state, started)
        finally:
            reset_request_id(token)

    @staticmethod
    def _finish(
        span: trace.Span, scope: Scope, method: str, state: dict[str, Any], started: float
    ) -> None:
        route = getattr(scope.get("route"), "path", "/_unmatched")
        status = state["status"]
        failed = state["failed"] or status >= 500
        span.update_name(f"{method} {route}")
        span.set_attribute("http.route", route)
        span.set_attribute("http.request.method", method)
        span.set_attribute("http.response.status_code", status)
        if failed:
            span.set_status(trace.StatusCode.ERROR)
        event = "http.request.failed" if failed else "http.request.completed"
        logger.log(
            logging.ERROR if failed else logging.INFO,
            event,
            extra={
                "event": event,
                "method": method,
                "route": route,
                "status_code": status,
                "duration_ms": round((time.perf_counter() - started) * 1000, 3),
            },
        )


def install_request_middleware(app: FastAPI) -> None:
    """Put the middleware OUTSIDE Starlette's ServerErrorMiddleware, so the 500 built for a
    crash also carries `X-Request-ID`, and the app's own exception handlers still run."""
    if getattr(app, "_request_middleware_installed", False):
        return
    build: Callable[[], ASGIApp] = app.build_middleware_stack
    app.build_middleware_stack = lambda: RequestLoggingMiddleware(build())  # type: ignore[method-assign]
    app._request_middleware_installed = True  # type: ignore[attr-defined]
