#!/usr/bin/env python3
"""NVIDIA NIM + multi-provider model catalog — MCP (Model Context Protocol) server.

The MCP server is the primary interface of this project. It exposes:

1. The audited NVIDIA NIM catalog (tools/resources/prompt over the SQLite DB
   built by audit_catalog.py -> finalize_audit.py), and
2. A multi-provider model catalog covering OpenRouter, Nous Portal, opencode
   Zen, Blackbox AI, and Vercel AI Gateway, fetched from each provider's
   official source by providers.py.

FREE_ONLY mode (.env or environment, FREE_ONLY=yes): all provider listings are
filtered server-side to free models only — paid models cannot be listed or
looked up through any tool/resource. NVIDIA NIM is exempt because its hosted
catalog is 100% free to call with an NVIDIA API key.

The server is a thin, read-only adapter over the shared query layer
(catalog_queries.py), which reads the SQLite catalog built by the pipeline.
The pipeline, not this server, owns freshness; rebuild on a schedule
(CI/cron/`make catalog` + `make providers`).

Transports:
  stdio            local IDE integration (default; client spawns the server)
  streamable-http  shared/remote deployment on port 9100 (default):
                     http://host:9100/mcp        MCP protocol endpoint
                     http://host:9100/dashboard  HTML dashboard (also /)
                     http://host:9100/health     liveness probe
                     http://host:9100/ready      readiness probe

Run:
  python mcp_server.py                          # stdio (for Claude Desktop / Code)
  python mcp_server.py --transport http          # Streamable HTTP + dashboard on :9100

Inspect interactively:
  mcp dev mcp_server.py
"""
from __future__ import annotations

import argparse
import os
import json
from typing import Annotated

from mcp.server.fastmcp import FastMCP

import catalog_queries as Q
import env_config  # noqa: F401  (loads .env / .env.local so MCP_PORT/HOST/FREE_ONLY apply)
import provider_management as MGT  # Provider key management (OpenRouter MANAGEMENT_KEY, etc.)
from version import __version__

# Resolved from --database at startup; every call reopens read-only so a
# rebuilt catalog is picked up without restarting the server.
_DB_PATH: str = Q.DEFAULT_DB

# True while serving Streamable HTTP. Provider-key management tools are only
# intended for a local operator (stdio / protected JSON API); they are never
# exposed over the network-facing MCP HTTP transport (see SECURITY.md).
_HTTP_TRANSPORT: bool = False

# Tools that manage provider API keys (create/delete/rotate/list). Excluded
# from the registry when the server runs with --transport http, and guarded
# at call time as defense in depth.
_MANAGEMENT_TOOL_NAMES = (
    "openrouter_list_keys",
    "openrouter_create_key",
    "openrouter_get_key",
    "openrouter_delete_key",
    "openrouter_key_usage",
    "openrouter_rotate_key",
    "get_provider_keys_status",
)

# Mirrors catalog_service._SECURITY_HEADERS so the MCP HTTP routes (/mcp,
# /dashboard, /health, /ready) send the same hardening as the JSON API.
_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
        "img-src data:; base-uri 'none'; form-action 'none'"
    ),
}

mcp = FastMCP(
    "nim-model-catalog",
    instructions=(
        f"AI Model Catalog v{__version__}: audited NVIDIA NIM catalog plus "
        "multi-provider model listings (OpenRouter, Nous Portal, opencode Zen, "
        "Blackbox AI, Vercel AI Gateway) fetched from official sources. "
        "Use search_models/get_model for NVIDIA NIM (always 100% free to call "
        "with an NVIDIA API key); use list_providers/search_provider_models/"
        "get_provider_model for the other providers. When the server runs with "
        "FREE_ONLY=yes, provider results only contain free models."
    ),
)
# Report the application version (2.3.0) in the MCP handshake instead of the
# SDK default, so clients can fingerprint the deployment correctly.
mcp._mcp_server.version = __version__


