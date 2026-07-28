#!/usr/bin/env python3
"""Build an active, official NVIDIA </>Build catalog and optionally live-verify it.

Canonical discovery is https://build.nvidia.com/models (no key required).
NVIDIA_API_KEY is optional for /v1/models enrichment and hosted smoke tests.
The key is never persisted.
"""
from __future__ import annotations
import argparse, base64, csv, hashlib, json, os, re, sqlite3, sys, time, zlib
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import chain
from datetime import datetime, timezone
from pathlib import Path
import requests
sys.path.insert(0,str(Path(__file__).parent))
from nvidia_build_catalog_scraper import (
    flight_strings, raw_json_objects, parse_build_page, sitemap_candidates,
)

BUILD="https://build.nvidia.com"
GATEWAY="https://integrate.api.nvidia.com/v1"
EXAMPLE_RENDER={"curl":("cURL","bash"),"node":("Node.js","javascript"),"python":("Python","python")}
DOCS_LLM="https://docs.nvidia.com/nim/large-language-models/latest/reference/api-reference.html"

# Build's /models search UI silently excludes these partner NIM endpoints from
# its default result set (a hidden resourceId filter drops them, verified
# live). They are nonetheless first-class NIM models with OpenAPI specs and
# appear in sitemap.xml. fetch_pages() still resolves their full metadata, so
# we only need their publisher/slug to merge them into the index.
PARTNER_SLUGS_SUPPRESSED = (
    "ansys/fluent",
    "cadence/fidelity",
    "cadence/spectre-x",
    "siemens/star-ccm",
)


def now(): return datetime.now(timezone.utc).isoformat()
def attrs(r): return {x.get("key"):x.get("value") for x in r.get("attributes",[])}
def labels(r): return {x.get("key"):x.get("values",[]) for x in r.get("labels",[])}
def publisher(r): return (labels(r).get("publisher") or ["unknown"])[0]
def catalog_id(r): return f"{publisher(r)}/{r['name']}"
def norm(x): return re.sub(r"[._]+","-",x.lower())


def _http_get_with_retry(url, *, timeout, headers, retries=3, backoff=1.5):
    """GET with exponential backoff for transient 5xx/network errors."""
    last_exc=None
    for attempt in range(retries):
        try:
            r=requests.get(url,timeout=timeout,headers=headers)
            if r.status_code<500:
                return r
            last_exc=RuntimeError(f"HTTP {r.status_code} on {url}")
        except requests.RequestException as e:
            last_exc=e
        if attempt<retries-1:
            time.sleep(backoff**(attempt+1))
    if last_exc:
        raise last_exc
    raise RuntimeError(f"GET failed for {url}")


def _resource_stub_from_sitemap(slug, timeout):
    """Fetch a partner page that /models search suppresses and synthesize a
    minimal resource record compatible with catalog_id()/labels()/attrs().

    Returns None if the page is not a real NIM model page (e.g. blueprint or
    soft-404), so the caller can skip it without aborting the whole audit.
    """
    url=f"{BUILD}/{slug}"
    try:
        html=_http_get_with_retry(url,timeout=timeout,headers={"User-Agent":"Mozilla/5.0 NIM-auditor/3"})
    except Exception:
        return None
    if html.status_code!=200:
        return None
    page=parse_build_page(url,html.text)
    if page.get("page_type")!="model":
        return None
    publisher_slug,_,name_slug=slug.partition("/")
    return {
        "resourceType":"ENDPOINT",
        "resourceId":f"partner/{slug}",
        "name":name_slug,
        "displayName":page.get("title") or slug,
        "description":page.get("description") or "",
        "labels":[
            {"key":"publisher","values":[publisher_slug]},
            # nimType is filled by fetch_pages() later from the real page; leave
            # an empty nimType label so labels() returns [] consistently.
            {"key":"nimType","values":[]},
        ],
        "attributes":[],
        "isPublic":True,
        "guestAccess":True,
        "_build_url":url,
        "_synthesized_from_sitemap":True,
    }


def build_index(timeout=60,page_size=96):
    resources=[];total=None;page=1;page_total=None
    # Hard safety cap so a misbehaving server cannot trap us in an infinite
    # pagination loop. resultPageTotal (when present) bounds this naturally;
    # otherwise we fall back to a generous absolute cap.
    max_pages=50
    while True:
        url=f"{BUILD}/models?page={page}&pageSize={page_size}"
        html=_http_get_with_retry(url,timeout=timeout,headers={"User-Agent":"Mozilla/5.0 NIM-auditor/3"});html.raise_for_status()
        objects=raw_json_objects(flight_strings(html.text),"searchResult")
        if not objects: raise RuntimeError(f"searchResult not found in {url}")
        result=objects[0]
        total=result.get("resultTotal")
        page_total=result.get("resultPageTotal") or page_total
        group=next((x for x in result["results"] if x.get("groupValue")=="ENDPOINT"),None)
        batch=group.get("resources",[]) if group else []
        resources.extend(batch)
        if not batch: break
        # Stop once we have everything the server claimed, OR once we have
        # walked every declared page (whichever comes first).
        if total is not None and len(resources)>=total: break
        if page_total is not None and page>=page_total: break
        if page>=max_pages: break
        page+=1
    unique={catalog_id(r):r for r in resources}

    # Merge partner NIM models that the /models search UI deliberately
    # suppresses. They are real catalog entries (OpenAPI, "Model by" title)
    # and must appear in the active Build index. We discover each slug from
    # sitemap.xml as a defensive source of truth, then keep only the four
    # known-suppressed partner endpoints to avoid accidentally pulling in
    # blueprints/agentic frameworks that share a similar shape.
    sitemap=set(sitemap_candidates(timeout))
    suppressed=[slug for slug in PARTNER_SLUGS_SUPPRESSED if f"{BUILD}/{slug}" in sitemap]
    for slug in suppressed:
        cid=slug
        if cid in unique: continue
        stub=_resource_stub_from_sitemap(slug,timeout)
        if stub is None: continue
        unique[cid]=stub

    # total reported back to callers is the official /models searchTotal; the
    # merged partner stubs are additive on top of it. The audit_runs table
    # records `index_total` separately so the union is fully transparent.
    return list(unique.values()),(total or len(unique))


