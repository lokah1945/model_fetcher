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


def _http_get_with_retry(url: str, *, timeout: int, headers: dict, retries: int = 3, backoff: float = 1.5) -> "requests.Response":
    """GET with exponential backoff for transient 5xx / network errors.

    Returns the first non-5xx Response. 4xx responses are returned to the
    caller so it can decide whether to raise_for_status() or interpret them.
    Defined at module scope so sitemap_candidates / api_models / fetch_build_pages
    share one resilient HTTP helper.
    """
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            r = requests.get(url, timeout=timeout, headers=headers)
            if r.status_code < 500:
                return r
            last_exc = RuntimeError(f"HTTP {r.status_code} on {url}")
        except requests.RequestException as e:
            last_exc = e
        if attempt < retries - 1:
            import time as _t
            _t.sleep(backoff ** (attempt + 1))
    if last_exc:
        raise last_exc
    raise RuntimeError(f"GET failed for {url}")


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


def _prose_lines(content: str) -> str:
    """Keep only prose-looking lines from a guide.

    Build playground pages embed helper JavaScript (e.g. a media mimetype map
    mentioning "video" and "audio") in every model's guides, which caused
    false modality tags on text/vision-only models. Lines containing code
    punctuation are dropped before keyword matching.
    """
    keep = []
    for line in content.splitlines():
        s = line.strip()
        if not s or "{" in s or "}" in s or ";" in s or s.startswith(("const ", "import ", "curl ", "#!")):
            continue
        keep.append(s)
    return " ".join(keep)


