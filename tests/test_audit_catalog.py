"""Unit tests for the pure helpers in audit_catalog.py.

Covers the served-id selection, smoke-payload construction (incl. the
text-only content-list flattening fix), upstream joining, deprecation date
semantics, and deterministic hashing.
"""
import datetime

import audit_catalog as A


# --- norm -----------------------------------------------------------------

def test_norm_folds_separators_and_case():
    assert A.norm("Meta/Llama-3_1-8b") == "meta/llama-3-1-8b"
    assert A.norm("nvidia/cosmos-transfer2_5-2b") == "nvidia/cosmos-transfer2-5-2b"


# --- is_deprecated --------------------------------------------------------

def _res(dep):
    return {"attributes": [{"key": "DEPRECATION", "value": dep}] if dep else []}


def test_deprecation_future_date_is_active():
    future = (datetime.date.today() + datetime.timedelta(days=30)).strftime("%m/%d/%Y")
    assert A.is_deprecated(_res(future)) is False


def test_deprecation_past_date_is_deprecated():
    past = (datetime.date.today() - datetime.timedelta(days=30)).strftime("%m/%d/%Y")
    assert A.is_deprecated(_res(past)) is True


def test_deprecation_missing_is_active():
    assert A.is_deprecated(_res(None)) is False


def test_deprecation_garbage_value_is_deprecated():
    # Unparseable date -> treat as deprecated (safe default).
    assert A.is_deprecated(_res("not-a-date")) is True


# --- choose_served_id -----------------------------------------------------

def test_choose_served_id_prefers_build_example():
    page = {"operations": [{"examples": [{"requestJson": '{"model": "meta/llama-3.1-8b-instruct"}'}]}]}
    sid, source = A.choose_served_id("meta/llama-3_1-8b-instruct", page, [])
    assert sid == "meta/llama-3.1-8b-instruct" and source == "build-example"


def test_choose_served_id_gateway_normalized_match():
    page = {"operations": []}
    sid, source = A.choose_served_id("upstage/solar-10_7b-instruct", page, ["upstage/solar-10.7b-instruct"])
    assert sid == "upstage/solar-10.7b-instruct" and source == "gateway-normalized-match"


def test_choose_served_id_fallback_dotted():
    page = {"operations": []}
    sid, source = A.choose_served_id("meta/llama-3_1-8b-instruct", page, [])
    assert sid == "meta/llama-3.1-8b-instruct" and source == "build-path-fallback"


def test_choose_served_id_cosmos_keeps_underscore():
    page = {"operations": []}
    sid, _ = A.choose_served_id("nvidia/cosmos-transfer2_5-2b", page, [])
    assert sid == "nvidia/cosmos-transfer2_5-2b"


# --- smoke_payload (incl. content-list flattening fix) --------------------

def _model_row(served_id):
    # smoke_payload reads model["served_model_id"] (dict/Row access).
    return {"served_model_id": served_id}


def _op(request_json, path="/chat/completions", transport="http-json"):
    return {"transport": transport, "path": path, "request_json": request_json}


def test_smoke_payload_flattens_text_only_list_content():
    # Build example uses list-form text content; a text-only endpoint 400s on it.
    rj = '{"model":"upstage/solar-10.7b-instruct","messages":[{"role":"user","content":[{"type":"text","text":"Write a limerick"}]}]}'
    payload, reason = A.smoke_payload(_model_row("upstage/solar-10.7b-instruct"), _op(rj))
    assert reason is None
    content = payload["messages"][0]["content"]
    assert isinstance(content, str), "text-only list must be flattened to a string"
    assert payload["model"] == "upstage/solar-10.7b-instruct"


def test_smoke_payload_keeps_multimodal_list_with_image():
    rj = ('{"model":"x/y","messages":[{"role":"user","content":'
          '[{"type":"text","text":"hi"},{"type":"image_url","image_url":{"url":"http://e/x.jpg"}}]}]}')
    payload, reason = A.smoke_payload(_model_row("x/y"), _op(rj, path="/chat/completions"))
    assert reason is None
    assert isinstance(payload["messages"][0]["content"], list)


def test_smoke_payload_string_content_minimized():
    rj = '{"model":"x/y","messages":[{"role":"user","content":"long prompt"}],"max_tokens":999}'
    payload, reason = A.smoke_payload(_model_row("x/y"), _op(rj))
    assert payload["messages"][0]["content"] == "Reply OK"
    assert payload["max_tokens"] <= 8


def test_smoke_payload_embeddings_and_ranking():
    emb, _ = A.smoke_payload(_model_row("nvidia/nv-embed-v1"), _op('{"model":"nvidia/nv-embed-v1"}', path="/embeddings"))
    assert emb["input"] and emb.get("input_type") == "query"
    rk, _ = A.smoke_payload(_model_row("nvidia/rerank"), _op('{"model":"nvidia/rerank"}', path="/ranking"))
    assert "passages" in rk


def test_smoke_payload_skips_non_http_json():
    _, reason = A.smoke_payload(_model_row("x/y"), _op(None, transport="grpc"))
    assert reason == "unsupported_or_specialized_transport"


