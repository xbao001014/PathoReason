"""Bind a visual assessment to original raster bytes and a source-bound blueprint."""
import json
from pathlib import Path
import re
import struct
from .manuscript_diagram import graph_parts


def image_size(blob):
    if blob.startswith(b"\x89PNG\r\n\x1a\n") and len(blob) >= 33 and blob[12:16] == b"IHDR":
        width,height = struct.unpack(">II",blob[16:24])
        if width > 0 and height > 0:
            return width,height
    if blob.startswith(b"\xff\xd8"):
        i=2
        while i+4 <= len(blob):
            if blob[i] != 255:
                break
            marker=blob[i+1]
            if marker in (0xd9,0xda):
                break
            if marker in (0xd8,0x01) or 0xd0 <= marker <= 0xd7:
                i+=2
                continue
            size=int.from_bytes(blob[i+2:i+4],"big")
            if size < 2 or i+2+size > len(blob):
                break
            if marker in (0xc0,0xc1,0xc2) and size >= 8:
                height,width=struct.unpack(">HH",blob[i+5:i+9])
                if width > 0 and height > 0:
                    return width,height
            i+=size+2
    raise ValueError("raster_method_format_invalid")


_DIMENSION = re.compile(r"\d+\s*(?:->|→)\s*\d+")
# A standalone width may be written in English ("1536 dimensions") or Chinese
# ("1536 维", "1536 维度"); both name the same quantity in a label.
_DIMENSIONS_WORD = re.compile(r"(\d+)\s*(?:dimensions?|维(?:度)?)")


def _dimension_signature(text):
    """Ordered dimension transitions present in a label, used to catch a
    misread projection such as 32→1556 versus the canonical 32→1536."""
    arrows = [_norm(seg) for seg in _DIMENSION.findall(text)]
    bare = [_norm(m) for m in _DIMENSIONS_WORD.findall(text)]
    for base in arrows:
        digits = re.findall(r"\d+", base)
        if len(digits) == 2 and digits[0] != digits[1]:
            bare.append(base)
    return arrows, bare


def _dimension_diagnostic(name, canonical, observed):
    """Describe a dimension mismatch using the observed and expected values."""
    if observed:
        actual = ", ".join(sorted(observed))
    else:
        actual = "none"
    if canonical:
        expected = ", ".join(sorted(canonical))
    else:
        expected = "none"
    return ("raster_visual_node_dimension_mismatch: %s "
            "(observed dimensions %s; expected one of %s)" % (name, actual, expected))


def _norm(seg):
    return re.sub(r"\s+", "", seg).replace("→", "->")


def check_raster(root, entry, blob, graph, read_reference, review_scope=None):
    from .manuscript_visual_review import (
        REVIEW_SCHEMA, check_request_binding, check_review, review_prompt_sha256,
        verify_attestation,
    )
    nodes,edges=graph_parts(graph)
    width,height=image_size(blob)
    digest=entry["sha256"]
    origin=entry.get("origin","generated")
    if origin not in ("generated","provided"):
        raise ValueError("raster_method_origin_invalid")
    generation=None
    if origin=="generated":
        generation=json.loads(read_reference(root,entry.get("generation"),"generation"))
        if generation.get("sha256")!=digest or generation.get("status") not in ("pending_review","reviewed"):
            raise ValueError("raster_generation_image_mismatch")
    review=json.loads(read_reference(root,entry.get("visual_review"),"visual_review"))
    prompt_sha256 = review_prompt_sha256(generation) if generation is not None else review.get("prompt_sha256")
    if review.get("schema_version")!=REVIEW_SCHEMA:
        raise ValueError("raster_visual_review_required")
    check_review(review,digest,entry["diagram"]["sha256"],prompt_sha256,(width,height))
    request=json.loads(read_reference(root,entry.get("review_request"),"review_request"))
    drafting = (review_scope if review_scope else
                {"conversation": request.get("drafting_conversation"),
                 "turn": request.get("drafting_turn")})
    check_request_binding(request,review,drafting)
    verify_attestation(review, data_root=(review_scope or {}).get("data_root"))
    # Panel sub-graphs additionally require the real host generation archive so a
    # panel draft cannot pass on a hand-crafted receipt with no paid provenance.
    # Legacy single-graph figures keep their existing checks unchanged.
    if (graph.get("semantics") or {}).get("panel") is not None:
        check_panel_generation_archive(root, entry, blob, graph, generation,
                                       review_scope, review)
    ok, errors = evaluate_comparison(review, nodes, edges, width, height)
    if not ok:
        raise ValueError(errors[0] if errors else "raster_visual_review_blocked")
    return len(edges)


