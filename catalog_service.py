#!/usr/bin/env python3
"""Production-grade read-only HTTP API + dashboard for the model catalog.

Thin HTTP transport over the shared query layer (catalog_queries.py). The MCP
server (mcp_server.py) exposes the same data over the Model Context Protocol,
so both transports stay consistent by construction.

Enterprise features (all stdlib, zero new dependencies):
  - Structured JSON access logs to stderr (one line per request, with
    X-Request-ID correlation)
  - Prometheus metrics at GET /metrics (requests, latency, catalog gauges;
    label values sanitized against injection)
  - Liveness (GET /health) and readiness (GET /ready) probes for k8s/compose
  - Optional bearer-token auth: set CATALOG_API_TOKEN to require
    `Authorization: Bearer <token>` on every data route (probes stay open;
    constant-time comparison; provider-key management routes REFUSE to run
    without a token)
  - Per-client rate limiting: RATE_LIMIT_RPM (default 300, 0 disables),
    with standard 429 + Retry-After responses; client identity comes from the
    socket peer unless TRUST_PROXY=1 is set (a spoofed X-Forwarded-For is
    ignored by default)
  - Request correlation: client X-Request-ID is echoed (or generated) and
    returned as a header + logged; X-Process-Time reports handler latency
  - Security headers on every response; request body cap (1 MiB -> 413);
    bounded concurrent handler threads; graceful shutdown on SIGTERM/SIGINT
  - HOST/PORT/CATALOG_DB environment overrides for container deployment

Routes:
  GET /health                                  -> liveness {"ok": true}
  GET /ready                                   -> readiness (DB present + populated)
  GET /metrics                                 -> Prometheus text format
  GET /version                                 -> app name, version, uptime
  GET /dashboard  (also /)                     -> self-contained HTML dashboard
  GET /stats                                   -> catalog counts + per-tier breakdown
  GET /publishers                              -> publishers with model counts
  GET /providers                               -> supported AI providers + counts
  GET /provider-models?q=&provider=&free=&limit= -> multi-provider model list
  GET /provider-model?provider=&id=            -> one provider model detail
  GET /models?q=&tier=&working=&free=&modality=&publisher=&limit= -> model summaries
  GET /model?id=publisher/slug                 -> full model detail + operations

Provider Management (requires MANAGEMENT_KEY configured):
  GET /providers/openrouter/keys               -> list API keys (100/page)
  POST /providers/openrouter/keys              -> create new API key
  GET /providers/openrouter/keys/{hash}        -> get key detail
  PATCH /providers/openrouter/keys/{hash}      -> update key (name, disabled, limit_reset)
  DELETE /providers/openrouter/keys/{hash}     -> delete key permanently
  GET /providers/openrouter/keys/usage         -> aggregated usage stats
  GET /providers/openrouter/keys/rotate        -> zero-downtime key rotation
  GET /providers/keys-status                   -> key config status for all providers
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import re
import signal
import sys
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import catalog_queries as Q
import env_config  # noqa: F401  (loads .env / .env.local on import)
import provider_management as MGT
from version import APP_NAME, __version__

_START_MONO = time.monotonic()
_START_WALL = datetime.now(timezone.utc).isoformat(timespec="seconds")

# Routes that must stay reachable without auth (orchestrator probes).
_OPEN_ROUTES = {"/health", "/ready"}

_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
        "img-src data:; base-uri 'none'; form-action 'none'"
    ),
}

# Latency histogram buckets (seconds) — Prometheus convention.
_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)

# Upper bound for POST/PATCH request bodies (provider key management).
MAX_BODY_BYTES = 1_048_576  # 1 MiB

# Cap on concurrent handler threads so a connection flood cannot exhaust
# process resources (ThreadingHTTPServer otherwise spawns unbounded threads).
MAX_CONCURRENT_THREADS = 64

# Dispatch on the full path up to this length (OpenRouter key hashes are
# ~64 chars, so a 64-char truncation would mangle management routes); anything
# longer is treated as garbage. Metrics/logs keep a 64-char label bound so an
# attacker cannot inflate metric cardinality with distinct long paths.
MAX_ROUTE_LENGTH = 1024
METRIC_ROUTE_LENGTH = 64


def _prom_label(value: str) -> str:
    """Sanitize a value before embedding it in a Prometheus label.

    Quotes, backslashes, and control characters in a label value would either
    break the exposition format (scrapers drop the whole page) or inject fake
    series. Routes are attacker-controlled, so this is a hard requirement.
    """
    return re.sub(r'["\\\x00-\x1f\x7f]', "_", value)


class Metrics:
    """Thread-safe in-process metrics registry (Prometheus text exposition)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.requests: dict[tuple[str, int], int] = defaultdict(int)
        self.bucket_counts: dict[float, int] = {b: 0 for b in _BUCKETS}
        self.latency_sum = 0.0
        self.latency_count = 0
        self.rate_limited = 0
        self.auth_failures = 0

    def observe(self, route: str, status: int, seconds: float) -> None:
        with self._lock:
            self.requests[(route, status)] += 1
            self.latency_sum += seconds
            self.latency_count += 1
            for b in _BUCKETS:
                if seconds <= b:
                    self.bucket_counts[b] += 1

    def render(self, dbpath: str) -> str:
        lines = [
            "# HELP catalog_info Build/version information.",
            "# TYPE catalog_info gauge",
            f'catalog_info{{app="{APP_NAME}",version="{__version__}"}} 1',
            "# HELP catalog_uptime_seconds Seconds since process start.",
            "# TYPE catalog_uptime_seconds gauge",
            f"catalog_uptime_seconds {time.monotonic() - _START_MONO:.1f}",
            "# HELP catalog_http_requests_total HTTP requests by route and status.",
            "# TYPE catalog_http_requests_total counter",
        ]
        with self._lock:
            for (route, status), count in sorted(self.requests.items()):
                lines.append(
                    f'catalog_http_requests_total{{route="{_prom_label(route)}",status="{status}"}} {count}')
            lines += [
                "# HELP catalog_http_request_duration_seconds Request latency histogram.",
                "# TYPE catalog_http_request_duration_seconds histogram",
            ]
            for b in _BUCKETS:
                lines.append(
                    f'catalog_http_request_duration_seconds_bucket{{le="{b}"}} {self.bucket_counts[b]}')
            lines.append(
                f'catalog_http_request_duration_seconds_bucket{{le="+Inf"}} {self.latency_count}')
            lines.append(f"catalog_http_request_duration_seconds_sum {self.latency_sum:.6f}")
            lines.append(f"catalog_http_request_duration_seconds_count {self.latency_count}")
            lines += [
                "# HELP catalog_rate_limited_total Requests rejected by the rate limiter.",
                "# TYPE catalog_rate_limited_total counter",
                f"catalog_rate_limited_total {self.rate_limited}",
                "# HELP catalog_auth_failures_total Requests rejected by bearer auth.",
                "# TYPE catalog_auth_failures_total counter",
                f"catalog_auth_failures_total {self.auth_failures}",
            ]
        # Catalog gauges (best-effort; absent DB just omits them).
        try:
            db = Q.open_db(dbpath)
            try:
                stats = Q.stats(db)
                pstats = Q.provider_stats(db)
            finally:
                db.close()
            lines += [
                "# HELP catalog_nim_models Active NVIDIA NIM models.",
                "# TYPE catalog_nim_models gauge",
                f"catalog_nim_models {stats.get('active', 0)}",
                "# HELP catalog_provider_models Models per provider.",
                "# TYPE catalog_provider_models gauge",
                "# HELP catalog_provider_free_models Free models per provider.",
                "# TYPE catalog_provider_free_models gauge",
            ]
            for pid, info in sorted(pstats.get("providers", {}).items()):
                lines.append(f'catalog_provider_models{{provider="{_prom_label(pid)}"}} {info["models"]}')
                lines.append(f'catalog_provider_free_models{{provider="{_prom_label(pid)}"}} {info["free"]}')
            lines += [
                "# HELP catalog_free_only FREE_ONLY policy state (1=on).",
                "# TYPE catalog_free_only gauge",
                f"catalog_free_only {1 if pstats.get('free_only') else 0}",
            ]
        except FileNotFoundError:
            pass
        return "\n".join(lines) + "\n"


