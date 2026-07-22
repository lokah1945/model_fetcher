#!/usr/bin/env python3
"""Finalize tiered 100% audit coverage for the active Build catalog."""
import argparse, json, re, sqlite3
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
import requests


def now(): return datetime.now(timezone.utc).isoformat()

def api_reference(url,timeout):
    try:
        t=requests.get(url,timeout=timeout,headers={"User-Agent":"Mozilla/5.0 NIM-auditor/3"}).text
        m=re.search(r'<a[^>]+href="([^"]+)"[^>]*>API Reference',t,re.I)
        if not m:m=re.search(r'href="([^"]*(?:docs\.api\.nvidia\.com|docs\.nvidia\.com)[^"]*)"[^>]*[^<]*API Reference',t,re.I)
        return m.group(1).replace('&amp;','&') if m else None
    except Exception:return None

def main():
    p=argparse.ArgumentParser();p.add_argument('--database',default='data/active_nvidia_nim.sqlite3');p.add_argument('--output',default='exports');p.add_argument('--workers',type=int,default=16);p.add_argument('--timeout',type=int,default=45);a=p.parse_args()
    db=sqlite3.connect(a.database);db.row_factory=sqlite3.Row
    db.executescript('''
    CREATE TABLE IF NOT EXISTS model_audit(
      catalog_id TEXT PRIMARY KEY,audited_at TEXT,audit_complete INTEGER,verification_tier TEXT,
      working_eligible INTEGER,runtime_scope TEXT,curl_status TEXT,node_status TEXT,
      api_reference_url TEXT,latest_live_status TEXT,failure_reason TEXT,evidence_json TEXT);
    DELETE FROM model_audit;
    ''')
    models=db.execute('select * from models order by catalog_id').fetchall()
    refs={}
    with ThreadPoolExecutor(max_workers=a.workers) as pool:
        fs={pool.submit(api_reference,m['build_url'],a.timeout):m['catalog_id'] for m in models}
        for f in as_completed(fs):refs[fs[f]]=f.result()
    tiers={};incomplete=[]
    for m in models:
        ops=db.execute('select * from operations where catalog_id=?',(m['catalog_id'],)).fetchall()
        curl=db.execute("select count(*),sum(runnable) from examples e join operations o on o.id=e.operation_id where o.catalog_id=? and e.language='curl'",(m['catalog_id'],)).fetchone()
        node=db.execute("select count(*),sum(runnable) from examples e join operations o on o.id=e.operation_id where o.catalog_id=? and e.language='node'",(m['catalog_id'],)).fetchone()
        latest=db.execute('select * from verification where catalog_id=? order by id desc limit 1',(m['catalog_id'],)).fetchone()
        st=m['live_status'];nims=json.loads(m['nim_types_json'])
        if st in ('verified_working','verified_working_headers'):
            tier='live_inference_verified';eligible=1;failure=None
        elif st in ('timeout','not_served_404','server_error','invalid_request','network_error','auth_failed','rate_limited'):
            tier='live_test_failed';eligible=0;failure=(latest['error'] or latest['response_excerpt'][:500]) if latest else st
        elif st=='not_tested':
            tier='official_contract_specialized_transport';eligible=0;failure='Live inference needs model-specific media, gRPC, private access, or infrastructure.'
        elif 'Download Available' in nims:
            tier='official_contract_downloadable';eligible=0;failure='Official active NIM; self-hosted runtime not deployed in this audit environment.'
        elif 'Partner Endpoint' in nims:
            tier='official_contract_partner';eligible=0;failure='Official active partner model; partner credentials/runtime not available.'
        else:
            tier='official_contract_unverified';eligible=0;failure='Official active Build listing; no safe live test completed.'
        if 'Free Endpoint' in nims:scope='hosted_free'
        elif 'Download Available' in nims:scope='self_hosted'
        elif 'Partner Endpoint' in nims:scope='partner'
        else:scope='specialized'
        cstatus='runnable' if (curl[1] or 0)>0 else 'documented_alternative'
        nstatus='runnable' if (node[1] or 0)>0 else 'documented_alternative'
        # `models` already contains only entries active as of the build run;
        # scheduled future deprecations must not make an active record incomplete.
        complete=bool(m['build_url'] and ops and curl[0] and node[0])
        if not complete:incomplete.append(m['catalog_id'])
        evidence={'build_url':m['build_url'],'served_model_id':m['served_model_id'],'availability':nims,'operations':len(ops),'curl_examples':curl[0],'node_examples':node[0],'latest_verification_id':latest['id'] if latest else None,'docs_llm':'https://docs.nvidia.com/nim/large-language-models/latest/reference/api-reference.html'}
        db.execute('insert into model_audit values(?,?,?,?,?,?,?,?,?,?,?,?)',(m['catalog_id'],now(),int(complete),tier,eligible,scope,cstatus,nstatus,refs.get(m['catalog_id']),st,failure,json.dumps(evidence)))
        tiers[tier]=tiers.get(tier,0)+1
    db.commit()
    out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
    audited=[]
    for m in models:
        d=dict(m);au=dict(db.execute('select * from model_audit where catalog_id=?',(m['catalog_id'],)).fetchone());d['audit']=au;d['operations']=[]
        for op in db.execute('select * from operations where catalog_id=? order by path',(m['catalog_id'],)):
            od=dict(op);od['examples']=[dict(x) for x in db.execute('select language,runnable,code from examples where operation_id=? order by language',(op['id'],))];d['operations'].append(od)
        audited.append(d)
    run=db.execute('select index_total,active_total from audit_runs where status="ok" order by id desc limit 1').fetchone()
    gateway_count=db.execute('select count(*) from gateway_models').fetchone()[0] if db.execute("select 1 from sqlite_master where type='table' and name='gateway_models'").fetchone() else 0
    gateway_only=db.execute('select count(*) from gateway_models where mapped_catalog_id is null').fetchone()[0] if gateway_count else 0
    summary={'official_index_total':run['index_total'] if run else len(models),'active_non_deprecated':len(models),'gateway_models':gateway_count,'gateway_only':gateway_only,'audit_complete':len(models)-len(incomplete),'audit_incomplete':len(incomplete),'working_eligible':sum(x['audit']['working_eligible'] for x in audited),'tiers':tiers}
    (out/'tiered-audit.json').write_text(json.dumps({'generated_at':now(),'summary':summary,'models':audited},ensure_ascii=False,indent=2)+'\n')
    lines=['# NVIDIA NIM Tiered Audit Report','',f'> Generated: {now()}  ',f"> Build index total: **{summary['official_index_total']}**  ",f"> Audit coverage: **{summary['audit_complete']}/{len(models)}** active non-deprecated Build models  ",f"> Gateway `/v1/models`: **{summary['gateway_models']}** ({summary['gateway_only']} gateway-only)  ",f"> Live-working eligible: **{summary['working_eligible']}**",'', '## Verification tiers','', '| Tier | Count |','|---|---:|']
    for k,v in sorted(tiers.items()):lines.append(f'| `{k}` | {v} |')
    lines += ['', '## Policy','', '- `live_inference_verified`: eligible for the working database.', '- Failed live tests remain in the audit catalog but are excluded from working.', '- Downloadable, partner, gRPC, private-access, audio, and video models are contract-verified from official Build/docs but are not falsely labeled live-working.', '- Every active model has a cURL record and a Node.js record; non-HTTP transports explicitly provide an alternative rather than a fabricated HTTP call.','']
    if incomplete:lines += ['## Incomplete records','']+[f'- `{x}`' for x in incomplete]
    (out/'tiered-audit.md').write_text('\n'.join(lines))
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
