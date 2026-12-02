#!/usr/bin/env python3
"""
Regenerate all aggregate fields from the models array in nvidia-nim-model.json.

This script removes manually-maintained aggregates and recomputes them from the
source of truth: the `models` array. Run this after any changes to model data.
"""

import json
import hashlib
import sys
from datetime import datetime
from collections import Counter
from pathlib import Path

SCRIPT_VERSION = "1.0.0"
JSON_PATH = Path(__file__).parent.parent / "nvidia-nim-model.json"


def compute_models_checksum(models):
    """Compute SHA256 of the models array for provenance."""
    # Sort by id for deterministic checksum
    sorted_models = sorted(models, key=lambda m: m.get("id", ""))
    models_json = json.dumps(sorted_models, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(models_json.encode()).hexdigest()


def compute_source_snapshot(models):
    """Compute a hash of relevant source data for provenance."""
    # Include key identifying fields for each model
    source_data = []
    for m in sorted(models, key=lambda m: m.get("id", "")):
        source_data.append({
            "id": m.get("id"),
            "integrate_api_status": m.get("integrate_api_status"),
            "web_ui_ui_type": m.get("web_ui_ui_type"),
            "how_to_use_ui_type": m.get("how_to_use", {}).get("ui_type"),
            "type": m.get("type"),
            "publisher": m.get("publisher"),
            "web_ui_visible": m.get("web_ui_visible"),
        })
    source_json = json.dumps(source_data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(source_json.encode()).hexdigest()[:16]


def categorize_integrate_status(status):
    """Categorize integrate_api_status into summary buckets."""
    if not status or status == "untested":
        return "untested_catalog_only"
    if status.startswith("200 OK"):
        if "embedding" in status.lower() or "/embeddings" in status:
            return "working_embeddings"
        return "working_chat"
    if status == "404 Not Found":
        return "not_deployed"
    if "timeout" in status.lower():
        if "now working" in status.lower():
            return "timeout_now_working"
        return "timeout"
    if "overload" in status.lower() or status == "503 Overloaded":
        return "overloaded"
    if "server error" in status.lower() or status == "500 Server Error":
        return "server_error"
    if "rate limit" in status.lower() or status == "429 Rate Limited":
        return "rate_limited"
    if status == "422 Invalid Request":
        return "api_format_unknown"
    return "unknown"


def main():
    # Load the JSON
    with open(JSON_PATH) as f:
        data = json.load(f)

    models = data["models"]
    total_models = len(models)

    # Compute aggregates from models array
    by_status = Counter()
    by_how_to_use_type = Counter()
    by_type = Counter()
    by_publisher = Counter()
    by_web_ui_ui_type = Counter()

    tested_on_integrate_api = 0
    not_deployed = 0
    working_total = 0
    web_ui_displayed = 0
    web_ui_not_displayed = 0

    # For test_results_summary - collect from models that have test data
    test_results = {}
    alternative_endpoints = {
        "integrate_api_nvidia_com": {
            "base": "https://integrate.api.nvidia.com/v1",
            "description": "Primary OpenAI-compatible endpoint",
            "models_working_chat": [],
            "models_working_embeddings": [],
            "models_timeout": [],
            "models_404": [],
            "models_issues": {}
        },
        "ai_api_nvidia_com": {
            "base": "https://ai.api.nvidia.com/v1",
            "description": "NVIDIA AI Foundation Models endpoint",
            "note": "/v1/models returns 404. Test individual models on /v1/chat/completions"
        },
        "api_nvcf_nvidia_com": {
            "base": "https://api.nvcf.nvidia.com/v2",
            "description": "NVIDIA Cloud Functions - deployed functions with dedicated endpoints",
            "usage": "Requires function ID from NVIDIA NGC catalog. Format: POST /v2/nvcf/pexec/functions/{function_id}",
            "note": "Not OpenAI-compatible. Different API structure.",
            "function_ids": {}
        },
        "ngc_catalog": {
            "base": "https://api.ngc.nvidia.com/v2",
            "description": "NGC Catalog API for discovering models and recipes",
            "endpoints": {
                "models": "/models?filter=nim",
                "resources": "/resources?resource_type=nim"
            }
        }
    }

    for m in models:
        # by_status
        status = m.get("integrate_api_status", "unknown")
        cat = categorize_integrate_status(status)
        by_status[cat] += 1

        # by_how_to_use_type (including null/None)
        ht_ui_type = m.get("how_to_use", {}).get("ui_type")
        if ht_ui_type is None:
            by_how_to_use_type["null"] += 1
        else:
            by_how_to_use_type[ht_ui_type] += 1

        # by_type
        m_type = m.get("type", "unknown")
        by_type[m_type] += 1

        # by_publisher
        pub = m.get("publisher", "unknown")
        by_publisher[pub] += 1

        # by_web_ui_ui_type (model_detail_pages)
        web_ui_type = m.get("web_ui_ui_type", "unknown")
        by_web_ui_ui_type[web_ui_type] += 1

        # web_ui_visible
        if m.get("web_ui_visible"):
            web_ui_displayed += 1
        else:
            web_ui_not_displayed += 1

        # tested_on_integrate_api - count models with a testable status
        if status and status != "untested":
            tested_on_integrate_api += 1

        # not_deployed (404)
        if status == "404 Not Found":
            not_deployed += 1

        # working_total (200 OK)
        if status.startswith("200 OK"):
            working_total += 1

        # alternative_endpoints - collect working models
        if status.startswith("200 OK"):
            model_id = m.get("id")
            if "embedding" in status.lower() or "/embeddings" in status:
                alternative_endpoints["integrate_api_nvidia_com"]["models_working_embeddings"].append(model_id)
            else:
                alternative_endpoints["integrate_api_nvidia_com"]["models_working_chat"].append(model_id)
        elif status == "404 Not Found":
            alternative_endpoints["integrate_api_nvidia_com"]["models_404"].append(m.get("id"))
        elif "timeout" in status.lower():
            alternative_endpoints["integrate_api_nvidia_com"]["models_timeout"].append(m.get("id"))
        elif status in ("500 Server Error", "429 Rate Limited", "422 Invalid Request", "503 Overloaded"):
            alternative_endpoints["integrate_api_nvidia_com"]["models_issues"][m.get("id")] = status

        # NVCF function IDs
        nvcf_id = m.get("nvcf_function_id", "")
        if nvcf_id:
            alternative_endpoints["api_nvcf_nvidia_com"]["function_ids"][m.get("id")] = nvcf_id

        # test_results_summary - if model has test data, include it
        # We'll use the integrate_api_status as the test result for now
        if status and status != "untested":
            test_results[m.get("id")] = status

    # Build source object (regenerated from models + external markers)
    source = {
        "catalog_url": "https://build.nvidia.com/models.md",
        "catalog_entries": data.get("source", {}).get("catalog_entries", 192),
        "unique_models_in_md": total_models,
        "web_ui_url": "https://build.nvidia.com/models?pageSize=120",
        "web_ui_models_displayed": web_ui_displayed,
        "web_ui_default_page_size": 24,
        "model_detail_page_pattern": "https://build.nvidia.com/{publisher}/{model-slug}",
        "api_endpoint": "https://integrate.api.nvidia.com/v1",
        "api_models_deployed": working_total,
        "nvcf_functions": len(alternative_endpoints["api_nvcf_nvidia_com"]["function_ids"]),
        "test_method": "Live API testing + web UI scraping (model detail pages)",
        "test_date": datetime.now().strftime("%Y-%m-%d"),
        "source_note": "api_models_deployed and nvcf_functions computed from models array; catalog_entries from external source"
    }

    # Build summary object
    summary = {
        "total_catalog_models": total_models,
        "tested_on_integrate_api": tested_on_integrate_api,
        "working_on_integrate_chat": by_status.get("working_chat", 0),
        "working_on_integrate_embeddings": by_status.get("working_embeddings", 0),
        "working_on_integrate_total": working_total,
        "not_deployed_on_integrate": not_deployed,
        "issues_on_integrate": sum(by_status.get(k, 0) for k in ["server_error", "rate_limited", "api_format_unknown", "overloaded"]),
        "web_ui_displayed": web_ui_displayed,
        "web_ui_not_displayed": web_ui_not_displayed,
        "web_ui_with_how_to_use": sum(v for k, v in by_how_to_use_type.items() if k not in ("404", "null", "unknown")),
        "web_ui_with_code_tabs": sum(1 for m in models if m.get("how_to_use", {}).get("code_tabs")),
        "by_status": dict(sorted(by_status.items())),
        "by_how_to_use_type": dict(sorted(by_how_to_use_type.items())),
        "by_type": dict(sorted(by_type.items())),
        "by_publisher": dict(sorted(by_publisher.items())),
    }

    # Build test_results_summary
    test_results_summary = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "method": "Live API testing + web UI scraping (model detail pages)",
        "results": dict(sorted(test_results.items())),
        "nvcf_function_status": "All NVCF functions tested return 410 Gone (deprecated or wrong API format). Function IDs available in model entries.",
        "web_ui_analysis": {
            "default_page_size": 24,
            "pageSize_120_shows": web_ui_displayed,
            "total_models_in_md": total_models,
            "missing_from_web_ui": web_ui_not_displayed,
            "missing_models": [m.get("id") for m in models if not m.get("web_ui_visible")],
            "filter_behavior": "Category filters may not be implemented server-side",
            "web_ui_vs_api": f"Web UI shows {web_ui_displayed} models, API shows {working_total} models, Catalog has {total_models} models",
            "how_to_use_coverage": {
                "standard_section": by_how_to_use_type.get("standard", 0),
                "interactive_playground": by_how_to_use_type.get("interactive_playground", 0),
                "minimal_page": by_how_to_use_type.get("minimal", 0),
                "404_detail_page": by_how_to_use_type.get("404", 0),
                "not_displayed": by_how_to_use_type.get("null", 0) + by_how_to_use_type.get("unknown", 0)
            }
        },
        "key_findings": [
            f"{working_total} models working on integrate API ({by_status.get('working_chat', 0)} chat + {by_status.get('working_embeddings', 0)} embeddings)",
            "Embedding models work on /v1/embeddings NOT /v1/chat/completions",
            f"{not_deployed} models not deployed on integrate API but may have NVCF functions",
            f"Web UI with pageSize=120 shows {web_ui_displayed}/{total_models} models ({web_ui_displayed/total_models*100:.0f}% coverage)",
            f"{by_how_to_use_type.get('standard', 0)} models have standard 'How to Use' section with code tabs",
            "All standard models use https://integrate.api.nvidia.com/v1/chat/completions endpoint"
        ]
    }

    # Model detail pages info
    model_detail_pages = {
        "pattern": "https://build.nvidia.com/{publisher}/{model-slug}",
        "markdown_source": "https://build.nvidia.com/models.md",
        "example": "https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b",
        "how_to_use_section_selector": "#main-content > div.relative > div:nth-child(3)",
        "riva_translate_playground_selector": "#main-content",
        "how_to_use_types": {
            "standard": "Standard section with 4 code tabs (Python, LangChain, Node, Shell) - selector: #main-content > div.relative > div:nth-child(3)",
            "interactive_playground": "Interactive translation playground with language dropdowns - selector: #main-content",
            "minimal": "Minimal page with only Get API Key button - no how-to-use section",
            "404": "Detail page returns 404 Not Found"
        }
    }

    # Update the data with regenerated aggregates
    data["summary"] = summary
    data["test_results_summary"] = test_results_summary
    data["alternative_endpoints"] = alternative_endpoints
    data["source"] = source
    data["model_detail_pages"] = model_detail_pages

    # Add provenance fields at root level
    data["generated_at"] = datetime.now().isoformat()
    data["generator_version"] = SCRIPT_VERSION
    data["source_snapshot"] = compute_source_snapshot(models)
    data["checksum"] = compute_models_checksum(models)

    # Write back
    with open(JSON_PATH, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"Regenerated aggregates for {total_models} models")
    print(f"  by_status: {dict(by_status)}")
    print(f"  by_how_to_use_type: {dict(by_how_to_use_type)}")
    print(f"  by_type: {dict(by_type)}")
    print(f"  by_publisher: {dict(by_publisher)}")
    print(f"  web_ui_ui_type: {dict(by_web_ui_ui_type)}")
    print(f"  tested_on_integrate_api: {tested_on_integrate_api}")
    print(f"  not_deployed: {not_deployed}")
    print(f"  working_total: {working_total}")
    print(f"  web_ui_displayed: {web_ui_displayed}")
    print(f"  web_ui_not_displayed: {web_ui_not_displayed}")
    print(f"  checksum: {data['checksum']}")
    print(f"  source_snapshot: {data['source_snapshot']}")

    # Verify sums
    assert sum(by_status.values()) == total_models, f"by_status sum {sum(by_status.values())} != {total_models}"
    assert sum(by_how_to_use_type.values()) == total_models, f"by_how_to_use_type sum {sum(by_how_to_use_type.values())} != {total_models}"
    assert sum(by_type.values()) == total_models, f"by_type sum {sum(by_type.values())} != {total_models}"
    assert sum(by_publisher.values()) == total_models, f"by_publisher sum {sum(by_publisher.values())} != {total_models}"
    assert sum(by_web_ui_ui_type.values()) == total_models, f"by_web_ui_ui_type sum {sum(by_web_ui_ui_type.values())} != {total_models}"
    print("All sums verified!")


if __name__ == "__main__":
    main()