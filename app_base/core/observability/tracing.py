"""P6: OTLP tracing. Off when no endpoint. Standard `OTEL_*` names only.

Env vars read: `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` / `OTEL_EXPORTER_OTLP_ENDPOINT` (empty =
off), `OTEL_TRACES_SAMPLER_ARG`; the exporter itself reads `OTEL_EXPORTER_OTLP_HEADERS`,
`..._CERTIFICATE`, `..._TIMEOUT`; `Resource.create` merges `OTEL_RESOURCE_ATTRIBUTES`.
"""

from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

from opentelemetry import trace
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanLimits, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

PROPAGATOR = TraceContextTextMapPropagator()  # W3C only, no baggage.
ALLOWED_SPAN_ATTRIBUTES = frozenset(
    {
        "http.request.method",
        "http.response.status_code",
        "http.route",
        "messaging.attempt",
        "job.type",
    }
)
_provider: TracerProvider | None = None


def extract(carrier: dict[str, str]) -> Context:
    """Read a W3C traceparent into an empty context. Bad values are ignored, never invented."""
    return PROPAGATOR.extract(carrier=carrier, context=Context())


def current_trace_fields() -> dict[str, str]:
    span_context = trace.get_current_span().get_span_context()
    if not span_context.is_valid:
        return {}
    return {
        "trace_id": format(span_context.trace_id, "032x"),
        "span_id": format(span_context.span_id, "016x"),
    }


def otlp_endpoint() -> str:
    specific = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "").strip()
    generic = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if not specific and not generic:
        return ""
    endpoint = specific or generic.rstrip("/") + "/v1/traces"
    parsed = urlparse(endpoint)
    if not parsed.hostname or parsed.username or parsed.password or parsed.query:
        raise ValueError("OTLP endpoint must have a host and no credentials or query")
    return endpoint


def sampling_ratio(environment: str) -> float:
    """ParentBased 10 % in production, 100 % elsewhere; `OTEL_TRACES_SAMPLER_ARG` overrides."""
    raw = os.getenv("OTEL_TRACES_SAMPLER_ARG", "").strip()
    if raw:
        try:
            return min(max(float(raw), 0.0), 1.0)
        except ValueError:
            pass
    return 0.1 if environment.lower() in {"production", "prod"} else 1.0


class SafeBatchProcessor(BatchSpanProcessor):
    """Export only allow-listed attributes: no URL, query, header, SQL or exception text."""

    def on_end(self, span: ReadableSpan) -> None:
        if not span.context.trace_flags.sampled:
            return
        attributes = {
            key: value
            for key, value in (span.attributes or {}).items()
            if key in ALLOWED_SPAN_ATTRIBUTES
        }
        safe = ReadableSpan(
            name=span.name[:160],
            context=span.context,
            parent=span.parent,
            resource=span.resource,
            attributes=attributes,
            events=(),
            links=span.links,
            kind=span.kind,
            status=trace.Status(span.status.status_code),
            start_time=span.start_time,
            end_time=span.end_time,
            instrumentation_scope=span.instrumentation_scope,
        )
        super().on_end(safe)


def configure_tracing(
    resource: dict[str, Any], environment: str, *, exporter: SpanExporter | None = None
) -> TracerProvider | None:
    """Start tracing when an endpoint (or a test exporter) is given. Idempotent."""
    global _provider
    if _provider is not None:
        return _provider
    endpoint = "" if exporter is not None else otlp_endpoint()
    if exporter is None and not endpoint:
        return None
    provider = TracerProvider(
        shutdown_on_exit=False,
        resource=Resource.create(resource),
        span_limits=SpanLimits(max_attributes=32, max_events=0, max_links=8),
        sampler=ParentBased(TraceIdRatioBased(sampling_ratio(environment))),
    )
    provider.add_span_processor(
        SafeBatchProcessor(
            exporter or OTLPSpanExporter(endpoint=endpoint, timeout=5),
            schedule_delay_millis=5000,
            export_timeout_millis=5000,
        )
    )
    trace.set_tracer_provider(provider)
    HTTPXClientInstrumentor().instrument(tracer_provider=provider)
    _provider = provider
    return provider


def shutdown_tracing() -> None:
    global _provider
    if _provider is not None:
        _provider.force_flush(timeout_millis=4500)
        _provider.shutdown()
        _provider = None