def is_deprecated(r):
    # A scheduled future deprecation is still active until its effective date.
    value=attrs(r).get("DEPRECATION")
    if not value:return False
    try:
        effective=datetime.strptime(value,"%m/%d/%Y").date()
        return effective <= datetime.now(timezone.utc).date()
    except ValueError:
        return True


def flight_reference_map(html):
    chunks=flight_strings(html);refs={}
    for i,chunk in enumerate(chunks[:-1]):
        m=re.fullmatch(r"([0-9a-f]+):T[0-9a-f]+,",chunk)
        if m:refs[m.group(1)]=chunks[i+1]
    return refs

def resolve_refs(value,refs):
    if isinstance(value,str):
        m=re.fullmatch(r"\$([0-9a-f]+)",value)
        return refs.get(m.group(1),value) if m else value
    if isinstance(value,list):return [resolve_refs(x,refs) for x in value]
    if isinstance(value,dict):return {k:resolve_refs(v,refs) for k,v in value.items()}
    return value

def fetch_pages(resources,workers,timeout):
    def one(r):
        # Partner stubs synthesized from sitemap already know their canonical
        # Build URL; everyone else reconstructs it from publisher/name.
        url=r.get("_build_url") or f"{BUILD}/{publisher(r)}/{r['name']}"
        q=_http_get_with_retry(url,timeout=timeout,headers={"User-Agent":"Mozilla/5.0 NIM-auditor/3"});q.raise_for_status()
        p=parse_build_page(url,q.text);refs=flight_reference_map(q.text)
        p["operations"]=[resolve_refs(x,refs) for x in p.get("operations",[])]
        p["resource"]=r;return p
    pages={};errors=[]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        fs={pool.submit(one,r):catalog_id(r) for r in resources}
        for i,f in enumerate(as_completed(fs),1):
            mid=fs[f]
            try: pages[mid]=f.result()
            except Exception as e: errors.append({"model":mid,"error":f"{type(e).__name__}: {e}"})
            if i%25==0: print(f"Build pages {i}/{len(resources)}",file=sys.stderr)
    return pages,errors


def inventory(key,timeout):
    if not key:return []
    # /v1/models currently returns all hosted IDs in a single response. We
    # nonetheless verify the shape so a future server-side change cannot
    # silently truncate the inventory: if a `has_more`/`next_page` field ever
    # appears, we fail loudly instead of returning a partial list.
    q=_http_get_with_retry(GATEWAY+"/models",timeout=timeout,headers={"Authorization":"Bearer "+key})
    q.raise_for_status()
    body=q.json()
    if not isinstance(body,dict) or "data" not in body:
        raise RuntimeError(f"Unexpected /v1/models response shape: {type(body).__name__}")
    if body.get("has_more") or body.get("next_page") or body.get("next_cursor"):
        raise RuntimeError("/v1/models now signals pagination; ingest_gateway.py must learn to walk pages.")
    return body.get("data",[])


def find_request_models(page):
    found=[]
    for op in page.get("operations",[]):
        for ex in op.get("examples",[]) or []:
            raw=ex.get("requestJson") if isinstance(ex,dict) else None
            if not raw:continue
            try:
                body=json.loads(raw)
                if isinstance(body,dict) and isinstance(body.get("model"),str):found.append(body["model"])
            except:pass
    return list(dict.fromkeys(found))


def choose_served_id(cid,page,api_ids):
    official=find_request_models(page)
    if official:return official[0],"build-example"
    matches=[x for x in api_ids if norm(x)==norm(cid)]
    if len(matches)==1:return matches[0],"gateway-normalized-match"
    # NVIDIA naming is not globally consistent: Cosmos 2.5 intentionally uses
    # an underscore, while Llama 3_1 and Solar 10_7 map to dotted served IDs.
    if cid=="nvidia/cosmos-transfer2_5-2b":return cid,"official-build-id"
    return re.sub(r"(?<=\d)_(?=\d)",".",cid),"build-path-fallback"


def modality(page,r):
    mods=list(page.get("modalities",[]));text=(r.get("description","")+" "+" ".join(chain.from_iterable(labels(r).values()))).lower()
    checks=[("audio/speech",("tts","speech","audio","asr")),("video",("video",)),("ocr/document",("ocr","document","table extraction")),("image/vision",("image","vision","visual")),("embedding",("embedding","embeddings")),("reranking",("rerank",)),("biology",("protein","drug","molecule","genomic")),("simulation",("simulation","weather","fluid"))]
    for m,words in checks:
        if any(w in text for w in words) and m not in mods:mods.append(m)
    # Drop the "no modality detected" placeholder once a real tag exists.
    if len(mods)>1 and "other/custom" in mods:mods.remove("other/custom")
    return mods or ["other/custom"]


def json_example(op):
    for ex in op.get("examples",[]) or []:
        if not isinstance(ex,dict):continue
        raw=ex.get("requestJson")
        if raw:
            try:
                b=json.loads(raw)
                if isinstance(b,dict) and len(raw)<100000 and "<%-" not in raw:return b
                if isinstance(b,str) and "esmfold" in op.get("path",""):return {"sequence":b}
            except:
                if "esmfold" in op.get("path","") and raw.startswith("'") and raw.endswith("'"):
                    return {"sequence":raw[1:-1]}
                pass
        # Older multimodal Build specs describe playground input separately.
        inp=ex.get("input")
        if isinstance(inp,dict) and (inp.get("text") or inp.get("images") or inp.get("image")):
            if inp.get("image") and "/vlm/" in op.get("path",""):
                content=f"{inp.get('text','')} <img src=\"{inp['image']}\"/>"
                return {"messages":[{"role":"user","content":content}],"max_tokens":256,"stream":False}
            content=[]
            if inp.get("text"):content.append({"type":"text","text":inp["text"]})
            for image in inp.get("images",[]) or []:content.append({"type":"image_url","image_url":{"url":image}})
            return {"messages":[{"role":"user","content":content}],"max_tokens":256,"stream":False}
    return None

def template_endpoint(op):
    for t in op.get("templates",[]) or []:
        req=t.get("requestEjs",{}) if isinstance(t,dict) else {}
        for code in req.values() if isinstance(req,dict) else []:
            if not isinstance(code,str):continue
            urls=re.findall(r"https://(?:integrate|ai|health|optimize|climate)\.api\.nvidia\.com/v1/[A-Za-z0-9_./{}-]+",code)
            if urls:
                url=urls[0].rstrip('\\}')
                return url,'/'+url.split('/v1/',1)[1]
    return None,None


