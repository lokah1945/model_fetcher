"""Tests for the enterprise features of catalog_service.py:
readiness probe, metrics, version, bearer auth, rate limiting,
security headers, and structured shutdown-safe behavior.
"""
import json
import threading
import urllib.error
import urllib.request

import pytest

import catalog_service as S
from version import __version__


@pytest.fixture(autouse=True)
def _quiet_logs(monkeypatch):
    monkeypatch.setenv("CATALOG_LOG", "off")


def _serve(dbpath, token=None, rpm=0):
    class H(S.Handler):
        pass
    H.dbpath = dbpath
    H.api_token = token
    H.limiter = S.RateLimiter(rpm)
    httpd = S.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def _get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, dict(r.headers), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode()


# ---- readiness ---------------------------------------------------------------

def test_ready_ok(catalog_db_path):
    httpd, base = _serve(catalog_db_path)
    try:
        status, _, body = _get(base + "/ready")
        assert status == 200
        assert json.loads(body)["ready"] is True
    finally:
        httpd.shutdown()


def test_ready_503_when_db_missing(tmp_path):
    httpd, base = _serve(str(tmp_path / "absent.sqlite3"))
    try:
        status, _, body = _get(base + "/ready")
        assert status == 503
        assert json.loads(body)["ready"] is False
    finally:
        httpd.shutdown()


# ---- metrics / version ---------------------------------------------------------

def test_metrics_prometheus_format(catalog_db_path):
    httpd, base = _serve(catalog_db_path)
    try:
        _get(base + "/stats")  # generate one request first
        status, headers, body = _get(base + "/metrics")
        assert status == 200
        assert headers["Content-Type"].startswith("text/plain")
        assert "catalog_http_requests_total" in body
        assert "catalog_http_request_duration_seconds_bucket" in body
        assert f'version="{__version__}"' in body
        assert "catalog_nim_models" in body
    finally:
        httpd.shutdown()


def test_version_route(catalog_db_path):
    httpd, base = _serve(catalog_db_path)
    try:
        status, _, body = _get(base + "/version")
        data = json.loads(body)
        assert status == 200
        assert data["version"] == __version__
        assert data["uptime_seconds"] >= 0
    finally:
        httpd.shutdown()


# ---- auth ---------------------------------------------------------------------

def test_bearer_auth_enforced(catalog_db_path):
    httpd, base = _serve(catalog_db_path, token="s3cret")
    try:
        status, _, _ = _get(base + "/stats")
        assert status == 401
        status, _, _ = _get(base + "/stats", {"Authorization": "Bearer wrong"})
        assert status == 401
        status, _, _ = _get(base + "/stats", {"Authorization": "Bearer s3cret"})
        assert status == 200
        # probes stay open for orchestrators
        status, _, _ = _get(base + "/health")
        assert status == 200
        status, _, _ = _get(base + "/ready")
        assert status == 200
    finally:
        httpd.shutdown()


# ---- rate limiting --------------------------------------------------------------

def test_rate_limit_429_with_retry_after(catalog_db_path):
    httpd, base = _serve(catalog_db_path, rpm=3)
    try:
        for _ in range(3):
            status, _, _ = _get(base + "/stats")
            assert status == 200
        status, headers, body = _get(base + "/stats")
        assert status == 429
        assert int(headers["Retry-After"]) >= 1
        assert json.loads(body)["error"] == "rate limit exceeded"
    finally:
        httpd.shutdown()


def test_rate_limiter_disabled_at_zero():
    limiter = S.RateLimiter(0)
    assert all(limiter.allow("c")[0] for _ in range(1000))


def test_rate_limiter_window_recovers(monkeypatch):
    limiter = S.RateLimiter(2)
    now = [1000.0]
    monkeypatch.setattr(S.time, "monotonic", lambda: now[0])
    assert limiter.allow("a")[0] and limiter.allow("a")[0]
    ok, retry = limiter.allow("a")
    assert not ok and retry >= 1
    now[0] += 61  # window expires
    assert limiter.allow("a")[0]


# ---- security headers ------------------------------------------------------------

def test_security_headers_present(catalog_db_path):
    httpd, base = _serve(catalog_db_path)
    try:
        _, headers, _ = _get(base + "/stats")
        assert headers["X-Content-Type-Options"] == "nosniff"
        assert headers["X-Frame-Options"] == "DENY"
        assert "Content-Security-Policy" in headers
        assert headers["Server"].startswith("ai-model-catalog/")
    finally:
        httpd.shutdown()
