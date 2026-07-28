#!/usr/bin/env python3
"""Multi-provider model catalog fetcher.

Fetches the model list of every supported AI provider from its *official*
source, normalizes the records into one schema, and stores them in the
``provider_models`` table of the catalog SQLite database next to the NVIDIA
NIM tables.

Official sources (all key-less):
  openrouter  GET https://openrouter.ai/api/v1/models
  nous        GET https://inference-api.nousresearch.com/v1/models
              (Nous Portal inference API; OpenRouter-compatible schema)
  opencode    GET https://models.dev/api.json -> provider "opencode"
              (models.dev is the official catalog service used by opencode;
              see https://opencode.ai/docs/zen)
  blackbox    GET https://docs.blackbox.ai/api-reference/models/chat-pricing
              (official docs pricing table, embedded as window.BB_MODELS).
              With BLACKBOX_API_KEY set, GET https://api.blackbox.ai/v1/models
              is used instead (authenticated live inventory).
  vercel      GET https://ai-gateway.vercel.sh/v1/models
              (Vercel AI Gateway public model index)

Free-model detection per provider:
  openrouter / nous  id ends with ':free' OR prompt+completion price == 0
  opencode           cost.input and cost.output are 0/absent (Zen marks free
                     variants with the '-free' suffix and omits/zeroes cost)
  blackbox           docs table lists 'Free' for both input and output
  vercel             input+output price == 0 OR id ends with '-free'

NVIDIA NIM is intentionally *not* fetched here: the existing audit pipeline
(audit_catalog.py) owns the NIM catalog with far deeper evidence (operations,
examples, tiers). The query layer merges both worlds.

Usage:
  python providers.py --database data/active_nvidia_nim.sqlite3
  python providers.py --database ... --providers openrouter,vercel
  python providers.py --database ... --output exports   # also write JSON
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

import env_config  # noqa: F401  (loads .env on import)
from env_config import free_only

USER_AGENT = "Mozilla/5.0 multi-provider-catalog/1"

PROVIDERS: dict[str, dict] = {
    "openrouter": {
        "name": "OpenRouter",
        "endpoint": "https://openrouter.ai/api/v1",
        "models_url": "https://openrouter.ai/api/v1/models",
        "auth_env": "OPENROUTER_API_KEY",
        "docs": "https://openrouter.ai/docs",
    },
    "nous": {
        "name": "Nous Portal",
        "endpoint": "https://inference-api.nousresearch.com/v1",
        "models_url": "https://inference-api.nousresearch.com/v1/models",
        "auth_env": "NOUS_API_KEY",
        "docs": "https://portal.nousresearch.com",
    },
    "opencode": {
        "name": "opencode Zen",
        "endpoint": "https://opencode.ai/zen/v1",
        "models_url": "https://models.dev/api.json",
        "auth_env": "OPENCODE_API_KEY",
        "docs": "https://opencode.ai/docs/zen",
    },
    "blackbox": {
        "name": "Blackbox AI",
        "endpoint": "https://api.blackbox.ai/v1",
        "models_url": "https://docs.blackbox.ai/api-reference/models/chat-pricing",
        "auth_env": "BLACKBOX_API_KEY",
        "docs": "https://docs.blackbox.ai",
    },
    "vercel": {
        "name": "Vercel AI Gateway",
        "endpoint": "https://ai-gateway.vercel.sh/v1",
        "models_url": "https://ai-gateway.vercel.sh/v1/models",
        "auth_env": "AI_GATEWAY_API_KEY",
        "docs": "https://vercel.com/docs/ai-gateway",
    },
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS provider_models(
  provider TEXT NOT NULL,
  model_id TEXT NOT NULL,
  publisher TEXT,
  name TEXT,
  description TEXT,
  context_length INTEGER,
  input_modalities_json TEXT,
  output_modalities_json TEXT,
  modalities_json TEXT,
  price_input_per_1m REAL,
  price_output_per_1m REAL,
  free INTEGER NOT NULL DEFAULT 0,
  listing_status TEXT NOT NULL DEFAULT 'official_listed',
  endpoint TEXT,
  auth_env TEXT,
  docs_url TEXT,
  source_url TEXT,
  fetched_at TEXT,
  raw_json TEXT,
  PRIMARY KEY (provider, model_id)
);
CREATE TABLE IF NOT EXISTS provider_fetch_runs(
  id INTEGER PRIMARY KEY,
  provider TEXT NOT NULL,
  fetched_at TEXT NOT NULL,
  source_url TEXT,
  model_count INTEGER,
  free_count INTEGER,
  status TEXT,
  error TEXT
);
"""

