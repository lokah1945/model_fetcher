# NVIDIA NIM Model Fetcher - Comprehensive Project Audit

**Audit Date:** 2026-07-22  
**Project Path:** `/root/project/nvidia-nim_model_fetcher`  
**Repository Name:** `nvidia-nim__model_fetcher`  
**Audit Version:** 1.0

---

## Executive Summary

The **NVIDIA NIM Model Fetcher** is a sophisticated, production-grade toolkit for discovering, cataloging, auditing, and verifying NVIDIA NIM (NVIDIA Inference Microservices) models from the official Build catalog (`build.nvidia.com/models`). 

The project delivers:
- **Canonical catalog** of 140 Build index models (135 active non-deprecated as of 2026-07-15)
- **Tiered verification system** with 4 verification tiers (live inference verified, official contract downloadable, official contract specialized transport, live test failed)
- **Multi-source reconciliation** between Build catalog, hosted gateway (`/v1/models`), and gRPC/NVCF health
- **Complete export artifacts**: SQLite databases, JSON/MD exports, CSV exports for both unified inventory and strict verified-working models
- **Automated pipeline** via shell scripts with configurable concurrency, rate limiting, and timeouts
- **Comprehensive validation suite** with integrity checks, foreign key validation, cardinality checks, secret scanning

---

## Architecture Overview

### Core Pipeline Stages

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         NVIDIA NIM MODEL FETCHER PIPELINE                   │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  ┌─────────────┐    ┌──────────────┐    ┌──────────────┐    ┌───────────┐  │
│  │  BUILD      │───▶│  INGEST      │───▶│  VERIFY      │───▶│  EXPORT   │  │
│  │  CATALOG    │    │  GATEWAY     │    │  (LIVE/GRPC) │    │  (MULTI)  │  │
│  │  SCRAPER    │    │  /v1/models  │    │  + UPSTREAMS │    │  FORMATS  │  │
│  └─────────────┘    └──────────────┘    └──────────────┘    └───────────┘  │
│         │                   │                   │                   │       │
│         ▼                   ▼                   ▼                   ▼       │
│  ┌─────────────────────────────────────────────────────────────────────┐  │
│  │                    FINALIZE AUDIT & VALIDATE                        │  │
│  │  • Tiered audit (4 tiers)                                           │  │
│  │  • Upstream audit (7 upstream families)                             │  │
│  │  • gRPC health audit                                                │  │
│  │  • SQLite integrity + FK + cardinality + secret scan validation     │  │
│  └─────────────────────────────────────────────────────────────────────┘  │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Key Components

| Component | File | Purpose |
|-----------|------|---------|
| **Build Catalog Scraper** | `nvidia_build_catalog_scraper.py` | Scrapes `build.nvidia.com/models` + sitemap, extracts Next.js Flight data, OpenAPI specs, code examples |
| **Build Catalog Auditor** | `audit_catalog.py` | Main orchestrator: build, verify, export; resolves served model IDs, generates cURL/Node.js |
| **Gateway Ingestion** | `ingest_gateway.py` | Fetches `/v1/models`, reconciles with Build, optional gateway-only verification |
| **gRPC Health Audit** | `audit_grpc_health.py` | Discovers `nvcfFunctionId` from Build, tests gRPC health (not inference) |
| **Upstream Audit** | `audit_upstreams.py` | Cross-checks stored endpoints against Build OpenAPI/guides (7 upstream families) |
| **Finalize Audit** | `finalize_audit.py` | Produces 4-tier audit: live_verified, downloadable, specialized_transport, unverified |
| **Exporters** | `export_*.py` | Unified, strict, and catalog exports in JSON/MD/CSV/SQLite |
| **Validator** | `validate_project.py` | Integrity, FK, cardinality, strict-filter, upstream, URL, secret checks |

---

## Database Schema

### Core Database: `data/active_nvidia_nim.sqlite3`

| Table | Purpose | Key Columns |
|-------|---------|-------------|
| `models` | Canonical active Build entries | `catalog_id` (PK), `served_model_id`, `publisher`, `nim_types_json`, `live_status`, `hosted_inventory` |
| `operations` | Official/generated operation contracts | `id` (PK), `catalog_id` (FK), `method`, `path`, `endpoint_url`, `transport`, `source` |
| `examples` | cURL + Node.js per operation | `operation_id` (FK), `language` (curl/node), `runnable`, `code` |
| `verification` | Live test history | `catalog_id`, `served_model_id`, `status`, `http_status`, `latency_ms`, `error` |
| `gateway_models` | `/v1/models` snapshot | `id` (PK), `mapped_catalog_id`, `mapping_method`, `endpoint_family` |
| `gateway_verification` | Gateway-only smoke tests | `model_id`, `endpoint`, `status`, `http_status` |
| `gateway_docs` | API Reference docs enrichment | `model_id`, `docs_url`, `http_status`, `title`, `description` |
| `grpc_health_audit` | gRPC health checks | `catalog_id`, `function_id`, `target`, `grpc_health_status` |
| `upstream_audit` | Upstream endpoint validation | `operation_id` (PK), `upstream_host`, `matched`, `auth_requirement` |
| `model_audit` | Tiered audit per model | `catalog_id`, `verification_tier`, `working_eligible`, `runtime_scope` |