def chat_body(mid,multimodal=False,ocr=False):
    if multimodal:
        body={"model":mid,"messages":[{"role":"user","content":[{"type":"text","text":"Describe or extract text from the image."},{"type":"image_url","image_url":{"url":"data:image/png;base64,REPLACE_WITH_BASE64"}}]}],"max_tokens":256,"stream":False}
        if ocr and "parse" in mid.lower():
            body["tools"]=[{"type":"function","function":{"name":"markdown_no_bbox"}}];body["tool_choice"]={"type":"function","function":{"name":"markdown_no_bbox"}}
        return body
    return {"model":mid,"messages":[{"role":"user","content":"Hello"}],"max_tokens":256,"stream":False}


def fallback_operation(mid,page,r):
    # Official transport exceptions documented outside page OpenAPI.
    if mid=='nvidia/lipsync':
        return {"method":"POST","path":"","url":"grpc://localhost:8001","transport":"grpc","body":None,"summary":"Self-hosted LipSync gRPC service (private access)","source":"official-maxine-docs"}
    if mid=='nvidia/magpie-tts-zeroshot':
        return {"method":"POST","path":"","url":"grpc://grpc.nvcf.nvidia.com:443","transport":"grpc","body":None,"summary":"Hosted Riva TTS gRPC preview; function-id required","source":"official-riva-docs"}
    labs=labels(r);pg=" ".join(labs.get("playgroundType",[])).lower();mods=modality(page,r);text=" ".join(mods).lower()
    official_url,official_transport=guide_upstream(page)
    if official_transport=='grpc':return {"method":"POST","path":"","url":official_url,"transport":"grpc","body":None,"summary":"Build gRPC/NVCF guide","source":"build-guide"}
    if official_url:
        parsed_path='/' + official_url.split('/v1/',1)[1] if '/v1/' in official_url else ''
        return {"method":"POST","path":parsed_path,"url":official_url,"transport":official_transport,"body":None,"summary":"Build specialized API guide","source":"build-guide"}
    if "rerank" in text:return {"method":"POST","path":"/ranking","url":GATEWAY+"/ranking","transport":"http-json","body":{"model":mid,"query":{"text":"GPU"},"passages":[{"text":"GPU acceleration"},{"text":"Cooking"}]},"summary":"Ranking","source":"build-capability"}
    if "embed" in text:return {"method":"POST","path":"/embeddings","url":GATEWAY+"/embeddings","transport":"http-json","body":{"model":mid,"input":["Hello world"],"input_type":"query","encoding_format":"float"},"summary":"Embedding","source":"docs+capability"}
    if "chat" in pg:
        # Decide multimodality from catalog description/labels, not model-card
        # prose (which often mentions training images even for text-only LLMs).
        public_text=(r.get("description","")+" "+" ".join(chain.from_iterable(labs.values()))).lower()
        mm=any(x in public_text for x in ("image-to-text","visual qa","vision-language","multimodal","ocr","image understanding"))
        return {"method":"POST","path":"/chat/completions","url":GATEWAY+"/chat/completions","transport":"http-json","body":chat_body(mid,mm,"ocr" in public_text),"summary":"Chat completions","source":"official-llm-docs-fallback"}
    return {"method":"POST","path":"","url":page["build_url"],"transport":"documentation-only","body":None,"summary":"Use Build deploy/API guide","source":"build-guide"}


def join_upstream(server,path):
    server=(server or '').strip().rstrip('/')
    if server and not re.match(r'^[a-z]+://',server):server='https://'+server
    path='/' + (path or '').lstrip('/')
    # Avoid https://host/v1/v1/... when OpenAPI server and path both include v1.
    if server.endswith('/v1') and path.startswith('/v1/'):
        path=path[3:]
    return server+path

def guide_upstream(page):
    text='\n'.join(x.get('content','') for x in page.get('guides',[]))
    if 'grpc.nvcf.nvidia.com:443' in text:return 'grpc://grpc.nvcf.nvidia.com:443','grpc'
    m=re.search(r'(?:https?://)?((?:integrate|ai|health|optimize|climate)\.api\.nvidia\.com/v1/[A-Za-z0-9_./{}-]+)',text)
    if m:return 'https://'+m.group(1).rstrip('}'),'http-json'
    return None,None

def normalized_operations(mid,page,r):
    out=[]
    management_prefixes=('/v1/health/','/v1/metrics','/v1/license','/v1/metadata','/v1/manifest','/v1/version')
    for op in page.get("operations",[]):
        path=op.get("path","");servers=op.get("servers") or [GATEWAY+"/"]
        default_server='http://localhost:8000' if path.startswith(management_prefixes) else servers[0]
        url=join_upstream(default_server,path)
        template_url,template_path=template_endpoint(op)
        if template_url and "status/{requestId}" not in path:
            url,path=template_url,template_path
        body=None if op.get("method","POST").upper()=="GET" else json_example(op)
        if body:
            body["model"]=mid
            if "<%-" in json.dumps(body):body=None
            elif "/vlm/" in path:
                def localize_vlm(x):
                    if isinstance(x,dict):return {k:localize_vlm(v) for k,v in x.items()}
                    if isinstance(x,list):return [localize_vlm(v) for v in x]
                    if isinstance(x,str) and '<img src="http' in x:
                        return re.sub(r'<img src="[^"]+"\s*/?>','<img src="data:image/png;base64,REPLACE_WITH_BASE64"/>',x)
                    return x
                body=localize_vlm(body)
        if body is None and op.get("method","POST").upper()!="GET":
            fb=fallback_operation(mid,page,r);body=fb["body"]
        # Ensure all POST operations have at least a model field in the body
        if body is None and op.get("method","POST").upper()!="GET":
            body={"model":mid}
        ct=op.get("content_types") or ["application/json"];transport="http-multipart" if any("multipart" in x for x in ct) else "http-json"
        if mid in ('nvidia/bevformer','nvidia/sparsedrive') and not op.get('servers') and not template_url:
            # Official API Reference uses https://example.com: no public fixed
            # upstream is published. The Build playground is internally brokered.
            url=page['build_url'];transport='documentation-only';body=None
        out.append({"method":op.get("method","POST"),"path":path,"url":url,"transport":transport,"body":body,"summary":op.get("summary") or op.get("name"),"source":"build-openapi","content_types":ct})
    if not out:out=[fallback_operation(mid,page,r)]
    return out


