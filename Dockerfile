FROM node:24-bookworm-slim AS dashboard
WORKDIR /build
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12.16-slim-bookworm AS python-build
WORKDIR /app
ENV UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never
RUN python -m pip install --no-cache-dir --no-deps uv==0.13.10
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project
COPY scripts/model.py scripts/model.py
RUN --mount=type=secret,id=hf_token \
    HF_TOKEN_FILE=/run/secrets/hf_token .venv/bin/python -m scripts.model

FROM python:3.12.16-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    CONTEXTFORGE_DATA=/app/data \
    CONTEXTFORGE_TOKEN_FILE=/app/data/workspace-token \
    CONTEXTFORGE_BIND=0.0.0.0
RUN mkdir /app/data && chown 10001:10001 /app/data
COPY --from=python-build /app/.venv .venv
COPY --from=python-build /app/.local/models .local/models
COPY --from=dashboard /build/dist frontend/dist
COPY backend backend
COPY contextforge contextforge
COPY benchmarks benchmarks
COPY scripts/env.sh scripts/serve.sh scripts/
COPY start.sh ./
USER 10001:10001
EXPOSE 8000
VOLUME ["/app/data"]
CMD ["./start.sh"]