# NIM modality taxonomy (audit_catalog.py / nvidia_build_catalog_scraper.py) is
# the canonical vocabulary; provider raw input/output arrays are mapped onto it
# so every catalog speaks the same language.
NIM_MODALITIES = ("text/chat", "image/vision", "audio/speech", "video",
                  "embedding", "reranking", "ocr/document", "biology",
                  "safety/moderation", "simulation", "other/custom")


def normalize_modalities(inputs, outputs, model_id: str = "") -> list[str]:
    """Map provider raw input/output modality arrays onto the NIM taxonomy."""
    ins = {str(x).lower() for x in (inputs or [])}
    outs = {str(x).lower() for x in (outputs or [])}
    mid = (model_id or "").lower()
    mods: list[str] = []
    if ("embedding" in outs or "embeddings" in outs
            or any(k in mid for k in ("embed", "bge-", "-e5", "e5-", "gte-", "text-embedding"))):
        mods.append("embedding")
    if "rerank" in mid:
        mods.append("reranking")
    if "text" in ins and "text" in outs and not mods:
        mods.append("text/chat")
    if "image" in ins or "image" in outs:
        mods.append("image/vision")
    if ("audio" in ins or "audio" in outs
            or any(k in mid for k in ("whisper", "-tts", "tts-", "asr", "audio"))):
        mods.append("audio/speech")
    if "video" in ins or "video" in outs:
        mods.append("video")
    if "file" in ins:  # PDF/document input (OpenRouter 'file' modality)
        mods.append("ocr/document")
    if any(k in mid for k in ("guard", "safety", "moderation")):
        mods.append("safety/moderation")
    # de-dup, preserve order
    seen: set[str] = set()
    mods = [m for m in mods if not (m in seen or seen.add(m))]
    return mods or ["other/custom"]


def extract_publisher(provider: str, model_id: str, raw: dict | None = None) -> str:
    """Publisher/namespace following the NIM pattern (e.g. 'meta' of meta/llama-*)."""
    if provider == "blackbox":
        parts = model_id.split("/")
        return parts[1] if len(parts) >= 3 else "blackboxai"
    if "/" in model_id:
        return model_id.split("/", 1)[0]
    if raw and raw.get("family"):  # opencode Zen has no vendor namespace; family is closest
        return str(raw["family"])
    return model_id.split("-", 1)[0] if "-" in model_id else provider


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get(url: str, *, timeout: int, headers: dict | None = None, retries: int = 3) -> requests.Response:
    last: Exception | None = None
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json, text/html"}
    if headers:
        hdrs.update(headers)
    for attempt in range(retries):
        try:
            r = requests.get(url, timeout=timeout, headers=hdrs)
            if r.status_code < 500:
                return r
            last = RuntimeError(f"HTTP {r.status_code} on {url}")
        except requests.RequestException as exc:
            last = exc
        if attempt < retries - 1:
            time.sleep(1.5 ** (attempt + 1))
    raise last if last else RuntimeError(f"GET failed for {url}")


def _price_per_1m(per_token: object) -> float | None:
    """OpenRouter/Vercel prices are USD per token; convert to USD per 1M tokens.

    Negative prices (OpenRouter uses -1 for dynamic-pricing router models)
    are "not a fixed price" -> None.
    """
    if per_token in (None, ""):
        return None
    try:
        value = float(per_token)
    except (TypeError, ValueError):
        return None
    if value < 0:
        return None
    return round(value * 1_000_000, 6)


