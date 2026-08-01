"""Tests for the enterprise features of catalog_service.py:
readiness probe, metrics, version, bearer auth, rate limiting,
security headers, and structured shutdown-safe behavior.
"""
import json
import re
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
        assert headers["Server"].startswith("model-fetcher/")
    finally:
        httpd.shutdown()


# ---- client identity: X-Forwarded-For must not be trusted by default ------

def test_xff_not_trusted_by_default(catalog_db_path):
    """Without TRUST_PROXY=1, a client cannot bypass the rate limiter or
    spoof its identity by rotating X-Forwarded-For."""
    httpd, base = _serve(catalog_db_path, rpm=2)
    try:
        # Rotate XFF on every request: with rpm=2 the 3rd must still be 429.
        for i in range(2):
            status, _, _ = _get(base + "/stats", {"X-Forwarded-For": f"10.9.9.{i}"})
            assert status == 200
        status, _, _ = _get(base + "/stats", {"X-Forwarded-For": "10.9.9.99"})
        assert status == 429
    finally:
        httpd.shutdown()


def test_xff_honored_only_with_trust_proxy(catalog_db_path, monkeypatch):
    """TRUST_PROXY=1 opts into X-Forwarded-For (proxy deployments)."""
    monkeypatch.setenv("TRUST_PROXY", "1")
    httpd, base = _serve(catalog_db_path, rpm=2)
    try:
        for _ in range(2):
            status, _, _ = _get(base + "/stats", {"X-Forwarded-For": "10.1.1.1"})
            assert status == 200
        # Same client id (per XFF) now shares one bucket -> 429.
        status, _, _ = _get(base + "/stats", {"X-Forwarded-For": "10.1.1.1"})
        assert status == 429
    finally:
        httpd.shutdown()


# ---- metrics label injection -------------------------------------------------

def test_metrics_route_label_sanitized(catalog_db_path):
    """A quote/newline in the request path must not break the Prometheus
    exposition format (label injection)."""
    import http.client
    httpd, base = _serve(catalog_db_path)
    try:
        host, port = base.split("://")[1].split(":")
        conn = http.client.HTTPConnection(host, int(port), timeout=10)
        conn.request("GET", '/a"b"c')
        resp = conn.getresponse()
        resp.read()
        conn.close()
        status, _, body = _get(base + "/metrics")
        assert status == 200
        # sanitized label present, raw quote absent, and every series line
        # has balanced label quotes (valid Prometheus exposition)
        assert 'route="/a_b_c"' in body
        assert 'route="/a"b"c"' not in body
        for line in body.splitlines():
            if line.startswith("catalog_http_requests_total{"):
                labels = line.split("{", 1)[1].rsplit("}", 1)[0]
                assert labels.count('"') % 2 == 0
    finally:
        httpd.shutdown()


# ---- request body cap ---------------------------------------------------------

def test_post_body_size_capped(catalog_db_path):
    httpd, base = _serve(catalog_db_path)
    try:
        big = b'{"name": "' + b"x" * (S.MAX_BODY_BYTES + 1024) + b'"}'
        req = urllib.request.Request(base + "/providers/openrouter/keys",
                                     data=big, method="POST",
                                     headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=10)
        assert exc.value.code == 413
    finally:
        httpd.shutdown()


# ---- provider key management routes require a token ---------------------------

def test_management_routes_require_token(catalog_db_path):
    httpd, base = _serve(catalog_db_path)  # no CATALOG_API_TOKEN
    try:
        status, _, _ = _get(base + "/providers/keys-status")
        assert status == 403
        status, _, _ = _get(base + "/providers/openrouter/keys")
        assert status == 403
        req = urllib.request.Request(
            base + "/providers/openrouter/keys", data=b"{}", method="POST",
            headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=10)
        assert exc.value.code == 403
    finally:
        httpd.shutdown()


def test_management_route_long_key_hash_not_truncated(catalog_db_path):
    """A full-length OpenRouter key hash (>64 chars) must still be recognized
    as a management route (403 without a token), not mangled into a 404 by
    path truncation."""
    httpd, base = _serve(catalog_db_path)
    try:
        long_hash = "k" * 96
        status, _, _ = _get(base + f"/providers/openrouter/keys/{long_hash}")
        assert status == 403
    finally:
        httpd.shutdown()


# ---- request correlation -------------------------------------------------------

def test_request_id_echoed_and_generated(catalog_db_path):
    httpd, base = _serve(catalog_db_path)
    try:
        # client-supplied ID is echoed verbatim
        status, headers, _ = _get(base + "/stats", {"X-Request-ID": "req-123"})
        assert status == 200
        assert headers["X-Request-ID"] == "req-123"
        # sanitized: unsafe characters stripped
        status, headers, _ = _get(base + "/stats", {"X-Request-ID": 'a"b<c>d'})
        assert status == 200
        assert headers["X-Request-ID"] == "abcd"
        # absent -> generated
        status, headers, _ = _get(base + "/stats")
        assert status == 200
        assert re.fullmatch(r"[A-Za-z0-9._-]{16}", headers["X-Request-ID"])
        # process time header present on data routes
        assert float(headers["X-Process-Time"]) >= 0
    finally:
        httpd.shutdown()
