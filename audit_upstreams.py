#!/usr/bin/env python3
"""Cross-check every stored upstream against Build OpenAPI/templates/guides."""
import argparse,json,re,sqlite3
from pathlib import Path
from urllib.parse import urlparse
import audit_catalog as ac

def host(url):
 p=urlparse(url)
 return p.hostname or (p.path.split(':')[0] if p.scheme=='grpc' else '')
def walk(x):
 out=[]
 stack=[x]
 while stack:
  v=stack.pop()
  if isinstance(v,str):out.append(v)
  elif isinstance(v,list):stack.extend(v)
  elif isinstance(v,dict):stack.extend(v.values())
 return out
def evidence_hosts(page):
 hs=set()
 for op in page.get('operations',[]):
  for s in op.get('servers',[]) or []:
   h=host(s if '://' in s else 'https://'+s)
   if h:hs.add(h)
  for text in walk(op.get('templates',[])):
   for h in re.findall(r'https?://([A-Za-z0-9.-]+)',text):
    if h.endswith('nvidia.com'):hs.add(h)
 for text in walk(page.get('guides',[])):
  if 'grpc.nvcf.nvidia.com:443' in text:hs.add('grpc.nvcf.nvidia.com')
  for h in re.findall(r'https?://([A-Za-z0-9.-]+)',text):
   if h.endswith('api.nvidia.com'):hs.add(h)
 return hs

def auth_for(h,transport):
 if transport=='grpc' and h=='grpc.nvcf.nvidia.com':return 'Bearer NVIDIA_API_KEY + NVCF function-id metadata'
 if h in ('integrate.api.nvidia.com','ai.api.nvidia.com','health.api.nvidia.com','optimize.api.nvidia.com','climate.api.nvidia.com'):return 'Authorization: Bearer NVIDIA_API_KEY'
 if h in ('localhost','127.0.0.1'):return 'Deployment-defined; no hosted Bearer requirement by default'
 return 'See official Build/API Reference'

def main():
 p=argparse.ArgumentParser();p.add_argument('--database',default='data/active_nvidia_nim.sqlite3');p.add_argument('--output',default='exports');p.add_argument('--workers',type=int,default=16);p.add_argument('--timeout',type=int,default=60);a=p.parse_args()
 resources,_=ac.build_index(a.timeout);active=[r for r in resources if not ac.is_deprecated(r)];pages,errors=ac.fetch_pages(active,a.workers,a.timeout)
 db=sqlite3.connect(a.database);db.row_factory=sqlite3.Row
 db.executescript('''CREATE TABLE IF NOT EXISTS upstream_audit(operation_id TEXT PRIMARY KEY,catalog_id TEXT,upstream_url TEXT,upstream_host TEXT,transport TEXT,official_hosts_json TEXT,matched INTEGER,auth_requirement TEXT,notes TEXT);DELETE FROM upstream_audit;''')
 known={'integrate.api.nvidia.com','ai.api.nvidia.com','health.api.nvidia.com','optimize.api.nvidia.com','climate.api.nvidia.com','grpc.nvcf.nvidia.com','localhost','127.0.0.1','build.nvidia.com'}
 bad=[];counts={}
 for m in db.execute('select * from models order by catalog_id'):
  official=evidence_hosts(pages.get(m['catalog_id'],{}))
  # Official documentation exceptions not surfaced as page templates.
  if m['catalog_id']=='nvidia/lipsync':official.add('localhost')
  if m['catalog_id']=='nvidia/magpie-tts-zeroshot':official.add('grpc.nvcf.nvidia.com')
  if m['catalog_id']=='nvidia/nemotron-voicechat':official.add('build.nvidia.com')
  for op in db.execute('select * from operations where catalog_id=?',(m['catalog_id'],)):
   h=host(op['endpoint_url']);notes=[]
   matched=h in official
   if h in ('localhost','127.0.0.1') and op['path'].startswith(('/v1/health/','/v1/metrics','/v1/license','/v1/metadata','/v1/manifest','/v1/version')):
    matched=True;notes.append('NIM management endpoint is local/self-hosted per NIM LLM API reference.')
   if op['transport']=='documentation-only' and h=='build.nvidia.com':matched=True;notes.append('No public callable upstream; Build access/documentation entry retained.')
   if '/v1/v1/' in op['endpoint_url']:matched=False;notes.append('Duplicate /v1 prefix.')
   if h not in known:matched=False;notes.append('Unknown upstream host.')
   if op['transport']=='grpc' and not op['endpoint_url'].startswith('grpc://'):matched=False;notes.append('gRPC transport must use grpc:// target.')
   if not matched:bad.append({'model':m['catalog_id'],'operation':op['id'],'url':op['endpoint_url'],'official_hosts':sorted(official),'notes':notes})
   counts[h]=counts.get(h,0)+1
   db.execute('insert into upstream_audit values(?,?,?,?,?,?,?,?,?)',(op['id'],m['catalog_id'],op['endpoint_url'],h,op['transport'],json.dumps(sorted(official)),int(matched),auth_for(h,op['transport']),' '.join(notes)))
 db.commit()
 out=Path(a.output);out.mkdir(parents=True,exist_ok=True)
 report={'active_models':len(active),'operations':sum(counts.values()),'matched':sum(counts.values())-len(bad),'mismatched':len(bad),'page_errors':errors,'upstream_counts':counts,'mismatches':bad,'official_docs':[
  'https://docs.nvidia.com/nim/large-language-models/latest/reference/api-reference.html',
  'https://docs.api.nvidia.com/nim/reference/retrieval-apis',
  'https://docs.nvidia.com/nim/speech/latest/index.html',
  'https://docs.nvidia.com/nim/maxine/active-speaker-detection/latest/basic-inference.html']}
 (out/'upstream-audit.json').write_text(json.dumps(report,indent=2)+'\n')
 lines=['# Upstream Endpoint Audit','',f"- Active models: **{report['active_models']}**",f"- Operations: **{report['operations']}**",f"- Matched to official Build/docs: **{report['matched']}**",f"- Mismatches: **{report['mismatched']}**",'','## Upstream distribution','', '| Host | Operations |','|---|---:|']
 for h,n in sorted(counts.items()):lines.append(f'| `{h}` | {n} |')
 if bad:lines += ['','## Mismatches','']+[f"- `{x['model']}`: `{x['url']}`" for x in bad]
 (out/'upstream-audit.md').write_text('\n'.join(lines))
 print(json.dumps(report,indent=2))
if __name__=='__main__':main()
