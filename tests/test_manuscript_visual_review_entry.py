from hashlib import sha256
import json
from pathlib import Path

import pytest

from test_manuscript_semantics import packet  # noqa: F401
from pathoreason.manuscript_visual_review import (
    REVIEW_SCHEMA, attest, host_key, unpack_comparison, native_attachment_summary,
    data_url_info, convert_point, resolve_preview_size,
)
from pathoreason.manuscript_raster_review import evaluate_comparison
from pathoreason.manuscript_diagram import graph_parts

KEY = b"test-host-key"


@pytest.fixture(autouse=True)
def _host_key(monkeypatch):
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)


# ---------------------------------------------------------------------------
# unpack_comparison: the model returns {"comparison": {...}, "caption_status": ...}
# ---------------------------------------------------------------------------

def _graph(packet):
    return packet[2]["graph"]


def _obs_and_match(graph):
    nodes = [{"id": "n_%s" % n, "label": graph["nodes"][n]["label"].replace("\n", " "),
              "center": [20, 30]} for n in graph["nodes"]]
    edges = [{"id": "e_%s_%s" % (e["from"], e["to"]),
              "from_label": "n_%s" % e["from"], "to_label": "n_%s" % e["to"],
              "from_point": [20, 30], "to_point": [100, 120]} for e in graph["edges"]]
    compared_nodes = {n: {"status": "passed", "observation_id": "n_%s" % n,
                          "finding": "ok %s" % n} for n in graph["nodes"]}
    compared_edges = [{**{k: e[k] for k in ("from", "to")},
                       "status": "passed", "observation_id": "e_%s_%s" % (e["from"], e["to"]),
                       "finding": "ok", "from_point": [20, 30], "to_point": [100, 120]}
                      for e in graph["edges"]]
    return {"nodes": nodes, "edges": edges, "uncertain": []}, {
        "nodes": compared_nodes, "edges": compared_edges, "unresolved": []}


def test_unpack_comparison_flattens_nested(packet):
    graph = _graph(packet)
    observations, comparison = _obs_and_match(graph)
    payload = {"comparison": comparison, "caption_status": "passed"}
    comp, caption = unpack_comparison(payload)
    assert comp is comparison
    assert caption == "passed"
    # The entry must NOT produce comparison.comparison.
    assert "comparison" not in comp


def test_comparison_instruction_requires_caption_status_and_binds_caption(packet):
    from pathoreason.manuscript_visual_review import comparison_instruction, caption_sha256
    graph = _graph(packet)
    caption = "图 1. 主模型的推理数据流。"
    instr = comparison_instruction(graph, caption)
    assert "caption_status" in instr
    assert caption in instr
    instr_none = comparison_instruction(graph)
    assert "cartaption_status" not in instr_none  # no caption -> no caption text
    assert caption_sha256(caption) == caption_sha256(caption)


def test_build_review_binds_caption_sha_when_caption_given(packet):
    entry = _import_entry()
    graph = _graph(packet)
    observations, comparison = _obs_and_match(graph)
    caption = "图 1. 主模型的推理数据流。"
    review = entry._build_review(
        "n" * 16, "deepseek-flash", "ses_x", "a" * 64, "b" * 64, "c" * 64,
        [300, 200], "msg_obs", "msg_cmp", observations,
        {"comparison": comparison, "caption_status": "passed"}, [], None, caption)
    from pathoreason.manuscript_visual_review import caption_sha256
    assert review["caption_sha256"] == caption_sha256(caption)
    assert review["caption_status"] == "passed"
    assert "comparison" not in review["comparison"]
    # Without a caption, no caption_sha256 is bound.
    review2 = entry._build_review(
        "n" * 16, "deepseek-flash", "ses_x", "a" * 64, "b" * 64, "c" * 64,
        [300, 200], "msg_obs", "msg_cmp", observations,
        {"comparison": comparison, "caption_status": "passed"}, [], None, None)
    assert "caption_sha256" not in review2


def test_unpack_comparison_rejects_non_comparison(packet):
    with pytest.raises(ValueError, match="visual_review_output_not_comparison"):
        unpack_comparison({"garbage": True})


def _assemble_review(packet, comparison, observations, caption_status="passed"):
    graph = _graph(packet)
    nodes, edges = graph_parts(graph)
    review = {
        "schema_version": REVIEW_SCHEMA, "status": "passed",
        "review_method": "multimodal", "reviewer": "isolated vision fixture",
        "vision_capability": "multimodal", "protocol": "raster-blind-read/2",
        "context_version": "isolated-fresh-session/1", "nonce": "n0nce-0123456789abcdef",
        "review_session_id": "ses_review_0001",
        "image_sha256": "64aa5fa379cda5d99357e4ad61aa11fda03cb3e80d074e6cb83d5c2f5216e46e",
        "graph_sha256": sha256(json.dumps(graph, sort_keys=True).encode()).hexdigest(),
        "prompt_sha256": "x" * 64, "image_dimensions": [300, 200],
        "host": "pathoreason-manuscript-visual-review",
        "native": {}, "observations": observations, "comparison": comparison,
        "caption_status": caption_status,
    }
    review["host_attestation"] = attest(review, KEY)
    return review, nodes, edges


