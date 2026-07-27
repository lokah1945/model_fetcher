#!/usr/bin/env python3
"""Read-only HTTP API for the NIM model catalog.

Thin HTTP transport over the shared query layer (catalog_queries.py). The MCP
server (mcp_server.py) exposes the same data over the Model Context Protocol,
so both transports stay consistent by construction.

Routes:
  GET /health                                  -> {"ok": true}
  GET /stats                                   -> catalog counts + per-tier breakdown
  GET /publishers                              -> publishers with model counts
  GET /providers                               -> supported AI providers + counts
  GET /provider-models?q=&provider=&free=&limit= -> multi-provider model list
  GET /provider-model?provider=&id=            -> one provider model detail
  GET /dashboard                               -> self-contained HTML dashboard
  GET /models?q=&tier=&working=&free=&modality=&publisher=&limit= -> model summaries
  GET /model?id=publisher/slug                 -> full model detail + operations
"""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import catalog_queries as Q


def _send(handler, payload, status=200):
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _flag(qs, *names):
    for n in names:
        if qs.get(n, [""])[0].lower() in ("1", "true", "yes"):
            return True
    return False


class Handler(BaseHTTPRequestHandler):
    dbpath = Q.DEFAULT_DB

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        try:
            db = Q.open_db(self.dbpath)
        except FileNotFoundError as exc:
            _send(self, {"error": str(exc)}, 503)
            return
        try:
            if u.path == "/health":
                return _send(self, {"ok": True})
            if u.path in ("/dashboard", "/"):
                import dashboard as D
                page = D.render_html(D.build_data(db)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                return None
            if u.path == "/stats":
                return _send(self, Q.stats(db))
            if u.path == "/models":
                try:
                    limit = int(qs.get("limit", ["50"])[0])
                except ValueError:
                    return _send(self, {"error": "limit must be an integer"}, 400)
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
                return _send(self, {"count": len(models), "models": models})
            if u.path == "/publishers":
                return _send(self, {"publishers": Q.list_publishers(db)})
            if u.path == "/providers":
                return _send(self, {"free_only": Q._free_only_env(),
                                    "providers": Q.list_providers(db)})
            if u.path == "/provider-models":
                try:
                    limit = int(qs.get("limit", ["100"])[0])
                except ValueError:
                    return _send(self, {"error": "limit must be an integer"}, 400)
                models = Q.search_provider_models(
                    db,
                    query=(qs.get("q", [None])[0]),
                    provider=(qs.get("provider", [None])[0]),
                    free_flag=(True if _flag(qs, "free") else None),
                    limit=limit,
                )
                return _send(self, {"count": len(models),
                                    "free_only_enforced": Q._free_only_env(),
                                    "models": models})
            if u.path == "/provider-model":
                prov = qs.get("provider", [None])[0]
                mid = qs.get("id", [None])[0]
                model = Q.get_provider_model(db, prov, mid) if prov and mid else None
                if model is None:
                    return _send(self, {"error": "not found"}, 404)
                return _send(self, model)
            if u.path == "/model":
                mid = qs.get("id", [None])[0]
                model = Q.get_model(db, mid) if mid else None
                if model is None:
                    return _send(self, {"error": "not found"}, 404)
                return _send(self, model)
            return _send(self, {"routes": [
                "/health", "/dashboard", "/stats", "/publishers", "/providers",
                "/models?q=&tier=&working=&free=&modality=&publisher=&limit=",
                "/model?id=publisher/slug",
                "/provider-models?q=&provider=&free=&limit=",
                "/provider-model?provider=&id=",
            ]}, 404)
        except Exception as exc:  # pragma: no cover - defensive: never drop the connection
            _send(self, {"error": f"internal error: {type(exc).__name__}"}, 500)
        finally:
            db.close()

    def log_message(self, *a):
        pass


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database", default=Q.DEFAULT_DB)
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8787)
    a = p.parse_args()
    Handler.dbpath = a.database
    print(f"NIM catalog HTTP API on http://{a.host}:{a.port} (db={a.database})", flush=True)
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
