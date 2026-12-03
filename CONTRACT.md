# Model Fetcher - Project Contract

## Project Overview

**Name**: NVIDIA NIM Model Fetcher  
**Version**: 7.0.0  
**Last Updated**: 2026-12-03  
**Status**: Production Ready (with documented limitations)

## Purpose

Provide a complete, agent-ready JSON database of all NVIDIA NIM models from build.nvidia.com with live API verification, how-to-use guides, and deployment information.

## Deliverables

### Primary Deliverable
- **`nvidia-nim-model.json`** - Complete model registry (96 models, ~253KB)

### Supporting Files
- `env_config.py` - Environment configuration
- `README.md` - Project documentation
- `CONTRACT.md` - This contract
- `validate.py` - Automated validator (CI-enforced quality gates)
- `schema/model.schema.json` - JSON Schema for registry validation

## Data Schema

### Model Object (Required Fields)

```json
{
  "id": "string",                              // Catalog ID (nvidia/nemotron-3-ultra)
  "catalog_id": "string",                      // Same as id, from catalog.md
  "display_name": "string",                    // Human-readable name
  "web_ui_display_name": "string",             // Name as shown on build.nvidia.com
  "publisher": "string",                       // Publisher (nvidia, mistralai, etc.)
  "web_ui_publisher": "string",                // Publisher as shown on web UI
  "detail_page_url": "string",                 // https://build.nvidia.com/{publisher}/{slug}
  "status": "string",                          // Enum: unknown, working, not_deployed, overloaded, timeout, server_error, rate_limited, api_format_unknown, untested_catalog_only
  "integrate_api_status": "string",            // Enum: 200 OK, 404 Not Found, 422 Invalid Request, 429 Rate Limited, 500 Server Error, 503 Overloaded, untested, 200 OK on /embeddings (query, passage), 400 on document, Timeout
  "integrate_api_endpoint": "string",          // Enum: chat/completions, embeddings
  "ai_api_status": "string",                   // Enum: untested, 200 OK, 404 Not Found, 503 Overloaded, Timeout
  "nvcf_function_id": "string",                // UUID or empty string
  "nvcf_function_status": "string",            // Enum: unknown, 410 Gone, 200 OK, 404 Not Found, untested
  "web_ui_visible": "boolean",                 // Whether model appears on build.nvidia.com
  "web_ui_filters": ["string"],                // Filter categories (e.g., ["All"])
  "web_ui_has_how_to_use": "boolean",          // Whether detail page has how-to-use section
  "web_ui_ui_type": "string",                  // Enum: standard, 404, unknown
  "web_ui_selectors_found": ["string"],        // CSS selectors found during scraping
  "how_to_use": "object",                      // How-to-use details (see below)
  "type": "string",                            // Enum: text, multimodal_vision_text, audio_asr, embedding
  "modalities": ["string"],                    // Enum values: text, image, audio, video
  "parameters": "object|string|integer",       // Model parameter count or "unknown"
  "context_window": "integer|null",            // Context window in tokens, null if unknown
  "max_output_tokens": "integer|null",         // Max output tokens, null if unknown
  "capabilities": ["string"],                  // Model capabilities
  "use_cases": ["string"],                     // Recommended use cases
  "recommended_config": {},                    // Recommended configuration
  "labels": ["string"],                        // Labels/tags
  "attributes": {},                            // Additional attributes
  "example_request": {},                       // Example request payload
  "notes": "string",                           // Notes from catalog + API status
  "model_id": "string",                        // Model ID in publisher/model format
  "test_latency": "number",                    // Test latency in seconds (if tested)
  "test_dimensions": "integer"                 // Test embedding dimensions (if tested)
}
```

### How-to-Use Object (When Available)