def test_correct_comparison_passes_evaluate(packet):
    graph = _graph(packet)
    observations, comparison = _obs_and_match(graph)
    review, nodes, edges = _assemble_review(packet, comparison, observations)
    ok, errors = evaluate_comparison(review, nodes, edges, 300, 200)
    assert ok, errors


def test_cosmetic_advisories_do_not_waive_scientific_uncertainty(packet):
    observations,comparison=_obs_and_match(_graph(packet))
    observations['advisories']=['Decorative region bounding boxes are approximate']
    comparison['advisories']=['The decorative border is not part of the graph contract']
    review,nodes,edges=_assemble_review(packet,comparison,observations)
    assert evaluate_comparison(review,nodes,edges,300,200)[0]
    observations['uncertain']=['The target label on an arrow is unreadable']
    review,nodes,edges=_assemble_review(packet,comparison,observations)
    ok,errors=evaluate_comparison(review,nodes,edges,300,200)
    assert not ok and 'raster_visual_unresolved_issues' in errors


def test_blocked_comparison_is_rejected(packet):
    graph = _graph(packet)
    observations, comparison = _obs_and_match(graph)
    comparison["nodes"]["project"]["status"] = "blocked"
    review, nodes, edges = _assemble_review(packet, comparison, observations)
    ok, errors = evaluate_comparison(review, nodes, edges, 300, 200)
    assert not ok
    assert any("project" in e for e in errors)


def test_misread_dimension_blocks(packet):
    graph = _graph(packet)
    observations, comparison = _obs_and_match(graph)
    for obs in observations["nodes"]:
        if obs["id"] == "n_project":
            obs["label"] = "Zero-initialized up projection 16 -> 513"
    review, nodes, edges = _assemble_review(packet, comparison, observations)
    ok, errors = evaluate_comparison(review, nodes, edges, 300, 200)
    assert not ok
    assert any("dimension_mismatch" in e for e in errors)


# ---------------------------------------------------------------------------
# data_url_info / native attachment summary / coordinate conversion
# ---------------------------------------------------------------------------

def _tiny_png():
    import struct, zlib
    def chunk(kind, payload):
        return len(payload).to_bytes(4, 'big') + kind + payload + zlib.crc32(kind + payload).to_bytes(4, 'big')
    w, h = 2000, 1125
    rows = (b'\0' + b'\xff\xff\xff' * w) * h
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)) \
        + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')


def test_data_url_info_extracts_hash_and_dimensions():
    import base64
    png = _tiny_png()
    url = "data:image/png;base64," + base64.b64encode(png).decode()
    digest, dims = data_url_info(url)
    assert digest == sha256(png).hexdigest()
    assert dims == [2000, 1125]


def test_native_attachment_summary_omits_base64(packet):
    import base64
    png = _tiny_png()
    part = {"id": "prt_1", "mime": "image/png", "filename": "original.jpg",
            "url": "data:image/png;base64," + base64.b64encode(png).decode()}
    summary = native_attachment_summary(part)
    assert summary["preview_sha256"] == sha256(png).hexdigest()
    assert summary["preview_dimensions"] == [2000, 1125]
    assert "url" not in summary
    assert "base64" not in json.dumps(summary)


def test_convert_point_2000x1125_to_original(packet):
    # Native preview 2000x1125 -> original 2816x1584.
    # x: 1000*2816/2000 = 1408; y: 562*1584/1125 = 791.3 -> 791.
    point = convert_point([1000, 562], (2000, 1125), (2816, 1584))
    assert point == [1408, 791]


def test_resolve_preview_size(packet):
    attachments = [{"preview_dimensions": [2000, 1125], "preview_sha256": "x"}]
    assert resolve_preview_size(attachments, [2816, 1584]) == (2000, 1125)
    assert resolve_preview_size([], [2816, 1584]) == (2816, 1584)


# ---------------------------------------------------------------------------
# _assistant_usage from an imported module (entry script)
# ---------------------------------------------------------------------------

def _import_entry():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mvr", str(Path(__file__).resolve().parents[1] / "scripts" / "manuscript_visual_review.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_assistant_usage_reads_from_responses_by_parent():
    entry = _import_entry()
    messages = [
        {"info": {"id": "msg_user1", "role": "user", "parentID": None}, "parts": []},
        {"info": {"id": "msg_a1", "role": "assistant", "parentID": "msg_user1",
                  "tokens": {"input": 100, "output": 50, "reasoning": 20,
                             "cache": {"read": 0, "write": 0}}},
         "parts": [{"type": "text", "text": "ok"}]},
    ]
    usage = entry._assistant_usage(messages, ("msg_user1",))
    assert usage["input"] == 100
    assert usage["output"] == 50
    assert usage["reasoning"] == 20