def check_panel_generation_archive(root, entry, blob, graph, generation, review_scope, review):
    """Bind a panel figure to the immutable host generation archive.

    The provider receipt records ``request_sha256``; the formal gate looks that
    archive up directly and verifies the exact request bytes, the candidate bytes
    hash, the candidate image SHA, the bound blueprint hash (the panel graph) and
    the panel identity against the archived request. The review's recorded
    ``caption_sha256`` must equal the panel's current caption. A missing archive,
    a swapped archive entry or a mismatched caption blocks the panel gate.
    """
    from hashlib import sha256
    scope = review_scope or {}
    data_root = scope.get("data_root")
    project_id = scope.get("project_id")
    if not data_root or not project_id:
        raise ValueError("panel_generation_archive_scope_required")
    if generation is None:
        raise ValueError("panel_generation_receipt_required")
    digest = generation.get("request_sha256")
    if not isinstance(digest, str):
        raise ValueError("panel_generation_request_hash_missing")
    from .manuscript_generation_archive import load_archive, verify_candidate_binding
    try:
        archive = load_archive(data_root, project_id, digest)
        candidate = verify_candidate_binding(data_root, project_id, digest)
    except ValueError as exc:
        raise ValueError("panel_generation_archive_unverified: %s" % exc) from None
    request = archive["request"]
    bound = (request.get("blueprint") or {}).get("sha256")
    if bound != entry["diagram"]["sha256"]:
        raise ValueError("panel_generation_archive_blueprint_mismatch")
    semantics = graph.get("semantics") or {}
    archived_panel = request.get("panel")
    if not isinstance(archived_panel, dict):
        raise ValueError("panel_generation_archive_panel_missing")
    if (archived_panel.get("panel") != semantics.get("panel")
            or archived_panel.get("tag") != semantics.get("tag")
            or archived_panel.get("parent_graph_sha256") != semantics.get("parent_graph_sha256")):
        raise ValueError("panel_generation_archive_panel_mismatch")
    # Candidate content hash must equal the registered generation receipt bytes,
    # and the candidate image SHA must equal the registered figure bytes.
    if candidate.get("candidate_sha256") != entry["generation"]["sha256"]:
        raise ValueError("panel_generation_candidate_bytes_mismatch")
    if candidate.get("image_sha256") != entry["sha256"]:
        raise ValueError("panel_generation_candidate_image_mismatch")
    # The archived request prompt must equal the archived provider candidate prompt,
    # and the archived provider/model must match the candidate's recorded values.
    # A live Seedream archive stores the normalized request under ``config`` and the
    # provider receipt carries top-level ``provider``/``model``; there is no
    # ``provider_config`` alias, so a hand-written or stale archive cannot pass.
    document = candidate.get("document") or {}
    cand_prompt = document.get("prompt")
    if not isinstance(cand_prompt, str) or request.get("prompt") != cand_prompt:
        raise ValueError("panel_generation_request_prompt_mismatch")
    config = request.get("config")
    if not isinstance(config, dict):
        raise ValueError("panel_generation_request_config_missing")
    provider = config.get("provider")
    model = config.get("model")
    if not isinstance(provider, str) or not provider.strip():
        raise ValueError("panel_generation_request_provider_missing")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("panel_generation_request_model_missing")
    cand_provider = document.get("provider")
    cand_model = document.get("model")
    if not isinstance(cand_provider, str) or not cand_provider.strip():
        raise ValueError("panel_generation_candidate_provider_missing")
    if not isinstance(cand_model, str) or not cand_model.strip():
        raise ValueError("panel_generation_candidate_model_missing")
    if cand_provider != provider:
        raise ValueError("panel_generation_request_provider_mismatch")
    if cand_model != model:
        raise ValueError("panel_generation_request_model_mismatch")
    # Reference PNG: the request's reference receipt SHA must resolve to the host
    # reference archive (so a moved project copy does not break acceptance), and
    # the provider receipt's own reference source must carry that exact hash. The
    # provider receipt records every input it actually read, so checking it closes
    # the gap where a request archived a reference that was never sent.
    # Panel receipts are a paid production route: every panel must carry the
    # host composition reference, the provider's actual reference source and the
    # exact regular sources it read. There is no legacy bypass here; the single
    # raster/SVG path keeps its historical checks separate.
    ref_receipt = request.get("reference_receipt")
    if (not isinstance(ref_receipt, dict)
            or not re.fullmatch(r"[a-f0-9]{64}", str(ref_receipt.get("png_sha256", "")))):
        raise ValueError("panel_generation_reference_receipt_required")
    ref_sha = ref_receipt["png_sha256"]
    reference_images = request.get("reference_images")
    if not isinstance(reference_images, list) or len(reference_images) != 1:
        raise ValueError("panel_generation_reference_image_required")
    from .manuscript_generation_archive import load_reference_image
    try:
        load_reference_image(data_root, project_id, ref_sha)
    except ValueError as exc:
        raise ValueError("panel_generation_reference_archive_unverified: %s" % exc) from None
    cand_sources = document.get("sources")
    if not isinstance(cand_sources, list) or not cand_sources:
        raise ValueError("panel_generation_candidate_sources_required")
    if not all(isinstance(item, dict) for item in cand_sources):
        raise ValueError("panel_generation_candidate_sources_invalid")
    provider_refs = [item for item in cand_sources if item.get("role") == "reference_image"]
    if len(provider_refs) != 1:
        raise ValueError("panel_generation_reference_source_required")
    if provider_refs[0].get("sha256") != ref_sha:
        raise ValueError("panel_generation_reference_hash_mismatch")
    if document.get("reference_image_count") != 1:
        raise ValueError("panel_generation_reference_count_mismatch")
    # Every request source must be one the provider actually read, with the same
    # bytes. This binds request sources, candidate sources and the paid call
    # together instead of trusting each file independently.
    request_sources = request.get("sources")
    if not isinstance(request_sources, list) or not request_sources:
        raise ValueError("panel_generation_request_sources_required")
    provider_files = {str(Path(item["path"]).resolve()): item.get("sha256")
                      for item in cand_sources
                      if item.get("role") != "reference_image"
                      and isinstance(item.get("path"), str)}
    for source in request_sources:
        if not isinstance(source, str):
            raise ValueError("panel_generation_request_sources_invalid")
        source_path = Path(source)
        resolved = str((source_path if source_path.is_absolute() else root / source_path).resolve())
        if resolved not in provider_files:
            raise ValueError("panel_generation_request_source_unread: %s" % source)
        from .legacy import read_verified_file
        try:
            path = Path(source)
            if path.is_absolute():
                path = path.relative_to(root)
            read_verified_file(root, path.as_posix(), provider_files[resolved])
        except (OSError, ValueError) as exc:
            raise ValueError("panel_generation_request_source_changed: %s" % source) from exc
    # The review must be bound to this exact panel caption. The generated
    # ``caption.md`` transport stores one terminal LF while the manifest and the
    # adjacent Markdown caption carry the same visible text without it. Accept
    # only that single optional trailing-LF variant; every other character,
    # including interior whitespace, must match exactly.
    # The paid archive can be verified before the blind review exists (the render
    # entry does this immediately before dispatching the reviewer). In that case
    # the caption binding has no signed review to compare yet; every paid,
    # provider and source binding above is still required.
    if review is not None:
        from .manuscript_visual_review import caption_sha256
        caption = entry.get("caption")
        if not isinstance(caption, str) or not caption.strip():
            raise ValueError("panel_caption_required")
        signed = review.get("caption_sha256")
        transport = caption[:-1] if caption.endswith("\n") else caption + "\n"
        if signed not in (caption_sha256(caption), caption_sha256(transport)):
            raise ValueError("panel_visual_review_caption_mismatch")