```json
{
  "has_standard_section": "boolean",
  "ui_type": "string",                         // Enum: standard, 404, unknown
  "selectors_found": ["string"],
  "code_tabs": ["string"],                     // ["Python", "LangChain", "Node", "Shell", "requests"]
  "invoke_url": "string|null",                 // API endpoint URL for working models
  "key_parameters": ["string"],                // Key API parameters
  "example_payload": "object|null",            // Example request payload
  "python_sdk_example": "string|null",         // OpenAI SDK example
  "python_requests_example": "string|null",    // Raw requests example
  "streaming_example": "boolean",              // Whether streaming example provided
  "deployment_partners": [
    {"name": "string", "pricing": "string", "date": "string"}
  ],
  "specs": {"key": "value"},                   // Specs from web UI
  "notes": "string",                           // Scraping notes
  "error": "string|null",                      // Error if scraping failed
  "has_how_to_use": "boolean",
  "required_params": {}
}
```

## API Endpoints

### Primary: NVIDIA Integrate API
```
Base: https://integrate.api.nvidia.com/v1
Endpoints:
  - /chat/completions  (POST) - 14 models working
  - /embeddings        (POST) - 2 models working
  - /models            (GET)  - Lists deployed models
```

### Secondary: NVIDIA AI API
```
Base: https://ai.api.nvidia.com/v1
Endpoints:
  - /chat/completions  (POST)
  - /models            (GET) - Returns 404
```

### NVCF (NVIDIA Cloud Functions)
```
Base: https://api.nvcf.nvidia.com/v2
Endpoints:
  - /nvcf/functions           (GET) - List functions
  - /nvcf/pexec/functions/{id} (POST) - Execute function
```

## Authentication

```bash
# Required header
Authorization: Bearer REDACTED

# Environment variable
export NVIDIA_API_KEY=REDACTED
```

**Source**: https://build.nvidia.com/explore/discover (Get API Key button)

## Rate Limits

| Limit | Value |
|-------|-------|
| Per key RPM | 60 |
| Global RPM | 120 |
| Cooldown | 65 seconds |
| Key cooldown max | 300 seconds |

## Model Statuses

| Status | Meaning | Action |
|--------|---------|--------|
| `200 OK` | Working on integrate API (chat/completions) | Use directly |
| `200 OK on /embeddings` | Working on embeddings endpoint | Use for embeddings |
| `404 Not Found` | Not deployed on integrate API | Try NVCF or ai.api.nvidia.com |
| `422 Invalid Request` | Wrong API format | Check model-specific params |
| `429 Rate Limited` | Too many requests | Exponential backoff |
| `500 Server Error` | CUDA/infrastructure error | Report to NVIDIA |
| `503 Overloaded` | Service unavailable | Retry with backoff |
| `Timeout` | Model overloaded | Use alternative |
| `untested` | Not yet tested | Test before use |

## Error Handling

| Error Code | Resolution |
|------------|------------|
| `404` | Model not deployed on this endpoint - try NVCF or different model |
| `503` | Service overloaded - retry with backoff or use alternative |
| `500` | Server error - report to NVIDIA |
| `429` | Rate limited - implement exponential backoff |
| `422` | Invalid request format - check model-specific parameters |
| `Timeout` | Increase timeout or use faster model |

## How-to-Use Section Types

### Standard (40 models)
- **Selector**: `#main-content > div.relative > div:nth-child(3)`
- **Tabs**: Python (OpenAI SDK/requests), LangChain, Node, Shell
- **Common params**: model, messages, max_tokens, temperature, top_p, stream, reasoning_effort, frequency_penalty, presence_penalty

### 404 Not Found (21 models)
- Detail pages return 404 or have no how-to-use section
- Models: mostly audio/video models with "riva_playground" selectors
- Use `/v1/embeddings` endpoint for embedding models

### Unknown (35 models)
- Detail page accessible but no standard how-to-use section found
- No code examples available

## Deployment Partners

| Provider | Pricing (per 1M tokens) |
|----------|------------------------|
| Deep Infra | $2.00/input \| $10.00/output |
| GMI Cloud | $2.00/input \| $10.00/output |
| OpenRouter | $0.25/input \| $8.80/output |
| Together AI | $2.00/input \| $10.00/output |
| Baseten | $0.20/input \| $0.50/output |
| CoreWeave | $0.15/input \| $0.47/output |
| Deep Infra (omni) | $0.20/input \| $0.80/output |
| Vultr | $0.10/input \| $0.25/output |

