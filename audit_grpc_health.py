#!/usr/bin/env python3
"""Audit hosted/self-hosted gRPC transport health without claiming inference success."""
import argparse,os,re,sqlite3,time
from datetime import datetime,timezone
import requests
try:
 import grpc
 from grpc_health.v1 import health_pb2,health_pb2_grpc
except ImportError as exc:
 raise SystemExit('Install grpc dependencies: pip install grpcio grpcio-health-checking') from exc
UUID=re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}',re.I)
def now():return datetime.now(timezone.utc).isoformat()
def function_id(build_url,timeout):
 try:
  text=requests.get(build_url,timeout=timeout,headers={'User-Agent':'Mozilla/5.0 NIM-gRPC-auditor/1'}).text
  # The token can appear first in an EJS variable and later in endpointSpec.
  # Inspect every occurrence instead of stopping at the first template mention.
  for marker in re.finditer('nvcfFunctionId',text):
   m=UUID.search(text,marker.end(),marker.end()+2000)
   if m:return m.group(0)
 except Exception:pass
 return None
def main():
 p=argparse.ArgumentParser();p.add_argument('--database',default='data/active_nvidia_nim.sqlite3');p.add_argument('--rpm',type=float,default=20);p.add_argument('--timeout',type=int,default=60);a=p.parse_args()
 if a.rpm<=0 or a.timeout<=0:raise SystemExit('--rpm and --timeout must be greater than zero')
 key=os.getenv('NVIDIA_API_KEY');db=sqlite3.connect(a.database);db.row_factory=sqlite3.Row
 db.execute('''create table if not exists grpc_health_audit(catalog_id text primary key,function_id text,target text,tested_at text,status text,grpc_health_status integer,notes text)''')
 rows=db.execute("""select distinct m.catalog_id,m.build_url,o.endpoint_url from models m join operations o using(catalog_id) where o.transport='grpc' order by m.catalog_id""").fetchall();interval=60/a.rpm;last=0
 counts={}
 for i,r in enumerate(rows,1):
  target=r['endpoint_url'].replace('grpc://','');fid=function_id(r['build_url'],a.timeout)
  if target.startswith(('localhost','127.0.0.1')):
   status='self_hosted_not_running';health=None;note='Start the NIM container before health testing.'
  elif not key:
   status='missing_api_key';health=None;note='NVIDIA_API_KEY is required for hosted NVCF gRPC.'
  elif not fid:
   status='missing_function_id';health=None;note='No nvcfFunctionId found in the official Build endpointSpec.'
  else:
   delay=interval-(time.monotonic()-last)
   if delay>0:time.sleep(delay)
   last=time.monotonic();channel=grpc.secure_channel(target,grpc.ssl_channel_credentials());stub=health_pb2_grpc.HealthStub(channel)
   try:
    res=stub.Check(health_pb2.HealthCheckRequest(service=''),timeout=a.timeout,metadata=(('authorization','Bearer '+key),('function-id',fid)))
    health=int(res.status);status='serving' if health==health_pb2.HealthCheckResponse.SERVING else 'not_serving';note='Transport health only; inference is not implied.'
   except grpc.RpcError as e:
    health=None;status='grpc_error';note=f'{e.code().name}: {e.details()}'
   finally:channel.close()
  db.execute('insert or replace into grpc_health_audit values(?,?,?,?,?,?,?)',(r['catalog_id'],fid,target,now(),status,health,note));db.commit();counts[status]=counts.get(status,0)+1;print(f'[{i}/{len(rows)}] {r["catalog_id"]}: {status}')
 print(counts)
if __name__=='__main__':main()
