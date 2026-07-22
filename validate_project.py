#!/usr/bin/env python3
"""Fail-fast structural and data-integrity validation for generated artifacts."""
import argparse,glob,re,sqlite3,sys
from pathlib import Path
def check(ok,msg,errors):
 print(('PASS ' if ok else 'FAIL ')+msg)
 if not ok:errors.append(msg)
def main():
 p=argparse.ArgumentParser();p.add_argument('--database',default='data/active_nvidia_nim.sqlite3');p.add_argument('--strict',default='strict-output/free-downloadable-verified.sqlite3');a=p.parse_args();errors=[]
 db=sqlite3.connect(a.database);db.row_factory=sqlite3.Row
 check(db.execute('pragma integrity_check').fetchone()[0]=='ok','main SQLite integrity',errors);check(not db.execute('pragma foreign_key_check').fetchall(),'main foreign keys',errors)
 tables={r[0] for r in db.execute("select name from sqlite_master where type='table'")};required={'models','operations','examples','verification','gateway_models','gateway_verification','gateway_docs','grpc_health_audit','model_audit','upstream_audit'};check(required<=tables,'all required tables exist',errors)
 models=db.execute('select count(*) from models').fetchone()[0];gateway=db.execute('select count(*) from gateway_models').fetchone()[0];gateway_only=db.execute('select count(*) from gateway_models where mapped_catalog_id is null').fetchone()[0]
 view=db.execute('select count(*) from all_model_inventory').fetchone()[0];check(view==models+gateway_only,'unified inventory cardinality',errors)
 mapped=db.execute('select count(distinct mapped_catalog_id) from gateway_models where mapped_catalog_id is not null').fetchone()[0];hosted=db.execute('select count(*) from models where hosted_inventory=1').fetchone()[0];check(mapped==hosted,'hosted_inventory synchronized with gateway mapping',errors)
 check(db.execute("select count(*) from models m where not exists(select 1 from operations o where o.catalog_id=m.catalog_id)").fetchone()[0]==0,'every Build model has operation',errors)
 check(db.execute("select count(*) from models m where not exists(select 1 from operations o join examples e on e.operation_id=o.id where o.catalog_id=m.catalog_id and e.language='curl')").fetchone()[0]==0,'every Build model has cURL',errors)
 check(db.execute("select count(*) from models m where not exists(select 1 from operations o join examples e on e.operation_id=o.id where o.catalog_id=m.catalog_id and e.language='node')").fetchone()[0]==0,'every Build model has Node.js',errors)
 check(db.execute("select count(*) from operations where endpoint_url like '%/v1/v1/%'").fetchone()[0]==0,'no duplicate /v1/v1 upstream',errors)
 check(db.execute('select count(*) from upstream_audit where matched!=1').fetchone()[0]==0,'all upstream audits match',errors)
 if Path(a.strict).exists():
  s=sqlite3.connect(a.strict);check(s.execute('pragma integrity_check').fetchone()[0]=='ok','strict SQLite integrity',errors);check(not s.execute('pragma foreign_key_check').fetchall(),'strict foreign keys',errors)
  check(s.execute("select count(*) from models where live_status!='verified_working'").fetchone()[0]==0,'strict contains only live-passed models',errors)
  check(s.execute('select count(*) from gateway_models where mapped_catalog_id is null').fetchone()[0]==0,'strict has no gateway-only ghosts',errors)
  check(s.execute('select count(*) from gateway_models where mapped_catalog_id not in (select catalog_id from models)').fetchone()[0]==0,'strict has no dangling gateway mappings',errors)
  check(s.execute("select count(*) from models where partner_endpoint!=0 or nim_types_json like '%Partner Endpoint%'").fetchone()[0]==0,'strict hides partner labels',errors)
 secret=re.compile(r'nvapi-[A-Za-z0-9_-]{20,}')
 hits=[]
 for path in glob.glob('**/*',recursive=True):
  pth=Path(path)
  if pth.is_file() and pth.suffix not in ('.sqlite3','.zip','.pyc'):
   try:
    if secret.search(pth.read_text(errors='ignore')):hits.append(path)
   except:pass
 check(not hits,'no persisted NVIDIA API key',errors)
 if errors:print(f'FAILED: {len(errors)} checks',file=sys.stderr);return 1
 print(f'ALL CHECKS PASSED; Build={models}, gateway={gateway}, union={view}');return 0
if __name__=='__main__':raise SystemExit(main())
