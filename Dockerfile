# Production container for the AI Model Catalog (HTTP API + dashboard + MCP).
#
# Build:  docker build -t ai-model-catalog .
# Run:    docker run -p 8787:8787 -v "$PWD/data:/app/data:ro" ai-model-catalog
# MCP:    docker run -i ai-model-catalog python mcp_server.py            # stdio
#         docker run -p 9100:9100 ai-model-catalog \
#           python mcp_server.py --transport http --host 0.0.0.0 --port 9100
#         (port 9100 serves /mcp protocol + /dashboard + /health + /ready)
#
# The pipeline (make catalog) generates data/active_nvidia_nim.sqlite3 on the
# host first; this image serves it read-only. Rebuild the DB on a schedule.
#
# Runtime configuration (see .env.example):
#   FREE_ONLY=yes|no        provider free-model policy (default from baked .env)
#   CATALOG_API_TOKEN=...   enable bearer auth on data routes
#   RATE_LIMIT_RPM=300      per-client rate limit (0 disables)
#   CATALOG_LOG=json|off    structured access logs
#   HOST/PORT/CATALOG_DB    bind address / port / database path

FROM python:3.12-slim AS base

# Never write .pyc, always flush logs (12-factor).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install runtime dependencies first for layer caching.
COPY requirements.txt requirements-mcp.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-mcp.txt

# Application code (shared query layer + transports + provider fetcher).
COPY version.py env_config.py catalog_queries.py catalog_service.py ./
COPY mcp_server.py dashboard.py providers.py ./
COPY audit_catalog.py nvidia_build_catalog_scraper.py ./
# FREE_ONLY default for containers; override with -e FREE_ONLY=no or a
# mounted .env.local (keys never bake into the image).
COPY .env ./

# Non-root user for defense in depth.
RUN useradd -r -u 10001 nimb && mkdir -p /app/data && chown -R nimb /app
USER nimb

ENV CATALOG_DB=/app/data/active_nvidia_nim.sqlite3 \
    HOST=0.0.0.0 \
    PORT=8787
EXPOSE 8787

# Readiness-based healthcheck: DB must exist AND be populated.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys,os; \
      r=urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8787\")}/ready', timeout=4); \
      sys.exit(0 if r.status==200 else 1)" || exit 1

CMD ["python", "catalog_service.py"]
