# Audit Report — Round 4: Deep From-Zero Audit (2026-07-28)

The most detailed audit round to date. Beyond rebuilding from zero, this round
adds **field verification against live official sources**, **16 deep data
invariants**, **HTTP fuzzing**, **concurrency load**, **git-history secret
scanning**, and **failure-mode drills**. One real defect was found and fixed.

## Methodology & results

### 1. Remote integrity (fresh clone)
- `git clone` → **byte-identical** to the tested workspace (excl. generated)
- Executable bits correct in git index (`install.sh`, `bin/*.sh` = 100755)
- **Secret scan across all 30 commits' blobs** (nvapi-/github_pat_/sk-or-/AKIA/
  private-key patterns): **CLEAN** — including every historical version of `.env`
  (flags only, never keys)

### 2. From-zero `--install` on the clone
- Fresh venv → deps → **153 unit tests passed inside the installer** → catalog
  build (NIM 124 / providers 1,068 / 52 free) → services up, both `ready:200`
- ruff clean on the clone

### 3. Field verification vs LIVE official sources
| Source | DB | Live | Diff |
|---|---|---|---|
| openrouter.ai/api/v1/models | 340 | 340 | **0** |
| models.dev (opencode Zen) | 85 | 85 | **0** |
| ai-gateway.vercel.sh/v1/models | 307 | 307 | **0** |
| build.nvidia.com (3 random model pages) | — | HTTP 200 | live ✅ |

Plus a randomized **free-flag spot check** on 10 OpenRouter models recomputed
from live pricing: all matched the DB.

### 4. Deep data audit — 16 invariants
All PASS after one rule refinement: served-id sanity, canonical Build URLs,
**endpoint-host allowlist** (localhost mgmt endpoints verified to exist *only*
on downloadable/self-hosted models — 54 ops across 9 models, 0 on hosted-only),
no literal keys in examples, tier-vector consistency, free-ratio sanity,
price/context outliers, fetch freshness, raw-JSON roundtrip, dashboard-vs-DB
KPIs, export-vs-table counts, no empty identity fields, FREE_ONLY floor
(cannot be bypassed with `free_flag=False`; paid direct lookup returns None).

### 5. 🐛 Defect found & fixed: incomplete `--update` exports
`install.sh --update` skipped `audit_catalog.py export` and
`export_unified.py`, so `exports/active-catalog.json`, `models.csv`, and
`unified-output/` were **missing after an install.sh-driven refresh** (the
Makefile/bin pipeline was unaffected). Fixed, re-verified on the clone
(full export set now produced), and covered by a regression test.

### 6. HTTP fuzzing (15 malformed-input cases)
SQL-injection attempts (parameterized queries — `/stats` intact afterwards),
path traversal, null bytes, 10 KB queries, 5 KB paths, script tags in params,
absurd limits: **zero 5xx, zero crashes**. Two cases initially flagged
(`limit=` empty, huge negative limit) proved to be *graceful clamping*
(default 50 / clamp to 1), not defects.

### 7. Concurrency & load
- **HTTP**: 200 requests, 32-way parallel across 8 routes → **200×200 OK**,
  p50 26 ms, p95 1.2 s (dashboard renders), 0 errors
- **MCP**: 10 simultaneous client sessions on :9100 → 10/10 OK, each
  re-verifying stats + FREE_ONLY

### 8. Failure-mode drills
- Stale PID file (dead pid 99999999) → `--status` correctly reports stopped,
  file auto-cleaned, `--stop` remains safe
- `--restart` under active clients → clean handover, ready:200 after

## Verdict

**PASS.** One real defect (incomplete `--update` export set) found, fixed,
regression-tested (154 tests total), and pushed. Data layer proven equal to
live official sources at audit time; security posture re-confirmed including
full git history; runtime robust under fuzz + concurrent load.
