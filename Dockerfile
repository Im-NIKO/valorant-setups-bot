# syntax=docker/dockerfile:1.7

# ---- build stage: resolve dependencies into a self-contained virtualenv -----------------------
FROM python:3.15-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first: this layer is cached until uv.lock changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable


# ---- runtime stage: no build tools, non-root, read-only friendly ------------------------------
FROM python:3.15-slim AS runtime

ARG VERSION=dev
ARG REVISION=unknown
LABEL org.opencontainers.image.title="valorant-setups-bot" \
      org.opencontainers.image.description="Telegram bot for Valorant setups and lineups" \
      org.opencontainers.image.source="https://github.com/noxame/valorant-setups-bot" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.licenses="MIT"

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin bot \
    && mkdir -p /app/data \
    && chown bot:bot /app/data

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY config ./config

ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DB_PATH=/app/data/setups.db \
    CATALOG_PATH=/app/config/catalog.yaml \
    HEARTBEAT_PATH=/tmp/setups-bot.heartbeat \
    LOG_FORMAT=json

USER 10001:10001
VOLUME ["/app/data"]

# Liveness: the bot touches the heartbeat file every 30 s; stale for 90 s => unhealthy.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import os,sys,time; p=os.environ['HEARTBEAT_PATH']; sys.exit(0 if time.time()-os.path.getmtime(p) < 90 else 1)"]

CMD ["python", "-m", "setups_bot"]
