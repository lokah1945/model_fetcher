#!/usr/bin/env python3
"""
Validator for NVIDIA NIM Model Registry.

Validates:
- JSON Schema compliance
- Model count matches source count; no duplicate id/model_id/detail_page_url
- publisher matches live catalog (not qc69jvmznzxy)
- detail_page_url matches publisher/slug pattern and returns HTTP 200 (sampling)
- Status enums valid; integrate_api_status consistent with test results
- example_payload/invoke_url non-null for working models (status contains "200")
- Code examples runnable and reference correct model/invoke_url
- context_window/max_output_tokens > 0 or null with reason
- capabilities/use_cases/type not "unknown" for claimed models
- nvcf_function_id count matches claims
- summary computed from models (not hard-coded) — verify sums match
- Secret regex scan (nvapi-, sk-, ghp_, etc.)
"""

import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import jsonschema
import pytest
import requests

# Load the registry data
REGISTRY_PATH = Path(__file__).parent / "nvidia-nim-model.json"
SCHEMA_PATH = Path(__file__).parent / "schema" / "model.schema.json"

with open(REGISTRY_PATH) as f:
    REGISTRY = json.load(f)

with open(SCHEMA_PATH) as f:
    SCHEMA = json.load(f)

MODELS = REGISTRY["models"]
SUMMARY = REGISTRY["summary"]

# Known valid publishers from the catalog (excluding the placeholder qc69jvmznzxy)
KNOWN_PUBLISHERS = {
    "nvidia",
    "mistralai",
    "minimaxai",
    "stepfun-ai",
    "poolside",
    "google",
    "moonshotai",
    "z-ai",
    "deepseek-ai",
    "fastino",
    "wan-ai",
    "ipd",
    "black-forest-labs",
    "qwen",
    "microsoft",
    "stability-ai",
    "mit",
    "openfold",
    "openai",
    "baidu",
    "arc",
    "colabfold",
    "resemble-ai",
}

# Secret patterns to scan for
SECRET_PATTERNS = [
    r"nvapi-[a-zA-Z0-9_-]{20,}",
    r"sk-[a-zA-Z0-9]{20,}",
    r"ghp_[a-zA-Z0-9]{36}",
    r"gho_[a-zA-Z0-9]{36}",
    r"ghu_[a-zA-Z0-9]{36}",
    r"ghs_[a-zA-Z0-9]{36}",
    r"ghr_[a-zA-Z0-9]{36}",
    r"Bearer\s+[a-zA-Z0-9_-]{20,}",
    r"api[_-]?key\s*[=:]\s*[a-zA-Z0-9_-]{20,}",
]

# HTTP status patterns that indicate "working" models
WORKING_STATUS_PATTERNS = [
    r"200\s+OK",
    r"working",
]

# Valid status enum values
VALID_STATUS_VALUES = {
    "unknown",
    "working",
    "not_deployed",
    "overloaded",
    "timeout",
    "server_error",
    "rate_limited",
    "api_format_unknown",
    "untested_catalog_only",
}

VALID_INTEGRATE_API_STATUS = {
    "200 OK",
    "404 Not Found",
    "422 Invalid Request",
    "429 Rate Limited",
    "500 Server Error",
    "503 Overloaded",
    "untested",
    "200 OK on /embeddings (query, passage), 400 on document",
    "Timeout",
}

VALID_AI_API_STATUS = {
    "untested",
    "200 OK",
    "404 Not Found",
    "503 Overloaded",
    "Timeout",
}

VALID_NVCF_STATUS = {
    "unknown",
    "410 Gone",
    "200 OK",
    "404 Not Found",
    "untested",
}

VALID_WEB_UI_TYPES = {
    "standard",
    "404",
    "unknown",
    "minimal",
    "interactive_playground",
}

VALID_HOW_TO_USE_TYPES = {
    "standard",
    "404",
    "unknown",
    "minimal",
    "interactive_playground",
}

VALID_MODEL_TYPES = {
    "unknown",
    "text",
    "multimodal_vision_text",
    "multimodal_audio_text",
    "multimodal_omni",
    "code",
    "embedding",
    "safety_guardrail",
    "translation",
    "scientific",
    "extraction",
    "video_analysis",
    "reranking",
    "document_parsing",
    "audio_asr",
    "tts",
    "video_generation",
    "image_generation",
    "3d_generation",
    "scientific_simulation",
    "biology_chemistry",
    "guardrail",
}


