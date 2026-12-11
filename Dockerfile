# RegBridge demo: one service with the FastAPI backend and the built React app (Railway, or any
# Docker host). Railway detects this file and passes PORT. See docs/deploy/railway.md.

# ---- web app ------------------------------------------------------------------------------------
FROM node:24-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
# Same origin as the API; never fall back to mock data in a deployment.
ENV VITE_API_BASE_URL="" \
    VITE_RG_DATA=api
RUN npm run build

# ---- API and runtime ---------------------------------------------------------------------------
FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY backend/requirements.lock backend/requirements.lock
RUN pip install -r backend/requirements.lock

COPY backend/pyproject.toml backend/pyproject.toml
COPY backend/app backend/app
COPY data/guidelines data/guidelines
COPY data/rg-corpus data/rg-corpus
COPY results/rg results/rg
COPY deploy/release_filter.py /tmp/release_filter.py
RUN python -I /tmp/release_filter.py /app && rm /tmp/release_filter.py
COPY --from=web /src/frontend/dist frontend/dist

RUN useradd --create-home --uid 10001 regbridge \
    && mkdir -p /tmp/regbridge-store \
    && chown regbridge /tmp/regbridge-store
USER regbridge

# Live runs stay off until RG_API_LIVE_ENABLED=true and OLLAMA_API_KEY are set on the service.
ENV REG_BRIDGE_ENV=production \
    PYTHONPATH=/app/backend \
    RG_STORE_DIR=/tmp/regbridge-store \
    RG_API_LIVE_ENABLED=false \
    RG_API_FIXTURE_ENABLED=false
WORKDIR /app/backend
EXPOSE 8000
# One process: live jobs and rate limits are kept in memory. Keep the service at one replica.
CMD ["sh", "-c", "exec uvicorn app.deploy:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*' --no-server-header --timeout-graceful-shutdown 20"]
