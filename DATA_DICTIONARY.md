# Data dictionary

## `models`

Canonical active Build entry, served model ID, publisher, description, Build URL, availability (`Free Endpoint`, `Download Available`, `Partner Endpoint`), modalities, current live status, and raw official resource metadata.

## `operations`

Official/generated operation contract: method, path, endpoint URL, transport, summary, source, request JSON, and content types.

## `examples`

Mandatory cURL and Node.js usage per operation. `runnable=0` means a documented alternative is required (for example gRPC/private access), not that an HTTP call was fabricated.

## `verification`

Immutable live-test history: timestamp, served ID, operation, HTTP status, latency, error/response excerpt, and payload fingerprint. API keys and full sensitive request values are not stored.

## `model_audit`

One final audit row per active model: completion flag, verification tier, working eligibility, runtime scope, cURL/Node status, API reference URL, latest live status, failure reason, and evidence JSON.

## `upstream_audit`

One row per operation containing the final upstream URL/host, transport, official hosts extracted from Build/templates/docs, match result, authentication requirement, and audit notes. Hosted NVCF gRPC requires both bearer authorization and `function-id` metadata.

## `gateway_models`, `gateway_docs`, `gateway_verification`

Authenticated `/v1/models` snapshot, Build mapping, documentation enrichment, and append-only gateway-only smoke-test history. These tables are created by the base schema and populated by `ingest_gateway.py`.

## `grpc_health_audit`

Model-specific NVCF function ID, gRPC target, test timestamp, standard health status, and notes. A `SERVING` health result validates transport availability only and is never promoted to live inference success.

## Databases

- `active_nvidia_nim.sqlite3`: all active non-deprecated official models
  (count drifts with upstream; see `/stats` or `exports/tiered-audit.json`).
- `verified-working.sqlite3`: only live-inference-verified models eligible for hosted routing.

## provider_models (multi-provider catalog, providers.py)

| column | meaning |
|---|---|
| provider | `openrouter` \| `nous` \| `opencode` \| `blackbox` \| `vercel` |
| model_id | Model id exactly as listed by the provider |
| publisher | Extracted namespace following the NIM pattern (`meta-llama`, `openai`, …; Blackbox: middle segment; opencode: model family) |
| name / description | Provider-supplied metadata |
| context_length | Context window (tokens) when published |
| input/output_modalities_json | Raw provider arrays, e.g. `["text","image"]` |
| modalities_json | **NIM-taxonomy** modalities (`text/chat`, `image/vision`, `embedding`, `reranking`, `audio/speech`, `video`, `ocr/document`, `safety/moderation`, `other/custom`) — same vocabulary as the NIM `models.modalities_json`, so cross-catalog modality filters work identically |
| listing_status | NIM-pattern status; currently `official_listed` for all provider rows (live verification is a NIM-only tier) |
| price_input_per_1m / price_output_per_1m | USD per 1M tokens (0 = free; NULL = unpublished) |
| free | 1 when the model is free per the official source (`:free`/`-free` suffix or zero pricing) |
| endpoint | Base API endpoint for calling the model |
| auth_env | Environment variable holding the provider API key |
| source_url | Official source the record was fetched from |
| raw_json | Unmodified provider payload for the model |

## provider_fetch_runs

One row per provider fetch attempt: `fetched_at`, `model_count`, `free_count`,
`status` (`ok`/`error`), `error`. A provider outage never blocks the others.

## FREE_ONLY

`FREE_ONLY=yes` in `.env`/environment filters every `provider_models` read
(search + direct lookup, MCP + HTTP) to `free=1`. NVIDIA NIM tables are exempt
(hosted NIM catalog is 100% free to call).
