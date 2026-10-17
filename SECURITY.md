# Security Policy

## Supported versions

The `main` branch is the only supported line. The catalog is rebuilt from
official upstream sources on every pipeline run, so "supported" means: latest
`main` + a freshly built database.

## Threat model & guarantees

- **Read-only by design.** Both transports (HTTP API, MCP server) open the
  SQLite database in read-only mode (`mode=ro`). No route mutates state.
- **No secrets at rest.** API keys are only read from environment variables /
  `.env.local` (gitignored) and are never persisted. `validate_project.py`
  scans every artifact for `nvapi-` key patterns on each pipeline run and
  fails CI if one is found. The tracked `.env` carries flags only.
- **Server-side FREE_ONLY enforcement.** When `FREE_ONLY=yes`, paid provider
  models are filtered in the shared query layer — no transport, parameter, or
  direct lookup can bypass it.
- **Output encoding.** All provider-controlled strings are HTML-escaped
  before rendering in the dashboard (XSS regression-tested).
- **HTTP hardening.** Security headers (nosniff, DENY, CSP, no-store) on every
  response; optional bearer auth (`CATALOG_API_TOKEN`); per-client rate
  limiting (`RATE_LIMIT_RPM`); structured access logs; graceful shutdown.
- **Container hardening.** Non-root user (uid 10001), read-only root
  filesystem, `no-new-privileges`, all capabilities dropped, memory-limited
  (see `docker-compose.yml`).
- **Supply chain.** Runtime dependencies are three pinned-range packages
  (`requests`, `grpcio`, `mcp`); the HTTP service itself is stdlib-only.
  CI runs `pip-audit`-compatible pinning via requirements ranges and a ruff
  lint gate.

## Deployment guidance

- Put the HTTP service behind TLS (reverse proxy / ingress). The service
  itself intentionally does not terminate TLS.
- Set `CATALOG_API_TOKEN` for any non-local deployment. Provider-key
  management routes (`/providers/openrouter/keys*`, `/providers/keys-status`)
  are **refused with 403** unless `CATALOG_API_TOKEN` is set.
- `X-Forwarded-For` is **ignored by default** (rate limiting and access logs
  use the socket peer). Set `TRUST_PROXY=1` only when the service sits behind
  a proxy you control, and keep the header stripped at the edge.
- The MCP stdio transport is for local IDE use; use Streamable HTTP +
  network policy for shared deployments. On `--transport http` the
  provider-key management tools are removed from the registry entirely —
  they only exist on stdio, and on the JSON API behind `CATALOG_API_TOKEN`.

## Reporting a vulnerability

Open a GitHub issue with the label `security`, or a private security advisory
on the repository. Include reproduction steps and impact. Reports are
acknowledged on a best-effort basis.