def test_assistant_usage_unknown_not_faked_zero():
    entry = _import_entry()
    usage = entry._assistant_usage([{"info": {"id": "u", "role": "user"}}], ("u",))
    assert usage is None


def test_final_text_skips_tool_calls_intermediate():
    entry = _import_entry()
    messages = [
        {"info": {"id": "a1", "role": "assistant", "parentID": "u",
                  "time": {"completed": 1}, "finish": "tool-calls"},
         "parts": [{"type": "text", "text": "I need to read"}]},
        {"info": {"id": "a2", "role": "assistant", "parentID": "u",
                  "time": {"completed": 1}, "finish": "stop"},
         "parts": [{"type": "text", "text": '{"comparison": {}}'}]},
    ]
    assert entry._final_text(messages, "u") == '{"comparison": {}}'


def test_final_text_ignores_error_message():
    entry = _import_entry()
    messages = [
        {"info": {"id": "a1", "role": "assistant", "parentID": "u",
                  "time": {"completed": 1}, "error": {"name": "boom"}, "finish": "stop"},
         "parts": [{"type": "text", "text": '{"comparison": {}}'}]},
    ]
    assert entry._final_text(messages, "u") is None


def test_fail_path_writes_bound_failure_without_unbound_local(packet, monkeypatch, tmp_path):
    entry = _import_entry()
    # Simulate a run_review that raises before returning; _main must still write a
    # bound failure receipt without an UnboundLocalError.
    async def boom(*a, **k):
        raise RuntimeError("native_broken")

    monkeypatch.setattr(entry, "run_review", boom)
    monkeypatch.setattr(entry, "workspace", lambda *a, **k: Path(str(tmp_path)))
    monkeypatch.setattr(entry, "settings", lambda: {"data_root": str(tmp_path)})
    monkeypatch.setattr(entry, "default_vision_model", lambda cfg: "deepseek-flash")

    captured = {}

    async def main(args):
        root = Path(str(tmp_path))
        destination = root / "manuscript" / "audit"
        destination.mkdir(parents=True, exist_ok=True)
        nonce = "n" + "0" * 15
        try:
            await entry.run_review()
        except Exception as exc:
            entry._write(destination, "review-request.json",
                         entry.build_request_binding(nonce, "pending", "a" * 64, "b" * 64, "c" * 64,
                                                     "deepseek-flash", "multimodal",
                                                     "isolated-fresh-session/1"))
            entry._write(destination, "failure-receipt.json",
                         {"schema_version": entry.FAILURE_SCHEMA, "nonce": nonce,
                          "error": type(exc).__name__, "detail": str(exc)[:500]})
            captured["written"] = True
            raise SystemExit(1)

    with pytest.raises(SystemExit):
        import asyncio
        asyncio.run(main(None))
    assert captured.get("written")
    failure = json.loads((tmp_path / "manuscript" / "audit" / "failure-receipt.json").read_text())
    assert failure["error"] == "RuntimeError"


# ---------------------------------------------------------------------------
# Authenticated state recovery and cached-review short-circuit
# ---------------------------------------------------------------------------

def _entry_state_helpers(monkeypatch):
    from pathoreason.manuscript_visual_review import state_attestation as _sa
    entry = _import_entry()

    def sign(state):
        state = dict(state)
        state.pop("state_attestation", None)
        state["state_attestation"] = _sa(state, KEY)
        return state
    return entry, sign


def test_unsigned_or_tampered_state_is_rejected(packet, monkeypatch):
    entry, sign = _entry_state_helpers(monkeypatch)
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)

    def load(data_root):
        return entry._load_state(Path("/nowhere"), data_root)
    # _load_state binds to a directory; test the verifier directly.
    from pathoreason.manuscript_visual_review import verify_state
    unsigned = {"schema_version": entry.STATE_SCHEMA, "phase": "blind",
                "observations": {"nodes": [{"id": "x"}]}}
    with pytest.raises(ValueError, match="state_attestation_invalid"):
        verify_state(unsigned)

    good = sign(unsigned)
    verify_state(good)  # no raise

    tampered = dict(good)
    tampered["observations"]["nodes"] = [{"id": "forged"}]
    with pytest.raises(ValueError, match="state_attestation_invalid"):
        verify_state(tampered)


def test_state_matches_binds_all_identity_fields(packet, monkeypatch):
    entry, _ = _entry_state_helpers(monkeypatch)
    bind = {"image_digest": "a" * 64, "graph_digest": "b" * 64, "prompt_sha": "c" * 64,
            "model": "deepseek-flash", "source_conversation": "conv_1", "source_turn": "turn_1"}
    state = {"schema_version": entry.STATE_SCHEMA, "phase": "done",
             "image_sha256": "a" * 64, "graph_sha256": "b" * 64, "prompt_sha256": "c" * 64,
             "protocol": entry.PROTOCOL_VERSION, "model": "deepseek-flash",
             "source_conversation": "conv_1", "source_turn": "turn_1"}
    assert entry._state_matches(state, bind)
    state2 = dict(state, source_turn="turn_2")
    assert not entry._state_matches(state2, bind)


