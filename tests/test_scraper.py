"""Unit tests for the pure helpers in nvidia_build_catalog_scraper.py.

These cover the data-correctness invariants that have historically regressed:
model-ID validation/de-dup, page classification, modality inference, and the
JSON/Flight extraction primitives.
"""
import nvidia_build_catalog_scraper as S


# --- _valid_model_id / _normalize_segment ---------------------------------

def test_valid_model_id_keeps_publisher_match():
    assert S._valid_model_id("meta/llama-3.1-8b-instruct", "meta") is True
    assert S._valid_model_id("meta/llama-3_1-8b-instruct", "meta") is True
    assert S._valid_model_id("Meta/Llama-3.1", "meta") is True  # case-insensitive publisher


def test_valid_model_id_rejects_cross_contamination():
    # meta/llama mentioned in a MiniMax page's example must not leak in.
    assert S._valid_model_id("meta/llama-3.3-70b-instruct", "minimaxai") is False
    assert S._valid_model_id("minimaxai/minimax-m2.7", "thinkingmachines") is False


def test_valid_model_id_rejects_staging_and_paths():
    assert S._valid_model_id("stg/nvidia", "nvidia") is False
    assert S._valid_model_id("stg/nvidia/llama-3.1-nemotron-nano-vl-8b-v1", "nvidia") is False
    assert S._valid_model_id("internal/foo", "internal") is False
    assert S._valid_model_id("dev/model-x", "dev") is False


def test_valid_model_id_rejects_malformed():
    assert S._valid_model_id("novid", "nvidia") is False          # no slash
    assert S._valid_model_id("nvidia/", "nvidia") is False        # empty tail
    assert S._valid_model_id("/nvidia", "") is False


# --- _dedupe_model_ids ----------------------------------------------------

def test_dedupe_collapses_casing_only_duplicates():
    ids = {"MiniMaxAI/MiniMax-M2.7", "minimaxai/minimax-m2.7"}
    out = S._dedupe_model_ids(ids, "minimaxai/minimax-m2.7")
    assert out == ["minimaxai/minimax-m2.7"]


def test_dedupe_keeps_separator_variants_distinct():
    # dotted served id vs underscored URL slug differ by separator, not casing.
    ids = {"meta/llama-3.1-8b-instruct", "meta/llama-3_1-8b-instruct"}
    out = S._dedupe_model_ids(ids, "meta/llama-3_1-8b-instruct")
    assert sorted(out) == ["meta/llama-3.1-8b-instruct", "meta/llama-3_1-8b-instruct"]


def test_dedupe_single_passes_through():
    assert S._dedupe_model_ids({"nvidia/nemotron-4"}, "nvidia/nemotron-4") == ["nvidia/nemotron-4"]


# --- classify_page_type ---------------------------------------------------

def test_classify_blueprint_vs_model_vs_other():
    assert S.classify_page_type("LLM Router Blueprint by NVIDIA", False, []) == "blueprint"
    assert S.classify_page_type("Llama 3.1 Model by Meta", False, []) == "model"
    assert S.classify_page_type("Some page", True, []) == "model"      # has openapi
    assert S.classify_page_type("Some page", False, [{"path": "/x"}]) == "model"
    assert S.classify_page_type(None, False, []) == "other"


# --- find_model_ids -------------------------------------------------------

def test_find_model_ids_from_dict():
    spec = {"model": "meta/llama-3.1-8b-instruct", "other": {"model": "nvidia/nemotron"}}
    assert S.find_model_ids(spec) == {"meta/llama-3.1-8b-instruct", "nvidia/nemotron"}


def test_find_model_ids_from_embedded_json_string():
    # Escaped JSON inside a Build Flight chunk.
    chunk = '{"requestJson":"{\\"model\\":\\"z-ai/glm-5.2\\",\\"messages\\":[]}"}'
    assert S.find_model_ids(chunk) == {"z-ai/glm-5.2"}


