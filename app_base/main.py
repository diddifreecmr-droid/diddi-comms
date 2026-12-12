from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app_base.core.database import database_ready, engine
from app_base.core.errors import ApiError, api_error_handler, infrastructure_error_handler, unhandled_exception_handler
from app_base.core.lifespan import lifespan
from app_base.core.log_detail import install_log_detail
from app_base.core.metrics import render_prometheus, render_shared_metrics
from app_base.core.observability import setup_observability
from app_base.core.redis import redis_ready
from app_base.core.security import require_metrics_token
from app_base.core.settings import settings
from app_base.core.telemetry import apply_identity, start_otlp_logs
from app_base.core.tracing import instrument_dependencies
from app_base.modules.conversations.presentation.router import router as conversations_router
from app_base.modules.platform.presentation.router import router as platform_router
from app_base.modules.realtime.router import router as realtime_router

app = FastAPI(title=settings.app_name, lifespan=lifespan)
_RESOURCE = apply_identity("api", settings.environment)
setup_observability(
    app,
    service_name="diddicomms",
    environment=settings.environment,
    version=_RESOURCE["service.version"],
    log_level=settings.log_level,
)
install_log_detail(_RESOURCE)
start_otlp_logs(_RESOURCE)
instrument_dependencies(engine)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins(),
    allow_origin_regex=settings.cors_allowed_origin_regex or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)
app.add_exception_handler(ApiError, api_error_handler)
app.add_exception_handler(SQLAlchemyError, infrastructure_error_handler)
app.add_exception_handler(RedisError, infrastructure_error_handler)
app.add_exception_handler(Exception, unhandled_exception_handler)

app.include_router(platform_router, prefix=settings.api_prefix)
app.include_router(conversations_router, prefix=settings.api_prefix)
app.include_router(realtime_router, prefix=settings.api_prefix)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "app": settings.app_name}


@app.get("/ready")
async def readiness(request: Request) -> Response:
    db_ok = await database_ready()
    redis_ok = await redis_ready(getattr(request.app.state, "redis", None))
    ready = db_ok and redis_ok
    payload = {
        "status": "ready" if ready else "not_ready",
        "app": settings.app_name,
        "components": {
            "database": "ok" if db_ok else "unavailable",
            "redis": "ok" if redis_ok else "unavailable",
        },
    }
    return JSONResponse(status_code=200 if ready else 503, content=payload)


@app.get("/internal/metrics", include_in_schema=False)
async def metrics(request: Request, _: None = Depends(require_metrics_token)) -> Response:
    shared = await render_shared_metrics(
        getattr(request.app.state, "redis", None),
        settings.redis_key("metrics:worker"),
    )
    return Response(render_prometheus() + shared, media_type="text/plain; version=0.0.4; charset=utf-8")
