# Operations Runbook

Production operations guide for the AI Model Catalog (HTTP API + dashboard +
MCP server).

## Architecture

```
official sources                     pipeline (batch)                 serving (read-only)
────────────────                     ────────────────                 ───────────────────
build.nvidia.com ──┐                 audit_catalog.py build           catalog_service.py  :8787
openrouter.ai      │                 providers.py                       /dashboard /stats /metrics …
inference-api.nous │──▶ fetch ──▶    audit_upstreams.py     ──▶ SQLite ─┤
models.dev (zen)   │                 finalize_audit.py          (ro)   mcp_server.py      :9100
docs.blackbox.ai   │                 validate_project.py                 tools/resources (MCP)
ai-gateway.vercel ─┘                 dashboard.py
```

- The **pipeline owns freshness**; serving processes never write.
- A single SQLite file (`data/active_nvidia_nim.sqlite3`) is the only state.
- Both transports share `catalog_queries.py`, so behavior (incl. FREE_ONLY)
  is identical by construction.

## Deploy

### Docker Compose (recommended)

```bash
make catalog                       # build the DB on the host (or run refresher)
docker compose up -d               # catalog API :8787 + MCP HTTP :9100
docker compose run --rm refresher  # scheduled refresh (cron/systemd timer)
```

### install.sh (bare metal / VM)

```bash
./install.sh --install    # one-shot: venv, deps, tests, catalog build, start
./install.sh --restart    # restart services (e.g. after --update or .env change)
./install.sh --status     # health + ports + catalog counts
./install.sh --update     # refresh catalog (cron-friendly), then --restart
./install.sh --logs 100   # tail service logs
```

Ports/binding come from `.env` (`MCP_PORT=9100`, `PORT=8787`, `HOST`);
PID files and logs live in `.run/` (gitignored).

For boot persistence + crash auto-restart, install systemd units:

```bash
./install.sh --stop        # hand over from install.sh-managed processes
sudo ./install.sh --systemd && sudo systemctl start ai-catalog-mcp ai-catalog-api
# non-root alternative: ./install.sh --systemd  (user units; enable lingering)
```

Units are hardened (Restart=on-failure, NoNewPrivileges, ProtectSystem=strict,
read-only project dir, PrivateTmp) and read ports from `.env` at install time —
rerun `--systemd` after changing ports.

### Bare process (manual)

```bash
CATALOG_API_TOKEN=… RATE_LIMIT_RPM=300 python catalog_service.py --host 0.0.0.0
python mcp_server.py --transport http                # MCP + dashboard on :9100
```

## Configuration reference

| Variable | Default | Effect |
|---|---|---|
| `FREE_ONLY` | `yes` (.env) | Hide paid provider models on all transports |
| `CATALOG_API_TOKEN` | unset | Require `Authorization: Bearer …` on data routes; **required** for provider key management routes (403 otherwise) |
| `TRUST_PROXY` | `0` | Set `1` only behind a proxy you control; makes rate limiting/logs honor `X-Forwarded-For` (ignored otherwise) |
| `RATE_LIMIT_RPM` | `300` | Per-client req/min; `0` disables |
| `CATALOG_LOG` | `json` | `off` silences access logs |
| `HOST` / `PORT` | `127.0.0.1` / `8787` | HTTP API bind address / port |
| `MCP_PORT` | `9100` | MCP HTTP port (serves /mcp, /dashboard, /health, /ready) |
| `CATALOG_DB` | `data/active_nvidia_nim.sqlite3` | Database path |

Secrets (provider API keys) go in `.env.local` or real env vars — never in
`.env` (tracked) and never needed just to *list* models.

## Request correlation

Every HTTP response carries:

- `X-Request-ID` — echoed from the request when it is a sane value, otherwise
  a generated 16-char ID; also present in the JSON access log line
  (`request_id`) so a request can be traced through logs and metrics.
- `X-Process-Time` — handler latency in milliseconds.

Provider key management routes (`/providers/openrouter/keys*`,
`/providers/keys-status`) are refused with `403` unless `CATALOG_API_TOKEN` is
set, and the MCP HTTP transport does not register management tools at all
(stdio only).

## Health & monitoring

| Endpoint | Use |
|---|---|
| `GET /health` | Liveness: process is up (always open) |
| `GET /ready` | Readiness: DB exists **and** is populated (always open) |
| `GET /metrics` | Prometheus scrape target |
| `GET /version` | Version + uptime |

Key metrics to alert on:

- `catalog_nim_models == 0` → pipeline produced an empty catalog
- `rate(catalog_http_requests_total{status=~"5.."}[5m]) > 0` → server errors
- `catalog_auth_failures_total` climbing → token rotation or an attack probe
- `catalog_rate_limited_total` climbing → adjust `RATE_LIMIT_RPM` or add caching
- `catalog_provider_models{provider=…}` dropping to 0 → provider fetch broke
  (check `provider_fetch_runs.error` in the DB and stderr of the refresher)
- staleness: alert if the refresher hasn't run in >48h (CI also runs daily)

## Routine tasks

| Task | Command |
|---|---|
| Full key-less rebuild | `NIM_VERIFY=0 bin/update-catalog.sh` or `make catalog` |
| Providers only | `make providers` |
| Live NIM verification (spends credits) | `NVIDIA_API_KEY=… make verify` |
| Validation only | `make validate` |
| Regenerate dashboard | `make dashboard` |
| Tests + lint | `make test && make lint` |

## Incident playbook

**`/ready` returns 503**
: DB missing or empty. Run the pipeline (`make catalog`). The API keeps
  serving 503 until the DB appears — no restart needed.

**One provider shows 0 models**
: Its official source changed shape or was down. The fetch error is recorded
  in `provider_fetch_runs` (`status='error'`). Other providers are unaffected.
  Fix the fetcher in `providers.py`; its per-provider tests use recorded
  official payload shapes.

**NVIDIA Build layout changed**
: `audit_catalog.py build` fails loudly (contract checks). See
  `nvidia_build_catalog_scraper.py`; CI's daily run surfaces drift early.

**Paid model visible despite FREE_ONLY**
: Should be impossible (server-side floor + tests). Verify
  `GET /providers` shows `"free_only": true`; check the env of the *serving*
  process, not the shell.

**Rollback**
: The SQLite file is the only state — keep the previous file and swap it back
  (`cp data/backup.sqlite3 data/active_nvidia_nim.sqlite3`). Serving processes
  pick it up on the next request (they reopen per request).

## Capacity

SQLite read-only + per-request connections serve comfortably at hundreds of
RPS for this dataset size (~10 MB DB). The dashboard renders from the DB per
request (~30–80 ms); put a CDN/proxy cache in front if it becomes hot.
Memory ceiling in compose is 256 MB per service; typical RSS is <100 MB.
