# syntax=docker/dockerfile:1.7
#
# OpsPilot's API, worker and scheduler: one image, three commands (see deploy/k8s).
#
#   docker build -t opspilot-api ./backend
#   docker build --build-arg EXTRAS=rerank -t opspilot-api:rerank ./backend   # + cross-encoder
#
# Two stages: dependencies are resolved and installed with uv in a builder that has the
# tools for it; the runtime gets only the virtual environment and the source, runs as an
# unprivileged user, and works with a read-only root filesystem.

ARG PYTHON_VERSION=3.13

FROM python:${PYTHON_VERSION}-slim AS builder
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
# Compile bytecode now (the runtime filesystem is read-only), copy rather than link (the
# cache isn't in the final image), and use the image's Python
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
ARG EXTRAS=""
# Dependencies first, from the lock file alone: this layer is reused until uv.lock changes
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-dev --no-install-project ${EXTRAS:+--extra $EXTRAS}
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable ${EXTRAS:+--extra $EXTRAS}

FROM python:${PYTHON_VERSION}-slim AS runtime
# A fixed, unprivileged id: Kubernetes' runAsNonRoot can check it
RUN groupadd --system --gid 10001 opspilot \
    && useradd --system --uid 10001 --gid opspilot --no-create-home --shell /usr/sbin/nologin opspilot
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
# Migrations run from the image too (a Kubernetes Job before each rollout). Readable by
# everyone, whatever permissions the files had where the image was built
COPY --chmod=0644 alembic.ini ./
COPY --chmod=0755 migrations ./migrations
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENVIRONMENT=production
USER 10001:10001
EXPOSE 8000 9101
# The API; the worker and scheduler override the command
CMD ["uvicorn", "opspilot.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