def _record(provider: str, model_id: str, **kw) -> dict:
    meta = PROVIDERS[provider]
    raw = kw.get("raw") or {}
    modalities = kw.get("modalities") or normalize_modalities(
        kw.get("input_modalities") or [], kw.get("output_modalities") or [], model_id)
    return {
        "provider": provider,
        "model_id": model_id,
        "publisher": kw.get("publisher") or extract_publisher(provider, model_id, raw),
        "name": kw.get("name"),
        "description": (kw.get("description") or "")[:2000] or None,
        "context_length": kw.get("context_length"),
        "input_modalities": kw.get("input_modalities") or [],
        "output_modalities": kw.get("output_modalities") or [],
        "modalities": modalities,
        "price_input_per_1m": kw.get("price_input_per_1m"),
        "price_output_per_1m": kw.get("price_output_per_1m"),
        "free": bool(kw.get("free")),
        # NIM-pattern listing status: everything here comes from the official
        # index (= NIM's 'official_listed'); live verification is a NIM-only
        # tier until providers get their own smoke tests.
        "listing_status": kw.get("listing_status") or "official_listed",
        "endpoint": kw.get("endpoint") or meta["endpoint"],
        "auth_env": meta["auth_env"],
        "docs_url": meta["docs"],
        "source_url": kw.get("source_url") or meta["models_url"],
        "raw": raw,
    }


# --------------------------------------------------------------------------- #
# Per-provider fetchers. Each returns a list of normalized records.
# --------------------------------------------------------------------------- #


def _openrouter_like(provider: str, timeout: int) -> list[dict]:
    """OpenRouter and Nous Portal share the same /v1/models schema."""
    meta = PROVIDERS[provider]
    r = _get(meta["models_url"], timeout=timeout)
    r.raise_for_status()
    body = r.json()
    out = []
    for m in body.get("data", []):
        pricing = m.get("pricing") or {}
        p_in = _price_per_1m(pricing.get("prompt"))
        p_out = _price_per_1m(pricing.get("completion"))
        arch = m.get("architecture") or {}
        is_free = m["id"].endswith(":free") or (
            p_in is not None and p_out is not None and p_in == 0 and p_out == 0
        )
        out.append(_record(
            provider, m["id"],
            name=m.get("name"),
            description=m.get("description"),
            context_length=m.get("context_length"),
            input_modalities=arch.get("input_modalities") or [],
            output_modalities=arch.get("output_modalities") or [],
            price_input_per_1m=p_in,
            price_output_per_1m=p_out,
            free=is_free,
            raw=m,
        ))
    return out


def fetch_openrouter(timeout: int = 60) -> list[dict]:
    return _openrouter_like("openrouter", timeout)


def fetch_nous(timeout: int = 60) -> list[dict]:
    return _openrouter_like("nous", timeout)


def fetch_opencode(timeout: int = 60) -> list[dict]:
    """opencode Zen catalog from models.dev (opencode's official catalog)."""
    meta = PROVIDERS["opencode"]
    r = _get(meta["models_url"], timeout=timeout)
    r.raise_for_status()
    body = r.json()
    zen = body.get("opencode") or {}
    out = []
    for model_id, m in (zen.get("models") or {}).items():
        cost = m.get("cost") or {}
        p_in = cost.get("input")
        p_out = cost.get("output")
        # models.dev cost is already USD per 1M tokens.
        is_free = not any(float(cost.get(k) or 0) for k in ("input", "output"))
        mods = m.get("modalities") or {}
        limit = m.get("limit") or {}
        out.append(_record(
            "opencode", model_id,
            name=m.get("name"),
            description=m.get("description"),
            context_length=limit.get("context"),
            input_modalities=mods.get("input") or [],
            output_modalities=mods.get("output") or [],
            price_input_per_1m=float(p_in) if p_in is not None else None,
            price_output_per_1m=float(p_out) if p_out is not None else None,
            free=is_free,
            raw=m,
        ))
    return out


_BB_MODELS_RE = re.compile(r"window\.BB_MODELS\s*=\s*(\[\[.*?\]\])\s*[;<]", re.S)


def _bb_price(cell: str) -> float | None:
    cell = (cell or "").strip()
    if cell.lower() == "free":
        return 0.0
    m = re.match(r"^\$([0-9.]+)$", cell)
    return float(m.group(1)) if m else None


