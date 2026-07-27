"""Tests for the MCP server: verify tools/resources/prompt are wired and
return correct data over the FastMCP protocol layer (no stdio subprocess).
"""
import asyncio
import json

import mcp_server as M


def _run(coro):
    return asyncio.run(coro)


async def _call(name, args=None):
    res = await M.mcp.call_tool(name, args or {})
    return json.loads(res[0][0].text)


def test_registry_completeness(catalog_db_path):
    M._DB_PATH = catalog_db_path
    tools = _run(M.mcp.list_tools())
    resources = _run(M.mcp.list_resources())
    templates = _run(M.mcp.list_resource_templates())
    prompts = _run(M.mcp.list_prompts())
    assert {t.name for t in tools} == {
        "search_models", "get_model", "get_usage_example", "get_endpoints",
        "recommend_models", "get_stats", "list_tiers", "list_publishers",
        "list_providers", "search_provider_models", "get_provider_model",
    }
    assert {str(r.uri) for r in resources} == {
        "nim://stats", "nim://models", "nim://tiers", "providers://catalog",
    }
    assert {t.uriTemplate for t in templates} == {
        "nim://models/{publisher}/{slug}",
        "nim://models/{publisher}/{slug}/{language}",
        "providers://{provider}/models",
    }
    assert {p.name for p in prompts} == {"use_nim_model"}


def test_tool_get_stats(catalog_db_path):
    M._DB_PATH = catalog_db_path
    s = _run(_call("get_stats"))
    assert s["active"] == 4 and s["working"] == 2


def test_tool_search_and_get_model(catalog_db_path):
    M._DB_PATH = catalog_db_path
    res = _run(_call("search_models", {"query": "llama"}))
    assert res["count"] == 1
    m = _run(_call("get_model", {"catalog_id": "meta/llama-3.1-8b-instruct"}))
    assert m["served_model_id"] == "meta/llama-3.1-8b-instruct"
    assert m["operations"][0]["endpoint"].endswith("/chat/completions")


def test_tool_get_usage_example_and_missing(catalog_db_path):
    M._DB_PATH = catalog_db_path
    ex = _run(_call("get_usage_example", {"catalog_id": "meta/llama-3.1-8b-instruct", "language": "curl"}))
    assert ex["runnable"] is True and "curl" in ex["code"]
    py = _run(_call("get_usage_example", {"catalog_id": "meta/llama-3.1-8b-instruct", "language": "python"}))
    assert py["language"] == "python" and "requests" in py["code"]
    miss = _run(_call("get_usage_example", {"catalog_id": "z-ai/glm-5.2", "language": "python"}))
    assert "error" in miss
    nf = _run(_call("get_model", {"catalog_id": "no/such"}))
    assert "error" in nf


def test_tool_recommend_production_only(catalog_db_path):
    M._DB_PATH = catalog_db_path
    rec = _run(_call("recommend_models", {"production_only": True}))
    ids = {m["catalog_id"] for m in rec["recommendations"]}
    assert ids == {"meta/llama-3.1-8b-instruct", "nvidia/nv-embed-v1"}


def test_resource_template_handles_slash_in_id(catalog_db_path):
    """catalog ids contain a slash; the {publisher}/{slug} template must split it."""
    M._DB_PATH = catalog_db_path

    async def go():
        res = await M.mcp.read_resource("nim://models/meta/llama-3.1-8b-instruct")
        return json.loads(res[0].content)
    m = _run(go())
    assert m["catalog_id"] == "meta/llama-3.1-8b-instruct"


def test_prompt_renders(catalog_db_path):
    M._DB_PATH = catalog_db_path

    async def go():
        pr = await M.mcp.get_prompt("use_nim_model",
                                    {"catalog_id": "meta/llama-3.1-8b-instruct", "task": "summarize"})
        return pr.messages[0].content.text
    text = _run(go())
    assert "meta/llama-3.1-8b-instruct" in text and "summarize" in text


def test_tool_list_publishers(catalog_db_path):
    M._DB_PATH = catalog_db_path
    out = _run(_call("list_publishers", {}))
    assert {p["publisher"] for p in out["publishers"]} >= {"meta", "nvidia"}


def test_tool_search_models_publisher_filter(catalog_db_path):
    M._DB_PATH = catalog_db_path
    out = _run(_call("search_models", {"publisher": "meta"}))
    assert out["count"] >= 1
    assert all(m["publisher"] == "meta" for m in out["models"])


def test_tool_list_providers_without_provider_table(catalog_db_path, monkeypatch):
    monkeypatch.delenv("FREE_ONLY", raising=False)
    M._DB_PATH = catalog_db_path
    out = _run(_call("list_providers", {}))
    ids = [p["provider"] for p in out["providers"]]
    assert ids[0] == "nvidia-nim"
    assert out["free_only"] is False


def test_tool_search_provider_models_empty_without_fetch(catalog_db_path):
    M._DB_PATH = catalog_db_path
    out = _run(_call("search_provider_models", {}))
    assert out["count"] == 0 and out["models"] == []


def test_tool_get_provider_model_not_found(catalog_db_path):
    M._DB_PATH = catalog_db_path
    out = _run(_call("get_provider_model", {"provider": "openrouter", "model_id": "no/such"}))
    assert "error" in out
