"""Observability standard v2 (ticket 498): service identity and OTLP logs.

`app_base/core/observability/` (copied from the skeleton) already exports traces. This file adds
what the standard asks and the skeleton does not do: the identity attributes (section 3) and the
OTLP HTTP/protobuf export of logs (section 2). Nothing here reads a secret value: the exporter
reads `OTEL_EXPORTER_OTLP_HEADERS` itself.

Env: `OTEL_LOGS_ENABLED=true` and a logs URL (`OTEL_EXPORTER_OTLP_LOGS_ENDPOINT`, full URL, or
`OTEL_EXPORTER_OTLP_ENDPOINT` + `/v1/logs`). Missing either = no log export.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any
from uuid import uuid4

from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.resources import Resource

from app_base.core.log_detail import CommsLogFormatter

logger = logging.getLogger(__name__)
SERVICE_NAME = "diddicomms"
HANDLER_NAME = "diddi.otlp"
_NEVER_EXPORT = ("opentelemetry", "urllib3", "requests")  # no loop: the exporter's own logs stay local
_state: dict[str, Any] = {"provider": None}
_guard = threading.local()


def identity(component: str, environment: str) -> dict[str, str]:
    """Resource attributes of standard section 3 (`diddi.observability.version` is left out until
    the standard says the contract is validated for this module)."""
    attributes = {
        "service.namespace": "diddi",
        "service.name": SERVICE_NAME,
        "service.version": os.getenv("SERVICE_VERSION", "").strip() or "unknown",
        "service.instance.id": uuid4().hex,
        "deployment.environment.name": environment,
        "diddi.component": component,
        "service.component": component,
    }
    deployment_id = os.getenv("DEPLOYMENT_ID", "").strip()
    if deployment_id:
        attributes["diddi.deployment.id"] = deployment_id
    return attributes


def apply_identity(component: str, environment: str) -> dict[str, str]:
    """Call BEFORE `setup_observability`: the tracer's `Resource.create` merges this env var, so
    spans carry the same identity as logs without editing the copied skeleton."""
    attributes = identity(component, environment)
    # The skeleton sets these four itself and its explicit values win over the env var.
    set_by_skeleton = {"service.name", "service.version", "deployment.environment.name", "service.component"}
    extra = ",".join(f"{key}={value}" for key, value in attributes.items() if key not in set_by_skeleton)
    current = os.getenv("OTEL_RESOURCE_ATTRIBUTES", "").strip()
    os.environ["OTEL_RESOURCE_ATTRIBUTES"] = f"{current},{extra}" if current else extra
    return attributes


def logs_endpoint() -> str:
    """Full URL of the logs route, or "" when export is off."""
    if os.getenv("OTEL_LOGS_ENABLED", "").strip().lower() != "true":
        return ""
    specific = os.getenv("OTEL_EXPORTER_OTLP_LOGS_ENDPOINT", "").strip()
    if specific:
        return specific
    base = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip().rstrip("/")
    return f"{base}/v1/logs" if base else ""


class _RedactedHandler(LoggingHandler):
    """Sends what the stdout JSON formatter would print (redacted message and the safe attributes
    only), never the raw record: phone numbers, bodies and tokens do not leave the process."""

    def __init__(self, formatter: CommsLogFormatter, provider: LoggerProvider) -> None:
        super().__init__(level=logging.NOTSET, logger_provider=provider)
        self._formatter = formatter
        self.set_name(HANDLER_NAME)

    def emit(self, record: logging.LogRecord) -> None:
        if record.name.startswith(_NEVER_EXPORT) or getattr(_guard, "busy", False):
            return
        _guard.busy = True
        try:
            payload = self._formatter._payload(record)  # noqa: SLF001 - same redaction as stdout
            fields: dict[str, Any] = {"event": payload["event"], **payload["attributes"]}
            if payload.get("request_id"):
                fields["request_id"] = payload["request_id"]
            clean = logging.makeLogRecord(
                {
                    "name": record.name,
                    "levelno": record.levelno,
                    "levelname": record.levelname,
                    "msg": payload["message"],
                    "args": None,
                    "created": record.created,
                    **fields,
                }
            )
            super().emit(clean)
        except Exception:  # logging never breaks business code
            self.handleError(record)
        finally:
            _guard.busy = False


def start_otlp_logs(resource: dict[str, str]) -> bool:
    """Attach the OTLP log handler to the root logger. Idempotent. False when export is off."""
    endpoint = logs_endpoint()
    if not endpoint or _state["provider"] is not None:
        return _state["provider"] is not None
    provider = LoggerProvider(resource=Resource.create(resource), shutdown_on_exit=False)
    provider.add_log_record_processor(
        BatchLogRecordProcessor(
            OTLPLogExporter(endpoint=endpoint, timeout=5),
            schedule_delay_millis=5000,
            export_timeout_millis=5000,
            max_queue_size=2048,
        )
    )
    root = logging.getLogger()
    root.handlers = [h for h in root.handlers if h.get_name() != HANDLER_NAME]
    root.addHandler(_RedactedHandler(CommsLogFormatter(resource), provider))
    _state["provider"] = provider
    logger.info("otlp_logs_started")
    return True


def stop_otlp_logs() -> None:
    provider = _state["provider"]
    if provider is None:
        return
    _state["provider"] = None
    root = logging.getLogger()
    root.handlers = [h for h in root.handlers if h.get_name() != HANDLER_NAME]
    provider.force_flush(4500)
    provider.shutdown()
