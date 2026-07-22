# NVIDIA NIM Active & Tiered-Verified Catalog

Canonical source: `https://build.nvidia.com/models`. The tool fetches the current count and all pages without an API key, excludes every model carrying Build's `DEPRECATION` attribute, resolves embedded Next.js Flight/OpenAPI/templates, generates cURL + Node.js, and stores tiered verification evidence.

## Current audited result

- Build index (`/models` search total): 139
- Active non-deprecated Build models (after partner merge from sitemap): 143 (future deprecation dates remain active until effective)
- `/v1/models` gateway inventory: 118
- Gateway IDs mapped to current Build: 66
- Gateway-only IDs: 52
- Union inventory: 195
- Live inference verified in current Build catalog: 55 (rerun `verify` to refresh)
- Official downloadable contract tier: 108
- Official specialized transport tier: 5
- Official contract unverified tier: 28
- Live-test failed and excluded from working: 6

`data/active_nvidia_nim.sqlite3` contains all active official models and audit evidence. `exports/verified-working.sqlite3` contains only latest live-verified hosted models.

## Gateway `/v1/models` reconciliation

```bash
export NVIDIA_API_KEY='nvapi-...'
python ingest_gateway.py --database data/active_nvidia_nim.sqlite3 --output exports
python export_unified.py --database data/active_nvidia_nim.sqlite3 --output unified-output
```

The gateway response currently exposes only four fields: `id`, `object`, `created`, and `owned_by`. The database preserves all of them in `gateway_models`, maps aliases to current Build entries, keeps gateway-only IDs, and enriches mapped records with Build OpenAPI/templates/docs. Query the `all_model_inventory` view for the full union.

## Build without API key

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python audit_catalog.py --database data/active_nvidia_nim.sqlite3 build
python audit_catalog.py --database data/active_nvidia_nim.sqlite3 export --output exports
python finalize_audit.py --database data/active_nvidia_nim.sqlite3 --output exports
```

## Optional live verification

```bash
export NVIDIA_API_KEY='nvapi-...'
python audit_catalog.py --database data/active_nvidia_nim.sqlite3 verify --rpm 20 --timeout 120
```

The live-test loop runs under the RPM cap, so a full pass can take a while. To
**resume an interrupted run** (skip models already tested, no re-spent credit):

```bash
python audit_catalog.py --database data/active_nvidia_nim.sqlite3 verify --resume --rpm 20 --timeout 120
```

One Build catalog ID:

```bash
python audit_catalog.py --database data/active_nvidia_nim.sqlite3 verify \
  --model z-ai/glm-5.2 --rpm 20 --timeout 120
```

## Automated update

```bash
chmod +x bin/update-catalog.sh
NIM_VERIFY=0 bin/update-catalog.sh
```

Set `NIM_VERIFY=1` only when live tests and credit use are intended.

The same pipeline is available as Make targets (`make help` for the full list):

```bash
make install      # pip install -r requirements.txt -r requirements-dev.txt
make test         # pytest unit suite (no network/API key needed)
make catalog      # full key-less pipeline: build -> upstreams -> finalize -> export -> unified -> validate
make service      # read-only catalog HTTP API on 127.0.0.1:8787
make image        # build the catalog_service Docker image
make ci-local     # reproduce the CI key-less pipeline locally
```

## Testing

`tests/` is a fast, deterministic pytest suite (no network, no API key) that
pins the data-correctness invariants: model-ID validation/de-dup, page
classification, served-id selection, smoke-payload construction, upstream
joining, and deprecation date semantics. Run with `make test`.

## Continuous integration

`.github/workflows/ci.yml` runs the unit tests, then the key-less pipeline
(build → upstreams → finalize → export → unified → validate) on every push/PR
and daily, so the build.nvidia.com contract and the pipeline runtime stay
healthy. No API key is required for CI; live verification stays opt-in via
`NIM_VERIFY=1` locally or `bin/build-strict.sh` with an `NVIDIA_API_KEY`.

## Deployment

`catalog_service.py` ships as a read-only HTTP API. The included `Dockerfile`
serves a pre-built catalog over the API (non-root, healthchecked):

```bash
make catalog                                   # build data/active_nvidia_nim.sqlite3 first
docker build -t nvidia-nim-catalog .
docker run -p 8787:8787 -v "$PWD/data:/app/data:ro" nvidia-nim-catalog
```

For a complete strict rebuild, including the gateway and gRPC stages:

```bash
chmod +x bin/build-strict.sh
NIM_RPM=20 bin/build-strict.sh
```

The strict pipeline now runs Build discovery, authenticated gateway ingestion and gateway-only tests, Build free-endpoint inference tests, gRPC/NVCF health audit, upstream audit, final audit, unified export, and strict export. Gateway-only records remain visible in the unified inventory but enter strict output only after a real inference pass.

## Verification policy

- `live_inference_verified`: received HTTP 2xx and eligible for working DB.
- `official_contract_downloadable`: active official NIM, but requires local NVIDIA GPU/container deployment.
- `official_contract_specialized_transport`: official Build/API contract verified; live testing needs gRPC, media, private access, or special infrastructure.
- `live_test_failed`: timeout/404/5xx; retained in audit but excluded from working.

Every model has cURL and Node.js records. For gRPC/private/custom transports, records explicitly state the official alternative instead of fabricating an HTTP request.

## Upstream endpoint audit

```bash
python audit_upstreams.py --database data/active_nvidia_nim.sqlite3 --output exports
```

The audit cross-checks stored endpoints against each model's Build OpenAPI servers, resolved code templates, Build guides, and official NVIDIA docs. Supported upstream families include:

- `integrate.api.nvidia.com` — hosted LLM/chat/embedding and selected APIs;
- `ai.api.nvidia.com` — legacy/specialized VLM, retrieval, Cosmos, and AV APIs;
- `health.api.nvidia.com` — BioNeMo/biology APIs;
- `optimize.api.nvidia.com` — optimization APIs such as cuOpt;
- `climate.api.nvidia.com` — climate/weather APIs;
- `grpc.nvcf.nvidia.com:443` — hosted NVCF gRPC requiring API key and function ID;
- `localhost` — self-hosted NIM management/inference endpoints.

`exports/upstream-audit.*` records the result. A Build URL with `documentation-only` means NVIDIA publishes no fixed public upstream (for example private/early-access or internally brokered playgrounds).
