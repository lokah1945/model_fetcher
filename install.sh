#!/usr/bin/env bash
# =============================================================================
# AI Model Catalog — installer & service manager
#
# Usage:
#   ./install.sh --install      install deps + build catalog + start services
#   ./install.sh --start        start MCP server (:MCP_PORT) + JSON API (:PORT)
#   ./install.sh --stop         stop services
#   ./install.sh --restart      restart services
#   ./install.sh --status       show service status + endpoint health
#   ./install.sh --update       refresh catalog data (NIM + providers) + dashboard
#   ./install.sh --logs [n]     tail last n lines of service logs (default 40)
#   ./install.sh --systemd      install systemd units (auto-start on boot; needs sudo/root)
#   ./install.sh --uninstall    stop services + remove venv/runtime files (keeps data/)
#   ./install.sh --help         this help
#
# Configuration comes from .env / .env.local (see .env.example):
#   MCP_PORT (default 9100)  MCP HTTP: /mcp /dashboard /health /ready
#   PORT     (default 8787)  JSON API: /stats /models /metrics ...
#   HOST     (default 127.0.0.1)
# Real environment variables always win over .env values.
# =============================================================================
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

RUN_DIR="$ROOT/.run"
LOG_DIR="$RUN_DIR/logs"
VENV="$ROOT/.venv"
DB="${CATALOG_DB:-data/active_nvidia_nim.sqlite3}"

mkdir -p "$RUN_DIR" "$LOG_DIR"

# ---------------------------------------------------------------- utilities

log()  { printf '\033[1;32m[install]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[install]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[install]\033[0m %s\n' "$*" >&2; exit 1; }

# Load KEY=VALUE pairs from .env then .env.local without clobbering real env.
load_env() {
  for f in "$ROOT/.env" "$ROOT/.env.local"; do
    [ -f "$f" ] || continue
    while IFS= read -r line; do
      line="${line%%#*}"; line="$(echo "$line" | sed 's/^export //;s/^[[:space:]]*//;s/[[:space:]]*$//')"
      [ -z "$line" ] && continue
      case "$line" in *=*) ;; *) continue ;; esac
      key="${line%%=*}"; val="${line#*=}"
      val="${val%\"}"; val="${val#\"}"; val="${val%\'}"; val="${val#\'}"
      # real environment always wins
      if [ -z "${!key+x}" ]; then export "$key=$val"; fi
    done < "$f"
  done
  export MCP_PORT="${MCP_PORT:-9100}"
  export PORT="${PORT:-8787}"
  export HOST="${HOST:-127.0.0.1}"
}

py() {
  if [ -x "$VENV/bin/python" ]; then "$VENV/bin/python" "$@"; else python3 "$@"; fi
}

pid_of() { # pid_of <name>  -> prints pid if alive, else nothing
  local f="$RUN_DIR/$1.pid"
  [ -f "$f" ] || return 0
  local pid; pid="$(cat "$f" 2>/dev/null || true)"
  if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then echo "$pid"; else rm -f "$f"; fi
}

http_code() { # prints 3-digit code; curl already emits 000 on connect failure
  local out
  out="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$1" 2>/dev/null)" || true
  echo "${out:-000}"
}

wait_healthy() { # wait_healthy <url> <seconds>
  local url="$1" deadline=$(( $(date +%s) + ${2:-15} ))
  while [ "$(date +%s)" -lt "$deadline" ]; do
    [ "$(http_code "$url")" = "200" ] && return 0
    sleep 0.5
  done
  return 1
}

# ---------------------------------------------------------------- lifecycle

start_one() { # start_one <name> <logfile> <cmd...>
  local name="$1" logf="$2"; shift 2
  local pid; pid="$(pid_of "$name")"
  if [ -n "$pid" ]; then log "$name already running (pid $pid)"; return 0; fi
  nohup "$@" >>"$logf" 2>&1 &
  echo $! > "$RUN_DIR/$name.pid"
  log "$name started (pid $!)  log: ${logf#$ROOT/}"
}

