#!/usr/bin/env python3
"""Fail-fast structural and data-integrity validation for generated artifacts."""
import argparse, glob, re, sqlite3, sys
from pathlib import Path

def check(ok, msg, errors):
    print(('PASS ' if ok else 'FAIL ') + msg)
    if not ok: errors.append(msg)

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--database', default='data/active_nvidia_nim.sqlite3')
    p.add_argument('--strict', default='strict-output/free-downloadable-verified.sqlite3')
    a = p.parse_args()
    errors = []

    db = sqlite3.connect(a.database)
    db.row_factory = sqlite3.Row

    check(db.execute('pragma integrity_check').fetchone()[0] == 'ok', 'main SQLite integrity', errors)
    check(not db.execute('pragma foreign_key_check').fetchall(), 'main foreign keys', errors)

    tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    required = {'models', 'operations', 'examples', 'verification', 'gateway_models', 'gateway_verification', 'gateway_docs', 'grpc_health_audit', 'model_audit', 'upstream_audit'}
    check(required <= tables, 'all required tables exist', errors)

    models = db.execute('select count(*) from models').fetchone()[0]
    gateway = db.execute('select count(*) from gateway_models').fetchone()[0]
    gateway_only = db.execute('select count(*) from gateway_models where mapped_catalog_id is null').fetchone()[0]

    has_view = db.execute("select 1 from sqlite_master where type='view' and name='all_model_inventory'").fetchone() is not None
    if has_view:
        view = db.execute('select count(*) from all_model_inventory').fetchone()[0]
        check(view == models + gateway_only, 'unified inventory cardinality', errors)
    else:
        check(False, 'unified inventory view exists (run a build first)', errors)
        view = None

    mapped = db.execute('select count(distinct mapped_catalog_id) from gateway_models where mapped_catalog_id is not null').fetchone()[0]
    hosted = db.execute('select count(*) from models where hosted_inventory=1').fetchone()[0]

    # --- Multi-provider catalog (providers.py) -------------------------------
    if 'provider_models' in tables:
        prov_rows = db.execute('select provider, count(*), sum(free) from provider_models group by 1').fetchall()
        prov_counts = {r[0]: (r[1], r[2] or 0) for r in prov_rows}
        expected_providers = {'openrouter', 'nous', 'opencode', 'blackbox', 'vercel'}
        fetched = set(prov_counts)
        check(fetched <= expected_providers, 'provider ids are known', errors)
        for prov, (total, free) in sorted(prov_counts.items()):
            check(total > 0, f'provider {prov} has models ({total}, {free} free)', errors)
            check(free <= total, f'provider {prov} free count sane', errors)
        bad_price = db.execute(
            'select count(*) from provider_models where free=1 and '
            '(coalesce(price_input_per_1m,0)>0 or coalesce(price_output_per_1m,0)>0)'
        ).fetchone()[0]
        check(bad_price == 0, 'no free-flagged provider model carries a nonzero price', errors)
        neg_price = db.execute(
            'select count(*) from provider_models where '
            'coalesce(price_input_per_1m,0)<0 or coalesce(price_output_per_1m,0)<0'
        ).fetchone()[0]
        check(neg_price == 0, 'no provider model carries a negative price', errors)
        missing_endpoint = db.execute(
            "select count(*) from provider_models where endpoint is null or endpoint=''"
        ).fetchone()[0]
        check(missing_endpoint == 0, 'every provider model has an endpoint', errors)
    else:
        print('SKIP provider catalog (run `python providers.py` / `make providers`)')

    check(mapped == hosted, 'hosted_inventory synchronized with gateway mapping', errors)

    check(db.execute("select count(*) from models m where not exists(select 1 from operations o where o.catalog_id=m.catalog_id)").fetchone()[0] == 0, 'every Build model has operation', errors)
    check(db.execute("select count(*) from models m where not exists(select 1 from operations o join examples e on e.operation_id=o.id where o.catalog_id=m.catalog_id and e.language='curl')").fetchone()[0] == 0, 'every Build model has cURL', errors)
    check(db.execute("select count(*) from models m where not exists(select 1 from operations o join examples e on e.operation_id=o.id where o.catalog_id=m.catalog_id and e.language='node')").fetchone()[0] == 0, 'every Build model has Node.js', errors)
    check(db.execute("select count(*) from models m where not exists(select 1 from operations o join examples e on e.operation_id=o.id where o.catalog_id=m.catalog_id and e.language='python')").fetchone()[0] == 0, 'every Build model has Python', errors)
    check(db.execute("select count(*) from operations where endpoint_url like '%/v1/v1/%'").fetchone()[0] == 0, 'no duplicate /v1/v1 upstream', errors)
    check(db.execute('select count(*) from upstream_audit where matched!=1').fetchone()[0] == 0, 'all upstream audits match', errors)

    if Path(a.strict).exists():
        s = sqlite3.connect(a.strict)
        check(s.execute('pragma integrity_check').fetchone()[0] == 'ok', 'strict SQLite integrity', errors)
        check(not s.execute('pragma foreign_key_check').fetchall(), 'strict foreign keys', errors)
        check(s.execute("select count(*) from models where live_status!='verified_working'").fetchone()[0] == 0, 'strict contains only live-passed models', errors)
        check(s.execute('select count(*) from gateway_models where mapped_catalog_id is null').fetchone()[0] == 0, 'strict has no gateway-only ghosts', errors)
        check(s.execute('select count(*) from gateway_models where mapped_catalog_id not in (select catalog_id from models)').fetchone()[0] == 0, 'strict has no dangling gateway mappings', errors)
        check(s.execute("select count(*) from models where partner_endpoint!=0 or nim_types_json like '%Partner Endpoint%'").fetchone()[0] == 0, 'strict hides partner labels', errors)

    secret = re.compile(r'(nvapi-[A-Za-z0-9_-]{20,}|sk-or-v1-[A-Za-z0-9_-]{16,})')
    skip_dirs = {'.git', '.venv', 'venv', 'env', '__pycache__', 'node_modules', '.run'}
    hits = []
    for path in glob.glob('**/*', recursive=True):
        pth = Path(path)
        if set(pth.parts) & skip_dirs:
            continue
        if pth.is_file() and pth.suffix not in ('.sqlite3', '.zip', '.pyc', '.pyo'):
            try:
                if secret.search(pth.read_text(errors='ignore')):
                    hits.append(path)
            except:
                pass
    check(not hits, 'no persisted API key (NVIDIA nvapi- / OpenRouter sk-or-v1-)', errors)

    # --- FIX: Validate examples have correct model IDs (excluding /status and management endpoints) ---
    print('=== Validating example model IDs ===')
    # Get operation IDs to exclude: /status and management endpoints (GET, no model field needed)
    excluded_paths = {
        '/status/{requestId}',
        '/v1/health/live', '/v1/health/ready', '/v1/metrics', '/v1/license',
        '/v1/metadata', '/v1/manifest', '/v1/version'
    }
    excluded_op_ids = {r[0] for r in db.execute(f"select id from operations where path in ({','.join('?'*len(excluded_paths))})", tuple(excluded_paths))}

    # Check cURL examples - only for operations that should have model field
    curl_missing = []
    placeholders = ','.join('?' * len(excluded_op_ids)) if excluded_op_ids else 'SELECT NULL WHERE 0'
    params = tuple(excluded_op_ids) if excluded_op_ids else ()

    for row in db.execute(f"""
        select m.catalog_id, m.served_model_id, o.path, o.id, e.code
        from models m
        join operations o on o.catalog_id = m.catalog_id
        join examples e on e.operation_id = o.id
        where e.language = 'curl' and e.runnable = 1
        and o.id not in ({placeholders})
    """, params):
        code = row['code']
        served_id = row['served_model_id']
        # Look for model field in JSON - only for POST/PUT with JSON body
        has_model = False
        if served_id in code:
            if re.search(r'"model"\s*:\s*"' + re.escape(served_id) + r'"', code):
                has_model = True
        if not has_model:
            curl_missing.append(f"{row['catalog_id']} ({row['path']})")

    if curl_missing:
        for m in curl_missing[:10]:  # Show first 10
            print(f'  FAIL: {m} curl missing served_model_id in model field')
        if len(curl_missing) > 10:
            print(f'  ... and {len(curl_missing) - 10} more')
        errors.append('cURL examples missing served_model_id')
    else:
        print('  PASS: All cURL examples have served_model_id in model field (excl. status/mgmt)')

    # Check Node.js examples
    node_missing = []
    for row in db.execute(f"""
        select m.catalog_id, m.served_model_id, o.path, o.id, e.code
        from models m
        join operations o on o.catalog_id = m.catalog_id
        join examples e on e.operation_id = o.id
        where e.language = 'node' and e.runnable = 1
        and o.id not in ({placeholders})
    """, params):
        code = row['code']
        served_id = row['served_model_id']
        # Check for either served_model_id in model field OR baseURL pattern
        has_model = False
        if re.search(r'"model"\s*:\s*"' + re.escape(served_id) + r'"', code):
            has_model = True
        elif 'baseURL' in code:
            has_model = True
        if not has_model:
            node_missing.append(f"{row['catalog_id']} ({row['path']})")

    if node_missing:
        for m in node_missing[:10]:
            print(f'  FAIL: {m} node missing served_model_id/baseURL')
        if len(node_missing) > 10:
            print(f'  ... and {len(node_missing) - 10} more')
        errors.append('Node.js examples missing served_model_id or baseURL')
    else:
        print('  PASS: All Node.js examples have served_model_id or baseURL (excl. status/mgmt)')

    # Check Python examples: runnable JSON examples must carry the served model
    # id ('model': '<id>' in the payload literal) and be syntactically valid.
    import ast
    py_missing = []
    py_invalid = []
    for row in db.execute(f"""
        select m.catalog_id, m.served_model_id, o.path, o.id, e.code
        from models m
        join operations o on o.catalog_id = m.catalog_id
        join examples e on e.operation_id = o.id
        where e.language = 'python' and e.runnable = 1
        and o.id not in ({placeholders})
    """, params):
        code = row['code']
        served_id = row['served_model_id']
        try:
            ast.parse(code)
        except SyntaxError:
            py_invalid.append(f"{row['catalog_id']} ({row['path']})")
            continue
        if not re.search(r"'model'\s*:\s*'" + re.escape(served_id) + r"'", code):
            py_missing.append(f"{row['catalog_id']} ({row['path']})")

    if py_invalid:
        for m in py_invalid[:10]:
            print(f'  FAIL: {m} python example does not parse')
        errors.append('Python examples with syntax errors')
    if py_missing:
        for m in py_missing[:10]:
            print(f'  FAIL: {m} python missing served_model_id in payload')
        if len(py_missing) > 10:
            print(f'  ... and {len(py_missing) - 10} more')
        errors.append('Python examples missing served_model_id')
    if not py_invalid and not py_missing:
        print('  PASS: All Python examples parse and carry served_model_id (excl. status/mgmt)')

    if errors:
        print(f'FAILED: {len(errors)} checks', file=sys.stderr)
        return 1
    print(f'ALL CHECKS PASSED; Build={models}, gateway={gateway}, union={view}')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())