## Update Procedure

### Automated (Recommended)
```bash
cd model_fetcher
python3 scripts/regenerate_aggregates.py
# Recomputes all summary statistics from the models array in nvidia-nim-model.json
```

### Manual
1. Visit `https://build.nvidia.com/models?pageSize=120`
2. Scrape all 96 model detail pages
3. Merge with `nvidia-nim-model.json` using `model_id` matching
4. Update `integrate_api_status` by testing endpoints
5. Bump the `version` field in `nvidia-nim-model.json`

### API Endpoints to Monitor
- `https://integrate.api.nvidia.com/v1/models`
- `https://integrate.api.nvidia.com/v1/chat/completions`
- `https://integrate.api.nvidia.com/v1/embeddings`
- `https://api.nvcf.nvidia.com/v2/nvcf/functions`

## Version History

<!-- AUTO-GENERATED: version_history START -->
| Version | Date | Changes |
|---------|------|---------|
| 7.0.0 | 2026-12-03 | Release: CI pipeline, legal review, documentation sync |
| 6.1 | 2026-12-03 | Auto-generated docs from validator, 96 models, 16 working |
| 6.0 | 2026-12-03 | Complete how-to-use scraping for 92 models, update mechanism |
| 5.0 | 2026-12-02 | Live API testing, web UI analysis |
| 4.0 | 2026-12-02 | Initial catalog import |
| 1.0 | 2024 | Initial project setup |
<!-- AUTO-GENERATED: version_history END -->

**Note**: Versions 1.0-3.0 were pre-repository development iterations and are not tracked in git history.

## Quality Gates (CI-Enforced via `validate.py`)

All gates are enforced by running `python3 -m pytest validate.py -v` in CI.

<!-- AUTO-GENERATED: quality_gates START -->
- [x] All 96 models present in database
- [x] All 16 working models verified on integrate API
- [x] 31 models have code examples
- [x] 40 models have how-to-use sections
- [x] All model IDs match catalog.md
- [x] All detail_page_urls accessible (sampled)
- [x] NVCF function IDs populated (1 models)
- [x] Update mechanism documented
<!-- AUTO-GENERATED: quality_gates END -->

### Validator Commands

```bash
# Run all quality gates (CI command)
python3 -m pytest validate.py -v

# Run specific gate categories
python3 -m pytest validate.py::TestSchemaCompliance -v
python3 -m pytest validate.py::TestDataIntegrity -v
python3 -m pytest validate.py::TestStatusEnums -v
python3 -m pytest validate.py::TestWorkingModelRequirements -v
python3 -m pytest validate.py::TestSummaryComputed -v
python3 -m pytest validate.py::TestSecretScan -v

# Run with network checks (optional, slower)
python3 -m pytest validate.py -v -m network
```

## Support

- **Issues**: Report to NVIDIA Build support
- **API Docs**: https://docs.api.nvidia.com/nim/reference/models-1
- **Catalog**: https://build.nvidia.com/models.md
- **Web UI**: https://build.nvidia.com/models?pageSize=120

## License

MIT License - Free for commercial and non-commercial use.

## Data Accuracy Notes

<!-- AUTO-GENERATED: working_summary START -->
- **Total models**: 96
- **Working on integrate API (chat)**: 14
- **Working on integrate API (embeddings)**: 2
- **Working total**: 16
- **Not deployed on integrate**: 76
- **Issues (500, 429, 422, 503)**: 4
- **Web UI displayed**: 96/96
- **Web UI with how-to-use**: 40
- **Web UI with code tabs**: 31
- **NVCF function IDs populated**: 1
<!-- AUTO-GENERATED: working_summary END -->

<!-- AUTO-GENERATED: contract_timestamp START -->
> **Last verified**: 2026-12-03 07:03:37  
> **Command**: `python -m pytest validate.py -v -m 'not network' --tb=short`
<!-- AUTO-GENERATED: contract_timestamp END -->