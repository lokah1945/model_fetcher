#!/usr/bin/env python3
"""Generate an informative, self-contained HTML dashboard for the catalog.

Reads the SQLite database produced by the pipeline (audit_catalog.py,
providers.py, finalize_audit.py, audit_upstreams.py) and renders a single
HTML file with zero external dependencies (no CDN, inline CSS/JS) showing:

  - headline KPIs (models, operations, examples, providers, free counts)
  - NVIDIA NIM: verification tiers, modalities, publishers, transports,
    availability, example runnability, latest audit run
  - Multi-provider catalog: per-provider totals vs free, fetch health,
    pricing summary, FREE_ONLY status
  - Free-model explorer (client-side searchable) across all providers
  - NIM model explorer (client-side searchable/filterable)
  - Data-quality / validation panel mirroring validate_project checks

Usage:
  python dashboard.py --database data/active_nvidia_nim.sqlite3 --output exports/dashboard.html
The HTTP service also serves it live at GET /dashboard.
"""
from __future__ import annotations

import argparse
import html
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import catalog_queries as Q
from env_config import free_only

PROVIDER_LABELS = {
    "openrouter": "OpenRouter",
    "nous": "Nous Portal",
    "opencode": "opencode Zen",
    "blackbox": "Blackbox AI",
    "vercel": "Vercel AI Gateway",
}

TIER_LABELS = {
    "live_inference_verified": "Live-verified",
    "official_contract_downloadable": "Downloadable (self-host)",
    "official_contract_specialized_transport": "Specialized transport",
    "official_contract_partner": "Partner endpoint",
    "official_contract_unverified": "Contract unverified",
    "live_test_failed": "Live test failed",
}


def _table_exists(db: sqlite3.Connection, name: str) -> bool:
    return db.execute(
        "select 1 from sqlite_master where type in ('table','view') and name=?", (name,)
    ).fetchone() is not None


