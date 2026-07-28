"""Tests for providers.py — normalization/free detection per provider, and for
the provider queries in catalog_queries.py including FREE_ONLY enforcement.

All network calls are faked with recorded shapes from each official source,
so the suite needs no network or API key.
"""
import json
import sqlite3

import pytest

import providers as P
import catalog_queries as Q


class _Resp:
    def __init__(self, payload=None, text="", status=200):
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")
        self.status_code = status

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


OPENROUTER_BODY = {"data": [
    {"id": "meta-llama/llama-3.3-70b-instruct:free", "name": "Llama 3.3 70B (free)",
     "description": "Free variant.", "context_length": 131072,
     "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
     "pricing": {"prompt": "0", "completion": "0"}},
    {"id": "anthropic/claude-opus-5", "name": "Claude Opus 5",
     "description": "Paid.", "context_length": 1000000,
     "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
     "pricing": {"prompt": "0.000008", "completion": "0.00004"}},
    {"id": "vendor/zero-priced-not-suffixed", "name": "Zero", "description": "",
     "context_length": 8192, "architecture": {},
     "pricing": {"prompt": "0", "completion": "0"}},
]}

MODELSDEV_BODY = {"opencode": {
    "id": "opencode", "api": "https://opencode.ai/zen/v1", "name": "OpenCode Zen",
    "models": {
        "glm-5-free": {"id": "glm-5-free", "name": "GLM 5 (free)", "description": "Free tier.",
                       "cost": {"input": 0, "output": 0},
                       "modalities": {"input": ["text"], "output": ["text"]},
                       "limit": {"context": 128000}},
        "claude-opus-4-6": {"id": "claude-opus-4-6", "name": "Claude Opus 4.6",
                            "cost": {"input": 5, "output": 25},
                            "modalities": {"input": ["text", "image"], "output": ["text"]},
                            "limit": {"context": 1000000}},
        "no-cost-field": {"id": "no-cost-field", "name": "Mystery",
                          "modalities": {"input": ["text"], "output": ["text"]},
                          "limit": {"context": 4096}},
    },
}}

BB_HTML = (
    "<html><script>window.BB_MODELS=[[\"blackboxai/x-ai/grok-code-fast-1:free\",\"Free\",\"Free\",\"128,000\"],"
    "[\"blackboxai/minimax/minimax-free\",\"Free\",\"Free\",\"200,000\"],"
    "[\"blackboxai/anthropic/claude-sonnet-4.6\",\"$3.00\",\"$15.00\",\"1,000,000\"]];</script></html>"
)

VERCEL_BODY = {"object": "list", "data": [
    {"id": "zai/glm-4.6v-flash", "name": "GLM 4.6v Flash", "description": "Free.",
     "context_window": 128000, "modalities": {"input": ["text"], "output": ["text"]},
     "pricing": {"input": "0", "output": "0"}},
    {"id": "openai/gpt-5.2", "name": "GPT 5.2", "description": "Paid.",
     "context_window": 400000, "modalities": {"input": ["text", "image"], "output": ["text"]},
     "pricing": {"input": "0.00000125", "output": "0.00001"}},
    {"id": "poolside/laguna-s-2.1-free", "name": "Laguna Free", "description": "",
     "context_window": 32768, "modalities": {}, "pricing": {"input": "0", "output": "0"}},
]}


def _fake_get(url, **kw):
    if "openrouter.ai" in url or "nousresearch.com" in url:
        return _Resp(OPENROUTER_BODY)
    if "models.dev" in url:
        return _Resp(MODELSDEV_BODY)
    if "docs.blackbox.ai" in url:
        return _Resp(text=BB_HTML)
    if "ai-gateway.vercel.sh" in url:
        return _Resp(VERCEL_BODY)
    raise AssertionError(f"unexpected URL {url}")


@pytest.fixture
def fake_network(monkeypatch):
    monkeypatch.setattr(P, "_get", _fake_get)


