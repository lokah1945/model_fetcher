#!/usr/bin/env python3
"""Tiny .env loader with explicit loading and typed accessors.

No third-party dependency: the format supported is the common subset
(KEY=VALUE lines, optional 'export' prefix with any whitespace, #-comments,
single/double quoted values, multiline quoted values, escaped quotes).
Real environment variables always win over .env file values.
.env.local overrides .env (both only apply for keys not already in real env).

Recognized variables (all optional):
  FREE_ONLY       yes/no (default no). When yes, filter model listings to
                  free models only. NVIDIA NIM models are always included.
  NVIDIA_API_KEY  enables NIM live verification / gateway ingest.

Loading is EXPLICIT: call load_dotenv() or load_dotenv_all() to load files.
No import-time side effects.
"""
from __future__ import annotations

import os
import re
import stat
import warnings
from pathlib import Path
from typing import Iterator

_TRUTHY = {"1", "true", "yes", "on", "y"}

# Regex to detect a new KEY=VALUE line (for breaking out of unclosed multiline)
_NEW_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\s*=")


def _strip_bom(text: str) -> str:
    """Remove UTF-8 BOM if present."""
    return text.removeprefix("\ufeff")


def _warn_permissions(path: Path) -> None:
    """Warn if .env.local has overly permissive permissions."""
    try:
        mode = path.stat().st_mode
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            warnings.warn(
                f"{path} has overly permissive permissions ({oct(mode & 0o777)}); "
                f"consider chmod 600",
                UserWarning,
                stacklevel=3,
            )
    except OSError:
        pass


def _check_symlink(path: Path) -> bool:
    """Check if path is a symlink and warn. Returns True if symlink."""
    try:
        if path.is_symlink():
            warnings.warn(
                f"{path} is a symlink; refusing to load for security",
                UserWarning,
                stacklevel=3,
            )
            return True
    except OSError:
        pass
    return False


def _warn_permissions(path: Path) -> None:
    """Warn if .env.local has overly permissive permissions."""
    try:
        mode = path.stat().st_mode
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            warnings.warn(
                f"{path} has overly permissive permissions ({oct(mode & 0o777)}); "
                f"consider chmod 600",
                UserWarning,
                stacklevel=3,
            )
    except OSError:
        pass


def _looks_like_new_key(content: str, pos: int) -> bool:
    """Check if content at pos looks like a new KEY=VALUE line."""
    # Skip whitespace
    while pos < len(content) and content[pos].isspace():
        pos += 1
    # Check for KEY= pattern
    match = _NEW_KEY_PATTERN.match(content[pos:])
    return match is not None


def _has_unclosed_quote_ahead(content: str, pos: int, quote: str) -> bool:
    """Check if there's an unclosed quote ahead in the content."""
    # Look for the next quote of the same type
    while pos < len(content):
        if content[pos] == quote:
            return True
        pos += 1
    return False


def _is_closing_quote(content: str, pos: int, quote: str) -> bool:
    """Check if a quote at position is a closing quote."""
    if pos + 1 >= len(content):
        return True  # At end of string
    next_char = content[pos + 1]
    if next_char in (' ', '\t', '#', '\0'):
        return True
    if next_char in ('\n', '\r'):
        # Quote followed by newline - check if there's another quote of same type ahead
        # If there is, this is not the final closing quote
        next_pos = pos + 2 if next_char == '\r' and pos + 2 < len(content) and content[pos + 2] == '\n' else pos + 1
        if _has_unclosed_quote_ahead(content, next_pos, content[pos]):
            return False  # There's another quote ahead, this isn't the final one
        return not _looks_like_new_key(content, next_pos)
    return False


