# Model Fetcher - Project Contract

## Project Overview

**Name**: NVIDIA NIM Model Fetcher  
**Version**: 6.0  
**Last Updated**: 2026-12-03  
**Status**: Production Ready  

## Purpose

Provide a complete, agent-ready JSON database of all NVIDIA NIM models from build.nvidia.com with live API verification, how-to-use guides, and deployment information.

## Deliverables

### Primary Deliverable
- **`nvidia-nim-model.json`** - Complete model registry (96 models, 194KB)

### Supporting Files
- `env_config.py` - Environment configuration
- `README.md` - Project documentation
- `CONTRACT.md` - This contract

## Data Schema

### Model Object (Required Fields)

```json
{
  "id": "string",                    // Catalog ID (qc69jvmznzxy/...)
  "model_id": "string",              // Publisher/model format (nvidia/...)
  "display_name": "string",
  "publisher": "string",
  "detail_page_url": "string",
  "integrate_api_status": "string",  // "200 OK", "404 Not Found", "500", "429", "Timeout"
  "integrate_api_endpoint": "string", // "chat/completions" or "embeddings"
  "web_ui_has_how_to_use": "boolean",
  "web_ui_ui_type": "string",        // "standard", "interactive_playground", "minimal", "404"
  "how_to_use": "object",
  "nvcf_function_id": "string",
  "web_ui_visible": "boolean",
  "web_ui_ui_type": "string"
}
```

### How-to-Use Object (When Available)

```json
{
  "has_standard_section": "boolean",
  "ui_type": "string",
  "code_tabs": ["string"],           // ["Python", "LangChain", "Node", "Shell"]
  "invoke_url": "string",
  "key_parameters": ["string"],
  "example_payload": "object",
  "python_sdk_example": "string",
  "python_requests_example": "string",
  "streaming_example": "boolean",
  "deployment_partners": [
    {"name": "string", "pricing": "string"}
  ],
  "specs": {"key": "value"},
  "notes": "string"
}
```

## API Endpoints

### Primary: NVIDIA Integrate API
```
Base: https://integrate.api.nvidia.com/v1
Endpoints:
  - /chat/completions  (POST)
  - /embeddings        (POST)
  - /models            (GET)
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
| `200 OK` | Working on integrate API | Use directly |
| `404 Not Found` | Not deployed on integrate API | Try NVCF or ai.api.nvidia.com |
| `500 Server Error` | CUDA/infrastructure error | Report to NVIDIA |
| `429 Rate Limited` | Too many requests | Exponential backoff |
| `422 Invalid Request` | Wrong API format | Check model-specific params |
| `Timeout` | Model overloaded | Use alternative |
| `503 Overloaded` | Service unavailable | Retry with backoff |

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

### Interactive Playground (1 model - Riva Translate)
- **Selector**: `#main-content`
- **Features**: 37 language dropdowns, system prompt editor, live output
- **Format**: "Translate to [Target Language]: [text]"

### Minimal (1 model - GLiNER)
- Only "Get API Key" button
- No code examples
- Requires specific API format (labels + threshold)

### 404 Not Found (2 models)
- Embedding models: nemotron-3.5-embed-1b, nemotron-3.5-embed-8b
- Detail pages return 404
- Use `/v1/embeddings` endpoint instead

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
python3 scrape_all_models.py
# Merges scraped data with nvidia-nim-model.json
```

### Manual
1. Visit `https://build.nvidia.com/models?pageSize=120`
2. Scrape all 92 model detail pages
3. Merge with `nvidia-nim-model.json` using `model_id` matching
4. Update `integrate_api_status` by testing endpoints
5. Increment version in `version.py`

### API Endpoints to Monitor
- `https://integrate.api.nvidia.com/v1/models`
- `https://integrate.api.nvidia.com/v1/chat/completions`
- `https://integrate.api.nvidia.com/v1/embeddings`
- `https://api.nvcf.nvidia.com/v2/nvcf/functions`

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 6.0 | 2026-12-03 | Complete how-to-use scraping for 92 models, update mechanism |
| 5.0 | 2026-12-02 | Live API testing, web UI analysis |
| 4.0 | 2026-12-02 | Initial catalog import |
| 1.0 | 2024 | Initial project setup |

## Quality Gates

- [ ] All 96 models present in database
- [ ] All 11 working models verified on integrate API
- [ ] 31 models have code examples
- [ ] 40 models have how-to-use sections
- [ ] All model IDs match catalog.md
- [ ] All detail_page_urls accessible
- [ ] NVCF function IDs populated
- [ ] Update mechanism documented

## Support

- **Issues**: Report to NVIDIA Build support
- **API Docs**: https://docs.api.nvidia.com/nim/reference/models-1
- **Catalog**: https://build.nvidia.com/models.md
- **Web UI**: https://build.nvidia.com/models?pageSize=120

## License

MIT License - Free for commercial and non-commercial use.