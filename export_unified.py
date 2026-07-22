#!/usr/bin/env python3
"""Export the union of active Build inventory and /v1/models gateway inventory."""
import argparse,csv,json,shutil,sqlite3
from datetime import datetime,timezone
from pathlib import Path
def now():return datetime.now(timezone.utc).isoformat()
def main():
 p=argparse.ArgumentParser();p.add_argument('--database',default='data/active_nvidia_nim.sqlite3');p.add_argument('--output',default='unified-output');a=p.parse_args();db=sqlite3.connect(a.database);db.row_factory=sqlite3.Row;out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
 build=[dict(x) for x in db.execute('select * from models order by catalog_id')]
 has_gateway=bool(db.execute("select 1 from sqlite_master where type='table' and name='gateway_models'").fetchone())
 gateway=[dict(x) for x in db.execute('select * from gateway_models order by id')] if has_gateway else []
 docs={x['model_id']:dict(x) for x in db.execute('select * from gateway_docs')} if has_gateway else {};ver={}
 for x in db.execute('select * from gateway_verification order by id'):ver[x['model_id']]=dict(x)
 records=[]
 for m in build:
  ops=[]
  for o in db.execute('select * from operations where catalog_id=? order by path',(m['catalog_id'],)):
   z=dict(o);z['examples']=[dict(e) for e in db.execute('select language,runnable,code from examples where operation_id=? order by language',(o['id'],))];ops.append(z)
  g=[x for x in gateway if x['mapped_catalog_id']==m['catalog_id']]
  records.append({'inventory_id':m['catalog_id'],'sources':['build-current']+(['gateway-/v1/models'] if g else []),'build':m,'gateway_models':g,'operations':ops})
 for g in gateway:
  if g['mapped_catalog_id']:continue
  records.append({'inventory_id':g['id'],'sources':['gateway-/v1/models'],'build':None,'gateway_models':[g],'gateway_docs':docs.get(g['id']),'gateway_verification':ver.get(g['id']),'operations':[]})
 latest=db.execute('select index_total from audit_runs where status="ok" order by id desc limit 1').fetchone()
 summary={'build_index_total':latest['index_total'] if latest else len(build),'build_active_non_deprecated':len(build),'gateway_models':len(gateway),'gateway_mapped_to_build':sum(bool(x['mapped_catalog_id']) for x in gateway),'gateway_only':sum(not x['mapped_catalog_id'] for x in gateway),'union_inventory':len(records),'gateway_fields':['id','object','created','owned_by']}
 (out/'unified-inventory.json').write_text(json.dumps({'generated_at':now(),'summary':summary,'models':records},ensure_ascii=False,indent=2)+'\n')
 lines=['# Unified NVIDIA NIM Inventory','',f"> Build active: **{len(build)}**  ",f"> `/v1/models`: **{len(gateway)}**  ",f"> Union: **{len(records)}**  ",'','`/v1/models` itself returns only `id`, `object`, `created`, and `owned_by`. Build/OpenAPI/docs are required for descriptions, modalities, endpoint contracts, and usage.','', '| Inventory ID | Sources | Status |','|---|---|---|']
 for r in records:
  status=r['build']['live_status'] if r['build'] else ((r.get('gateway_verification') or {}).get('status') or 'gateway-listed')
  lines.append(f"| `{r['inventory_id']}` | {', '.join(r['sources'])} | `{status}` |")
 (out/'unified-inventory.md').write_text('\n'.join(lines))
 with (out/'unified-inventory.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.writer(f);w.writerow(['inventory_id','sources','status','mapped_build_id','expected_endpoint'])
  for r in records:
   g=r['gateway_models'][0] if r['gateway_models'] else {};status=r['build']['live_status'] if r['build'] else ((r.get('gateway_verification') or {}).get('status') or 'gateway-listed');w.writerow([r['inventory_id'],';'.join(r['sources']),status,g.get('mapped_catalog_id',''),g.get('expected_endpoint','')])
 target=out/'unified-nvidia-nim.sqlite3';shutil.copy2(a.database,target)
 print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