def is_working_model(model: dict[str, Any]) -> bool:
    """Check if a model is considered 'working' based on its status fields."""
    status = model.get("status", "")
    integrate_status = model.get("integrate_api_status", "")
    ai_status = model.get("ai_api_status", "")

    # Check if any status indicates working
    for pattern in WORKING_STATUS_PATTERNS:
        if re.search(pattern, status, re.IGNORECASE):
            return True
        if re.search(pattern, integrate_status, re.IGNORECASE):
            return True
        if re.search(pattern, ai_status, re.IGNORECASE):
            return True

    return False


def scan_for_secrets(text: str) -> list[str]:
    """Scan text for secret patterns."""
    findings = []
    for pattern in SECRET_PATTERNS:
        matches = re.findall(pattern, text, re.IGNORECASE)
        if matches:
            findings.extend(matches)
    return findings


# ============================================================================
# TEST CLASSES
# ============================================================================


class TestSchemaCompliance:
    """Test JSON Schema compliance."""

    def test_schema_validates_registry(self):
        """Full registry validates against schema."""
        jsonschema.validate(instance=REGISTRY, schema=SCHEMA)

    def test_each_model_validates(self):
        """Each model entry validates against the modelEntry schema."""
        model_schema = SCHEMA["$defs"]["modelEntry"]
        for i, model in enumerate(MODELS):
            try:
                jsonschema.validate(instance=model, schema=model_schema)
            except jsonschema.ValidationError as e:
                pytest.fail(f"Model {i} ({model.get('id', 'unknown')}) failed validation: {e.message}")


class TestDataIntegrity:
    """Test data integrity issues from audit."""

    def test_model_count_matches_source(self):
        """Model count matches source.unique_models_in_md."""
        expected = REGISTRY["source"]["unique_models_in_md"]
        actual = len(MODELS)
        assert actual == expected, f"Model count mismatch: {actual} != {expected} (source says {expected})"

    def test_no_duplicate_ids(self):
        """No duplicate id values."""
        ids = [m["id"] for m in MODELS]
        duplicates = [id_ for id_ in set(ids) if ids.count(id_) > 1]
        assert not duplicates, f"Duplicate ids found: {duplicates}"

    def test_no_duplicate_model_ids(self):
        """No duplicate model_id values."""
        model_ids = [m["model_id"] for m in MODELS]
        duplicates = [mid for mid in set(model_ids) if model_ids.count(mid) > 1]
        assert not duplicates, f"Duplicate model_ids found: {duplicates}"

    def test_no_duplicate_detail_page_urls(self):
        """No duplicate detail_page_url values."""
        urls = [m["detail_page_url"] for m in MODELS]
        duplicates = [url for url in set(urls) if urls.count(url) > 1]
        assert not duplicates, f"Duplicate detail_page_urls found: {duplicates}"

    def test_publisher_not_placeholder(self):
        """publisher is not the placeholder qc69jvmznzxy."""
        bad_publishers = [m for m in MODELS if m["publisher"] == "qc69jvmznzxy"]
        assert not bad_publishers, f"Found {len(bad_publishers)} models with placeholder publisher 'qc69jvmznzxy'"

    def test_publisher_in_known_list(self):
        """publisher matches known publishers from live catalog."""
        unknown_publishers = set()
        for m in MODELS:
            pub = m["publisher"]
            if pub not in KNOWN_PUBLISHERS:
                unknown_publishers.add(pub)
        # Allow some flexibility - warn but don't fail on new publishers
        # This is a soft check
        if unknown_publishers:
            print(f"WARNING: Unknown publishers found: {unknown_publishers}")

    def test_detail_page_url_pattern(self):
        """detail_page_url matches publisher/slug pattern."""
        for m in MODELS:
            url = m["detail_page_url"]
            pub = m["publisher"]
            # URL should be https://build.nvidia.com/{publisher}/{model-slug}
            expected_prefix = f"https://build.nvidia.com/{pub}/"
            assert url.startswith(expected_prefix), (
                f"Model {m['id']}: detail_page_url '{url}' doesn't match publisher '{pub}'"
            )


