"""Host-orchestrated panel rendering: bounds, retries and provenance."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import types

import pytest

from test_manuscript_semantics import packet  # noqa: F401
from test_raster_method_review import (  # noqa: F401
    KEY, _comparison, _observations, _request, png,
)

PROJECT_ID = "prj_panel_render_fixture"


@pytest.fixture(autouse=True)
def _host_key(monkeypatch):
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)


def _panel_contract(packet, geometry="lanes-v2"):
    root, _ref, _spec, _manifest, _body, put, contract = packet
    return put("inputs/panel-render-contract.json",
               {**deepcopy(contract), "method_figure_layout": "panels",
                "method_panel_geometry": geometry})


def _signed(graph, image_sha, graph_sha, prompt_sha, caption, tag, blocked=False):
    from pathoreason.manuscript_visual_review import (
        REVIEW_SCHEMA, PROTOCOL_VERSION, attest, caption_sha256,
    )
    review = {
        "schema_version": REVIEW_SCHEMA, "status": "blocked" if blocked else "passed",
        "review_method": "multimodal", "reviewer": "isolated fixture %s" % tag,
        "vision_capability": "multimodal", "protocol": PROTOCOL_VERSION,
        "nonce": "render-%s" % tag, "review_session_id": "vis_render_%s" % tag,
        "image_sha256": image_sha, "graph_sha256": graph_sha,
        "prompt_sha256": prompt_sha, "image_dimensions": [360, 240],
        "observations": _observations(graph),
        "comparison": _comparison(graph), "caption_status": "passed",
        "caption_sha256": caption_sha256(caption),
    }
    review["host_attestation"] = attest(review, KEY)
    return review


def _wire(monkeypatch, root, ref, cfg, blocked_tags=(), generate_fail=False):
    import pathoreason.study_io as study_io
    import pathoreason.service as service_mod
    import pathoreason.manuscript_semantics as semantics
    import pathoreason.manuscript_panel_render as render

    monkeypatch.setattr(render, "workspace", lambda *a, **k: root)
    monkeypatch.setattr(service_mod, "Service", lambda: types.SimpleNamespace(store=object(), config=cfg))
    monkeypatch.setattr(semantics, "contract_ref", lambda svc, pid: ref)
    monkeypatch.setattr(study_io, "workspace", lambda pid, c: root)
    monkeypatch.setattr(study_io, "private_image_config", lambda c: {
        "provider": "seedream", "model": "case-model", "api_key_env": "ARK_API_KEY",
        "api_key": "test-key", "size": "2K"})

    calls = []

    def run(argv, **kwargs):
        request_path = Path(argv[argv.index("--request") + 1])
        output_dir = Path(argv[argv.index("--output-dir") + 1])
        request = json.loads(request_path.read_bytes())
        calls.append(str(request_path))
        if generate_fail and "panel-2B" in str(output_dir):
            raise RuntimeError("ambiguous dispatch")
        output_dir.mkdir(parents=True)
        image = png(360, 240)
        sources = []
        for source in request.get("sources", []):
            path = Path(source)
            path = path if path.is_absolute() else request_path.parent / path
            sources.append({"path": str(path.resolve()), "sha256": sha256(path.read_bytes()).hexdigest()})
        for reference in request.get("reference_images", []):
            path = Path(reference)
            path = path if path.is_absolute() else request_path.parent / path
            sources.append({"path": str(path.resolve()), "role": "reference_image",
                            "sha256": sha256(path.read_bytes()).hexdigest()})
        candidate = {"schema": "method-figure-candidate/1.0", "status": "pending_review",
                     "sha256": sha256(image).hexdigest(), "image": "original.png",
                     "provider": "seedream", "model": request["config"]["model"],
                     "prompt": request["prompt"], "reference_image_count": 1,
                     "sources": sources,
                     "request_sha256": sha256(request_path.read_bytes()).hexdigest()}
        (output_dir / "candidate.json").write_text(json.dumps(candidate, ensure_ascii=False))
        (output_dir / ("original.png")).write_bytes(image)
        return types.SimpleNamespace(returncode=0)

    monkeypatch.setattr(study_io.subprocess, "run", run)

    def review(root_, pid, figure, blueprint, candidate, caption, output, conv, turn):
        image = (root_ / figure).read_bytes()
        graph_blob = (root_ / blueprint).read_bytes()
        generation = json.loads((root_ / candidate).read_bytes())
        caption_text = (root_ / caption).read_text(encoding="utf-8")
        import re
        match = re.search(r"panel-\d([A-H])", str(figure))
        tag = match.group(1) if match else "A"
        review_doc = _signed(json.loads(graph_blob), sha256(image).hexdigest(),
                             sha256(graph_blob).hexdigest(),
                             sha256(generation["prompt"].encode()).hexdigest(), caption_text, tag,
                             blocked=tag in blocked_tags)
        request_doc = _request(sha256(image).hexdigest(), sha256(graph_blob).hexdigest(),
                                sha256(generation["prompt"].encode()).hexdigest())
        request_doc["nonce"] = review_doc["nonce"]
        request_doc["review_session_id"] = review_doc["review_session_id"]
        destination = root_ / output
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "review-request.json").write_text(json.dumps(request_doc))
        (destination / "raster-visual-review.json").write_text(json.dumps(review_doc))
        return {"status": review_doc["status"]}

    monkeypatch.setattr(render, "_default_review", review)
    return render, calls, run


def _fixture(packet, tmp_path, geometry="lanes-v2"):
    root, _ref, _spec, _manifest, _body, put, _contract = packet
    ref = _panel_contract(packet, geometry)
    cfg = {"data_root": str(tmp_path / "dataroot"), "legacy_root": "/home/bxn/projects/auto-research"}
    return root, ref, cfg


def test_render_all_panels_then_reuse_without_review_or_payment(packet, monkeypatch, tmp_path):
    root, ref, cfg = _fixture(packet, tmp_path)
    render, calls, _run = _wire(monkeypatch, root, ref, cfg)
    first = render.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v1",
                                 max_image_calls=4, per_panel_cap=2,
                                 approve_paid_image_calls=True,
                                 source_conversation="conv_draft", source_turn="turn_draft",
                                 cfg=cfg)
    assert first["status"] == "passed", first
    assert first["image_calls"] == 4
    assert len(calls) == 4
    for panel in first["panels"]:
        for key in ("graph_sha256", "caption_sha256", "image_sha256", "generation_sha256",
                    "review_sha256", "review_request_sha256"):
            assert panel[key], (panel["tag"], key)
        assert panel["review_status"] == "passed"
        assert panel["sources"]
    # Rerun with exact bounds and no new payment reuses every verified panel.
    second = render.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v1",
                                  max_image_calls=4, per_panel_cap=2,
                                  source_conversation="conv_later", source_turn="turn_later",
                                  cfg=cfg)
    assert second["status"] == "passed", second
    assert len(calls) == 4
    assert second["image_calls"] == 4
    job = json.loads((Path(cfg["data_root"]) / "panel-renders" / PROJECT_ID /
                      first["graph_sha256"] / "job.json").read_text())
    # The original review identity survives a CLI resume from another turn.
    assert job["source_conversation"] == "conv_draft"
    assert job["source_turn"] == "turn_draft"


def test_only_verified_visual_block_retries_that_panel_with_cumulative_cap(packet, monkeypatch, tmp_path):
    root, ref, cfg = _fixture(packet, tmp_path)
    render, calls, _run = _wire(monkeypatch, root, ref, cfg)
    first = render.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v1",
                                 max_image_calls=3, per_panel_cap=5,
                                 approve_paid_image_calls=True, cfg=cfg,
                                 source_conversation="conv_draft", source_turn="turn_draft")
    # The fourth panel is bounded by the explicit cumulative limit, never silently
    # paid beyond it.
    assert first["status"] == "blocked"
    d = next(p for p in first["panels"] if p["tag"] == "D")
    assert d["reason"] in ("cumulative_image_call_limit", "not_started")

    # A verified terminal visual block is the only state that buys another image.
    root2, ref2, cfg2 = _fixture(packet, tmp_path / "second")
    render2, calls2, _run2 = _wire(monkeypatch, root2, ref2, cfg2, blocked_tags=("B",))
    first2 = render2.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v2",
                                   max_image_calls=6, per_panel_cap=2,
                                   approve_paid_image_calls=True, cfg=cfg2,
                                   source_conversation="conv_draft", source_turn="turn_draft")
    assert first2["status"] == "blocked"
    b = next(p for p in first2["panels"] if p["tag"] == "B")
    assert b["status"] == "blocked" and b["reason"] == "panel_attempt_limit"
    assert b["attempts"] == 2  # initial + one allowed retry after a verified block
    assert {p["tag"]: p["attempts"] for p in first2["panels"]} == {"A": 1, "B": 2, "C": 1, "D": 1}
    a_before = next(p for p in first2["panels"] if p["tag"] == "A")["image_sha256"]
    c_before = next(p for p in first2["panels"] if p["tag"] == "C")["image_sha256"]
    assert len(calls2) == 5
    # A later resume changes neither passed bytes nor finished attempts.
    second2 = render2.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v2",
                                    max_image_calls=6,
                                    approve_paid_image_calls=True, cfg=cfg2,
                                    source_conversation="conv_later", source_turn="turn_later")
    assert second2["status"] == "blocked"
    assert next(p for p in second2["panels"] if p["tag"] == "A")["image_sha256"] == a_before
    assert next(p for p in second2["panels"] if p["tag"] == "C")["image_sha256"] == c_before
    assert next(p for p in second2["panels"] if p["tag"] == "B")["attempts"] == 2
    assert len(calls2) == 5


def test_ambiguous_paid_dispatch_never_repays(packet, monkeypatch, tmp_path):
    root, ref, cfg = _fixture(packet, tmp_path)
    render, calls, _run = _wire(monkeypatch, root, ref, cfg, generate_fail=True)
    first = render.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v1",
                                 max_image_calls=4, per_panel_cap=5,
                                 approve_paid_image_calls=True, cfg=cfg)
    assert first["status"] == "blocked"
    b = next(p for p in first["panels"] if p["tag"] == "B")
    assert b["reason"] in ("dispatch_unknown", "paid_dispatch_unreconciled")
    paid = len(calls)
    second = render.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v1",
                                  max_image_calls=4, per_panel_cap=5,
                                  approve_paid_image_calls=True, cfg=cfg)
    assert second["status"] == "blocked"
    assert len(calls) == paid  # no duplicate payment on unknown dispatch


def test_frozen_bounds_and_output_cannot_be_reset(packet, monkeypatch, tmp_path):
    root, ref, cfg = _fixture(packet, tmp_path)
    render, _calls, _run = _wire(monkeypatch, root, ref, cfg)
    render.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v1",
                         max_image_calls=2, per_panel_cap=2,
                         approve_paid_image_calls=True, cfg=cfg)
    with pytest.raises(ValueError, match="render_job_bounds_frozen"):
        render.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v1",
                             max_image_calls=9, per_panel_cap=2,
                             approve_paid_image_calls=True, cfg=cfg)
    with pytest.raises(ValueError, match="render_job_output_mismatch"):
        render.render_panels(PROJECT_ID, "manuscript/figures/method-panels-v2",
                             max_image_calls=2, per_panel_cap=2,
                             approve_paid_image_calls=True, cfg=cfg)


def test_status_is_read_only_and_corrupt_job_blocks(packet, monkeypatch, tmp_path):
    root, ref, cfg = _fixture(packet, tmp_path)
    render, _calls, _run = _wire(monkeypatch, root, ref, cfg)
    missing = render.panel_render_status(PROJECT_ID, "manuscript/figures/method-panels-v1", cfg)
    assert missing["status"] == "missing"
    job_file = (Path(cfg["data_root"]) / "panel-renders" / PROJECT_ID /
                missing["graph_sha256"] / "job.json")
    assert not job_file.exists()
    job_file.parent.mkdir(parents=True)
    job_file.write_text("{corrupt")
    with pytest.raises(ValueError, match="render_job_corrupt"):
        render.panel_render_status(PROJECT_ID, "manuscript/figures/method-panels-v1", cfg)


def test_cli_render_panels_success_and_status(packet, monkeypatch, tmp_path):
    import contextlib
    import importlib.util
    import io
    import sys

    root, ref, cfg = _fixture(packet, tmp_path)
    render, calls, _run = _wire(monkeypatch, root, ref, cfg)
    cli_path = Path(__file__).resolve().parents[1] / "scripts" / "manuscript_figures.py"
    spec = importlib.util.spec_from_file_location("mfig_render_cli", str(cli_path))
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr(cli, "settings", lambda: cfg)
    monkeypatch.setattr(cli, "workspace", lambda *a, **k: root)
    monkeypatch.setattr(cli, "contract_ref", lambda *a, **k: ref)
    monkeypatch.setattr(cli, "Service", lambda: types.SimpleNamespace(store=object()))
    argv = ["manuscript_figures.py", "render-panels", "--project", PROJECT_ID,
            "--output", "manuscript/figures/method-panels-cli",
            "--max-image-calls", "4", "--per-panel-cap", "2",
            "--approve-paid-image-calls", "--source-conversation", "conv_draft",
            "--source-turn", "turn_draft"]
    monkeypatch.setattr(sys, "argv", argv)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = cli.main()
    report = json.loads(out.getvalue())
    assert rc == 0, report
    assert report["status"] == "passed"
    assert len(calls) == 4
    # Read-only status retrieves the same verified job without writing or paying.
    monkeypatch.setattr(sys, "argv", argv[:6] + ["--status"])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = cli.main()
    status = json.loads(out.getvalue())
    assert rc == 0 and status["status"] == "passed"
    assert len(calls) == 4