def _parse_env_content(content: str) -> dict[str, str]:
    """Parse .env content with support for quotes, multiline, escapes, comments."""
    content = _strip_bom(content)
    parsed: dict[str, str] = {}

    # State machine for parsing
    i = 0
    n = len(content)
    while i < n:
        # Skip whitespace and comments
        while i < n and content[i].isspace():
            i += 1
        if i >= n:
            break
        if content[i] == '#':
            while i < n and content[i] != '\n':
                i += 1
            continue

        # Handle export prefix
        if content.startswith('export', i):
            i += 6
            while i < n and content[i].isspace():
                i += 1

        # Parse key
        key_start = i
        while i < n and (content[i].isalnum() or content[i] == '_'):
            i += 1
        key = content[key_start:i]
        if not key:
            # Skip invalid line
            while i < n and content[i] != '\n':
                i += 1
            continue

        # Skip whitespace and =
        while i < n and content[i].isspace():
            i += 1
        if i >= n or content[i] != '=':
            while i < n and content[i] != '\n':
                i += 1
            continue
        i += 1  # skip =

        # Skip whitespace after =
        while i < n and content[i].isspace():
            i += 1

        # Parse value (may be quoted)
        if i < n and content[i] in ('"', "'"):
            quote = content[i]
            i += 1
            value_parts = []
            while i < n:
                if content[i] == '\\' and i + 1 < n:
                    # Escape sequence - only handle quote and backslash escapes
                    next_char = content[i + 1]
                    if next_char in ('"', "'", '\\'):
                        value_parts.append(next_char)
                    else:
                        # Not a recognized escape - keep as literal
                        value_parts.append('\\')
                        value_parts.append(content[i + 1])
                    i += 2
                elif content[i] == quote:
                    # Check if this is a closing quote
                    if _is_closing_quote(content, i, quote):
                        i += 1
                        break
                    else:
                        # Quote inside value - treat as literal
                        value_parts.append(quote)
                        i += 1
                elif content[i] == '\n':
                    value_parts.append('\n')
                    i += 1
                else:
                    value_parts.append(content[i])
                    i += 1
            value = ''.join(value_parts)
        else:
            # Unquoted value - read until newline or comment
            value_parts = []
            while i < n:
                if content[i] == ' ' and i + 1 < n and content[i + 1] == '#':
                    # Inline comment
                    break
                if content[i] == '\n':
                    break
                value_parts.append(content[i])
                i += 1
            value = ''.join(value_parts).rstrip()

        parsed[key] = value

        # Skip to next line
        while i < n and content[i] != '\n':
            i += 1
        if i < n and content[i] == '\n':
            i += 1

    return parsed


def _read_env_file(path: Path) -> dict[str, str]:
    """Read and parse a .env file. Returns empty dict if symlink."""
    if not path.is_file():
        return {}
    if _check_symlink(path):
        return {}  # Refuse to load symlinks
    try:
        content = path.read_text(encoding="utf-8", errors="strict")
    except UnicodeDecodeError as e:
        raise ValueError(f"invalid UTF-8: {e}") from e
    return _parse_env_content(content)


def load_dotenv(path: str | os.PathLike | None = None, *, override: bool = False) -> dict:
    """Load KEY=VALUE pairs from a .env file into os.environ.

    Args:
        path: Path to .env file (default: .env in same directory as this module)
        override: If True, overwrite existing environment variables

    Returns:
        Dict of parsed key-value pairs (with values redacted as '***')

    Note:
        Real environment variables always win unless override=True.
        Symlinks are refused for security.
    """
    p = Path(path) if path else Path(__file__).parent / ".env"
    _warn_permissions(p)
    parsed = _read_env_file(p)

    for key, value in parsed.items():
        if key not in os.environ or override:
            os.environ[key] = value

    # Return redacted mapping
    return {k: "***" for k in parsed}


def load_dotenv_all(directory: str | os.PathLike = ".", env_file: str = ".env", local_file: str = ".env.local") -> dict:
    """Load .env then .env.local from a directory with correct precedence.

    Precedence (highest to lowest):
    1. Real environment variables (never overwritten)
    2. .env.local (overrides .env for keys not in real env)
    3. .env (base defaults)

    Args:
        directory: Directory containing .env and .env.local files
        env_file: Base .env filename (default: .env)
        local_file: Override .env.local filename (default: .env.local)

    Returns:
        Combined redacted mapping
    """
    dir_path = Path(directory)
    env_path = dir_path / env_file
    local_path = dir_path / local_file

    _warn_permissions(env_path)
    _warn_permissions(local_path)

    parsed_env = _read_env_file(env_path)
    parsed_local = _read_env_file(local_path)

    # Merge: .env.local overrides .env
    all_parsed = {**parsed_env, **parsed_local}

    for key, value in all_parsed.items():
        if key not in os.environ:
            os.environ[key] = value

    # Return redacted mapping
    return {k: "***" for k in all_parsed}


def env_flag(name: str, default: bool = False) -> bool:
    """Read a boolean flag from environment."""
    val = os.environ.get(name, "").strip().lower()
    if not val:
        return default
    return val in _TRUTHY


def free_only() -> bool:
    """Check if FREE_ONLY mode is enabled."""
    return env_flag("FREE_ONLY", False)


# Backward compatibility
def getenv(key: str, default: str | None = None) -> str | None:
    """Get environment variable (wrapper for os.environ.get)."""
    return os.environ.get(key, default)