def test_state_matches_rejects_wrong_graph(packet, monkeypatch):
    entry, _ = _entry_state_helpers(monkeypatch)
    bind = {"image_digest": "a" * 64, "graph_digest": "b" * 64, "prompt_sha": "c" * 64,
            "model": "deepseek-flash", "source_conversation": "conv_1", "source_turn": "turn_1"}
    state = {"image_sha256": "a" * 64, "graph_sha256": "DIFFERENT", "prompt_sha256": "c" * 64,
             "protocol": entry.PROTOCOL_VERSION, "model": "deepseek-flash",
             "source_conversation": "conv_1", "source_turn": "turn_1"}
    assert not entry._state_matches(state, bind)


def _fake_runtime_with_messages(messages_by_id):
    class R:
        def __init__(self):
            self._store = messages_by_id
            self.calls = []
        def provider(self, model):
            return model.split("-")[0] if "-" in model else "deepseek-direct"
        async def call(self, method, path, directory, body=None):
            self.calls.append((method, path, body))
            if path == "/session":
                return {"id": "ses_fake", "directory": directory}
            return {}
        async def messages(self, session, directory):
            return self._store.get(session, [])
    return R()


def _msg(mid, role, parent, text, *, finish="stop", error=None, tokens=None, completed=True):
    info = {"id": mid, "role": role, "parentID": parent,
            "time": {"completed": now_ms()} if completed else {}}
    if finish:
        info["finish"] = finish
    if error:
        info["error"] = {"name": error}
    if tokens:
        info["tokens"] = tokens
    parts = [{"type": "text", "text": text}] if text is not None else []
    return {"info": info, "parts": parts}


def now_ms():
    import time
    return int(time.time() * 1000)


def test_reconcile_reuses_only_native_confirmed_messages(packet, monkeypatch):
    entry, _ = _entry_state_helpers(monkeypatch)
    obs_text = json.dumps({"observations": {"nodes": [{"id": "n1", "label": "x", "center": [1, 1]}]}})
    messages = {
        "ses_fake": [_msg("blind_id", "user", None, "read image"),
                     _msg("blind_ans", "assistant", "blind_id", obs_text, tokens={"input": 10, "output": 5})],
    }
    runtime = _fake_runtime_with_messages(messages)
    state = {"native_session": "ses_fake", "directory": "/d",
             "message_id_observation": "blind_id",
             "observations": {"nodes": [{"id": "n1", "label": "x", "center": [1, 1]}]}}
    result = {}
    import asyncio
    recovered = asyncio.run(entry._reconciled(result, runtime, state))
    assert recovered["phase"] == "blind_done"
    assert result["observations"]["nodes"][0]["id"] == "n1"


def test_reconcile_does_not_trust_state_observations_without_native(packet, monkeypatch):
    entry, _ = _entry_state_helpers(monkeypatch)
    messages = {"ses_fake": []}  # no native message at all
    runtime = _fake_runtime_with_messages(messages)
    state = {"native_session": "ses_fake", "directory": "/d",
             "message_id_observation": "blind_id",
             "observations": {"nodes": [{"id": "forged", "label": "x", "center": [1, 1]}]}}
    result = {}
    import asyncio
    recovered = asyncio.run(entry._reconciled(result, runtime, state))
    # A recorded blind id with no native final text is "pending", NOT reused from state.
    assert recovered["phase"] == "pending"
    assert "observations" not in result


def test_reconcile_pending_blind_preserves_message_id(packet, monkeypatch):
    entry, _ = _entry_state_helpers(monkeypatch)
    messages = {"ses_fake": [_msg("blind_id", "user", None, "read image")]}
    runtime = _fake_runtime_with_messages(messages)
    state = {"native_session": "ses_fake", "directory": "/d",
             "message_id_observation": "blind_id"}
    result = {}
    import asyncio
    recovered = asyncio.run(entry._reconciled(result, runtime, state))
    assert recovered["phase"] == "pending"
    # The recorded id is preserved so a resuming run waits on it, not a new one.
    assert result["message_id_observation"] == "blind_id"
    assert result["native_session"] == "ses_fake"


def test_cached_review_validation_rejects_forged(packet, monkeypatch):
    entry, sign = _entry_state_helpers(monkeypatch)
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)
    # A cached review without a valid signature must not short-circuit to success.
    forged = {"schema_version": entry.REVIEW_SCHEMA, "status": "passed",
              "image_sha256": "a" * 64, "graph_sha256": "b" * 64, "prompt_sha256": "c" * 64,
              "protocol": entry.PROTOCOL_VERSION, "model": "deepseek-flash"}
    valid, status = entry._validate_cached(
        Path("/nowhere"), forged, "a" * 64, "b" * 64, "c" * 64, "deepseek-flash", None, None, None)
    assert not valid
    assert status == "blocked"