def _db():
    """Open the catalog read-only, with a friendly error if it is missing."""
    return Q.open_db(_DB_PATH)


def _management_blocked() -> str:
    return json.dumps({
        "error": "Provider key management is not exposed over the MCP HTTP "
                 "transport. Use the stdio transport, or the HTTP JSON API "
                 "with CATALOG_API_TOKEN set.",
    })


def hide_management_tools() -> int:
    """Unregister provider-key management tools from the MCP registry.

    Called when the server starts with ``--transport http`` so the network
    transport never advertises key-administration capabilities. Returns the
    number of tools removed.
    """
    removed = 0
    for name in _MANAGEMENT_TOOL_NAMES:
        try:
            mcp.remove_tool(name)
            removed += 1
        except Exception:  # noqa: BLE001 - already removed or unknown to this SDK
            pass
    return removed


def http_app():
    """The Starlette app for the Streamable HTTP transport, wrapped so every
    response (dashboard, probes, and the /mcp protocol endpoint) carries the
    same security headers as the JSON API."""
    from starlette.applications import Starlette  # noqa: F401 (ensures availability)

    app = mcp.streamable_http_app()

    class _SecurityHeadersASGI:
        def __init__(self, inner):
            self.inner = inner

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                await self.inner(scope, receive, send)
                return

            async def send_wrapper(message):
                if message["type"] == "http.response.start":
                    headers = list(message.get("headers", []))
                    headers += [
                        (k.lower().encode("ascii"), v.encode("ascii"))
                        for k, v in _SECURITY_HEADERS.items()
                    ]
                    message = dict(message, headers=headers)
                await send(message)

            await self.inner(scope, receive, send_wrapper)

    return _SecurityHeadersASGI(app)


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
    s["server_version"] = __version__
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
# Multi-provider tools — OpenRouter, Nous Portal, opencode Zen, Blackbox AI,
# Vercel AI Gateway (populated by providers.py from each official source).
# When FREE_ONLY=yes (env or .env), paid models are filtered server-side and
# cannot be surfaced by any tool. NVIDIA NIM is exempt: its hosted catalog is
# 100% free to call, so it is always fully visible.
# --------------------------------------------------------------------------- #


@mcp.tool(
    name="list_providers",
    description=(
        "List every supported AI provider (nvidia-nim, openrouter, nous, "
        "opencode, blackbox, vercel) with its API endpoint, auth environment "
        "variable, docs URL, and current model/free-model counts."
    ),
)
def list_providers() -> str:
    db = _db()
    try:
        provs = Q.list_providers(db)
    finally:
        db.close()
    return json.dumps({"free_only": Q._free_only_env(), "providers": provs},
                      ensure_ascii=False, indent=2)


@mcp.tool(
    name="search_provider_models",
    description=(
        "Search models across OpenRouter, Nous Portal, opencode Zen, Blackbox "
        "AI, and Vercel AI Gateway. Each result includes pricing per 1M "
        "tokens, a `free` flag, the provider endpoint, and the auth env var. "
        "When the server runs with FREE_ONLY=yes only free models are "
        "returned. For NVIDIA NIM models use search_models instead."
    ),
)
def search_provider_models(
    query: Annotated[str, "Free-text over model id, name, description. Empty = all."] = "",
    provider: Annotated[str, "Filter: openrouter, nous, opencode, blackbox, or vercel. Empty = all."] = "",
    modality: Annotated[str, "NIM-taxonomy modality filter: text/chat, image/vision, embedding, reranking, audio/speech, video, ocr/document, safety/moderation. Empty = any."] = "",
    publisher: Annotated[str, "Filter by extracted publisher namespace, e.g. 'meta', 'google', 'openai'. Empty = any."] = "",
    free_only: Annotated[bool, "If true, only free models (always true when server FREE_ONLY=yes)."] = False,
    limit: Annotated[int, "Maximum results (1-2000)."] = 50,
) -> str:
    db = _db()
    try:
        results = Q.search_provider_models(
            db, query=(query or None), provider=(provider or None),
            modality=(modality or None), publisher=(publisher or None),
            free_flag=(True if free_only else None), limit=limit,
        )
    finally:
        db.close()
    return json.dumps({
        "count": len(results),
        "free_only_enforced": Q._free_only_env(),
        "models": results,
    }, ensure_ascii=False, indent=2)


