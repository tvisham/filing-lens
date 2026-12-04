# FilingLens API / MCP server image. One image, two entry points:
#   docker run ... filinglens            -> FastAPI on :8000 (default)
#   docker run ... filinglens mcp        -> MCP server, Streamable HTTP on :8765
# No torch by default: the API never loads the embedding model (measured: ~160 MB steady,
# 242 MB peak without it; 610 MB with it, over a 512 MB free instance). The MCP server's
# semantic search (`search_risk_factors`) needs it; for that image build with
#   --build-arg EXTRAS="--extra embeddings"
FROM python:3.12-slim AS build
ARG EXTRAS=""
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project ${EXTRAS}
COPY src ./src
COPY config ./config
COPY alembic.ini ./
RUN uv sync --locked --no-dev ${EXTRAS}

FROM python:3.12-slim
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build --chown=app:app /app /app
COPY --chown=app:app evals/thresholds.yaml ./evals/thresholds.yaml
USER app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 CACHE_DIR=/tmp/sec-cache
EXPOSE 8000 8765
# Configuration comes from the environment (SEC_USER_AGENT, DATABASE_URL, ANTHROPIC_API_KEY,
# API_TOKEN, API_CORS_ORIGINS, DEMO_MODE, CLIENT_IP_HEADER); nothing secret is baked in.
# The API listens on $PORT (Render sets it; 8000 otherwise), one process (the rate limiter
# is in-memory). --no-proxy-headers: X-Forwarded-For is not trusted for the client address;
# the rate limiter reads CLIENT_IP_HEADER instead (see docs/deploy-free.md).
ENTRYPOINT ["/bin/sh", "-c", "if [ \"$1\" = mcp ]; then exec filinglens-mcp --http --host 0.0.0.0 --port 8765; else exec uvicorn filinglens.api.app:app --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers; fi", "--"]
