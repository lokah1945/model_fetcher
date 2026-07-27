#!/usr/bin/env python3
"""NVIDIA NIM Model Fetcher — MCP (Model Context Protocol) server.

Exposes the NIM model catalog as Model Context Protocol tools, resources, and a
prompt so that MCP clients (Claude Desktop, Claude Code, Cursor, IDEs) can
discover models, read their served IDs / endpoints, and get runnable cURL and
Node.js examples on demand.

The server is a thin, read-only adapter over the shared query layer
(catalog_queries.py), which reads the SQLite catalog built by the audit
pipeline (audit_catalog.py build → finalize_audit.py). The pipeline, not this
server, owns freshness; rebuild the DB on a schedule (CI/cron/`make catalog`).

Transports:
  stdio            local IDE integration (default; client spawns the server)
  streamable-http  shared/remote deployment (use --transport http --port 8788)

Run:
  python mcp_server.py                          # stdio (for Claude Desktop / Code)
  python mcp_server.py --transport http --port 8788   # Streamable HTTP

Inspect interactively:
  mcp dev mcp_server.py
"""
from __future__ import annotations

import argparse
import json
from typing import Annotated

from mcp.server.fastmcp import FastMCP

import catalog_queries as Q

# Resolved from --database at startup; every call reopens read-only so a
# rebuilt catalog is picked up without restarting the server.
_DB_PATH: str = Q.DEFAULT_DB

mcp = FastMCP("nim-model-catalog")


def _db():
    """Open the catalog read-only, with a friendly error if it is missing."""
    return Q.open_db(_DB_PATH)


# --------------------------------------------------------------------------- #
# Tools — the model invokes these to search and inspect the catalog.
# --------------------------------------------------------------------------- #


@mcp.tool(
    name="search_models",
    description=(
        "Search the NVIDIA NIM model catalog. Returns compact summaries "
        "(catalog_id, served_model_id, modalities, availability, verification "
        "tier, live status). Use filters to narrow down. Pass an empty query "
        "with no filters to list models. Verification tier values: "
        "live_inference_verified, official_contract_downloadable, "
        "official_contract_specialized_transport, official_contract_unverified, "
        "live_test_failed."
    ),
)
def search_models(
    query: Annotated[str, "Free-text search over catalog id, title, and description. Empty = no text filter."] = "",
    modality: Annotated[str, "Filter by modality, e.g. text/chat, image/vision, embedding, audio/speech, reranking, biology."] = "",
    tier: Annotated[str, "Filter by verification tier (see description). Empty = any tier."] = "",
    working_only: Annotated[bool, "If true, only models eligible for production (working_eligible)."] = False,
    free_only: Annotated[bool, "If true, only models with a free hosted endpoint."] = False,
    publisher: Annotated[str, "Filter by publisher, e.g. 'meta', 'nvidia', 'mistralai'. Empty = any."] = "",
    limit: Annotated[int, "Maximum number of results (1-500)."] = 50,
) -> str:
    db = _db()
    try:
        results = Q.search_models(
            db,
            query=(query or None),
            modality=(modality or None),
            tier=(tier or None),
            working_only=working_only,
            free_only=free_only,
            publisher=(publisher or None),
            limit=limit,
        )
    finally:
        db.close()
    return json.dumps({"count": len(results), "models": results}, ensure_ascii=False, indent=2)


@mcp.tool(
    name="list_publishers",
    description="List every publisher in the catalog with its model count. Useful before filtering search_models by publisher.",
)
def list_publishers() -> str:
    db = _db()
    try:
        pubs = Q.list_publishers(db)
    finally:
        db.close()
    return json.dumps({"publishers": pubs}, ensure_ascii=False, indent=2)


