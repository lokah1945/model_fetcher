#!/usr/bin/env python3
import argparse,json,sqlite3
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import parse_qs,urlparse
class H(BaseHTTPRequestHandler):
 dbpath='data/active_nvidia_nim.sqlite3'
 def db(self):c=sqlite3.connect(f'file:{self.dbpath}?mode=ro',uri=True);c.row_factory=sqlite3.Row;return c
 def sendj(self,x,s=200):
  b=json.dumps(x,ensure_ascii=False,indent=2).encode();self.send_response(s);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def do_GET(self):
  u=urlparse(self.path);q=parse_qs(u.query);d=self.db()
  try:
   if u.path=='/health':return self.sendj({'ok':True})
   if u.path=='/stats':
    tiers={r[0]:r[1] for r in d.execute('select verification_tier,count(*) from model_audit group by 1')}
    return self.sendj({'active':d.execute('select count(*) from models').fetchone()[0],'working':d.execute('select count(*) from model_audit where working_eligible=1').fetchone()[0],'tiers':tiers})
   if u.path=='/models':
    sql='select m.catalog_id,m.served_model_id,m.build_url,m.nim_types_json,m.modalities_json,a.verification_tier,a.working_eligible,a.latest_live_status from models m join model_audit a using(catalog_id) where 1=1';p=[]
    if q.get('working',[''])[0].lower() in ('1','true','yes'):sql+=' and a.working_eligible=1'
    if q.get('tier'):sql+=' and a.verification_tier=?';p.append(q['tier'][0])
    if q.get('q'):sql+=' and (m.catalog_id like ? or m.description like ?)';x='%'+q['q'][0]+'%';p += [x,x]
    sql+=' order by m.catalog_id';return self.sendj([dict(r) for r in d.execute(sql,p)])
   if u.path=='/model':
    mid=q.get('id',[None])[0];m=d.execute('select m.*,a.* from models m join model_audit a using(catalog_id) where m.catalog_id=?',(mid,)).fetchone()
    if not m:return self.sendj({'error':'not found'},404)
    x=dict(m);x['operations']=[]
    for o in d.execute('select * from operations where catalog_id=? order by path',(mid,)):
     z=dict(o);z['examples']=[dict(e) for e in d.execute('select language,runnable,code from examples where operation_id=? order by language',(o['id'],))];x['operations'].append(z)
    return self.sendj(x)
   return self.sendj({'routes':['/health','/stats','/models?working=true','/model?id=...']},404)
  finally:d.close()
 def log_message(self,*a):pass
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--database',default='data/active_nvidia_nim.sqlite3');p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=8787);a=p.parse_args();H.dbpath=a.database;ThreadingHTTPServer((a.host,a.port),H).serve_forever()
