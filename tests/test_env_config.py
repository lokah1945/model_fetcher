"""Tests for env_config.py — .env parsing and FREE_ONLY semantics."""
import os

import pytest

import env_config as E


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("FREE_ONLY", raising=False)
    monkeypatch.delenv("TEST_DOTENV_KEY", raising=False)


def test_load_dotenv_basic(tmp_path):
    f = tmp_path / ".env"
    f.write_text(
        "# comment\n"
        "TEST_DOTENV_KEY=hello\n"
        "export EXPORTED_KEY=world\n"
        'QUOTED_KEY="with spaces"\n'
        "SINGLE='single'\n"
        "INLINE=value # trailing comment\n"
        "EMPTY=\n"
        "not_a_pair\n"
    )
    parsed = E.load_dotenv(f)
    assert parsed["TEST_DOTENV_KEY"] == "hello"
    assert parsed["EXPORTED_KEY"] == "world"
    assert parsed["QUOTED_KEY"] == "with spaces"
    assert parsed["SINGLE"] == "single"
    assert parsed["INLINE"] == "value"
    assert parsed["EMPTY"] == ""
    assert "not_a_pair" not in parsed
    assert os.environ["TEST_DOTENV_KEY"] == "hello"


def test_load_dotenv_does_not_override_real_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TEST_DOTENV_KEY", "real")
    f = tmp_path / ".env"
    f.write_text("TEST_DOTENV_KEY=file\n")
    E.load_dotenv(f)
    assert os.environ["TEST_DOTENV_KEY"] == "real"
    E.load_dotenv(f, override=True)
    assert os.environ["TEST_DOTENV_KEY"] == "file"


def test_load_dotenv_missing_file_is_ok(tmp_path):
    assert E.load_dotenv(tmp_path / "absent.env") == {}


@pytest.mark.parametrize("value,expected", [
    ("yes", True), ("YES", True), ("true", True), ("1", True), ("on", True), ("y", True),
    ("no", False), ("false", False), ("0", False), ("off", False), ("", False), ("banana", False),
])
def test_env_flag_values(monkeypatch, value, expected):
    monkeypatch.setenv("FREE_ONLY", value)
    assert E.free_only() is expected


def test_free_only_default_off():
    assert E.free_only() is False
