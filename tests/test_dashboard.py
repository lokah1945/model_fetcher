"""Tests for dashboard.py — data collection and HTML rendering.

Uses the NIM fixture DB from conftest plus a provider_models table injected
by providers.SCHEMA, so it exercises the same joined view the real dashboard
serves. No network needed.
"""
import sqlite3

import pytest

import dashboard as D
import providers as P


@pytest.fixture
def full_db(catalog_db_path):
    """NIM fixture DB + a small provider catalog."""
    db = sqlite3.connect(catalog_db_path)
    db.executescript(P.SCHEMA)
    recs = [
        P._record("openrouter", "meta-llama/llama-3.3-70b-instruct:free",
                  name="Llama 3.3 70B (free)", context_length=131072,
                  price_input_per_1m=0.0, price_output_per_1m=0.0, free=True),
        P._record("openrouter", "anthropic/claude-opus-5", name="Claude Opus 5",
                  context_length=1000000, price_input_per_1m=8.0,
                  price_output_per_1m=40.0, free=False),
        P._record("vercel", "zai/glm-4.6v-flash", name="GLM Flash",
                  context_length=128000, price_input_per_1m=0.0,
                  price_output_per_1m=0.0, free=True),
    ]
    P.store(db, "openrouter", recs[:2], "https://openrouter.ai/api/v1/models")
    P.store(db, "vercel", recs[2:], "https://ai-gateway.vercel.sh/v1/models")
    db.close()
    return catalog_db_path


def _data(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    try:
        return D.build_data(db)
    finally:
        db.close()


def test_build_data_nim_sections(full_db):
    d = _data(full_db)
    assert d["nim"]["active"] == 4
    assert d["nim"]["operations"] == 1
    assert {t["name"] for t in d["nim"]["tiers"]} >= {"live_inference_verified"}
    assert d["nim"]["working"] == 2
    assert d["nim"]["last_run"]["active_total"] == 4
    assert len(d["nim_models"]) == 4


def test_build_data_provider_sections(full_db):
    d = _data(full_db)
    provs = {p["id"]: p for p in d["providers"]["list"]}
    assert provs["openrouter"]["models"] == 2
    assert provs["openrouter"]["free"] == 1
    assert d["providers"]["total"] == 3
    assert d["providers"]["total_free"] == 2
    # free explorer only lists free models
    assert {m["model_id"] for m in d["free_models"]} == {
        "meta-llama/llama-3.3-70b-instruct:free", "zai/glm-4.6v-flash"}


def test_build_data_quality_checks(full_db):
    d = _data(full_db)
    q = d["quality"]
    assert q["total"] > 0
    by = {c["name"]: c for c in q["checks"]}
    assert by["SQLite integrity"]["ok"]
    assert by["No free-flagged provider model has a price"]["ok"]
    assert by["Every provider model has an endpoint"]["ok"]
    # The fixture DB intentionally has 3 models without operations/examples;
    # the dashboard must detect that (the real pipeline yields full coverage).
    assert by["Every NIM model has ≥1 operation"]["ok"] is False
    assert "3" in by["Every NIM model has ≥1 operation"]["detail"]


def test_quality_flags_free_model_with_price(full_db):
    db = sqlite3.connect(full_db)
    db.execute("update provider_models set price_input_per_1m=5 where free=1")
    db.commit()
    db.row_factory = sqlite3.Row
    d = D.build_data(db)
    db.close()
    bad = [c for c in d["quality"]["checks"]
           if c["name"] == "No free-flagged provider model has a price"]
    assert bad and bad[0]["ok"] is False
    assert d["quality"]["passed"] < d["quality"]["total"]


def test_render_html_contains_key_sections(full_db):
    d = _data(full_db)
    page = D.render_html(d)
    for token in ("AI Model Catalog Dashboard", "NIM verification tiers",
                  "Provider fetch health", "Free provider models",
                  "NVIDIA NIM model explorer", "Data quality",
                  "meta/llama-3.1-8b-instruct", "zai/glm-4.6v-flash"):
        assert token in page, token
    # paid model appears nowhere in the free explorer table
    free_section = page.split("Free provider models", 1)[1].split("NVIDIA NIM model explorer")[0]
    assert "claude-opus-5" not in free_section


def test_render_html_escapes_malicious_names(full_db):
    db = sqlite3.connect(full_db)
    db.executescript(P.SCHEMA)
    evil = P._record("vercel", "evil/<script>alert(1)</script>",
                     name="<img onerror=x>", free=True,
                     price_input_per_1m=0.0, price_output_per_1m=0.0)
    P.store(db, "vercel", [evil], "https://ai-gateway.vercel.sh/v1/models")
    db.row_factory = sqlite3.Row
    page = D.render_html(D.build_data(db))
    db.close()
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page


def test_generate_writes_file(full_db, tmp_path):
    out = tmp_path / "dash.html"
    page = D.generate(full_db, str(out))
    assert out.exists() and out.read_text() == page


def test_dashboard_http_route(full_db):
    import threading
    import urllib.request
    import catalog_service as S

    class H(S.Handler):
        dbpath = full_db

    httpd = S.ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{httpd.server_address[1]}/dashboard", timeout=10) as r:
            body = r.read().decode()
            assert r.status == 200
            assert r.headers["Content-Type"].startswith("text/html")
            assert "AI Model Catalog Dashboard" in body
    finally:
        httpd.shutdown()
