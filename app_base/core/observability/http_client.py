"""P4: every httpx client sends `X-Request-ID`, tracing on or off.

The hook is installed on the `send` method of `httpx.Client` / `httpx.AsyncClient`, so it
also covers clients created before `install_request_id_propagation()` ran (module-level
clients). `traceparent` is added by the httpx instrumentation when tracing is on.
"""

from __future__ import annotations

from typing import Any

import httpx

from app_base.core.observability.context import get_request_id, new_request_id

_MARK = "_diddi_request_id_hook"


def _propagate_to(url: httpx.URL) -> bool:
    """Decision D9: send the ids to every host for now. A later allow-list of internal
    DIDDI hosts goes here, in this one place."""
    return True


def add_request_id_header(request: httpx.Request) -> None:
    """Keep a header the caller set; else the bound id; else a fresh id."""
    if "x-request-id" in request.headers or not _propagate_to(request.url):
        return
    request.headers["X-Request-ID"] = get_request_id() or new_request_id()


def install_request_id_propagation() -> None:
    """Idempotent: patch `send` once per class."""
    if getattr(httpx.Client, _MARK, False):
        return
    sync_send = httpx.Client.send
    async_send = httpx.AsyncClient.send

    def send(self: httpx.Client, request: httpx.Request, **kwargs: Any) -> httpx.Response:
        add_request_id_header(request)
        return sync_send(self, request, **kwargs)

    async def asend(
        self: httpx.AsyncClient, request: httpx.Request, **kwargs: Any
    ) -> httpx.Response:
        add_request_id_header(request)
        return await async_send(self, request, **kwargs)

    httpx.Client.send = send  # type: ignore[method-assign]
    httpx.AsyncClient.send = asend  # type: ignore[method-assign]
    setattr(httpx.Client, _MARK, True)
