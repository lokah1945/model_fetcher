# NVIDIA NIM Model Fetcher

A comprehensive model registry and fetcher for NVIDIA NIM (NVIDIA Inference Microservices) models from [build.nvidia.com](https://build.nvidia.com).

## ⚠️ Important Legal Disclaimers

**This project is NOT affiliated with, endorsed by, or sponsored by NVIDIA Corporation.**

**NVIDIA, NIM, NGC, NVCF, Nemotron, Cosmos, Evo, Riva, cuOpt, and associated logos are trademarks of NVIDIA Corporation.**

**Model data in this repository is sourced from the NVIDIA NIM Model Catalog (build.nvidia.com) and NVIDIA Integrate API (integrate.api.nvidia.com). Use of model data is subject to the NVIDIA API Trial Terms of Service and individual model licenses (e.g., NVIDIA Open Model Derivative Works License v1.1 / OpenMDW-1.1).**

**The MIT license in this repository applies ONLY to the repository's source code and documentation, NOT to the model data, model metadata, or any content sourced from NVIDIA services. See [LEGAL.md](LEGAL.md) for full legal review.**

## Table of Contents

- [Overview](#overview)
- [Quick Start](#quick-start)
- [Database Structure](#database-structure)
- [Working Models on Integrate API](#working-models-on-integrate-api)
- [Web UI Data](#web-ui-data)
- [How-to-Use Types](#how-to-use-types)
- [Authentication](#authentication)
- [Rate Limits](#rate-limits)
- [Updating the Database](#updating-the-database)
- [Files](#files)
- [License](#license)
- [Contributing](#contributing)

## Overview

This project provides a complete, agent-ready JSON database of all **96 NVIDIA NIM models** available on build.nvidia.com, including:

- **Live API test results** from integrate.api.nvidia.com
- **How-to-use guides** with code examples in Python, LangChain, Node, and Shell
- **Deployment information** with partner endpoints and pricing
- **Web UI scraping** data from build.nvidia.com model detail pages
- **NVCF function IDs** for alternative deployment paths

**Database size:** ~253 KB (`nvidia-nim-model.json`)

## Quick Start

```python
import json
import os

with open('nvidia-nim-model.json') as f:
    registry = json.load(f)

# Find a working model by ID (this model has example_payload, invoke_url, and runnable examples)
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

### Chat/Completion (14 models)

<!-- AUTO-GENERATED: working_chat_table START -->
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
| `z-ai/glm-5.3-flash` | ~0.3s | Fast general purpose |
| `nvidia/ising-calibration-1-35b-a3b` | ~0.3s | Physics/calibration |
| `nvidia/ising-calibration-1.5-31b` | ~0.3s | Physics/calibration |
| `nvidia/llama-3.1-nemotron-safety-guard-8b-v3` | ~0.3s | Safety guardrails |
| `nvidia/riva-translate-4b-instruct-v2` | ~0.3s | Translation (37 languages) |
<!-- AUTO-GENERATED: working_chat_table END -->

### Embeddings (2 models)

<!-- AUTO-GENERATED: working_embeddings_table START -->
| Model | Endpoint | Dimensions |
|-------|----------|------------|
| `nvidia/nemotron-3.5-embed-1b` | `/v1/embeddings` | 2048 |
| `nvidia/nemotron-3.5-embed-8b` | `/v1/embeddings` | 4096 |
<!-- AUTO-GENERATED: working_embeddings_table END -->

> **Note**: Embedding models work on `/v1/embeddings` NOT `/v1/chat/completions` (returns 404 on chat endpoint)

**Total: 16 working models (14 chat + 2 embeddings)**

<!-- AUTO-GENERATED: readme_timestamp START -->
<!-- AUTO-GENERATED: readme_timestamp END -->

## Web UI Data

<!-- AUTO-GENERATED: web_ui_table START -->
| Metric | Count |
|--------|-------|
| Models visible on web UI (pageSize=120) | 96/96 |
| Models with how-to-use sections | 40 |
| Models with full code examples | 16 |
| Models missing from web UI | 0 |
<!-- AUTO-GENERATED: web_ui_table END -->

- Filter categories don't work — all show same 96 models

## How-to-Use Types

<!-- AUTO-GENERATED: htu_type_table START -->
| Type | Models | Description |
|------|--------|-------------|
| `standard` | 40 | 4 code tabs (Python, LangChain, Node, Shell) |
| `interactive_playground` | 1 | Riva Translate - 37 language dropdowns |
| `minimal` | 1 | GLiNER - only Get API Key button |
| `404` | 21 | Detail page not found |
<!-- AUTO-GENERATED: htu_type_table END -->

## Model Types

<!-- AUTO-GENERATED: model_type_table START -->
| Type | Count |
|------|-------|
| `audio_asr` | 15 |
| `embedding` | 2 |
| `multimodal_vision_text` | 7 |
| `text` | 72 |
<!-- AUTO-GENERATED: model_type_table END -->

## Publishers

<!-- AUTO-GENERATED: publisher_table START -->
| Publisher | Models |
|-----------|--------|
| `nvidia` | 76 |
| `black-forest-labs` | 5 |
| `qwen` | 2 |
| `fastino` | 1 |
| `google` | 1 |
| `ipd` | 1 |
| `microsoft` | 1 |
| `minimaxai` | 1 |
| `mistralai` | 1 |
| `moonshotai` | 1 |
| `openai` | 1 |
| `poolside` | 1 |
| `stabilityai` | 1 |
| `stepfun-ai` | 1 |
| `wan-ai` | 1 |
| `z-ai` | 1 |
<!-- AUTO-GENERATED: publisher_table END -->

## Integrate API Status Distribution

<!-- AUTO-GENERATED: status_table START -->
| Status | Count |
|--------|-------|
| `not_deployed` | 76 |
| `working_chat` | 14 |
| `working_embeddings` | 2 |
| `server_error` | 1 |
| `rate_limited` | 1 |
| `overloaded` | 1 |
| `api_format_unknown` | 1 |
<!-- AUTO-GENERATED: status_table END -->

## Authentication

```bash
export NVIDIA_API_KEY=REDACTED
# Get key from: https://build.nvidia.com/explore/discover
```

```python
import os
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

The database is regenerated from the models array using the regeneration script:

```bash
python3 scripts/regenerate_aggregates.py
```

This script reads `nvidia-nim-model.json`, recomputes all summary statistics from the models array, and writes the updated file.

## Files

| File | Description |
|------|-------------|
| `nvidia-nim-model.json` | Complete model registry (~253 KB) |
| `env_config.py` | Environment configuration |
| `validate.py` | Data validation test suite |
| `fix_publishers.py` | Publisher normalization utility |
| `populate_enrichment.py` | Model enrichment script |
| `scripts/regenerate_aggregates.py` | Summary statistics regeneration |
| `CONTRACT.md` | Project contract and API specification |
| `SECURITY.md` | Security policy |
| `LICENSE` | MIT License |

## License

**MIT License** - See [LICENSE](LICENSE) for details.

**Important**: The MIT license applies ONLY to this repository's source code and documentation. It does NOT apply to:
- Model data in `nvidia-nim-model.json` (sourced from NVIDIA catalog)
- Model metadata, descriptions, or specifications
- Live API test results
- Any content sourced from NVIDIA services (build.nvidia.com, integrate.api.nvidia.com)

Model data is subject to the [NVIDIA API Trial Terms of Service](https://www.nvidia.com/en-us/about-nvidia/terms-of-service/api-trial/) and individual model licenses (e.g., OpenMDW-1.1). See [LEGAL.md](LEGAL.md) for the full legal review.

See [NOTICE](NOTICE) for complete attribution and trademark notices.

## Contributing

1. Run the regeneration script to update summary statistics
2. Test integrate API endpoints
3. Update the JSON database
4. Submit PR