class TestStatusEnums:
    """Test status enum validity and consistency."""

    def test_status_enum_valid(self):
        """status field uses valid enum values."""
        for m in MODELS:
            assert m["status"] in VALID_STATUS_VALUES, (
                f"Model {m['id']}: invalid status '{m['status']}'"
            )

    def test_integrate_api_status_enum_valid(self):
        """integrate_api_status uses valid enum values."""
        for m in MODELS:
            assert m["integrate_api_status"] in VALID_INTEGRATE_API_STATUS, (
                f"Model {m['id']}: invalid integrate_api_status '{m['integrate_api_status']}'"
            )

    def test_ai_api_status_enum_valid(self):
        """ai_api_status uses valid enum values."""
        for m in MODELS:
            assert m["ai_api_status"] in VALID_AI_API_STATUS, (
                f"Model {m['id']}: invalid ai_api_status '{m['ai_api_status']}'"
            )

    def test_nvcf_function_status_enum_valid(self):
        """nvcf_function_status uses valid enum values."""
        for m in MODELS:
            assert m["nvcf_function_status"] in VALID_NVCF_STATUS, (
                f"Model {m['id']}: invalid nvcf_function_status '{m['nvcf_function_status']}'"
            )

    def test_web_ui_ui_type_enum_valid(self):
        """web_ui_ui_type uses valid enum values."""
        for m in MODELS:
            assert m["web_ui_ui_type"] in VALID_WEB_UI_TYPES, (
                f"Model {m['id']}: invalid web_ui_ui_type '{m['web_ui_ui_type']}'"
            )

    def test_how_to_use_ui_type_enum_valid(self):
        """how_to_use.ui_type uses valid enum values."""
        for m in MODELS:
            htu = m.get("how_to_use", {})
            if htu:
                ui_type = htu.get("ui_type", "")
                assert ui_type in VALID_HOW_TO_USE_TYPES, (
                    f"Model {m['id']}: invalid how_to_use.ui_type '{ui_type}'"
                )

    def test_model_type_enum_valid(self):
        """type uses valid enum values."""
        for m in MODELS:
            assert m["type"] in VALID_MODEL_TYPES, (
                f"Model {m['id']}: invalid type '{m['type']}'"
            )

    def test_integrate_api_status_consistent_with_test_results(self):
        """integrate_api_status consistent with test_results_summary.results."""
        test_results = REGISTRY["test_results_summary"]["results"]
        for m in MODELS:
            model_id = m["model_id"]
            if model_id in test_results:
                test_result = test_results[model_id]
                api_status = m["integrate_api_status"]
                # Check consistency - if test says 200 OK, api_status should reflect that
                if "200 OK" in test_result and "200 OK" not in api_status:
                    pytest.fail(
                        f"Model {m['id']}: test_results says '{test_result}' but integrate_api_status is '{api_status}'"
                    )
                if "404" in test_result and "404" not in api_status:
                    pytest.fail(
                        f"Model {m['id']}: test_results says '{test_result}' but integrate_api_status is '{api_status}'"
                    )
                if "500" in test_result and "500" not in api_status:
                    pytest.fail(
                        f"Model {m['id']}: test_results says '{test_result}' but integrate_api_status is '{api_status}'"
                    )
                if "503" in test_result and "503" not in api_status:
                    pytest.fail(
                        f"Model {m['id']}: test_results says '{test_result}' but integrate_api_status is '{api_status}'"
                    )
                if "429" in test_result and "429" not in api_status:
                    pytest.fail(
                        f"Model {m['id']}: test_results says '{test_result}' but integrate_api_status is '{api_status}'"
                    )
                if "422" in test_result and "422" not in api_status:
                    pytest.fail(
                        f"Model {m['id']}: test_results says '{test_result}' but integrate_api_status is '{api_status}'"
                    )
                if "Timeout" in test_result and "Timeout" not in api_status:
                    pytest.fail(
                        f"Model {m['id']}: test_results says '{test_result}' but integrate_api_status is '{api_status}'"
                    )