def test_find_model_ids_ignores_non_model_keys():
    assert S.find_model_ids({"owner": "meta/x", "model_id": "nvidia/y"}) == set()


# --- fallback_for_model ---------------------------------------------------

def test_fallback_embedding_vs_chat():
    emb = S.fallback_for_model("nvidia/nv-embed-v1")
    assert emb["endpoint"] == "/embeddings" and emb["example_body"]["model"] == "nvidia/nv-embed-v1"
    chat = S.fallback_for_model("meta/llama-3.1-8b-instruct")
    assert chat["endpoint"] == "/chat/completions" and "messages" in chat["example_body"]


# --- markdown / merge integration on synthetic pages ----------------------

def test_merge_and_markdown_roundtrip_handles_blueprints():
    page = {
        "build_url": "https://build.nvidia.com/nvidia/foo",
        "build_path": "nvidia/foo",
        "title": "Foo Model by NVIDIA",
        "description": "desc",
        "operations": [],
        "guides": [],
        "model_ids": ["nvidia/foo"],
        "has_openapi": True,
        "page_bytes": 10,
        "page_type": "model",
        "modalities": ["text/chat"],
    }
    blueprint = dict(page, build_path="nvidia/bar", title="Bar Blueprint by NVIDIA",
                     model_ids=["nvidia/bar"], page_type="blueprint", has_openapi=False)
    data = S.merge([], [page, blueprint])
    assert data["build_model_count"] == 1
    assert data["build_blueprint_count"] == 1
    md = S.markdown(data)
    assert "Build catalog and exact usage" in md
    assert "NVIDIA AI Blueprints" in md
    assert "nvidia/bar" in md


def test_flight_strings_and_raw_json_objects():
    # Minimal Next.js Flight payload: a push with two elements [id, json-string].
    html = '<script>self.__next_f.push(["1","{\\"openAPISpec\\":{\\"servers\\":\\"x\\"}}"])</script>'
    chunks = S.flight_strings(html)
    assert chunks and "openAPISpec" in chunks[0]
    objs = S.raw_json_objects(chunks, "openAPISpec")
    assert objs and objs[0]["servers"] == "x"


# --- infer_modality / _prose_lines ------------------------------------------

_PLAYGROUND_JS = (
    'const mediaConfig = {"image": {"mimetypes": {".png": "image/png", ".jpg": "image/jpeg"}}, '
    '"video": {"mimetypes": {}}, "audio": {"mimetypes": {}, "defaultformat": "wav"}};\n'
    "const stripnulls = (x) => x;\n"
)


def test_prose_lines_drops_embedded_javascript():
    assert S._prose_lines(_PLAYGROUND_JS) == ""
    mixed = "This model understands speech input.\n" + _PLAYGROUND_JS
    assert "speech" in S._prose_lines(mixed)
    assert "mimetypes" not in S._prose_lines(mixed)


def test_infer_modality_ignores_playground_media_map():
    # Regression: every Build page embeds a JS media map mentioning
    # "video"/"audio", which used to mis-tag vision-only models.
    record = {
        "title": "Llama 3.2 11B Vision Instruct",
        "description": "Cutting-edge vision-language model excelling in reasoning from images.",
        "operations": [{"path": "/chat/completions", "summary": "Chat"}],
        "guides": [{"language": "javascript", "content": _PLAYGROUND_JS}],
    }
    mods = S.infer_modality(record)
    assert "image/vision" in mods
    assert "audio/speech" not in mods
    assert "video" not in mods


def test_infer_modality_still_detects_real_speech_models():
    record = {
        "title": "Riva ASR",
        "description": "Automatic speech recognition that transcribes audio to text.",
        "operations": [],
        "guides": [],
    }
    mods = S.infer_modality(record)
    assert "audio/speech" in mods


def test_infer_modality_no_signal_falls_back():
    assert S.infer_modality({"title": "", "description": "", "operations": [], "guides": []}) == ["other/custom"]
