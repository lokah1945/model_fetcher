# NVIDIA NIM Model Fetcher

A comprehensive model registry and fetcher for NVIDIA NIM (NVIDIA Inference Microservices) models from [build.nvidia.com](https://build.nvidia.com).

## Overview

This project provides a complete, agent-ready JSON database of all 96 NVIDIA NIM models available on build.nvidia.com, including:

- **Live API test results** from integrate.api.nvidia.com
- **How-to-use guides** with code examples in Python, LangChain, Node, and Shell
- **Deployment information** with partner endpoints and pricing
- **Web UI scraping** data from build.nvidia.com model detail pages
- **NVCF function IDs** for alternative deployment paths

## Quick Start

```python
import json

with open('nvidia-nim-model.json') as f:
    registry = json.load(f)

# Find a model by ID
model = next(m for m in registry['models'] if m['model_id'] == 'nvidia/nemotron-3.5-super-vl-120b-a12b')

# Use the ready-to-run example
example = model['how_to_use']['example_payload']
sdk_code = model['how_to_use']['python_sdk_example']

# Check if model works on integrate API
if model['integrate_api_status'] == '200 OK':
    invoke_url = model['how_to_use']['invoke_url']
    # Use with your API key
```

## Database Structure

### Model Fields

Each model entry contains:

| Field | Description |
|-------|-------------|
| `id` | Catalog ID (e.g., `qc69jvmznzxy/nemotron-3.5-super-vl-120b-a12b`) |
| `model_id` | Publisher/model format (e.g., `nvidia/nemotron-3.5-super-vl-120b-a12b`) |
| `detail_page_url` | Build.nvidia.com detail page URL |
| `integrate_api_status` | Live API test result (`200 OK`, `404 Not Found`, `500`, `429`, etc.) |
| `integrate_api_endpoint` | API endpoint (`chat/completions` or `embeddings`) |
| `web_ui_has_how_to_use` | Whether model has how-to-use section on web UI |
| `web_ui_ui_type` | UI type: `standard`, `interactive_playground`, `minimal`, `404` |
| `how_to_use` | Complete how-to-use object with code examples |
| `nvcf_function_id` | NVCF function ID for alternative deployment |
| `deployment_partners` | Partner endpoints with pricing |

### How-to-Use Object

```json
{
  "has_standard_section": true,
  "ui_type": "standard",
  "code_tabs": ["Python", "LangChain", "Node", "Shell"],
  "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
  "key_parameters": ["model", "messages", "max_tokens", "temperature", "top_p", "stream"],
  "python_sdk_example": "from openai import OpenAI...",
  "python_requests_example": "import requests...",
  "streaming_example": true,
  "deployment_partners": [
    {"name": "Deep Infra", "pricing": "$2.00/input | $10.00/output per 1M tokens"}
  ],
  "specs": {"context_length": "262K", "parameters": "124B"},
  "notes": "Fastest multimodal model..."
}
```

## Working Models on Integrate API

### Chat/Completion (9 models)
| Model | TTFB | Best For |
|-------|------|----------|
| `nvidia/nemotron-3.5-super-vl-120b-a12b` | 0.29s | Vision+Text all-rounder |
| `nvidia/nemotron-3.5-bolt-e4b` | 0.24s | Fastest reasoning/math |
| `nvidia/nemotron-3.5-lightning-30b-a3b` | 0.23s | Balanced reasoning |
| `poolside/laguna-xs-2.1` | 0.26s | Code specialist |
| `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` | 0.27s | **Only omni-modal (audio+vision+text)** |
| `nvidia/nemotron-3-ultra-550b-a55b` | 0.24s | Highest quality (1M context) |
| `stepfun-ai/step-5-preview` | 0.31s | Chinese optimized |
| `minimaxai/minimax-m3.1-flash` | 0.29s | Fast multimodal |
| `mistralai/mistral-large-4-1t-a52b` | 0.25s | Deep reasoning |

### Embeddings (2 models)
| Model | Endpoint | Dimensions |
|-------|----------|------------|
| `nvidia/nemotron-3.5-embed-1b` | `/v1/embeddings` | 2048 |
| `nvidia/nemotron-3.5-embed-8b` | `/v1/embeddings` | 4096 |

> **Note**: Embedding models work on `/v1/embeddings` NOT `/v1/chat/completions` (returns 404 on chat endpoint)

## Web UI Data

- **92/96 models** visible on web UI with `pageSize=120`
- **40 models** have how-to-use sections
- **31 models** have full code examples
- **Filter categories don't work** - all show same 92 models
- **4 missing models**: `fidelity`, `fluent`, `spectre-x`, `star-ccm` (CFD/simulation)

## How-to-Use Types

| Type | Models | Description |
|------|--------|-------------|
| `standard` | 40 | 4 code tabs (Python, LangChain, Node, Shell) |
| `interactive_playground` | 1 | Riva Translate - 37 language dropdowns |
| `minimal` | 1 | GLiNER - only Get API Key button |
| `404` | 21 | Detail page not found |

## Authentication

```bash
export NVIDIA_API_KEY=REDACTED
# Get key from: https://build.nvidia.com/explore/discover
```

```python
from openai import OpenAI
client = OpenAI(
    base_url='https://integrate.api.nvidia.com/v1',
    api_key=os.getenv('NVIDIA_API_KEY')
)
```

## Rate Limits

| Limit | Value |
|-------|-------|
| Per key RPM | 60 |
| Global RPM | 120 |
| Cooldown | 65s |
| Key cooldown max | 300s |

## Updating the Database

```bash
# Run the scrape script (requires playwright)
python3 scrape_all_models.py

# Or manually:
# 1. Visit https://build.nvidia.com/models?pageSize=120
# 2. Scrape all 92 model detail pages
# 3. Merge with nvidia-nim-model.json
```

## Files

| File | Description |
|------|-------------|
| `nvidia-nim-model.json` | Complete model registry (194KB) |
| `env_config.py` | Environment configuration |
| `CONTRACT.md` | Project contract and API specification |

## License

MIT License - See LICENSE for details.

## Contributing

1. Run the scrape script to update how-to-use data
2. Test integrate API endpoints
3. Update the JSON database
4. Update version in `version.py`
5. Submit PR