def build_data(db: sqlite3.Connection) -> dict:
    """Collect every dashboard datum from the catalog DB (read-only)."""
    d: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "free_only": free_only(),
        "nim": {}, "providers": {}, "quality": {}, "free_models": [], "nim_models": [],
    }

    # ---- NVIDIA NIM ----------------------------------------------------------
    nim = d["nim"]
    has_models = _table_exists(db, "models")
    nim["active"] = db.execute("select count(*) from models").fetchone()[0] if has_models else 0
    if has_models:
        nim["operations"] = db.execute("select count(*) from operations").fetchone()[0]
        nim["examples"] = db.execute("select count(*) from examples").fetchone()[0]
        nim["examples_runnable"] = db.execute("select count(*) from examples where runnable=1").fetchone()[0]
        nim["free_endpoint"] = db.execute("select count(*) from models where free_endpoint=1").fetchone()[0]
        nim["downloadable"] = db.execute("select count(*) from models where downloadable=1").fetchone()[0]
        nim["partner"] = db.execute("select count(*) from models where partner_endpoint=1").fetchone()[0]
        nim["publishers"] = [
            {"name": r[0], "count": r[1]}
            for r in db.execute("select publisher, count(*) from models group by 1 order by 2 desc")
        ]
        nim["transports"] = [
            {"name": r[0], "count": r[1]}
            for r in db.execute("select transport, count(*) from operations group by 1 order by 2 desc")
        ]
        nim["live_status"] = [
            {"name": r[0], "count": r[1]}
            for r in db.execute("select live_status, count(*) from models group by 1 order by 2 desc")
        ]
        nim["examples_by_lang"] = [
            {"name": r[0], "count": r[1], "runnable": r[2]}
            for r in db.execute("select language, count(*), sum(runnable) from examples group by 1 order by 1")
        ]
        mods: dict[str, int] = {}
        for (mj,) in db.execute("select modalities_json from models"):
            for m in json.loads(mj or "[]"):
                mods[m] = mods.get(m, 0) + 1
        nim["modalities"] = sorted(
            ({"name": k, "count": v} for k, v in mods.items()), key=lambda x: -x["count"]
        )
    nim["tiers"] = []
    if _table_exists(db, "model_audit"):
        nim["tiers"] = [
            {"name": r[0], "label": TIER_LABELS.get(r[0], r[0]), "count": r[1]}
            for r in db.execute(
                "select verification_tier, count(*) from model_audit group by 1 order by 2 desc")
        ]
        nim["working"] = db.execute(
            "select count(*) from model_audit where working_eligible=1").fetchone()[0]
    if _table_exists(db, "audit_runs"):
        row = db.execute(
            "select started_at, finished_at, index_total, active_total, page_errors, key_used, status "
            "from audit_runs where status='ok' order by id desc limit 1").fetchone()
        if row:
            nim["last_run"] = {
                "started_at": row[0], "finished_at": row[1], "index_total": row[2],
                "active_total": row[3], "page_errors": row[4], "key_used": bool(row[5]),
                "status": row[6],
            }

    # ---- Providers -----------------------------------------------------------
    provs = d["providers"]
    provs["list"] = []
    if _table_exists(db, "provider_models"):
        for r in db.execute(
            "select provider, count(*), sum(free), min(price_input_per_1m), max(price_input_per_1m), "
            "avg(coalesce(price_input_per_1m,0)) from provider_models group by 1 order by 2 desc"
        ):
            provs["list"].append({
                "id": r[0], "label": PROVIDER_LABELS.get(r[0], r[0]),
                "models": r[1], "free": r[2] or 0,
                "min_in": r[3], "max_in": r[4], "avg_in": round(r[5] or 0, 4),
            })
        provs["total"] = sum(p["models"] for p in provs["list"])
        provs["total_free"] = sum(p["free"] for p in provs["list"])
        if _table_exists(db, "provider_fetch_runs"):
            provs["fetch_runs"] = [
                {"provider": r[0], "fetched_at": r[1], "models": r[2], "free": r[3],
                 "status": r[4], "error": r[5], "source": r[6]}
                for r in db.execute(
                    "select provider, max(fetched_at), model_count, free_count, status, error, source_url "
                    "from provider_fetch_runs group by provider order by provider")
            ]
        for r in db.execute(
            "select provider, model_id, name, context_length, price_input_per_1m, "
            "price_output_per_1m, endpoint, auth_env from provider_models where free=1 "
            "order by provider, model_id"
        ):
            d["free_models"].append({
                "provider": r[0], "provider_label": PROVIDER_LABELS.get(r[0], r[0]),
                "model_id": r[1], "name": r[2], "context": r[3],
                "in": r[4], "out": r[5], "endpoint": r[6], "auth_env": r[7],
            })

    # ---- NIM model explorer rows ---------------------------------------------
    if has_models:
        has_audit = _table_exists(db, "model_audit")
        sql = (
            "select m.catalog_id, m.served_model_id, m.publisher, m.modalities_json, "
            "m.nim_types_json, m.free_endpoint, m.downloadable, m.build_url"
            + (", a.verification_tier" if has_audit else ", NULL")
            + " from models m "
            + ("left join model_audit a on a.catalog_id=m.catalog_id " if has_audit else "")
            + "order by m.catalog_id"
        )
        for r in db.execute(sql):
            d["nim_models"].append({
                "id": r[0], "served": r[1], "publisher": r[2],
                "modalities": json.loads(r[3] or "[]"),
                "availability": json.loads(r[4] or "[]"),
                "free": bool(r[5]), "downloadable": bool(r[6]),
                "url": r[7], "tier": r[8],
            })

    # ---- Quality panel ---------------------------------------------------------
    q = d["quality"]
    checks: list[dict] = []

    def add(name: str, ok: bool, detail: str = ""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    add("SQLite integrity", db.execute("pragma integrity_check").fetchone()[0] == "ok")
    if has_models:
        no_op = db.execute(
            "select count(*) from models m where not exists"
            "(select 1 from operations o where o.catalog_id=m.catalog_id)").fetchone()[0]
        add("Every NIM model has ≥1 operation", no_op == 0, f"{no_op} without")
        for lang in ("curl", "node", "python"):
            missing = db.execute(
                "select count(*) from models m where not exists(select 1 from operations o "
                "join examples e on e.operation_id=o.id "
                "where o.catalog_id=m.catalog_id and e.language=?)", (lang,)).fetchone()[0]
            add(f"Every NIM model has a {lang} example", missing == 0, f"{missing} missing")
    if _table_exists(db, "upstream_audit"):
        total = db.execute("select count(*) from upstream_audit").fetchone()[0]
        matched = db.execute("select count(*) from upstream_audit where matched=1").fetchone()[0]
        add("Upstream endpoints match official sources", total == matched, f"{matched}/{total}")
    if _table_exists(db, "provider_models"):
        bad = db.execute(
            "select count(*) from provider_models where free=1 and "
            "(coalesce(price_input_per_1m,0)>0 or coalesce(price_output_per_1m,0)>0)").fetchone()[0]
        add("No free-flagged provider model has a price", bad == 0, f"{bad} bad")
        noep = db.execute(
            "select count(*) from provider_models where endpoint is null or endpoint=''").fetchone()[0]
        add("Every provider model has an endpoint", noep == 0, f"{noep} missing")
    q["checks"] = checks
    q["passed"] = sum(1 for c in checks if c["ok"])
    q["total"] = len(checks)
    return d


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #

_CSS = """
:root{--bg:#0d1117;--panel:#161b22;--panel2:#1c2129;--border:#2d333b;--text:#e6edf3;
--muted:#8b949e;--green:#76b900;--green2:#9ccc3c;--red:#f85149;--amber:#d29922;
--blue:#58a6ff;--purple:#bc8cff;--cyan:#39c5cf;--pink:#ff7b72}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font:14px/1.5 -apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;padding:24px}
a{color:var(--blue);text-decoration:none}a:hover{text-decoration:underline}
header{display:flex;flex-wrap:wrap;align-items:baseline;gap:12px;margin-bottom:6px}
h1{font-size:22px}h1 .nv{color:var(--green)}
.sub{color:var(--muted);font-size:12px;margin-bottom:18px}
.badge{display:inline-block;padding:2px 10px;border-radius:12px;font-size:11px;font-weight:600;border:1px solid var(--border)}
.badge.on{background:rgba(118,185,0,.15);color:var(--green2);border-color:var(--green)}
.badge.off{background:rgba(139,148,158,.1);color:var(--muted)}
.grid{display:grid;gap:14px}
.kpis{grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin-bottom:18px}
.kpi{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:14px 16px}
.kpi .v{font-size:26px;font-weight:700}.kpi .l{color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.5px}
.kpi .s{font-size:11px;color:var(--green2)}
.cols{grid-template-columns:repeat(auto-fit,minmax(320px,1fr));margin-bottom:18px}
.panel{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:16px}
.panel h2{font-size:14px;margin-bottom:12px;color:var(--text)}
.panel h2 .n{color:var(--muted);font-weight:400;font-size:12px}
.bar{display:flex;align-items:center;gap:8px;margin:5px 0;font-size:12px}
.bar .lbl{flex:0 0 44%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--muted)}
.bar .trk{flex:1;background:var(--panel2);border-radius:4px;height:14px;overflow:hidden}
.bar .fil{height:100%;border-radius:4px}
.bar .cnt{flex:0 0 55px;text-align:right;font-variant-numeric:tabular-nums}
table{width:100%;border-collapse:collapse;font-size:12px}
th{text-align:left;color:var(--muted);font-weight:600;padding:6px 8px;border-bottom:1px solid var(--border);
text-transform:uppercase;font-size:10px;letter-spacing:.5px;position:sticky;top:0;background:var(--panel)}
td{padding:6px 8px;border-bottom:1px solid var(--panel2);vertical-align:top}
tr:hover td{background:var(--panel2)}
.ok{color:var(--green2)}.fail{color:var(--red)}.num{text-align:right;font-variant-numeric:tabular-nums}
.tag{display:inline-block;padding:1px 7px;border-radius:9px;font-size:10px;margin:1px;border:1px solid var(--border);color:var(--muted)}
.tag.free{background:rgba(118,185,0,.15);color:var(--green2);border-color:var(--green)}
.tag.tier{color:var(--blue)}
input[type=search]{width:100%;background:var(--panel2);border:1px solid var(--border);color:var(--text);
border-radius:8px;padding:8px 12px;font-size:13px;margin-bottom:10px;outline:none}
input[type=search]:focus{border-color:var(--green)}
.scroll{max-height:440px;overflow:auto;border:1px solid var(--border);border-radius:8px}
.pv-openrouter{background:var(--blue)}.pv-nous{background:var(--purple)}.pv-opencode{background:var(--cyan)}
.pv-blackbox{background:var(--pink)}.pv-vercel{background:#fff}.pv-nim{background:var(--green)}
.legend{display:flex;flex-wrap:wrap;gap:10px;font-size:11px;color:var(--muted);margin:8px 0}
.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:4px;vertical-align:-1px}
footer{color:var(--muted);font-size:11px;margin-top:22px;text-align:center}
.mono{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:11px}
.wide{grid-column:1/-1}
"""

_JS = """
function flt(inputId, tableId){
  const q=document.getElementById(inputId).value.toLowerCase();
  for(const tr of document.querySelectorAll('#'+tableId+' tbody tr')){
    tr.style.display = tr.textContent.toLowerCase().includes(q) ? '' : 'none';
  }
  const vis=[...document.querySelectorAll('#'+tableId+' tbody tr')].filter(r=>r.style.display!=='none').length;
  const c=document.getElementById(tableId+'-count'); if(c) c.textContent=vis;
}
"""

_PALETTE = ["#76b900", "#58a6ff", "#bc8cff", "#39c5cf", "#ff7b72", "#d29922",
            "#9ccc3c", "#f85149", "#8b949e", "#ffa657", "#7ee787", "#d2a8ff"]


def _e(x) -> str:
    return html.escape(str(x if x is not None else ""))


def _bars(items: list[dict], total: int | None = None, palette=None) -> str:
    if not items:
        return '<p class="sub">no data</p>'
    mx = total or max((i["count"] for i in items), default=1) or 1
    out = []
    for idx, it in enumerate(items):
        color = (palette or _PALETTE)[idx % len(_PALETTE)]
        pct = max(2, round(100 * it["count"] / mx))
        out.append(
            f'<div class="bar"><span class="lbl" title="{_e(it["name"])}">{_e(it.get("label", it["name"]))}</span>'
            f'<span class="trk"><span class="fil" style="width:{pct}%;background:{color}"></span></span>'
            f'<span class="cnt">{it["count"]}</span></div>'
        )
    return "".join(out)


def _fmt_price(v) -> str:
    if v is None:
        return "—"
    if v == 0:
        return '<span class="ok">$0</span>'
    return f"${v:g}"


def render_html(d: dict) -> str:
    nim, provs, q = d["nim"], d["providers"], d["quality"]
    free_badge = ('<span class="badge on">FREE_ONLY = yes</span>' if d["free_only"]
                  else '<span class="badge off">FREE_ONLY = no</span>')
    run = nim.get("last_run") or {}
    visible_provider = provs.get("total_free", 0) if d["free_only"] else provs.get("total", 0)

    # KPI cards
    kpis = [
        ("NIM active models", nim.get("active", 0), f'{nim.get("free_endpoint",0)} free-hosted · 100% free to call'),
        ("NIM operations", nim.get("operations", 0), f'{nim.get("examples",0)} examples ({nim.get("examples_runnable",0)} runnable)'),
        ("Providers", len(provs.get("list", [])) + 1, "incl. NVIDIA NIM"),
        ("Provider models", provs.get("total", 0), f'{provs.get("total_free",0)} free'),
        ("Visible under policy", nim.get("active", 0) + visible_provider,
         "NIM exempt from FREE_ONLY" if d["free_only"] else "all models visible"),
        ("Quality checks", f'{q.get("passed",0)}/{q.get("total",0)}',
         "all passing" if q.get("passed") == q.get("total") else "FAILURES — see below"),
    ]
    kpi_html = "".join(
        f'<div class="kpi"><div class="l">{_e(l)}</div><div class="v">{_e(v)}</div><div class="s">{_e(s)}</div></div>'
        for l, v, s in kpis
    )

    # provider bars (models vs free)
    pv_colors = {"openrouter": "#58a6ff", "nous": "#bc8cff", "opencode": "#39c5cf",
                 "blackbox": "#ff7b72", "vercel": "#e6edf3"}
    prov_rows = "".join(
        f'<tr><td><span class="dot" style="background:{pv_colors.get(p["id"], "#8b949e")}"></span>{_e(p["label"])}</td>'
        f'<td class="num">{p["models"]}</td><td class="num">{p["free"]}</td>'
        f'<td class="num">{round(100 * p["free"] / p["models"], 1) if p["models"] else 0}%</td>'
        f'<td class="num">{_fmt_price(p["min_in"])}</td><td class="num">{_fmt_price(p["max_in"])}</td></tr>'
        for p in provs.get("list", [])
    )
    fetch_rows = "".join(
        f'<tr><td>{_e(PROVIDER_LABELS.get(f["provider"], f["provider"]))}</td>'
        f'<td class="{"ok" if f["status"] == "ok" else "fail"}">{_e(f["status"])}</td>'
        f'<td class="num">{f["models"]}</td><td class="num">{f["free"]}</td>'
        f'<td class="mono">{_e((f["fetched_at"] or "")[:19])}</td>'
        f'<td class="mono"><a href="{_e(f["source"])}">{_e((f["source"] or "").replace("https://", ""))}</a></td></tr>'
        for f in provs.get("fetch_runs", [])
    )

    free_rows = "".join(
        f'<tr><td><span class="dot" style="background:{pv_colors.get(m["provider"], "#8b949e")}"></span>{_e(m["provider_label"])}</td>'
        f'<td class="mono">{_e(m["model_id"])}</td><td>{_e(m["name"] or "")}</td>'
        f'<td class="num">{m["context"] or "—"}</td>'
        f'<td class="num">{_fmt_price(m["in"])}</td><td class="num">{_fmt_price(m["out"])}</td>'
        f'<td class="mono">{_e(m["endpoint"])}</td><td class="mono">{_e(m["auth_env"])}</td></tr>'
        for m in d["free_models"]
    )

    def _mod_tags(mods: list) -> str:
        return "".join(f'<span class="tag">{_e(x)}</span>' for x in mods)

    def _avail_tags(avail: list) -> str:
        return "".join(
            f'<span class="tag{" free" if "Free" in x else ""}">{_e(x)}</span>' for x in avail
        )

    nim_rows = "".join(
        f'<tr><td class="mono"><a href="{_e(m["url"])}">{_e(m["id"])}</a></td>'
        f'<td>{_e(m["publisher"])}</td>'
        f'<td>{_mod_tags(m["modalities"])}</td>'
        f'<td>{_avail_tags(m["availability"])}</td>'
        f'<td><span class="tag tier">{_e(TIER_LABELS.get(m["tier"], m["tier"] or "—"))}</span></td></tr>'
        for m in d["nim_models"]
    )

    check_rows = "".join(
        f'<tr><td class="{"ok" if c["ok"] else "fail"}">{"✔" if c["ok"] else "✘"}</td>'
        f'<td>{_e(c["name"])}</td><td class="sub">{_e(c["detail"])}</td></tr>'
        for c in q.get("checks", [])
    )

    ex_rows = "".join(
        f'<tr><td>{_e(x["name"])}</td><td class="num">{x["count"]}</td>'
        f'<td class="num ok">{x["runnable"]}</td>'
        f'<td class="num">{round(100 * x["runnable"] / x["count"], 1) if x["count"] else 0}%</td></tr>'
        for x in nim.get("examples_by_lang", [])
    )

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AI Model Catalog Dashboard — NVIDIA NIM + Multi-Provider</title>
<style>{_CSS}</style></head>
<body>
<header><h1><span class="nv">◢</span> AI Model Catalog Dashboard</h1>{free_badge}
<span class="badge off">generated {_e(d["generated_at"])}</span></header>
<p class="sub">NVIDIA NIM (build.nvidia.com) + OpenRouter · Nous Portal · opencode Zen · Blackbox AI · Vercel AI Gateway —
every catalog fetched from its official source. Served by <span class="mono">catalog_service.py /dashboard</span>,
data from <span class="mono">data/active_nvidia_nim.sqlite3</span>.</p>

<div class="grid kpis">{kpi_html}</div>

<div class="grid cols">
  <div class="panel"><h2>NIM verification tiers <span class="n">(finalize_audit.py)</span></h2>
    {_bars([{"name": t["name"], "label": t["label"], "count": t["count"]} for t in nim.get("tiers", [])])}
    <p class="sub" style="margin-top:8px">working-eligible (live-verified): <b>{nim.get("working", 0)}</b> —
    run <span class="mono">make verify</span> with NVIDIA_API_KEY to populate.</p></div>

  <div class="panel"><h2>NIM modalities <span class="n">({nim.get("active", 0)} models, multi-tag)</span></h2>
    {_bars(nim.get("modalities", []))}</div>

  <div class="panel"><h2>NIM publishers <span class="n">(top 12)</span></h2>
    {_bars(nim.get("publishers", [])[:12])}</div>

  <div class="panel"><h2>NIM operation transports <span class="n">({nim.get("operations", 0)} operations)</span></h2>
    {_bars(nim.get("transports", []))}
    <h2 style="margin-top:14px">Usage examples per language</h2>
    <table><thead><tr><th>language</th><th class="num">stored</th><th class="num">runnable</th><th class="num">%</th></tr></thead>
    <tbody>{ex_rows}</tbody></table></div>

  <div class="panel"><h2>Provider catalogs <span class="n">(official sources)</span></h2>
    <table><thead><tr><th>provider</th><th class="num">models</th><th class="num">free</th><th class="num">free%</th>
    <th class="num">min $/1M in</th><th class="num">max $/1M in</th></tr></thead>
    <tbody>{prov_rows}</tbody></table>
    <p class="sub" style="margin-top:8px">NVIDIA NIM ({nim.get("active", 0)} models) is 100% free to call with an
    NVIDIA API key and is never filtered by FREE_ONLY.</p></div>

  <div class="panel"><h2>Provider fetch health <span class="n">(provider_fetch_runs)</span></h2>
    <table><thead><tr><th>provider</th><th>status</th><th class="num">models</th><th class="num">free</th>
    <th>fetched (UTC)</th><th>official source</th></tr></thead>
    <tbody>{fetch_rows}</tbody></table>
    <h2 style="margin-top:14px">Latest NIM audit run</h2>
    <table><tbody>
    <tr><td>finished</td><td class="mono">{_e((run.get("finished_at") or "—")[:19])}</td></tr>
    <tr><td>Build index total</td><td class="num">{run.get("index_total", "—")}</td></tr>
    <tr><td>active non-deprecated</td><td class="num">{run.get("active_total", "—")}</td></tr>
    <tr><td>page errors</td><td class="num">{run.get("page_errors", "—")}</td></tr>
    <tr><td>NVIDIA key used</td><td>{"yes" if run.get("key_used") else "no (key-less run)"}</td></tr>
    </tbody></table></div>
</div>

<div class="grid cols">
  <div class="panel wide"><h2>Free provider models
    <span class="n">(<span id="freeTable-count">{len(d["free_models"])}</span> of {len(d["free_models"])} —
    what FREE_ONLY exposes besides NIM)</span></h2>
    <input type="search" placeholder="Filter free models… (provider, id, name, endpoint)"
      id="freeSearch" oninput="flt('freeSearch','freeTable')">
    <div class="scroll"><table id="freeTable"><thead><tr><th>provider</th><th>model id</th><th>name</th>
    <th class="num">context</th><th class="num">$/1M in</th><th class="num">$/1M out</th><th>endpoint</th><th>auth env</th></tr></thead>
    <tbody>{free_rows}</tbody></table></div></div>

  <div class="panel wide"><h2>NVIDIA NIM model explorer
    <span class="n">(<span id="nimTable-count">{len(d["nim_models"])}</span> of {len(d["nim_models"])} active models)</span></h2>
    <input type="search" placeholder="Filter NIM models… (id, publisher, modality, tier, availability)"
      id="nimSearch" oninput="flt('nimSearch','nimTable')">
    <div class="scroll"><table id="nimTable"><thead><tr><th>catalog id</th><th>publisher</th>
    <th>modalities</th><th>availability</th><th>tier</th></tr></thead>
    <tbody>{nim_rows}</tbody></table></div></div>

  <div class="panel wide"><h2>Data quality <span class="n">({q.get("passed", 0)}/{q.get("total", 0)} checks passing —
    mirror of validate_project.py)</span></h2>
    <table><thead><tr><th style="width:30px"></th><th>check</th><th>detail</th></tr></thead>
    <tbody>{check_rows}</tbody></table></div>
</div>

<footer>Pipeline: audit_catalog.py build → providers.py → audit_upstreams.py → finalize_audit.py → export → validate ·
MCP server: <span class="mono">python mcp_server.py</span> (stdio) / <span class="mono">--transport http</span> ·
HTTP API: /stats /models /providers /provider-models /dashboard</footer>
<script>{_JS}</script>
</body></html>"""


def generate(database: str, output: str | None = None) -> str:
    db = Q.open_db(database)
    try:
        page = render_html(build_data(db))
    finally:
        db.close()
    if output:
        out = Path(output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page, encoding="utf-8")
    return page


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database", default=Q.DEFAULT_DB)
    p.add_argument("--output", default="exports/dashboard.html")
    a = p.parse_args()
    generate(a.database, a.output)
    print(f"Dashboard written to {a.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
