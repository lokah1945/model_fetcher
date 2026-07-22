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

- `active_nvidia_nim.sqlite3`: all 134 active non-deprecated official models.
- `verified-working.sqlite3`: only live-inference-verified models eligible for hosted routing.