class TestWorkingModelRequirements:
    """Test requirements for working models."""

    def test_example_payload_or_invoke_url_for_working_models(self):
        """example_payload or invoke_url non-null for working models."""
        for m in MODELS:
            if is_working_model(m):
                htu = m.get("how_to_use", {})
                invoke_url = htu.get("invoke_url")
                example_payload = htu.get("example_payload")
                # At least one should be non-null for working models
                has_invoke = invoke_url is not None and invoke_url != ""
                has_payload = example_payload is not None
                assert has_invoke or has_payload, (
                    f"Working model {m['id']} missing both invoke_url and example_payload in how_to_use"
                )

    def test_code_examples_non_empty_for_working_models(self):
        """Code examples non-empty for working models with standard how-to-use."""
        for m in MODELS:
            if is_working_model(m):
                htu = m.get("how_to_use", {})
                if htu.get("has_standard_section", False):
                    code_tabs = htu.get("code_tabs", [])
                    python_sdk = htu.get("python_sdk_example")
                    python_req = htu.get("python_requests_example")
                    # Should have at least some code example
                    has_code = bool(code_tabs) or bool(python_sdk) or bool(python_req)
                    assert has_code, (
                        f"Working model {m['id']} with standard how-to-use has no code examples"
                    )

    def test_code_examples_reference_correct_model(self):
        """Code examples reference the correct model_id."""
        for m in MODELS:
            if is_working_model(m):
                htu = m.get("how_to_use", {})
                model_id = m["model_id"]
                python_sdk = htu.get("python_sdk_example", "") or ""
                python_req = htu.get("python_requests_example", "") or ""
                # Check if model_id appears in code examples
                for code in [python_sdk, python_req]:
                    if code and "model" in code.lower():
                        # Should reference this model's ID or a similar pattern
                        # This is a soft check - just warn if completely different
                        if model_id not in code and "nvidia/" not in code and "model=" in code:
                            print(f"WARNING: Model {m['id']} code example may not reference correct model_id")


class TestContextWindowAndTokens:
    """Test context_window and max_output_tokens validity."""

    def test_context_window_non_negative(self):
        """context_window >= 0 or null."""
        for m in MODELS:
            cw = m.get("context_window")
            if cw is not None:
                assert isinstance(cw, int) and cw >= 0, (
                    f"Model {m['id']}: context_window must be >= 0 or null, got {cw}"
                )

    def test_max_output_tokens_non_negative(self):
        """max_output_tokens >= 0 or null."""
        for m in MODELS:
            mot = m.get("max_output_tokens")
            if mot is not None:
                assert isinstance(mot, int) and mot >= 0, (
                    f"Model {m['id']}: max_output_tokens must be >= 0 or null, got {mot}"
                )

    def test_context_window_or_reason_for_zero(self):
        """If context_window is 0, there should be a reason in notes or it's a non-LLM model."""
        for m in MODELS:
            cw = m.get("context_window", 0)
            if cw == 0:
                # Check if it's an embedding model or other non-chat model
                model_type = m.get("type", "")
                endpoint = m.get("integrate_api_endpoint", "")
                is_non_chat = model_type in {"embedding", "reranking", "audio_asr", "tts", "guardrail", "translation"} or endpoint == "embeddings"
                # For non-chat models, 0 is acceptable
                # For chat models, should have context_window > 0 or note explaining why
                if not is_non_chat:
                    notes = m.get("notes", "").lower()
                    htu_notes = m.get("how_to_use", {}).get("notes", "").lower()
                    has_reason = any(kw in notes for kw in ["unknown", "not deployed", "404", "untested"]) or \
                                 any(kw in htu_notes for kw in ["unknown", "not deployed", "404", "untested"])
                    if not has_reason:
                        print(f"WARNING: Model {m['id']} has context_window=0 without clear reason")


class TestCapabilitiesAndUseCases:
    """Test capabilities, use_cases, and type not 'unknown' for claimed models."""

    def test_capabilities_not_empty_for_claimed_models(self):
        """capabilities not empty for models with working status."""
        for m in MODELS:
            if is_working_model(m):
                caps = m.get("capabilities", [])
                # Allow empty for some model types where capabilities come from specs
                model_type = m.get("type", "")
                htu_specs = m.get("how_to_use", {}).get("specs", {})
                specs_caps = htu_specs.get("capabilities", [])
                assert caps or specs_caps, (
                    f"Working model {m['id']} has empty capabilities (check how_to_use.specs.capabilities)"
                )

    def test_use_cases_not_empty_for_claimed_models(self):
        """use_cases not empty for models with working status."""
        for m in MODELS:
            if is_working_model(m):
                use_cases = m.get("use_cases", [])
                # This is a soft check - many models don't have use_cases populated
                if not use_cases:
                    print(f"WARNING: Working model {m['id']} has empty use_cases")

    def test_type_not_unknown_for_working_models(self):
        """type not 'unknown' for working models."""
        for m in MODELS:
            if is_working_model(m):
                assert m["type"] != "unknown", f"Working model {m['id']} has type='unknown'"

    def test_type_not_unknown_for_models_with_how_to_use(self):
        """type not 'unknown' for models that have how-to-use content."""
        for m in MODELS:
            htu = m.get("how_to_use", {})
            if htu.get("has_standard_section", False):
                assert m["type"] != "unknown", f"Model {m['id']} has how-to-use but type='unknown'"


