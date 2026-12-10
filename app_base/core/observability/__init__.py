"""Request correlation building block P1-P6 (standard section 10). Copy this folder as is.

The single wiring call is `setup_observability(...)`, in `main.py` and in each worker.
"""

from __future__ import annotations

from fastapi import FastAPI

from app_base.core.observability.http_client import install_request_id_propagation
from app_base.core.observability.logging import configure_logging
from app_base.core.observability.request_logging import install_request_middleware
from app_base.core.observability.tracing import configure_tracing, shutdown_tracing


def setup_observability(
    app: FastAPI | None,
    *,
    service_name: str,
    environment: str,
    version: str = "unknown",
    component: str = "api",
    log_level: str = "INFO",
) -> None:
    """P4 first (covers every httpx client), then P3 logs, P6 tracing, P1 middleware."""
    install_request_id_propagation()
    resource = {
        "service.name": service_name,
        "service.version": version,
        "deployment.environment.name": environment,
        "service.component": component,
    }
    configure_logging(log_level, resource)
    configure_tracing(resource, environment)
    if app is not None:
        install_request_middleware(app)


def shutdown_observability() -> None:
    shutdown_tracing()


__all__ = ["setup_observability", "shutdown_observability"]