def fetch_blackbox(timeout: int = 60, api_key: str | None = None) -> list[dict]:
    """Blackbox model list.

    Preferred: authenticated GET /v1/models (official API). Fallback (no key
    required): the official docs pricing table, embedded as window.BB_MODELS
    on https://docs.blackbox.ai/api-reference/models/chat-pricing.
    """
    meta = PROVIDERS["blackbox"]
    if api_key:
        r = _get(meta["endpoint"] + "/models", timeout=timeout,
                 headers={"Authorization": f"Bearer {api_key}"})
        if r.status_code == 200:
            body = r.json()
            out = []
            for m in body.get("data", []):
                mid = m.get("id") or ""
                if not mid:
                    continue
                is_free = mid.endswith(":free") or "-free" in mid.rsplit("/", 1)[-1]
                out.append(_record(
                    "blackbox", mid,
                    name=m.get("name") or mid,
                    free=is_free,
                    source_url=meta["endpoint"] + "/models",
                    raw=m,
                ))
            if out:
                return out
        # Fall through to the docs table on any authenticated failure.
    r = _get(meta["models_url"], timeout=timeout, headers={"Accept": "text/html"})
    r.raise_for_status()
    match = _BB_MODELS_RE.search(r.text)
    if not match:
        raise RuntimeError(
            "Blackbox docs page no longer embeds window.BB_MODELS; "
            "the fetcher must be updated to the new official format."
        )
    rows = json.loads(match.group(1))
    out = []
    for row in rows:
        # [model_id, input_price, output_price, context]
        mid, p_in_raw, p_out_raw = row[0], row[1] if len(row) > 1 else "", row[2] if len(row) > 2 else ""
        ctx = None
        if len(row) > 3:
            try:
                ctx = int(str(row[3]).replace(",", ""))
            except ValueError:
                ctx = None
        p_in = _bb_price(p_in_raw)
        p_out = _bb_price(p_out_raw)
        is_free = (p_in == 0 and p_out == 0) or mid.endswith(":free")
        # The official docs table is the LLM chat-model list, so text/chat is
        # the baseline; vision-capable families are tagged from the model id.
        mods = ["text/chat"]
        low = mid.lower()
        if any(k in low for k in ("pixtral", "-vl", "vision", "gemini", "nova")):
            mods.append("image/vision")
        out.append(_record(
            "blackbox", mid,
            name=mid.split("/", 1)[-1],
            context_length=ctx,
            price_input_per_1m=p_in,
            price_output_per_1m=p_out,
            free=is_free,
            modalities=mods,
            input_modalities=["text"],
            output_modalities=["text"],
            raw={"row": row},
        ))
    return out


def fetch_vercel(timeout: int = 60) -> list[dict]:
    meta = PROVIDERS["vercel"]
    r = _get(meta["models_url"], timeout=timeout)
    r.raise_for_status()
    body = r.json()
    out = []
    for m in body.get("data", []):
        pricing = m.get("pricing") or {}
        p_in = _price_per_1m(pricing.get("input"))
        p_out = _price_per_1m(pricing.get("output"))
        mods = m.get("modalities") or {}
        is_free = m["id"].endswith("-free") or (
            p_in is not None and p_out is not None and p_in == 0 and p_out == 0
        )
        out.append(_record(
            "vercel", m["id"],
            name=m.get("name"),
            description=m.get("description"),
            context_length=m.get("context_window"),
            input_modalities=mods.get("input") or [],
            output_modalities=mods.get("output") or [],
            price_input_per_1m=p_in,
            price_output_per_1m=p_out,
            free=is_free,
            raw=m,
        ))
    return out


FETCHERS = {
    "openrouter": fetch_openrouter,
    "nous": fetch_nous,
    "opencode": fetch_opencode,
    "blackbox": fetch_blackbox,
    "vercel": fetch_vercel,
}


# --------------------------------------------------------------------------- #
# Storage
# --------------------------------------------------------------------------- #


def _migrate_schema(db: sqlite3.Connection) -> None:
    """Upgrade an existing provider_models table to the NIM-pattern schema."""
    cols = [c[1] for c in db.execute("pragma table_info(provider_models)")]
    if cols and "publisher" not in cols:
        db.execute("drop table provider_models")  # data is refetched every run
        db.executescript(SCHEMA)


