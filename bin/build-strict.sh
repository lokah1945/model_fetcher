#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; cd "$ROOT"
: "${NVIDIA_API_KEY:?NVIDIA_API_KEY is required for strict live verification}"
DB="${NIM_DB:-data/active_nvidia_nim.sqlite3}"
WORKERS="${NIM_WORKERS:-16}"
RPM="${NIM_RPM:-20}"
TIMEOUT="${NIM_TIMEOUT:-60}"
VERIFY_TIMEOUT="${NIM_VERIFY_TIMEOUT:-240}"

python audit_catalog.py --database "$DB" build --workers "$WORKERS" --timeout "$TIMEOUT"

GATEWAY_VERIFY_ARGS=()
if [[ "${NIM_GATEWAY_VERIFY:-1}" == "1" ]]; then
  GATEWAY_VERIFY_ARGS+=(--verify-unmapped)
fi
python ingest_gateway.py --database "$DB" --output exports \
  "${GATEWAY_VERIFY_ARGS[@]}" --rpm "$RPM" --timeout "$VERIFY_TIMEOUT"

python audit_catalog.py --database "$DB" verify --rpm "$RPM" --timeout "$VERIFY_TIMEOUT"
python audit_grpc_health.py --database "$DB" --rpm "$RPM" --timeout "$VERIFY_TIMEOUT"
python audit_upstreams.py --database "$DB" --output exports --workers "$WORKERS" --timeout "$TIMEOUT"
python finalize_audit.py --database "$DB" --output exports --workers "$WORKERS" --timeout "$TIMEOUT"
python audit_catalog.py --database "$DB" export --output exports
python export_unified.py --database "$DB" --output unified-output
python export_strict.py --database "$DB" --output strict-output
python validate_project.py --database "$DB" --strict strict-output/free-downloadable-verified.sqlite3