@mcp.tool(
    name="get_provider_model",
    description=(
        "Full detail for one provider model (pricing, modalities, context "
        "window, endpoint, auth, raw provider payload). Providers: "
        "openrouter, nous, opencode, blackbox, vercel. Hidden when the model "
        "is paid and the server runs with FREE_ONLY=yes."
    ),
)
def get_provider_model(
    provider: Annotated[str, "Provider id, e.g. 'openrouter'."],
    model_id: Annotated[str, "Model id as listed by that provider, e.g. 'meta-llama/llama-3.3-70b-instruct:free'."],
) -> str:
    db = _db()
    try:
        model = Q.get_provider_model(db, provider, model_id)
    finally:
        db.close()
    if model is None:
        hint = " (note: server runs FREE_ONLY=yes; paid models are hidden)" if Q._free_only_env() else ""
        return json.dumps({"error": f"Model '{model_id}' not found for provider '{provider}'{hint}. "
                                    "Use search_provider_models to list ids."})
    return json.dumps(model, ensure_ascii=False, indent=2)


# --------------------------------------------------------------------------- #
# Management tools — provider API key lifecycle (OpenRouter MANAGEMENT_KEY).
# Requires OPENROUTER_MANAGEMENT_KEY in .env.local and
# OPENROUTER_MANAGEMENT_ENABLED=yes in .env.
# These tools CANNOT call models — they are exclusively for key administration.
# --------------------------------------------------------------------------- #


@mcp.tool(
    name="openrouter_list_keys",
    description=(
        "List OpenRouter API keys (100 most recent). Requires "
        "OPENROUTER_MANAGEMENT_KEY configured. Returns hash, name, "
        "disabled status, limit, usage, and limit reset info for each key. "
        "Management keys cannot call models — they are for admin only."
    ),
)
async def openrouter_list_keys(
    offset: Annotated[int, "Pagination offset. Default 0."] = 0,
) -> str:
    if _HTTP_TRANSPORT:
        return _management_blocked()
    if not MGT.is_management_enabled("openrouter"):
        return json.dumps({"error": "OpenRouter management not enabled. "
                                     "Set OPENROUTER_MANAGEMENT_ENABLED=yes and "
                                     "configure OPENROUTER_MANAGEMENT_KEY in .env.local"})
    result = MGT.openrouter_list_keys(offset=offset)
    return json.dumps(result.data if result.success else {"error": result.error},
                      ensure_ascii=False, indent=2, default=str)


@mcp.tool(
    name="openrouter_create_key",
    description=(
        "Create a new OpenRouter API key with a name and optional credit "
        "limit. The plaintext key is returned only once — store it securely. "
        "Requires MANAGEMENT_KEY."
    ),
)
async def openrouter_create_key(
    name: Annotated[str, "Human-readable name for the key, e.g. 'Production Key'."],
    limit: Annotated[float | None, "Optional credit limit in USD. Key auto-disables when reached."] = None,
) -> str:
    if _HTTP_TRANSPORT:
        return _management_blocked()
    if not MGT.is_management_enabled("openrouter"):
        return json.dumps({"error": "OpenRouter management not enabled."})
    result = MGT.openrouter_create_key(name=name, limit=limit)
    if result.success:
        data = result.data
        data["warning"] = "⚠️ The plaintext key is returned only once. Store it securely."
        return json.dumps(data, ensure_ascii=False, indent=2, default=str)
    return json.dumps({"error": result.error}, ensure_ascii=False, indent=2)


