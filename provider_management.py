#!/usr/bin/env python3
"""
provider_management.py — Provider API key lifecycle management.

Currently supports:
  - OpenRouter MANAGEMENT_KEY (provisioning/management API key)

Management keys CANNOT be used for inference — they are exclusively for
administrative operations: create, list, update, delete, and monitor API keys.

Official docs: https://openrouter.ai/docs/guides/overview/auth/management-api-keys
API reference: https://openrouter.ai/docs/api/api-reference/api-keys

Usage (standalone):
  python provider_management.py openrouter list
  python provider_management.py openrouter create "My Key" --limit 100
  python provider_management.py openrouter delete <hash>
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field, asdict
from typing import Any
from urllib.parse import urljoin

import requests

logger = logging.getLogger("model-fetcher.management")

# ── Registry: supported providers & their management API metadata ──────────

MANAGEMENT_REGISTRY: dict[str, dict[str, Any]] = {
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1/keys",
        "auth_env": "OPENROUTER_MANAGEMENT_KEY",
        "enabled_env": "OPENROUTER_MANAGEMENT_ENABLED",
        "docs": "https://openrouter.ai/docs/guides/overview/auth/management-api-keys",
        "description": "OpenRouter Management API — full CRUD for API keys",
        "supports_rotation": True,
        "supports_limits": True,
        "supports_usage_stats": True,
    },
    # Future providers can be added here:
    # "nvidia": {
    #     "base_url": "https://api.nvcf.nvidia.com/v2/...",
    #     ...
    # },
}

# ── Data models ────────────────────────────────────────────────────────────


@dataclass
class ApiKeyInfo:
    """Normalized API key information from any provider management API."""

    hash: str
    label: str
    name: str
    disabled: bool = False
    limit: float | None = None
    limit_remaining: float | None = None
    limit_reset: str | None = None
    usage: float = 0.0
    usage_daily: float = 0.0
    usage_weekly: float = 0.0
    usage_monthly: float = 0.0
    created_at: str = ""
    updated_at: str = ""
    raw: dict = field(default_factory=dict)

    @classmethod
    def from_openrouter(cls, data: dict) -> "ApiKeyInfo":
        return cls(
            hash=data.get("hash", ""),
            label=data.get("label", ""),
            name=data.get("name", ""),
            disabled=bool(data.get("disabled", False)),
            limit=data.get("limit"),
            limit_remaining=data.get("limit_remaining"),
            limit_reset=data.get("limit_reset"),
            usage=float(data.get("usage", 0)),
            usage_daily=float(data.get("usage_daily", 0)),
            usage_weekly=float(data.get("usage_weekly", 0)),
            usage_monthly=float(data.get("usage_monthly", 0)),
            created_at=data.get("created_at", ""),
            updated_at=data.get("updated_at", ""),
            raw=data,
        )


@dataclass
class ManagementResult:
    """Standardized result for any management operation."""

    success: bool
    provider: str
    operation: str
    data: Any = None
    error: str | None = None
    duration_ms: float = 0.0


# ── Configuration helpers ──────────────────────────────────────────────────


def get_management_key(provider: str = "openrouter") -> str:
    """Get management API key from environment."""
    meta = MANAGEMENT_REGISTRY.get(provider)
    if not meta:
        return ""
    return (os.environ.get(meta["auth_env"]) or "").strip()


def is_management_enabled(provider: str = "openrouter") -> bool:
    """Check if management is enabled for a provider."""
    meta = MANAGEMENT_REGISTRY.get(provider)
    if not meta:
        return False
    flag = (os.environ.get(meta["enabled_env"]) or "no").strip().lower()
    key = get_management_key(provider)
    return flag in ("yes", "true", "1", "y") and bool(key)


def is_provider_supported(provider: str) -> bool:
    """Check if a provider has management support configured."""
    return provider in MANAGEMENT_REGISTRY


def list_supported_providers() -> list[str]:
    """Return list of providers with management support."""
    return list(MANAGEMENT_REGISTRY.keys())


# ── HTTP helpers ───────────────────────────────────────────────────────────


def _mgmt_headers(provider: str) -> dict[str, str]:
    """Build auth headers for management API calls."""
    key = get_management_key(provider)
    if not key:
        raise ValueError(
            f"{MANAGEMENT_REGISTRY[provider]['auth_env']} not configured. "
            f"Set it in .env.local (gitignored)."
        )
    return {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }


def _mgmt_request(
    provider: str,
    method: str,
    path: str = "",
    params: dict | None = None,
    json_body: dict | None = None,
    timeout: int = 30,
) -> requests.Response:
    """Make an authenticated request to a provider's management API."""
    meta = MANAGEMENT_REGISTRY[provider]
    url = urljoin(meta["base_url"].rstrip("/") + "/", path.lstrip("/"))
    headers = _mgmt_headers(provider)

    logger.debug(f"Management request: {method} {url}")

    response = requests.request(
        method=method,
        url=url,
        headers=headers,
        params=params,
        json=json_body,
        timeout=timeout,
    )
    return response


