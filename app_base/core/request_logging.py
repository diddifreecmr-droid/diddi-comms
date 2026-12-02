from __future__ import annotations

import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app_base.core.metrics import record_http_request
from app_base.core.request_context import bind_request_id, reset_request_id, valid_request_id

logger = logging.getLogger("diddicomms.http")


def incoming_request_id(request: Request) -> str:
    """X-Request-ID if valid; X-Correlation-ID only when X-Request-ID is absent; else a new id."""
    header = request.headers.get("X-Request-ID")
    if header is None:
        header = request.headers.get("X-Correlation-ID")
    return valid_request_id(header) or uuid.uuid4().hex


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    return getattr(route, "path", None) or "unmatched"


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        request_id = incoming_request_id(request)
        request.state.request_id = request_id
        token = bind_request_id(request_id)
        started = time.perf_counter()
        try:
            try:
                response = await call_next(request)
            except Exception:
                self._access_line("http.request.failed", request, 500, started)
                raise
            duration_ms = (time.perf_counter() - started) * 1000
            response.headers["X-Request-ID"] = request_id
            record_http_request(
                method=request.method,
                path=request.scope.get("path", request.url.path),
                status_code=response.status_code,
                duration_ms=duration_ms,
            )
            self._access_line("http.request.completed", request, response.status_code, started)
            return response
        finally:
            reset_request_id(token)

    @staticmethod
    def _access_line(event: str, request: Request, status_code: int, started: float) -> None:
        logger.log(
            logging.ERROR if status_code >= 500 else logging.INFO,
            event,
            extra={
                "event": event,
                "http_method": request.method,
                "http_route": _route_template(request),
                "http_status_code": status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 3),
            },
        )
