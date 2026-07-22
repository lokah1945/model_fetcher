#!/usr/bin/env python3
"""Ingest /v1/models, reconcile it with Build, optionally test gateway-only IDs."""
import argparse,json,os,re,sqlite3,time,html as htmlmod
from concurrent.futures import ThreadPoolExecutor,as_completed
from datetime import datetime,timezone
from pathlib import Path
import requests
BASE='https://integrate.api.nvidia.com/v1'
def now():return datetime.now(timezone.utc).isoformat()
def norm(x):return re.sub(r'[._]+','-',x.lower())
def family(mid):
 low=mid.lower()
 if any(x in low for x in ('embed','bge','nvclip','arctic-embed')):return 'embeddings','/embeddings'
 if 'rerank' in low:return 'ranking','/ranking'
 return 'chat','/chat/completions'
def payload(mid,fam):
 if fam=='embeddings':return {'model':mid,'input':['test'],'input_type':'query','encoding_format':'float'}
 if fam=='ranking':return {'model':mid,'query':{'text':'GPU'},'passages':[{'text':'GPU acceleration'},{'text':'Cooking'}]}
 if any(x in mid.lower() for x in ('vision','multimodal','vila','neva','fuyu','kosmos','deplot')):
  return {'model':mid,'messages':[{'role':'user','content':[{'type':'text','text':'Describe the image.'},{'type':'image_url','image_url':{'url':'https://assets.ngc.nvidia.com/products/api-catalog/phi-3-5-vision/example1a.jpg'}}]}],'max_tokens':2,'stream':False}
 return {'model':mid,'messages':[{'role':'user','content':'Reply OK'}],'max_tokens':1,'stream':True}
def fetch_docs(mid,timeout):
 candidates=[
  'https://docs.api.nvidia.com/nim/reference/'+mid.replace('/','-'),
  'https://docs.api.nvidia.com/nim/reference/'+mid.replace('/','-').replace('.','-'),
  'https://docs.api.nvidia.com/nim/reference/'+mid.replace('/','-').replace('_','-').replace('.','-')]
 for url in dict.fromkeys(candidates):
  try:
   r=requests.get(url,timeout=timeout,headers={'User-Agent':'Mozilla/5.0 NIM-gateway-enricher/1'});text=r.text
   title=re.search(r'<title>(.*?)</title>',text,re.I|re.S);desc=re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)',text,re.I)
   t=htmlmod.unescape(re.sub('<[^>]+>','',title.group(1))).strip() if title else None
   d=htmlmod.unescape(desc.group(1)).strip() if desc else None
   if r.status_code==200 and t and 'not found' not in t.lower():return url,r.status_code,t,d
  except Exception:pass
 return candidates[0],None,None,None
def _get_with_retry(url,*,timeout,headers,retries=3,backoff=1.5):
    last=None
    for attempt in range(retries):
        try:
            r=requests.get(url,timeout=timeout,headers=headers)
            if r.status_code<500:return r
            last=RuntimeError(f'HTTP {r.status_code} on {url}')
        except requests.RequestException as e:last=e
        if attempt<retries-1:time.sleep(backoff**(attempt+1))
    if last:raise last
    raise RuntimeError(f'GET failed for {url}')