@pytest.fixture
def provider_db(tmp_path, fake_network):
    dbp = tmp_path / "prov.sqlite3"
    db = sqlite3.connect(dbp)
    db.executescript(P.SCHEMA)
    for provider, fetch in (("openrouter", P.fetch_openrouter), ("nous", P.fetch_nous),
                            ("opencode", P.fetch_opencode), ("vercel", P.fetch_vercel)):
        P.store(db, provider, fetch(30), P.PROVIDERS[provider]["models_url"])
    P.store(db, "blackbox", P.fetch_blackbox(30), P.PROVIDERS["blackbox"]["models_url"])
    db.close()
    return str(dbp)


# --- fetch normalization ----------------------------------------------------

def test_openrouter_free_detection(fake_network):
    recs = {r["model_id"]: r for r in P.fetch_openrouter(30)}
    assert recs["meta-llama/llama-3.3-70b-instruct:free"]["free"] is True
    assert recs["anthropic/claude-opus-5"]["free"] is False
    # zero-priced but not ':free' suffixed still counts as free
    assert recs["vendor/zero-priced-not-suffixed"]["free"] is True


def test_openrouter_price_conversion_per_1m(fake_network):
    recs = {r["model_id"]: r for r in P.fetch_openrouter(30)}
    paid = recs["anthropic/claude-opus-5"]
    assert paid["price_input_per_1m"] == 8.0
    assert paid["price_output_per_1m"] == 40.0


def test_opencode_free_detection(fake_network):
    recs = {r["model_id"]: r for r in P.fetch_opencode(30)}
    assert recs["glm-5-free"]["free"] is True
    assert recs["claude-opus-4-6"]["free"] is False
    assert recs["no-cost-field"]["free"] is True  # absent cost = free tier
    assert recs["claude-opus-4-6"]["price_input_per_1m"] == 5.0
    assert recs["glm-5-free"]["endpoint"] == "https://opencode.ai/zen/v1"


def test_blackbox_docs_table_parsing(fake_network):
    recs = {r["model_id"]: r for r in P.fetch_blackbox(30)}
    assert recs["blackboxai/x-ai/grok-code-fast-1:free"]["free"] is True
    assert recs["blackboxai/minimax/minimax-free"]["free"] is True
    paid = recs["blackboxai/anthropic/claude-sonnet-4.6"]
    assert paid["free"] is False
    assert paid["price_input_per_1m"] == 3.0
    assert paid["context_length"] == 1000000


def test_vercel_free_detection(fake_network):
    recs = {r["model_id"]: r for r in P.fetch_vercel(30)}
    assert recs["zai/glm-4.6v-flash"]["free"] is True
    assert recs["poolside/laguna-s-2.1-free"]["free"] is True
    assert recs["openai/gpt-5.2"]["free"] is False
    assert recs["openai/gpt-5.2"]["price_input_per_1m"] == 1.25


# --- query layer + FREE_ONLY -------------------------------------------------

def test_search_provider_models_all_and_filtered(provider_db, monkeypatch):
    monkeypatch.delenv("FREE_ONLY", raising=False)
    db = Q.open_db(provider_db)
    try:
        allm = Q.search_provider_models(db, limit=2000)
        vercel_only = Q.search_provider_models(db, provider="vercel", limit=2000)
        frees = Q.search_provider_models(db, free_flag=True, limit=2000)
    finally:
        db.close()
    assert len(allm) == 3 + 3 + 3 + 3 + 3  # 5 providers x 3 fixture models
    assert {m["provider"] for m in vercel_only} == {"vercel"}
    assert all(m["free"] for m in frees)


def test_free_only_env_enforced_on_search(provider_db, monkeypatch):
    monkeypatch.setenv("FREE_ONLY", "yes")
    db = Q.open_db(provider_db)
    try:
        out = Q.search_provider_models(db, limit=2000)
        # explicit free_flag=False must NOT bypass the server-side floor
        forced = Q.search_provider_models(db, free_flag=False, limit=2000)
    finally:
        db.close()
    assert out and all(m["free"] for m in out)
    assert forced and all(m["free"] for m in forced)


