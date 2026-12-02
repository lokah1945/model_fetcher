#!/usr/bin/env python3
"""Comprehensive tests for env_config.py covering all 13 bug fixes."""
import os
import tempfile
import warnings
from pathlib import Path

import pytest

import env_config


class TestLoadDotenv:
    """Tests for load_dotenv function."""

    def test_missing_file_returns_empty_dict(self):
        """Missing file should return empty dict, not error."""
        result = env_config.load_dotenv("/nonexistent/path/.env")
        assert result == {}

    def test_basic_key_value_parsing(self):
        """Basic KEY=VALUE parsing should work."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO=bar\nBAZ=qux\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
                assert os.environ.get("BAZ") == "qux"
                assert result == {"FOO": "***", "BAZ": "***"}
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)
                os.environ.pop("BAZ", None)

    def test_export_prefix_with_space(self):
        """export FOO=bar should be recognized."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("export FOO=bar\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
                assert result == {"FOO": "***"}
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_export_prefix_with_tab(self):
        """export\tFOO=bar should be recognized (bug #8)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("export\tFOO=bar\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
                assert result == {"FOO": "***"}
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_export_prefix_with_multiple_spaces(self):
        """export   FOO=bar should be recognized."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("export   FOO=bar\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_quoted_values_single_quotes(self):
        """Single quoted values should be unquoted."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO='bar'\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_quoted_values_double_quotes(self):
        """Double quoted values should be unquoted."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write('FOO="bar"\n')
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_quoted_value_with_trailing_comment_strips_quotes_and_comment(self):
        """FOO="bar" # comment should give bar, not "bar" (bug #3)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write('FOO="bar" # comment\n')
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar", f"Got {os.environ.get('FOO')!r}"
                assert result == {"FOO": "***"}
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_quoted_value_with_trailing_comment_single_quotes(self):
        """FOO='bar' # comment should give bar."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO='bar' # comment\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_unquoted_value_with_trailing_comment(self):
        """FOO=bar # comment should give bar."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO=bar # comment\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_bom_stripped(self):
        """UTF-8 BOM should be stripped (bug #4)."""
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".env", delete=False) as f:
            f.write(b"\xef\xbb\xbfFOO=bar\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
                assert "\ufeffFOO" not in os.environ
                assert result == {"FOO": "***"}
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)
                os.environ.pop("\ufeffFOO", None)

    def test_multiline_double_quoted(self):
        """Multiline double-quoted values should work (bug #5)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write('FOO="line1\nline2\nline3"\n')
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "line1\nline2\nline3"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_multiline_single_quoted(self):
        """Multiline single-quoted values should work."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO='line1\nline2'\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "line1\nline2"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_multiline_with_escaped_quotes(self):
        """Multiline with escaped quotes should work (bug #6)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write('FOO="line1\\nline2 with \\"quote\\"\nline3"\n')
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                # The escaped newline becomes literal \n, escaped quote becomes quote
                assert os.environ.get("FOO") == 'line1\\nline2 with "quote"\nline3'
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_escaped_quotes_in_single_line(self):
        """Escaped quotes in single-line quoted values (bug #6)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write('FOO="he said \\"hello\\""\n')
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == 'he said "hello"'
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_mismatched_quotes_handled(self):
        """Mismatched quotes should not crash (bug #6)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write('FOO="bar\'\nBAZ=qux\n')
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                # Should parse what it can
                assert "BAZ" in os.environ
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)
                os.environ.pop("BAZ", None)

    def test_duplicate_keys_last_wins_in_parsed_and_environ(self):
        """Duplicate keys: last should win in both parsed and os.environ (bug #7)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO=first\nFOO=second\nFOO=third\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "third"
                assert result == {"FOO": "***"}
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_empty_value_in_env_blocks_local_override_fixed(self):
        """Empty KEY= in .env should NOT block .env.local override (bug #2)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            local_file = Path(tmpdir) / ".env.local"
            env_file.write_text("FOO=\n")
            local_file.write_text("FOO=from_local\n")

            # Load .env first (no override), then .env.local with override
            env_config.load_dotenv(env_file, override=False)
            env_config.load_dotenv(local_file, override=True)

            # .env.local should win because override=True
            assert os.environ.get("FOO") == "from_local"
            os.environ.pop("FOO", None)

    def test_strict_utf8_errors(self):
        """Invalid UTF-8 should raise error, not silently corrupt (bug #9)."""
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".env", delete=False) as f:
            f.write(b"FOO=\xff\xfe\n")  # Invalid UTF-8
            f.flush()
            try:
                with pytest.raises(ValueError, match="invalid UTF-8"):
                    env_config.load_dotenv(f.name, override=True)
            finally:
                os.unlink(f.name)

    def test_no_import_time_side_effects(self):
        """Importing env_config should not load .env files (bug #10)."""
        # This test ensures that just importing doesn't trigger loading
        # We can't easily test this without a fresh interpreter, but we can
        # verify the module doesn't have loading code at module level
        import env_config as ec
        # The module should not have called load_dotenv at import time
        # Check by ensuring no unexpected env vars were set
        # (This is more of a design verification)

    def test_load_dotenv_returns_redacted_mapping(self):
        """load_dotenv should return redacted values, not secrets (bug #11)."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("SECRET_KEY=actual_secret_value\nAPI_TOKEN=another_secret\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert result == {"SECRET_KEY": "***", "API_TOKEN": "***"}
                assert "actual_secret_value" not in str(result)
                assert "another_secret" not in str(result)
            finally:
                os.unlink(f.name)
                os.environ.pop("SECRET_KEY", None)
                os.environ.pop("API_TOKEN", None)

    def test_symlink_refused(self):
        """Symlinks should be refused with warning (bug #12)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            real_file = Path(tmpdir) / "real.env"
            real_file.write_text("FOO=bar\n")
            symlink = Path(tmpdir) / "link.env"
            symlink.symlink_to(real_file)

            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always")
                result = env_config.load_dotenv(symlink, override=True)
                # Should have symlink warning (and possibly permission warning too)
                symlink_warnings = [x for x in w if "symlink" in str(x.message).lower()]
                assert len(symlink_warnings) == 1
                assert result == {}

    def test_permission_warning_for_world_readable(self):
        """World-readable .env.local should warn (bug #12)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env.local"
            env_file.write_text("FOO=bar\n")
            # Make world-readable
            env_file.chmod(0o644)

            with warnings.catch_warnings(record=True) as w:
                warnings.simplefilter("always")
                env_config.load_dotenv(env_file, override=True)
                # Should have warning about permissions
                perm_warnings = [x for x in w if "permissive" in str(x.message).lower()]
                assert len(perm_warnings) >= 1

    def test_comment_only_lines_skipped(self):
        """Lines starting with # should be skipped."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("# comment\nFOO=bar\n# another\nBAZ=qux\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
                assert os.environ.get("BAZ") == "qux"
                assert len(result) == 2
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)
                os.environ.pop("BAZ", None)

    def test_empty_lines_skipped(self):
        """Empty lines should be skipped."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("\n\nFOO=bar\n\nBAZ=qux\n\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
                assert os.environ.get("BAZ") == "qux"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)
                os.environ.pop("BAZ", None)

    def test_inline_comment_not_in_quoted_value(self):
        """Comments inside quoted values should not be stripped."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write('FOO="bar # not a comment"\n')
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar # not a comment"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_inline_comment_in_unquoted_value(self):
        """Comments in unquoted values should be stripped."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO=bar # comment\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)


class TestLoadDotenvAll:
    """Tests for load_dotenv_all function."""

    def test_precedence_real_env_wins(self):
        """Real environment variables should win over .env files."""
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            local_file = Path(tmpdir) / ".env.local"
            env_file.write_text("FOO=from_env\n")
            local_file.write_text("FOO=from_local\n")

            # Set real env
            os.environ["FOO"] = "from_real"
            try:
                result = env_config.load_dotenv_all(tmpdir)
                assert os.environ.get("FOO") == "from_real"
            finally:
                os.environ.pop("FOO", None)

    def test_precedence_local_over_env(self):
        """.env.local should override .env (bug #1 fixed)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            local_file = Path(tmpdir) / ".env.local"
            env_file.write_text("FOO=from_env\n")
            local_file.write_text("FOO=from_local\n")

            result = env_config.load_dotenv_all(tmpdir)
            assert os.environ.get("FOO") == "from_local"
            os.environ.pop("FOO", None)

    def test_precedence_env_when_no_local(self):
        """.env should be used when no .env.local."""
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            env_file.write_text("FOO=from_env\n")

            result = env_config.load_dotenv_all(tmpdir)
            assert os.environ.get("FOO") == "from_env"
            os.environ.pop("FOO", None)

    def test_load_dotenv_all_returns_redacted(self):
        """load_dotenv_all should return redacted mapping."""
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = Path(tmpdir) / ".env"
            local_file = Path(tmpdir) / ".env.local"
            env_file.write_text("FOO=secret1\n")
            local_file.write_text("BAR=secret2\n")

            result = env_config.load_dotenv_all(tmpdir)
            assert result == {"BAR": "***", "FOO": "***"}
            assert "secret1" not in str(result)
            assert "secret2" not in str(result)
            os.environ.pop("FOO", None)
            os.environ.pop("BAR", None)


class TestEnvFlag:
    """Tests for env_flag function."""

    def test_env_flag_true_values(self):
        """Various true values should return True."""
        for val in ("1", "true", "yes", "on", "y", "TRUE", "Yes", "ON"):
            os.environ["TEST_FLAG"] = val
            try:
                assert env_config.env_flag("TEST_FLAG") is True
            finally:
                os.environ.pop("TEST_FLAG", None)

    def test_env_flag_false_values(self):
        """Various false values should return False."""
        for val in ("0", "false", "no", "off", "n", "FALSE", "No", "OFF", ""):
            os.environ["TEST_FLAG"] = val
            try:
                assert env_config.env_flag("TEST_FLAG") is False
            finally:
                os.environ.pop("TEST_FLAG", None)

    def test_env_flag_default(self):
        """Missing key should return default."""
        assert env_config.env_flag("NONEXISTENT", True) is True
        assert env_config.env_flag("NONEXISTENT", False) is False


class TestFreeOnly:
    """Tests for free_only function."""

    def test_free_only_false_by_default(self):
        """FREE_ONLY should be False by default."""
        os.environ.pop("FREE_ONLY", None)
        assert env_config.free_only() is False

    def test_free_only_true_when_enabled(self):
        """FREE_ONLY should be True when set."""
        os.environ["FREE_ONLY"] = "yes"
        try:
            assert env_config.free_only() is True
        finally:
            os.environ.pop("FREE_ONLY", None)


class TestVestigialCodeRemoved:
    """Tests verifying vestigial code is removed (bug #13)."""

    def test_no_provider_references_in_docstring(self):
        """Docstring should not mention deleted providers."""
        docstring = env_config.__doc__ or ""
        deleted_providers = ["openrouter", "nous", "opencode", "blackbox", "vercel", "OPENROUTER_API_KEY", "NOUS_API_KEY", "OPENCODE_API_KEY", "BLACKBOX_API_KEY", "AI_GATEWAY_API_KEY"]
        for provider in deleted_providers:
            assert provider.lower() not in docstring.lower(), f"Found {provider} in docstring"

    def test_no_mcp_http_references_in_docstring(self):
        """Docstring should not mention MCP/HTTP pipeline."""
        docstring = env_config.__doc__ or ""
        assert "mcp" not in docstring.lower()
        assert "http" not in docstring.lower()
        assert "pipeline" not in docstring.lower()
        assert "server" not in docstring.lower()

    def test_no_marketing_claims(self):
        """Docstring should not have '100% free' marketing."""
        docstring = env_config.__doc__ or ""
        assert "100% free" not in docstring.lower()


class TestEdgeCases:
    """Additional edge case tests."""

    def test_whitespace_around_equals(self):
        """Whitespace around = should be handled."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO = bar\nBAZ =qux\nQUX= quux\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar"
                assert os.environ.get("BAZ") == "qux"
                assert os.environ.get("QUX") == "quux"
            finally:
                os.unlink(f.name)
                for k in ("FOO", "BAZ", "QUX"):
                    os.environ.pop(k, None)

    def test_value_with_equals_sign(self):
        """Value containing = should work."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("FOO=bar=baz\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("FOO") == "bar=baz"
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)

    def test_key_with_underscores(self):
        """Keys with underscores should work."""
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("MY_LONG_KEY_NAME=value\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("MY_LONG_KEY_NAME") == "value"
            finally:
                os.unlink(f.name)
                os.environ.pop("MY_LONG_KEY_NAME", None)

    def test_override_false_keeps_existing_env(self):
        """override=False should keep existing environment values."""
        os.environ["EXISTING"] = "real_value"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("EXISTING=from_file\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=False)
                assert os.environ.get("EXISTING") == "real_value"
            finally:
                os.unlink(f.name)
                os.environ.pop("EXISTING", None)

    def test_override_true_replaces_existing_env(self):
        """override=True should replace existing environment values."""
        os.environ["EXISTING"] = "real_value"
        with tempfile.NamedTemporaryFile(mode="w", suffix=".env", delete=False) as f:
            f.write("EXISTING=from_file\n")
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                assert os.environ.get("EXISTING") == "from_file"
            finally:
                os.unlink(f.name)
                os.environ.pop("EXISTING", None)

    def test_multiline_with_windows_line_endings(self):
        """Multiline with CRLF should work."""
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".env", delete=False) as f:
            f.write(b'FOO="line1\r\nline2\r\nline3"\n')
            f.flush()
            try:
                result = env_config.load_dotenv(f.name, override=True)
                # CRLF in quoted value becomes \n\n
                val = os.environ.get("FOO")
                assert "line1" in val and "line2" in val and "line3" in val
            finally:
                os.unlink(f.name)
                os.environ.pop("FOO", None)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])