def evaluate_comparison(review, nodes, edges, width, height):
    """Run the observation/comparison checks and return (ok, list[error]).

    ``review`` may carry a ``preview_dimensions`` native summary; observed
    coordinates are recorded in that preview space and converted to the original
    space before the in-canvas/observed-endpoint checks. A ``blocked`` or
    partially-unresolved review yields ok=False with human-readable errors.
    """
    errors = []

    def add(err):
        errors.append(err)

    if review.get("status") == "blocked":
        add("visual_review_blocked")
        return False, errors

    observations = review.get("observations") or {}
    observed_nodes = observations.get("nodes") or []
    observed_edges = observations.get("edges") or []
    node_by_id = {item.get("id"): item for item in observed_nodes
                  if isinstance(item, dict) and item.get("id")}
    edge_by_id = {item.get("id"): item for item in observed_edges
                  if isinstance(item, dict) and item.get("id")}
    comparison = review.get("comparison") or {}
    compared_nodes = comparison.get("nodes") or {}
    if not isinstance(compared_nodes, dict) or compared_nodes.keys() != nodes.keys():
        add("raster_visual_node_coverage")
        return False, errors

    preview = review.get("preview_dimensions")
    preview_size = tuple(preview) if isinstance(preview, list) and len(preview) == 2 else (width, height)

    canonical_dims = {}
    for name, node in nodes.items():
        arrows, bare = _dimension_signature(node.get("label", ""))
        canonical_dims[name] = {"arrows": set(arrows), "any": set(arrows) | set(bare)}

    used_node_obs = set()
    for name in nodes:
        item = compared_nodes[name]
        if not isinstance(item, dict) or item.get("status") != "passed" or not str(item.get("finding", "")).strip():
            add("raster_visual_node_unresolved: %s" % name)
            continue
        obs = node_by_id.get(item.get("observation_id"))
        if obs is None:
            add("raster_visual_node_observation_unbound: %s" % name)
            continue
        observed_text = str(obs.get("label", "") or "")
        o_arrows, o_bare = _dimension_signature(observed_text)
        o_dims = set(o_arrows) | set(o_bare)
        c_any = canonical_dims[name]["any"]
        if c_any and not (set(o_arrows) & canonical_dims[name]["arrows"] or o_dims & c_any):
            add(_dimension_diagnostic(name, c_any, o_dims))
        used_node_obs.add(item["observation_id"])

    compared_edges = comparison.get("edges") or []
    wanted = {(edge["from"], edge["to"]) for edge in edges}
    if not isinstance(compared_edges, list) or len(compared_edges) != len(edges):
        # A coverage gap is its own error; still scan to report direction/endpoint issues.
        if not isinstance(compared_edges, list) or len(compared_edges) != len(edges):
            add("raster_visual_edge_coverage: got %d, want %d" % (len(compared_edges) if isinstance(compared_edges, list) else -1, len(edges)))
    seen = set()
    used_edge_obs = set()
    for edge in (compared_edges if isinstance(compared_edges, list) else []):
        if not isinstance(edge, dict):
            add("raster_visual_edge_invalid")
            continue
        pair = edge.get("from"), edge.get("to")
        if pair not in wanted or pair in seen:
            if pair in seen:
                add("raster_visual_edge_duplicate_%s" % str(pair))
            elif pair not in wanted:
                add("raster_visual_edge_extra: %s" % str(pair))
            continue
        if edge.get("status") != "passed" or not str(edge.get("finding", "")).strip():
            add("raster_visual_edge_unresolved: %s" % str(pair))
            continue
        obs = edge_by_id.get(edge.get("observation_id"))
        if obs is None:
            add("raster_visual_edge_observation_unbound: %s" % str(pair))
            continue
        obs_from = obs.get("from_label") or obs.get("from")
        obs_to = obs.get("to_label") or obs.get("to")
        from_node_obs = node_by_id.get(compared_nodes.get(edge["from"], {}).get("observation_id"))
        to_node_obs = node_by_id.get(compared_nodes.get(edge["to"], {}).get("observation_id"))
        if (obs_from is None or obs_to is None
                or (from_node_obs is not None and obs_from not in (edge["from"], from_node_obs.get("id"), from_node_obs.get("label")))
                or (to_node_obs is not None and obs_to not in (edge["to"], to_node_obs.get("id"), to_node_obs.get("label")))):
            add("raster_visual_edge_direction_mismatch: %s" % str(pair))
        seen.add(pair)
        used_edge_obs.add(edge["observation_id"])
        for field in ("from_point", "to_point"):
            point = edge.get(field)
            # The compared point is in preview space; convert to original space.
            point_orig = convert_point(point, preview_size, (width, height))
            if (not isinstance(point_orig, list) or len(point_orig) != 2
                    or any(type(v) is not int for v in point_orig)
                    or not 0 <= point_orig[0] < width or not 0 <= point_orig[1] < height):
                add("raster_visual_endpoint_outside_image: %s %s" % (str(pair), field))
                continue
            obs_point = obs.get(field)
            obs_point_orig = convert_point(obs_point, preview_size, (width, height))
            if (not isinstance(obs_point_orig, list) or len(obs_point_orig) != 2
                    or any(type(v) is not int for v in obs_point_orig)):
                add("raster_visual_observation_endpoint_missing: %s %s" % (str(pair), field))
                continue
            if abs(point_orig[0] - obs_point_orig[0]) > 12 or abs(point_orig[1] - obs_point_orig[1]) > 12:
                add("raster_visual_endpoint_not_observed: %s %s" % (str(pair), field))

    unaccounted_edges = set(edge_by_id) - used_edge_obs
    if unaccounted_edges:
        add("raster_visual_edge_unaccounted: %s" % sorted(unaccounted_edges))
    unaccounted_nodes = set(node_by_id) - used_node_obs
    if unaccounted_nodes:
        add("raster_visual_node_unaccounted: %s" % sorted(unaccounted_nodes))

    if review.get("caption_status") != "passed":
        add("raster_visual_caption_unresolved")

    uncertain = (observations.get("uncertain") or []) + (comparison.get("unresolved") or [])
    if any(isinstance(i, str) and i.strip() for i in uncertain):
        add("raster_visual_unresolved_issues")

    return (not errors), errors


def convert_point(point, src_size, dst_size):
    """Scale a coordinate from one pixel space to another."""
    if not isinstance(point, list) or len(point) != 2:
        return point
    if not src_size or not dst_size or src_size[0] == 0 or src_size[1] == 0:
        return point
    sx, sy = src_size
    dx, dy = dst_size
    return [round(point[0] * dx / sx), round(point[1] * dy / sy)]