def test_free_only_env_hides_paid_model_detail(provider_db, monkeypatch):
    monkeypatch.setenv("FREE_ONLY", "yes")
    db = Q.open_db(provider_db)
    try:
        hidden = Q.get_provider_model(db, "openrouter", "anthropic/claude-opus-5")
        visible = Q.get_provider_model(db, "openrouter", "meta-llama/llama-3.3-70b-instruct:free")
    finally:
        db.close()
    assert hidden is None
    assert visible is not None and visible["free"] is True


def test_paid_model_detail_visible_without_free_only(provider_db, monkeypatch):
    monkeypatch.delenv("FREE_ONLY", raising=False)
    db = Q.open_db(provider_db)
    try:
        m = Q.get_provider_model(db, "openrouter", "anthropic/claude-opus-5")
    finally:
        db.close()
    assert m is not None and m["free"] is False and m["raw"]


def test_list_providers_includes_nim_exemption(provider_db, monkeypatch):
    monkeypatch.setenv("FREE_ONLY", "yes")
    db = Q.open_db(provider_db)
    try:
        provs = Q.list_providers(db)
    finally:
        db.close()
    ids = [p["provider"] for p in provs]
    assert ids[0] == "nvidia-nim"
    assert set(ids) == {"nvidia-nim", "openrouter", "nous", "opencode", "blackbox", "vercel"}
    nim = provs[0]
    assert "FREE_ONLY never hides them" in nim["note"]


def test_provider_stats(provider_db):
    db = Q.open_db(provider_db)
    try:
        s = Q.provider_stats(db)
    finally:
        db.close()
    assert s["providers"]["openrouter"]["models"] == 3
    assert s["providers"]["openrouter"]["free"] == 2
    assert s["providers"]["openrouter"]["last_status"] == "ok"


def test_store_is_idempotent_per_provider(provider_db, fake_network):
    db = sqlite3.connect(provider_db)
    P.store(db, "openrouter", P.fetch_openrouter(30), "x")
    n = db.execute("select count(*) from provider_models where provider='openrouter'").fetchone()[0]
    db.close()
    assert n == 3  # replaced, not appended


def test_price_per_1m_negative_means_dynamic_pricing():
    # OpenRouter uses -1 per-token prices for dynamic routers (e.g.
    # openrouter/auto); those must not become absurd negative $/1M figures.
    assert P._price_per_1m(-0.000001) is None
    assert P._price_per_1m("-1") is None
    assert P._price_per_1m(0) == 0.0
    assert P._price_per_1m("0.000008") == 8.0
    assert P._price_per_1m(None) is None
    assert P._price_per_1m("garbage") is None


# --- NIM-pattern alignment (round-6 audit) -----------------------------------

def test_normalize_modalities_nim_taxonomy():
    # text chat
    assert P.normalize_modalities(["text"], ["text"]) == ["text/chat"]
    # vision
    assert "image/vision" in P.normalize_modalities(["text", "image"], ["text"])
    # embeddings by output or id
    assert P.normalize_modalities(["text"], ["embedding"]) == ["embedding"]
    assert P.normalize_modalities([], [], "baai/bge-m3") == ["embedding"]
    assert P.normalize_modalities([], [], "openai/text-embedding-3-large") == ["embedding"]
    # rerank, audio, video, document, safety
    assert "reranking" in P.normalize_modalities([], [], "cohere/rerank-3.5")
    assert "audio/speech" in P.normalize_modalities(["audio"], ["text"])
    assert "audio/speech" in P.normalize_modalities([], [], "openai/whisper-large")
    assert "video" in P.normalize_modalities(["video"], ["text"])
    assert "ocr/document" in P.normalize_modalities(["text", "file"], ["text"])
    assert "safety/moderation" in P.normalize_modalities(["text"], ["text"], "meta/llama-guard-4")
    # unknown -> placeholder like NIM
    assert P.normalize_modalities([], []) == ["other/custom"]