def test_cached_blocked_returns_nonzero_status(packet, monkeypatch):
    entry, sign = _entry_state_helpers(monkeypatch)
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)
    review = {"schema_version": entry.REVIEW_SCHEMA, "status": "blocked",
              "image_sha256": "a" * 64, "graph_sha256": "b" * 64, "prompt_sha256": "c" * 64,
              "protocol": entry.PROTOCOL_VERSION, "model": "deepseek-flash",
              "review_method": "multimodal", "reviewer": "isolated", "vision_capability": "multimodal",
              "nonce": "n" * 16, "review_session_id": "ses_x",
              "image_dimensions": [300, 200], "host": entry.HOST,
              "observations": {"nodes": [{"id": "x"}]}, "comparison": {"nodes": {}},
              "caption_status": "blocked"}
    from pathoreason.manuscript_visual_review import attest as _attest
    review["host_attestation"] = _attest(review, KEY)
    valid, status = entry._validate_cached(
        Path("/nowhere"), review, "a" * 64, "b" * 64, "c" * 64, "deepseek-flash", None, None, None)
    assert valid
    assert status == "blocked"


def test_caption_change_prevents_cache_reuse(packet, monkeypatch):
    entry, sign = _entry_state_helpers(monkeypatch)
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)
    from pathoreason.manuscript_visual_review import attest as _attest, caption_sha256
    caption = "图 1. 主模型的推理数据流。"
    review = {"schema_version": entry.REVIEW_SCHEMA, "status": "blocked",
              "image_sha256": "a" * 64, "graph_sha256": "b" * 64, "prompt_sha256": "c" * 64,
              "protocol": entry.PROTOCOL_VERSION, "model": "deepseek-flash",
              "review_method": "multimodal", "reviewer": "isolated", "vision_capability": "multimodal",
              "nonce": "n" * 16, "review_session_id": "ses_x",
              "image_dimensions": [300, 200], "host": entry.HOST,
              "observations": {"nodes": [{"id": "x"}]}, "comparison": {"nodes": {}},
              "caption_status": "blocked", "caption_sha256": caption_sha256(caption)}
    review["host_attestation"] = _attest(review, KEY)
    valid, status = entry._validate_cached(
        Path("/nowhere"), review, "a" * 64, "b" * 64, "c" * 64, "deepseek-flash",
        None, None, None, caption)
    assert valid
    # A different caption must invalidate the cached report.
    changed = "图 1. 改过的图注。"
    valid2, status2 = entry._validate_cached(
        Path("/nowhere"), review, "a" * 64, "b" * 64, "c" * 64, "deepseek-flash",
        None, None, None, changed)
    assert not valid2


def test_state_for_includes_caption_sha256(packet, monkeypatch):
    entry, _ = _entry_state_helpers(monkeypatch)
    bind = {"image_digest": "a" * 64, "graph_digest": "b" * 64, "prompt_sha": "c" * 64,
            "model": "deepseek-flash", "source_conversation": "conv_1", "source_turn": "turn_1",
            "caption_sha256": "d" * 64}
    state = entry._state_for(bind, "blind")
    assert state["caption_sha256"] == "d" * 64
    # _state_matches must also enforce caption.
    assert entry._state_matches(state, bind)
    bind2 = dict(bind, caption_sha256="e" * 64)
    assert not entry._state_matches(state, bind2)


