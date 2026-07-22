#!/usr/bin/env python3
"""Export only real live-inference-passed Free/Downloadable models."""
import argparse,csv,json,shutil,sqlite3
from datetime import datetime,timezone
from pathlib import Path

def now():return datetime.now(timezone.utc).isoformat()
def main():
 p=argparse.ArgumentParser();p.add_argument('--database',default='data/active_nvidia_nim.sqlite3');p.add_argument('--output',default='strict-output');a=p.parse_args();out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
 src=sqlite3.connect(a.database);src.row_factory=sqlite3.Row
 ids=[r[0] for r in src.execute("select catalog_id from models where live_status='verified_working' and (free_endpoint=1 or downloadable=1) order by catalog_id")]
 target=out/'free-downloadable-verified.sqlite3';
 if target.exists():target.unlink()
 shutil.copy2(a.database,target);db=sqlite3.connect(target);db.execute('pragma foreign_keys=on')
 marks=','.join('?' for _ in ids) if ids else 'SELECT NULL WHERE 0'
 for table,key in [('verification','catalog_id'),('model_audit','catalog_id'),('grpc_health_audit','catalog_id')]:
  try:db.execute(f'delete from {table} where {key} not in ({marks})',ids)
  except sqlite3.OperationalError:pass
 # Delete upstream rows before model cascade only if operation IDs are outside selected set.
 try:db.execute(f"delete from upstream_audit where catalog_id not in ({marks})",ids)
 except sqlite3.OperationalError:pass
 db.execute(f'delete from models where catalog_id not in ({marks})',ids)
 # Keep gateway reconciliation internally consistent with the strict model set.
 try:
  db.execute(f'delete from gateway_models where mapped_catalog_id is null or mapped_catalog_id not in ({marks})',ids)
  db.execute('delete from gateway_verification where model_id not in (select id from gateway_models)')
  db.execute('delete from gateway_docs where model_id not in (select id from gateway_models)')
 except sqlite3.OperationalError:pass
 # Hide Partner Endpoint completely as requested, even when a verified model also has that label.
 for r in db.execute('select catalog_id,nim_types_json,labels_json from models').fetchall():
  n=[x for x in json.loads(r[1]) if x in ('Free Endpoint','Download Available')];labs=json.loads(r[2]);labs.pop('cloudPartnerType',None)
  if 'nimType' in labs:labs['nimType']=[x for x in labs['nimType'] if x in ('Free Endpoint','Download Available')]
  db.execute('update models set nim_types_json=?,labels_json=?,partner_endpoint=0 where catalog_id=?',(json.dumps(n),json.dumps(labs),r[0]))
 db.commit();db.row_factory=sqlite3.Row
 models=[];md=['# Strict Live-Verified NVIDIA NIM Models','',f'> Generated: {now()}  ',f'> Included: **{len(ids)}** models. Every record passed real hosted inference.  ','> Only Free Endpoint and Download Available labels are shown.','']
 for i,m in enumerate(db.execute('select * from models order by catalog_id'),1):
  x=dict(m);x['availability']=json.loads(x.pop('nim_types_json'));x['modalities']=json.loads(x.pop('modalities_json'));x['operations']=[]
  md += [f"## {i}. `{m['catalog_id']}`",'',f"- Served ID: `{m['served_model_id']}`",f"- Availability: {', '.join(x['availability'])}",f"- Upstream status: **{m['live_status']}**",f"- Build: {m['build_url']}",'']
  for o in db.execute('select * from operations where catalog_id=? order by path',(m['catalog_id'],)):
   z=dict(o);z['examples']=[];md += [f"### `{o['method']} {o['path'] or '(specialized)'}`",'',f"- Upstream: `{o['endpoint_url']}`",f"- Transport: `{o['transport']}`",'']
   for e in db.execute('select language,runnable,code from examples where operation_id=? order by language',(o['id'],)):
    ed=dict(e);z['examples'].append(ed);lab='cURL' if e['language']=='curl' else 'Node.js';lng='bash' if e['language']=='curl' else 'javascript';md += [f'#### {lab}','',f'```{lng}',e['code'],'```','']
   x['operations'].append(z)
  models.append(x);md += ['---','']
 result={'generated_at':now(),'policy':'Only real live-inference-passed models; Free/Downloadable labels only.','count':len(models),'models':models}
 (out/'free-downloadable-verified.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');(out/'free-downloadable-verified.md').write_text('\n'.join(md))
 with (out/'free-downloadable-verified.csv').open('w',newline='',encoding='utf-8') as f:
  w=csv.writer(f);w.writerow(['catalog_id','served_model_id','availability','build_url']);
  for x in models:w.writerow([x['catalog_id'],x['served_model_id'],';'.join(x['availability']),x['build_url']])
 print(json.dumps({'strict_models':len(models),'free':sum(x['free_endpoint'] for x in models),'downloadable':sum(x['downloadable'] for x in models)},indent=2))
if __name__=='__main__':main()
