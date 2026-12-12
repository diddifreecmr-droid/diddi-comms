"""Ticket 498: identity attributes and OTLP logs (standard 2.3.1 wiring test with a memory exporter)."""

from __future__ import annotations

import logging

import pytest
from opentelemetry.sdk._logs.export import InMemoryLogExporter

from app_base.core import telemetry
from app_base.core.log_detail import CommsLogFormatter


@pytest.fixture
def exporter(monkeypatch):
    memory = InMemoryLogExporter()
    _MEMORY[:] = [memory]
    monkeypatch.setattr(telemetry, "OTLPLogExporter", lambda **kwargs: memory)
    monkeypatch.setenv("OTEL_LOGS_ENABLED", "true")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://otel.example.test/otlp/diddicomms/")
    telemetry.stop_otlp_logs()
    yield memory
    telemetry.stop_otlp_logs()


def _start() -> None:
    resource = telemetry.identity("api", "staging")
    assert telemetry.start_otlp_logs(resource)
    telemetry._state["provider"].force_flush(2000)  # noqa: SLF001
    _MEMORY[0].clear()  # drop the "otlp_logs_started" line


_MEMORY: list = []


def _records(exporter: InMemoryLogExporter):
    telemetry._state["provider"].force_flush(2000)  # noqa: SLF001
    return exporter.get_finished_logs()


def test_logs_endpoint_is_off_unless_enabled_and_has_a_url(monkeypatch):
    monkeypatch.delenv("OTEL_LOGS_ENABLED", raising=False)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://x.test/otlp/s")
    assert telemetry.logs_endpoint() == ""
    monkeypatch.setenv("OTEL_LOGS_ENABLED", "true")
    assert telemetry.logs_endpoint() == "https://x.test/otlp/s/v1/logs"
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "https://y.test/full/v1/logs")
    assert telemetry.logs_endpoint() == "https://y.test/full/v1/logs"
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT")
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    assert telemetry.logs_endpoint() == ""


def test_identity_has_the_standard_attributes(monkeypatch):
    monkeypatch.setenv("DEPLOYMENT_ID", "diddicomms-staging")
    monkeypatch.setenv("SERVICE_VERSION", "abc123")
    value = telemetry.identity("worker", "staging")
    assert value["service.namespace"] == "diddi"
    assert value["service.name"] == "diddicomms"
    assert value["diddi.component"] == "worker"
    assert value["diddi.deployment.id"] == "diddicomms-staging"
    assert value["service.version"] == "abc123"
    assert value["deployment.environment.name"] == "staging"
    assert value["service.instance.id"]


def test_apply_identity_feeds_the_tracer_resource(monkeypatch):
    monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", "team=x")
    telemetry.apply_identity("api", "staging")
    import os

    attrs = os.environ["OTEL_RESOURCE_ATTRIBUTES"]
    assert attrs.startswith("team=x,") and "diddi.component=api" in attrs
    assert "service.name=" not in attrs  # the skeleton passes service.name to Resource.create


def test_a_log_through_the_real_logger_is_exported_once_and_redacted(exporter):
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    _start()
    log = logging.getLogger("app_base.modules.conversations.application")
    log.info("task_access_denied for +237612345678 body=secret-text", extra={"reason": "NOT_PARTICIPANT"})
    log.warning("plain text message")
    records = _records(exporter)
    bodies = [r.log_record.body for r in records]
    assert len(bodies) == 2
    first = records[0].log_record
    assert "+237612345678" not in str(first.body) and "secret-text" not in str(first.body)
    assert first.attributes["reason"] == "NOT_PARTICIPANT"
    assert records[1].log_record.body == "plain text message"
    assert records[0].resource.attributes["diddi.component"] == "api"
    assert records[0].resource.attributes["service.name"] == "diddicomms"


def test_unsafe_extra_fields_and_exporter_logs_are_not_exported(exporter):
    logging.getLogger().setLevel(logging.INFO)
    _start()
    logging.getLogger("x").info("m", extra={"phone": "+237612345678", "reason": "ok"})
    logging.getLogger("opentelemetry.sdk._shared_internal").error("exporter failed")
    logging.getLogger("urllib3.connectionpool").warning("retry")
    records = _records(exporter)
    assert len(records) == 1
    assert "phone" not in records[0].log_record.attributes


def test_start_is_idempotent(exporter):
    _start()
    first = telemetry._state["provider"]  # noqa: SLF001
    assert telemetry.start_otlp_logs(telemetry.identity("api", "staging"))
    assert telemetry._state["provider"] is first  # noqa: SLF001
    handlers = [h for h in logging.getLogger().handlers if h.get_name() == telemetry.HANDLER_NAME]
    assert len(handlers) == 1


def test_formatter_type_is_the_redacting_one():
    assert issubclass(CommsLogFormatter, logging.Formatter)