### Views
- `all_model_inventory` - Union of Build models + gateway-only IDs

### Export Databases
| Database | Location | Purpose |
|----------|----------|---------|
| `verified-working.sqlite3` | `exports/` | Live-verified hosted models only |
| `free-downloadable-verified.sqlite3` | `strict-output/` | Strict: only live-passed, no gateway ghosts, no partner labels |
| `unified-nvidia-nim.sqlite3` | `unified-output/` | Full union inventory |

---

## Data Statistics (as of 2026-07-15)

| Metric | Count |
|--------|-------|
| Build index total | 140 |
| Active non-deprecated Build models | 135 |
| Gateway `/v1/models` inventory | 116 |
| Gateway IDs mapped to active Build | 63 |
| Gateway-only IDs | 53 |
| Union inventory (Build ∪ Gateway) | 188 |
| Live inference verified (working DB) | 55 |
| Official downloadable contract tier | 68 |
| Official specialized transport tier | 5 |
| Official contract unverified tier | 1 |
| Live-test failed (excluded from working) | 6 |

---

## Verification Tiers (Policy)

| Tier | Description | Working DB Eligible |
|------|-------------|---------------------|
| `live_inference_verified` | HTTP 2xx on hosted free endpoint | ✅ Yes |
| `official_contract_downloadable` | Active official NIM, requires local GPU/container | ❌ No |
| `official_contract_specialized_transport` | gRPC, media, private access, special infra needed | ❌ No |
| `official_contract_unverified` | Official Build listing, no safe live test completed | ❌ No |
| `live_test_failed` | Timeout/404/5xx; retained in audit, excluded from working | ❌ No |

**Policy:** Gateway-only IDs are preserved in unified inventory but NOT promoted to strict model table without real inference pass. Mere presence in `/v1/models` = inventory evidence, not proof of working operation.

---

## Export Artifacts

### `exports/` (Full Audit)
| File | Format | Description |
|------|--------|-------------|
| `active-catalog.json` | JSON | Full active catalog with operations & examples |
| `active-catalog.md` | Markdown | Human-readable catalog |
| `verified-working.json` | JSON | Only live-verified models |
| `verified-working.md` | Markdown | Working models with runnable examples |
| `verified-working.sqlite3` | SQLite | Working DB for production routing |
| `models.csv` | CSV | Summary: catalog_id, served_id, availability, status, build_url |
| `gateway-reconciliation.*` | JSON/MD | Gateway/Build reconciliation report |
| `tiered-audit.*` | JSON/MD | 4-tier audit report |
| `upstream-audit.*` | JSON/MD | Upstream endpoint validation |

### `strict-output/` (Production-Ready)
| File | Format | Description |
|------|--------|-------------|
| `free-downloadable-verified.sqlite3` | SQLite | Strict: only live-passed, no gateway-only, no partner labels |
| `free-downloadable-verified.json` | JSON | Strict JSON export |
| `free-downloadable-verified.md` | Markdown | Strict markdown |
| `free-downloadable-verified.csv` | CSV | Strict CSV |

### `unified-output/` (Complete Union)
| File | Format | Description |
|------|--------|-------------|
| `unified-inventory.sqlite3` | SQLite | Full union (Build + gateway-only) |
| `unified-inventory.json` | JSON | Full union JSON |
| `unified-inventory.md` | Markdown | Full union markdown |
| `unified-inventory.csv` | CSV | Full union CSV |

---

## Pipeline Scripts

### `bin/build-strict.sh` (Strict Production Pipeline)
```bash
# Required: NVIDIA_API_KEY for live verification
# Optional: NIM_WORKERS (default 16), NIM_RPM (default 20), NIM_TIMEOUT (default 60), NIM_VERIFY_TIMEOUT (default 240)

NVIDIA_API_KEY='nvapi-...' bin/build-strict.sh
```

