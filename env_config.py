#!/usr/bin/env python3
"""Tiny .env loader + typed accessors for pipeline/server configuration.

No third-party dependency: the format supported is the common subset
(KEY=VALUE lines, optional 'export ' prefix, #-comments, single/double quoted
values). Real environment variables always win over .env file values.

Recognized variables (all optional):
  FREE_ONLY            yes/no (default no). When yes, every model listing from
                       paid-capable providers (openrouter, opencode, nous,
                       blackbox, vercel) is filtered to free models only.
                       NVIDIA NIM models are always included: the NIM hosted
                       catalog is 100% free to call with an NVIDIA API key.
  NVIDIA_API_KEY       enables NIM live verification / gateway ingest.
  OPENROUTER_API_KEY   only needed to call OpenRouter, not to list models.
  NOUS_API_KEY         only needed to call Nous Portal, not to list models.
  OPENCODE_API_KEY     only needed to call opencode Zen, not to list models.
  BLACKBOX_API_KEY     optional; enables live /v1/models listing (docs pricing
                       page is used otherwise).
  AI_GATEWAY_API_KEY   only needed to call Vercel AI Gateway, not to list.
"""
from __future__ import annotations

import os
from pathlib import Path

_TRUTHY = {"1", "true", "yes", "on", "y"}


def load_dotenv(path: str | os.PathLike | None = None, *, override: bool = False) -> dict:
    """Load KEY=VALUE pairs from a .env file into os.environ.

    Returns the parsed mapping. Existing environment variables are kept
    unless ``override`` is True. Missing file is not an error.
    """
    p = Path(path) if path else Path(__file__).parent / ".env"
    parsed: dict[str, str] = {}
    if not p.is_file():
        return parsed
    for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        else:
            # strip trailing inline comment for unquoted values
            if " #" in value:
                value = value.split(" #", 1)[0].rstrip()
        if not key:
            continue
        parsed[key] = value
        if override or key not in os.environ:
            os.environ[key] = value
    return parsed


def env_flag(name: str, default: bool = False) -> bool:
    """Interpret an environment variable as a boolean flag."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in _TRUTHY


def free_only() -> bool:
    """True when FREE_ONLY is enabled (via environment or .env)."""
    return env_flag("FREE_ONLY", False)


# Load the repo-root .env then .env.local once on import so every entry point
# (MCP server, HTTP service, fetchers) sees the same configuration. .env is
# tracked (flags only, no secrets); .env.local is gitignored and holds keys.
# Real environment variables always win; .env.local wins over .env.
load_dotenv(Path(__file__).parent / ".env")
load_dotenv(Path(__file__).parent / ".env.local")
