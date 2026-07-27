"""Tests for catalog_service.py — the read-only HTTP API.

Spins up the real ThreadingHTTPServer on an ephemeral port against the
fixture database from conftest.py, then exercises every route including
error paths (bad limit, unknown model, unknown route).
"""
import json
import threading
import urllib.parse
import urllib.request
import urllib.error

import pytest

import catalog_service as S


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    # Reuse the populated fixture DB built by conftest (function-scoped there),
    # so build one here for module scope.
    from conftest import build_fixture_db
    db_path = tmp_path_factory.mktemp("svc") / "catalog.sqlite3"
    build_fixture_db(str(db_path))

    class H(S.Handler):
        dbpath = str(db_path)

    httpd = S.ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def _get(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def test_health(server):
    status, body = _get(server + "/health")
    assert status == 200 and body["ok"] is True and "version" in body


def test_stats(server):
    status, body = _get(server + "/stats")
    assert status == 200
    assert body["active"] >= 1
    assert "tiers" in body


def test_models_list_and_filter(server):
    status, body = _get(server + "/models?limit=50")
    assert status == 200 and body["count"] >= 1
    status, body = _get(server + "/models?q=definitely-not-a-model-xyz")
    assert status == 200 and body["count"] == 0


def test_models_bad_limit_returns_400_not_crash(server):
    status, body = _get(server + "/models?limit=abc")
    assert status == 400
    assert "limit" in body["error"]


def test_models_negative_limit_clamped(server):
    status, body = _get(server + "/models?limit=-5")
    assert status == 200 and body["count"] >= 0


def test_model_detail_and_404(server):
    status, listing = _get(server + "/models?limit=1")
    cid = listing["models"][0]["catalog_id"]
    status, body = _get(server + "/model?id=" + urllib.parse.quote(cid, safe=""))
    assert status == 200 and body["catalog_id"] == cid
    status, body = _get(server + "/model?id=no/such-model")
    assert status == 404


def test_unknown_route_lists_routes(server):
    status, body = _get(server + "/nope")
    assert status == 404 and "routes" in body


def test_missing_db_returns_503(tmp_path):
    class H(S.Handler):
        dbpath = str(tmp_path / "absent.sqlite3")

    httpd = S.ThreadingHTTPServer(("127.0.0.1", 0), H)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        status, body = _get(f"http://127.0.0.1:{httpd.server_address[1]}/stats")
        assert status == 503 and "error" in body
    finally:
        httpd.shutdown()


def test_publishers_route(server):
    status, body = _get(server + "/publishers")
    assert status == 200
    assert any(p["publisher"] == "nvidia" for p in body["publishers"])


def test_models_publisher_filter(server):
    status, body = _get(server + "/models?publisher=meta")
    assert status == 200
    assert all(m["publisher"] == "meta" for m in body["models"])
