#!/usr/bin/env bash
# Validation runner for NVIDIA NIM Model Registry
# Runs all validation checks: schema, pytest tests, and summary verification

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PROJECT_ROOT"

# Use python3 by default; override with PYTHON=... if needed.
PYTHON="${PYTHON:-python3}"

echo "========================================="
echo "NVIDIA NIM Model Registry Validation"
echo "========================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Track overall success
ALL_PASSED=true

run_check() {
    local name="$1"
    local cmd="$2"
    echo -e "${YELLOW}Running: $name${NC}"
    echo "Command: $cmd"
    echo "---"
    if eval "$cmd"; then
        echo -e "${GREEN}✓ PASSED: $name${NC}"
        echo ""
        return 0
    else
        echo -e "${RED}✗ FAILED: $name${NC}"
        echo ""
        ALL_PASSED=false
        return 1
    fi
}

# 1. JSON Schema validation using jsonschema CLI
run_check "JSON Schema Validation (jsonschema CLI)" \
    "$PYTHON -m jsonschema -i nvidia-nim-model.json schema/model.schema.json" || true

# 2. Python pytest validation (all tests except network)
run_check "Python Validation (pytest - no network)" \
    "$PYTHON -m pytest validate.py -v -m 'not network' --tb=short" || true

# 3. Python pytest validation (with network tests - optional, may fail due to rate limits)
echo -e "${YELLOW}Running: Python Validation (pytest - with network, may fail due to rate limits)${NC}"
echo "Command: $PYTHON -m pytest validate.py -v -m 'network' --tb=short"
echo "---"
if $PYTHON -m pytest validate.py -v -m "network" --tb=short; then
    echo -e "${GREEN}✓ PASSED: Network tests${NC}"
else
    echo -e "${YELLOW}⚠ Network tests failed (expected - rate limits, DNS, etc.)${NC}"
fi
echo ""

# 4. Quick sanity checks (using Python scripts to avoid quoting issues)
run_check "Quick Check: Model count matches source" \
    "$PYTHON << 'PYEOF'
import json
d = json.load(open('nvidia-nim-model.json'))
assert len(d['models']) == d['source']['unique_models_in_md'], f'Count mismatch: {len(d[\"models\"])} vs {d[\"source\"][\"unique_models_in_md\"]}'
print(f'OK: {len(d[\"models\"])} models')
PYEOF" || true

run_check "Quick Check: No duplicate IDs" \
    "$PYTHON << 'PYEOF'
import json
d = json.load(open('nvidia-nim-model.json'))
ids = [m['id'] for m in d['models']]
dup = set([x for x in ids if ids.count(x) > 1])
assert not dup, f'Duplicates: {dup}'
print('OK: No duplicate IDs')
PYEOF" || true

run_check "Quick Check: No placeholder publisher" \
    "$PYTHON << 'PYEOF'
import json
d = json.load(open('nvidia-nim-model.json'))
bad = [m for m in d['models'] if m['publisher'] == 'qc69jvmznzxy']
assert not bad, f'Found {len(bad)} models with placeholder publisher'
print('OK: No placeholder publisher')
PYEOF" || true

run_check "Quick Check: Summary totals match" \
    "$PYTHON << 'PYEOF'
import json
d = json.load(open('nvidia-nim-model.json'))
s = d['summary']
m = d['models']
assert s['total_catalog_models'] == len(m), 'total_catalog_models mismatch'
assert sum(s['by_status'].values()) == len(m), 'by_status sum mismatch'
assert sum(s['by_publisher'].values()) == len(m), 'by_publisher sum mismatch'
assert sum(s['by_type'].values()) == len(m), 'by_type sum mismatch'
print('OK: All summary totals match')
PYEOF" || true

run_check "Quick Check: Secret scan" \
    "$PYTHON << 'PYEOF'
import json, re
d = json.load(open('nvidia-nim-model.json'))
patterns = [r'nvapi-[a-zA-Z0-9_-]{20,}', r'sk-[a-zA-Z0-9]{20,}', r'ghp_[a-zA-Z0-9]{36}']
txt = json.dumps(d)
found = []
for p in patterns:
    found.extend(re.findall(p, txt, re.I))
assert not found, f'Secrets found: {found[:5]}'
print('OK: No secrets detected')
PYEOF" || true

echo "========================================="
if $ALL_PASSED; then
    echo -e "${GREEN}ALL VALIDATIONS PASSED${NC}"
    echo "========================================="
    exit 0
else
    echo -e "${RED}SOME VALIDATIONS FAILED${NC}"
    echo "========================================="
    exit 1
fi