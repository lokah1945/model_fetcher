# Integrated audit patch notes

The external agent review was reconciled with live evidence and incorporated as follows.

## Fixed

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
