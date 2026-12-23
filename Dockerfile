# syntax=docker/dockerfile:1
# Multi-stage production image: React SPA + FastAPI served from one origin by a non-root process.

# ---- 1. Frontend build ---------------------------------------------------------------------------
FROM node:24-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. Python dependencies (locked) -------------------------------------------------------------
FROM python:3.12-slim-bookworm AS deps
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /src
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# ---- 3. Runtime ----------------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home-dir /app app
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    STATIC_DIR=/app/static \
    # only trust X-Forwarded-* from the local proxy unless the host's proxy range is configured
    FORWARDED_ALLOW_IPS=127.0.0.1 \
    PORT=8080
WORKDIR /app
COPY --from=deps /opt/venv /opt/venv
COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic
COPY backend/app ./app
COPY --from=web /web/dist ./static
# bytecode is compiled here because the non-root process cannot write it; it shortens cold starts
RUN python -m compileall -q app alembic
USER app
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os,urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/api/v1/health/ready', timeout=4).status == 200 else 1)"]
CMD ["python", "-m", "app.start"]
