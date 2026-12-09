FROM node:24-bookworm-slim AS web
WORKDIR /build/web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY apps/web/ ./
RUN npm run build

FROM ghcr.io/astral-sh/uv:0.13.13 AS uv
FROM python:3.13-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    INCIDENT_DB=/data/incidents.sqlite3
WORKDIR /workspace/apps/api
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project && \
    useradd --system --uid 10001 --create-home workspace && \
    mkdir -p /data && chown workspace /data
COPY apps/api/app ./app
COPY fixtures /workspace/fixtures
COPY --from=web /build/web/dist /workspace/apps/web/dist
USER workspace
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2).close()"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--no-access-log", "--host", "0.0.0.0", "--port", "8000"]