def curl_code(op):
    if op["method"].upper()=="GET":
        url=op["url"].replace("{requestId}","$REQUEST_ID")
        return f"REQUEST_ID='replace-with-request-id'\ncurl -sS '{url}' \\\n  -H \"Authorization: Bearer $NVIDIA_API_KEY\" \\\n  -H 'Accept: application/json'",True
    if op["transport"]=="grpc":
        target=op["url"].replace('grpc://','')
        if target.startswith('localhost'):
            return f"# curl cannot invoke protobuf gRPC. Use grpcurl with the model's official proto/service.\ngrpcurl -plaintext {target} list",False
        return f"# curl cannot invoke protobuf gRPC. Hosted NVCF requires API key + function ID.\ngrpcurl -H \"authorization: Bearer $NVIDIA_API_KEY\" \\\n  -H \"function-id: $NVCF_FUNCTION_ID\" \\\n  {target} list",False
    if op["transport"]=="documentation-only":return "# No hosted HTTP operation is published. Follow the official Build/Deploy guide:\n# "+op["url"],False
    if op["transport"]=="http-multipart":return f"curl -sS -X {op['method']} '{op['url']}' \\\n  -H \"Authorization: Bearer $NVIDIA_API_KEY\" \\\n  -F 'file=@./input.bin'",True
    body=json.dumps(op.get("body") or {},ensure_ascii=False,indent=2);pre="";tag="'JSON'"
    if "REPLACE_WITH_BASE64" in body:
        pre="IMAGE_B64=$(base64 -w 0 ./input.png)\n";body=body.replace("REPLACE_WITH_BASE64","${IMAGE_B64}");tag="JSON"
    return pre+f"curl -sS -X {op['method']} '{op['url']}' \\\n  -H \"Authorization: Bearer $NVIDIA_API_KEY\" \\\n  -H 'Content-Type: application/json' \\\n  --data-binary @- <<{tag}\n{body}\nJSON",True


def python_code(op):
    if op["method"].upper()=="GET":
        url=op["url"].replace("{requestId}","{request_id}")
        return f"""import os
import requests

request_id = "replace-with-request-id"
response = requests.get(
    f"{url}",
    headers={{"Authorization": f"Bearer {{os.environ['NVIDIA_API_KEY']}}", "Accept": "application/json"}},
    timeout=120,
)
response.raise_for_status()
print(response.json())""",True
    if op["transport"]=="grpc":
        target=op["url"].replace('grpc://','')
        return f"""# Install: pip install grpcio grpcio-tools
# Compile the exact NVIDIA proto/service linked by this model's API Reference.
import os
import grpc

target = "{target}"
if target.startswith("localhost"):
    channel = grpc.insecure_channel(target)
    metadata = []
else:
    channel = grpc.secure_channel(target, grpc.ssl_channel_credentials())
    metadata = [
        ("authorization", f"Bearer {{os.environ['NVIDIA_API_KEY']}}"),
        ("function-id", os.environ["NVCF_FUNCTION_ID"]),
    ]
# stub = GeneratedServiceStub(channel)
# response = stub.GeneratedMethod(request, metadata=metadata)""",False
    if op["transport"]=="documentation-only":return "# No hosted HTTP operation is published. Follow the official Build/Deploy guide:\n# "+op["url"],False
    if op["transport"]=="http-multipart":return f"""import os
import requests

with open("./input.bin", "rb") as f:
    response = requests.{op['method'].lower()}(
        "{op['url']}",
        headers={{"Authorization": f"Bearer {{os.environ['NVIDIA_API_KEY']}}"}},
        files={{"file": ("input.bin", f)}},
        timeout=300,
    )
response.raise_for_status()
print(response.json())""",True
    body=json.dumps(op.get("body") or {},ensure_ascii=False)
    pre=""
    if "REPLACE_WITH_BASE64" in body:
        pre=('import base64\n\nwith open("./input.png", "rb") as f:\n'
             '    image_b64 = base64.b64encode(f.read()).decode()\n\n')
    return f"""import os
import requests
{pre if pre else ''}
payload = {_py_literal(body)}

response = requests.{op['method'].lower()}(
    "{op['url']}",
    headers={{
        "Authorization": f"Bearer {{os.environ['NVIDIA_API_KEY']}}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }},
    json=payload,
    timeout=300,
)
response.raise_for_status()
print(response.json())""",True


def _py_literal(body_json):
    """Render a JSON body as a Python literal (true/false/null -> True/False/None).

    The scraper's placeholder image marker becomes a live `image_b64` reference.
    """
    import ast
    try:
        obj=json.loads(body_json)
    except ValueError:
        return body_json
    literal=repr(obj)
    # Replace image markers with a reference to a variable that will be defined in the code
    literal=literal.replace("'data:image/png;base64,REPLACE_WITH_BASE64'","'data:image/png;base64,' + image_b64")
    literal=literal.replace("REPLACE_WITH_BASE64","' + image_b64 + '")
    try:
        ast.parse(literal)
    except SyntaxError:
        return body_json
    return literal