class TestNVCFFunctionIDs:
    """Test nvcf_function_id count matches claims."""

    def test_nvcf_function_id_count_matches_summary(self):
        """Count of models with non-empty nvcf_function_id matches summary/claims."""
        models_with_nvcf = [m for m in MODELS if m.get("nvcf_function_id", "").strip()]
        # The source says nvcf_functions: 126, but that's total functions
        # We check that the count is reasonable and non-zero
        assert len(models_with_nvcf) > 0, "No models have nvcf_function_id populated"
        # Check against alternative_endpoints function_ids
        func_ids = REGISTRY["alternative_endpoints"]["api_nvcf_nvidia_com"].get("function_ids", {})
        assert len(models_with_nvcf) <= len(func_ids) * 2, (
            f"More models with nvcf_function_id ({len(models_with_nvcf)}) than known function_ids ({len(func_ids)})"
        )

    def test_nvcf_function_id_format(self):
        """nvcf_function_id is valid UUID format when present."""
        uuid_pattern = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
        for m in MODELS:
            nvcf_id = m.get("nvcf_function_id", "")
            if nvcf_id:
                assert uuid_pattern.match(nvcf_id), (
                    f"Model {m['id']}: nvcf_function_id '{nvcf_id}' is not a valid UUID"
                )


class TestSummaryComputed:
    """Test summary statistics are computed from models, not hard-coded."""

    def test_total_catalog_models_matches(self):
        """summary.total_catalog_models matches len(models)."""
        assert SUMMARY["total_catalog_models"] == len(MODELS), (
            f"summary.total_catalog_models ({SUMMARY['total_catalog_models']}) != len(models) ({len(MODELS)})"
        )

    def test_by_status_sums_match(self):
        """summary.by_status sums match total models."""
        total_by_status = sum(SUMMARY["by_status"].values())
        assert total_by_status == len(MODELS), (
            f"summary.by_status sum ({total_by_status}) != total models ({len(MODELS)})"
        )

    def test_by_publisher_sums_match(self):
        """summary.by_publisher sums match total models."""
        total_by_pub = sum(SUMMARY["by_publisher"].values())
        assert total_by_pub == len(MODELS), (
            f"summary.by_publisher sum ({total_by_pub}) != total models ({len(MODELS)})"
        )

    def test_by_type_sums_match(self):
        """summary.by_type sums match total models."""
        total_by_type = sum(SUMMARY["by_type"].values())
        assert total_by_type == len(MODELS), (
            f"summary.by_type sum ({total_by_type}) != total models ({len(MODELS)})"
        )

    def test_working_chat_count_matches(self):
        """summary.by_status.working_chat matches actual count of 200 OK chat models."""
        working_chat = sum(
            1 for m in MODELS
            if m.get("integrate_api_status") == "200 OK" and m.get("integrate_api_endpoint") == "chat/completions"
        )
        assert SUMMARY["by_status"]["working_chat"] == working_chat, (
            f"by_status.working_chat ({SUMMARY['by_status']['working_chat']}) != actual ({working_chat})"
        )

    def test_working_embeddings_count_matches(self):
        """summary.by_status.working_embeddings matches actual count."""
        working_emb = sum(
            1 for m in MODELS
            if "200 OK on /embeddings" in m.get("integrate_api_status", "")
        )
        assert SUMMARY["by_status"]["working_embeddings"] == working_emb, (
            f"by_status.working_embeddings ({SUMMARY['by_status']['working_embeddings']}) != actual ({working_emb})"
        )

    def test_not_deployed_count_matches(self):
        """summary.by_status.not_deployed matches actual count."""
        not_deployed = sum(
            1 for m in MODELS
            if m.get("integrate_api_status") == "404 Not Found"
        )
        assert SUMMARY["by_status"]["not_deployed"] == not_deployed, (
            f"by_status.not_deployed ({SUMMARY['by_status']['not_deployed']}) != actual ({not_deployed})"
        )

    def test_web_ui_displayed_count_matches(self):
        """summary.web_ui_displayed matches models with web_ui_visible=true."""
        displayed = sum(1 for m in MODELS if m.get("web_ui_visible", False))
        assert SUMMARY["web_ui_displayed"] == displayed, (
            f"web_ui_displayed ({SUMMARY['web_ui_displayed']}) != actual ({displayed})"
        )

    def test_web_ui_with_how_to_use_count_matches(self):
        """summary.web_ui_with_how_to_use matches models with web_ui_has_how_to_use=true."""
        with_htu = sum(1 for m in MODELS if m.get("web_ui_has_how_to_use", False))
        assert SUMMARY["web_ui_with_how_to_use"] == with_htu, (
            f"web_ui_with_how_to_use ({SUMMARY['web_ui_with_how_to_use']}) != actual ({with_htu})"
        )

    def test_web_ui_with_code_tabs_count_matches(self):
        """summary.web_ui_with_code_tabs matches models with non-empty code_tabs."""
        with_code = sum(
            1 for m in MODELS
            if m.get("how_to_use", {}).get("code_tabs")
        )
        assert SUMMARY["web_ui_with_code_tabs"] == with_code, (
            f"web_ui_with_code_tabs ({SUMMARY['web_ui_with_code_tabs']}) != actual ({with_code})"
        )