**Stages:**
1. `audit_catalog.py build` - Build catalog from Build.nvidia.com
2. `ingest_gateway.py` - Ingest `/v1/models` + optional verify-unmapped
3. `audit_catalog.py verify` - Live verification of free endpoints
4. `audit_grpc_health.py` - gRPC health audit
5. `audit_upstreams.py` - Upstream endpoint audit
6. `finalize_audit.py` - Tiered audit finalization
7. `audit_catalog.py export` - Catalog export
8. `export_unified.py` - Unified export
9. `export_strict.py` - Strict export
10. `validate_project.py` - Full validation

### `bin/update-catalog.sh` (Refresh Pipeline)
```bash
# Without API key: Build discovery only
bin/update-catalog.sh

# With API key: Add gateway ingestion
NVIDIA_API_KEY='nvapi-...' bin/update-catalog.sh

# With API key + live verification
NVIDIA_API_KEY='nvapi-...' NIM_VERIFY=1 bin/update-catalog.sh
```

### Automated Update
```bash
chmod +x bin/update-catalog.sh
NIM_VERIFY=0 bin/update-catalog.sh  # Set NIM_VERIFY=1 only for live tests + credit use
```

---

## Requirements

```txt
requests>=2.32,<3
grpcio>=1.70,<2
grpcio-health-checking>=1.70,<2
```

Python: 3.10+ (tested on 3.11+)

---

## Security Audit

### Secret Scanning
✅ **PASS** - `validate_project.py` includes regex scan for `nvapi-[A-Za-z0-9_-]{20,}` pattern across all non-binary files. No secrets found in repository.

### API Key Handling
- ✅ API key read **only from environment variable** `NVIDIA_API_KEY`
- ✅ Never persisted to disk or database
- ✅ Passed only to authenticated HTTP requests (`/v1/models`, gRPC, live verify)
- ✅ Shell scripts require explicit export: `export NVIDIA_API_KEY='nvapi-...'`

### Data Privacy
- ✅ Verification table stores only: status, HTTP code, latency, error excerpt (≤1500 chars), payload SHA256
- ✅ No API keys, full request bodies, or sensitive response data persisted
- ✅ SQLite databases contain only public catalog metadata + verification status

---

## Validation Suite Results

`validate_project.py` performs:

| Check | Description | Status |
|-------|-------------|--------|
| SQLite Integrity | `PRAGMA integrity_check` = ok | ✅ |
| Foreign Keys | `PRAGMA foreign_key_check` = none | ✅ |
| Required Tables | All 10 core tables exist | ✅ |
| Cardinality | `all_model_inventory` = models + gateway-only | ✅ |
| Hosted Sync | `hosted_inventory` = gateway mapped count | ✅ |
| Build Completeness | Every Build model has ≥1 operation | ✅ |
| Examples | Every Build model has cURL + Node.js | ✅ |
| URL Validation | No `/v1/v1/` duplicate paths | ✅ |
| Upstream Audit | All upstream audits matched | ✅ |
| Strict DB | Only `verified_working` models | ✅ |
| Strict Filter | No gateway-only ghosts in strict | ✅ |
| Strict FK | No dangling gateway mappings | ✅ |
| Partner Filter | No partner labels in strict | ✅ |
| Secret Scan | No `nvapi-` keys in any text file | ✅ |

**Result:** `ALL CHECKS PASSED; Build=135, gateway=116, union=188`

---

## Code Quality Assessment

### Strengths
1. **Modular architecture** - Clear separation: scraper, auditor, gateway, gRPC, upstreams, exporters, validator
2. **Idempotent operations** - `DELETE FROM` + `INSERT` pattern ensures clean rebuilds
3. **Concurrency control** - ThreadPoolExecutor with configurable workers + RPM limiting
4. **Comprehensive error handling** - Graceful degradation, detailed error logging, continue-on-error
5. **Rich data model** - 10 tables + view capturing full lifecycle: catalog → operations → examples → verification → audit
6. **Tiered verification policy** - Honest classification, no false "working" claims
7. **Multiple export formats** - JSON, MD, CSV, SQLite for different consumers
8. **Self-validation** - `validate_project.py` catches regressions automatically
9. **Documentation** - Excellent README, DATA_DICTIONARY, PATCH_NOTES

### Areas for Improvement
1. **Type hints** - Partial type annotations; consider full typing for better IDE support
2. **Test coverage** - No pytest/unit tests found; validation is integration-only
3. **Configuration** - Hardcoded defaults in scripts; consider config file (YAML/TOML)
4. **Logging** - Uses `print()` to stderr; consider structured logging (structlog)
5. **Error recovery** - No checkpoint/resume for long-running pipeline stages
6. **Dependencies** - `grpcio` + `grpcio-health-checking` are heavy; optional extra?

---

## Git Repository Status

### Current State
- **Not a git repository** (no `.git` directory)
- **No remote configured**
- **Files present:** 20 Python scripts, 2 shell scripts, 4 markdown docs, 3 export directories, 1 SQLite DB

