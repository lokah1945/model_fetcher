# Changelog

All notable changes to this project. Format loosely follows
[Keep a Changelog](https://keepachangelog.com); versions follow SemVer.

## [2.3.0] — 2026-08-01

### Added

- **Request correlation end to end.** Every HTTP response carries
  `X-Request-ID` (client-supplied value echoed when sane, otherwise a
  generated ID) and `X-Process-Time` (handler latency in ms); both appear in
  the JSON access logs so a request can be traced through proxies, logs, and
  metrics.
- **Provider-key management isolation hardened further.** Bearer token
  comparison is now constant-time (`hmac.compare_digest`).
- **Full-path routing** for management routes (OpenRouter key hashes are
  ~64 chars; the previous 64-char path truncation could mangle them). Metrics
  and logs keep a 64-char label bound so path length cannot inflate metric
  cardinality.
- **`validate_project.py`**: secret scan now also catches OpenRouter
  `sk-or-v1-` keys and skips `.git`/`.venv`/`node_modules`/`.run`.
- **CI (proposed, apply manually):** add two smoke assertions — management
  gate returns 403 without `CATALOG_API_TOKEN`, and every response carries
  `X-Request-ID`. Pushing changes to `.github/workflows/ci.yml` requires the
  GitHub `workflows` permission, so the workflow file was left untouched in
  this release; the diff is documented in `AUDIT_2026-08-01.md` §7.
- **Dependabot** config for weekly pip + GitHub Actions updates.
- **docker-compose**: the `mcp` service now also runs with a read-only root
  filesystem (matching the `catalog` service).
- **MCP handshake version**: `serverInfo.version` now reports the application
  version (2.3.0) instead of the SDK default.

### Fixed

- POST/PATCH requests now produce access-log lines (previously only metrics),
  with method, route, status, duration, client, and request ID.
- `docs/OPERATIONS.md`, `README.md`, and `PRODUCTION_READINESS.md` refreshed
  for v2.3.0 (TRUST_PROXY, correlation headers, management gate, test counts).

## [2.2.1] — 2026-08-01

### Security

- **MCP HTTP transport no longer exposes provider-key management tools.**
  `openrouter_*` and `get_provider_keys_status` are registered on the stdio
  transport only; with `--transport http` they are removed from the registry
  (plus a call-time guard as defense in depth). Any client that could reach
  the MCP port could previously create/delete/rotate OpenRouter API keys when
  management was enabled.
- **Provider key management routes on the JSON API require
  `CATALOG_API_TOKEN`** — `403` otherwise (previously reachable with no token
  at all when the server ran unauthenticated).
- **`/metrics` label injection fixed.** An attacker-controlled route string
  containing quotes/control characters is sanitized before being embedded in
  Prometheus labels; the exposition format can no longer be broken or poisoned.
- **`X-Forwarded-For` is ignored by default.** Rate-limit bypass and access-log
  spoofing via a spoofed header are closed; opt in with `TRUST_PROXY=1` only
  behind a proxy you control.
- **HTTP request body cap (1 MiB → 413)** and a **bounded handler-thread pool**
  (64 concurrent) so oversized bodies / connection floods cannot exhaust memory
  or threads.
- **Security headers (nosniff, DENY, CSP, no-store) now sent on every MCP HTTP
  response** (`/mcp`, `/dashboard`, `/health`, `/ready`), matching the JSON API.

### Fixed

- **LIKE escaping was a no-op**: `_escape_like()` escaped `% _ \` but the
  queries lacked `ESCAPE '\'`, so `%`/`_` in user search terms still acted as
  wildcards. All LIKE clauses now declare the escape character (regression
  tests added).
- **CI is green again**: `test_registry_completeness` (management tools missing
  from the expected tool/resource sets) and `test_security_headers_present`
  (`Server: ai-model-catalog/…` → `model-fetcher/…` after the APP_NAME rename)
  updated to the current feature set.
- `offset` query parameter validated (400 instead of 500); oversized
  Content-Length handled (413); invalid Content-Length handled (400).
- Docs drift: README `--port 8788` → `9100`, stale `nvidia-nim_model_fetcher`
  paths, DATA_DICTIONARY model count, SECURITY.md `master` → `main`.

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