stop_one() { # stop_one <name>
  local name="$1" pid; pid="$(pid_of "$name")"
  if [ -z "$pid" ]; then log "$name not running"; return 0; fi
  kill "$pid" 2>/dev/null || true
  for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
  kill -0 "$pid" 2>/dev/null && { warn "$name still up; sending SIGKILL"; kill -9 "$pid" 2>/dev/null || true; }
  rm -f "$RUN_DIR/$name.pid"
  log "$name stopped"
}

cmd_start() {
  load_env
  [ -f "$DB" ] || die "catalog DB missing ($DB). Run: ./install.sh --install  (or --update)"
  start_one mcp "$LOG_DIR/mcp.log" \
    "$(command -v "$VENV/bin/python" || command -v python3)" mcp_server.py \
    --transport http --host "$HOST" --port "$MCP_PORT" --database "$DB"
  start_one api "$LOG_DIR/api.log" \
    "$(command -v "$VENV/bin/python" || command -v python3)" catalog_service.py \
    --host "$HOST" --port "$PORT" --database "$DB"
  if wait_healthy "http://$HOST:$MCP_PORT/health" 15; then
    log "MCP server    : http://$HOST:$MCP_PORT/mcp"
    log "Dashboard     : http://$HOST:$MCP_PORT/dashboard"
  else
    warn "MCP server did not become healthy — check: ./install.sh --logs"
  fi
  if wait_healthy "http://$HOST:$PORT/health" 15; then
    log "JSON API      : http://$HOST:$PORT/  (routes list at any 404)"
    log "Metrics       : http://$HOST:$PORT/metrics"
  else
    warn "JSON API did not become healthy — check: ./install.sh --logs"
  fi
}

cmd_stop()    { stop_one mcp; stop_one api; }
cmd_restart() { cmd_stop; cmd_start; }

cmd_status() {
  load_env
  local pid state code
  printf '%-10s %-12s %-8s %s\n' "SERVICE" "STATE" "PID" "ENDPOINT"
  for svc in mcp api; do
    pid="$(pid_of "$svc")"
    if [ "$svc" = "mcp" ]; then
      code="$(http_code "http://$HOST:$MCP_PORT/ready")"
      ep="http://$HOST:$MCP_PORT  (/mcp /dashboard /health /ready) [ready:$code]"
    else
      code="$(http_code "http://$HOST:$PORT/ready")"
      ep="http://$HOST:$PORT  (/stats /models /metrics ...) [ready:$code]"
    fi
    if [ -n "$pid" ]; then state="running"; else state="stopped"; pid="-"; fi
    printf '%-10s %-12s %-8s %s\n' "$svc" "$state" "$pid" "$ep"
  done
  if [ -f "$DB" ]; then
    py - <<PYEOF
import sqlite3
db = sqlite3.connect("$DB")
try:
    nim = db.execute("select count(*) from models").fetchone()[0]
except Exception:
    nim = 0
try:
    prov = db.execute("select count(*), sum(free) from provider_models").fetchone()
except Exception:
    prov = (0, 0)
print(f"catalog    : {nim} NIM models, {prov[0]} provider models ({prov[1] or 0} free)  [$DB]")
PYEOF
  else
    warn "catalog DB missing ($DB) — run: ./install.sh --update"
  fi
}

cmd_logs() {
  local n="${1:-40}"
  for svc in mcp api; do
    echo "===== $svc (last $n lines) ====="
    tail -n "$n" "$LOG_DIR/$svc.log" 2>/dev/null || echo "(no log yet)"
    echo
  done
}

cmd_update() {
  load_env
  log "refreshing catalog data (NIM + 5 providers) ..."
  py audit_catalog.py --database "$DB" build
  py providers.py --database "$DB" --output exports
  py audit_upstreams.py --database "$DB" --output exports >/dev/null
  py finalize_audit.py --database "$DB" --output exports >/dev/null
  py audit_catalog.py --database "$DB" export --output exports >/dev/null
  py export_unified.py --database "$DB" --output unified-output >/dev/null
  py validate_project.py --database "$DB" | tail -3
  py dashboard.py --database "$DB" --output exports/dashboard.html
  log "catalog updated. Restart services to serve fresh data: ./install.sh --restart"
}

