#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; cd "$ROOT"
DB="${NIM_DB:-data/active_nvidia_nim.sqlite3}"
WORKERS="${NIM_WORKERS:-16}"; RPM="${NIM_RPM:-20}"; TIMEOUT="${NIM_TIMEOUT:-60}"; VERIFY_TIMEOUT="${NIM_VERIFY_TIMEOUT:-120}"
python audit_catalog.py --database "$DB" build --workers "$WORKERS" --timeout "$TIMEOUT"
# Multi-provider catalogs (OpenRouter, Nous Portal, opencode Zen, Blackbox AI,
# Vercel AI Gateway) from each official source; key-less. A single provider
# outage degrades gracefully (recorded in provider_fetch_runs).
python providers.py --database "$DB" --output exports --timeout "$TIMEOUT"
if [[ -n "${NVIDIA_API_KEY:-}" ]]; then
  python ingest_gateway.py --database "$DB" --output exports --rpm "$RPM" --timeout "$VERIFY_TIMEOUT"
  if [[ "${NIM_VERIFY:-0}" == "1" ]]; then
    python audit_catalog.py --database "$DB" verify --rpm "$RPM" --timeout "$VERIFY_TIMEOUT"
    python audit_grpc_health.py --database "$DB" --rpm "$RPM" --timeout "$VERIFY_TIMEOUT"
  fi
fi
python audit_upstreams.py --database "$DB" --output exports --workers "$WORKERS" --timeout "$TIMEOUT"
python finalize_audit.py --database "$DB" --output exports --workers "$WORKERS" --timeout "$TIMEOUT"
python audit_catalog.py --database "$DB" export --output exports
python export_unified.py --database "$DB" --output unified-output
# Structural + data-integrity validation (key-less safe: gateway/verify/strict
# checks are skipped automatically when those artifacts are absent).
python validate_project.py --database "$DB"
# Self-contained HTML dashboard of catalog contents + audit results.
python dashboard.py --database "$DB" --output exports/dashboard.html