class RateLimiter:
    """Sliding-window per-client limiter. rpm=0 disables limiting."""

    def __init__(self, rpm: int) -> None:
        self.rpm = max(0, int(rpm))
        self._lock = threading.Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        if self.rpm == 0:
            return True, 0
        now = time.monotonic()
        with self._lock:
            window = self._hits[client]
            cutoff = now - 60.0
            while window and window[0] <= cutoff:
                window.popleft()
            if len(window) >= self.rpm:
                return False, max(1, int(window[0] + 60.0 - now) + 1)
            window.append(now)
            # opportunistic cleanup of idle clients
            if len(self._hits) > 10_000:
                for key in [k for k, v in self._hits.items() if not v][:5_000]:
                    self._hits.pop(key, None)
            return True, 0


METRICS = Metrics()


def _log(record: dict) -> None:
    # CATALOG_LOG=off silences access logs (e.g. in unit tests / batch jobs).
    if os.environ.get("CATALOG_LOG", "json").lower() in ("off", "none", "0", "false"):
        return
    print(json.dumps(record, ensure_ascii=False, separators=(",", ":")),
          file=sys.stderr, flush=True)


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer with a cap on concurrent handler threads.

    The stdlib server spawns one thread per connection with no upper bound;
    a connection flood could exhaust process resources. This variant rejects
    excess connections (immediate close, no 503 needed) once ``max_threads``
    handler threads are busy.
    """

    daemon_threads = True

    def __init__(self, *args, max_threads: int = MAX_CONCURRENT_THREADS, **kwargs):
        super().__init__(*args, **kwargs)
        self._slots = threading.BoundedSemaphore(max(1, int(max_threads)))

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            try:
                request.close()
            except OSError:
                pass
            return
        super().process_request(request, client_address)

    def finish_request(self, request, client_address):
        try:
            super().finish_request(request, client_address)
        finally:
            self._slots.release()


class Handler(BaseHTTPRequestHandler):
    dbpath = Q.DEFAULT_DB
    api_token: str | None = None
    limiter: RateLimiter = RateLimiter(0)
    server_version = f"{APP_NAME}/{__version__}"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    timeout = 30  # socket timeout per request

    # ------------------------------------------------------------------ util

    def _client(self) -> str:
        # X-Forwarded-For is honored ONLY behind a proxy we control: an
        # unauthenticated client must not be able to spoof its identity to
        # bypass the rate limiter or poison access logs. Opt-in via
        # TRUST_PROXY=1 (see SECURITY.md); the default never trusts the header.
        if os.environ.get("TRUST_PROXY", "").strip().lower() in ("1", "true", "yes", "on"):
            fwd = self.headers.get("X-Forwarded-For")
            if fwd:
                return fwd.split(",")[0].strip()
        return self.client_address[0]

    def _respond(self, body: bytes, status: int, content_type: str,
                 extra_headers: dict | None = None) -> None:
        """Write a full response: security headers + request correlation
        (X-Request-ID echo / generated, X-Process-Time) + extras."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in _SECURITY_HEADERS.items():
            self.send_header(k, v)
        rid = getattr(self, "_request_id", None)
        if rid:
            self.send_header("X-Request-ID", rid)
        started = getattr(self, "_started", None)
        if started is not None:
            self.send_header("X-Process-Time",
                             f"{round((time.monotonic() - started) * 1000, 2)}")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_raw(self, body: bytes, status: int, content_type: str) -> None:
        self._respond(body, status, content_type)

    def _send(self, payload, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode()
        self._send_raw(body, status, "application/json; charset=utf-8")

    def _begin_request(self) -> None:
        """Stamp per-request correlation data (start time + request ID).

        The client-supplied X-Request-ID is echoed when it is a sane value;
        otherwise a short random ID is generated so every log line and
        response can be correlated end to end.
        """
        self._started = time.monotonic()
        rid = self.headers.get("X-Request-ID", "")
        rid = re.sub(r"[^A-Za-z0-9._-]", "", rid)[:64]
        self._request_id = rid or uuid.uuid4().hex[:16]

    def _authorized(self, path: str) -> bool:
        if not self.api_token or path in _OPEN_ROUTES:
            return True
        header = self.headers.get("Authorization", "")
        expected = f"Bearer {self.api_token}"
        try:
            return hmac.compare_digest(header, expected)
        except TypeError:  # non-ASCII header value
            return False

    def _management_gate(self) -> int:
        """Gate provider-key management routes.

        Two independent requirements: (1) CATALOG_API_TOKEN must be set — key
        CRUD must never be reachable without authentication, even on a
        localhost bind; (2) the provider management feature must be enabled
        (OPENROUTER_MANAGEMENT_ENABLED=yes + MANAGEMENT_KEY configured).
        Sends the error response and returns the HTTP status to use, or 0
        when the gate is open.
        """
        if not self.api_token:
            self._send({
                "error": "provider key management requires CATALOG_API_TOKEN "
                         "(set it in the environment before starting the service)",
            }, 403)
            return 403
        if not MGT.is_management_enabled("openrouter"):
            self._send({"error": "OpenRouter management not enabled"}, 501)
            return 501
        return 0

    # ------------------------------------------------------------------ HTTP

    def do_GET(self):  # noqa: C901 - single dispatch table, kept flat on purpose
        self._begin_request()
        started = self._started
        u = urlparse(self.path)
        route = u.path if len(u.path) <= MAX_ROUTE_LENGTH else u.path[:METRIC_ROUTE_LENGTH]
        metric_route = route[:METRIC_ROUTE_LENGTH]
        status = 500
        try:
            status = self._route(u, route)
        except (BrokenPipeError, ConnectionResetError):
            status = 499  # client went away
        except Exception as exc:  # defensive: never drop the connection silently
            status = 500
            try:
                self._send({"error": f"internal error: {type(exc).__name__}"}, 500)
            except Exception:
                pass
            _log({"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                  "level": "error", "event": "exception", "route": metric_route,
                  "request_id": self._request_id,
                  "error": f"{type(exc).__name__}: {exc}"})
        finally:
            elapsed = time.monotonic() - started
            METRICS.observe(metric_route, status, elapsed)
            _log({"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                  "level": "info", "event": "request", "method": "GET",
                  "route": metric_route, "query": u.query[:256], "status": status,
                  "duration_ms": round(elapsed * 1000, 2), "client": self._client(),
                  "request_id": self._request_id})

    def _route(self, u, route: str) -> int:
        qs = parse_qs(u.query)

        # ---- unauthenticated probes ------------------------------------
        if route == "/health":
            self._send({"ok": True, "version": __version__})
            return 200
        if route == "/ready":
            try:
                db = Q.open_db(self.dbpath)
            except FileNotFoundError as exc:
                self._send({"ready": False, "reason": str(exc)}, 503)
                return 503
            try:
                active = Q.stats(db).get("active", 0)
            finally:
                db.close()
            if active <= 0:
                self._send({"ready": False, "reason": "catalog empty; run the pipeline"}, 503)
                return 503
            self._send({"ready": True, "nim_models": active})
            return 200

        # ---- auth + rate limit -------------------------------------------
        if not self._authorized(route):
            METRICS.auth_failures += 1
            self._send({"error": "unauthorized"}, 401)
            return 401
        allowed, retry_after = self.limiter.allow(self._client())
        if not allowed:
            METRICS.rate_limited += 1
            body = json.dumps({"error": "rate limit exceeded",
                               "retry_after_seconds": retry_after}).encode()
            self._respond(body, 429, "application/json; charset=utf-8",
                          {"Retry-After": str(retry_after)})
            return 429

        # ---- observability ------------------------------------------------
        if route == "/metrics":
            self._send_raw(METRICS.render(self.dbpath).encode(), 200,
                           "text/plain; version=0.0.4; charset=utf-8")
            return 200
        if route == "/version":
            self._send({"app": APP_NAME, "version": __version__,
                        "started_at": _START_WALL,
                        "uptime_seconds": round(time.monotonic() - _START_MONO, 1)})
            return 200

        # ---- data routes ----------------------------------------------------
        try:
            db = Q.open_db(self.dbpath)
        except FileNotFoundError as exc:
            self._send({"error": str(exc)}, 503)
            return 503
        try:
            if route in ("/dashboard", "/"):
                import dashboard as D
                page = D.render_html(D.build_data(db)).encode()
                self._send_raw(page, 200, "text/html; charset=utf-8")
                return 200
            if route == "/stats":
                self._send(Q.stats(db))
                return 200
            if route == "/models":
                try:
                    limit = int(qs.get("limit", ["50"])[0])
                except ValueError:
                    self._send({"error": "limit must be an integer"}, 400)
                    return 400
                models = Q.search_models(
                    db,
                    query=(qs.get("q", [None])[0]),
                    modality=(qs.get("modality", [None])[0]),
                    tier=(qs.get("tier", [None])[0]),
                    working_only=_flag(qs, "working"),
                    free_only=_flag(qs, "free"),
                    publisher=(qs.get("publisher", [None])[0]),
                    limit=limit,
                )
                self._send({"count": len(models), "models": models})
                return 200
            if route == "/publishers":
                self._send({"publishers": Q.list_publishers(db)})
                return 200
            if route == "/providers":
                self._send({"free_only": Q._free_only_env(),
                            "providers": Q.list_providers(db)})
                return 200
            if route == "/provider-models":
                try:
                    limit = int(qs.get("limit", ["100"])[0])
                except ValueError:
                    self._send({"error": "limit must be an integer"}, 400)
                    return 400
                models = Q.search_provider_models(
                    db,
                    query=(qs.get("q", [None])[0]),
                    provider=(qs.get("provider", [None])[0]),
                    modality=(qs.get("modality", [None])[0]),
                    publisher=(qs.get("publisher", [None])[0]),
                    free_flag=(True if _flag(qs, "free") else None),
                    limit=limit,
                )
                self._send({"count": len(models),
                            "free_only_enforced": Q._free_only_env(),
                            "models": models})
                return 200
            if route == "/provider-model":
                prov = qs.get("provider", [None])[0]
                mid = qs.get("id", [None])[0]
                model = Q.get_provider_model(db, prov, mid) if prov and mid else None
                if model is None:
                    self._send({"error": "not found"}, 404)
                    return 404
                self._send(model)
                return 200
            if route == "/model":
                mid = qs.get("id", [None])[0]
                model = Q.get_model(db, mid) if mid else None
                if model is None:
                    self._send({"error": "not found"}, 404)
                    return 404
                self._send(model)
                return 200

            # ---- provider management routes ------------------------------------
            if route == "/providers/keys-status":
                gate = self._management_gate()
                if gate:
                    return gate
                self._send(MGT.get_provider_keys_status())
                return 200

            if route.startswith("/providers/openrouter/keys"):
                gate = self._management_gate()
                if gate:
                    return gate

                path_parts = route.split("/")
                # /providers/openrouter/keys -> list
                if len(path_parts) == 4:
                    try:
                        offset = int(qs.get("offset", ["0"])[0])
                    except ValueError:
                        self._send({"error": "offset must be an integer"}, 400)
                        return 400
                    result = MGT.openrouter_list_keys(offset=offset)
                # /providers/openrouter/keys/usage -> usage stats
                elif len(path_parts) == 5 and path_parts[4] == "usage":
                    result = MGT.openrouter_key_usage()
                # /providers/openrouter/keys/{hash} -> get key
                elif len(path_parts) == 5 and len(path_parts[4]) > 5:
                    result = MGT.openrouter_get_key(key_hash=path_parts[4])
                else:
                    self._send({"error": "Invalid key management path"}, 400)
                    return 400

                if result.success:
                    self._send(result.data)
                    return 200
                self._send({"error": result.error}, 502)
                return 502

            self._send({"routes": [
                "/health", "/ready", "/metrics", "/version", "/dashboard",
                "/stats", "/publishers", "/providers",
                "/models?q=&tier=&working=&free=&modality=&publisher=&limit=",
                "/model?id=publisher/slug",
                "/provider-models?q=&provider=&modality=&publisher=&free=&limit=",
                "/provider-model?provider=&id=",
                "/providers/keys-status",
                "POST /providers/openrouter/keys",
                "GET /providers/openrouter/keys",
                "GET /providers/openrouter/keys/{hash}",
                "PATCH /providers/openrouter/keys/{hash}",
                "DELETE /providers/openrouter/keys/{hash}",
                "/providers/openrouter/keys/usage",
            ]}, 404)
            return 404
        finally:
            db.close()

    def do_PATCH(self):
        """Handle PATCH requests — delegate to POST handler."""
        self.do_POST()

    def do_DELETE(self):
        """Handle DELETE requests — delegate to POST handler."""
        self.do_POST()

    def do_POST(self):  # noqa: C901
        """Handle POST requests — currently only provider key management."""
        self._begin_request()
        started = self._started
        u = urlparse(self.path)
        route = u.path if len(u.path) <= MAX_ROUTE_LENGTH else u.path[:METRIC_ROUTE_LENGTH]
        metric_route = route[:METRIC_ROUTE_LENGTH]
        status = 500
        try:
            # Read body (capped so an oversized body cannot exhaust memory).
            try:
                content_length = max(0, int(self.headers.get("Content-Length", 0)))
            except ValueError:
                self._send({"error": "invalid Content-Length"}, 400)
                return
            if content_length > MAX_BODY_BYTES:
                # Drain a bounded prefix (cap + 256 KiB) so a well-behaved
                # client can finish writing and read the 413 response; the
                # remainder is never read and the socket is closed after the
                # response so no unread-body keep-alive hazard remains.
                drain = min(content_length, MAX_BODY_BYTES + 262_144)
                self.rfile.read(drain)
                self._send({"error": "request body too large"}, 413)
                self.close_connection = True
                return
            body = self.rfile.read(content_length) if content_length > 0 else b"{}"
            try:
                payload = json.loads(body) if body else {}
            except json.JSONDecodeError:
                self._send({"error": "invalid JSON body"}, 400)
                return

            status = self._route_post(route, payload)
        except (BrokenPipeError, ConnectionResetError):
            status = 499
        except Exception as exc:
            status = 500
            try:
                self._send({"error": f"internal error: {type(exc).__name__}"}, 500)
            except Exception:
                pass
            _log({"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                  "level": "error", "event": "exception", "route": metric_route,
                  "request_id": self._request_id,
                  "error": f"{type(exc).__name__}: {exc}"})
        finally:
            elapsed = time.monotonic() - started
            METRICS.observe(metric_route, status, elapsed)
            _log({"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                  "level": "info", "event": "request", "method": self.command,
                  "route": metric_route, "status": status,
                  "duration_ms": round(elapsed * 1000, 2), "client": self._client(),
                  "request_id": self._request_id})

    def _route_post(self, route: str, payload: dict) -> int:
        # ---- auth + rate limit ----
        if not self._authorized(route):
            METRICS.auth_failures += 1
            self._send({"error": "unauthorized"}, 401)
            return 401
        allowed, retry_after = self.limiter.allow(self._client())
        if not allowed:
            METRICS.rate_limited += 1
            body = json.dumps({"error": "rate limit exceeded",
                               "retry_after_seconds": retry_after}).encode()
            self._respond(body, 429, "application/json; charset=utf-8",
                          {"Retry-After": str(retry_after)})
            return 429

        # ---- provider management POST/PATCH ----
        if route == "/providers/openrouter/keys":
            gate = self._management_gate()
            if gate:
                return gate
            result = MGT.openrouter_create_key(
                name=payload.get("name", f"api-created-{int(time.time())}"),
                limit=payload.get("limit"),
            )
            if result.success:
                self._send({
                    **result.data,
                    "warning": "The plaintext key is returned only once. Store it securely.",
                })
                return 201
            self._send({"error": result.error}, 502)
            return 502

        if route.startswith("/providers/openrouter/keys/"):
            path_parts = route.split("/")
            if len(path_parts) == 5 and len(path_parts[4]) > 5:
                key_hash = path_parts[4]
                gate = self._management_gate()
                if gate:
                    return gate

                # PATCH /providers/openrouter/keys/{hash} — update key
                if self.command == "PATCH":
                    result = MGT.openrouter_update_key(
                        key_hash=key_hash,
                        name=payload.get("name"),
                        disabled=payload.get("disabled"),
                        limit_reset=payload.get("limit_reset"),
                    )
                    if result.success:
                        self._send(result.data)
                        return 200
                    self._send({"error": result.error}, 502)
                    return 502

                # DELETE /providers/openrouter/keys/{hash} — delete key
                elif self.command == "DELETE":
                    result = MGT.openrouter_delete_key(key_hash=key_hash)
                    if result.success:
                        self._send(result.data)
                        return 200
                    self._send({"error": result.error}, 502)
                    return 502

        self._send({"error": "not found"}, 404)
        return 404

    def log_message(self, *a):  # BaseHTTPRequestHandler default logging: off
        pass


def _flag(qs, *names):
    for n in names:
        if qs.get(n, [""])[0].lower() in ("1", "true", "yes"):
            return True
    return False


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database", default=os.environ.get("CATALOG_DB", Q.DEFAULT_DB))
    p.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8787")))
    a = p.parse_args()

    Handler.dbpath = a.database
    Handler.api_token = os.environ.get("CATALOG_API_TOKEN") or None
    Handler.limiter = RateLimiter(int(os.environ.get("RATE_LIMIT_RPM", "300")))

    httpd = BoundedThreadingHTTPServer((a.host, a.port), Handler,
                                       max_threads=MAX_CONCURRENT_THREADS)

    def _shutdown(signum, _frame):
        _log({"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
              "level": "info", "event": "shutdown", "signal": signum})
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)

    _log({"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
          "level": "info", "event": "startup", "app": APP_NAME, "version": __version__,
          "host": a.host, "port": a.port, "db": a.database,
          "auth": bool(Handler.api_token), "rate_limit_rpm": Handler.limiter.rpm,
          "free_only": Q._free_only_env()})
    httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
