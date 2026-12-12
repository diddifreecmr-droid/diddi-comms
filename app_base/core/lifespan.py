from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app_base.core.database import ping_db
from app_base.core.observability import shutdown_observability
from app_base.core.redis import create_redis, ping_redis
from app_base.core.telemetry import stop_otlp_logs


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    redis = create_redis()
    app.state.redis = redis
    await ping_db()
    await ping_redis(redis)
    try:
        yield
    finally:
        await redis.aclose()
        shutdown_observability()
        stop_otlp_logs()