def node_code(op):
    if op["method"].upper()=="GET":
        url=op["url"].replace("{requestId}","${encodeURIComponent(requestId)}")
        return f"""const requestId='replace-with-request-id';
const response=await fetch(`{url}`,{{headers:{{Authorization:`Bearer ${{process.env.NVIDIA_API_KEY}}`,Accept:'application/json'}}}});
if(!response.ok) throw new Error(`${{response.status}}: ${{await response.text()}}`);
console.log(await response.json());""",True
    if op["transport"]=="grpc":
        target=op["url"].replace('grpc://','')
        return f"""// Install: npm i @grpc/grpc-js @grpc/proto-loader
// Load the exact NVIDIA proto/service linked by this model's API Reference.
import grpc from '@grpc/grpc-js';
const target='{target}';
const credentials=target.startsWith('localhost') ? grpc.credentials.createInsecure() : grpc.credentials.createSsl();
const metadata=new grpc.Metadata();
if (!target.startsWith('localhost')) {{
  metadata.add('authorization', `Bearer ${{process.env.NVIDIA_API_KEY}}`);
  metadata.add('function-id', process.env.NVCF_FUNCTION_ID);
}}
// const client = new GeneratedServiceClient(target, credentials);
// client.GeneratedMethod(request, metadata, callback);""",False
    if op["transport"]=="documentation-only":return "// No hosted operation is published. Follow the official Build/Deploy guide:\n// "+op["url"],False
    if op["transport"]=="http-multipart":return f"""import fs from 'node:fs';
const form=new FormData();
form.append('file',new Blob([fs.readFileSync('./input.bin')]),'input.bin');
const response=await fetch('{op['url']}',{{method:'{op['method']}',headers:{{Authorization:`Bearer ${{process.env.NVIDIA_API_KEY}}`}},body:form}});
if(!response.ok) throw new Error(`${{response.status}}: ${{await response.text()}}`);
console.log(await response.json());""",True
    body=json.dumps(op.get("body") or {},ensure_ascii=False,indent=2);pre="";media_fix=""
    if "REPLACE_WITH_BASE64" in body:
        pre="import fs from 'node:fs';\nconst imageBase64=fs.readFileSync('./input.png').toString('base64');\n"
        media_fix="""
function replaceMedia(value) {
  if (typeof value === 'string') return value.replaceAll('data:image/png;base64,REPLACE_WITH_BASE64', `data:image/png;base64,${imageBase64}`);
  if (Array.isArray(value)) return value.map(replaceMedia);
  if (value && typeof value === 'object') for (const key of Object.keys(value)) value[key] = replaceMedia(value[key]);
  return value;
}
replaceMedia(payload);
"""
    if op["path"]=="/chat/completions":
        return pre+f"""import OpenAI from 'openai';
const client=new OpenAI({{apiKey:process.env.NVIDIA_API_KEY,baseURL:'{GATEWAY}'}});
const payload={body};
{media_fix}const response=await client.chat.completions.create(payload);
console.log(response);""",True
    return pre+f"""const payload={body};
{media_fix}const response=await fetch('{op['url']}',{{method:'{op['method']}',headers:{{Authorization:`Bearer ${{process.env.NVIDIA_API_KEY}}`,'Content-Type':'application/json'}},body:JSON.stringify(payload)}});
if(!response.ok) throw new Error(`${{response.status}}: ${{await response.text()}}`);
console.log(await response.json());""",True


def db_open(path):
    d=sqlite3.connect(path);d.row_factory=sqlite3.Row;d.execute("pragma foreign_keys=on");d.executescript("""
    CREATE TABLE IF NOT EXISTS audit_runs(id INTEGER PRIMARY KEY,started_at TEXT,finished_at TEXT,index_total INTEGER,active_total INTEGER,page_errors INTEGER,key_used INTEGER,status TEXT);
    CREATE TABLE IF NOT EXISTS models(catalog_id TEXT PRIMARY KEY,served_model_id TEXT,publisher TEXT,name TEXT,title TEXT,description TEXT,build_url TEXT,nim_types_json TEXT,labels_json TEXT,attributes_json TEXT,modalities_json TEXT,free_endpoint INTEGER,downloadable INTEGER,partner_endpoint INTEGER,hosted_inventory INTEGER,served_id_source TEXT,live_status TEXT,last_verified_at TEXT,raw_resource_json TEXT);
    CREATE TABLE IF NOT EXISTS operations(id TEXT PRIMARY KEY,catalog_id TEXT,method TEXT,path TEXT,endpoint_url TEXT,transport TEXT,summary TEXT,source TEXT,request_json TEXT,content_types_json TEXT,FOREIGN KEY(catalog_id) REFERENCES models(catalog_id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS examples(id INTEGER PRIMARY KEY,operation_id TEXT,language TEXT,runnable INTEGER,code TEXT,FOREIGN KEY(operation_id) REFERENCES operations(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS verification(id INTEGER PRIMARY KEY,catalog_id TEXT,served_model_id TEXT,operation_id TEXT,tested_at TEXT,status TEXT,http_status INTEGER,latency_ms INTEGER,error TEXT,response_excerpt TEXT,payload_sha256 TEXT);
    CREATE TABLE IF NOT EXISTS gateway_models(id TEXT PRIMARY KEY,object TEXT,created INTEGER,owned_by TEXT,fetched_at TEXT,mapped_catalog_id TEXT,mapping_method TEXT,build_current INTEGER,endpoint_family TEXT,expected_endpoint TEXT,docs_url TEXT,raw_json TEXT);
    CREATE TABLE IF NOT EXISTS gateway_verification(id INTEGER PRIMARY KEY,model_id TEXT,tested_at TEXT,endpoint TEXT,status TEXT,http_status INTEGER,latency_ms INTEGER,response_excerpt TEXT,error TEXT);
    CREATE TABLE IF NOT EXISTS gateway_docs(model_id TEXT PRIMARY KEY,docs_url TEXT,http_status INTEGER,title TEXT,description TEXT,fetched_at TEXT);
    CREATE TABLE IF NOT EXISTS grpc_health_audit(catalog_id TEXT PRIMARY KEY,function_id TEXT,target TEXT,tested_at TEXT,status TEXT,grpc_health_status INTEGER,notes TEXT);
    -- Unified inventory view. Declared in the base schema so it always exists,
    -- even before gateway ingestion runs (no-key builds). ingest_gateway.py
    -- drops and recreates it after loading gateway rows; the definition is
    -- identical and references only base-schema columns.
    DROP VIEW IF EXISTS all_model_inventory;
    CREATE VIEW all_model_inventory AS
      select catalog_id as inventory_id,served_model_id,'build-current' as source,live_status as status from models
      union all
      select id,id,'gateway-only','gateway-listed' from gateway_models where mapped_catalog_id is null;
    """)
    # Migrate early databases whose audit timestamps had no declared affinity.
    info={r[1]:r[2].upper() for r in d.execute('pragma table_info(audit_runs)')}
    if info.get('started_at')!='TEXT' or info.get('finished_at')!='TEXT':
        d.executescript('''
        ALTER TABLE audit_runs RENAME TO audit_runs_legacy;
        CREATE TABLE audit_runs(id INTEGER PRIMARY KEY,started_at TEXT,finished_at TEXT,index_total INTEGER,active_total INTEGER,page_errors INTEGER,key_used INTEGER,status TEXT);
        INSERT INTO audit_runs SELECT id,started_at,finished_at,index_total,active_total,page_errors,key_used,status FROM audit_runs_legacy;
        DROP TABLE audit_runs_legacy;
        ''')
    return d


