# Changelog

All notable changes to this project. Format loosely follows
[Keep a Changelog](https://keepachangelog.com); versions follow SemVer.

## [2.1.0] — 2026-07-28

### Added
- **Single-port MCP deployment**: `mcp_server.py --transport http` serves the
  MCP protocol (`/mcp`), the live dashboard (`/dashboard`, root redirect),
  and probes (`/health`, `/ready`) on one port — default **9100**
  (`MCP_PORT` in `.env`).
- **`install.sh` service manager**: `--install`, `--start`, `--stop`,
  `--restart`, `--status`, `--update`, `--logs [n]`, `--systemd`,
  `--uninstall`. PID files + logs under `.run/` (gitignored); idempotent
  start; health-wait; graceful stop with SIGKILL fallback.
- **Ports in `.env`** (tracked, no secrets): `MCP_PORT=9100`, `PORT=8787`,
  `HOST=127.0.0.1`; precedence env var > `.env.local` > `.env`.
- **systemd integration** (`--systemd`): generates hardened units
  (Restart=on-failure, NoNewPrivileges, ProtectSystem=strict, PrivateTmp)
  for root (system) or non-root (user) installs.

### Fixed
- `--status` health-code rendering when a service is down (`000`).

## [2.0.0] — 2026-07-28

### Added
- **Enterprise HTTP service** (`catalog_service.py` v2): structured JSON
  access logs, Prometheus `/metrics` (request counters, latency histogram,
  catalog gauges), `/ready` readiness probe, `/version`, optional bearer auth
  (`CATALOG_API_TOKEN`), sliding-window rate limiting (`RATE_LIMIT_RPM`),
  security headers, HTTP/1.1 keep-alive, graceful SIGTERM/SIGINT shutdown,
  `HOST`/`PORT`/`CATALOG_DB` env overrides. Stdlib-only.
- **Dashboard** (`dashboard.py` + `GET /dashboard`): self-contained no-CDN
  HTML with KPIs, NIM tiers/modalities/publishers/transports, per-provider
  totals vs free + pricing ranges, fetch health, searchable free-model and
  NIM explorers, and a data-quality panel.
- **Multi-provider catalog** (`providers.py`): OpenRouter, Nous Portal,
  opencode Zen, Blackbox AI, Vercel AI Gateway — each fetched from its
  official source, normalized into `provider_models` with per-1M pricing and
  a `free` flag; per-provider fetch history in `provider_fetch_runs`.
- **FREE_ONLY mode** (`.env`, `env_config.py`): server-side filter that hides
  paid provider models across all transports; NVIDIA NIM exempt (its hosted
  catalog is 100% free to call).
- **MCP expansion**: `list_providers`, `search_provider_models`,
  `get_provider_model` tools; `providers://catalog` and
  `providers://{provider}/models` resources; server instructions + version.
- **Python usage examples** for every NIM operation (alongside cURL/Node),
  syntax-validated in `validate_project.py`.
- `version.py`, `SECURITY.md`, `docker-compose.yml`, operations runbook
  (`docs/OPERATIONS.md`), CI lint gate + artifact uploads.

### Fixed
- Modality inference false positives from playground JS media maps
  (38/124 NIM models were mis-tagged).
- HTTP 500-crash on malformed `limit` parameter (now 400).
- OpenRouter `-1` dynamic prices no longer surface as negative $/1M.
- O(n²) list summations, dead code, unused imports (ruff clean).

### Changed
- Project repositioned as an MCP-server-first multi-provider catalog;
  README/docs restructured accordingly.
- Docker image: python 3.12-slim, 12-factor env, readiness-based healthcheck.

## [1.x] — earlier

NVIDIA NIM-only catalog: Build scraping, tiered verification, gateway
reconciliation, exports, MCP server over the NIM catalog, CI pipeline.
