import json
from pathlib import Path

import pytest

from test_manuscript_semantics import packet  # noqa: F401
from pathoreason.manuscript_raster_reference import (
    SCHEMA, MIN_CANVAS_HEIGHT, REFERENCE_CONSTRAINT, build_reference,
    render_reference_png, render_prompt,
)
from pathoreason.manuscript_raster_review import image_size
from pathoreason.manuscript_generation import render_prompt as render_brief_prompt, normalize_style
from pathoreason.study_io import _prepare_composition_reference, _write_composition_reference


def _graph(packet):
    return packet[2]["graph"]


def test_reference_is_deterministic_png(packet):
    graph = _graph(packet)
    first = render_reference_png(graph)
    second = render_reference_png(graph)
    assert first == second
    # PNG signature, never SVG, and a beneficial size.
    assert first.startswith(b"\x89PNG\r\n\x1a\n")
    assert not first.lstrip().startswith(b"<svg")
    width, height = image_size(first)
    assert width > 0 and height >= MIN_CANVAS_HEIGHT


def test_reference_bytes_change_with_graph(packet):
    graph = _graph(packet)
    baseline = render_reference_png(graph)
    flipped = json.loads(json.dumps(graph))
    # Reverse a directed edge so connectivity differs; the reference must change.
    flipped["edges"][0]["from"], flipped["edges"][0]["to"] = (
        flipped["edges"][0]["to"], flipped["edges"][0]["from"])
    if flipped["edges"][0]["from"] == flipped["edges"][0]["to"]:
        pytest.skip("edge was a self-loop")
    assert render_reference_png(flipped) != baseline


def test_prompt_reuses_brief_and_appends_constraint(packet):
    graph = _graph(packet)
    # The base prompt is the existing brief: style preamble + variant title + all
    # node labels and directed edges, rendered by manuscript_generation.
    base = render_brief_prompt(graph, normalize_style({"palette": "muted"}), None)
    prompt = render_prompt(graph, base)
    assert prompt.startswith(base.rstrip())
    assert REFERENCE_CONSTRAINT in prompt
    # The main-variant title and every canonical edge survive into the prompt.
    assert "变体：" in prompt
    for edge in graph["edges"]:
        assert "%s -> %s" % (edge["from"], edge["to"]) in prompt
    # A missing base prompt is rejected rather than replaced by a weaker one.
    with pytest.raises(ValueError, match="raster_reference_base_prompt_required"):
        render_prompt(graph, "")


def test_build_reference_receipt_is_checkable(packet):
    graph = _graph(packet)
    base = render_brief_prompt(graph, None, None)
    png, prompt, receipt = build_reference(graph, base)
    assert receipt["schema_version"] == SCHEMA
    assert receipt["role"] == "composition_reference_not_deliverable"
    assert receipt["png_sha256"]
    assert receipt["png_size_bytes"] == len(png)
    assert receipt["prompt"] == prompt
    assert receipt["png_dimensions"] == list(image_size(png))


def _body(root, graph):
    blueprint_rel = "evidence/graph.json"
    (root / "evidence").mkdir(parents=True, exist_ok=True)
    blob = json.dumps(graph, sort_keys=True).encode()
    (root / blueprint_rel).write_bytes(blob)
    from hashlib import sha256
    return {"blueprint": {"path": blueprint_rel, "sha256": sha256(blob).hexdigest()},
            "style": {"palette": "muted"}, "focus": None,
            "sources": [], "reference_images": [], "prompt": "original"}


def test_prepare_and_write_composition_reference(packet, tmp_path):
    graph = _graph(packet)
    body = _body(tmp_path, graph)
    bundle = _prepare_composition_reference(tmp_path, body, {})
    # Preparing must not touch the filesystem (no output dir yet).
    assert not (tmp_path / "generation").exists()
    out = tmp_path / "generation"
    out.mkdir()
    _write_composition_reference(tmp_path, out, body, bundle)
    reference_png = out / "reference/composition-reference.png"
    assert reference_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    from hashlib import sha256
    receipt = json.loads((out / "reference/receipt.json").read_text())
    assert receipt["png_sha256"] == sha256(reference_png.read_bytes()).hexdigest()
    assert receipt["path"] == "generation/reference/composition-reference.png"
    # The prompt keeps the brief and appends the constraint; the PNG is the sole
    # bound reference image; the caller's original prompt is not kept.
    assert body["prompt"] != "original"
    assert REFERENCE_CONSTRAINT in body["prompt"]
    assert body["reference_images"] == [str(reference_png)]


def test_canonical_path_rejects_caller_reference_images_and_has_no_side_effects(
        packet, tmp_path, monkeypatch):
    """On the canonical path the host owns the sole reference image and validates
    the whole request before creating any output directory."""
    import pathoreason.study_io as study_io
    import pathoreason.service as service_mod
    import pathoreason.manuscript_semantics as sem
    import pathoreason.manuscript_generation as gen
    graph = _graph(packet)
    body = _body(tmp_path, graph)
    (tmp_path / "plans").mkdir()
    (tmp_path / "plans/method.md").write_text("conceptual")
    (tmp_path / "evidence/caller.png").write_bytes(b"\x89PNG\r\n\x1a\nfake")
    body["sources"] = ["plans/method.md"]
    body["reference_images"] = ["evidence/caller.png"]
    request = tmp_path / "figures/request.json"
    request.parent.mkdir(parents=True)
    request.write_text(json.dumps(body))
    cfg = {"legacy_root": "/home/bxn/projects/auto-research"}
    monkeypatch.setattr(study_io, "workspace", lambda pid, c: tmp_path)
    monkeypatch.setattr(study_io, "private_image_config",
                        lambda c: {"provider": "seedream", "model": "m",
                                   "api_key_env": "ARK_API_KEY", "api_key": "k", "size": "2K"})
    # Enter the canonical path by returning a reference; stub the semantic check.
    monkeypatch.setattr(service_mod, "Service", lambda: object())
    monkeypatch.setattr(sem, "contract_ref", lambda svc, pid: {"path": "x", "sha256": "0"*64})
    monkeypatch.setattr(gen, "check_generation_request", lambda root, b, reference=None: None)
    with pytest.raises(ValueError, match="raster_reference_images_host_managed"):
        study_io.generate_image("prj_x", "figures/request.json", "figures/out", cfg)
    assert not (tmp_path / "figures/out").exists()
