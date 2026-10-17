#!/usr/bin/env python3
"""Shared, read-only query layer over the NIM catalog SQLite database.

This is the single source of truth for catalog lookups. Both the HTTP API
(catalog_service.py) and the MCP server (mcp_server.py) call these functions so
behavior stays identical across transports. Everything here is read-only and
network-free, which makes it fast, deterministic, and unit-testable.

A "catalog_id" is publisher/slug (e.g. ``meta/llama-3.1-8b-instruct``).
Verification tiers come from the ``model_audit`` table populated by
finalize_audit.py (live_inference_verified / official_contract_downloadable /
official_contract_specialized_transport / official_contract_unverified /
live_test_failed).
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_DB = str(Path(__file__).parent / "data" / "active_nvidia_nim.sqlite3")

# Tiers that are safe to recommend for hosted production use without extra steps.
HOST_READY_TIERS = {"live_inference_verified"}

# Auth hint per upstream host, used to make endpoint advice self-contained.
_AUTH_FOR_HOST = {
    "integrate.api.nvidia.com": "Authorization: Bearer $NVIDIA_API_KEY",
    "ai.api.nvidia.com": "Authorization: Bearer $NVIDIA_API_KEY",
    "health.api.nvidia.com": "Authorization: Bearer $NVIDIA_API_KEY",
    "optimize.api.nvidia.com": "Authorization: Bearer $NVIDIA_API_KEY",
    "climate.api.nvidia.com": "Authorization: Bearer $NVIDIA_API_KEY",
    "localhost": "Self-hosted NIM; no hosted Bearer token by default",
}


def open_db(path: str = DEFAULT_DB) -> sqlite3.Connection:
    """Open the catalog read-only. Raises FileNotFoundError if the DB is absent."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(
            f"Catalog database not found at {path}. Run the build pipeline first: "
            "`python audit_catalog.py --database {path} build` or `make catalog`."
        )
    conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _loads(value: Any, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return default


def _host(url: str) -> str:
    try:
        from urllib.parse import urlparse
        h = urlparse(url).hostname
        return h or ""
    except Exception:
        return ""


def _table_exists(db: sqlite3.Connection, name: str) -> bool:
    row = db.execute(
        "select 1 from sqlite_master where type in ('table','view') and name=?", (name,)
    ).fetchone()
    return row is not None


def _audit_populated(db: sqlite3.Connection) -> bool:
    """True only when the tiered audit (model_audit) table exists and has rows.

    A catalog produced by `audit_catalog build` alone has no model_audit table
    (finalize_audit.py creates it). Tier/working-eligibility/recommendation
    queries depend on it, so callers use this to detect a partial build and
    degrade gracefully instead of silently returning empty results.
    """
    return _table_exists(db, "model_audit") and bool(
        db.execute("select count(*) from model_audit").fetchone()[0]
    )


def shape_summary(row: sqlite3.Row) -> dict:
    """Compact, JSON-safe summary of a model (no nested operations/examples)."""
    return {
        "catalog_id": row["catalog_id"],
        "served_model_id": row["served_model_id"],
        "publisher": row["publisher"],
        "title": row["title"],
        "description": (row["description"] or "").strip()[:280],
        "modalities": _loads(row["modalities_json"], []),
        "availability": _loads(row["nim_types_json"], []),
        "live_status": row["live_status"],
        "verification_tier": row["verification_tier"] if "verification_tier" in row.keys() else None,
        "working_eligible": bool(row["working_eligible"]) if "working_eligible" in row.keys() else False,
        "free_endpoint": bool(row["free_endpoint"]),
        "downloadable": bool(row["downloadable"]),
        "build_url": row["build_url"],
    }


def stats(db: sqlite3.Connection) -> dict:
    """High-level catalog counts and per-tier breakdown."""
    out: dict[str, Any] = {"active": 0, "working": 0, "tiers": {}, "audit_populated": False}
    if not _table_exists(db, "models"):
        return out
    out["active"] = db.execute("select count(*) from models").fetchone()[0]
    if _audit_populated(db):
        out["working"] = db.execute(
            "select count(*) from model_audit where working_eligible=1"
        ).fetchone()[0]
        out["tiers"] = {
            r[0]: r[1]
            for r in db.execute(
                "select verification_tier, count(*) from model_audit group by 1"
            )
        }
        out["audit_populated"] = True
    elif out["active"]:
        # Partial build: models exist but the tiered audit has not been run.
        out["warning"] = (
            "Tiered audit not populated. Run finalize_audit.py (or `make catalog`) "
            "to enable verification tiers, working-eligibility, and recommendations."
        )
    out["generated_from"] = _latest_run(db)
    return out


def _latest_run(db: sqlite3.Connection) -> dict | None:
    if not _table_exists(db, "audit_runs"):
        return None
    row = db.execute(
        "select finished_at, index_total, active_total from audit_runs "
        "where status='ok' order by id desc limit 1"
    ).fetchone()
    if not row:
        return None
    return {"finished_at": row["finished_at"], "index_total": row["index_total"],
            "active_total": row["active_total"]}


def _models_join(db: sqlite3.Connection, where: str, params: list, limit: int) -> list:
    has_audit = _table_exists(db, "model_audit")
    cols = ("m.catalog_id,m.served_model_id,m.publisher,m.title,m.description,"
            "m.modalities_json,m.nim_types_json,m.live_status,m.free_endpoint,"
            "m.downloadable,m.build_url")
    if has_audit:
        sql = (f"select {cols},a.verification_tier,a.working_eligible "
               "from models m left join model_audit a on a.catalog_id=m.catalog_id "
               f"where {where} order by m.catalog_id limit ?")
    else:
        sql = (f"select {cols},NULL as verification_tier,0 as working_eligible "
               f"from models m where {where} order by m.catalog_id limit ?")
    return [shape_summary(r) for r in db.execute(sql, [*params, int(limit)])]


def search_models(
    db: sqlite3.Connection,
    query: str | None = None,
    modality: str | None = None,
    tier: str | None = None,
    working_only: bool = False,
    free_only: bool = False,
    publisher: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """Search active models with optional filters. Empty filters = all models."""
    clauses: list[str] = []
    params: list[Any] = []
    if query:
        # _escape_like() backslash-escapes % _ \ ; the ESCAPE clause is what
        # makes those escapes real (SQLite has no default escape character).
        clauses.append("(m.catalog_id like ? escape '\\' or m.title like ? escape '\\' "
                       "or m.description like ? escape '\\')")
        q = f"%{_escape_like(query)}%"
        params += [q, q, q]
    if modality:
        clauses.append("lower(m.modalities_json) like ? escape '\\'")
        params.append(f'%"{modality.lower()}"%')
    if publisher:
        clauses.append("lower(m.publisher)=?")
        params.append(publisher.lower())
    if free_only:
        clauses.append("m.free_endpoint=1")
    if tier or working_only:
        if not _table_exists(db, "model_audit"):
            # Nothing matches a tier/working filter when audit data is absent.
            return []
        if tier:
            clauses.append("a.verification_tier=?")
            params.append(tier)
        if working_only:
            clauses.append("a.working_eligible=1")
    where = " and ".join(clauses) if clauses else "1=1"
    return _models_join(db, where, params, max(1, min(limit, 500)))


def get_model(db: sqlite3.Connection, catalog_id: str) -> dict | None:
    """Full model detail including operations and runnable examples."""
    has_audit = _table_exists(db, "model_audit")
    if has_audit:
        row = db.execute(
            "select m.*,a.verification_tier,a.working_eligible,a.runtime_scope,"
            "a.failure_reason,a.api_reference_url "
            "from models m left join model_audit a on a.catalog_id=m.catalog_id "
            "where m.catalog_id=?", (catalog_id,)
        ).fetchone()
    else:
        row = db.execute("select * from models where catalog_id=?", (catalog_id,)).fetchone()
    if not row:
        return None
    return {
        "catalog_id": row["catalog_id"],
        "served_model_id": row["served_model_id"],
        "publisher": row["publisher"],
        "name": row["name"],
        "title": row["title"],
        "description": row["description"],
        "modalities": _loads(row["modalities_json"], []),
        "availability": _loads(row["nim_types_json"], []),
        "live_status": row["live_status"],
        "verification_tier": row["verification_tier"] if "verification_tier" in row.keys() else None,
        "working_eligible": bool(row["working_eligible"]) if "working_eligible" in row.keys() else False,
        "runtime_scope": row["runtime_scope"] if "runtime_scope" in row.keys() else None,
        "failure_reason": row["failure_reason"] if "failure_reason" in row.keys() else None,
        "api_reference_url": row["api_reference_url"] if "api_reference_url" in row.keys() else None,
        "build_url": row["build_url"],
        "operations": operations_for(db, catalog_id),
    }


def operations_for(db: sqlite3.Connection, catalog_id: str) -> list[dict]:
    """All operations for a model, each annotated with runnable examples + auth."""
    ops = []
    for o in db.execute(
        "select * from operations where catalog_id=? order by path", (catalog_id,)
    ):
        examples = [
            {"language": e["language"], "runnable": bool(e["runnable"]), "code": e["code"]}
            for e in db.execute(
                "select language,runnable,code from examples where operation_id=? "
                "order by language", (o["id"],)
            )
        ]
        host = _host(o["endpoint_url"])
        ops.append({
            "method": o["method"],
            "path": o["path"],
            "endpoint": o["endpoint_url"],
            "host": host,
            "transport": o["transport"],
            "auth": _AUTH_FOR_HOST.get(host, "See official Build/API Reference"),
            "summary": o["summary"],
            "request": _loads(o["request_json"], None),
            "content_types": _loads(o["content_types_json"], []),
            "runnable": any(e["runnable"] for e in examples),
            "examples": examples,
        })
    return ops


def get_usage_example(
    db: sqlite3.Connection, catalog_id: str, language: str = "curl"
) -> dict | None:
    """Return the first runnable example of a language for a model, with context."""
    language = (language or "curl").lower()
    lang_map = {"bash": "curl", "sh": "curl", "shell": "curl",
                "javascript": "node", "js": "node", "typescript": "node",
                "python": "python", "py": "python"}
    language = lang_map.get(language, language)
    if language not in ("curl", "node", "python"):
        return {"error": f"Unsupported language '{language}'. Use curl, node, or python."}
    row = db.execute(
        "select e.code,e.runnable,o.method,o.path,o.endpoint_url,o.transport "
        "from models m join operations o on o.catalog_id=m.catalog_id "
        "join examples e on e.operation_id=o.id "
        "where m.catalog_id=? and e.language=? "
        "order by e.runnable desc,o.path limit 1", (catalog_id, language)
    ).fetchone()
    if not row:
        return None
    return {
        "catalog_id": catalog_id,
        "language": language,
        "runnable": bool(row["runnable"]),
        "endpoint": row["endpoint_url"],
        "transport": row["transport"],
        "method": row["method"],
        "code": row["code"],
    }


def get_endpoints(db: sqlite3.Connection, catalog_id: str) -> list[dict] | None:
    """Endpoint/transport summary for every operation of a model."""
    if not db.execute("select 1 from models where catalog_id=?", (catalog_id,)).fetchone():
        return None
    out = []
    for o in operations_for(db, catalog_id):
        out.append({
            "method": o["method"], "path": o["path"], "endpoint": o["endpoint"],
            "host": o["host"], "transport": o["transport"], "auth": o["auth"],
            "runnable": o["runnable"], "summary": o["summary"],
        })
    return out


def list_publishers(db: sqlite3.Connection) -> list[dict]:
    """Publishers with model counts, ordered by count descending."""
    if not _table_exists(db, "models"):
        return []
    return [
        {"publisher": r[0], "models": r[1]}
        for r in db.execute(
            "select publisher, count(*) from models group by 1 order by 2 desc, 1"
        )
    ]


def list_tiers(db: sqlite3.Connection) -> dict:
    """All verification tiers with their member counts and descriptions."""
    descriptions = {
        "live_inference_verified": "Returned HTTP 2xx in a live hosted smoke test; safe for production routing.",
        "official_contract_downloadable": "Active official NIM; self-hosted (local GPU/container) deployment required.",
        "official_contract_specialized_transport": "Official contract verified; live testing needs gRPC/media/private access.",
        "official_contract_partner": "Active partner model; partner credentials/runtime required.",
        "official_contract_unverified": "Active Build listing; no safe live test completed yet.",
        "live_test_failed": "Live test returned 4xx/5xx/timeout; kept in audit, excluded from working.",
    }
    if not _audit_populated(db):
        return {"tiers": {}, "audit_populated": False,
                "note": "Tiered audit not populated. Run finalize_audit.py (or `make catalog`) to compute tiers."}
    rows = db.execute(
        "select verification_tier, count(*) from model_audit group by 1 order by 1"
    ).fetchall()
    return {"tiers": {r[0]: {"count": r[1], "description": descriptions.get(r[0], "")}
                      for r in rows}, "audit_populated": True}


# Task-phrase keywords -> catalog modality tag, used by recommend_models so a
# natural task like "embed documents for RAG" matches embedding models even
# though the literal phrase appears in no model description.
_TASK_MODALITY_HINTS = [
    ("embedding", ("embed", "embedding", "vector", "retrieval", "rag", "semantic search")),
    ("reranking", ("rerank", "re-rank", "ranking")),
    ("image/vision", ("image", "vision", "visual", "picture", "photo")),
    ("ocr/document", ("ocr", "document", "pdf", "table extraction", "parse")),
    ("audio/speech", ("speech", "audio", "voice", "tts", "asr", "transcribe", "transcription")),
    ("video", ("video",)),
    ("biology", ("protein", "molecule", "drug", "genomic", "biology")),
    ("safety/moderation", ("safety", "moderation", "guardrail", "jailbreak", "pii")),
    ("text/chat", ("chat", "conversation", "assistant", "llm", "text generation", "summariz", "translat")),
]


def _infer_task_modality(task: str) -> str | None:
    low = task.lower()
    for mod, words in _TASK_MODALITY_HINTS:
        if any(w in low for w in words):
            return mod
    return None


def recommend_models(
    db: sqlite3.Connection,
    task: str | None = None,
    modality: str | None = None,
    production_only: bool = True,
    limit: int = 10,
) -> list[dict]:
    """Recommend models, preferring live-verified ones for production use.

    When ``production_only`` is True, only ``live_inference_verified`` models are
    returned (these actually responded over HTTP). Set it False to also surface
    downloadable/specialized official models, clearly tagged.

    If the tiered audit has not been run yet (partial build), tier-based matches
    are impossible, so this degrades to free-endpoint models with an explicit
    note rather than returning an empty list that looks like "no models exist".
    """
    populated = _audit_populated(db)

    # A natural-language task phrase rarely appears verbatim in descriptions;
    # convert it into a modality filter when the caller didn't pass one, and
    # drop the literal text query in that case so keyword mismatch doesn't
    # hide every result.
    if task and not modality:
        inferred = _infer_task_modality(task)
        if inferred:
            modality = inferred
            task = None

    def _fallback(reason_note: str) -> list[dict]:
        fb = search_models(db, query=task, modality=modality, free_only=True, limit=limit)
        for m in fb:
            m["note"] = reason_note
        return fb

    if production_only:
        matches = search_models(
            db, query=task, modality=modality, tier="live_inference_verified", limit=limit
        )
        if matches:
            for m in matches:
                m["note"] = "Live-verified: safe to call over the hosted endpoint."
            return matches
        if not populated:
            return _fallback(
                "Tiered audit not run yet; free-endpoint fallback. Run `make catalog` "
                "for live-verified production recommendations."
            )
        return []  # audit populated but none verified (legitimately empty)

    # production_only=False: prefer verified, then downloadable official.
    if populated:
        verified = search_models(db, query=task, modality=modality,
                                 tier="live_inference_verified", limit=limit)
        others = search_models(db, query=task, modality=modality,
                               tier="official_contract_downloadable", limit=limit)
        for m in verified:
            m["note"] = "Live-verified: safe to call over the hosted endpoint."
        for m in others:
            m["note"] = "Official but self-hosted/downloadable; not callable on the hosted endpoint as-is."
    else:
        return _fallback(
            "Tiered audit not run yet; free-endpoint fallback. Run `make catalog` for tiered recommendations."
        )
    merged: list[dict] = []
    seen = set()
    for m in [*verified, *others]:
        if m["catalog_id"] in seen:
            continue
        seen.add(m["catalog_id"])
        merged.append(m)
    return merged[: max(1, min(limit, 100))]


# --------------------------------------------------------------------------- #
# Multi-provider catalog (providers.py populates provider_models).
# --------------------------------------------------------------------------- #

# NVIDIA NIM hosted endpoints are 100% free to call with an NVIDIA API key, so
# FREE_ONLY never filters the NIM catalog — only paid-capable providers.
PROVIDER_IDS = ("openrouter", "nous", "opencode", "blackbox", "vercel")


def _free_only_env() -> bool:
    from env_config import free_only
    return free_only()


def provider_stats(db: sqlite3.Connection) -> dict:
    """Per-provider model/free counts + last fetch info."""
    out: dict[str, Any] = {"providers": {}, "free_only": _free_only_env()}
    if not _table_exists(db, "provider_models"):
        out["note"] = "Provider catalog not fetched yet. Run `python providers.py` or `make providers`."
        return out
    for r in db.execute(
        "select provider, count(*), sum(free) from provider_models group by 1 order by 1"
    ):
        out["providers"][r[0]] = {"models": r[1], "free": r[2] or 0}
    if _table_exists(db, "provider_fetch_runs"):
        for r in db.execute(
            "select provider, max(fetched_at), status from provider_fetch_runs group by provider"
        ):
            if r[0] in out["providers"]:
                out["providers"][r[0]]["fetched_at"] = r[1]
                out["providers"][r[0]]["last_status"] = r[2]
    return out


def _shape_provider_row(r: sqlite3.Row) -> dict:
    keys = r.keys()
    return {
        "provider": r["provider"],
        "model_id": r["model_id"],
        "publisher": r["publisher"] if "publisher" in keys else None,
        "name": r["name"],
        "description": (r["description"] or "")[:280] or None,
        "context_length": r["context_length"],
        "modalities": _loads(r["modalities_json"], []) if "modalities_json" in keys else [],
        "input_modalities": _loads(r["input_modalities_json"], []),
        "output_modalities": _loads(r["output_modalities_json"], []),
        "price_input_per_1m": r["price_input_per_1m"],
        "price_output_per_1m": r["price_output_per_1m"],
        "free": bool(r["free"]),
        "listing_status": r["listing_status"] if "listing_status" in keys else "official_listed",
        "endpoint": r["endpoint"],
        "auth_env": r["auth_env"],
        "docs_url": r["docs_url"],
    }


def search_provider_models(
    db: sqlite3.Connection,
    query: str | None = None,
    provider: str | None = None,
    free_flag: bool | None = None,
    modality: str | None = None,
    publisher: str | None = None,
    limit: int = 50,
) -> list[dict]:
    """Search the multi-provider catalog (NIM-pattern filters).

    ``modality`` uses the same taxonomy as the NIM catalog (text/chat,
    image/vision, embedding, ...). ``publisher`` matches the extracted
    namespace (e.g. 'meta', 'google'). ``free_flag=None`` defers to the
    FREE_ONLY environment setting; FREE_ONLY=yes is a hard server-side floor.
    """
    if not _table_exists(db, "provider_models"):
        return []
    cols = {c[1] for c in db.execute("pragma table_info(provider_models)")}
    clauses: list[str] = []
    params: list[Any] = []
    if provider:
        clauses.append("provider=?")
        params.append(provider.lower())
    if query:
        clauses.append("(model_id like ? escape '\\' or name like ? escape '\\' "
                       "or description like ? escape '\\')")
        q = f"%{_escape_like(query)}%"
        params += [q, q, q]
    if modality and "modalities_json" in cols:
        clauses.append("lower(modalities_json) like ? escape '\\'")
        params.append(f'%"{modality.lower()}"%')
    if publisher and "publisher" in cols:
        clauses.append("lower(publisher)=?")
        params.append(publisher.lower())
    enforce_free = _free_only_env() or bool(free_flag)
    if enforce_free:
        clauses.append("free=1")
    where = " and ".join(clauses) if clauses else "1=1"
    rows = db.execute(
        f"select * from provider_models where {where} order by provider, model_id limit ?",
        [*params, max(1, min(int(limit), 2000))],
    )
    return [_shape_provider_row(r) for r in rows]


def get_provider_model(db: sqlite3.Connection, provider: str, model_id: str) -> dict | None:
    """Full detail (including raw provider payload) for one provider model.

    Under FREE_ONLY, paid models are hidden here too so no transport can leak
    them by direct lookup.
    """
    if not _table_exists(db, "provider_models"):
        return None
    row = db.execute(
        "select * from provider_models where provider=? and model_id=?",
        (provider.lower(), model_id),
    ).fetchone()
    if not row:
        return None
    if _free_only_env() and not row["free"]:
        return None
    detail = _shape_provider_row(row)
    detail["description"] = row["description"]
    detail["source_url"] = row["source_url"]
    detail["fetched_at"] = row["fetched_at"]
    detail["raw"] = _loads(row["raw_json"], {})
    return detail


def list_providers(db: sqlite3.Connection) -> list[dict]:
    """All supported providers with endpoint/auth info and current counts."""
    stats = provider_stats(db).get("providers", {})
    free_mode = _free_only_env()
    out = []
    meta = {
        "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", "https://openrouter.ai/docs"),
        "nous": ("Nous Portal", "https://inference-api.nousresearch.com/v1", "NOUS_API_KEY", "https://portal.nousresearch.com"),
        "opencode": ("opencode Zen", "https://opencode.ai/zen/v1", "OPENCODE_API_KEY", "https://opencode.ai/docs/zen"),
        "blackbox": ("Blackbox AI", "https://api.blackbox.ai/v1", "BLACKBOX_API_KEY", "https://docs.blackbox.ai"),
        "vercel": ("Vercel AI Gateway", "https://ai-gateway.vercel.sh/v1", "AI_GATEWAY_API_KEY", "https://vercel.com/docs/ai-gateway"),
    }
    for pid in PROVIDER_IDS:
        name, endpoint, auth_env, docs = meta[pid]
        entry = {
            "provider": pid, "name": name, "endpoint": endpoint,
            "auth_env": auth_env, "docs_url": docs,
            "models": stats.get(pid, {}).get("models", 0),
            "free_models": stats.get(pid, {}).get("free", 0),
        }
        if free_mode:
            entry["visible_models"] = entry["free_models"]
        out.append(entry)
    # NVIDIA NIM is a first-class provider too (its own richer pipeline).
    nim_total = 0
    if _table_exists(db, "models"):
        nim_total = db.execute("select count(*) from models").fetchone()[0]
    out.insert(0, {
        "provider": "nvidia-nim", "name": "NVIDIA NIM (build.nvidia.com)",
        "endpoint": "https://integrate.api.nvidia.com/v1", "auth_env": "NVIDIA_API_KEY",
        "docs_url": "https://build.nvidia.com/models",
        "models": nim_total, "free_models": nim_total,
        "note": "Hosted NIM endpoints are 100% free to call with an NVIDIA API key; FREE_ONLY never hides them.",
    })
    return out