# ── OpenRouter Management Operations ───────────────────────────────────────


def openrouter_list_keys(offset: int = 0, timeout: int = 30) -> ManagementResult:
    """List the most recent API keys (100 per page)."""
    start = time.monotonic()
    provider = "openrouter"

    if not is_management_enabled(provider):
        return ManagementResult(
            success=False, provider=provider, operation="list_keys",
            error="OpenRouter management not enabled. Set OPENROUTER_MANAGEMENT_ENABLED=yes "
                  "and configure OPENROUTER_MANAGEMENT_KEY in .env.local",
            duration_ms=(time.monotonic() - start) * 1000,
        )

    try:
        resp = _mgmt_request(provider, "GET", params={"offset": offset} if offset else None, timeout=timeout)
        if resp.status_code != 200:
            return ManagementResult(
                success=False, provider=provider, operation="list_keys",
                error=f"HTTP {resp.status_code}: {resp.text[:500]}",
                duration_ms=(time.monotonic() - start) * 1000,
            )
        data = resp.json()
        keys_data = data.get("data", [])
        keys = [ApiKeyInfo.from_openrouter(k) for k in keys_data]
        total = data.get("total_count", len(keys))

        result_data = {
            "keys": [asdict(k) for k in keys],
            "total": total,
            "offset": offset,
            "returned": len(keys),
        }
        logger.info(f"openrouter: listed {len(keys)} keys (offset={offset})")
        return ManagementResult(
            success=True, provider=provider, operation="list_keys",
            data=result_data, duration_ms=(time.monotonic() - start) * 1000,
        )
    except Exception as e:
        logger.error(f"openrouter: list_keys failed: {e}")
        return ManagementResult(
            success=False, provider=provider, operation="list_keys",
            error=str(e), duration_ms=(time.monotonic() - start) * 1000,
        )


def openrouter_create_key(
    name: str,
    limit: float | None = None,
    timeout: int = 30,
) -> ManagementResult:
    """Create a new API key.

    Args:
        name: Human-readable name for the key.
        limit: Optional credit limit (USD). When the limit is reached, the key
               is automatically disabled.

    Returns:
        ManagementResult with the created key (plaintext key returned only once).
    """
    start = time.monotonic()
    provider = "openrouter"

    if not is_management_enabled(provider):
        return ManagementResult(
            success=False, provider=provider, operation="create_key",
            error="OpenRouter management not enabled.",
            duration_ms=(time.monotonic() - start) * 1000,
        )

    payload: dict[str, Any] = {"name": name}
    if limit is not None:
        payload["limit"] = limit

    try:
        resp = _mgmt_request(provider, "POST", json_body=payload, timeout=timeout)

        if resp.status_code not in (200, 201):
            return ManagementResult(
                success=False, provider=provider, operation="create_key",
                error=f"HTTP {resp.status_code}: {resp.text[:500]}",
                duration_ms=(time.monotonic() - start) * 1000,
            )

        data = resp.json()
        key_data = data.get("data", data)
        logger.info(f"openrouter: created key '{name}' (limit={limit})")
        return ManagementResult(
            success=True, provider=provider, operation="create_key",
            data={
                "key": key_data.get("key", "(not returned)"),
                "hash": key_data.get("hash", ""),
                "name": key_data.get("name", name),
                "label": key_data.get("label", ""),
                "limit": key_data.get("limit"),
                "warning": "The plaintext key is returned only once. Store it securely.",
            },
            duration_ms=(time.monotonic() - start) * 1000,
        )
    except Exception as e:
        logger.error(f"openrouter: create_key failed: {e}")
        return ManagementResult(
            success=False, provider=provider, operation="create_key",
            error=str(e), duration_ms=(time.monotonic() - start) * 1000,
        )