def store(db: sqlite3.Connection, provider: str, records: list[dict], source_url: str) -> dict:
    _migrate_schema(db)
    fetched = now()
    db.execute("delete from provider_models where provider=?", (provider,))
    for rec in records:
        db.execute(
            "insert into provider_models values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                rec["provider"], rec["model_id"], rec["publisher"], rec["name"], rec["description"],
                rec["context_length"],
                json.dumps(rec["input_modalities"]), json.dumps(rec["output_modalities"]),
                json.dumps(rec["modalities"]),
                rec["price_input_per_1m"], rec["price_output_per_1m"], int(rec["free"]),
                rec["listing_status"],
                rec["endpoint"], rec["auth_env"], rec["docs_url"], rec["source_url"],
                fetched, json.dumps(rec["raw"], ensure_ascii=False),
            ),
        )
    free_count = sum(1 for r in records if r["free"])
    db.execute(
        "insert into provider_fetch_runs(provider,fetched_at,source_url,model_count,free_count,status,error) "
        "values(?,?,?,?,?,?,?)",
        (provider, fetched, source_url, len(records), free_count, "ok", None),
    )
    db.commit()
    return {"provider": provider, "models": len(records), "free": free_count}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default="data/active_nvidia_nim.sqlite3")
    parser.add_argument("--providers", default=",".join(FETCHERS),
                        help="Comma-separated subset of: " + ", ".join(FETCHERS))
    parser.add_argument("--timeout", type=int, default=60)
    parser.add_argument("--output", default=None, help="Also export providers JSON to this directory")
    args = parser.parse_args()

    wanted = [p.strip() for p in args.providers.split(",") if p.strip()]
    unknown = [p for p in wanted if p not in FETCHERS]
    if unknown:
        raise SystemExit(f"Unknown providers: {', '.join(unknown)}. Valid: {', '.join(FETCHERS)}")

    Path(args.database).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(args.database)
    db.executescript(SCHEMA)

    import os
    summaries = []
    failures = []
    for provider in wanted:
        try:
            if provider == "blackbox":
                records = fetch_blackbox(args.timeout, api_key=os.environ.get("BLACKBOX_API_KEY"))
            else:
                records = FETCHERS[provider](args.timeout)
            summaries.append(store(db, provider, records, PROVIDERS[provider]["models_url"]))
            print(f"{provider}: {summaries[-1]['models']} models ({summaries[-1]['free']} free)")
        except Exception as exc:  # noqa: BLE001 - a provider outage must not kill the others
            db.execute(
                "insert into provider_fetch_runs(provider,fetched_at,source_url,model_count,free_count,status,error) "
                "values(?,?,?,?,?,?,?)",
                (provider, now(), PROVIDERS[provider]["models_url"], 0, 0, "error",
                 f"{type(exc).__name__}: {exc}"),
            )
            db.commit()
            failures.append(provider)
            print(f"{provider}: FAILED ({type(exc).__name__}: {exc})", file=sys.stderr)

    if args.output:
        out = Path(args.output)
        out.mkdir(parents=True, exist_ok=True)
        rows = db.execute(
            "select provider,model_id,publisher,name,context_length,modalities_json,"
            "price_input_per_1m,price_output_per_1m,free,listing_status,endpoint,"
            "auth_env,docs_url from provider_models order by provider,model_id"
        ).fetchall()
        payload = {
            "generated_at": now(),
            "free_only_env": free_only(),
            "providers": {p: s for p, s in ((s["provider"], s) for s in summaries)},
            "models": [
                {
                    "provider": r[0], "model_id": r[1], "publisher": r[2], "name": r[3],
                    "context_length": r[4], "modalities": json.loads(r[5] or "[]"),
                    "price_input_per_1m": r[6], "price_output_per_1m": r[7], "free": bool(r[8]),
                    "listing_status": r[9], "endpoint": r[10], "auth_env": r[11], "docs_url": r[12],
                }
                for r in rows
            ],
        }
        (out / "provider-models.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        print(f"Wrote {out / 'provider-models.json'} ({len(rows)} models)")

    db.close()
    if failures and len(failures) == len(wanted):
        return 1  # every provider failed -> real outage / contract change
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
