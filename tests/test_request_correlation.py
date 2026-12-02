import json
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app_base.core.observability import JsonRedactingFormatter
from app_base.core.request_context import current_request_id
from app_base.core.request_logging import RequestLoggingMiddleware

pytestmark = pytest.mark.unit


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestLoggingMiddleware)

    @app.get("/things/{thing_id}")
    async def thing(thing_id: str) -> dict:
        logging.getLogger("diddicomms.test").warning("inside handler")
        return {"request_id": current_request_id()}

    return app


def test_valid_request_id_is_kept_and_returned() -> None:
    response = TestClient(_app()).get("/things/1", headers={"X-Request-ID": "web-abc_1.2"})
    assert response.headers["X-Request-ID"] == "web-abc_1.2"
    assert response.json()["request_id"] == "web-abc_1.2"


def test_invalid_request_id_is_replaced() -> None:
    response = TestClient(_app()).get("/things/1", headers={"X-Request-ID": "bad id!"})
    assert response.headers["X-Request-ID"] != "bad id!"


def test_correlation_alias_only_when_request_id_absent() -> None:
    client = TestClient(_app())
    assert client.get("/things/1", headers={"X-Correlation-ID": "corr-1"}).headers["X-Request-ID"] == "corr-1"
    both = client.get("/things/1", headers={"X-Request-ID": "req-1", "X-Correlation-ID": "corr-1"})
    assert both.headers["X-Request-ID"] == "req-1"


def test_context_is_reset_after_request() -> None:
    TestClient(_app()).get("/things/1", headers={"X-Request-ID": "req-2"})
    assert current_request_id() is None


class _Capture(logging.Handler):
    """Formats at emit time, like the real stdout handler (ids come from the ContextVar)."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.setFormatter(JsonRedactingFormatter())
        self.lines: dict[str, dict] = {}

    def emit(self, record: logging.LogRecord) -> None:
        self.lines[record.getMessage()] = json.loads(self.format(record))


def test_ids_on_every_log_line_and_access_line() -> None:
    capture = _Capture()
    root = logging.getLogger()
    root.addHandler(capture)
    previous = root.level
    root.setLevel(logging.INFO)
    try:
        TestClient(_app()).get("/things/42", headers={"X-Request-ID": "req-3"})
    finally:
        root.removeHandler(capture)
        root.setLevel(previous)
    assert capture.lines["inside handler"]["request_id"] == "req-3"
    access = capture.lines["http.request.completed"]
    assert access["request_id"] == "req-3"
    assert access["http_route"] == "/things/{thing_id}"
    assert access["http_status_code"] == "200"
    assert access["level"] == "info" and access["event"] == "http.request.completed"
    assert "/things/42" not in json.dumps(access)