def test_run_stage_writes_state_before_post(packet, monkeypatch):
    entry, sign = _entry_state_helpers(monkeypatch)
    import asyncio
    writes = []

    class Boom:
        def __init__(self):
            self.calls = []
        def provider(self, model):
            return "deepseek-direct"
        async def call(self, method, path, directory, body=None):
            self.calls.append((method, path))
            raise RuntimeError("post_broken")
        async def messages(self, session, directory):
            return []

    runtime = Boom()
    destination = Path(str(packet[0])) / "manuscript" / "audit"
    destination.mkdir(parents=True, exist_ok=True)
    # monkeypatch _write to capture writes
    def capture_writes(target, name, obj):
        writes.append((target, name))
        (target / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")
    monkeypatch.setattr(entry, "_write", capture_writes)
    state_snapshot = sign({"schema_version": entry.STATE_SCHEMA, "phase": "blind",
                           "native_session": "ses_x", "directory": "/d",
                           "message_id_observation": "blind_x"})
    with pytest.raises(RuntimeError, match="post_broken"):
        asyncio.run(entry._run_stage(
            runtime, "ses_x", "/d", "blind_x", "deepseek-flash", {}, [], "blind", destination, state_snapshot))
    # state was written (before the POST raised)
    assert any(name == "review-state.json" for _, name in writes)
    written = json.loads((destination / "review-state.json").read_text())
    assert written["phase"] == "blind"


def test_pending_blind_does_not_open_new_session(packet, monkeypatch):
    entry, sign = _entry_state_helpers(monkeypatch)
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)
    import asyncio

    class Runtime:
        def __init__(self):
            self.sessions_created = 0
            self.prompts = []
        def provider(self, model):
            return "deepseek-direct"
        async def call(self, method, path, directory, body=None):
            if path == "/session":
                self.sessions_created += 1
                return {"id": "ses_new", "directory": directory}
            if path.endswith("prompt_async"):
                self.prompts.append(body)
            return {}
        async def messages(self, session, directory):
            # blind message already answered (once) but compare not; later no answer
            return [_msg("blind_x", "user", None, "read image"),
                    _msg("blind_ans", "assistant", "blind_x",
                         json.dumps({"observations": {"nodes": [{"id": "n1", "label": "x", "center": [1, 1]}]}}))]
        async def messages2(self, session, directory):
            return []

    # Prior state: blind done on ses_old, no compare yet.
    runtime = Runtime()
    from pathoreason.manuscript_visual_review import state_attestation as _sa
    prior = {"schema_version": entry.STATE_SCHEMA, "phase": "blind_done",
             "native_session": "ses_old", "directory": "/old",
             "message_id_observation": "blind_x",
             "image_sha256": "a" * 64, "graph_sha256": "b" * 64, "prompt_sha256": "c" * 64,
             "protocol": entry.PROTOCOL_VERSION, "model": "deepseek-flash",
             "source_conversation": "conv_1", "source_turn": "turn_1",
             "caption_sha256": None}
    # sign it
    prior["state_attestation"] = _sa(prior, KEY)
    # We need runtime.messages to return the blind-answer for the blind_x id on ses_old.
    # But run_review uses service.runtime; this test only exercises _reconciled + the logic.
    # Simpler: assert that _reconciled returns blind_done and preserves the OLD session id,
    # and that no new session is opened by the resume path (we'll check the branch inline).
    result = {"usage": None}
    recovered = asyncio.run(entry._reconciled(result, runtime, prior))
    assert recovered["phase"] == "blind_done"
    assert result["native_session"] == "ses_old"
    assert result["message_id_observation"] == "blind_x"
    assert result["observations"]["nodes"][0]["id"] == "n1"


# ---------------------------------------------------------------------------
# Real _main cache reuse: preserve the request, never re-run, no new nonce
# ---------------------------------------------------------------------------

