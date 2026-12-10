"""Dependency tracing that is specific to this repo (Redis, SQLAlchemy).

The correlation block (`core/observability/`) owns the tracer provider, the SERVER span and the
httpx instrumentation. This file only adds spans for the two stores, and only when tracing is on.
"""

from __future__ import annotations

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from sqlalchemy.ext.asyncio import AsyncEngine

_instrumented = False


def instrument_dependencies(engine: AsyncEngine) -> bool:
    """Add Redis and SQLAlchemy spans when the skeleton started tracing. Idempotent."""
    global _instrumented
    provider = trace.get_tracer_provider()
    if _instrumented or not isinstance(provider, TracerProvider):
        return False
    from opentelemetry.instrumentation.redis import RedisInstrumentor
    from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor

    RedisInstrumentor().instrument(tracer_provider=provider)
    SQLAlchemyInstrumentor().instrument(engine=engine.sync_engine, tracer_provider=provider)
    _instrumented = True
    return True
