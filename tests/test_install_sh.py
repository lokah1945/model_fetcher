"""Tests for install.sh — syntax, help, dispatch, and .env port loading.

These run the script directly (bash) without starting real services:
--status and --logs are safe read-only commands; unknown options must fail.
"""
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SH = str(ROOT / "install.sh")


def run(*args, env=None):
    return subprocess.run(
        ["bash", SH, *args], capture_output=True, text=True, cwd=ROOT, timeout=60, env=env,
    )


def test_syntax_valid():
    r = subprocess.run(["bash", "-n", SH], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_help_lists_all_commands():
    r = run("--help")
    assert r.returncode == 0
    for cmd in ("--install", "--start", "--stop", "--restart", "--status",
                "--update", "--logs", "--uninstall"):
        assert cmd in r.stdout, f"{cmd} missing from help"


def test_unknown_option_fails():
    r = run("--bogus")
    assert r.returncode != 0
    assert "unknown option" in r.stderr


def test_status_reads_env_ports():
    # --status must reflect MCP_PORT/PORT from the tracked .env (9100/8787).
    r = run("--status")
    assert r.returncode == 0
    assert ":9100" in r.stdout
    assert ":8787" in r.stdout


def test_real_env_overrides_dotenv():
    import os
    env = dict(os.environ, MCP_PORT="9555")
    r = run("--status", env=env)
    assert r.returncode == 0
    assert ":9555" in r.stdout
    assert ":9100" not in r.stdout


def test_logs_without_services_is_safe():
    r = run("--logs", "5")
    assert r.returncode == 0
    assert "mcp" in r.stdout and "api" in r.stdout


def test_help_lists_systemd():
    r = run("--help")
    assert "--systemd" in r.stdout


def test_systemd_generates_valid_user_units(tmp_path):
    """--systemd with a fake systemctl must write both unit files with the
    .env ports and enable them (user mode when not root)."""
    import os
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    calls = tmp_path / "calls.log"
    sc = fakebin / "systemctl"
    sc.write_text(f'#!/bin/bash\necho "$@" >> "{calls}"\nexit 0\n')
    sc.chmod(0o755)
    env = dict(
        os.environ,
        PATH=f"{fakebin}:{os.environ['PATH']}",
        XDG_CONFIG_HOME=str(tmp_path / "cfg"),
        HOME=str(tmp_path),
    )
    r = run("--systemd", env=env)
    assert r.returncode == 0, r.stderr
    unit_dir = tmp_path / "cfg" / "systemd" / "user"
    mcp_unit = (unit_dir / "ai-catalog-mcp.service").read_text()
    api_unit = (unit_dir / "ai-catalog-api.service").read_text()
    assert "--port 9100" in mcp_unit and "mcp_server.py" in mcp_unit
    assert "--port 8787" in api_unit and "catalog_service.py" in api_unit
    assert "Restart=on-failure" in mcp_unit
    assert "NoNewPrivileges=true" in mcp_unit
    logged = calls.read_text()
    assert "daemon-reload" in logged and "enable" in logged


def test_update_includes_all_export_steps():
    """Regression (round-4 audit): --update must produce the full export set
    (active-catalog.json + unified-inventory), not just providers/tiers."""
    content = Path(SH).read_text()
    update_body = content.split("cmd_update()", 1)[1].split("cmd_install()", 1)[0]
    assert "audit_catalog.py --database \"$DB\" export" in update_body
    assert "export_unified.py" in update_body
    assert "dashboard.py" in update_body
    assert "validate_project.py" in update_body
