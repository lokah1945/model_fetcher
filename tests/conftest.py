"""Shared pytest configuration: make the repo root importable from tests/.

Keeps the test suite free of network/API-key dependencies so it runs fast and
deterministically in CI. Pure-function unit tests live here; anything that
needs the live build.nvidia.com endpoint is gated behind a marker.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "network: tests that require live network access to build.nvidia.com"
    )