@mcp.tool(
    name="get_model",
    description=(
        "Get full details for one model by catalog_id (publisher/slug), "
        "including served_model_id, all operations/endpoints, transport, auth, "
        "and runnable cURL/Node.js examples. Use search_models first to find "
        "the catalog_id."
    ),
)
def get_model(
    catalog_id: Annotated[str, "Model catalog id, e.g. 'meta/llama-3.1-8b-instruct'."],
) -> str:
    db = _db()
    try:
        model = Q.get_model(db, catalog_id)
    finally:
        db.close()
    if model is None:
        return json.dumps({"error": f"Model '{catalog_id}' not found. Use search_models to list ids."})
    return json.dumps(model, ensure_ascii=False, indent=2)


@mcp.tool(
    name="get_usage_example",
    description=(
        "Return a ready-to-run code example for a model. Languages: 'curl' "
        "(shell), 'node' (Node.js), and 'python' (requests) are stored for "
        "every model. The response includes the endpoint, transport, and "
        "whether the example is directly runnable."
    ),
)
def get_usage_example(
    catalog_id: Annotated[str, "Model catalog id, e.g. 'nvidia/nv-embed-v1'."],
    language: Annotated[str, "Language: curl, node, or python."] = "curl",
) -> str:
    db = _db()
    try:
        ex = Q.get_usage_example(db, catalog_id, language)
    finally:
        db.close()
    if isinstance(ex, dict) and ex.get("error"):
        return json.dumps(ex)
    if ex is None:
        return json.dumps({
            "error": f"No '{language}' example stored for '{catalog_id}'. "
                     "Available languages: curl, node, python.",
        })
    return json.dumps(ex, ensure_ascii=False, indent=2)


@mcp.tool(
    name="get_endpoints",
    description=(
        "List every endpoint/operation for a model with its URL, host, HTTP "
        "method, transport (http-json/grpc/documentation-only), auth "
        "requirement, and whether it is directly runnable. Useful for "
        "production routing decisions."
    ),
)
def get_endpoints(
    catalog_id: Annotated[str, "Model catalog id."],
) -> str:
    db = _db()
    try:
        eps = Q.get_endpoints(db, catalog_id)
    finally:
        db.close()
    if eps is None:
        return json.dumps({"error": f"Model '{catalog_id}' not found."})
    return json.dumps({"catalog_id": catalog_id, "endpoints": eps}, ensure_ascii=False, indent=2)


@mcp.tool(
    name="recommend_models",
    description=(
        "Recommend NVIDIA NIM models for a task. By default returns only "
        "live-verified models (actually responded over HTTP) — safe for "
        "production. Set production_only=false to also include official "
        "downloadable/specialized models, clearly tagged. Prefer this over "
        "guessing model ids."
    ),
)
def recommend_models(
    task: Annotated[str, "Describe the task, e.g. 'chat', 'embed documents', 'image understanding', 'rerank'."] = "",
    modality: Annotated[str, "Optional modality filter."] = "",
    production_only: Annotated[bool, "If true (default), only live-verified models."] = True,
    limit: Annotated[int, "Maximum recommendations."] = 10,
) -> str:
    db = _db()
    try:
        recs = Q.recommend_models(
            db, task=(task or None), modality=(modality or None),
            production_only=production_only, limit=limit,
        )
    finally:
        db.close()
    if not recs and production_only:
        return json.dumps({
            "note": "No live-verified models match. Retry with production_only=false to "
                    "see official downloadable/specialized models.",
            "recommendations": [],
        })
    return json.dumps({"recommendations": recs}, ensure_ascii=False, indent=2)


@mcp.tool(
    name="get_stats",
    description="Catalog overview: active model count, live-verified (working) count, per-tier breakdown, and the last build timestamp.",
)
def get_stats() -> str:
    db = _db()
    try:
        s = Q.stats(db)
    finally:
        db.close()
    return json.dumps(s, ensure_ascii=False, indent=2)