@mcp.tool(
    name="openrouter_get_key",
    description=(
        "Get details for a specific OpenRouter API key by its hash. "
        "Returns name, disabled status, limits, usage statistics. "
        "Requires MANAGEMENT_KEY."
    ),
)
async def openrouter_get_key(
    key_hash: Annotated[str, "The hash of the key to inspect."],
) -> str:
    if _HTTP_TRANSPORT:
        return _management_blocked()
    if not MGT.is_management_enabled("openrouter"):
        return json.dumps({"error": "OpenRouter management not enabled."})
    result = MGT.openrouter_get_key(key_hash=key_hash)
    return json.dumps(result.data if result.success else {"error": result.error},
                      ensure_ascii=False, indent=2, default=str)


@mcp.tool(
    name="openrouter_delete_key",
    description=(
        "Permanently delete an OpenRouter API key by its hash. "
        "⚠️ This is irreversible — the key will immediately stop working. "
        "Requires MANAGEMENT_KEY."
    ),
)
async def openrouter_delete_key(
    key_hash: Annotated[str, "The hash of the key to permanently delete."],
) -> str:
    if _HTTP_TRANSPORT:
        return _management_blocked()
    if not MGT.is_management_enabled("openrouter"):
        return json.dumps({"error": "OpenRouter management not enabled."})
    result = MGT.openrouter_delete_key(key_hash=key_hash)
    return json.dumps({"success": result.success, "data": result.data} if result.success
                      else {"error": result.error},
                      ensure_ascii=False, indent=2, default=str)


@mcp.tool(
    name="openrouter_key_usage",
    description=(
        "Get aggregated usage statistics for all OpenRouter API keys: "
        "total keys, active/disabled count, total usage, total limit, "
        "and keys within 10% of their limit (near limit). "
        "Requires MANAGEMENT_KEY."
    ),
)
async def openrouter_key_usage() -> str:
    if _HTTP_TRANSPORT:
        return _management_blocked()
    if not MGT.is_management_enabled("openrouter"):
        return json.dumps({"error": "OpenRouter management not enabled."})
    result = MGT.openrouter_key_usage()
    return json.dumps(result.data if result.success else {"error": result.error},
                      ensure_ascii=False, indent=2, default=str)


@mcp.tool(
    name="openrouter_rotate_key",
    description=(
        "Zero-downtime key rotation: creates a new key while keeping the old "
        "one valid. After rotation: 1) deploy the new key to applications, "
        "2) verify it works, 3) delete the old key with openrouter_delete_key. "
        "Both keys remain valid during the transition. Requires MANAGEMENT_KEY."
    ),
)
async def openrouter_rotate_key(
    old_key_hash: Annotated[str, "Hash of the key to rotate away from."],
    new_name: Annotated[str | None, "Optional name for the new key. Defaults to old key's name."] = None,
    new_limit: Annotated[float | None, "Optional credit limit for the new key."] = None,
) -> str:
    if _HTTP_TRANSPORT:
        return _management_blocked()
    if not MGT.is_management_enabled("openrouter"):
        return json.dumps({"error": "OpenRouter management not enabled."})
    result = MGT.openrouter_rotate_key(
        old_key_hash=old_key_hash,
        new_name=new_name,
        new_limit=new_limit,
    )
    return json.dumps(result.data if result.success else {"error": result.error},
                      ensure_ascii=False, indent=2, default=str)


@mcp.tool(
    name="get_provider_keys_status",
    description=(
        "Check which provider API keys are configured from the environment "
        "and whether management features are enabled. Returns inference key "
        "count and management key status per provider."
    ),
)
async def get_provider_keys_status(
    provider: Annotated[str | None, "Optional provider filter. Empty = all providers."] = None,
) -> str:
    if _HTTP_TRANSPORT:
        return _management_blocked()
    status = MGT.get_provider_keys_status(provider=provider or None)
    return json.dumps(status, ensure_ascii=False, indent=2, default=str)


# --------------------------------------------------------------------------- #
# Management resources
# --------------------------------------------------------------------------- #


