FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# uv installs exactly what uv.lock says (ticket 349: FastAPI stays below 0.166).
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv

WORKDIR /app

COPY pyproject.toml uv.lock README.md ./
COPY app_base ./app_base
COPY alembic.ini ./alembic.ini
COPY alembic ./alembic

RUN uv sync --frozen --no-dev

EXPOSE 8040

CMD ["uvicorn", "app_base.main:app", "--host", "0.0.0.0", "--port", "8040", "--no-access-log"]