def opid(cid,op):return hashlib.sha256(f"{cid}|{op['method']}|{op['path']}".encode()).hexdigest()[:24]


def build_db(args):
    key=os.getenv("NVIDIA_API_KEY");resources,total=build_index(args.timeout);active=[r for r in resources if not is_deprecated(r)]
    print(f"Build index={total}; active non-deprecated={len(active)}",file=sys.stderr)
    pages,errors=fetch_pages(active,args.workers,args.timeout);api=inventory(key,args.timeout) if key else [];api_ids=[x["id"] for x in api]
    db=db_open(args.database)
    previous={r["catalog_id"]:(r["served_model_id"],r["live_status"],r["last_verified_at"],r["hosted_inventory"]) for r in db.execute("select catalog_id,served_model_id,live_status,last_verified_at,hosted_inventory from models")}
    run=db.execute("insert into audit_runs(started_at,index_total,active_total,key_used,status) values(?,?,?,?,?)",(now(),total,len(active),int(bool(key)),"running")).lastrowid
    db.execute("delete from examples");db.execute("delete from operations");db.execute("delete from models")
    for r in active:
        cid=catalog_id(r);page=pages.get(cid)
        if not page:continue
        sid,source=choose_served_id(cid,page,api_ids);labs=labels(r);at=attrs(r);nims=labs.get("nimType",[]);mods=modality(page,r)
        old=previous.get(cid)
        # A key-less refresh must not erase a previously observed gateway match.
        hosted=any(norm(x)==norm(sid) for x in api_ids) if key else bool(old and old[3])
        initial_status=("official_free_endpoint_unverified" if "Free Endpoint" in nims else ("official_downloadable" if "Download Available" in nims else ("official_partner_endpoint" if "Partner Endpoint" in nims else "official_listed")))
        last_verified=None
        if old and old[0]==sid and old[1] not in ("unverified","official_free_endpoint_unverified","official_downloadable","official_partner_endpoint","official_listed"):
            initial_status,last_verified=old[1],old[2]
        else:
            hist=db.execute("select status,tested_at from verification where catalog_id=? and served_model_id=? order by id desc limit 1",(cid,sid)).fetchone()
            if hist:initial_status,last_verified=hist["status"],hist["tested_at"]
        db.execute("insert into models values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(cid,sid,publisher(r),r["name"],page.get("title"),r.get("description"),page["build_url"],json.dumps(nims),json.dumps(labs),json.dumps(at),json.dumps(mods),int("Free Endpoint" in nims),int("Download Available" in nims),int("Partner Endpoint" in nims),int(hosted),source,initial_status,last_verified,json.dumps(r)))
        for op in normalized_operations(sid,page,r):
            oid=opid(cid,op);db.execute("insert into operations values(?,?,?,?,?,?,?,?,?,?)",(oid,cid,op["method"],op["path"],op["url"],op["transport"],op.get("summary"),op.get("source"),json.dumps(op.get("body")),json.dumps(op.get("content_types",[]))))
            cc,cr=curl_code(op);nc,nr=node_code(op);pc,pr=python_code(op)
            db.execute("insert into examples(operation_id,language,runnable,code) values(?,?,?,?)",(oid,"curl",int(cr),cc))
            db.execute("insert into examples(operation_id,language,runnable,code) values(?,?,?,?)",(oid,"node",int(nr),nc))
            db.execute("insert into examples(operation_id,language,runnable,code) values(?,?,?,?)",(oid,"python",int(pr),pc))
    db.execute("update audit_runs set finished_at=?,page_errors=?,status='ok' where id=?",(now(),len(errors),run));db.commit()
    print(f"DB models={db.execute('select count(*) from models').fetchone()[0]}, operations={db.execute('select count(*) from operations').fetchone()[0]}, page errors={len(errors)}")


def png_uri(size=256):
    rows=[]
    for y in range(size):
        row=bytearray([0])
        for x in range(size):row.extend((20,20,20) if (40<y<55 and 30<x<220) else (255,255,255))
        rows.append(bytes(row))
    def ch(t,d):return len(d).to_bytes(4,'big')+t+d+(zlib.crc32(t+d)&0xffffffff).to_bytes(4,'big')
    p=b'\x89PNG\r\n\x1a\n'+ch(b'IHDR',size.to_bytes(4,'big')*2+b'\x08\x02\0\0\0')+ch(b'IDAT',zlib.compress(b''.join(rows)))+ch(b'IEND',b'')
    return 'data:image/png;base64,'+base64.b64encode(p).decode()


def smoke_payload(model,op):
    tr=op["transport"];path=op["path"];sid=model["served_model_id"]
    if tr!="http-json":return None,"unsupported_or_specialized_transport"
    try: base=json.loads(op["request_json"] or "{}")
    except: base={}
    if not isinstance(base,dict):base={}
    base["model"]=sid
    if path=="/embeddings":
        base.update({"model":sid,"input":["test"]});base.setdefault("input_type","query");base.setdefault("encoding_format","float");return base,None
    if path=="/ranking" or "rerank" in path:
        return {"model":sid,"query":{"text":"GPU"},"passages":[{"text":"GPU acceleration"},{"text":"Cooking"}]},None
    if path not in ("/chat/completions","/completions"):
        # Test custom JSON operations only when Build provides a small,
        # self-contained official example. Skip scene/video generation payloads.
        if not base or any(k in base for k in ("scene_id","num_output_frames","video","audio")):
            return None,"custom_or_expensive_operation"
        raw=json.dumps(base)
        if len(raw)>20000:return None,"custom_or_expensive_operation"
        def custom_media(x):
            if isinstance(x,dict):return {k:custom_media(v) for k,v in x.items()}
            if isinstance(x,list):return [custom_media(v) for v in x]
            if isinstance(x,str) and "REPLACE_WITH_BASE64" in x:return x.replace("data:image/png;base64,REPLACE_WITH_BASE64",png_uri())
            return x
        return custom_media(base),None
    if path=="/completions":base.update({"model":sid,"prompt":"Hi","max_tokens":1,"stream":True});return base,None
    if not isinstance(base.get("messages"),list):base["messages"]=[{"role":"user","content":"Reply OK"}]
    # Keep model-specific fields (labels, tools, chat_template_kwargs) from the
    # official Build example. Minimize only token count and plain text prompt.
    # Some text-only models ship a Build example whose content is a list of
    # text parts ([{"type":"text","text":...}]) but their hosted endpoint only
    # accepts a plain string and 400s on the list form (e.g. upstage/solar).
    # Flatten text-only lists to a string; keep the list only when it carries
    # an image (true multimodal), so the smoke payload stays valid either way.
    for msg in base["messages"]:
        if isinstance(msg,dict) and msg.get("role")=="user":
            c=msg.get("content")
            if isinstance(c,str):
                msg["content"]="Reply OK"
            elif isinstance(c,list):
                has_image=any(isinstance(p,dict) and p.get("type")=="image_url" for p in c)
                if not has_image:
                    msg["content"]="Reply OK"
    def replace_media(x):
        if isinstance(x,dict):return {k:replace_media(v) for k,v in x.items()}
        if isinstance(x,list):return [replace_media(v) for v in x]
        if isinstance(x,str) and ("REPLACE_WITH_BASE64" in x or "<%- input.image" in x):return png_uri()
        return x
    base=replace_media(base)
    if "thinking_budget" in base:
        base["thinking_budget"]=1;base["max_tokens"]=2
    else:
        base["max_tokens"]=min(int(base.get("max_tokens",8) or 8),8)
    special=set(base)-{"model","messages","temperature","top_p","top_k","max_tokens","seed","stream","chat_template_kwargs","presence_penalty","repetition_penalty"}
    has_media=any(isinstance(m,dict) and isinstance(m.get("content"),list) for m in base["messages"])
    base["stream"]=not special and not has_media
    return base,None


def verify(args):
    key=os.getenv("NVIDIA_API_KEY")
    if not key:raise SystemExit("NVIDIA_API_KEY required for verify")
    if args.rpm <= 0:raise SystemExit("--rpm must be greater than zero")
    if args.timeout <= 0:raise SystemExit("--timeout must be greater than zero")
    db=db_open(args.database)
    # --resume: continue an interrupted live-test run by skipping models that
    # already have a verification row. Keeps the strict pipeline idempotent
    # across long sessions without re-spending API credit on completed models.
    resume=getattr(args,"resume",False)
    already={r["catalog_id"] for r in db.execute("select distinct catalog_id from verification")} if resume else set()
    if getattr(args,"model",None):
        models=db.execute("select * from models where free_endpoint=1 and catalog_id=? order by catalog_id",(args.model,)).fetchall()
    else:
        models=db.execute("select * from models where free_endpoint=1 order by catalog_id").fetchall()
    interval=60/args.rpm;last=0.;headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"};s=requests.Session()
    counts={}
    for i,m in enumerate(models,1):
        if m["catalog_id"] in already:
            counts["_resumed_skipped"]=counts.get("_resumed_skipped",0)+1;continue
        ops=db.execute("select * from operations where catalog_id=? order by case when path in ('/chat/completions','/completions','/embeddings','/ranking') then 0 else 1 end",(m["catalog_id"],)).fetchall();op=ops[0] if ops else None
        if not op:status="no_operation";payload=None;reason="No operation"
        else:payload,reason=smoke_payload(m,op);status="not_tested" if reason else "pending"
        if reason:
            db.execute("insert into verification(catalog_id,served_model_id,operation_id,tested_at,status,error) values(?,?,?,?,?,?)",(m["catalog_id"],m["served_model_id"],op["id"] if op else None,now(),status,reason));db.execute("update models set live_status=?,last_verified_at=? where catalog_id=?",(status,now(),m["catalog_id"]));db.commit();counts[status]=counts.get(status,0)+1;print(f"[{i}/{len(models)}] SKIP {m['catalog_id']}: {reason}");continue
        delay=interval-(time.monotonic()-last)
        if delay>0:time.sleep(delay)
        last=time.monotonic();start=time.monotonic();http=None;excerpt="";error=None
        try:
            stream=bool(payload.get("stream"));q=s.request(op["method"],op["endpoint_url"],headers=headers,json=payload,timeout=args.timeout,stream=stream);http=q.status_code
            if stream and 200<=http<300:
                for line in q.iter_lines(decode_unicode=True):
                    if line:excerpt=line[:1500];break
                q.close()
            else:excerpt=q.text[:1500]
            if 200<=http<300:status="verified_working"
            elif http==404:status="not_served_404"
            elif http in (401,403):status="auth_failed"
            elif http==429:status="rate_limited"
            elif http in (400,422):status="invalid_request"
            else:status="server_error" if http and http>=500 else "failed"
        except requests.Timeout as e:
            status="verified_working_headers" if http and 200<=http<300 else "timeout";error=str(e)
        except Exception as e:
            status="verified_working_headers" if http and 200<=http<300 else "network_error";error=str(e)
        latency=int((time.monotonic()-start)*1000);fp=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
        db.execute("insert into verification(catalog_id,served_model_id,operation_id,tested_at,status,http_status,latency_ms,error,response_excerpt,payload_sha256) values(?,?,?,?,?,?,?,?,?,?)",(m["catalog_id"],m["served_model_id"],op["id"],now(),status,http,latency,error,excerpt,fp));db.execute("update models set live_status=?,last_verified_at=? where catalog_id=?",(status,now(),m["catalog_id"]));db.commit();counts[status]=counts.get(status,0)+1;print(f"[{i}/{len(models)}] {status} {m['catalog_id']} -> {m['served_model_id']} HTTP={http} {latency}ms")
    print("Verification",counts)


def export(args):
    db=db_open(args.database);out=Path(args.output);out.mkdir(parents=True,exist_ok=True);rows=db.execute("select * from models order by free_endpoint desc,catalog_id").fetchall();data=[]
    md=["# Active NVIDIA </>Build Model Database","",f"> Generated {now()}  ","> Canonical source: build.nvidia.com/models  ","> Explicitly deprecated models are excluded.",""]
    for i,m in enumerate(rows,1):
        d=dict(m);d["nim_types"]=json.loads(d.pop("nim_types_json"));d["labels"]=json.loads(d.pop("labels_json"));d["attributes"]=json.loads(d.pop("attributes_json"));d["modalities"]=json.loads(d.pop("modalities_json"));d["operations"]=[]
        md += [f"## {i}. `{m['catalog_id']}`","",f"- Served model ID: `{m['served_model_id']}`",f"- Availability: {', '.join(d['nim_types'])}",f"- Live status: **{m['live_status']}**",f"- Modalities: {', '.join(d['modalities'])}",f"- Build: {m['build_url']}",""]
        for op in db.execute("select * from operations where catalog_id=? order by path",(m["catalog_id"],)):
            od=dict(op);od["request"]=json.loads(od.pop("request_json")) if od.get("request_json") else None;od["examples"]=[];md += [f"### `{op['method']} {op['path'] or '(specialized)'}`","",f"Endpoint: `{op['endpoint_url']}`  ",f"Transport: `{op['transport']}`",""]
            for ex in db.execute("select language,runnable,code from examples where operation_id=? order by language",(op["id"],)):
                ed=dict(ex);od["examples"].append(ed);label,lang=EXAMPLE_RENDER.get(ex["language"],(ex["language"],ex["language"]));md += [f"#### {label}","",f"Runnable directly: **{'yes' if ex['runnable'] else 'no; official alternative required'}**","",f"```{lang}",ex["code"],"```",""]
            d["operations"].append(od)
        data.append(d);md += ["---",""]
    summary={"active_models":len(rows),"free_endpoint":sum(x["free_endpoint"] for x in rows),"downloadable":sum(x["downloadable"] for x in rows),"partner":sum(x["partner_endpoint"] for x in rows),"verified_working":sum(x["live_status"]=="verified_working" for x in rows)}
    (out/"active-catalog.json").write_text(json.dumps({"generated_at":now(),"summary":summary,"models":data},ensure_ascii=False,indent=2)+"\n");(out/"active-catalog.md").write_text("\n".join(md))
    working=[x for x in data if x["live_status"] in ("verified_working","verified_working_headers")]
    (out/"verified-working.json").write_text(json.dumps({"generated_at":now(),"count":len(working),"models":working},ensure_ascii=False,indent=2)+"\n")
    wmd=["# Live-verified NVIDIA NIM models","",f"> {len(working)} active Build models returned HTTP 2xx in the latest hosted smoke test.",""]
    for i,x in enumerate(working,1):
        wmd += [f"## {i}. `{x['catalog_id']}`","",f"- Served ID: `{x['served_model_id']}`",f"- Status: **{x['live_status']}**",f"- Build: {x['build_url']}",""]
        for op in x["operations"]:
            if op["path"] not in ("/chat/completions","/completions","/embeddings","/ranking"):continue
            wmd += [f"### `{op['method']} {op['path']}`",""]
            for ex in op["examples"]:
                lab,lng=EXAMPLE_RENDER.get(ex["language"],(ex["language"],ex["language"]))
                wmd += [f"#### {lab}","",f"```{lng}",ex["code"],"```",""]
            break
        wmd += ["---",""]
    (out/"verified-working.md").write_text("\n".join(wmd))
    # A physically separate SQLite database containing only live-verified
    # hosted models, suitable for production routing without status filters.
    verified_db=out/"verified-working.sqlite3"
    if verified_db.exists():verified_db.unlink()
    vd=db_open(str(verified_db));working_ids={x["catalog_id"] for x in working}
    for table,key in (("models","catalog_id"),("operations","catalog_id"),("verification","catalog_id")):
        source_rows=db.execute(f"select * from {table}").fetchall()
        cols=[d[1] for d in db.execute(f"pragma table_info({table})")]
        sql=f"insert into {table}({','.join(cols)}) values({','.join('?' for _ in cols)})"
        for row in source_rows:
            if row[key] in working_ids:vd.execute(sql,tuple(row[c] for c in cols))
    opids={r[0] for r in vd.execute("select id from operations")}
    cols=[d[1] for d in db.execute("pragma table_info(examples)")];sql=f"insert into examples({','.join(cols)}) values({','.join('?' for _ in cols)})"
    for row in db.execute("select * from examples"):
        if row["operation_id"] in opids:vd.execute(sql,tuple(row[c] for c in cols))
    vd.commit();vd.close()
    with (out/"models.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.writer(f);w.writerow(["catalog_id","served_model_id","availability","live_status","build_url"])
        for x in rows:w.writerow([x["catalog_id"],x["served_model_id"],x["nim_types_json"],x["live_status"],x["build_url"]])
    print("Export",summary)


def run_all(args):
    original_timeout=args.timeout
    args.timeout=args.build_timeout;build_db(args)
    if os.getenv('NVIDIA_API_KEY'):
        args.timeout=args.verify_timeout;verify(args)
    args.timeout=original_timeout;export(args)

def main():
    p=argparse.ArgumentParser();p.add_argument("--database",default="data/active_nvidia_nim.sqlite3");sp=p.add_subparsers(dest="cmd",required=True)
    b=sp.add_parser("build");b.add_argument("--workers",type=int,default=16);b.add_argument("--timeout",type=int,default=60);b.set_defaults(fn=build_db)
    v=sp.add_parser("verify");v.add_argument("--rpm",type=float,default=20);v.add_argument("--timeout",type=int,default=120);v.add_argument("--model",help="Build catalog ID to test");v.add_argument("--resume",action="store_true",help="Skip models that already have a verification row (continue an interrupted run)");v.set_defaults(fn=verify)
    e=sp.add_parser("export");e.add_argument("--output",default="exports");e.set_defaults(fn=export)
    a=sp.add_parser("all");a.add_argument("--workers",type=int,default=16);a.add_argument("--rpm",type=float,default=20);a.add_argument("--timeout",type=int,default=120,help="compatibility/default timeout");a.add_argument("--build-timeout",type=int,default=60);a.add_argument("--verify-timeout",type=int,default=240);a.add_argument("--output",default="exports");a.set_defaults(fn=run_all)
    x=p.parse_args();Path(x.database).parent.mkdir(parents=True,exist_ok=True);x.fn(x)
if __name__=="__main__":main()
