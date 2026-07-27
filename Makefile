# NVIDIA NIM Model Fetcher — pipeline shortcuts.
# `make help` lists the targets. See README.md and bin/*.sh for full workflows.

DB       ?= data/active_nvidia_nim.sqlite3
WORKERS  ?= 16
RPM      ?= 20
TIMEOUT  ?= 60
VERIFY_TIMEOUT ?= 120
VERIFY_RESUME ?= 0

.PHONY: help venv install test build verify upstreams finalize export unified strict validate service mcp mcp-http image clean ci-local

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*##"; printf "Usage: make \033[36m<target>\033[0m\n\n"} \
	  /^[a-zA-Z_-]+:.*?##/ { printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

venv: ## Create .venv
	python -m venv .venv

install: ## Install dependencies into the active env
	pip install -r requirements.txt -r requirements-dev.txt -r requirements-mcp.txt

test: ## Run the pytest unit suite (no network/API key needed)
	python -m pytest tests/ -q

lint: ## Ruff lint gate (same as CI)
	ruff check .

build: ## Discover + parse active Build models into the SQLite DB (no API key)
	python audit_catalog.py --database "$(DB)" build --workers "$(WORKERS)" --timeout "$(TIMEOUT)"

providers: ## Fetch OpenRouter/Nous/opencode/Blackbox/Vercel model catalogs (no API key)
	python providers.py --database "$(DB)" --output exports --timeout "$(TIMEOUT)"

verify: ## Live-test free-endpoint models (needs NVIDIA_API_KEY; VERIFY_RESUME=1 to continue)
	@if [ "$(VERIFY_RESUME)" = "1" ]; then RESUME=--resume; else RESUME=; fi; \
	python audit_catalog.py --database "$(DB)" verify $$RESUME --rpm "$(RPM)" --timeout "$(VERIFY_TIMEOUT)"

upstreams: ## Cross-check stored endpoints against official Build/docs upstreams
	python audit_upstreams.py --database "$(DB)" --output exports --workers "$(WORKERS)" --timeout "$(TIMEOUT)"

finalize: ## Compute tiered 100%% audit coverage
	python finalize_audit.py --database "$(DB)" --output exports --workers "$(WORKERS)" --timeout "$(TIMEOUT)"

export: ## Export the active catalog (JSON/MD/CSV)
	python audit_catalog.py --database "$(DB)" export --output exports

unified: ## Export the union of Build + gateway inventory
	python export_unified.py --database "$(DB)" --output unified-output

strict: ## Export only live-inference-passed models (run after `make verify`)
	python export_strict.py --database "$(DB)" --output strict-output

validate: ## Structural + data-integrity validation
	python validate_project.py --database "$(DB)"

dashboard: ## Generate the self-contained HTML dashboard (exports/dashboard.html)
	python dashboard.py --database "$(DB)" --output exports/dashboard.html

catalog: build providers upstreams finalize export unified validate dashboard ## Full key-less pipeline + validation

service: ## Run the read-only catalog HTTP API on 127.0.0.1:8787
	python catalog_service.py --database "$(DB)"

mcp: ## Run the MCP server over stdio (for Claude Desktop / Claude Code)
	python mcp_server.py --database "$(DB)"

mcp-http: ## Run the MCP server + dashboard over Streamable HTTP on 127.0.0.1:9100
	python mcp_server.py --database "$(DB)" --transport http --port 9100

image: ## Build the catalog_service Docker image (serve data/ read-only)
	docker build -t nvidia-nim-catalog .

ci-local: ## Reproduce the CI key-less pipeline locally
	chmod +x bin/*.sh && NIM_VERIFY=0 bin/update-catalog.sh

clean: ## Remove generated DBs and export directories
	rm -rf data exports unified-output strict-output nvidia-build-comprehensive