def openrouter_get_key(key_hash: str, timeout: int = 30) -> ManagementResult:
    """Get details for a specific API key by its hash."""
    start = time.monotonic()
    provider = "openrouter"

    if not is_management_enabled(provider):
        return ManagementResult(
            success=False, provider=provider, operation="get_key",
            error="OpenRouter management not enabled.",
            duration_ms=(time.monotonic() - start) * 1000,
        )

    try:
        resp = _mgmt_request(provider, "GET", path=key_hash, timeout=timeout)

        if resp.status_code != 200:
            return ManagementResult(
                success=False, provider=provider, operation="get_key",
                error=f"HTTP {resp.status_code}: {resp.text[:500]}",
                duration_ms=(time.monotonic() - start) * 1000,
            )

        data = resp.json()
        key_info = ApiKeyInfo.from_openrouter(data.get("data", data))
        logger.info(f"openrouter: got key {key_hash[:16]}...")
        return ManagementResult(
            success=True, provider=provider, operation="get_key",
            data=asdict(key_info),
            duration_ms=(time.monotonic() - start) * 1000,
        )
    except Exception as e:
        logger.error(f"openrouter: get_key failed: {e}")
        return ManagementResult(
            success=False, provider=provider, operation="get_key",
            error=str(e), duration_ms=(time.monotonic() - start) * 1000,
        )


def openrouter_update_key(
    key_hash: str,
    name: str | None = None,
    disabled: bool | None = None,
    include_byok_in_limit: bool | None = None,
    limit_reset: str | None = None,
    timeout: int = 30,
) -> ManagementResult:
    """Update an API key's properties.

    Args:
        key_hash: The hash of the key to update.
        name: New name for the key.
        disabled: Set to True to disable, False to enable, None to leave as-is.
        include_byok_in_limit: Whether BYOK usage counts toward the credit limit.
        limit_reset: Limit reset frequency: 'daily', 'weekly', 'monthly', or None.

    Returns:
        ManagementResult with updated key info.
    """
    start = time.monotonic()
    provider = "openrouter"

    if not is_management_enabled(provider):
        return ManagementResult(
            success=False, provider=provider, operation="update_key",
            error="OpenRouter management not enabled.",
            duration_ms=(time.monotonic() - start) * 1000,
        )

    payload: dict[str, Any] = {}
    if name is not None:
        payload["name"] = name
    if disabled is not None:
        payload["disabled"] = disabled
    if include_byok_in_limit is not None:
        payload["include_byok_in_limit"] = include_byok_in_limit
    if limit_reset is not None:
        payload["limit_reset"] = limit_reset

    if not payload:
        return ManagementResult(
            success=False, provider=provider, operation="update_key",
            error="No fields to update. Provide at least one of: name, disabled, "
                  "include_byok_in_limit, limit_reset",
            duration_ms=(time.monotonic() - start) * 1000,
        )

    try:
        resp = _mgmt_request(provider, "PATCH", path=key_hash, json_body=payload, timeout=timeout)

        if resp.status_code not in (200, 204):
            return ManagementResult(
                success=False, provider=provider, operation="update_key",
                error=f"HTTP {resp.status_code}: {resp.text[:500]}",
                duration_ms=(time.monotonic() - start) * 1000,
            )

        logger.info(f"openrouter: updated key {key_hash[:16]}...")
        return ManagementResult(
            success=True, provider=provider, operation="update_key",
            data={"hash": key_hash, "updated_fields": list(payload.keys())},
            duration_ms=(time.monotonic() - start) * 1000,
        )
    except Exception as e:
        logger.error(f"openrouter: update_key failed: {e}")
        return ManagementResult(
            success=False, provider=provider, operation="update_key",
            error=str(e), duration_ms=(time.monotonic() - start) * 1000,
        )


def openrouter_delete_key(key_hash: str, timeout: int = 30) -> ManagementResult:
    """Delete an API key by its hash.

    Warning: This action is irreversible. The key will immediately stop working.
    """
    start = time.monotonic()
    provider = "openrouter"

    if not is_management_enabled(provider):
        return ManagementResult(
            success=False, provider=provider, operation="delete_key",
            error="OpenRouter management not enabled.",
            duration_ms=(time.monotonic() - start) * 1000,
        )

    try:
        resp = _mgmt_request(provider, "DELETE", path=key_hash, timeout=timeout)

        if resp.status_code not in (200, 204):
            return ManagementResult(
                success=False, provider=provider, operation="delete_key",
                error=f"HTTP {resp.status_code}: {resp.text[:500]}",
                duration_ms=(time.monotonic() - start) * 1000,
            )

        logger.warning(f"openrouter: deleted key {key_hash[:16]}...")
        return ManagementResult(
            success=True, provider=provider, operation="delete_key",
            data={"hash": key_hash, "deleted": True},
            duration_ms=(time.monotonic() - start) * 1000,
        )
    except Exception as e:
        logger.error(f"openrouter: delete_key failed: {e}")
        return ManagementResult(
            success=False, provider=provider, operation="delete_key",
            error=str(e), duration_ms=(time.monotonic() - start) * 1000,
        )


