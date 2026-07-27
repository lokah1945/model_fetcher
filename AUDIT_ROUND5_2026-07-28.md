# Audit Report — Round 5: Deepest From-Zero Audit (2026-07-28)

Fifth independent audit round, again from absolute zero (fresh GitHub clone),
covering **ten dimensions never audited before**: build determinism, dependency
CVEs, test coverage, rebuild-while-serving races, FD/memory leaks, metrics
counter exactness, rate-limiter thread-safety, MCP protocol conformance
internals, graceful-shutdown under load, and dashboard DOM validity.

## Results matrix

| # | Dimension | Method | Result |
|---|---|---|---|
| 1 | Remote integrity | clone diff vs workspace; exec bits | ✅ identical; 100755 correct |
| 2 | Baseline | 154 tests + ruff on clone | ✅ pass / clean |
| 3 | **Build determinism** | build ×2, semantic diff of 5 tables (2,116 rows) | ✅ **100% identical** (models, operations, examples, provider_models, model_audit) |
| 4 | **Dependency CVEs** | pip-audit on requirements + full env | ✅ **0 known vulnerabilities** (requests 2.33, grpcio 1.83, mcp 1.28.1, starlette 1.3.1, urllib3 2.7 …) |
| 5 | **Test coverage** | coverage.py over serving layer | 79.4% total — catalog_queries **92.9%**, env_config 97.4%, dashboard 90.8%, service 78.0%, mcp_server 69.4%, providers 62.8% |
| 6 | Dead code | vulture (confidence ≥80) on 8 modules | ✅ zero findings |
| 7 | **Rebuild-while-serving race** | client hammering API (50 req/s) during live `build` + `providers` rewrite | ✅ **2,724/2,724 HTTP 200**, zero client-visible errors (SQLite WAL-free rewrite is transactional per table; readers reopen per request) |
| 8 | **FD / memory leak** | /proc inspection across 400 requests | ✅ FDs 7→8, RSS +64 KB — stable |
| 9 | **Metrics exactness** | counter delta after exactly 7 requests; histogram count vs +Inf bucket | ✅ +7 exact; count == +Inf (5,460) |
| 10 | **Rate limiter thread-safety** | 40 concurrent threads, rpm=10, one client | ✅ exactly 10 admitted (no race over/under-admit); per-client isolation verified |
| 11 | **MCP conformance (deep)** | schema audit, unknown-tool semantics, bad-arg types, template resources, prompt render | ✅ 11/11 tools typed object schemas; session survives unknown-tool; bad arg → `isError` (not crash); `nim://models/{p}/{s}[/{lang}]` resolve; prompt renders |
| 12 | **Graceful shutdown under load** | SIGTERM with 8 hammer threads | ✅ zero 5xx, in-flight finished, clean exit |
| 13 | Dashboard DOM | HTML parser: tag balance, script census, event attrs | ✅ 0 balance errors; 1 script (expected); no unexpected handlers |
| 14 | Deploy configs | docker-compose + ci.yml structural assertions | ✅ mcp on 9100, hardening intact; 3 CI jobs, py 3.11-3.13 matrix, 9100 lifecycle smoke |
| 15 | Shell pitfalls | syntax + quoting/eval/timeout scan on install.sh & bin/ | ✅ clean (one false positive on a comment) |

## Observations (not defects)

- **Rate limiter proved itself in the wild**: the first race-test run produced
  429s because the hammering client legitimately exceeded `RATE_LIMIT_RPM=300`
  — correct behavior; rerun with `RATE_LIMIT_RPM=0` gave 2,724/2,724 OK.
- Coverage is intentionally lower in `providers.py` (network fetchers mocked
  in tests) and `mcp_server.py` (thin tool wrappers over the 92.9%-covered
  query layer).

## Improvement shipped from this round

- **CI now has a supply-chain gate**: `pip-audit` runs in the quality job on
  every push/PR/daily run, so a future CVE in any pinned range fails CI.

## Verdict

**PASS — zero new defects.** The system is deterministic, leak-free,
race-safe while rebuilding, metric-exact, protocol-conformant, and its
dependency set carries no known CVEs. Combined with rounds 1–4 (which fixed
modality false-positives, service crash on bad input, MCP python-example gap,
provider price parsing, and the `--update` export gap), the codebase has now
been audited across code, data, security, protocol, runtime, concurrency,
and supply-chain dimensions.
