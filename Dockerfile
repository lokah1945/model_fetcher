# Production container for the read-only NVIDIA NIM catalog HTTP API.
# Build:  docker build -t nvidia-nim-catalog .
# Run:    docker run -p 8787:8787 -v "$PWD/data:/app/data:ro" nvidia-nim-catalog
#
# The pipeline (audit_catalog.py build, etc.) generates data/active_nvidia_nim.sqlite3
# on the host first; this image serves it read-only. Rebuild the DB whenever the
# catalog should refresh.
FROM python:3.11-slim

WORKDIR /app

# Install runtime dependencies (catalog API + MCP server).
COPY requirements.txt requirements-mcp.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-mcp.txt

# Application code (shared query layer + transports + provider fetcher).
COPY catalog_service.py catalog_queries.py mcp_server.py env_config.py providers.py ./
COPY audit_catalog.py nvidia_build_catalog_scraper.py ./
# FREE_ONLY default for containers; override with -e FREE_ONLY=no or a
# mounted .env.local (keys never bake into the image).
COPY .env ./

# The SQLite catalog is provided at runtime via a volume mount.
ENV CATALOG_DB=/app/data/active_nvidia_nim.sqlite3
EXPOSE 8787

# Non-root user for defense in depth.
RUN useradd -r -u 10001 nimb && mkdir -p /app/data && chown -R nimb /app
USER nimb

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8787/health', timeout=3); sys.exit(0)" || exit 1

CMD ["python", "catalog_service.py", "--database", "/app/data/active_nvidia_nim.sqlite3", "--host", "0.0.0.0", "--port", "8787"]
