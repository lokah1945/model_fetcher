#!/usr/bin/env python3
"""Single source of truth for the project version.

Bump on every release; CHANGELOG.md documents what changed. Exposed by:
  - HTTP:  GET /version  and the `catalog_info` HTTP headers
  - MCP:   server instructions / get_stats
  - CLI:   python version.py
"""
__version__ = "2.0.0"
APP_NAME = "ai-model-catalog"

if __name__ == "__main__":
    print(__version__)
