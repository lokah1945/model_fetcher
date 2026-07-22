"""Unit tests for ingest_gateway.py pure helpers (endpoint family mapping)."""
import ingest_gateway as G


def test_family_chat():
    fam, path = G.family("meta/llama-3.1-8b-instruct")
    assert (fam, path) == ("chat", "/chat/completions")


def test_family_embedding():
    fam, path = G.family("baai/bge-m3")
    assert (fam, path) == ("embeddings", "/embeddings")


def test_family_reranking():
    fam, path = G.family("nvidia/rerank-qa-mistral-4b")
    assert (fam, path) == ("ranking", "/ranking")


def test_payload_chat_is_minimal():
    body = G.payload("meta/llama-3.1-8b-instruct", "chat")
    assert body["model"] == "meta/llama-3.1-8b-instruct"
    assert body["messages"][0]["content"] == "Reply OK"


def test_payload_embedding_shape():
    body = G.payload("baai/bge-m3", "embeddings")
    assert body["input"] == ["test"] and body.get("input_type") == "query"


def test_payload_ranking_shape():
    body = G.payload("nvidia/rerankq", "ranking")
    assert "query" in body and isinstance(body["passages"], list) and len(body["passages"]) == 2


def test_norm_matches_audit_catalog():
    # Gateway reconciliation must use the same normalization as the catalog.
    assert G.norm("Upstage/Solar-10_7b") == "upstage/solar-10-7b"