def openrouter_key_usage(timeout: int = 30) -> ManagementResult:
    """Get aggregated usage statistics for all keys."""
    start = time.monotonic()
    provider = "openrouter"

    list_result = openrouter_list_keys(offset=0, timeout=timeout)
    if not list_result.success:
        return list_result

    keys_data = list_result.data.get("keys", [])
    keys = [ApiKeyInfo(**k) if isinstance(k, dict) else k for k in keys_data]

    total_limit = sum(k.limit or 0 for k in keys)
    total_usage = sum(k.usage for k in keys)
    near_limit = [
        {
            "name": k.name,
            "hash": k.hash[:16] + "...",
            "usage": k.usage,
            "limit": k.limit,
            "remaining": k.limit_remaining,
            "usage_pct": round((k.usage / k.limit * 100), 1) if k.limit and k.limit > 0 else 0,
        }
        for k in keys
        if k.limit and k.limit > 0 and k.limit_remaining is not None
        and k.limit_remaining < k.limit * 0.1  # within 10% of limit
    ]

    result = ManagementResult(
        success=True, provider=provider, operation="key_usage",
        data={
            "total_keys": len(keys),
            "active_keys": sum(1 for k in keys if not k.disabled),
            "disabled_keys": sum(1 for k in keys if k.disabled),
            "total_usage": total_usage,
            "total_limit": total_limit,
            "limit_remaining_total": total_limit - total_usage if total_limit > 0 else None,
            "keys_near_limit": near_limit,
            "keys_near_limit_count": len(near_limit),
        },
        duration_ms=(time.monotonic() - start) * 1000,
    )
    logger.info(f"openrouter: usage stats — {result.data['active_keys']} active, "
                f"{result.data['keys_near_limit_count']} near limit")
    return result


def openrouter_rotate_key(
    old_key_hash: str,
    new_name: str | None = None,
    new_limit: float | None = None,
    timeout: int = 30,
) -> ManagementResult:
    """Zero-downtime key rotation: create new key, return both old hash + new info.

    The caller must:
    1. Deploy the new key to applications.
    2. Verify the new key works.
    3. Delete the old key via openrouter_delete_key().

    Both keys remain valid during the transition.
    """
    start = time.monotonic()
    provider = "openrouter"

    if not is_management_enabled(provider):
        return ManagementResult(
            success=False, provider=provider, operation="rotate_key",
            error="OpenRouter management not enabled.",
            duration_ms=(time.monotonic() - start) * 1000,
        )

    # Get old key info for name/defaults
    get_result = openrouter_get_key(old_key_hash, timeout=timeout)
    old_info = get_result.data if get_result.success else {}

    # Create new key
    create_result = openrouter_create_key(
        name=new_name or old_info.get("name", f"rotated-key-{int(time.time())}"),
        limit=new_limit if new_limit is not None else old_info.get("limit"),
        timeout=timeout,
    )

    if not create_result.success:
        return create_result

    return ManagementResult(
        success=True, provider=provider, operation="rotate_key",
        data={
            "new_key": create_result.data,
            "old_key_hash": old_key_hash,
            "message": "New key created. Deploy it to your applications, verify it works, "
                       "then delete the old key with openrouter_delete_key().",
            "warning": "Both keys remain valid during transition. Delete the old key after "
                       "all systems have migrated.",
        },
        duration_ms=(time.monotonic() - start) * 1000,
    )


# ── Generic Provider Key Status ────────────────────────────────────────────


def get_provider_keys_status(provider: str | None = None) -> dict[str, Any]:
    """Get key configuration status for all or a specific provider.

    Returns which API keys are configured (from environment) and whether
    management is enabled (from MANAGEMENT_KEY).
    """
    result: dict[str, Any] = {}

    providers_to_check = [provider] if provider else list(MANAGEMENT_REGISTRY.keys())

    for prov in providers_to_check:
        meta = MANAGEMENT_REGISTRY.get(prov)
        if not meta:
            continue

        # Check for inference API keys
        inference_keys = []
        for key, val in sorted(os.environ.items()):
            if key.upper().startswith(prov.upper() + "_API_KEY") and val and len(val.strip()) > 10:
                inference_keys.append(key)

        # Check management key
        mgmt_key = get_management_key(prov)
        mgmt_enabled = is_management_enabled(prov)

        result[prov] = {
            "inference_keys_configured": len(inference_keys),
            "inference_key_names": inference_keys,
            "management_configured": bool(mgmt_key),
            "management_enabled": mgmt_enabled,
            "has_any_keys": len(inference_keys) > 0 or mgmt_enabled,
        }

    return result


