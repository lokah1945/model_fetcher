# Integrated audit patch notes

The external agent review was reconciled with live evidence and incorporated as follows.

## 2026-07-22 (session 3) — Live-verification deep audit (audit_catalog.py)

A full key-based strict pipeline run (`build → ingest_gateway → verify → grpc
→ upstreams → finalize → export → unified → strict → validate`) surfaced two
runtime defects in the live-test path. Both fixed and verified against the real
API; final state: Build=143, gateway=118, union=195, **50 live-verified**,
`ALL CHECKS PASSED` (all 20+ checks incl. strict-DB invariants).

### Fixed

- **`verify` was not resumable.** The live-test loop tests every free-endpoint
  model sequentially under an RPM cap, so a full run is long; an interruption
  (timeout, CI limit, network drop) forced a full restart that re-spent API
  credit on already-tested models. `verify` now takes `--resume`, which skips
  any model that already has a verification row, so an interrupted strict run
  can be continued in place. Skips are reported in the summary as
  `_resumed_skipped`.
- **False `invalid_request` for text-only models with list-form examples.**
  `smoke_payload` forwarded the Build example's `content` verbatim; when that
  was a text-only list (`[{"type":"text","text":...}]`) but the hosted endpoint
  only accepts a plain string (e.g. `upstage/solar-10_7b-instruct`), the smoke
  test got HTTP 400 and mislabeled a working model as broken. Content lists are
  now flattened to a plain string unless they carry an image (true multimodal).
  Verified: `upstage/solar-10_7b-instruct` 400 → **200 verified_working**.

### Investigated (not code bugs — recorded faithfully)

- `mistralai/mixtral-8x7b-instruct-v0.1` HTTP 400 "DEGRADED function" — served
  ID is correct and present in `/v1/models`; the function is server-side
  degraded at audit time.
- `moonshotai/kimi-k2.6` HTTP 404 "Not found for account" — present in
  `/v1/models` but not entitled to this account.
- `nvidia/cosmos-transfer2_5-2b` endpoint path `/cosmos/nvidia/cosmos-transfer1-7b`
  — taken verbatim from NVIDIA's own OpenAPI spec; the model 404s on the hosted
  endpoint and stays out of the strict/working exports.
- All 52 gateway-only IDs returned 404 on their inferred endpoint family,
  confirming the existing policy (gateway presence ≠ proof of a served op).

## 2026-07-22 (session 2) — All-model fetch correctness (audit_catalog.py, ingest_gateway.py, nvidia_build_catalog_scraper.py)

A re-audit against the live `build.nvidia.com` and `integrate.api.nvidia.com/v1/models`
endpoints found that the catalog was undercounting real NIM models. All issues
below are fixed and verified: the active Build model count rose from 139 → 143
with zero fetch errors, and `validate_project.py` reports `ALL CHECKS PASSED`.

### Fixed

- **Build search UI silently drops 4 partner NIM models.** The
  `build.nvidia.com/models` search request that `audit_catalog.build_index()`
  relied on carries a hidden server-side filter
  `resourceId: -(qc69jvmznzxy/fidelity) OR -(qc69jvmznzxy/fluent) OR
  -(qc69jvmznzxy/spectre-x) OR -(qc69jvmznzxy/star-ccm)`. The four affected
  endpoints — `ansys/fluent`, `cadence/fidelity`, `cadence/spectre-x`,
  `siemens/star-ccm` — are nonetheless first-class NIM models with full
  OpenAPI specs and "Model by …" Build pages, and they are listed in
  `sitemap.xml`. `build_index()` now merges these four partner slugs (gated
  on sitemap presence and a real `page_type == "model"` Build page) so the
  active catalog stops undercounting by 4.
- **Pagination safety.** `build_index()` previously relied solely on
  `len(resources) < total` to terminate. It now also honors
  `resultPageTotal` and an absolute `max_pages=50` cap so a misbehaving
  server cannot trap the pipeline in an infinite pagination loop.
- **HTTP resilience.** All network GETs in `audit_catalog.py`
  (`build_index`, `fetch_pages`, `inventory`), `ingest_gateway.py`
  (`/v1/models`), and `nvidia_build_catalog_scraper.py`
  (`sitemap_candidates`, `api_models`, `fetch_build_pages`) now go through a
  shared `_http_get_with_retry()` helper with exponential backoff (3 retries,
  base 1.5s) for transient 5xx and connection errors. A single flaky page
  no longer drops a model from the catalog.
- **Future-proof `/v1/models` shape.** `inventory()` in `audit_catalog.py`,
  the equivalent GET in `ingest_gateway.py`, and `api_models()` in
  `nvidia_build_catalog_scraper.py` all now assert the response shape and
  fail loudly if NVIDIA ever adds `has_more` / `next_page` / `next_cursor`
  pagination fields. Today's response is single-page; tomorrow's pagination
  cannot silently truncate the inventory.
- **Synthesized stub records are flagged.** Partner models merged from
  sitemap carry `_synthesized_from_sitemap=True` so downstream tooling can
  distinguish them from regular `/models` search results. `fetch_pages()`
  reads their canonical Build URL from `_build_url` so no path is
  reconstructed incorrectly.

### Behavior change

`models` row count goes 139 → 143 (+4 partner models). `operations` count
goes 221 → 225. Union inventory `all_model_inventory` view goes 191 → 195.
The `audit_runs.index_total` column still records the official `/models`
search total (139) so the partner merge is fully transparent in audit
history.

### Validation

```
ALL CHECKS PASSED; Build=143, gateway=118, union=195
```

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

- Build index (search `/models` total): 139
- Active non-deprecated Build models (after partner merge): 143
- Gateway `/v1/models`: 118
- Gateway mapped to active Build: 66
- Gateway-only: 52
- Union: 195
- Strict live-passed: 55 (last verified before this session; rerun `audit_catalog.py verify` to refresh)
