"""Shared pytest configuration: repo root on sys.path + a deterministic
fixture catalog DB so query-layer and MCP tests need no network/API key.
"""
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Load .env exactly once, up-front, so tests that monkeypatch FREE_ONLY are
# not later overridden by a lazy first import of env_config.
import env_config  # noqa: E402,F401


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "network: tests that require live network access to build.nvidia.com"
    )


SCHEMA = """
CREATE TABLE models(catalog_id TEXT PRIMARY KEY,served_model_id TEXT,publisher TEXT,name TEXT,
  title TEXT,description TEXT,build_url TEXT,nim_types_json TEXT,labels_json TEXT,
  attributes_json TEXT,modalities_json TEXT,free_endpoint INTEGER,downloadable INTEGER,
  partner_endpoint INTEGER,hosted_inventory INTEGER,served_id_source TEXT,live_status TEXT,
  last_verified_at TEXT,raw_resource_json TEXT);
CREATE TABLE operations(id TEXT PRIMARY KEY,catalog_id TEXT,method TEXT,path TEXT,
  endpoint_url TEXT,transport TEXT,summary TEXT,source TEXT,request_json TEXT,content_types_json TEXT);
CREATE TABLE examples(id INTEGER PRIMARY KEY,operation_id TEXT,language TEXT,runnable INTEGER,code TEXT);
CREATE TABLE model_audit(catalog_id TEXT PRIMARY KEY,audited_at TEXT,audit_complete INTEGER,
  verification_tier TEXT,working_eligible INTEGER,runtime_scope TEXT,curl_status TEXT,
  node_status TEXT,api_reference_url TEXT,latest_live_status TEXT,failure_reason TEXT,evidence_json TEXT);
CREATE TABLE audit_runs(id INTEGER PRIMARY KEY,started_at TEXT,finished_at TEXT,index_total INTEGER,
  active_total INTEGER,page_errors INTEGER,key_used INTEGER,status TEXT);
"""

FIXTURES = [
    # (catalog_id, served_id, publisher, name, title, desc, modalities, nims, free, downloadable, tier, working)
    ("meta/llama-3.1-8b-instruct", "meta/llama-3.1-8b-instruct", "meta", "llama-3.1-8b-instruct",
     "Llama 3.1 8B Model by Meta", "A small instruct LLM.", '["text/chat"]', '["Free Endpoint"]', 1, 0,
     "live_inference_verified", 1),
    ("nvidia/nv-embed-v1", "nvidia/nv-embed-v1", "nvidia", "nv-embed-v1",
     "NV-Embed Model by NVIDIA", "Retrieval embedding model.", '["embedding"]', '["Free Endpoint"]', 1, 1,
     "live_inference_verified", 1),
    ("nvidia/nemotron-4-340b", "nvidia/nemotron-4-340b", "nvidia", "nemotron-4-340b",
     "Nemotron 4 Model by NVIDIA", "Large downloadable model.", '["text/chat"]', '["Download Available"]', 0, 1,
     "official_contract_downloadable", 0),
    ("z-ai/glm-5.2", "z-ai/glm-5.2", "z-ai", "glm-5.2", "GLM 5.2 Model by Z-AI",
     "Chat model.", '["text/chat"]', '["Free Endpoint"]', 1, 0,
     "live_test_failed", 0),
]


def build_fixture_db(dbp: str) -> str:
    """Create the small, deterministic fixture catalog DB at *dbp*."""
    db = sqlite3.connect(dbp)
    db.executescript(SCHEMA)
    for (cid, sid, pub, name, title, desc, mods, nims, free, dl, tier, working) in FIXTURES:
        db.execute(
            "insert into models values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, sid, pub, name, title, desc, f"https://build.nvidia.com/{cid}", nims, "{}", "{}",
             mods, free, dl, 0, 0, "build-example", "official_free_endpoint_unverified",
             None, "{}"),
        )
        db.execute(
            "insert into model_audit values(?,?,?,?,?,?,?,?,?,?,?,?)",
            (cid, "2026-01-01T00:00:00+00:00", 1, tier, working, "hosted_free" if free else "self_hosted",
             "runnable", "runnable", None, "verified_working" if working else "official_listed", None, "{}"),
        )
    # one operation + curl/node examples for the chat model
    oid = "op1"
    db.execute("insert into operations values(?,?,?,?,?,?,?,?,?,?)",
               (oid, "meta/llama-3.1-8b-instruct", "POST", "/chat/completions",
                "https://integrate.api.nvidia.com/v1/chat/completions", "http-json", "Chat",
                "build-openapi", '{"model":"meta/llama-3.1-8b-instruct"}', '["application/json"]'))
    db.execute("insert into examples(operation_id,language,runnable,code) values(?,?,?,?)",
               (oid, "curl", 1, "curl -X POST ..."))
    db.execute("insert into examples(operation_id,language,runnable,code) values(?,?,?,?)",
               (oid, "node", 1, "const r = await fetch(...)"))
    db.execute("insert into examples(operation_id,language,runnable,code) values(?,?,?,?)",
               (oid, "python", 1, "import requests\npayload = {'model': 'meta/llama-3.1-8b-instruct'}\n"))
    db.execute("insert into audit_runs(started_at,finished_at,index_total,active_total,page_errors,key_used,status) "
               "values(?,?,?,?,?,?,?)", ("2026-01-01T00:00:00+00:00", "2026-01-01T00:01:00+00:00", 4, 4, 0, 1, "ok"))
    db.commit()
    db.close()
    return str(dbp)


@pytest.fixture
def catalog_db_path(tmp_path):
    """Build a small, deterministic catalog DB and return its filesystem path."""
    return build_fixture_db(str(tmp_path / "catalog.sqlite3"))