def infer_modality(record: dict) -> list[str]:
    text = " ".join([
        record.get("title") or "", record.get("description") or "",
        " ".join(op.get("path", "") + " " + (op.get("summary") or "") for op in record.get("operations", [])),
        " ".join(_prose_lines(g.get("content", "")[:1000]) for g in record.get("guides", [])),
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


def _normalize_segment(name: str) -> str:
    """Lower-case and fold separator variants so 'meta' == 'Meta', 'llama-3_1' ~ 'llama-3.1'."""
    return re.sub(r"[._]+", "-", (name or "").lower())


# Namespaces that leak out of Build pages as "model": "<x>/<y>" JSON but are
# staging/internal prefixes, never a real request model ID.
_INVALID_MODEL_PUBLISHERS = {
    "stg", "staging", "stage", "dev", "test", "testing", "qa",
    "internal", "localhost", "example", "examples", "sample",
}


def _valid_model_id(model_id: str, publisher: str) -> bool:
    """Keep only model IDs that belong to *this* page's publisher.

    find_model_ids() is intentionally greedy and also harvests model IDs
    mentioned in comparison tables, getting-started snippets and HuggingFace
    doc links (e.g. ``meta/llama-3.3-70b-instruct`` on a MiniMax page, or
    staging prefixes like ``stg/nvidia``). Validating against the page
    publisher removes that cross-contamination while still preserving both the
    dotted request form (``meta/llama-3.1-8b-instruct``) and the underscored
    URL form (``meta/llama-3_1-8b-instruct``) of the real model.
    """
    head, sep, tail = model_id.partition("/")
    if not head or not sep or not tail or "/" in tail:
        return False
    if head.lower() in _INVALID_MODEL_PUBLISHERS:
        return False
    return _normalize_segment(head) == _normalize_segment(publisher)


def _dedupe_model_ids(ids, build_path: str) -> list[str]:
    """Collapse model IDs that differ only in casing.

    Build doc templates occasionally repeat a model id in HuggingFace casing
    (e.g. ``MiniMaxAI/MiniMax-M2.7``) while the authoritative OpenAPI
    requestJson and the URL slug use the lowercase NVIDIA-API form
    (``minimaxai/minimax-m2.7``). Those collide after lower-casing and only the
    canonical form is kept. IDs that differ by separator (``llama-3.1-...`` vs
    ``llama-3_1-...``) are intentionally left distinct because the dotted form
    is the real served id and the underscored form is the URL slug.
    """
    groups: dict[str, list[str]] = {}
    for mid in sorted(ids):
        groups.setdefault(mid.lower(), []).append(mid)
    result = []
    for group in groups.values():
        if len(group) == 1:
            result.append(group[0])
        elif build_path in group:
            result.append(build_path)
        else:
            lower = [g for g in group if g == g.lower()]
            result.append(lower[0] if lower else group[0])
    return sorted(result)


def classify_page_type(title: str | None, has_openapi: bool, operations: list[dict]) -> str:
    """Distinguish inference models from agentic blueprints and empty pages."""
    title = title or ""
    if "Blueprint by" in title:
        return "blueprint"
    if "Model by" in title or has_openapi or operations:
        return "model"
    return "other"


def parse_build_page(url: str, html: str) -> dict:
    chunks = flight_strings(html)
    specs = raw_json_objects(chunks, "openAPISpec")
    operations = []
    for spec in specs:
        operations.extend(operation_records(spec))
    title = page_title(html)
    path = unquote(urlparse(url).path).strip("/")
    publisher = path.split("/", 1)[0] if "/" in path else ""
    model_ids = set()
    for operation in operations:
        model_ids |= find_model_ids(operation)
    model_ids |= find_model_ids(useful_guides(chunks))
    if "/" in path:
        # URL slug hanya fallback; model ID request tetap diprioritaskan.
        model_ids.add(path)
    # Drop cross-contaminated / staging / HuggingFace-style IDs that do not
    # belong to this page's publisher, so model_ids stays authoritative.
    model_ids = {mid for mid in model_ids if _valid_model_id(mid, publisher)}
    # Collapse casing-only duplicates (keep the canonical lowercase/slug form).
    model_ids = set(_dedupe_model_ids(model_ids, path))
    record = {
        "build_url": url, "build_path": path, "title": title,
        "description": html_meta(html, "description"), "operations": operations,
        "guides": useful_guides(chunks), "model_ids": sorted(model_ids),
        "has_openapi": bool(specs), "page_bytes": len(html),
        "page_type": classify_page_type(title, bool(specs), operations),
    }
    record["modalities"] = infer_modality(record)
    return record


def sitemap_candidates(timeout: int) -> list[str]:
    response = _http_get_with_retry(f"{BUILD}/sitemap.xml", timeout=timeout, headers={"User-Agent": "Mozilla/5.0 NVIDIA-Build-catalog-scraper/2.0"})
    response.raise_for_status()
    root = ET.fromstring(response.content)
    # Sub-page suffixes that hang off a model/blueprint base page.
    sub_pages = {"api", "modelcard", "deploy", "projects", "blueprintcard"}
    excluded_publishers = {"explore", "station", "spark", "models", "blueprints", "search", "internal"}
    bases: dict[str, None] = {}  # insertion-ordered, deduplicated
    for node in root.iter():
        if not node.tag.endswith("loc") or not node.text:
            continue
        url = node.text.strip().replace("\\_", "_")
        parts = [p for p in urlparse(url).path.split("/") if p]
        if not parts or parts[0] in excluded_publishers:
            continue
        if len(parts) == 2:
            # Direct publisher/slug page (e.g. nvidia/llama-3_1-nemotron-...).
            if parts[1] in sub_pages:
                continue
            base = parts[0] + "/" + parts[1]
        elif len(parts) == 3:
            # Sub-page of a model/blueprint (e.g. nvidia/foo/modelcard,
            # nvidia/bar/deploy, baz/qux/blueprintcard). Derive its base so a
            # catalog entry is still discovered even if its index page is ever
            # omitted from the sitemap while its sub-pages remain.
            if parts[2] not in sub_pages or parts[1] in sub_pages:
                continue
            base = parts[0] + "/" + parts[1]
        else:
            continue
        if base not in bases:
            bases[base] = None
    return [f"{BUILD}/{b}" for b in bases]


def api_models(api_key: str, timeout: int) -> list[dict]:
    response = _http_get_with_retry(MODELS_API, timeout=timeout, headers={"Authorization": f"Bearer {api_key}"})
    response.raise_for_status()
    body = response.json()
    # Fail loudly if NVIDIA ever adds pagination to /v1/models so the
    # comprehensive scraper can never silently truncate the hosted inventory.
    if isinstance(body, dict) and (body.get("has_more") or body.get("next_page") or body.get("next_cursor")):
        raise RuntimeError("/v1/models now signals pagination; api_models() must walk pages.")
    return body.get("data", []) if isinstance(body, dict) else []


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
        response = _http_get_with_retry(url, timeout=timeout, headers=headers)
        response.raise_for_status()
        return parse_build_page(url, response.text)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch, url): url for url in urls}
        for number, future in enumerate(as_completed(futures), 1):
            url = futures[future]
            try:
                record = future.result()
                # Retain every genuine catalog page (inference models AND
                # blueprints). Only drop Next.js placeholder/soft-404 pages that
                # return HTTP 200 but carry none of: OpenAPI spec, operations,
                # guides, or a "Model by"/"Blueprint by" title. Nothing real is
                # silently discarded anymore.
                title = record["title"] or ""
                if (record["has_openapi"] or record["operations"]
                        or record["guides"] or "Model by" in title
                        or "Blueprint by" in title):
                    records.append(record)
                else:
                    errors.append({"url": url, "error": "empty-or-soft-404 page (no OpenAPI, operations, guides, or catalog title)"})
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
    model_pages = [p for p in pages if p.get("page_type") != "blueprint"]
    blueprint_pages = [p for p in pages if p.get("page_type") == "blueprint"]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "hosted_api_count": len(api_ids), "build_page_count": len(pages),
        "build_model_count": len(model_pages),
        "build_blueprint_count": len(blueprint_pages),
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
        f"> Build pages extracted: **{data['build_page_count']}** "
        f"(models: **{data.get('build_model_count', '?')}**, "
        f"blueprints: **{data.get('build_blueprint_count', '?')}**)  ",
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
    model_pages = [p for p in data["build_pages"] if p.get("page_type") != "blueprint"]
    for i, page in enumerate(model_pages, 1):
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
    blueprint_pages = [p for p in data["build_pages"] if p.get("page_type") == "blueprint"]
    if blueprint_pages:
        lines += ["## NVIDIA AI Blueprints (agentic workflows)", "",
                  "Blueprints are multi-step reference workflows built on top of NIM models. "
                  "They are catalog entries on build.nvidia.com but do not expose a single "
                  "inference endpoint, so they carry no cURL example here. Deploy them via the "
                  "Build blueprint card / NVIDIA AgentBlueprints.", ""]
        for i, page in enumerate(blueprint_pages, 1):
            lines += [f"### {i}. `{page['build_path']}`", "", f"- Build: {page['build_url']}",
                      f"- {page.get('title') or ''}",
                      f"- Modalities: {', '.join(page['modalities'])}",
                      f"- Catalog ID(s): {', '.join('`'+x+'`' for x in page['model_ids']) or '-'}", "",
                      "---", ""]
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