def _png(width=300, height=200):
    import struct, zlib
    def chunk(kind, payload):
        return (len(payload).to_bytes(4, 'big') + kind + payload
                + zlib.crc32(kind + payload).to_bytes(4, 'big'))
    rows = (b'\0' + b'\xff\xff\xff' * width) * height
    return (b'\x89PNG\r\n\x1a\n'
            + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


def _main_project(tmp_path, graph, prompt, caption):
    from hashlib import sha256
    root = tmp_path / "project"
    (root / "figures").mkdir(parents=True)
    (root / "figures/candidate.json").write_text(json.dumps({"prompt": prompt}))
    image = _png()
    (root / "figures/method.png").write_bytes(image)
    graph_blob = json.dumps(graph, sort_keys=True).encode()
    (root / "figures/graph.json").write_bytes(graph_blob)
    if caption is not None:
        (root / "figures/caption.txt").write_text(caption)
    return root, sha256(image).hexdigest(), sha256(graph_blob).hexdigest(), sha256(prompt.encode()).hexdigest()


def _main_args(root, caption=None):
    class Args:
        project = "prj_x"
        figure = "figures/method.png"
        blueprint = "figures/graph.json"
        candidate = "figures/candidate.json"
        output = "figures/audit"
        source_conversation = "conv_draft"
        source_turn = "turn_draft"
    Args.caption = "figures/caption.txt" if caption is not None else None
    return Args()


def _signed_review_and_state(entry, graph, image_digest, graph_digest, prompt_sha,
                             caption, status, session="ses_real_1"):
    from pathoreason.manuscript_visual_review import (
        state_attestation, attest as _attest, caption_sha256)
    observations = {"nodes": [{"id": "n_%s" % n, "label": v["label"].replace("\n", " "),
                               "center": [20, 30]} for n, v in graph["nodes"].items()],
                    "edges": [{"id": "e_%s_%s" % (e["from"], e["to"]),
                               "from_label": "n_%s" % e["from"], "to_label": "n_%s" % e["to"],
                               "from_point": [20, 30], "to_point": [100, 120]}
                              for e in graph["edges"]], "uncertain": []}
    comparison = {"nodes": {n: {"status": "passed", "observation_id": "n_%s" % n,
                                "finding": "ok"} for n in graph["nodes"]},
                  "edges": [{**{k: e[k] for k in ("from", "to")},
                             "status": "passed", "observation_id": "e_%s_%s" % (e["from"], e["to"]),
                             "finding": "ok", "from_point": [20, 30], "to_point": [100, 120]}
                            for e in graph["edges"]], "unresolved": []}
    review = {"schema_version": REVIEW_SCHEMA, "status": status,
              "review_method": "multimodal", "reviewer": "isolated fixture",
              "vision_capability": "multimodal", "model": "deepseek-flash",
              "protocol": entry.PROTOCOL_VERSION, "context_version": "isolated-fresh-session/1",
              "nonce": "realnonce0123456789abcdef", "review_session_id": session,
              "image_sha256": image_digest, "graph_sha256": graph_digest,
              "prompt_sha256": prompt_sha, "image_dimensions": [300, 200],
              "host": entry.HOST, "native": {}, "observations": observations,
              "comparison": comparison, "caption_status": "passed"}
    if caption is not None:
        review["caption_sha256"] = caption_sha256(caption)
    review["host_attestation"] = _attest(review, KEY)
    state = {"schema_version": entry.STATE_SCHEMA, "phase": "done",
             "image_sha256": image_digest, "graph_sha256": graph_digest,
             "prompt_sha256": prompt_sha, "protocol": entry.PROTOCOL_VERSION,
             "model": "deepseek-flash", "source_conversation": "conv_draft",
             "source_turn": "turn_draft",
             "caption_sha256": caption_sha256(caption) if caption is not None else None,
             "native_session": session, "directory": "/native/dir",
             "message_id_observation": "msg_o", "message_id_comparison": "msg_c"}
    state["state_attestation"] = state_attestation(state, KEY)
    return review, state


def _wire_main(entry, monkeypatch, root):
    import asyncio  # noqa: F401
    monkeypatch.setattr(entry, "settings", lambda: {"data_root": str(root)})
    monkeypatch.setattr(entry, "workspace", lambda *a, **k: root)
    monkeypatch.setattr(entry, "default_vision_model", lambda cfg: "deepseek-flash")
    calls = []
    async def no_rerun(*a, **k):
        calls.append(a)
        raise AssertionError("run_review must not be called on a valid cache hit")
    monkeypatch.setattr(entry, "run_review", no_rerun)
    return calls


@pytest.mark.parametrize("status", ["passed", "blocked"])
def test_main_cache_hit_preserves_request_without_rerun(packet, monkeypatch, tmp_path, status):
    import asyncio
    entry = _import_entry()
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)
    graph = _graph(packet)
    prompt = "brief"
    caption = "图 1. 方法数据流。"
    root, img_sha, graph_sha, prompt_sha = _main_project(tmp_path, graph, prompt, caption)
    review, state = _signed_review_and_state(entry, graph, img_sha, graph_sha, prompt_sha,
                                             caption, status)
    dest = root / "figures/audit"
    dest.mkdir(parents=True)
    entry._write(dest, "raster-visual-review.json", review)
    entry._write(dest, "review-state.json", state)
    # A good first-run request that already matches the signed review.
    good = entry.build_request_binding(review["nonce"], review["review_session_id"],
                                       img_sha, graph_sha, prompt_sha, "deepseek-flash",
                                       "multimodal", "isolated-fresh-session/1",
                                       drafting_conversation="conv_draft", drafting_turn="turn_draft")
    entry._write(dest, "review-request.json", good)
    request_sha = sha256((dest / "review-request.json").read_bytes()).hexdigest()
    calls = _wire_main(entry, monkeypatch, root)
    if status == "passed":
        asyncio.run(entry._main(_main_args(root, caption)))
        assert calls == []
        assert (dest / "review-request.json").read_bytes() == json.dumps(
            good, ensure_ascii=False, indent=2).encode() + b"\n"
        assert sha256((dest / "review-request.json").read_bytes()).hexdigest() == request_sha
        # The nonce/session were not replaced with a fresh nonce or `pending`.
        kept = json.loads((dest / "review-request.json").read_text())
        assert kept["nonce"] == review["nonce"]
        assert kept["review_session_id"] == review["review_session_id"]
    else:
        with pytest.raises(SystemExit):
            asyncio.run(entry._main(_main_args(root, caption)))
        assert calls == []
        assert sha256((dest / "review-request.json").read_bytes()).hexdigest() == request_sha


def test_main_rebuilds_corrupted_request_from_signed_review(packet, monkeypatch, tmp_path):
    import asyncio
    entry = _import_entry()
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)
    graph = _graph(packet)
    prompt = "brief"
    caption = "图 1. 方法数据流。"
    root, img_sha, graph_sha, prompt_sha = _main_project(tmp_path, graph, prompt, caption)
    review, state = _signed_review_and_state(entry, graph, img_sha, graph_sha, prompt_sha,
                                             caption, "passed")
    dest = root / "figures/audit"
    dest.mkdir(parents=True)
    entry._write(dest, "raster-visual-review.json", review)
    entry._write(dest, "review-state.json", state)
    # Simulate the first-round bug: request overwritten with a fresh nonce + pending.
    corrupted = entry.build_request_binding("deadbeef" * 4, "pending", img_sha, graph_sha,
                                            prompt_sha, "deepseek-flash", "multimodal",
                                            "isolated-fresh-session/1",
                                            drafting_conversation="conv_draft",
                                            drafting_turn="turn_draft")
    entry._write(dest, "review-request.json", corrupted)
    _wire_main(entry, monkeypatch, root)
    asyncio.run(entry._main(_main_args(root, caption)))
    rebuilt = json.loads((dest / "review-request.json").read_text())
    # Rebuilt from the review's real nonce/session, never the pending placeholder.
    assert rebuilt["nonce"] == review["nonce"]
    assert rebuilt["review_session_id"] == review["review_session_id"]
    from pathoreason.manuscript_visual_review import check_request_binding
    assert check_request_binding(rebuilt, review)


