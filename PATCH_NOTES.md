# Integrated audit patch notes

The external agent review was reconciled with live evidence and incorporated as follows.

## 2026-07-22 — Catalog fetcher correctness (nvidia_build_catalog_scraper.py)

Audit of the sitemap-based fetcher found that not every catalog entry was being
captured cleanly. All issues below are fixed and verified against the live
sitemap (185 entries: 143 inference models + 42 AI blueprints, 0 fetch errors).

### Fixed

- **No more silent page loss.** `fetch_build_pages` previously discarded any
  page that lacked an OpenAPI spec, guides, or a `"Model by"` title. This
  silently dropped **30 blueprint pages** (and inconsistently kept 12 others)
  with zero audit trail. Pages are now classified (`page_type`: `model` /
  `blueprint` / `other`) and **every** genuine catalog page is retained; only
  real Next.js placeholder/soft-404 pages are dropped, and those are now
  recorded in `fetch_errors` instead of vanishing.
- **Resilient sitemap discovery.** `sitemap_candidates` read only top-level
  `publisher/slug` URLs and ignored the `…/modelcard|deploy|api|projects|
  blueprintcard` sub-pages. It now derives base pages from sub-pages too, so a
  model is still discovered even if its index page is ever omitted from the
  sitemap while its sub-pages remain. Output is insertion-ordered and de-duplicated.
- **Authoritative `model_ids`.** `find_model_ids` is greedy and also harvested
  IDs from comparison tables, getting-started snippets, HuggingFace doc links
  and staging namespaces (e.g. `stg/nvidia`, `meta/llama-3.3-70b-instruct` on a
  MiniMax page, `MiniMaxAI/MiniMax-M2.7` casing variants). IDs are now validated
  against the page publisher and casing-only duplicates collapsed, while both
  the dotted request form (`meta/llama-3.1-8b-instruct`) and the underscored
  URL form (`meta/llama-3_1-8b-instruct`) of the real model are preserved.
- **Catalog output now reports the split.** `merge()` adds
  `build_model_count` / `build_blueprint_count`, and `catalog.md` renders models
  (with cURL/Python examples) separately from an explicit "NVIDIA AI Blueprints"
  section (no single inference endpoint, so no cURL).

### Behavior change

`build_page_count` rises from 155 → 185 because the 30 previously-silent
blueprints are now captured (as `page_type=blueprint`). No model that was
previously fetched is lost; the change is strictly additive and the catalog is
now complete and reproducible.

## Fixed (earlier)

- Removed hardcoded Build total `140` from `finalize_audit.py` and `export_unified.py`; both now read the latest `audit_runs` snapshot.
- Declared and migrated `audit_runs.started_at` / `finished_at` to `TEXT` affinity.
- Added gateway and gRPC tables to the base schema so a clean checkout can build every referenced object.
- Added `audit_grpc_health.py`; it discovers model-specific `nvcfFunctionId` values from Build endpoint specs and records standard gRPC health without mislabeling health as inference success.
- Wired `ingest_gateway.py`, gateway-only verification, gRPC audit, unified export, and validation into `bin/build-strict.sh`.
- Synchronized `models.hosted_inventory` from the authenticated gateway snapshot and preserved it during key-less refreshes.
- Filtered gateway tables in strict SQLite exports; no gateway-only or dangling records remain in strict artifacts.
- Added positive guards for RPM/timeouts and split build/verify timeouts in the `all` command.
- Added `validate_project.py` with schema, cardinality, FK, strict-filter, upstream, URL, and secret checks.
- Added required gRPC dependencies.
- Corrected active/future deprecation handling: scheduled future dates remain active until effective.

## Deliberate policy

Gateway-only IDs are preserved in the unified inventory but are not blindly promoted into the strict model table. Live tests showed that nearly all gateway-only IDs returned HTTP 404 on their inferred official endpoint family. Promotion therefore requires a real inference pass; mere presence in `/v1/models` is inventory evidence, not proof that a specific operation currently serves the ID.

## Current snapshot

- Build index: 140
- Active non-deprecated Build models: 135
- Gateway `/v1/models`: 116
- Gateway mapped to active Build: 63
- Gateway-only: 53
- Union: 188
- Strict live-passed: 55
