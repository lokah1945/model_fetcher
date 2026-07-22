#!/usr/bin/env python3
"""Katalog komprehensif NVIDIA NIM + </>Build.

Sumber digabungkan:
1. GET integrate.api.nvidia.com/v1/models (model hosted; perlu API key),
2. build.nvidia.com/sitemap.xml (semua modality di katalog Build),
3. OpenAPI spec, examples, template, dan getting-started yang tertanam di
   halaman Next.js Build.

Tidak menjalankan inference. API key hanya dikirim ke /v1/models.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import requests

BUILD = "https://build.nvidia.com"
MODELS_API = "https://integrate.api.nvidia.com/v1/models"
METHODS = ("get", "post", "put", "patch", "delete")
CODE_MARKERS = (
    "from openai import", "import OpenAI from", "from langchain_",
    "requests.post(", "requests.get(", "curl ", "curl -", "#!/bin/bash",
    "invoke_url=", "nvai_url", "NVAI_URL", "docker run", "grpc.nvcf",
    "pip install", "python-clients/", "client.chat.", "client.embeddings.",
)


class ScriptCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_script = False
        self.current: list[str] = []
        self.scripts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.in_script = True
            self.current = []

    def handle_data(self, data):
        if self.in_script:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.in_script:
            self.scripts.append("".join(self.current))
            self.in_script = False


def flight_strings(html: str) -> list[str]:
    parser = ScriptCollector()
    parser.feed(html)
    result = []
    prefix = "self.__next_f.push("
    for script in parser.scripts:
        if not script.startswith(prefix) or not script.endswith(")"):
            continue
        try:
            payload = json.loads(script[len(prefix):-1])
            if len(payload) > 1 and isinstance(payload[1], str):
                result.append(payload[1])
        except (json.JSONDecodeError, TypeError):
            pass
    return result


def raw_json_objects(chunks: list[str], key: str) -> list[dict]:
    decoder = json.JSONDecoder()
    found: list[dict] = []
    needle = json.dumps(key) + ":"
    for chunk in chunks:
        start = 0
        while True:
            pos = chunk.find(needle, start)
            if pos < 0:
                break
            brace = chunk.find("{", pos + len(needle))
            if brace < 0:
                break
            try:
                obj, used = decoder.raw_decode(chunk, brace)
                if isinstance(obj, dict):
                    found.append(obj)
                start = brace + used
            except json.JSONDecodeError:
                start = pos + len(needle)
    return found


def html_meta(html: str, name: str) -> str | None:
    patterns = [
        rf'<meta[^>]+name=["\']{re.escape(name)}["\'][^>]+content=["\']([^"\']*)',
        rf'<meta[^>]+content=["\']([^"\']*)["\'][^>]+name=["\']{re.escape(name)}["\']',
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.I)
        if match:
            return match.group(1).replace("&quot;", '"').replace("&amp;", "&")
    return None


def page_title(html: str) -> str | None:
    match = re.search(r"<title>(.*?)</title>", html, re.I | re.S)
    return re.sub(r"<[^>]+>", "", match.group(1)).strip() if match else None


def operation_records(spec: dict) -> list[dict]:
    records = []
    servers = [x.get("url") for x in spec.get("servers", []) if isinstance(x, dict)]
    for path, path_item in spec.get("paths", {}).items():
        if not isinstance(path_item, dict):
            continue
        for method in METHODS:
            operation = path_item.get(method)
            if not isinstance(operation, dict):
                continue
            meta = operation.get("x-nvai-meta") or {}
            examples = meta.get("examples") or []
            templates = meta.get("templates") or []
            content_types = list((operation.get("requestBody", {}).get("content") or {}).keys())
            records.append({
                "method": method.upper(), "path": path, "servers": servers,
                "summary": operation.get("summary"), "operation_id": operation.get("operationId"),
                "name": meta.get("name"), "description": meta.get("description"),
                "content_types": content_types, "examples": examples, "templates": templates,
            })
    return records


def find_model_ids(value: Any) -> set[str]:
    ids: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "model" and isinstance(item, str) and "/" in item:
                ids.add(item)
            ids |= find_model_ids(item)
    elif isinstance(value, list):
        for item in value:
            ids |= find_model_ids(item)
    elif isinstance(value, str):
        for match in re.finditer(r'["\\]model["\\]\s*:\s*["\\]+([A-Za-z0-9._-]+/[A-Za-z0-9._-]+)', value):
            ids.add(match.group(1))
        try:
            ids |= find_model_ids(json.loads(value))
        except (json.JSONDecodeError, TypeError):
            pass
    return ids


def clean_flight_text(text: str) -> str:
    text = re.sub(r"^[0-9a-f]+:T[0-9a-f]+,", "", text)
    return text.strip()


def useful_guides(chunks: list[str]) -> list[dict]:
    guides, seen = [], set()
    for raw in chunks:
        text = clean_flight_text(raw)
        if not (40 <= len(text) <= 40_000):
            continue
        if not any(marker.lower() in text.lower() for marker in CODE_MARKERS):
            continue
        # Abaikan objek React/Flight besar; ambil string panduan/template mandiri.
        if text.startswith(("[", "{", "I[", "HL[")):
            continue
        normalized = re.sub(r"\s+", " ", text)
        fingerprint = normalized[:500]
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        language = "text"
        low = text.lower()
        if "from openai import" in low or "import requests" in low or "from langchain_" in low:
            language = "python"
        elif "import openai from" in low or "const openai" in low:
            language = "javascript"
        elif "curl " in low or text.startswith("#!") or "docker run" in low:
            language = "bash"
        guides.append({"language": language, "content": text})
    return guides[:16]


def infer_modality(record: dict) -> list[str]:
    text = " ".join([
        record.get("title") or "", record.get("description") or "",
        " ".join(op.get("path", "") + " " + (op.get("summary") or "") for op in record.get("operations", [])),
        " ".join(g.get("content", "")[:1000] for g in record.get("guides", [])),
    ]).lower()
    result = []
    tests = [
        ("embedding", ("/embeddings", "embed", "retrieval")),
        ("reranking", ("/ranking", "rerank")),
        ("ocr/document", ("ocr", "document pars", "text extraction", "nemotron-parse")),
        ("audio/speech", ("speech", "audio", "asr", "tts", "riva", "transcri")),
        ("video", ("video", "lipsync", "speaker detection")),
        ("image/vision", ("image", "vision", "vlm", "visual", "flux", "diffusion")),
        ("biology", ("protein", "molecule", "drug", "genomics", "alphafold")),
        ("simulation/climate", ("simulation", "weather", "climate", "fluid")),
        ("safety/moderation", ("safety", "guard", "pii", "moderation")),
    ]
    for label, words in tests:
        if any(word in text for word in words):
            result.append(label)
    if any(op.get("path") in ("/chat/completions", "/completions") for op in record.get("operations", [])):
        result.insert(0, "text/chat")
    return list(dict.fromkeys(result)) or ["other/custom"]


def parse_build_page(url: str, html: str) -> dict:
    chunks = flight_strings(html)
    specs = raw_json_objects(chunks, "openAPISpec")
    operations = []
    for spec in specs:
        operations.extend(operation_records(spec))
    model_ids = set()
    for operation in operations:
        model_ids |= find_model_ids(operation)
    model_ids |= find_model_ids(useful_guides(chunks))
    path = unquote(urlparse(url).path).strip("/")
    if "/" in path:
        # URL slug hanya fallback; model ID request tetap diprioritaskan.
        model_ids.add(path)
    record = {
        "build_url": url, "build_path": path, "title": page_title(html),
        "description": html_meta(html, "description"), "operations": operations,
        "guides": useful_guides(chunks), "model_ids": sorted(model_ids),
        "has_openapi": bool(specs), "page_bytes": len(html),
    }
    record["modalities"] = infer_modality(record)
    return record


def sitemap_candidates(timeout: int) -> list[str]:
    response = requests.get(f"{BUILD}/sitemap.xml", timeout=timeout)
    response.raise_for_status()
    root = ET.fromstring(response.content)
    urls = []
    excluded = {"api", "modelcard", "deploy", "projects", "blueprintcard"}
    excluded_publishers = {"explore", "station", "spark", "models", "blueprints", "search", "internal"}
    for node in root.iter():
        if not node.tag.endswith("loc") or not node.text:
            continue
        url = node.text.strip().replace("\\_", "_")
        parts = [p for p in urlparse(url).path.split("/") if p]
        if len(parts) == 2 and parts[0] not in excluded_publishers and parts[1] not in excluded:
            urls.append(url.rstrip("/"))
    return list(dict.fromkeys(urls))


def api_models(api_key: str, timeout: int) -> list[dict]:
    response = requests.get(MODELS_API, headers={"Authorization": f"Bearer {api_key}"}, timeout=timeout)
    response.raise_for_status()
    return response.json().get("data", [])


def models_from_file(path: str) -> list[dict]:
    ids = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            ids.append({"id": line})
    return ids


def fetch_build_pages(urls: list[str], workers: int, timeout: int) -> tuple[list[dict], list[dict]]:
    records, errors = [], []
    headers = {"User-Agent": "Mozilla/5.0 NVIDIA-Build-catalog-scraper/2.0"}
    def fetch(url):
        response = requests.get(url, headers=headers, timeout=timeout)
        response.raise_for_status()
        return parse_build_page(url, response.text)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch, url): url for url in urls}
        for number, future in enumerate(as_completed(futures), 1):
            url = futures[future]
            try:
                record = future.result()
                # Halaman 404 Next.js sering HTTP 200 tetapi tidak punya artifact.
                if record["has_openapi"] or record["guides"] or "Model by" in (record["title"] or ""):
                    records.append(record)
            except Exception as exc:
                errors.append({"url": url, "error": f"{type(exc).__name__}: {exc}"})
            if number % 25 == 0:
                print(f"Build pages: {number}/{len(urls)}", file=sys.stderr)
    return records, errors


def fallback_for_model(model_id: str) -> dict:
    low = model_id.lower()
    if any(x in low for x in ("embed", "bge", "nvclip")):
        endpoint, kind = "/embeddings", "embedding"
        body = {"model": model_id, "input": ["Hello world"], "input_type": "query"}
    else:
        endpoint, kind = "/chat/completions", "text/chat (fallback; verifikasi Build/API Reference)"
        body = {"model": model_id, "messages": [{"role": "user", "content": "Hello"}], "max_tokens": 512}
    return {"endpoint": endpoint, "classification": kind, "example_body": body}


def merge(api_items: list[dict], pages: list[dict]) -> dict:
    by_model: dict[str, list[dict]] = {}
    for page in pages:
        for model_id in page["model_ids"]:
            by_model.setdefault(model_id, []).append(page)
    api_ids = [x.get("id") for x in api_items if x.get("id")]
    api_records = []
    for item in api_items:
        model_id = item.get("id")
        if not model_id:
            continue
        matches = by_model.get(model_id, [])
        # Alias punctuation/version: request ID memakai titik, sedangkan URL Build
        # sering underscore atau menghilangkan suffix v0.x. Beberapa layanan juga
        # menambahkan prefix "ai-" hanya pada ID gateway.
        if not matches:
            norm = re.sub(r"[._]", "-", model_id.lower())
            publisher, _, slug = norm.partition("/")
            aliases = {norm}
            aliases.add(re.sub(r"-v0-[0-9]+$", "", norm))
            if slug.startswith("ai-"):
                aliases.add(publisher + "/" + slug[3:])
            for page in pages:
                page_norm = re.sub(r"[._]", "-", page["build_path"].lower())
                if page_norm in aliases:
                    matches.append(page)
        api_records.append({
            "id": model_id, "api_metadata": item, "build_matches": [p["build_url"] for p in matches],
            "status": "api+build" if matches else "api-only/legacy-or-unlisted",
            "fallback": None if matches else fallback_for_model(model_id),
        })
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "hosted_api_count": len(api_ids), "build_page_count": len(pages),
        "hosted_models": api_records, "build_pages": sorted(pages, key=lambda x: x["build_path"]),
    }


def json_body(example: dict) -> str | None:
    value = example.get("requestJson") if isinstance(example, dict) else None
    return value.strip() if isinstance(value, str) else None


def markdown(data: dict) -> str:
    lines = [
        "# NVIDIA NIM + </>Build — Comprehensive How-to-use Catalog", "",
        f"> Generated: {data['generated_at']}  ",
        f"> Hosted `/v1/models`: **{data['hosted_api_count']}** model  ",
        f"> Build pages extracted: **{data['build_page_count']}**  ",
        "> No inference request was executed.", "",
        "## Why the counts differ", "",
        "`/v1/models` is the inventory served by the hosted OpenAI-compatible gateway. "
        "The Build catalog/sitemap also contains downloadable, preview, partner, gRPC, image, video, speech, biology, simulation, and retired pages. "
        "Conversely, some hosted legacy IDs no longer have a current public Build page. Therefore neither source is a substitute for the other.", "",
        "## Hosted API inventory", "",
        "| # | Model ID | Mapping |", "|---:|---|---|",
    ]
    for i, item in enumerate(data["hosted_models"], 1):
        links = ", ".join(f"[Build]({x})" for x in item["build_matches"]) or item["status"]
        lines.append(f"| {i} | `{item['id']}` | {links} |")
    lines += ["", "## Build catalog and exact usage", ""]
    for i, page in enumerate(data["build_pages"], 1):
        lines += [f"### {i}. `{page['build_path']}`", "", f"- Build: {page['build_url']}",
                  f"- Modalities: {', '.join(page['modalities'])}",
                  f"- Request model ID(s): {', '.join('`'+x+'`' for x in page['model_ids'])}", ""]
        if page.get("description"):
            lines += [page["description"], ""]
        for op in page["operations"]:
            servers = op.get("servers") or ["https://integrate.api.nvidia.com/v1/"]
            lines += [f"#### `{op['method']} {op['path']}`", "",
                      f"- Server: `{servers[0]}`", f"- Summary: {op.get('summary') or op.get('name') or '-'}",
                      f"- Content types: {', '.join(op.get('content_types') or []) or '-'}", ""]
            for ex_no, example in enumerate(op.get("examples") or [], 1):
                body = json_body(example)
                if body:
                    server = (servers[0] if servers else "https://integrate.api.nvidia.com/v1/").rstrip("/")
                    endpoint_url = server + "/" + op["path"].lstrip("/")
                    lines += [
                        f"**Example request {ex_no}: {example.get('name','')}**", "",
                        "```json", body, "```", "",
                        "**Runnable shell request:**", "", "```bash",
                        f"curl -sS -X {op['method']} '{endpoint_url}' \\",
                        "  -H \"Authorization: Bearer $NVIDIA_API_KEY\" \\",
                        "  -H 'Content-Type: application/json' \\",
                        "  --data-binary @- <<'JSON'", body, "JSON", "```", "",
                        "**Runnable Python request:**", "", "```python",
                        "import json", "import os", "import requests", "",
                        f"url = {endpoint_url!r}",
                        "headers = {'Authorization': f\"Bearer {os.environ['NVIDIA_API_KEY']}\"}",
                        "payload = json.loads(r'''" + body + "''')",
                        f"response = requests.{op['method'].lower()}(url, headers=headers, json=payload, timeout=120)",
                        "response.raise_for_status()", "print(json.dumps(response.json(), indent=2))",
                        "```", "",
                    ]
            templates = op.get("templates") or []
            for template in templates:
                req = template.get("requestEjs") if isinstance(template, dict) else None
                if not isinstance(req, dict):
                    continue
                for lang, code in req.items():
                    if isinstance(code, str):
                        lines += [f"**Build template ({lang}, EJS):**", "", f"```{lang if lang != 'curl' else 'bash'}", code, "```", ""]
        if page["guides"]:
            lines += ["#### Additional Build-provided code / getting started", ""]
            for guide in page["guides"]:
                text = guide["content"]
                if text.startswith("#") or "```" in text:
                    lines += [text, ""]
                else:
                    fence = "````" if "```" in text else "```"
                    lines += [f"{fence}{guide['language']}", text, fence, ""]
        lines += ["---", ""]
    api_only = [x for x in data["hosted_models"] if not x["build_matches"]]
    if api_only:
        lines += ["## Hosted IDs without a matched current Build page", "",
                  "The fallback below is inferred conservatively. Check the NVIDIA API Reference before production use.", ""]
        for item in api_only:
            f = item["fallback"]
            lines += [f"### `{item['id']}`", "", f"- Classification: {f['classification']}",
                      f"- Suggested endpoint: `{f['endpoint']}`", "", "```json",
                      json.dumps(f["example_body"], ensure_ascii=False, indent=2), "```", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-key", default=os.getenv("NVIDIA_API_KEY"), help="NVIDIA key; default NVIDIA_API_KEY")
    parser.add_argument("--models-file", help="Satu model ID per baris; fallback jika tidak memakai API key")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--timeout", type=int, default=45)
    parser.add_argument("--output", default="nvidia-build-comprehensive")
    parser.add_argument("--max-pages", type=int, help="Untuk testing")
    args = parser.parse_args()

    api_items = api_models(args.api_key, args.timeout) if args.api_key else (
        models_from_file(args.models_file) if args.models_file else []
    )
    urls = sitemap_candidates(args.timeout)
    if args.max_pages:
        urls = urls[:args.max_pages]
    print(f"Hosted models: {len(api_items)}; Build candidates: {len(urls)}", file=sys.stderr)
    pages, errors = fetch_build_pages(urls, args.workers, args.timeout)
    data = merge(api_items, pages)
    data["fetch_errors"] = errors
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "catalog.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out / "catalog.md").write_text(markdown(data), encoding="utf-8")
    print(f"Done: {len(pages)} Build pages, {len(errors)} fetch errors -> {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