@mcp.tool(
    name="list_tiers",
    description="List all verification tiers with member counts and human-readable descriptions of what each tier guarantees.",
)
def list_tiers() -> str:
    db = _db()
    try:
        t = Q.list_tiers(db)
    finally:
        db.close()
    return json.dumps(t, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- #
# Resources — URI-addressable data the client can read directly.
# --------------------------------------------------------------------------- #


@mcp.resource("nim://stats")
def stats_resource() -> str:
    """Catalog statistics and per-tier counts."""
    db = _db()
    try:
        return json.dumps(Q.stats(db), ensure_ascii=False, indent=2)
    finally:
        db.close()


@mcp.resource("nim://models")
def all_models_resource() -> str:
    """All active models (compact summaries)."""
    db = _db()
    try:
        return json.dumps(Q.search_models(db, limit=500), ensure_ascii=False, indent=2)
    finally:
        db.close()


@mcp.resource("nim://tiers")
def tiers_resource() -> str:
    """Verification tiers with counts and descriptions."""
    db = _db()
    try:
        return json.dumps(Q.list_tiers(db), ensure_ascii=False, indent=2)
    finally:
        db.close()


@mcp.resource("nim://models/{publisher}/{slug}")
def model_resource(publisher: str, slug: str) -> str:
    """Full detail for one model, including operations and examples.

    The catalog id is publisher/slug (e.g. nim://models/meta/llama-3.1-8b-instruct);
    the slug never contains a slash, so both segments are captured cleanly.
    """
    catalog_id = f"{publisher}/{slug}"
    db = _db()
    try:
        model = Q.get_model(db, catalog_id)
    finally:
        db.close()
    if model is None:
        return json.dumps({"error": f"Model '{catalog_id}' not found."})
    return json.dumps(model, ensure_ascii=False, indent=2)


@mcp.resource("nim://models/{publisher}/{slug}/{language}")
def example_resource(publisher: str, slug: str, language: str) -> str:
    """A runnable code example for a model (curl or node)."""
    catalog_id = f"{publisher}/{slug}"
    db = _db()
    try:
        ex = Q.get_usage_example(db, catalog_id, language)
    finally:
        db.close()
    if ex is None:
        return json.dumps({"error": f"No '{language}' example for '{catalog_id}'."})
    return json.dumps(ex, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- #
# Prompt — reusable instruction template.
# --------------------------------------------------------------------------- #


@mcp.prompt(
    name="use_nim_model",
    description="Generate a ready-to-run integration for an NVIDIA NIM model for a given task.",
)
def use_nim_model(
    catalog_id: Annotated[str, "The model catalog id, e.g. 'meta/llama-3.1-8b-instruct'."],
    task: Annotated[str, "What the caller wants to do, e.g. 'summarize a document'."],
) -> str:
    return (
        f"Help me call the NVIDIA NIM model `{catalog_id}` to: {task}.\n\n"
        "Steps:\n"
        "1. Call get_model to confirm its served_model_id, endpoint, transport, and "
        "verification tier. If the tier is not live_inference_verified, warn me and "
        "call recommend_models to suggest a live-verified alternative.\n"
        "2. Call get_usage_example for that model with language=curl and language=node.\n"
        "3. Give me a minimal, runnable snippet (cURL and the appropriate SDK) using "
        "$NVIDIA_API_KEY, plus the exact served_model_id and endpoint. Note any "
        "transport caveats (e.g. gRPC/self-hosted).\n"
    )


def main() -> None:
    global _DB_PATH
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database", default=Q.DEFAULT_DB, help="Path to the catalog SQLite DB.")
    p.add_argument("--transport", choices=["stdio", "http"], default="stdio",
                   help="Transport: stdio (local IDE) or http (Streamable HTTP).")
    p.add_argument("--host", default="127.0.0.1", help="Host for HTTP transport.")
    p.add_argument("--port", type=int, default=8788, help="Port for HTTP transport.")
    args = p.parse_args()
    _DB_PATH = args.database
    # Validate early so a missing DB is a clear startup error, not a per-call surprise.
    db = Q.open_db(_DB_PATH)
    db.close()
    if args.transport == "http":
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
