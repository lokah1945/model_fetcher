# Audit & Development Report — Round 2 (2026-07-28)

Scope of this round: **full migration to an MCP-server-first architecture**,
multi-provider expansion (opencode, OpenRouter, Nous Portal, Blackbox AI,
Vercel AI Gateway), `.env`-driven `FREE_ONLY` mode, then a **from-zero audit**
of the entire pipeline.

## 1. Multi-provider migration

New module `providers.py` fetches every provider's model list from its
official source (all key-less):

| Provider | Official source | Models | Free |
|---|---|---:|---:|
| NVIDIA NIM | `build.nvidia.com/models` (existing audited pipeline) | 124 | 124* |
| OpenRouter | `openrouter.ai/api/v1/models` | 341 | 18 |
| Nous Portal | `inference-api.nousresearch.com/v1/models` | 289 | 5 |
| opencode Zen | `models.dev/api.json` (opencode's official catalog) | 85 | 24 |
| Blackbox AI | `docs.blackbox.ai` pricing table (`window.BB_MODELS`); authenticated `/v1/models` with `BLACKBOX_API_KEY` | 47 | 2 |
| Vercel AI Gateway | `ai-gateway.vercel.sh/v1/models` | 307 | 3 |

\* NVIDIA NIM hosted endpoints are 100% free to call with an NVIDIA API key.

Records are normalized into `provider_models` (pricing per 1M tokens, free
flag, modalities, context window, endpoint, auth env var, raw payload) with
per-provider fetch history in `provider_fetch_runs`. One provider outage
degrades gracefully and never blocks the others.

Free detection uses each provider's official signal:
- OpenRouter / Nous: `:free` id suffix **or** zero prompt+completion pricing
- opencode Zen: zero/absent `cost` (Zen's `-free` variants)
- Blackbox: `Free`/`Free` rows in the official pricing table
- Vercel: zero input+output pricing **or** `-free` id suffix

## 2. FREE_ONLY mode

- `.env` (tracked, contains **no secrets**) ships `FREE_ONLY=yes`.
- `env_config.py` is a dependency-free `.env`/`.env.local` loader; real
  environment variables always win, `.env.local` (gitignored) holds API keys.
- Enforcement is **server-side in the shared query layer**, so *every*
  transport (MCP tools, MCP resources, HTTP routes) obeys it:
  - `search_provider_models` returns only `free=1` rows;
  - `get_provider_model` returns *not found* for paid models (no leak by
    direct lookup);
  - a per-call `free_flag=False` cannot override the server floor.
- NVIDIA NIM is exempt by design (100% free hosted catalog) — verified by test.

## 3. MCP server (primary interface)

New tools: `list_providers`, `search_provider_models`, `get_provider_model`.
New resources: `providers://catalog`, `providers://{provider}/models`.
Existing NIM tools unchanged; HTTP API gains `/providers`, `/provider-models`,
`/provider-model` for parity. `make catalog` and `bin/update-catalog.sh` now
include the provider fetch step; CI uploads `exports/provider-models.json`.

## 4. From-zero audit (rebuild of everything)

```
rm -rf data exports unified-output strict-output
NIM_VERIFY=0 bin/update-catalog.sh
```

Results:
- NIM build: 124 active models, 200 operations, 0 page errors
- providers: 5/5 fetched OK (1,069 rows, 52 free)
- upstream audit: 200/200 matched, 0 mismatches
- validate_project: **ALL CHECKS PASSED** including the new provider checks
  (known provider ids, non-empty catalogs, free-count sanity, "no free model
  carries a nonzero price", every model has an endpoint)
- All 3 example languages (cURL/Node/Python) present and payload-verified
- Live MCP session verified with `FREE_ONLY=yes`: 52 provider models visible,
  all free; paid lookup blocked; NIM fully visible; resources filtered too
- Live HTTP session verified: `/provider-models?limit=9999` → 52 (all free),
  paid `/provider-model` → 404

Tests: **121 passing** (39 added this round: providers normalization/free
detection with recorded official payload shapes, FREE_ONLY enforcement across
search/lookup, `.env` parser semantics, MCP provider tools).
Lint: `ruff` clean.

## Known limitations

- Blackbox's public docs table lists the chat-model subset; the authenticated
  `/v1/models` inventory is used automatically once `BLACKBOX_API_KEY` is set.
- Nous Portal routes through OpenRouter under the hood (per official Hermes
  docs); its catalog is the Portal-exposed subset plus embeddings.
- Provider prices are as published by each source at fetch time; `make
  providers` refreshes them.