### Recommended .gitignore
```gitignore
# Data & exports (regenerated by pipeline)
data/*.sqlite3
exports/
strict-output/
unified-output/
__pycache__/
*.pyc
.venv/
.env
*.log

# Keep schema/docs
!DATA_DICTIONARY.md
!README.md
!PATCH_NOTES.md
!requirements.txt
```

### Files to Track
| Category | Files |
|----------|-------|
| **Core Python** | `audit_catalog.py`, `nvidia_build_catalog_scraper.py`, `ingest_gateway.py`, `audit_grpc_health.py`, `audit_upstreams.py`, `finalize_audit.py`, `export_unified.py`, `export_strict.py`, `validate_project.py`, `catalog_service.py` |
| **Pipeline Scripts** | `bin/build-strict.sh`, `bin/update-catalog.sh` |
| **Documentation** | `README.md`, `DATA_DICTIONARY.md`, `PATCH_NOTES.md`, `AUDIT_REPORT.md` |
| **Config** | `requirements.txt` |

### Files to Exclude (Generated)
| Directory | Contents |
|-----------|----------|
| `data/` | `active_nvidia_nim.sqlite3` (regenerated) |
| `exports/` | All audit exports (regenerated) |
| `strict-output/` | Strict exports (regenerated) |
| `unified-output/` | Unified exports (regenerated) |

---

## GitHub Repository Creation Plan

### Repository: `nvidia-nim__model_fetcher`

```bash
# 1. Initialize git
cd /root/project/nvidia-nim_model_fetcher
git init

# 2. Create .gitignore
cat > .gitignore << 'EOF'
data/*.sqlite3
exports/
strict-output/
unified-output/
__pycache__/
*.pyc
.venv/
.env
*.log
.DS_Store
EOF

# 3. Initial commit
git add .
git commit -m "feat: initial commit - NVIDIA NIM Model Fetcher

Complete toolkit for discovering, cataloging, auditing, and verifying NVIDIA NIM
models from build.nvidia.com/models.

- Build catalog scraper (Next.js Flight + OpenAPI extraction)
- Gateway /v1/models reconciliation
- Live inference verification (free endpoints)
- gRPC/NVCF health audit
- Upstream endpoint validation (7 families)
- Tiered verification: live_verified, downloadable, specialized, unverified
- Multi-format exports: JSON, MD, CSV, SQLite (unified + strict)
- Automated pipeline with validation suite
- Secret scanning + API key hygiene

Stats: Build=140, Active=135, Gateway=116, Union=188, Verified=55"

# 4. Create GitHub repo and push
gh repo create nvidia-nim__model_fetcher --private --source=. --push
# OR for public:
gh repo create nvidia-nim__model_fetcher --public --source=. --push
```

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Build.nvidia.com HTML structure changes | Medium | High | Scraper uses robust Flight/OpenAPI extraction; monitor for breakage |
| API key rotation/leak | Low | Critical | Never persisted; env var only; secret scan in validator |
| Gateway schema changes | Low | Medium | Minimal fields (id, object, created, owned_by); resilient mapping |
| gRPC health ≠ inference | Low | Medium | Explicit policy: health ≠ inference; tiered audit prevents confusion |
| Rate limiting / IP ban | Medium | Medium | Configurable RPM (default 20), timeout, retry logic |
| Large SQLite files in git | Low | Medium | .gitignore excludes all generated DBs/exports |

---

## Recommendations

### Immediate (Pre-Push)
1. ✅ Add `.gitignore` (provided above)
2. ✅ Verify `validate_project.py` passes on clean checkout
3. ✅ Confirm no API keys in any file (secret scan passes)

### Short-term
1. Add pytest unit tests for core functions (`norm`, `catalog_id`, `flight_strings`, etc.)
2. Add `pyproject.toml` with optional dependencies (`grpc` as extra)
3. Add GitHub Actions workflow for CI (lint, type-check, validate on PR)
4. Consider `uv` or `poetry` for dependency management

### Long-term
1. Add resume/checkpoint capability for long pipeline runs
2. Structured logging with log levels
3. Configuration file (YAML) for pipeline parameters
4. Web UI for browsing audit results
5. Scheduled automation (GitHub Actions cron) for periodic catalog refresh

---

## Sign-off

**Auditor:** Claude Code (NVIDIA Nemotron-3-Ultra)  
**Date:** 2026-07-22  
**Status:** ✅ **READY FOR GITHUB PUBLICATION**

All validation checks pass. No secrets detected. Architecture is sound. Documentation is comprehensive. Pipeline is production-ready with strict verification policy.