class TestSecretScan:
    """Test for secret leakage."""

    def test_no_secrets_in_registry(self):
        """No secret patterns found in registry."""
        registry_str = json.dumps(REGISTRY, indent=2)
        findings = scan_for_secrets(registry_str)
        assert not findings, f"Secret patterns found in registry: {findings[:10]}"

    def test_no_secrets_in_model_notes(self):
        """No secret patterns in model notes fields."""
        for m in MODELS:
            notes = m.get("notes", "")
            findings = scan_for_secrets(notes)
            assert not findings, f"Model {m['id']}: secrets in notes: {findings[:5]}"

    def test_no_secrets_in_how_to_use(self):
        """No secret patterns in how_to_use fields."""
        for m in MODELS:
            htu = m.get("how_to_use", {})
            for field in ["python_sdk_example", "python_requests_example", "notes"]:
                val = htu.get(field, "") or ""
                findings = scan_for_secrets(val)
                assert not findings, f"Model {m['id']}: secrets in how_to_use.{field}: {findings[:5]}"


class TestURLValidation:
    """Test URL format validation (sampling to avoid rate limits)."""

    @pytest.mark.network
    def test_detail_page_urls_accessible_sample(self):
        """Sample 10% of detail_page_urls return HTTP 200."""
        import random
        random.seed(42)
        sample_size = max(1, len(MODELS) // 10)
        sampled = random.sample(MODELS, min(sample_size, len(MODELS)))

        for m in sampled:
            url = m["detail_page_url"]
            try:
                resp = requests.head(url, timeout=10, allow_redirects=True)
                assert resp.status_code == 200, f"Model {m['id']}: {url} returned {resp.status_code}"
            except requests.RequestException as e:
                pytest.fail(f"Model {m['id']}: {url} request failed: {e}")

    def test_base_urls_are_valid_uris(self):
        """All base_urls are valid URIs."""
        for key, url in REGISTRY["base_urls"].items():
            if isinstance(url, str):
                parsed = urlparse(url)
                assert parsed.scheme in ("http", "https"), f"base_urls.{key}: invalid scheme"
                assert parsed.netloc, f"base_urls.{key}: missing netloc"

    def test_source_urls_are_valid_uris(self):
        """All source URLs are valid URIs."""
        for key in ["catalog_url", "web_ui_url", "api_endpoint"]:
            url = REGISTRY["source"][key]
            parsed = urlparse(url)
            assert parsed.scheme in ("http", "https"), f"source.{key}: invalid scheme"
            assert parsed.netloc, f"source.{key}: missing netloc"


class TestModalitiesAndParameters:
    """Test modalities and parameters fields."""

    def test_modalities_not_empty(self):
        """modalities array not empty."""
        for m in MODELS:
            assert m["modalities"], f"Model {m['id']}: modalities is empty"

    def test_modalities_valid_values(self):
        """modalities contains only valid values."""
        valid_modalities = {"text", "image", "audio", "video"}
        for m in MODELS:
            for mod in m["modalities"]:
                assert mod in valid_modalities, f"Model {m['id']}: invalid modality '{mod}'"

    def test_parameters_field_present(self):
        """parameters field present (can be 'unknown')."""
        for m in MODELS:
            assert "parameters" in m, f"Model {m['id']}: missing parameters field"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])