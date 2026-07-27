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