def test_extract_publisher_matches_nim_namespace():
    assert P.extract_publisher("openrouter", "meta-llama/llama-3.3-70b") == "meta-llama"
    assert P.extract_publisher("vercel", "openai/gpt-5.2") == "openai"
    # blackbox triple-segment ids: blackboxai/<vendor>/<model>
    assert P.extract_publisher("blackbox", "blackboxai/anthropic/claude-sonnet-4.6") == "anthropic"
    assert P.extract_publisher("blackbox", "blackboxai/blackbox-pro") == "blackboxai"
    # opencode has no namespace -> family from raw
    assert P.extract_publisher("opencode", "glm-5-free", {"family": "glm"}) == "glm"


def test_records_carry_nim_pattern_fields(fake_network):
    recs = P.fetch_openrouter(30)
    for r in recs:
        assert r["publisher"], r["model_id"]
        assert r["modalities"] and isinstance(r["modalities"], list)
        assert r["listing_status"] == "official_listed"
    by = {r["model_id"]: r for r in recs}
    assert by["meta-llama/llama-3.3-70b-instruct:free"]["publisher"] == "meta-llama"
    assert by["anthropic/claude-opus-5"]["modalities"][0] == "text/chat"
    assert "image/vision" in by["anthropic/claude-opus-5"]["modalities"]


def test_blackbox_gets_baseline_chat_modality(fake_network):
    recs = {r["model_id"]: r for r in P.fetch_blackbox(30)}
    assert recs["blackboxai/anthropic/claude-sonnet-4.6"]["modalities"] == ["text/chat"]
    assert recs["blackboxai/anthropic/claude-sonnet-4.6"]["publisher"] == "anthropic"


def test_search_provider_models_modality_and_publisher_filters(provider_db, monkeypatch):
    monkeypatch.setenv("FREE_ONLY", "no")
    db = Q.open_db(provider_db)
    try:
        chat = Q.search_provider_models(db, modality="text/chat", limit=100)
        meta = Q.search_provider_models(db, publisher="meta-llama", limit=100)
        both = Q.search_provider_models(db, modality="text/chat", publisher="meta-llama", limit=100)
    finally:
        db.close()
    assert chat and all("text/chat" in m["modalities"] for m in chat)
    assert meta and all(m["publisher"] == "meta-llama" for m in meta)
    assert all(m["publisher"] == "meta-llama" and "text/chat" in m["modalities"] for m in both)


def test_schema_migration_from_old_table(tmp_path, fake_network):
    """An old 16-column provider_models table must be upgraded transparently."""
    import sqlite3 as s3
    dbp = str(tmp_path / "old.sqlite3")
    db = s3.connect(dbp)
    db.execute("""CREATE TABLE provider_models(
        provider TEXT NOT NULL, model_id TEXT NOT NULL, name TEXT, description TEXT,
        context_length INTEGER, input_modalities_json TEXT, output_modalities_json TEXT,
        price_input_per_1m REAL, price_output_per_1m REAL, free INTEGER NOT NULL DEFAULT 0,
        endpoint TEXT, auth_env TEXT, docs_url TEXT, source_url TEXT, fetched_at TEXT,
        raw_json TEXT, PRIMARY KEY (provider, model_id))""")
    db.executescript(P.SCHEMA.replace("provider_models", "provider_models_ignore", 1))  # fetch_runs etc.
    P.store(db, "openrouter", P.fetch_openrouter(30), "u")
    cols = [c[1] for c in db.execute("pragma table_info(provider_models)")]
    assert "publisher" in cols and "modalities_json" in cols and "listing_status" in cols
    n = db.execute("select count(*) from provider_models").fetchone()[0]
    db.close()
    assert n == 3
