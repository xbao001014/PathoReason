"""Deterministic method-figure panel contract, exact panel gate and archive.

All fixtures are synthetic: a source-bound study is built exactly like
``test_manuscript_semantics`` so no real research material, image model or paid
call is touched. The signed visual-review helpers are reused from
``test_raster_method_review``.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

import pytest
from test_manuscript_semantics import packet  # noqa: F401
from test_raster_method_review import (  # noqa: F401
    KEY, _observations, _comparison, _request, png,
)
from pathoreason.manuscript_figures import check_figures
import pathoreason.manuscript_semantics as semantics
from pathoreason.manuscript_panels import (
    SCHEMA, canonical_panels, derive_panels, method_figure_layout, panel_mode_enabled,
    verify_panel_graph,
)
from pathoreason.manuscript_visual_review import (
    REVIEW_SCHEMA, PROTOCOL_VERSION, attest,
)


@pytest.fixture(autouse=True)
def _host_key(monkeypatch):
    monkeypatch.setattr("pathoreason.manuscript_visual_review.host_key", lambda *a, **k: KEY)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _panel_contract(packet, layout="panels", geometry=None, main_condition=None):
    """Return a fresh contract reference whose adapter contract opts into panels."""
    root, _ref, _spec, _manifest, _body, put, contract = packet
    contract = deepcopy(contract)
    if layout is not None:
        contract["method_figure_layout"] = layout
    if geometry is not None:
        contract["method_panel_geometry"] = geometry
    if main_condition is not None:
        contract["main_condition"] = main_condition
    return put("inputs/panel-contract.json", contract)


def _panel_group(packet, layout="panels", geometry=None, main_condition=None):
    root = packet[0]
    ref = _panel_contract(packet, layout, geometry, main_condition)
    return ref, canonical_panels(root, ref)["group"]


def _signed_review(graph, image_sha, graph_sha, prompt_sha, dimensions, source_turn, caption=None):
    review = {
        "schema_version": REVIEW_SCHEMA, "status": "passed", "review_method": "multimodal",
        "reviewer": "isolated vision fixture %s" % source_turn, "vision_capability": "multimodal",
        "protocol": PROTOCOL_VERSION, "nonce": "n0nce-%s" % source_turn,
        "review_session_id": "vis_review_%s" % source_turn,
        "image_sha256": image_sha, "graph_sha256": graph_sha, "prompt_sha256": prompt_sha,
        "image_dimensions": dimensions,
        "observations": _observations(graph), "comparison": _comparison(graph),
        "caption_status": "passed",
    }
    if caption is not None:
        from pathoreason.manuscript_visual_review import caption_sha256
        review["caption_sha256"] = caption_sha256(caption)
    review["host_attestation"] = attest(review, KEY)
    return review


def _write_archive(tmp_root, project_id, request_body, index, root=None,
                   reference_path=None, reference_sha=None):
    """Write a production-shaped immutable request + provider candidate receipt.

    Every real panel receipt carries the host reference image, the provider's own
    reference source hash and each source it actually read. The test stubs model
    that complete shape instead of using a weaker legacy bypass.
    """
    from pathoreason.manuscript_generation_archive import (
        archive_request_bytes, append_event, bind_candidate_receipt,
        load_reference_image,
    )
    request_bytes = json.dumps(request_body, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    request_sha = sha256(request_bytes).hexdigest()
    archive_request_bytes(tmp_root, project_id, request_bytes)
    append_event(tmp_root, project_id, request_sha, "dispatched")
    candidate_dir = Path(tmp_root) / "candidates"
    candidate_dir.mkdir(parents=True, exist_ok=True)
    candidate_path = candidate_dir / ("candidate-%d.json" % index)
    root = Path(root)
    sources = []
    for source in request_body.get("sources", []):
        path = Path(source)
        path = path if path.is_absolute() else root / path
        sources.append({"path": str(path.resolve()), "sha256": sha256(path.read_bytes()).hexdigest()})
    reference = Path(reference_path)
    reference = reference if reference.is_absolute() else root / reference
    sources.append({"path": str(reference.resolve()), "role": "reference_image",
                    "sha256": reference_sha})
    candidate = {
        "schema": "method-figure-candidate/1.0", "status": "pending_review",
        "sha256": request_body["_image_sha"], "request_sha256": request_sha,
        "image": "original.png", "prompt": request_body["prompt"],
        "provider": request_body["config"]["provider"],
        "model": request_body["config"]["model"],
        "reference_image_count": 1, "sources": sources,
    }
    candidate_path.write_text(json.dumps(candidate, ensure_ascii=False))
    bind_candidate_receipt(tmp_root, project_id, request_sha, str(candidate_path), candidate)
    return request_sha, candidate_path


def _rewrite_panel_archive(root, entry, data_root, mutate_request=None,
                           mutate_candidate=None):
    """Rebuild one panel's archived request/candidate with targeted mutations."""
    from pathoreason.manuscript_generation_archive import (
        archive_request_bytes, bind_candidate_receipt, load_archive,
    )
    generation = json.loads((root / entry["generation"]["path"]).read_bytes())
    archive = load_archive(data_root, PROJECT_ID, generation["request_sha256"])
    request_body = deepcopy(archive["request"])
    if mutate_request:
        mutate_request(request_body)
    request_bytes = json.dumps(request_body, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    if request_bytes == archive["bytes"] and mutate_candidate:
        # A candidate-only mutation keeps the same request bytes/digest; add a
        # harmless fixture marker so the archive gets a distinct digest instead of
        # colliding with the already-bound original candidate receipt.
        request_body["_fixture_request_variant"] = "candidate-only-mutation"
        request_bytes = json.dumps(request_body, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
    request_sha = archive_request_bytes(data_root, PROJECT_ID, request_bytes)["request_sha256"]
    candidate = deepcopy(generation)
    candidate["request_sha256"] = request_sha
    if mutate_candidate:
        mutate_candidate(candidate)
    candidate_bytes = json.dumps(candidate, ensure_ascii=False).encode("utf-8")
    candidate_path = Path(data_root) / "candidates" / ("candidate-mut-%s.json" % request_sha[:12])
    candidate_path.write_bytes(candidate_bytes)
    bind_candidate_receipt(data_root, PROJECT_ID, request_sha, str(candidate_path), candidate)
    (root / entry["generation"]["path"]).write_bytes(candidate_bytes)
    entry["generation"]["sha256"] = sha256(candidate_bytes).hexdigest()


PROJECT_ID = "prj_panels_fixture"


def _panel_packet(packet, layout="panels", data_root=None, geometry=None):
    """Assemble a full panel figure group: graph/PNG/generation/review per panel.

    Each panel gets its own original image bytes, its own generation receipt (which
    records the real ``request_sha256`` of the archived host request), and its own
    independent visual review bound to this panel's caption. The draft links each
    panel image followed by its own numbered caption.
    """
    root, _, _spec, _manifest, _body, put, _contract = packet
    ref, group = _panel_group(packet, layout, geometry)
    data_root = Path(data_root) if data_root is not None else (root / "_dataroot")
    entries, blocks, ids = [], [], []
    for spec in group["panels"]:
        panel = spec["panel"]
        tag = spec["tag"]
        graph_ref = put("manuscript/panel-%s-graph.json" % tag, spec["graph"])
        image_ref = put("manuscript/panel-%s.png" % tag, png(360, 240))
        prompt = "面板 %d%s 的宿主渲染提示" % (panel, tag)
        caption = "图 1%s. 面板 %s。" % (tag, spec["title"])
        panel_id = {"panel": panel, "tag": tag, "parent_graph_sha256": group["graph_sha256"]}
        from pathoreason.manuscript_generation_archive import archive_reference_image
        reference_ref = put("manuscript/panel-%s-reference.png" % tag, png(96, 72))
        reference_sha = archive_reference_image(data_root, PROJECT_ID, (root / reference_ref["path"]).read_bytes())
        archive_request = {
            "prompt": prompt, "style": {}, "focus": None,
            "semantics": {"schema_version": "pathoreason.method-figure-brief/1",
                          "variant": "instance", "panel": panel_id},
            "blueprint": {"path": graph_ref["path"], "sha256": graph_ref["sha256"]},
            "sources": [graph_ref["path"], *[s["path"] for s in _spec["source_refs"]]],
            "reference_images": [str((root / reference_ref["path"]).resolve())],
            "reference_receipt": {"png_sha256": reference_sha, "path": reference_ref["path"]},
            "panel": panel_id, "_image_sha": image_ref["sha256"],
            "config": {"provider": "seedream", "model": "seedream-test",
                       "api_key_env": "ARK_API_KEY", "size": "2K"},
        }
        request_sha, candidate_path = _write_archive(
            data_root, PROJECT_ID, archive_request, panel, root=root,
            reference_path=reference_ref["path"], reference_sha=reference_sha)
        # The registered generation receipt must be the EXACT archived candidate
        # bytes so the gate can recompute candidate_sha256 and compare equal.
        candidate_blob = Path(candidate_path).read_bytes()
        gen_rel = "manuscript/panel-%s-candidate.json" % tag
        (root / gen_rel).parent.mkdir(parents=True, exist_ok=True)
        (root / gen_rel).write_bytes(candidate_blob)
        generation = {"path": gen_rel, "sha256": sha256(candidate_blob).hexdigest()}
        review = _signed_review(spec["graph"], image_ref["sha256"], graph_ref["sha256"],
                                sha256(prompt.encode()).hexdigest(), [360, 240], tag,
                                caption=caption)
        review_ref = put("manuscript/panel-%s-review.json" % tag, review)
        request = _request(image_ref["sha256"], graph_ref["sha256"],
                           sha256(prompt.encode()).hexdigest())
        request["nonce"] = review["nonce"]
        request["review_session_id"] = review["review_session_id"]
        request_ref = put("manuscript/panel-%s-review-request.json" % tag, request)
        aid = "art_panel_%s" % tag
        ids.append(aid)
        entries.append({
            "artifact_id": aid, "figure_number": "1" + tag, "file": image_ref["path"],
            "kind": "illustration", "caption": caption, "sha256": image_ref["sha256"],
            "sources": _spec["source_refs"], "diagram": graph_ref,
            "generation": generation, "visual_review": review_ref,
            "review_request": request_ref})
        blocks.append("![Panel %s](%s)\n\n%s" % (tag, Path(image_ref["path"]).name, caption))
    manifest = {"schema_version": "pathoreason.figure-manifest/2",
                "semantic_contract": ref, "artifact_ids": ids, "figures": entries}
    body = "\n\n".join(["# Method", _spec["blocks"]["method"], *blocks,
                        _spec["blocks"]["results"]])
    return root, ref, manifest, body, data_root


def _validate(root, ref, manifest, body, data_root=None):
    scope = {"data_root": str(data_root), "project_id": PROJECT_ID} if data_root else None
    return check_figures(root, "manuscript/draft.md", body.encode(), manifest,
                         semantic_contract=ref, review_scope=scope)


# ---------------------------------------------------------------------------
# Panel contract
# ---------------------------------------------------------------------------

def test_panel_group_partitions_full_edges_exactly(packet):
    _ref, group = _panel_group(packet)
    spec = packet[2]
    union = sorted((e["from"], e["to"]) for p in group["panels"] for e in p["edges"])
    full = sorted((e["from"], e["to"]) for e in spec["graph"]["edges"])
    assert union == full
    assert len(union) == len(set(union))
    assert [p["panel"] for p in group["panels"]] == [1, 2, 3, 4]
    assert [p["tag"] for p in group["panels"]] == ["A", "B", "C", "D"]


def test_panel_edges_keep_source_and_locator(packet):
    _ref, group = _panel_group(packet)
    spec = packet[2]
    canonical = {(e["from"], e["to"]): (e["source"], e["locator"]) for e in spec["graph"]["edges"]}
    for panel in group["panels"]:
        for edge in panel["edges"]:
            assert (edge["source"], edge["locator"]) == canonical[(edge["from"], edge["to"])]


def test_panel_bridges_keep_stable_id_and_label(packet):
    _ref, group = _panel_group(packet)
    spec = packet[2]
    labels = {name: node["label"] for name, node in spec["graph"]["nodes"].items()}
    for panel in group["panels"]:
        for name, node in panel["graph"]["nodes"].items():
            assert node["label"] == labels[name]
    b = next(p for p in group["panels"] if p["panel"] == 2)
    assert "kmean" in b["bridges"] and "query" in b["bridges"] and "kv" in b["bridges"]


def test_panel_semantics_carry_mode_and_identity(packet):
    _ref, group = _panel_group(packet)
    for panel in group["panels"]:
        semantics = panel["graph"]["semantics"]
        assert semantics["panel"] == panel["panel"]
        assert semantics["tag"] == panel["tag"]
        assert semantics["parent_graph_sha256"] == group["graph_sha256"]
        assert semantics["mode"] == "instance"
        assert semantics["main_condition"] == "local"


def test_panel_b_row_order_avoids_crossing(packet):
    _ref, group = _panel_group(packet)
    b = next(p for p in group["panels"] if p["panel"] == 2)
    at = {name: node["at"] for name, node in b["graph"]["nodes"].items()}
    # input row: kmean left of kv, denominator under inputs, numerator above merge
    assert at["kmean"][1] == at["query"][1] == at["kv"][1]
    assert at["denominator"][1] > at["kmean"][1]
    assert at["numerator"][1] > at["denominator"][1] or at["numerator"][1] < at["kmean"][1]


def test_panel_graph_must_equal_canonical_exactly(packet):
    _ref, group = _panel_group(packet)
    panel = group["panels"][0]
    verify_panel_graph(group, panel["graph"], panel["panel"])
    # drop an edge -> not canonical
    bad = deepcopy(panel["graph"]); bad["edges"].pop()
    with pytest.raises(ValueError):
        verify_panel_graph(group, bad, panel["panel"])
    # change a locator -> not canonical (endpoints still equal)
    bad = deepcopy(panel["graph"]); bad["edges"][0]["locator"] = "tampered"
    with pytest.raises(ValueError, match="panel_graph_not_canonical"):
        verify_panel_graph(group, bad, panel["panel"])
    # swap bridge dimension
    bad = deepcopy(panel["graph"])
    name = next(n for n, node in bad["nodes"].items() if "->" in node["label"])
    bad["nodes"][name]["label"] = bad["nodes"][name]["label"].replace("-> ", "-> 9")
    with pytest.raises(ValueError):
        verify_panel_graph(group, bad, panel["panel"])


# ---------------------------------------------------------------------------
# Panel mode policy (frozen contract)
# ---------------------------------------------------------------------------

def test_panel_mode_requires_explicit_layout_and_loads_reference(packet):
    root, _ref, _spec, _manifest, _body, put, contract = packet
    legacy = put("inputs/legacy.json", contract)
    assert panel_mode_enabled(root, legacy) is False
    panels = put("inputs/panels.json", {**contract, "method_figure_layout": "panels"})
    assert panel_mode_enabled(root, panels) is True
    loaded = method_figure_layout({**contract, "method_figure_layout": "panels"})
    assert loaded == "panels"


def test_panel_mode_rejects_unsupported_adapter(packet):
    root, _ref, _spec, _manifest, _body, put, contract = packet
    bad = put("inputs/bad.json", {**contract, "adapter": "other/1",
                                  "method_figure_layout": "panels"})
    with pytest.raises(ValueError, match="panel_layout_adapter_unsupported"):
        method_figure_layout(json.loads((root / "inputs/bad.json").read_bytes()))


# ---------------------------------------------------------------------------
# Formal gate: complete group passes, collapsed single image fails
# ---------------------------------------------------------------------------

def test_complete_panel_group_passes(packet):
    root, ref, manifest, body, data_root = _panel_packet(packet)
    report = _validate(root, ref, manifest, body, data_root)
    assert report["status"] == "passed"
    assert sorted(f["panel"] for f in report["figures"]) == [1, 2, 3, 4]


def test_single_full_graph_image_fails_in_panel_mode(packet):
    from test_raster_method_review import raster_packet
    root, _ref, manifest, body, _review, _put = raster_packet(packet)
    # Rebind the manifest/contract to the panel-mode contract but keep the single
    # full-graph figure: this must be refused rather than silently accepted.
    ref = _panel_contract(packet)
    manifest["semantic_contract"] = ref
    with pytest.raises(ValueError, match="panel_figure_required|panel_requires_panel_contract|semantic_main_diagram_required"):
        check_figures(root, "manuscript/draft.md", body.encode(), manifest, semantic_contract=ref)


def test_missing_panel_is_blocked(packet):
    root, ref, manifest, body, data_root = _panel_packet(packet)
    removed = next(e for e in manifest["figures"] if e["figure_number"] == "1C")
    manifest["figures"] = [e for e in manifest["figures"] if e["figure_number"] != "1C"]
    manifest["artifact_ids"] = [i for i in manifest["artifact_ids"] if i != removed["artifact_id"]]
    body = body.replace("![Panel C](%s)\n\n图 1C. 面板 %s。" % (
        Path(removed["file"]).name,
        next(p["title"] for p in canonical_panels(root, ref)["group"]["panels"] if p["tag"] == "C")), "")
    with pytest.raises(ValueError, match="panel_coverage_mismatch"):
        _validate(root, ref, manifest, body, data_root)


def test_extra_or_duplicate_panel_is_blocked(packet):
    root, ref, manifest, body, data_root = _panel_packet(packet)
    from test_raster_method_review import raster_packet  # reuse a full-graph entry shape
    extra_manifest = deepcopy(manifest["figures"][0])
    extra_manifest["artifact_id"] = "art_dup"
    extra_manifest["figure_number"] = "2A"
    extra_manifest["file"] = "manuscript/panel-extra.png"
    (root / "manuscript/panel-extra.png").write_bytes(png(360, 240))
    extra_manifest["sha256"] = sha256((root / "manuscript/panel-extra.png").read_bytes()).hexdigest()
    extra_manifest["caption"] = "图 2A. 重复面板。"
    manifest["figures"].append(extra_manifest)
    manifest["artifact_ids"].append("art_dup")
    body = body + "\n\n![Panel A](panel-extra.png)\n\n图 2A. 重复面板。"
    # A re-submitted panel A (reusing its review under a new caption) is blocked;
    # any of duplicate-binding / caption-binding errors is a valid refusal.
    with pytest.raises(ValueError, match="panel_duplicate_in_figure|figure_duplicate_binding|panel_visual_review_caption_mismatch"):
        _validate(root, ref, manifest, body, data_root)


def test_wrong_bridge_dimension_between_panels_is_blocked(packet):
    root, ref, manifest, body, data_root = _panel_packet(packet)
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1A")
    graph = json.loads((root / entry["diagram"]["path"]).read_bytes())
    name = next(n for n, node in graph["nodes"].items() if "->" in node["label"])
    graph["nodes"][name]["label"] = graph["nodes"][name]["label"].replace("-> ", "-> 999")
    entry["diagram"] = {"path": "manuscript/panel-A-broken-graph.json",
                        "sha256": ""}
    broken = root / "manuscript/panel-A-broken-graph.json"
    blob = json.dumps(graph).encode()
    broken.write_bytes(blob)
    entry["diagram"]["sha256"] = sha256(blob).hexdigest()
    with pytest.raises(ValueError, match="panel_"):
        _validate(root, ref, manifest, body, data_root)


def test_reused_visual_review_from_other_panel_is_blocked(packet):
    """Panel B must not reuse panel A's review session/observations."""
    root, ref, manifest, body, data_root = _panel_packet(packet)
    a = next(e for e in manifest["figures"] if e["figure_number"] == "1A")
    b = next(e for e in manifest["figures"] if e["figure_number"] == "1B")
    b["visual_review"] = a["visual_review"]
    with pytest.raises(ValueError, match="raster_visual_review_version_mismatch"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_caption_number_must_match_tag(packet):
    root, ref, manifest, body, data_root = _panel_packet(packet)
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1B")
    entry["caption"] = "图 1C. 错号面板。"
    body = body.replace("图 1B. 面板 上下文统计与分母。", "图 1C. 错号面板。")
    # Changing a panel caption under its signed review (bound to the old caption)
    # is blocked at the panel archive binding, before any tag check.
    with pytest.raises(ValueError, match="panel_visual_review_caption_mismatch|panel_caption_tag_mismatch|figure_caption_number_mismatch"):
        _validate(root, ref, manifest, body, data_root)


def test_legacy_contract_still_reads_single_image(packet):
    """A contract without method_figure_layout keeps the legacy single-image path."""
    from test_raster_method_review import raster_packet
    root, ref, manifest, body, _review, _put = raster_packet(packet)
    report = check_figures(root, "manuscript/draft.md", body.encode(), manifest,
                           semantic_contract=ref)
    assert report["status"] == "passed"


def _panel_semantics_packet(packet):
    root, _ref, spec, _manifest, _body, put, _contract = packet
    ref, group = _panel_group(packet, "panels")
    entries, blocks = [], []
    for panel in group["panels"]:
        graph_ref = put("manuscript/sem-%s-graph.json" % panel["tag"], panel["graph"])
        caption = "图 1%s. 面板 %s。" % (panel["tag"], panel["title"])
        entries.append({"artifact_id": "art_sem_%s" % panel["tag"],
                        "figure_number": "1%s" % panel["tag"],
                        "kind": "diagram", "caption": caption,
                        "sources": spec["source_refs"], "diagram": graph_ref})
        blocks.append("![Panel %s](panel-%s.png)\n\n%s" % (panel["tag"], panel["tag"], caption))
    manifest = {"semantic_contract": ref, "figures": entries}
    body = "\n\n".join(["# Study", "## 摘要\n\nNo unbound percentage here.",
                        "## 1 方法", spec["blocks"]["method"], *blocks,
                        spec["blocks"]["results"]])
    return root, ref, manifest, body


def test_panel_semantics_checks_actual_manifest_caption(packet):
    from pathoreason.manuscript_semantics import check_semantics
    root, ref, manifest, body = _panel_semantics_packet(packet)
    assert check_semantics(root, body.encode(), manifest, ref)["mode"] == "instance"
    entry = manifest["figures"][0]
    entry["caption"] = "图 1A. 面板 输入缩放与 QKV，降低 9.99%。"
    body = body.replace("图 1A. 面板 输入缩放与 QKV。", entry["caption"])
    # Abstract and body stay correct; only the actual registered caption surface
    # carries the unbound percentage, so the finding must be attributed to caption.
    with pytest.raises(ValueError, match=r"derived_unregistered_percentage\[caption\]"):
        check_semantics(root, body.encode(), manifest, ref)


def test_semantics_rejects_nonstring_figure_caption(packet):
    from pathoreason.manuscript_semantics import check_semantics
    root, ref, manifest, body = _panel_semantics_packet(packet)
    manifest["figures"][0]["caption"] = ["not", "a", "string"]
    with pytest.raises(ValueError, match="semantic_caption_mismatch"):
        check_semantics(root, body.encode(), manifest, ref)


def test_legacy_semantics_checks_supplemental_manifest_caption(packet):
    from pathoreason.manuscript_semantics import check_semantics
    root, ref, _spec, manifest, _body, _put, _contract = packet
    # Keep the exact legacy main caption/diagram and append a supplemental figure
    # whose unbound percentage must be attributed to the caption surface.
    assert manifest["figures"][0]["kind"] == "diagram"
    body = "\n\n".join(["# Study", "## 摘要\n\nNo unbound percentage here.",
                        "## 1 方法", _spec["blocks"]["method"],
                        "![Main](%s)\n\n%s" % (Path(manifest["figures"][0]["file"]).name,
                                                manifest["figures"][0]["caption"]),
                        "![Extra](extra.png)\n\n图 1S. 补充说明，降低 9.99%。",
                        _spec["blocks"]["results"]])
    extra = {"artifact_id": "art_extra", "figure_number": "1S", "kind": "illustration",
             "caption": "图 1S. 补充说明，降低 9.99%。", "sources": _spec["source_refs"]}
    manifest["figures"].append(extra)
    manifest["artifact_ids"].append("art_extra")
    with pytest.raises(ValueError, match=r"derived_unregistered_percentage\[caption\]"):
        semantics.check_semantics(root, body.encode(), manifest, ref)


# ---------------------------------------------------------------------------
# Three-place derived percentages and numeric preflight
# ---------------------------------------------------------------------------

def _derived_exact_text():
    return {
        "abstract": "**结果** 相对 removal 的 rmse 降低为 A 轮 1.83%、B 轮 3.14%。",
        "wrong": "**结果** 相对 raw 的 rmse 降低为 A 轮 1.83%。",
        "body": "主候选 instance 相对 raw 的 rmse 降低为 A 轮 5.27%、B 轮 5.97%（分母：raw）。",
    }


def _derived_claims():
    from test_manuscript_guard_hardening import _by_id, _raw_keyed
    from pathoreason.manuscript_derived import generate_derived_claims
    _keyed, raw_rows = _raw_keyed()
    return generate_derived_claims(_by_id, "instance", ["rmse"], _keyed, raw_rows), {
        "A": {k: v for k, v in raw_rows.items() if False} or {},
    }


def _round_values():
    from test_manuscript_guard_hardening import _round_values as rv
    return rv()


def test_three_place_pass_when_all_bound():
    from test_manuscript_guard_hardening import _claims
    claims = _claims()
    draft = (
        "# Title\n\n## 摘要\n\n" + claims[0]["text"] + "\n\n## 1 背景\n\n" + claims[1]["text"]
    )
    from pathoreason.manuscript_derived import check_three_places
    result = check_three_places(claims, draft.encode(), _round_values(), caption=None)
    assert result["status"] == "passed"


def test_abstract_wrong_denominator_blocked_even_if_body_correct():
    from test_manuscript_guard_hardening import _claims
    from pathoreason.manuscript_derived import check_three_places
    claims = _claims()
    raw = next(c for c in claims if c["baseline"] == "raw")
    removal = next(c for c in claims if c["baseline"] == "removal")
    # Abstract states the removal-denominator value against raw (wrong denominator)
    draft = ("# T\n\n## 摘要\n\n**结果** 相对 raw 的 rmse 降低为 A 轮 1.83%。\n\n"
             "## 1 正文\n\n" + raw["text"] + "\n\n" + removal["text"])
    with pytest.raises(ValueError, match="derived_unregistered_percentage"):
        check_three_places(claims, draft.encode(), _round_values(), caption=None)


def test_caption_percentage_is_also_checked():
    from test_manuscript_guard_hardening import _claims
    from pathoreason.manuscript_derived import check_three_places
    claims = _claims()
    caption = "图 1. 方法。"  # no percentage -> fine
    result = check_three_places(claims, ("## 摘要\n\n" + claims[0]["text"]).encode(),
                                _round_values(), caption=caption)
    assert result["status"] == "passed"
    with pytest.raises(ValueError, match="derived_unregistered_percentage"):
        check_three_places(claims, b"## Summary\n\nNo number here.",
                           _round_values(), caption="附加说明：降低 9.99%。")


def test_preflight_reports_location_and_suggestion():
    from test_manuscript_guard_hardening import _claims
    from pathoreason.manuscript_derived import check_places, split_places
    claims = _claims()
    raw = next(c for c in claims if c["baseline"] == "raw")
    draft = ("# T\n\n## 摘要\n\n**结果** 相对 raw 的 rmse 降低为 A 轮 1.83%。\n\n"
             "## 1 正文\n\n" + raw["text"])
    result = check_places(claims, draft.encode(), _round_values(), caption=None)
    assert result["status"] == "blocked"
    finding, = result["findings"]
    assert finding["place"] == "abstract"
    assert finding["text"] == "1.83%"
    # 1.83% maps uniquely to the removal-denominator sentence, so the suggestion
    # must offer that exact host sentence (never raw just because it is earlier).
    assert finding["suggestion"].startswith("主候选 instance 相对 removal")
    assert "removal" in finding["suggestion_note"] or "轮次/条件" in finding["suggestion_note"]
    places = split_places(draft.encode())
    assert "1.83%" in places["abstract"]
    assert "5.27%" in places["body"]


def test_ordinary_text_percentages_not_flagged():
    from test_manuscript_guard_hardening import _claims
    from pathoreason.manuscript_derived import check_places
    claims = _claims()
    result = check_places(claims, "本研究纳入 207 例病例，未报告百分比。".encode(),
                          _round_values(), caption=None)
    assert result["status"] == "passed"
    assert result["mentions"] == 0


# ---------------------------------------------------------------------------
# Real CLI path: panels -> per-panel request/caption, numeric exits nonzero
# ---------------------------------------------------------------------------

def _import_cli():
    import importlib.util
    path = Path(__file__).resolve().parents[1] / "scripts" / "manuscript_figures.py"
    spec = importlib.util.spec_from_file_location("mfig_cli_panels", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _stub_cli(monkeypatch, root, reference, data_root):
    cli = _import_cli()
    monkeypatch.setattr(cli, "settings", lambda: {"data_root": str(data_root)})
    monkeypatch.setattr(cli, "workspace", lambda *a, **k: root)
    monkeypatch.setattr(cli, "contract_ref", lambda *a, **k: reference)

    class _Service:
        store = object()
    monkeypatch.setattr(cli, "Service", lambda: _Service())
    return cli


def _run_cli(cli, argv, monkeypatch):
    import contextlib
    import io
    monkeypatch.setattr("sys.argv", ["manuscript_figures.py", *argv])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = cli.main()
    return rc, out.getvalue()


def test_cli_panels_prepares_group_and_requests(packet, monkeypatch, tmp_path):
    root = packet[0]
    ref = _panel_contract(packet, "panels")
    cli = _stub_cli(monkeypatch, root, ref, tmp_path / "dataroot")
    rc, out = _run_cli(cli, ["panels", "--project", "prj_x",
                             "--output", "manuscript/panels-v1"], monkeypatch)
    assert rc == 0, out
    summary = json.loads(out)
    assert summary["panel_mode"] is True
    assert [p["panel"] for p in summary["panels"]] == [1, 2, 3, 4]
    for item in summary["panels"]:
        for key in ("graph", "caption", "request"):
            assert (root / item[key]).is_file(), item
        request = json.loads((root / item["request"]).read_bytes())
        # The panel graph is the first source and at least one frozen source follows.
        assert request["sources"][0] == item["graph"]
        assert len(request["sources"]) >= 2
        assert request["panel"]["panel"] == item["panel"]
        assert request["semantics"]["panel"]["panel"] == item["panel"]
    # Every panel's request still verifies against the canonical panel graph.
    from pathoreason.manuscript_generation import check_generation_request
    for item in summary["panels"]:
        body = json.loads((root / item["request"]).read_bytes())
        check_generation_request(root, body, reference=ref)


def test_cli_check_forwards_project_scope_to_panel_archive(packet, monkeypatch, tmp_path):
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    (root / "manuscript").mkdir(exist_ok=True)
    (root / "manuscript/draft.md").write_bytes(body.encode())
    (root / "manuscript/manifest.json").write_text(json.dumps(manifest))
    cli = _stub_cli(monkeypatch, root, ref, data_root)
    rc, out = _run_cli(cli, ["check", "--project", PROJECT_ID,
                             "--manuscript", "manuscript/draft.md",
                             "--manifest", "manuscript/manifest.json"], monkeypatch)
    assert rc == 0, out
    report = json.loads(out)
    assert report["status"] == "passed"
    assert sorted(f["panel"] for f in report["figures"]) == [1, 2, 3, 4]
    # The pre-fix scope omitted project_id, which cannot locate the host archive.
    from pathoreason.manuscript_figures import check_figures
    with pytest.raises(ValueError, match="panel_generation_archive_scope_required"):
        check_figures(root, "manuscript/draft.md", body.encode(), manifest,
                      semantic_contract=ref,
                      review_scope={"data_root": str(data_root)})


def test_cli_numeric_blocked_exits_nonzero(packet, monkeypatch, tmp_path):
    from test_manuscript_guard_hardening import _claims
    root = packet[0]
    ref = _panel_contract(packet, "panels")
    cli = _stub_cli(monkeypatch, root, ref, tmp_path / "dataroot")
    (root / "manuscript").mkdir(exist_ok=True)
    # Abstract percentage that is not bound (wrong denominator).
    (root / "manuscript/panel-draft.md").write_text(
        "# T\n\n## 摘要\n\n**结果** 相对 raw 的 rmse 降低为 A 轮 1.83%。\n",
        encoding="utf-8")
    rc, out = _run_cli(cli, ["numeric", "--project", "prj_x",
                             "--manuscript", "manuscript/panel-draft.md"], monkeypatch)
    assert rc == 1, out
    result = json.loads(out)
    assert result["status"] == "blocked"
    assert result["findings"][0]["place"] == "abstract"


def test_finding_ambiguous_value_offers_no_single_condition():
    """_finding only suggests a sentence when exactly one claim carries the value."""
    from decimal import Decimal
    from pathoreason.manuscript_derived import _finding
    sentence_a = "主候选 相对 raw 的 rmse 降低为 A 轮 1.83%（分母：raw）。"
    sentence_b = "主候选 相对 removal 的 rmse 降低为 A 轮 1.83%（分母：removal）。"
    claims = [{"text": sentence_a}, {"text": sentence_b}]
    ambiguous = _finding("abstract", "降低 1.83%。", Decimal("1.83"), 2, 3, 8, claims)
    assert ambiguous["suggestion"] == ""
    assert len(ambiguous["candidates"]) == 2
    # A value carried by exactly one claim suggests that full sentence.
    unique = _finding("abstract", "降低 5.27%。", Decimal("5.27"), 2, 3, 8,
                      [{"text": "主候选 相对 raw 的 rmse 降低为 A 轮 5.27%（分母：raw）。"},
                       {"text": sentence_b}])
    assert unique["suggestion"].startswith("主候选 相对 raw")
    assert "轮次/条件" in unique["suggestion_note"]


# ---------------------------------------------------------------------------
# Host generation archive binding on the panel branch
# ---------------------------------------------------------------------------

def test_panel_missing_archive_is_blocked(packet, tmp_path):
    """A panel with no host archive entry cannot pass the gate."""
    import shutil
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    # Remove the archived request documents, not the directory, so the gate's
    # load_archive hits a missing file rather than a missing tree.
    requests_dir = data_root / "generation-requests" / PROJECT_ID / "requests"
    assert requests_dir.is_dir()
    for entry_file in requests_dir.glob("*.json"):
        entry_file.unlink()
    with pytest.raises(ValueError, match="panel_generation_archive_unverified|generation_request_archive_missing"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_swapped_archive_entry_is_blocked(packet, tmp_path):
    """Panel B must not point at panel A's archived request (wrong blueprint hash)."""
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    a = next(e for e in manifest["figures"] if e["figure_number"] == "1A")
    b = next(e for e in manifest["figures"] if e["figure_number"] == "1B")
    a_gen = json.loads((root / a["generation"]["path"]).read_bytes())
    b_gen = json.loads((root / b["generation"]["path"]).read_bytes())
    b_gen["request_sha256"] = a_gen["request_sha256"]
    blob = json.dumps(b_gen).encode()
    (root / b["generation"]["path"]).write_bytes(blob)
    b["generation"]["sha256"] = sha256(blob).hexdigest()
    with pytest.raises(ValueError, match="panel_generation_candidate_|panel_generation_archive_|panel_generation_request_"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_caption_file_trailing_lf_is_transport_only(packet, tmp_path):
    """The generated caption file's single terminal LF is a transport variant.

    The review signs the exact caption-file text (one trailing LF) while the
    manifest and adjacent Markdown carry the same visible caption without it.
    Any other change, including a second trailing LF, still blocks.
    """
    from pathoreason.manuscript_visual_review import caption_sha256
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1A")
    caption = entry["caption"]
    assert not caption.endswith("\n")
    caption_file = root / "manuscript/panel-A-caption.md"
    caption_file.write_bytes((caption + "\n").encode("utf-8"))
    review_path = root / entry["visual_review"]["path"]
    review = json.loads(review_path.read_bytes())

    def sign(text):
        review["caption_sha256"] = caption_sha256(text)
        review["host_attestation"] = attest(review, KEY)
        blob = json.dumps(review).encode("utf-8")
        review_path.write_bytes(blob)
        entry["visual_review"]["sha256"] = sha256(blob).hexdigest()

    sign(caption_file.read_text(encoding="utf-8"))
    assert _validate(root, ref, manifest, body, data_root)["status"] == "passed"
    sign(caption + "\n\n")
    with pytest.raises(ValueError, match="panel_visual_review_caption_mismatch"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_wrong_caption_under_signed_review_is_blocked(packet, tmp_path):
    """A caption changed under the signed panel review is rejected."""
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1A")
    entry["caption"] = "图 1A. 篡改后的图注。"
    body = body.replace("图 1A. 面板 输入缩放与 QKV。", "图 1A. 篡改后的图注。")
    with pytest.raises(ValueError, match="panel_visual_review_caption_mismatch|panel_caption_tag_mismatch|figure_caption_tag_mismatch"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_candidate_bytes_must_match_generation_receipt(packet, tmp_path):
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1A")
    entry["generation"] = {"path": entry["generation"]["path"], "sha256": "0" * 64}
    # A generation receipt whose bytes no longer match the archived candidate is
    # rejected by the generation binding (or the archive candidate-bytes check).
    with pytest.raises(ValueError, match="panel_generation_candidate_bytes_mismatch|figure_generation_changed_or_missing"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_requires_real_provider_reference_archive(packet, tmp_path):
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    request = json.loads((root / manifest["figures"][0]["generation"]["path"]).read_bytes())
    reference = data_root / "generation-requests" / PROJECT_ID / "references" / (
        request["request_sha256"] + ".png")
    # The request digest is not a reference digest; find the archived reference the
    # fixture actually wrote and remove it.
    references = list((data_root / "generation-requests" / PROJECT_ID / "references").glob("*.png"))
    assert references
    references[0].unlink()
    with pytest.raises(ValueError, match="panel_generation_reference_archive_unverified"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_provider_reference_hash_must_match_archive(packet, tmp_path):
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1A")
    def tamper(candidate):
        refs = [s for s in candidate["sources"] if s.get("role") == "reference_image"]
        assert len(refs) == 1
        refs[0]["sha256"] = "0" * 64
    _rewrite_panel_archive(root, entry, data_root, mutate_candidate=tamper)
    with pytest.raises(ValueError, match="panel_generation_reference_hash_mismatch"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_candidate_must_list_provider_sources(packet, tmp_path):
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1B")
    _rewrite_panel_archive(root, entry, data_root,
                           mutate_candidate=lambda cand: cand.pop("sources"))
    with pytest.raises(ValueError, match="panel_generation_candidate_sources_required"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_archive_provider_must_match_candidate(packet, tmp_path):
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1A")
    _rewrite_panel_archive(root, entry, data_root,
                           mutate_request=lambda req: req["config"].__setitem__("provider", "other"))
    with pytest.raises(ValueError, match="panel_generation_request_provider_mismatch"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_archive_model_must_match_candidate(packet, tmp_path):
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1B")
    _rewrite_panel_archive(root, entry, data_root,
                           mutate_request=lambda req: req["config"].__setitem__("model", "other-model"))
    with pytest.raises(ValueError, match="panel_generation_request_model_mismatch"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_archive_requires_normalized_config_not_provider_config(packet, tmp_path):
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1C")
    def legacy_shape(req):
        req["provider_config"] = req.pop("config")
    _rewrite_panel_archive(root, entry, data_root, mutate_request=legacy_shape)
    with pytest.raises(ValueError, match="panel_generation_request_config_missing"):
        _validate(root, ref, manifest, body, data_root)


def test_panel_archive_candidate_provider_and_model_are_required(packet, tmp_path):
    root, ref, manifest, body, data_root = _panel_packet(packet, data_root=tmp_path / "dr")
    entry = next(e for e in manifest["figures"] if e["figure_number"] == "1D")
    _rewrite_panel_archive(root, entry, data_root,
                           mutate_candidate=lambda cand: cand.pop("provider"))
    with pytest.raises(ValueError, match="panel_generation_candidate_provider_missing"):
        _validate(root, ref, manifest, body, data_root)


def test_generate_image_archives_real_normalized_panel_request(packet, tmp_path, monkeypatch):
    """Use the production entry to write the exact paid request/candidate wire shape."""
    import types
    import pathoreason.study_io as study_io
    import pathoreason.service as service_mod
    import pathoreason.manuscript_semantics as sem
    from pathoreason.manuscript_generation import build_generation_request
    from pathoreason.manuscript_generation_archive import (
        load_archive, verify_candidate_binding,
    )
    root, _ref, spec, _manifest, _body, put, _contract = packet
    ref, group = _panel_group(packet, "panels")
    panel = group["panels"][0]
    graph_ref = put("manuscript/live-panel-graph.json", panel["graph"])
    frozen = [item["path"] for item in spec["source_refs"]]
    built = build_generation_request(
        root, {"path": graph_ref["path"], "sha256": graph_ref["sha256"]},
        sources=[graph_ref["path"], *frozen], reference=ref)
    built["panel"] = {"panel": panel["panel"], "tag": panel["tag"],
                      "parent_graph_sha256": group["graph_sha256"]}
    request_rel = "manuscript/live-request.json"
    (root / request_rel).write_text(json.dumps(built, ensure_ascii=False, indent=2) + "\n")
    data_root = tmp_path / "live-dr"
    cfg = {"data_root": str(data_root),
           "legacy_root": "/home/bxn/projects/auto-research"}
    monkeypatch.setattr(study_io, "workspace", lambda pid, c: root)
    monkeypatch.setattr(study_io, "private_image_config",
                        lambda c: {"provider": "seedream", "model": "case-configured-model",
                                   "api_key_env": "ARK_API_KEY", "api_key": "test-key",
                                   "size": "2K"})
    monkeypatch.setattr(service_mod, "Service", lambda: object())
    monkeypatch.setattr(sem, "contract_ref", lambda svc, pid: ref)
    image = png(360, 240)
    consumed = []

    def run(argv, **kwargs):
        request_path = Path(argv[argv.index("--request") + 1])
        consumed.append(request_path)
        output_dir = Path(argv[argv.index("--output-dir") + 1])
        request = json.loads(request_path.read_bytes())
        output_dir.mkdir(parents=True)
        provider_sources = []
        for source in request.get("sources", []):
            path = Path(source)
            path = path if path.is_absolute() else request_path.parent / path
            provider_sources.append({"path": str(path.resolve()),
                                     "sha256": sha256(path.read_bytes()).hexdigest()})
        for reference in request.get("reference_images", []):
            path = Path(reference)
            path = path if path.is_absolute() else request_path.parent / path
            provider_sources.append({"path": str(path.resolve()), "role": "reference_image",
                                     "sha256": sha256(path.read_bytes()).hexdigest()})
        candidate = {"schema": "method-figure-candidate/1.0", "status": "pending_review",
                     "sha256": sha256(image).hexdigest(), "image": "original.png",
                     "provider": "seedream", "model": request["config"]["model"],
                     "prompt": request["prompt"], "reference_image_count": 1,
                     "sources": provider_sources,
                     "request_sha256": sha256(request_path.read_bytes()).hexdigest()}
        (output_dir / "candidate.json").write_text(json.dumps(candidate, ensure_ascii=False))
        return types.SimpleNamespace(returncode=0)

    monkeypatch.setattr(study_io.subprocess, "run", run)
    candidate_path = study_io.generate_image(PROJECT_ID, request_rel, "manuscript/live-out", cfg)
    candidate = json.loads(Path(candidate_path).read_bytes())
    assert candidate["provider"] == "seedream"
    assert candidate["model"] == "case-configured-model"
    archive = load_archive(data_root, PROJECT_ID, candidate["request_sha256"])["request"]
    assert "provider_config" not in archive
    assert archive["config"]["provider"] == "seedream"
    assert archive["config"]["model"] == "case-configured-model"
    binding = verify_candidate_binding(data_root, PROJECT_ID, candidate["request_sha256"])
    assert binding["document"]["provider"] == archive["config"]["provider"]
    assert binding["document"]["model"] == archive["config"]["model"]
    # The provider consumed the immutable archive bytes, not the editable
    # project-side request.json.
    assert consumed and consumed[0] == Path(
        data_root / "generation-requests" / PROJECT_ID / "requests" /
        (candidate["request_sha256"] + ".json"))
    assert consumed[0].read_bytes() == json.dumps(
        json.loads(consumed[0].read_bytes()), ensure_ascii=False, indent=2).encode() + b"\n"


# ---------------------------------------------------------------------------
# Frozen panel geometry: legacy canonical default vs. opt-in lanes-v2
# ---------------------------------------------------------------------------

def _cells(group, tag):
    panel = next(p for p in group["panels"] if p["tag"] == tag)
    return {name: node["at"] for name, node in panel["graph"]["nodes"].items()}, panel


def _router_crossings(graph):
    """Count real orthogonal route crossings produced by the shared diagram router.

    Straight cell-to-cell lines misjudge diagonal fan-out edges, so this uses the
    same ``diagram_geometry`` routes the raster/SVG renderers draw: each connection
    is a polyline whose interior segments are checked for a proper orthogonal
    crossing with another edge's interior segments. Edges sharing an endpoint and
    overlaps at a shared bend are ignored; any other crossing is a layout smell.
    """
    from pathoreason.manuscript_diagram import diagram_geometry
    _compact, _boxes, conns = diagram_geometry(graph)

    def segments(points):
        return [(points[k], points[k + 1]) for k in range(len(points) - 1)]

    def horizontal(seg):
        return seg[0][1] == seg[1][1]

    def crosses(s1, s2):
        h1, h2 = horizontal(s1), horizontal(s2)
        if h1 == h2:
            return False
        if not h1:
            s1, s2 = s2, s1
        (x1, y1), (x2, y2) = sorted(s1)
        (vx1, vy1), (vx2, vy2) = s2
        vx = vx1
        vy_low, vy_high = sorted((vy1, vy2))
        return x1 < vx < x2 and vy_low < y1 < vy_high

    count = 0
    for i in range(len(conns)):
        ei, pi = conns[i]
        for j in range(i + 1, len(conns)):
            ej, pj = conns[j]
            if {ei["from"], ei["to"]} & {ej["from"], ej["to"]}:
                continue
            for s1 in segments(pi):
                for s2 in segments(pj):
                    if crosses(s1, s2):
                        count += 1
    return count


def test_panel_geometry_defaults_to_canonical_and_rejects_unknown(packet):
    from pathoreason.manuscript_panels import method_panel_geometry
    root, _ref, _spec, _manifest, _body, put, contract = packet
    # An absent key keeps the historical canonical geometry (old history safe).
    assert method_panel_geometry(contract) == "canonical"
    good = put("inputs/geo.json", {**contract, "method_panel_geometry": "lanes-v2"})
    assert method_panel_geometry(json.loads((root / "inputs/geo.json").read_bytes())) == "lanes-v2"
    bad = put("inputs/badgeo.json", {**contract, "method_panel_geometry": "lanes-v3"})
    with pytest.raises(ValueError, match="method_panel_geometry_invalid"):
        method_panel_geometry(json.loads((root / "inputs/badgeo.json").read_bytes()))
    # lanes-v2 is refused for adapters without the pinned lanes table.
    with pytest.raises(ValueError, match="panel_geometry_adapter_unsupported"):
        method_panel_geometry({"adapter": "other/1", "method_panel_geometry": "lanes-v2"})


def test_legacy_canonical_geometry_is_unchanged_and_byte_verified(packet):
    """The default (no method_panel_geometry) must equal the explicit canonical one
    and still verify; instance panels gain no ``panel_geometry`` semantics key."""
    _ref, legacy = _panel_group(packet)
    _ref, canonical = _panel_group(packet, geometry="canonical")
    # The node placement and edges are identical whether the geometry key is absent
    # (historical contract) or explicitly "canonical"; only the bound contract hash
    # can differ. No canonical panel gains a panel_geometry semantics key.
    for old, new in zip(legacy["panels"], canonical["panels"]):
        assert old["graph"]["nodes"] == new["graph"]["nodes"]
        assert old["edges"] == new["edges"]
    for spec in legacy["panels"] + canonical["panels"]:
        assert "panel_geometry" not in spec["graph"]["semantics"]
        verify_panel_graph(legacy if spec in legacy["panels"] else canonical,
                           spec["graph"], spec["panel"])
    cells, _b = _cells(legacy, "B")
    assert cells["kmean"] == [0, 0] and cells["kv"][0] == 1


def test_lanes_v2_instance_matches_frozen_coordinates(packet):
    _ref, group = _panel_group(packet, geometry="lanes-v2")
    a, aa = _cells(group, "A")
    assert a["features"] == [0, 1] and a["scale"] == [1, 1] and a["norm"] == [2, 1]
    assert a["key"] == [3, 0] and a["value"] == [3, 1] and a["query"] == [3, 2]
    assert a["kmean"] == [4, 0] and a["kv"] == [4, 1]
    # Q has no same-row downstream in instance: it feeds only the next panel.
    assert all(not (aa["graph"]["nodes"][n]["at"][1] == a["query"][1] and a["query"][0] <
                    aa["graph"]["nodes"][n]["at"][0]) for n in aa["graph"]["nodes"])
    b, bb = _cells(group, "B")
    assert b["kmean"] == [0, 0] and b["query"] == [0, 1] and b["kv"] == [0, 2]
    assert b["denominator"] == [1, 0] and b["numerator"] == [1, 2] and b["divide"] == [2, 1]
    c, _cc = _cells(group, "C")
    assert c["project"] == [0, 1] and c["residual_scale"] == [1, 1] and c["add"] == [2, 1]
    assert c["scale"] == [2, 2]           # scaled x rises into the Add from below
    d, dd = _cells(group, "D")
    assert d["add"] == [0, 1] and d["encode"] == [1, 1] and d["pool"] == [2, 1]
    assert d["head"] == [3, 1] and d["output"] == [4, 1]
    assert d["attention"] == [2, 0]        # above, between encode and pool
    # encode -> pool is a straight horizontal edge on the lower main row; a real
    # router yields a single segment that never dips through the attention row.
    from pathoreason.manuscript_diagram import diagram_geometry
    _compact, _boxes, conns = diagram_geometry(dd["graph"])
    assert [pts for e, pts in conns if e["from"] == "encode" and e["to"] == "pool"]
    for tag in ("A", "B", "C", "D"):
        _cells_map, panel = _cells(group, tag)
        assert _router_crossings(panel["graph"]) == 0, tag
    for spec in group["panels"]:
        verify_panel_graph(group, spec["graph"], spec["panel"])


def test_legacy_and_lanes_v2_carry_same_structure(packet):
    """Geometry only moves nodes: ids, labels, edges and source/locator are exact."""
    _ref, legacy = _panel_group(packet)
    _ref, lanes = _panel_group(packet, geometry="lanes-v2")
    spec = packet[2]
    canonical = {(e["from"], e["to"]): (e["source"], e["locator"]) for e in spec["graph"]["edges"]}
    for old, new in zip(legacy["panels"], lanes["panels"]):
        assert old["panel"] == new["panel"] and old["tag"] == new["tag"]
        assert old["edges"] == new["edges"]
        assert {n: v["label"] for n, v in old["graph"]["nodes"].items()} == \
               {n: v["label"] for n, v in new["graph"]["nodes"].items()}
        for edge in new["edges"]:
            assert (edge["source"], edge["locator"]) == canonical[(edge["from"], edge["to"])]


def _shared_packet(packet):
    """A real derived bag_shared contract (main_condition shared) over the fixture."""
    return _panel_contract(packet, geometry="lanes-v2", main_condition="shared")


def test_bag_shared_groups_all_25_edges_without_crossing(packet):
    """The real bag_shared graph (25 edges) must partition exactly and cross-free.

    This is the derived canonical graph, not a hand-built fixture: the shared
    ``query -> shared_query -> numerator/denominator`` path is a real edge set.
    """
    from pathoreason.manuscript_semantics import expected
    root = packet[0]
    ref = _shared_packet(packet)
    spec = expected(root, ref)
    assert spec["mode"] == "bag_shared"
    full = {(e["from"], e["to"]) for e in spec["graph"]["edges"]}
    assert len(full) == 25
    group = canonical_panels(root, ref)["group"]
    union = [(e["from"], e["to"]) for p in group["panels"] for e in p["edges"]]
    assert sorted(union) == sorted(full) and len(union) == len(set(union)) == 25
    cells_b, b = _cells(group, "B")
    # query folds horizontally into shared_query on the median row, one row above
    # kv, so the arrow never reaches across S.
    assert cells_b["query"] == [0, 1] and cells_b["shared_query"] == [1, 1]
    assert cells_b["kmean"] == [1, 0] and cells_b["kv"] == [1, 2]
    assert cells_b["denominator"] == [2, 0] and cells_b["numerator"] == [2, 2]
    assert cells_b["divide"] == [3, 1]
    assert _router_crossings(b["graph"]) == 0
    # Real router: query -> shared_query stays above the kv box (never through S).
    from pathoreason.manuscript_diagram import diagram_geometry
    _compact, boxes, conns = diagram_geometry(b["graph"])
    route = [pts for e, pts in conns if e["from"] == "query" and e["to"] == "shared_query"][0]
    left, top, right, bottom = boxes["kv"]
    assert not any(left < x < right and top < y < bottom for x, y in route)
    for spec in group["panels"]:
        verify_panel_graph(group, spec["graph"], spec["panel"])


def test_bag_shared_verifies_under_both_geometries(packet):
    """bag_shared derives and self-verifies under canonical and lanes-v2; the fold
    is placed without a cell collision in both (an instance-only crash is not
    papered over by a geometry fake fixture)."""
    from pathoreason.manuscript_semantics import expected
    root = packet[0]
    for geometry in ("canonical", "lanes-v2"):
        ref = _panel_contract(packet, geometry=geometry, main_condition="shared")
        spec = expected(root, ref)
        assert len(spec["graph"]["edges"]) == 25
        group = canonical_panels(root, ref)["group"]
        for panel in group["panels"]:
            cells = {n: v["at"] for n, v in panel["graph"]["nodes"].items()}
            assert len(cells) == len({tuple(c) for c in cells.values()}), (geometry, panel["tag"])
            verify_panel_graph(group, panel["graph"], panel["panel"])


def test_lanes_v2_panel_prompt_drops_external_dimension_line(packet):
    from pathoreason.manuscript_generation import build_brief
    _ref, legacy = _panel_group(packet)
    _ref, lanes = _panel_group(packet, geometry="lanes-v2")
    for group in (legacy, lanes):
        for spec in group["panels"]:
            brief = build_brief(spec["graph"])
            # Every node's own concrete label and the full edge list survive.
            for name, node in spec["graph"]["nodes"].items():
                assert node["label"].replace("\n", " ") in brief
            for edge in spec["edges"]:
                assert "%s -> %s" % (edge["from"], edge["to"]) in brief
    # The canonical default keeps the historical dimension line; lanes-v2 drops the
    # box-external repeat and tells the model not to draw it as new text/arrows.
    d_legacy = build_brief(_cells(legacy, "D")[1]["graph"])
    d_lanes = build_brief(_cells(lanes, "D")[1]["graph"])
    assert "维度（仅本面板出现的量）" in d_legacy
    assert "维度（仅本面板出现的量）" not in d_lanes
    assert "不要把维度当作框外新文字" in d_lanes


def test_lanes_v2_formal_gate_passes_with_matching_geometry(packet):
    """The whole group gate still passes when the frozen contract opts into
    lanes-v2; the geometry is read from the same contract at derive/verify time."""
    root, ref, manifest, body, data_root = _panel_packet(packet, geometry="lanes-v2")
    report = _validate(root, ref, manifest, body, data_root)
    assert report["status"] == "passed"
    for spec in canonical_panels(root, ref)["group"]["panels"]:
        assert spec["graph"]["semantics"]["panel_geometry"] == "lanes-v2"
