# Audit Report — Round 3: Full From-Zero Re-Audit (2026-07-28)

Independent re-audit of v2.0.0 starting from absolute zero: a **fresh
`git clone` from GitHub** (not the working tree), no prior data, every
artifact rebuilt, both transports exercised live. This validates that what is
*pushed* is what *works*.

## Methodology

1. `git clone` → diff vs working tree → **byte-identical** (remote = tested code)
2. Fresh dependency install → lint → unit tests ×2 → import sanity (16 modules)
3. `NIM_VERIFY=0 bin/update-catalog.sh` on the clone with zero prior state
4. `validate_project.py` (29 PASS) **plus 9 independent cross-checks written
   fresh for this audit** (not reusing project validation code)
5. Live HTTP audit with auth + rate limit active; live MCP audit
6. Security scan of all tracked files; dashboard-vs-DB consistency proof

## Results — every gate green

### Code & tests (fresh clone)

| Check | Result |
|---|---|
| Remote == tested working tree | ✅ identical (excl. generated artifacts) |
| ruff lint | ✅ All checks passed |
| Unit tests (2 consecutive runs) | ✅ 139 passed, 139 passed |
| Import sanity | ✅ 16/16 modules, version 2.0.0 |

### Pipeline from zero (clone, no prior data)

| Stage | Result |
|---|---|
| NIM Build discovery | index 139 → **124 active**, 200 operations, **0 page errors** |
| Providers (5/5 official sources) | openrouter 340 (18 free) · nous 289 (5) · opencode 85 (24) · blackbox 47 (2) · vercel 307 (3) — **1,068 total, 52 free** |
| Upstream audit | 200/200 matched |
| validate_project | **29/29 PASS**, 0 FAIL |
| Dashboard | generated, consistent with DB (proven below) |

Catalog drift noted: OpenRouter 341→340 since the previous run (one model
removed upstream). Expected behavior — counts are documented as drifting and
the daily CI run tracks this.

### Independent cross-checks (new code, not project validators)

All **ALL CLEAN**: no duplicate ids (NIM + provider) · no orphaned
operations/examples · model_audit covers 124/124 · all 200 Python examples
`ast.parse` · all JSON columns parse · no free-flagged model with a price ·
no insecure (plain-http) endpoints · **no secret-like strings anywhere in the
DB** (nvapi-/github_pat_/sk- patterns) · 5/5 provider fetch runs `ok`.

### Live HTTP transport (auth token + RATE_LIMIT_RPM=5 active)

```
health(open): 200      ready(open): 200          <- probes open for orchestrators
stats(noauth): 401     stats(badtok): 401        <- bearer auth enforced
stats(auth): 200       dashboard: 200 (79,924 B)
FREE_ONLY: enforced — 52/52 provider models free
paid lookup: 404       rate limit after burst: 429
metrics: 31 catalog_* series, catalog_free_only 1, catalog_nim_models 124
```

### Live MCP transport

```
registry: 11 tools, 4 resources, 3 templates, 1 prompt — COMPLETE
get_stats: active=124, v2.0.0, audit_populated=True
FREE_ONLY on MCP: 52 models, all free; paid lookup blocked
python example served (integrate.api.nvidia.com endpoint)
recommend "embed documents for RAG" -> baai/bge-m3 (task->modality inference works)
resource providers://opencode/models: 24 free models (filtered)
```

### Security posture

- `git grep` over all tracked files for key patterns: **clean**
- Tracked `.env` contains exactly one line: `FREE_ONLY=yes` (flags only)
- `.env.local` confirmed gitignored
- DB content scan: no secret-like strings in any table

### Dashboard integrity

Programmatic assertion that the rendered dashboard equals the database:
NIM KPI = 124, provider KPI = 1,068, free = 52, FREE_ONLY badge = yes,
data-quality panel present. ✅

## Conclusion

**Round-3 verdict: PASS — production state confirmed reproducible from a
clean clone.** No new defects found. The only observation is routine upstream
catalog drift (OpenRouter −1 model), which the system handles by design.

Standing recommendations (unchanged):
1. Rotate the GitHub PAT used in this conversation.
2. Run `make verify` with `NVIDIA_API_KEY` out-of-band to populate the
   live-verified tier.
3. Deploy behind TLS; set `CATALOG_API_TOKEN` for non-local use.
