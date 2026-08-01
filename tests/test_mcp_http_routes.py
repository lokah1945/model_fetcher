"""Tests for the MCP server's HTTP extras: /dashboard, /health, /ready, /
served on the same port (9100) as the /mcp protocol endpoint.

Uses the Starlette app returned by FastMCP.streamable_http_app() directly
(no real socket needed) via starlette's TestClient. The FastMCP session
manager can only run once per process, so a single module-scoped client is
shared and the DB path is switched per test (it is re-read on every request).
"""
import pytest
from starlette.testclient import TestClient

import mcp_server as M
from tests.conftest import build_fixture_db


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    dbp = build_fixture_db(str(tmp_path_factory.mktemp("mcphttp") / "catalog.sqlite3"))
    M._DB_PATH = dbp
    app = M.http_app()  # wrapped ASGI app (same one main() serves)
    with TestClient(app) as c:
        c.dbpath = dbp
        yield c


def test_health_route(client):
    M._DB_PATH = client.dbpath
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and "version" in body


def test_ready_route_ok(client):
    M._DB_PATH = client.dbpath
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["ready"] is True
    assert r.json()["nim_models"] >= 1


def test_ready_route_503_when_db_missing(client, tmp_path):
    M._DB_PATH = str(tmp_path / "absent.sqlite3")
    try:
        r = client.get("/ready")
        assert r.status_code == 503
        assert r.json()["ready"] is False
    finally:
        M._DB_PATH = client.dbpath


def test_dashboard_route(client):
    M._DB_PATH = client.dbpath
    r = client.get("/dashboard")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "AI Model Catalog Dashboard" in r.text


def test_root_redirects_to_dashboard(client):
    M._DB_PATH = client.dbpath
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/dashboard"


def test_mcp_protocol_endpoint_mounted(client):
    # /mcp must exist and speak the streamable-http protocol, proving protocol
    # and dashboard share one port. A bare GET yields 405/406/400, or 421 when
    # FastMCP's DNS-rebinding protection rejects the TestClient Host header —
    # any of these proves the endpoint is mounted (404 would mean missing).
    r = client.get("/mcp", follow_redirects=False)
    assert r.status_code in (307, 400, 405, 406, 421)
    assert r.status_code != 404


def test_security_headers_on_all_http_routes(client):
    """Every MCP HTTP response (dashboard, probes, protocol endpoint) carries
    the same security headers as the JSON API."""
    for path in ("/dashboard", "/health", "/ready", "/mcp"):
        r = client.get(path, follow_redirects=False)
        assert r.headers.get("x-content-type-options") == "nosniff"
        assert r.headers.get("x-frame-options") == "DENY"
        assert "content-security-policy" in r.headers
        assert r.headers.get("cache-control") == "no-store"