@mcp.resource("model-fetcher://providers")
def providers_status_resource() -> str:
    """Provider key configuration status (which keys are configured, management status)."""
    return json.dumps(MGT.get_provider_keys_status(), ensure_ascii=False, indent=2, default=str)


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


@mcp.resource("providers://catalog")
def providers_resource() -> str:
    """All supported providers with endpoints, auth env vars, and counts."""
    db = _db()
    try:
        return json.dumps(Q.list_providers(db), ensure_ascii=False, indent=2)
    finally:
        db.close()


@mcp.resource("providers://{provider}/models")
def provider_models_resource(provider: str) -> str:
    """Model list for one provider (respects FREE_ONLY)."""
    db = _db()
    try:
        models = Q.search_provider_models(db, provider=provider, limit=2000)
    finally:
        db.close()
    return json.dumps({"provider": provider, "count": len(models), "models": models},
                      ensure_ascii=False, indent=2)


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


# --------------------------------------------------------------------------- #
# HTTP extras — when running with --transport http, the same port (9100) also
# serves the dashboard and health probes alongside the /mcp protocol endpoint.
# --------------------------------------------------------------------------- #


@mcp.custom_route("/dashboard", methods=["GET"])
async def dashboard_route(request):
    """Self-contained HTML dashboard rendered live from the catalog DB."""
    from starlette.responses import HTMLResponse, JSONResponse

    import dashboard as D
    try:
        db = _db()
    except FileNotFoundError as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    try:
        page = D.render_html(D.build_data(db))
    finally:
        db.close()
    return HTMLResponse(page)


@mcp.custom_route("/", methods=["GET"])
async def root_route(request):
    """Root redirects to the dashboard."""
    from starlette.responses import RedirectResponse
    return RedirectResponse(url="/dashboard", status_code=307)


@mcp.custom_route("/health", methods=["GET"])
async def health_route(request):
    """Liveness probe (process is up)."""
    from starlette.responses import JSONResponse
    return JSONResponse({"ok": True, "version": __version__})


@mcp.custom_route("/ready", methods=["GET"])
async def ready_route(request):
    """Readiness probe (DB present AND populated)."""
    from starlette.responses import JSONResponse
    try:
        db = _db()
    except FileNotFoundError as exc:
        return JSONResponse({"ready": False, "reason": str(exc)}, status_code=503)
    try:
        active = Q.stats(db).get("active", 0)
    finally:
        db.close()
    if active <= 0:
        return JSONResponse({"ready": False, "reason": "catalog empty; run the pipeline"},
                            status_code=503)
    return JSONResponse({"ready": True, "nim_models": active})


def main() -> None:
    global _DB_PATH
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database", default=os.environ.get("CATALOG_DB", Q.DEFAULT_DB),
                   help="Path to the catalog SQLite DB.")
    p.add_argument("--transport", choices=["stdio", "http"], default="stdio",
                   help="Transport: stdio (local IDE) or http (Streamable HTTP + dashboard).")
    p.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"),
                   help="Host for HTTP transport.")
    p.add_argument("--port", type=int, default=int(os.environ.get("MCP_PORT", "9100")),
                   help="Port for HTTP transport (default 9100; serves /mcp, /dashboard, /health, /ready).")
    args = p.parse_args()
    _DB_PATH = args.database
    # Validate early so a missing DB is a clear startup error, not a per-call surprise.
    db = Q.open_db(_DB_PATH)
    db.close()
    if args.transport == "http":
        global _HTTP_TRANSPORT
        _HTTP_TRANSPORT = True
        hidden = hide_management_tools()
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        print(f"MCP Streamable HTTP on http://{args.host}:{args.port}/mcp | "
              f"dashboard: http://{args.host}:{args.port}/dashboard | "
              f"management tools hidden: {hidden}", flush=True)
        import uvicorn
        uvicorn.run(http_app(), host=args.host, port=args.port, log_level="info")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