def test_smoke_payload_skips_expensive_custom_ops():
    # Video/scene generation payloads are not smoke-tested.
    rj = '{"scene_id":"abc","num_output_frames":10}'
    _, reason = A.smoke_payload(_model_row("nvidia/cosmos"), _op(rj, path="/custom/gen"))
    assert reason == "custom_or_expensive_operation"


# --- join_upstream --------------------------------------------------------

def test_join_upstream_basic():
    assert A.join_upstream("https://integrate.api.nvidia.com/v1", "/chat/completions") == \
        "https://integrate.api.nvidia.com/v1/chat/completions"


def test_join_upstream_avoids_double_v1():
    # OpenAPI server ends in /v1 and path starts with /v1/ -> must not double it.
    assert A.join_upstream("https://ai.api.nvidia.com/v1", "/v1/cosmos/nvidia/x") == \
        "https://ai.api.nvidia.com/v1/cosmos/nvidia/x"


def test_join_upstream_adds_scheme():
    assert A.join_upstream("example.com", "/p").startswith("https://")


# --- opid (deterministic hash) -------------------------------------------

def test_opid_is_deterministic_and_length():
    a = A.opid("meta/llama-3.1", {"method": "POST", "path": "/chat/completions"})
    b = A.opid("meta/llama-3.1", {"method": "POST", "path": "/chat/completions"})
    assert a == b and len(a) == 24
    c = A.opid("meta/llama-3.1", {"method": "GET", "path": "/chat/completions"})
    assert a != c  # different method -> different id


# --- find_request_models --------------------------------------------------

def test_find_request_models_extracts_unique():
    page = {"operations": [
        {"examples": [{"requestJson": '{"model":"x/y"}'}, {"requestJson": '{"model":"x/y"}'}]},
        {"examples": [{"requestJson": "not json"}]},
    ]}
    assert A.find_request_models(page) == ["x/y"]


# --- code generation smoke ------------------------------------------------

def test_curl_and_node_code_have_model_and_auth():
    op = {"method": "POST", "path": "/chat/completions",
          "url": "https://integrate.api.nvidia.com/v1/chat/completions",
          "transport": "http-json", "body": {"model": "x/y", "messages": []}}
    curl, runnable = A.curl_code(op)
    assert runnable and "NVIDIA_API_KEY" in curl and "x/y" in curl
    node, runnable = A.node_code(op)
    assert runnable and "NVIDIA_API_KEY" in node


def test_grpc_code_is_documentation_not_runnable():
    op = {"method": "POST", "url": "grpc://grpc.nvcf.nvidia.com:443", "transport": "grpc"}
    curl, runnable = A.curl_code(op)
    assert runnable is False and "grpcurl" in curl


def test_modality_drops_placeholder_when_real_tag_found():
    # audit_catalog.modality() merges page modalities with label/description
    # keywords; "other/custom" must not survive alongside real tags.
    page = {"modalities": ["other/custom"]}
    r = {"description": "Protein structure prediction", "labels": {}}
    mods = A.modality(page, r)
    assert "biology" in mods and "other/custom" not in mods


def test_modality_keeps_placeholder_when_nothing_matches():
    page = {"modalities": []}
    r = {"description": "A model.", "labels": {}}
    assert A.modality(page, r) == ["other/custom"]


# --- python_code example generator ------------------------------------------

def test_python_code_http_json_parses_and_has_model():
    import ast
    op = {"method": "POST", "path": "/chat/completions",
          "url": "https://integrate.api.nvidia.com/v1/chat/completions",
          "transport": "http-json",
          "body": {"model": "x/y", "messages": [{"role": "user", "content": "Hello"}], "stream": False}}
    code, runnable = A.python_code(op)
    assert runnable is True
    ast.parse(code)  # must be valid Python
    assert "'model': 'x/y'" in code
    assert "NVIDIA_API_KEY" in code
    assert "False" in code  # JSON false -> Python False


def test_python_code_image_placeholder_becomes_base64_read():
    import ast
    op = {"method": "POST", "path": "/chat/completions",
          "url": "https://integrate.api.nvidia.com/v1/chat/completions",
          "transport": "http-json",
          "body": {"model": "x/y", "messages": [{"role": "user", "content": [
              {"type": "image_url", "image_url": {"url": "data:image/png;base64,REPLACE_WITH_BASE64"}}]}]}}
    code, runnable = A.python_code(op)
    assert runnable is True
    ast.parse(code)
    assert "image_b64" in code and "REPLACE_WITH_BASE64" not in code


def test_python_code_non_http_transports():
    grpc_code, grpc_ok = A.python_code({"method": "POST", "path": "", "url": "grpc://grpc.nvcf.nvidia.com:443",
                                        "transport": "grpc", "body": None})
    assert grpc_ok is False and "grpc" in grpc_code
    doc_code, doc_ok = A.python_code({"method": "POST", "path": "", "url": "https://build.nvidia.com/x/y",
                                      "transport": "documentation-only", "body": None})
    assert doc_ok is False
    get_code, get_ok = A.python_code({"method": "GET", "path": "/status/{requestId}",
                                      "url": "https://api.x/v1/status/{requestId}",
                                      "transport": "http-json", "body": None})
    assert get_ok is True and "request_id" in get_code