cmd_install() {
  load_env
  command -v python3 >/dev/null || die "python3 is required"
  if [ ! -x "$VENV/bin/python" ]; then
    log "creating virtualenv (.venv) ..."
    python3 -m venv "$VENV"
  fi
  log "installing dependencies ..."
  "$VENV/bin/pip" install -q --upgrade pip
  "$VENV/bin/pip" install -q -r requirements.txt -r requirements-dev.txt -r requirements-mcp.txt
  log "running unit tests ..."
  CATALOG_LOG=off "$VENV/bin/python" -m pytest tests/ -q | tail -1
  if [ ! -f "$DB" ]; then
    cmd_update
  else
    log "catalog DB already present ($DB) — skipping build (use --update to refresh)"
  fi
  cmd_start
  log "install complete."
}

cmd_uninstall() {
  cmd_stop
  rm -rf "$VENV" "$RUN_DIR"
  log "removed .venv and .run (data/ and exports/ kept). Delete data/ manually if desired."
}

cmd_systemd() {
  # Generate + install systemd units so services survive reboots and crashes.
  load_env
  command -v systemctl >/dev/null || die "systemd not available on this host"
  local unit_dir="/etc/systemd/system"
  local user_flag=""
  if [ "$(id -u)" -ne 0 ]; then
    # Fall back to user units when not root (no sudo needed).
    unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
    user_flag="--user"
    mkdir -p "$unit_dir"
    warn "not root: installing user units to $unit_dir (needs 'loginctl enable-linger $USER' to survive logout)"
  fi
  local pybin="$VENV/bin/python"
  [ -x "$pybin" ] || pybin="$(command -v python3)"
  local svc_user=""
  [ -z "$user_flag" ] && svc_user="User=$(id -un)"
  local wanted_by="multi-user.target"
  [ -n "$user_flag" ] && wanted_by="default.target"

  cat > "$unit_dir/ai-catalog-mcp.service" <<UNIT
[Unit]
Description=AI Model Catalog - MCP server + dashboard (:$MCP_PORT)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
$svc_user
WorkingDirectory=$ROOT
ExecStart=$pybin $ROOT/mcp_server.py --transport http --host $HOST --port $MCP_PORT --database $ROOT/$DB
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ReadOnlyPaths=$ROOT
PrivateTmp=true

[Install]
WantedBy=$wanted_by
UNIT

  cat > "$unit_dir/ai-catalog-api.service" <<UNIT
[Unit]
Description=AI Model Catalog - JSON API + metrics (:$PORT)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
$svc_user
WorkingDirectory=$ROOT
ExecStart=$pybin $ROOT/catalog_service.py --host $HOST --port $PORT --database $ROOT/$DB
Restart=on-failure
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ReadOnlyPaths=$ROOT
PrivateTmp=true

[Install]
WantedBy=$wanted_by
UNIT

  systemctl $user_flag daemon-reload
  systemctl $user_flag enable ai-catalog-mcp.service ai-catalog-api.service
  log "systemd units installed + enabled in $unit_dir"
  log "start now with: systemctl $user_flag start ai-catalog-mcp ai-catalog-api"
  log "(stop install.sh-managed processes first: ./install.sh --stop)"
}

# ---------------------------------------------------------------- dispatch

case "${1:---help}" in
  --install)   cmd_install ;;
  --start)     cmd_start ;;
  --stop)      cmd_stop ;;
  --restart)   cmd_restart ;;
  --status)    cmd_status ;;
  --update)    cmd_update ;;
  --logs)      cmd_logs "${2:-40}" ;;
  --systemd)   cmd_systemd ;;
  --uninstall) cmd_uninstall ;;
  --help|-h|help)
     sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//' | grep -v '^=*$' ;;
  *)
    die "unknown option: $1 (see ./install.sh --help)" ;;
esac