# ── CLI entry point ────────────────────────────────────────────────────────


def main() -> int:
    """CLI for provider management operations."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Provider API Key Management CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python provider_management.py openrouter list
  python provider_management.py openrouter create "Production Key" --limit 100
  python provider_management.py openrouter get <hash>
  python provider_management.py openrouter update <hash> --name "New Name" --disabled
  python provider_management.py openrouter delete <hash>
  python provider_management.py openrouter usage
  python provider_management.py openrouter rotate <hash>
  python provider_management.py status
        """,
    )

    parser.add_argument("provider", nargs="?", default="openrouter",
                        help=f"Provider name. Supported: {', '.join(MANAGEMENT_REGISTRY)}")
    parser.add_argument("action", nargs="?", default="list",
                        choices=["list", "create", "get", "update", "delete", "usage", "rotate", "status"],
                        help="Management action to perform")
    parser.add_argument("identifier", nargs="?", default="",
                        help="Key hash (for get/update/delete/rotate) or key name (for create)")
    parser.add_argument("--limit", type=float, default=None, help="Credit limit (for create)")
    parser.add_argument("--name", default=None, help="New name (for update)")
    parser.add_argument("--disabled", action="store_true", default=None,
                        help="Disable key (for update)")
    parser.add_argument("--enabled", action="store_true", default=None,
                        help="Enable key (for update)")
    parser.add_argument("--limit-reset", default=None,
                        choices=["daily", "weekly", "monthly"],
                        help="Limit reset frequency (for update)")
    parser.add_argument("--offset", type=int, default=0, help="Pagination offset (for list)")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")

    args = parser.parse_args()

    # Setup basic logging
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")

    try:
        if args.action == "status":
            result = get_provider_keys_status()
        elif args.action == "list":
            result = openrouter_list_keys(offset=args.offset)
        elif args.action == "create":
            name = args.identifier or f"cli-created-{int(time.time())}"
            result = openrouter_create_key(name=name, limit=args.limit)
        elif args.action == "get":
            if not args.identifier:
                raise SystemExit("Error: key hash required for 'get' action")
            result = openrouter_get_key(key_hash=args.identifier)
        elif args.action == "update":
            if not args.identifier:
                raise SystemExit("Error: key hash required for 'update' action")
            disabled = None
            if args.disabled:
                disabled = True
            elif args.enabled:
                disabled = False
            result = openrouter_update_key(
                key_hash=args.identifier,
                name=args.name,
                disabled=disabled,
                limit_reset=args.limit_reset,
            )
        elif args.action == "delete":
            if not args.identifier:
                raise SystemExit("Error: key hash required for 'delete' action")
            confirm = input(f"WARNING: This will permanently delete key {args.identifier[:16]}... "
                            f"Are you sure? (yes/no): ")
            if confirm.lower() != "yes":
                print("Aborted.")
                return 1
            result = openrouter_delete_key(key_hash=args.identifier)
        elif args.action == "usage":
            result = openrouter_key_usage()
        elif args.action == "rotate":
            if not args.identifier:
                raise SystemExit("Error: old key hash required for 'rotate' action")
            result = openrouter_rotate_key(
                old_key_hash=args.identifier,
                new_name=args.name,
                new_limit=args.limit,
            )
        else:
            raise SystemExit(f"Unknown action: {args.action}")

        if args.json:
            print(json.dumps(asdict(result) if hasattr(result, '__dataclass_fields__') else result,
                           indent=2, default=str))
        else:
            if hasattr(result, 'success'):
                status = "✅" if result.success else "❌"
                print(f"\n{status} {result.provider}:{result.operation} ({result.duration_ms:.0f}ms)")
                if result.success and result.data:
                    print(json.dumps(result.data, indent=2, default=str))
                if result.error:
                    print(f"Error: {result.error}")
            else:
                print(json.dumps(result, indent=2, default=str))

        # result can be ManagementResult (dataclass) or dict
        if isinstance(result, ManagementResult):
            exit_code = 0 if result.success else 1
        elif isinstance(result, dict):
            exit_code = 0 if result.get('success', True) else 1
        else:
            exit_code = 0 if getattr(result, 'success', True) else 1
        return exit_code

    except KeyboardInterrupt:
        print("\nAborted.")
        return 1
    except Exception as e:
        print(f"Error: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