def main():
 p=argparse.ArgumentParser();p.add_argument('--database',default='data/active_nvidia_nim.sqlite3');p.add_argument('--output',default='exports');p.add_argument('--verify-unmapped',action='store_true');p.add_argument('--rpm',type=float,default=20);p.add_argument('--timeout',type=int,default=120);a=p.parse_args()
 key=os.getenv('NVIDIA_API_KEY');
 if a.rpm<=0 or a.timeout<=0:raise SystemExit('--rpm and --timeout must be greater than zero')
 if not key:raise SystemExit('NVIDIA_API_KEY required to fetch /v1/models')
 q=_get_with_retry(BASE+'/models',timeout=a.timeout,headers={'Authorization':'Bearer '+key});q.raise_for_status()
 body=q.json()
 # Fail fast if NVIDIA ever adds pagination to /v1/models so we never silently
 # store a truncated inventory. Today's response is single-page with no
 # has_more/next_page/next_cursor fields.
 if not isinstance(body,dict) or 'data' not in body:raise SystemExit(f'Unexpected /v1/models shape: {type(body).__name__}')
 if body.get('has_more') or body.get('next_page') or body.get('next_cursor'):raise SystemExit('/v1/models now signals pagination; ingest_gateway.py must walk pages.')
 items=body.get('data',[]);fetched=now()
 db=sqlite3.connect(a.database);db.row_factory=sqlite3.Row
 db.executescript('''
 CREATE TABLE IF NOT EXISTS gateway_models(id TEXT PRIMARY KEY,object TEXT,created INTEGER,owned_by TEXT,fetched_at TEXT,mapped_catalog_id TEXT,mapping_method TEXT,build_current INTEGER,endpoint_family TEXT,expected_endpoint TEXT,docs_url TEXT,raw_json TEXT);
 CREATE TABLE IF NOT EXISTS gateway_verification(id INTEGER PRIMARY KEY,model_id TEXT,tested_at TEXT,endpoint TEXT,status TEXT,http_status INTEGER,latency_ms INTEGER,response_excerpt TEXT,error TEXT);
 CREATE TABLE IF NOT EXISTS gateway_docs(model_id TEXT PRIMARY KEY,docs_url TEXT,http_status INTEGER,title TEXT,description TEXT,fetched_at TEXT);
 DELETE FROM gateway_models;DELETE FROM gateway_docs;
 ''')
 build=db.execute('select catalog_id,served_model_id from models').fetchall();by={norm(r['served_model_id']):r['catalog_id'] for r in build};explicit={'nvidia/ai-synthetic-video-detector':'nvidia/synthetic-video-detector'}
 mapped=[];unmapped=[]
 for x in items:
  mid=x['id'];cid=explicit.get(mid) or by.get(norm(mid));method='explicit-alias' if mid in explicit else ('normalized-served-id' if cid else None);fam,path=family(mid)
  docs='https://docs.api.nvidia.com/nim/reference/'+mid.replace('/','-')
  db.execute('insert into gateway_models values(?,?,?,?,?,?,?,?,?,?,?,?)',(mid,x.get('object'),x.get('created'),x.get('owned_by'),fetched,cid,method,int(bool(cid)),fam,BASE+path,docs,json.dumps(x)))
  (mapped if cid else unmapped).append(mid)
 # A successful authenticated inventory refresh is authoritative for the
 # current snapshot. Synchronize the main model flags instead of leaving the
 # richer gateway reconciliation disconnected/dead.
 db.execute('update models set hosted_inventory=0')
 db.execute('update models set hosted_inventory=1 where catalog_id in (select mapped_catalog_id from gateway_models where mapped_catalog_id is not null)')
 with ThreadPoolExecutor(max_workers=16) as pool:
  futures={pool.submit(fetch_docs,x['id'],a.timeout):x['id'] for x in items}
  for f in as_completed(futures):
   mid=futures[f];url,status,title,desc=f.result();db.execute('insert into gateway_docs values(?,?,?,?,?,?)',(mid,url,status,title,desc,now()))
 db.execute('drop view if exists all_model_inventory')
 db.execute('''create view all_model_inventory as
   select catalog_id as inventory_id,served_model_id,'build-current' as source,live_status as status from models
   union all
   select id,id,'gateway-only','gateway-listed' from gateway_models where mapped_catalog_id is null''')
 db.commit()
 if a.verify_unmapped:
  s=requests.Session();interval=60/a.rpm;last=0
  for i,mid in enumerate(unmapped,1):
   fam,path=family(mid);delay=interval-(time.monotonic()-last)
   if delay>0:time.sleep(delay)
   last=time.monotonic();start=time.monotonic();http=None;text='';err=None
   try:
    body=payload(mid,fam);stream=bool(body.get('stream'));r=s.post(BASE+path,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},json=body,timeout=a.timeout,stream=stream);http=r.status_code
    if stream and 200<=http<300:
     for line in r.iter_lines(decode_unicode=True):
      if line:text=line[:1000];break
     r.close()
    else:text=r.text[:1000]
    status='verified_working' if 200<=http<300 else ('not_served_404' if http==404 else ('invalid_request' if http in (400,422) else ('server_error' if http>=500 else 'failed')))
   except requests.Timeout as e:status='timeout';err=str(e)
   except Exception as e:status='network_error';err=str(e)
   ms=int((time.monotonic()-start)*1000);db.execute('insert into gateway_verification(model_id,tested_at,endpoint,status,http_status,latency_ms,response_excerpt,error) values(?,?,?,?,?,?,?,?)',(mid,now(),BASE+path,status,http,ms,text,err));db.commit();print(f'[{i}/{len(unmapped)}] {mid}: {status} HTTP={http} {ms}ms')
 summary={'fetched_at':fetched,'gateway_count':len(items),'build_active_count':len(build),'mapped_gateway_count':len(mapped),'gateway_only_count':len(unmapped),'union_count':len(build)+len(unmapped),'mapped':sorted(mapped),'gateway_only':sorted(unmapped)}
 out=Path(a.output);out.mkdir(parents=True,exist_ok=True);(out/'gateway-reconciliation.json').write_text(json.dumps(summary,indent=2)+'\n')
 lines=['# NVIDIA Gateway / Build Reconciliation','',f"- `/v1/models`: **{len(items)}**",f"- Active Build models: **{len(build)}**",f"- Gateway IDs mapped to active Build: **{len(mapped)}**",f"- Gateway-only IDs: **{len(unmapped)}**",f"- Union inventory: **{summary['union_count']}**",'', 'The gateway endpoint exposes only `id`, `object`, `created`, and `owned_by`. Build/OpenAPI/docs provide descriptions, modalities, operations, request schemas, and usage examples.','']
 (out/'gateway-reconciliation.md').write_text('\n'.join(lines))
 print(json.dumps({k:v for k,v in summary.items() if not isinstance(v,list)},indent=2))
if __name__=='__main__':main()