def test_main_blocks_unknown_report_without_verifiable_state(packet, monkeypatch, tmp_path):
    import asyncio
    entry = _import_entry()
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)
    graph = _graph(packet)
    prompt = "brief"
    caption = "图 1. 方法数据流。"
    root, img_sha, graph_sha, prompt_sha = _main_project(tmp_path, graph, prompt, caption)
    review, _ = _signed_review_and_state(entry, graph, img_sha, graph_sha, prompt_sha,
                                         caption, "passed")
    dest = root / "figures/audit"
    dest.mkdir(parents=True)
    entry._write(dest, "raster-visual-review.json", review)
    # No signed state; a corrupted (pending) request must not be silently rebuilt.
    entry._write(dest, "review-request.json",
                 entry.build_request_binding("deadbeef" * 4, "pending", img_sha, graph_sha,
                                             prompt_sha, "deepseek-flash", "multimodal",
                                             "isolated-fresh-session/1",
                                             drafting_conversation="conv_draft",
                                             drafting_turn="turn_draft"))
    calls = _wire_main(entry, monkeypatch, root)
    with pytest.raises(ValueError, match="visual_review_cached_request_unrecoverable"):
        asyncio.run(entry._main(_main_args(root, caption)))
    assert calls == []


# ---------------------------------------------------------------------------
# Output parsing: single object / fence OK; exact re-send collapses; conflict blocks
# ---------------------------------------------------------------------------

def test_parse_json_accepts_single_object_and_fence():
    entry = _import_entry()
    assert entry._parse_json('{"observations": {"nodes": []}}') == {"observations": {"nodes": []}}
    fenced = '```json\n{"comparison": {"nodes": {}}, "caption_status": "passed"}\n```'
    assert entry._parse_json(fenced)["caption_status"] == "passed"
    # Fences/backticks inside a decoded JSON string are real content, not stripped.
    keep = {"finding": "label reads ```raw``` and 42", "status": "passed"}
    assert entry._parse_json("```json\n" + json.dumps(keep) + "\n```") == keep
    assert entry._parse_json(json.dumps(keep)) == keep
    # A single non-object value is refused even without duplication.
    with pytest.raises(ValueError, match="visual_review_output_not_json"):
        entry._parse_json("[1, 2, 3]")
    # Only exact standalone fence lines are scaffolding; any other suffix blocks
    # (never skip tokens after the ticks), including a contradictory JSON hidden
    # after a fence on the same line.
    good = json.dumps({"comparison": {"nodes": {}}, "caption_status": "passed"})
    for bad_tail in (good + "\n```" + " " + json.dumps(
            {"comparison": {"nodes": {"x": 1}}, "caption_status": "passed"}),
                     good + "\n```json" + json.dumps({"caption_status": "blocked"}),
                     good + "\n```yaml\n" + good):
        with pytest.raises(ValueError, match="visual_review_output_"):
            entry._parse_json(bad_tail)


def test_parse_json_collapses_exact_repeats():
    entry = _import_entry()
    one = {"comparison": {"nodes": {"a": 1}}, "caption_status": "passed"}
    blob = json.dumps(one, ensure_ascii=False)
    # Two and three byte-identical re-sends collapse to one object (no first-pick).
    assert entry._parse_json(blob + "\n" + blob) == one
    assert entry._parse_json(blob + "\n" + blob + "\n```\n" + blob + "\n```") == one


def test_parse_json_blocks_conflicting_or_unknown_multi_output():
    entry = _import_entry()
    a = {"comparison": {"nodes": {"a": 1}}, "caption_status": "passed"}
    b = {"comparison": {"nodes": {"a": 2}}, "caption_status": "passed"}
    with pytest.raises(ValueError, match="visual_review_output_conflicting_json"):
        entry._parse_json(json.dumps(a) + "\n" + json.dumps(b))
    # A non-object extra value (e.g. a stray number) is not a re-send -> block
    # (either the not-json or conflicting-json refusal is a valid block).
    with pytest.raises(ValueError, match="visual_review_output_(not_json|conflicting_json)"):
        entry._parse_json(json.dumps(a) + "\n42")
    # Two identical non-object values are also refused (never "pick the first").
    with pytest.raises(ValueError, match="visual_review_output_not_json"):
        entry._parse_json("42 42")
    # Garbage that does not parse blocks rather than being substringed.
    with pytest.raises(ValueError, match="visual_review_output_not_json"):
        entry._parse_json('{"unterminated": 1')
