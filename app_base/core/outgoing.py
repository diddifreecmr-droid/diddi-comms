"""Outgoing-call correlation (standard section 10, piece P4).

One place adds the request id to every outgoing httpx call, even with tracing off.
`traceparent` is added by the OpenTelemetry httpx instrumentation when tracing is on.
D9: ids go to every host for now. To restrict them later, edit `should_send_ids` only.
"""

from __future__ import annotations

import httpx

from app_base.core.request_context import current_request_id


def should_send_ids(url: httpx.URL) -> bool:  # noqa: ARG001 - allow-list of internal hosts goes here later
    return True


async def add_correlation_headers(request: httpx.Request) -> None:
    request_id = current_request_id()
    if request_id and should_send_ids(request.url) and "X-Request-ID" not in request.headers:
        request.headers["X-Request-ID"] = request_id


def correlation_event_hooks() -> dict[str, list]:
    """Pass as `httpx.AsyncClient(event_hooks=correlation_event_hooks())`."""
    return {"request": [add_correlation_headers]}
