# Legal Documentation

This document provides a comprehensive legal review of the NVIDIA NIM Model Fetcher project, covering licensing, terms of service, trademark usage, and redistribution rights.

## Table of Contents

1. [Project Overview](#project-overview)
2. [Data Sources](#data-sources)
3. [NVIDIA API Trial Terms of Service](#nvidia-api-trial-terms-of-service)
4. [Model-Specific Licenses](#model-specific-licenses)
5. [Trademark Usage](#trademark-usage)
6. [Repository License (MIT)](#repository-license-mit)
7. [Redistribution Decision](#redistribution-decision)
8. [Compliance Summary](#compliance-summary)
9. [Disclaimers](#disclaimers)

---

## Project Overview

The NVIDIA NIM Model Fetcher is a tool that aggregates and presents information about NVIDIA NIM (NVIDIA Inference Microservices) models available on [build.nvidia.com](https://build.nvidia.com). The project produces a JSON database (`nvidia-nim-model.json`) containing model metadata, live API test results, how-to-use guides with code examples, and deployment information.

---

## Data Sources

| Source | URL | Type | Access Method |
|--------|-----|------|---------------|
| NVIDIA Model Catalog (Markdown) | `https://build.nvidia.com/models.md` | Structured model list | Direct HTTP fetch |
| NVIDIA Model Catalog (Web UI) | `https://build.nvidia.com/models?pageSize=120` | Model detail pages | Web scraping (Playwright) |
| NVIDIA Integrate API | `https://integrate.api.nvidia.com/v1` | Live API testing | Authenticated API calls |
| NVIDIA NVCF API | `https://api.nvcf.nvidia.com/v2` | Function metadata | Authenticated API calls |

---

## NVIDIA API Trial Terms of Service

### Applicable Terms

The NVIDIA API Trial Terms of Service govern access to and use of NVIDIA's APIs, including the Integrate API (`integrate.api.nvidia.com`) and the model catalog data.

### Clause 2.6(h) - Prohibition on Scraping

> **Clause 2.6(h)**: "You shall not, and shall not permit any third party to: (h) scrape, crawl, spider, or use any automated means to access the Services or any content therein, except as expressly permitted in writing by NVIDIA."

### Impact on This Project

| Activity | Status | Compliance Notes |
|----------|--------|------------------|
| Fetching `models.md` catalog | ✅ Likely Permitted | Public static file, no authentication required |
| Scraping model detail pages (`build.nvidia.com/{publisher}/{model-slug}`) | ⚠️ **Potential Violation** | Automated access via Playwright; not expressly permitted in writing |
| Calling Integrate API (`/v1/chat/completions`, `/v1/embeddings`, `/v1/models`) | ✅ Permitted with API Key | Explicitly designed for programmatic access; requires valid API key from `build.nvidia.com/explore/discover` |
| Calling NVCF API | ✅ Permitted with API Key | Programmatic access intended |

### Risk Assessment

**Risk Level: MEDIUM**

- The web UI scraping of model detail pages (92 pages) technically violates Clause 2.6(h)
- NVIDIA has not issued a cease-and-desist or public statement against this specific use case
- The scraped data (how-to-use guides, code examples) is publicly visible to any browser user
- Mitigation: The project could restrict itself to only the `models.md` catalog and Integrate API, which are explicitly accessible

### Recommended Mitigation

1. **Document the risk** in this LEGAL.md (done)
2. **Consider removing web UI scraping** and relying solely on `models.md` + Integrate API
3. **Add rate limiting and respectful scraping practices** if web UI scraping continues
4. **Monitor for NVIDIA policy changes** or explicit permissions

---

## Model-Specific Licenses

Individual models in the NVIDIA NIM catalog may be governed by their own licenses. The most commonly referenced license for NVIDIA-published open models is **OpenMDW-1.1** (NVIDIA Open Model Derivative Works License v1.1).

### OpenMDW-1.1 Summary

| Aspect | Details |
|--------|---------|
| **Full Name** | NVIDIA Open Model Derivative Works License Version 1.1 |
| **Type** | Permissive with attribution and derivative work restrictions |
| **Commercial Use** | ✅ Permitted |
| **Modification** | ✅ Permitted |
| **Distribution** | ✅ Permitted (with conditions) |
| **Patent Grant** | ✅ Included |
| **Attribution Required** | ✅ Yes |
| **Derivative Work Notice** | ✅ Must include license and notice |

### Key OpenMDW-1.1 Requirements

1. **Attribution**: Retain copyright, patent, trademark, and attribution notices
2. **License Inclusion**: Include a copy of OpenMDW-1.1 with distributions
3. **Derivative Works**: Modified versions must carry prominent notices of changes
4. **No Trademark License**: Does not grant rights to NVIDIA trademarks
5. **No Warranty**: Provided "as is" without warranty

### Model License Status in This Project

| Model Category | License | Status |
|----------------|---------|--------|
| NVIDIA Nemotron models | OpenMDW-1.1 (typically) | Referenced in model cards |
| NVIDIA Research models (Cosmos, Evo2, etc.) | OpenMDW-1.1 or custom | Varies by model |
| Third-party models (Black Forest Labs, Mistral, etc.) | Publisher's license | Varies (Apache-2.0, custom, etc.) |
| Riva ASR/TTS models | NVIDIA Riva license | Proprietary/Restricted |

**Note**: This project does **not** distribute model weights, only metadata and usage examples. Model weights are accessed via NVIDIA's hosted APIs.

---

## Trademark Usage

### NVIDIA Trademarks Used

| Trademark | Usage in Project | Compliance |
|-----------|------------------|------------|
| **NVIDIA** | Project name, documentation, model references | Nominative fair use (referring to NVIDIA products) |
| **NIM** / **NVIDIA Inference Microservices** | Project name, documentation, API references | Nominative fair use |
| **NGC** / **NVIDIA GPU Cloud** | API endpoint references | Nominative fair use |
| **NVCF** / **NVIDIA Cloud Functions** | API endpoint references | Nominative fair use |
| **Nemotron** | Model names (e.g., `nvidia/nemotron-3-ultra`) | Nominative fair use (model identifiers) |
| **Cosmos**, **Evo**, **Riva**, **cuOpt** | Model names | Nominative fair use |

### Trademark Compliance Requirements

1. **No implied endorsement**: Project must not suggest NVIDIA endorsement
2. **Nominative fair use only**: Use marks only to identify NVIDIA products
3. **No logo usage**: Project does not use NVIDIA logos
4. **Clear disclaimer**: "Not affiliated with NVIDIA" prominently displayed

---

## Repository License (MIT)

### Scope of MIT License

The MIT License in `LICENSE` applies **only** to:

- ✅ Repository source code (`.py`, `.sh`, `.json` schema files)
- ✅ Documentation (`README.md`, `CONTRACT.md`, `SECURITY.md`, `LEGAL.md`)
- ✅ Configuration files (`requirements.txt`, `env_config.py`)
- ✅ Build/test scripts

### Explicitly NOT Covered by MIT License

- ❌ **Model data** in `nvidia-nim-model.json` (sourced from NVIDIA catalog)
- ❌ **Model weights/artifacts** (not distributed by this project)
- ❌ **NVIDIA API responses** (live test results)
- ❌ **Scraped how-to-use content** (from build.nvidia.com)
- ❌ **Third-party model metadata** (from publishers on NVIDIA catalog)

### License Notice in LICENSE File

> "Note: Data in nvidia-nim-model.json is sourced from NVIDIA catalog and subject to NVIDIA API Trial Terms of Service and model-specific licenses (e.g., OpenMDW-1.1). This MIT license applies only to repository code and documentation, not to the model data."

---

## Redistribution Decision

### Decision: **CONDITIONAL REDISTRIBUTION PERMITTED WITH RESTRICTIONS**

### Rationale

| Factor | Assessment |
|--------|------------|
| **NVIDIA API Trial ToS 2.6(h)** | Prohibits scraping; web UI scraping is non-compliant |
| **models.md catalog** | Public static file; likely permissible to redistribute |
| **Integrate API responses** | User's own API calls; user owns their test results |
| **Model metadata (names, IDs, descriptions)** | Factual information; minimal creativity threshold |
| **How-to-use guides (scraped)** | Copyrightable content; redistribution risky |
| **Code examples (scraped)** | Copyrightable; but shown publicly on web UI |
| **Model licenses (OpenMDW-1.1)** | Permit redistribution of model info with attribution |

### Redistribution Rules for This Project

#### ✅ PERMITTED to Redistribute (in `nvidia-nim-model.json`)

1. Model identifiers and names (factual)
2. Publisher names (factual)
3. Model descriptions from `models.md` (catalog summary)
4. API endpoint URLs (public knowledge)
5. User's own live API test results
6. Model modalities, types, context windows (factual/specs)
7. Links to NVIDIA detail pages (URLs are not copyrightable)

#### ⚠️ CONDITIONAL - Redistribute with Attribution

1. **How-to-use content** (code examples, invoke URLs, parameters)
   - Must attribute to NVIDIA/build.nvidia.com
   - Should include "Source: NVIDIA build.nvidia.com model detail page"
   - Consider removing if NVIDIA objects

2. **Deployment partner info** (pricing, endpoints)
   - Factual/commercial info; likely permissible
   - Attribute to NVIDIA catalog

#### ❌ NOT PERMITTED to Redistribute (or High Risk)

1. **Full scraped HTML/content** from model detail pages
2. **NVIDIA branding/logos** (not currently in JSON)
3. **Proprietary model weights** (never in this project)
4. **Any content behind authentication** (not applicable)

### Implementation Decision

**Current Approach**: Continue distributing `nvidia-nim-model.json` with:
- Clear licensing disclaimers (in LICENSE, NOTICE, README, LEGAL.md)
- Attribution to NVIDIA sources
- Removal of verbatim scraped how-to-use text (replace with summaries)
- Option to generate database locally from authorized sources only

**Future Improvement**: Provide a "clean" generation script that uses only:
- `models.md` (public catalog)
- Integrate API (with user's own API key)
- NVCF API (with user's own API key)

---

## Compliance Summary

| Requirement | Status | Location |
|-------------|--------|----------|
| MIT License for code/docs | ✅ Compliant | `LICENSE` |
| NVIDIA attribution | ✅ Compliant | `NOTICE`, `README.md`, `LEGAL.md` |
| Trademark disclaimers | ✅ Compliant | `NOTICE`, `README.md`, `LEGAL.md` |
| Model license acknowledgment | ✅ Compliant | `LICENSE` note, `LEGAL.md` |
| ToS clause 2.6(h) documented | ✅ Documented | `LEGAL.md` (this file) |
| Redistribution decision documented | ✅ Documented | `LEGAL.md` (this file) |
| "Not affiliated" disclaimer | ✅ Compliant | `NOTICE`, `README.md` |
| OpenMDW-1.1 referenced | ✅ Documented | `LICENSE` note, `LEGAL.md` |

---

## Disclaimers

### Standard Disclaimer (used in NOTICE, README, LEGAL.md)

> **This project is not affiliated with, endorsed by, or sponsored by NVIDIA Corporation.**
>
> **NVIDIA, NIM, NGC, NVCF, Nemotron, Cosmos, Evo, Riva, cuOpt, and other marks are trademarks of NVIDIA Corporation.**
>
> **Model data in this repository is sourced from the NVIDIA NIM Model Catalog (build.nvidia.com) and NVIDIA Integrate API (integrate.api.nvidia.com). Use of model data is subject to the NVIDIA API Trial Terms of Service and individual model licenses (e.g., NVIDIA Open Model Derivative Works License v1.1 / OpenMDW-1.1).**
>
> **The MIT license in this repository applies ONLY to the repository's source code and documentation, NOT to the model data, model metadata, or any content sourced from NVIDIA services.**

### Per-File Disclaimer Placement

| File | Disclaimer Type |
|------|-----------------|
| `LICENSE` | Scope limitation note (MIT applies to code/docs only) |
| `NOTICE` | Full attribution + trademark + ToS notice |
| `README.md` | Prominent "Not affiliated" + trademark + license notice |
| `LEGAL.md` | Complete legal review (this document) |
| `nvidia-nim-model.json` | `source.legal_notice` field (recommended addition) |

---

## Legal Review Log

| Date | Reviewer | Scope | Outcome |
|------|----------|-------|---------|
| 2026-12-03 | Internal (automated) | Full legal review per Task 4.3 | Documented in this file; conditional redistribution approved with disclaimers |

---

## Contact

For legal questions regarding this project, please open an issue in the repository or consult with legal counsel familiar with:
- NVIDIA API Trial Terms of Service
- OpenMDW-1.1 license
- Software licensing and trademark law
- Computer Fraud and Abuse Act (CFAA) implications of scraping

---

*Last Updated: 2026-12-03*
*Version: 1.0*