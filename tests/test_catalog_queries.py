"""Unit tests for the shared query layer (catalog_queries.py) over a fixture DB."""
import catalog_queries as Q


def test_open_db_missing_raises():
    import pytest
    with pytest.raises(FileNotFoundError):
        Q.open_db("/no/such/path.sqlite3")


def test_stats(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        s = Q.stats(db)
    finally:
        db.close()
    assert s["active"] == 4
    assert s["working"] == 2  # llama + nv-embed
    assert s["tiers"]["live_inference_verified"] == 2
    assert s["generated_from"]["active_total"] == 4


def test_search_by_query(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        res = Q.search_models(db, query="llama")
    finally:
        db.close()
    assert len(res) == 1 and res[0]["catalog_id"] == "meta/llama-3.1-8b-instruct"


def test_search_by_modality(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        res = Q.search_models(db, modality="embedding")
    finally:
        db.close()
    assert [m["catalog_id"] for m in res] == ["nvidia/nv-embed-v1"]


def test_search_tier_filter(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        verified = Q.search_models(db, tier="live_inference_verified")
        failed = Q.search_models(db, tier="live_test_failed")
    finally:
        db.close()
    assert len(verified) == 2
    assert [m["catalog_id"] for m in failed] == ["z-ai/glm-5.2"]


def test_search_free_only(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        res = Q.search_models(db, free_only=True)
    finally:
        db.close()
    ids = {m["catalog_id"] for m in res}
    assert "nvidia/nemotron-4-340b" not in ids  # downloadable only, not free
    assert "meta/llama-3.1-8b-instruct" in ids


def test_get_model_full(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        m = Q.get_model(db, "meta/llama-3.1-8b-instruct")
        missing = Q.get_model(db, "no/such")
    finally:
        db.close()
    assert m["served_model_id"] == "meta/llama-3.1-8b-instruct"
    assert m["verification_tier"] == "live_inference_verified"
    assert len(m["operations"]) == 1
    assert m["operations"][0]["examples"][0]["language"] == "curl"
    assert m["operations"][0]["auth"].startswith("Authorization: Bearer")
    assert missing is None


def test_get_usage_example(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        curl = Q.get_usage_example(db, "meta/llama-3.1-8b-instruct", "curl")
        node = Q.get_usage_example(db, "meta/llama-3.1-8b-instruct", "node")
        bash = Q.get_usage_example(db, "meta/llama-3.1-8b-instruct", "bash")  # alias
        py = Q.get_usage_example(db, "meta/llama-3.1-8b-instruct", "python")
        none = Q.get_usage_example(db, "z-ai/glm-5.2", "curl")  # no operations
        bad = Q.get_usage_example(db, "x/y", "ruby")
    finally:
        db.close()
    assert curl["code"].startswith("curl") and curl["runnable"] is True
    assert node["language"] == "node"
    assert bash["language"] == "curl"  # bash aliased to curl
    assert py["language"] == "python" and py["runnable"] is True
    assert none is None
    assert bad["error"].startswith("Unsupported")


def test_get_endpoints(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        eps = Q.get_endpoints(db, "meta/llama-3.1-8b-instruct")
        missing = Q.get_endpoints(db, "no/such")
    finally:
        db.close()
    assert missing is None
    assert eps and eps[0]["host"] == "integrate.api.nvidia.com"
    assert eps[0]["transport"] == "http-json"


def test_list_tiers(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        t = Q.list_tiers(db)
    finally:
        db.close()
    assert "live_inference_verified" in t["tiers"]
    assert t["tiers"]["live_inference_verified"]["count"] == 2
    assert "description" in t["tiers"]["live_inference_verified"]


def test_recommend_models_production_only(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        prod = Q.recommend_models(db, production_only=True)
        broad = Q.recommend_models(db, production_only=False, limit=10)
    finally:
        db.close()
    # production_only -> only the 2 live-verified
    assert {m["catalog_id"] for m in prod} == {"meta/llama-3.1-8b-instruct", "nvidia/nv-embed-v1"}
    assert all("Live-verified" in m["note"] for m in prod)
    # broad includes downloadable, tagged as self-hosted
    dl = [m for m in broad if m["catalog_id"] == "nvidia/nemotron-4-340b"]
    assert dl and "self-hosted" in dl[0]["note"]


def test_shape_summary_parses_json(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        res = Q.search_models(db, query="embed")
    finally:
        db.close()
    m = res[0]
    assert isinstance(m["modalities"], list) and m["modalities"] == ["embedding"]
    assert isinstance(m["availability"], list)


# --- partial build: models exist but model_audit is absent -----------------

_PARTIAL_SCHEMA = """
CREATE TABLE models(catalog_id TEXT PRIMARY KEY,served_model_id TEXT,publisher TEXT,name TEXT,
  title TEXT,description TEXT,build_url TEXT,nim_types_json TEXT,labels_json TEXT,
  attributes_json TEXT,modalities_json TEXT,free_endpoint INTEGER,downloadable INTEGER,
  partner_endpoint INTEGER,hosted_inventory INTEGER,served_id_source TEXT,live_status TEXT,
  last_verified_at TEXT,raw_resource_json TEXT);
CREATE TABLE operations(id TEXT PRIMARY KEY,catalog_id TEXT,method TEXT,path TEXT,
  endpoint_url TEXT,transport TEXT,summary TEXT,source TEXT,request_json TEXT,content_types_json TEXT);
CREATE TABLE examples(id INTEGER PRIMARY KEY,operation_id TEXT,language TEXT,runnable INTEGER,code TEXT);
"""


def _build_partial_db(tmp_path):
    import sqlite3
    dbp = tmp_path / "partial.sqlite3"
    db = sqlite3.connect(dbp)
    db.executescript(_PARTIAL_SCHEMA)
    db.execute("insert into models values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               ("meta/llama-3.1-8b-instruct", "meta/llama-3.1-8b-instruct", "meta",
                "llama-3.1-8b-instruct", "Llama 3.1 8B Model by Meta", "chat", "url",
                '["Free Endpoint"]', "{}", "{}", '["text/chat"]', 1, 0, 0, 0, "x",
                "official_free_endpoint_unverified", None, "{}"))
    db.execute("insert into operations values(?,?,?,?,?,?,?,?,?,?)",
               ("op1", "meta/llama-3.1-8b-instruct", "POST", "/chat/completions",
                "https://integrate.api.nvidia.com/v1/chat/completions", "http-json",
                "Chat", "build", "{}", '["application/json"]'))
    db.execute("insert into examples(operation_id,language,runnable,code) values(?,?,?,?)",
               ("op1", "curl", 1, "curl ..."))
    db.commit()
    db.close()
    return str(dbp)


def test_partial_build_stats_warns(tmp_path):
    p = _build_partial_db(tmp_path)
    db = Q.open_db(p)
    try:
        s = Q.stats(db)
    finally:
        db.close()
    assert s["active"] == 1 and s["audit_populated"] is False
    assert "warning" in s and "finalize" in s["warning"].lower()


def test_partial_build_list_tiers_notes(tmp_path):
    p = _build_partial_db(tmp_path)
    db = Q.open_db(p)
    try:
        t = Q.list_tiers(db)
    finally:
        db.close()
    assert t["audit_populated"] is False and t["tiers"] == {}
    assert "note" in t


def test_partial_build_recommend_falls_back(tmp_path):
    p = _build_partial_db(tmp_path)
    db = Q.open_db(p)
    try:
        rec = Q.recommend_models(db, production_only=True)
    finally:
        db.close()
    # Must NOT be empty: it falls back to the free-endpoint model with a note.
    assert len(rec) == 1 and rec[0]["catalog_id"] == "meta/llama-3.1-8b-instruct"
    assert "fallback" in rec[0]["note"].lower()


def test_search_models_publisher_filter(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        meta = Q.search_models(db, publisher="meta")
        upper = Q.search_models(db, publisher="META")  # case-insensitive
        none = Q.search_models(db, publisher="unknown-pub")
    finally:
        db.close()
    assert [m["publisher"] for m in meta] == ["meta"]
    assert len(upper) == len(meta)
    assert none == []


def test_list_publishers(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        pubs = Q.list_publishers(db)
    finally:
        db.close()
    by = {p["publisher"]: p["models"] for p in pubs}
    assert by["nvidia"] == 2 and by["meta"] == 1
    # ordered by count desc
    assert pubs[0]["publisher"] == "nvidia"


def test_recommend_models_infers_modality_from_task(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        # "embed documents for RAG" appears in no description; the embedding
        # modality must be inferred so nvidia/nv-embed-v1 is recommended.
        recs = Q.recommend_models(db, task="embed documents for RAG")
    finally:
        db.close()
    assert any(r["catalog_id"] == "nvidia/nv-embed-v1" for r in recs)


def test_recommend_models_explicit_modality_wins(catalog_db_path):
    db = Q.open_db(catalog_db_path)
    try:
        recs = Q.recommend_models(db, task="embed documents", modality="text/chat")
    finally:
        db.close()
    # explicit modality is respected; task stays a text query so nothing
    # containing "embed documents" matches the chat models.
    assert all("embedding" not in r["modalities"] for r in recs)

def test_search_like_escapes_wildcards(catalog_db_path):
    """% _ and backslash in a user query must be literal, not wildcards.

    Regression for the ESCAPE clause: without `escape '\'` the backslash
    escaping in _escape_like() is a no-op in SQLite, so 'a%b' matched 'a\b'
    and 'a_b' matched nothing.
    """
    import sqlite3

    db = sqlite3.connect(catalog_db_path)
    cols = ("catalog_id", "served_model_id", "publisher", "name", "title",
            "description", "build_url", "nim_types_json", "labels_json",
            "attributes_json", "modalities_json", "free_endpoint",
            "downloadable", "partner_endpoint", "hosted_inventory",
            "served_id_source", "live_status", "last_verified_at",
            "raw_resource_json")
    for cid in ("a%b", "a_b", "a\\b"):
        db.execute(
            f"insert or replace into models({','.join(cols)}) "
            "values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, cid, "probe", cid, cid, cid, f"https://build.nvidia.com/{cid}",
             '["Free Endpoint"]', "{}", "{}", '["text/chat"]', 1, 0, 0, 0,
             "probe", "official_free_endpoint_unverified", None, "{}"),
        )
    db.commit()
    db.close()

    db = Q.open_db(catalog_db_path)
    try:
        # literal percent: only 'a%b' matches, not 'a\b' or anything else
        assert [m["catalog_id"] for m in Q.search_models(db, query="a%b")] == ["a%b"]
        # literal underscore: only 'a_b' matches
        assert [m["catalog_id"] for m in Q.search_models(db, query="a_b")] == ["a_b"]
        # literal backslash: only 'a\b' matches
        assert [m["catalog_id"] for m in Q.search_models(db, query="a\\b")] == ["a\\b"]
        # plain substring still works
        assert "a%b" in {m["catalog_id"] for m in Q.search_models(db, query="a%")}
    finally:
        db.close()
