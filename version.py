#!/usr/bin/env python3
"""Single source of truth for the project version.

Bump on every release; CHANGELOG.md documents what changed. Exposed by:
  - HTTP:  GET /version  and the `catalog_info` HTTP headers
  - MCP:   server instructions / get_stats
  - CLI:   python version.py
"""
__version__ = "2.3.0"           # enterprise hardening round 2 (correlation, CMP, dispatch)
APP_NAME = "model-fetcher"      # fka "ai-model-catalog" — renamed for multi-provider identity

if __name__ == "__main__":
    print(__version__)
