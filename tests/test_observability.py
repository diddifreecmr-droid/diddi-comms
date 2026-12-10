import json
import logging

import pytest

from app_base.core.log_detail import CommsLogFormatter, redact_text
from app_base.core.metrics import increment, render_prometheus, reset_metrics, set_gauge
from app_base.core.observability.context import bind_request_id, reset_request_id


def test_redaction_removes_tokens_phone_numbers_and_sensitive_values() -> None:
    text = 'Authorization=Bearer abc.def.ghi phone=+237600000001 body="private message" client_secret=secret'

    redacted = redact_text(text)

    assert "abc.def.ghi" not in redacted
    assert "+237600000001" not in redacted
    assert "private message" not in redacted
    assert "client_secret=secret" not in redacted


def test_json_formatter_keeps_only_safe_structured_context() -> None:
    record = logging.LogRecord(
        name="diddicomms.test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="failed Bearer token-value",
        args=(),
        exc_info=None,
    )
    record.body = "must-not-appear"
    record.conversation_id = "conv-1"
    token = bind_request_id("request-1")  # the id comes from the context, not from `extra=`
    try:
        payload = json.loads(CommsLogFormatter({"service.name": "diddicomms"}).format(record))
    finally:
        reset_request_id(token)

    assert payload["request_id"] == "request-1"
    assert "token-value" not in payload["message"]
    assert "body" not in json.dumps(payload["attributes"])
    assert payload["attributes"]["conversation_id"] == "conv-1"  # this repo's safe extra is kept


def test_phone_numbers_are_redacted_in_the_message() -> None:
    record = logging.LogRecord("diddicomms.test", logging.INFO, __file__, 1, "called +237600000001", (), None)

    payload = json.loads(CommsLogFormatter({"service.name": "diddicomms"}).format(record))

    assert "+237600000001" not in payload["message"]


def test_json_formatter_includes_redacted_exception_details() -> None:
    try:
        raise ConnectionError("redis://host:6379 refused client_secret=secret")
    except ConnectionError:
        record = logging.LogRecord(
            name="diddicomms.worker",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="worker_loop_failed",
            args=(),
            exc_info=__import__("sys").exc_info(),
        )
        record.worker_phase = "ensure_support_group"

    payload = json.loads(CommsLogFormatter({"service.name": "diddicomms"}).format(record))

    assert payload["attributes"]["worker_phase"] == "ensure_support_group"
    assert payload["attributes"]["error.type"] == "ConnectionError"
    assert "client_secret=secret" not in payload["attributes"]["error.message"]


def test_prometheus_renderer_distinguishes_counters_and_gauges() -> None:
    reset_metrics()
    increment("test_events_total", {"outcome": "ok"})
    set_gauge("test_queue_depth", 7)

    rendered = render_prometheus()

    assert "# TYPE test_events_total counter" in rendered
    assert 'test_events_total{outcome="ok"} 1' in rendered
    assert "# TYPE test_queue_depth gauge" in rendered
    assert "test_queue_depth 7" in rendered


def test_metric_name_cannot_change_type() -> None:
    reset_metrics()
    increment("test_collision")

    with pytest.raises(ValueError, match="already registered"):
        set_gauge("test_collision", 1)

