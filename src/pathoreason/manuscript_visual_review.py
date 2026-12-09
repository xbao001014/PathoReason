"""Host-orchestrated independent visual review of generated method figures.

The drafting session must not author its own "passed" visual review JSON. The
host creates a fresh, read-only review session that first blind-reads the
original raster (observations only, no blueprint), then maps those observations
to the graph contract in a separate stage. The receipt is signed over its whole
canonical evaluation payload with a persistent private host key, so tampering
with status, observations, findings, endpoints or captions invalidates it.
"""
from __future__ import annotations

import base64
from hashlib import sha256
import hmac
import json
import os
import re

from .manuscript_diagram import graph_parts

REVIEW_SCHEMA = "pathoreason.raster-method-review/3"
REQUEST_SCHEMA = "pathoreason.visual-review-request/1"
STATE_SCHEMA = "pathoreason.visual-review-state/1"
FAILURE_SCHEMA = "pathoreason.visual-review-failure/1"
HOST = "pathoreason-manuscript-visual-review"
PROTOCOL_VERSION = "raster-blind-read/2"
KEY_ENV = "PATHOREASON_VISUAL_REVIEW_KEY"


def host_key(data_root=None):
    """Persistent private host key; never the project, logs or repository."""
    value = os.environ.get(KEY_ENV)
    if value:
        return value.encode()
    if data_root:
        password_file = os.path.join(str(data_root), "runtime", "control", "opencode-password")
        if os.path.isfile(password_file):
            with open(password_file, "rb") as stream:
                return stream.read().strip()
    raise ValueError("visual_review_host_key_unavailable")


def canonical_review(review):
    """Deterministic, complete evaluation payload, excluding the signature."""
    payload = {k: v for k, v in review.items() if k != "host_attestation"}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def attest(review, key=None):
    """HMAC over the entire canonical evaluation payload (observations included)."""
    key = key or host_key()
    return hmac.new(key, canonical_review(review).encode("utf-8"), sha256).hexdigest()


def canonical_state(state):
    payload = {k: v for k, v in state.items() if k != "state_attestation"}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def state_attestation(state, key=None):
    """HMAC over the whole review-state payload (phase/native ids/observations)."""
    key = key or host_key()
    return hmac.new(key, canonical_state(state).encode("utf-8"), sha256).hexdigest()


def verify_state(state, data_root=None):
    """Reject an unsigned or tampered review-state file."""
    expected = state_attestation(state, host_key(data_root))
    if not isinstance(state.get("state_attestation"), str) or not hmac.compare_digest(
            expected, state["state_attestation"]):
        raise ValueError("visual_review_state_attestation_invalid")


def verify_attestation(review, key=None, data_root=None):
    key = key or host_key(data_root)
    expected = attest(review, key)
    if not isinstance(review.get("host_attestation"), str) or not hmac.compare_digest(
            expected, review["host_attestation"]):
        raise ValueError("visual_review_attestation_invalid")


def vision_models(config):
    """Model IDs whose native config declares image input modality."""
    from .provider_config import native_config
    result = []
    for provider_id, provider in native_config(config).get("provider", {}).items():
        for name, item in provider.get("models", {}).items():
            if name.startswith("pathoreason-output-"):
                continue
            cap = item.get("capabilities") or {}
            modalities = item.get("modalities") or {}
            if "image" in cap.get("input", []) or "image" in modalities.get("input", []):
                result.append(name)
    return result


def default_vision_model(config):
    models = vision_models(config)
    preferred = config.get('provider', {}).get('model')
    if preferred in models:
        return preferred
    for candidate in ("deepseek-flash", "deepseek-v4.1-flash"):
        if candidate in models:
            return candidate
    return models[0] if models else None


def project_vision_settings(config, project_id, source_turn=None):
    """Honor the originating project's route without changing any selection.

    A source turn binds the already-selected provider/model. Without one, use the
    current project selection. Never silently fall back to a different account.
    """
    if not (config.get('project_routing_enabled') and config.get('provider_profiles_enabled')):
        return config
    import sqlite3
    from pathlib import Path
    from .provider_config import scoped_settings
    database=Path(config['data_root'])/'state/pathoreason.sqlite3'
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        if source_turn:
            row=db.execute('SELECT project_id,document FROM turns WHERE id=?',(source_turn,)).fetchone()
            if not row or row[0]!=project_id:
                raise ValueError('visual_review_source_project_mismatch')
            selected=json.loads(row[1])['model']
            provider,model=selected['provider'],selected['model']
        else:
            row=db.execute('SELECT document FROM project_model_selections WHERE project_id=?',(project_id,)).fetchone()
            selected=json.loads(row[0]) if row else {}
            provider=selected.get('provider_id',config['provider']['id'])
            model=selected.get('model',config['provider']['model'])
    scoped=scoped_settings(config,provider)
    return {**scoped,'provider':{**scoped['provider'],'model':model}}


def build_request_binding(nonce, review_session_id, image_sha256, graph_sha256,
                          prompt_sha256, model, vision_capability, context_version,
                          drafting_conversation=None, drafting_turn=None):
    return {
        "schema_version": REQUEST_SCHEMA,
        "host": HOST,
        "protocol": PROTOCOL_VERSION,
        "nonce": nonce,
        "review_session_id": review_session_id,
        "bound": {
            "image_sha256": image_sha256,
            "graph_sha256": graph_sha256,
            "prompt_sha256": prompt_sha256,
        },
        "model": model,
        "vision_capability": vision_capability,
        "context_version": context_version,
        "drafting_conversation": drafting_conversation,
        "drafting_turn": drafting_turn,
    }


def check_request_binding(request, receipt, drafting_identity=None):
    if not isinstance(request, dict) or request.get("schema_version") != REQUEST_SCHEMA:
        raise ValueError("visual_review_request_invalid")
    if request.get("host") != HOST or request.get("protocol") != PROTOCOL_VERSION:
        raise ValueError("visual_review_request_not_host_issued")
    nonce = request.get("nonce")
    session = request.get("review_session_id")
    if not isinstance(nonce, str) or not nonce or not isinstance(session, str) or not session:
        raise ValueError("visual_review_request_identity_missing")
    if request.get("vision_capability") != "multimodal":
        raise ValueError("visual_review_text_only_model")
    if request.get('provider_id') is not None and request['provider_id']!=receipt.get('provider_id'):
        raise ValueError('visual_review_receipt_provider_mismatch')
    if (receipt.get("nonce") != nonce or receipt.get("review_session_id") != session):
        raise ValueError("visual_review_receipt_request_mismatch")
    bound = request.get("bound")
    if not isinstance(bound, dict):
        raise ValueError("visual_review_request_binding_missing")
    for field in ("image_sha256", "graph_sha256", "prompt_sha256"):
        if bound.get(field) != receipt.get(field):
            raise ValueError("visual_review_receipt_binding_mismatch")
    if drafting_identity and isinstance(drafting_identity, dict):
        if drafting_identity.get("conversation") and session == drafting_identity["conversation"]:
            raise ValueError("visual_review_not_independent: same conversation")
        if drafting_identity.get("turn") and session == drafting_identity["turn"]:
            raise ValueError("visual_review_not_independent: same turn")
    return True


def check_review(review, image_sha256, graph_sha256, prompt_sha256, dimensions):
    """Validate metadata, version and binding of a receipt before it is accepted.

    ``status`` may be ``passed`` or ``blocked``; both are valid signed receipts.
    Only a ``passed`` receipt is a positive figure assessment.
    """
    if not isinstance(review, dict) or review.get("schema_version") != REVIEW_SCHEMA:
        raise ValueError("raster_visual_review_required")
    if review.get("status") not in ("passed", "blocked"):
        raise ValueError("raster_visual_review_required")
    if (review.get("review_method") not in ("multimodal", "human")
            or not str(review.get("reviewer", "")).strip()):
        raise ValueError("raster_visual_review_required")
    if review.get("vision_capability") != "multimodal":
        raise ValueError("raster_visual_review_text_only")
    if (review.get("image_sha256") != image_sha256
            or review.get("graph_sha256") != graph_sha256
            or review.get("prompt_sha256") != prompt_sha256
            or review.get("image_dimensions") != list(dimensions)):
        raise ValueError("raster_visual_review_version_mismatch")
    if review.get("protocol") != PROTOCOL_VERSION:
        raise ValueError("raster_visual_review_protocol_mismatch")
    if not isinstance(review.get("nonce"), str) or not review.get("nonce"):
        raise ValueError("raster_visual_review_nonce_missing")
    if not isinstance(review.get("review_session_id"), str) or not review.get("review_session_id"):
        raise ValueError("raster_visual_review_session_missing")
    if not isinstance(review.get("observations"), dict) or not review["observations"].get("nodes"):
        raise ValueError("raster_visual_review_observations_missing")
    return True


def review_prompt_sha256(generation):
    prompt = generation.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("raster_generation_prompt_missing")
    return sha256(prompt.encode("utf-8")).hexdigest()


def blind_read_instruction(image_sha256):
    return (
        "You are an isolated visual reviewer. Do not invoke any tool, skill, or web lookup. "
        "The original raster image is attached as a file part; look at it directly and do not "
        "read any blueprint, draft or prior report. Reply with a single JSON object and nothing "
        "else (no prose, no code fence, and do not repeat or split it into several objects) "
        "containing an 'observations' field: 'nodes' (a list of "
        "{id, label, center:[x,y]} for every node label you can actually read), 'edges' (a list "
        "of {id, from_label, to_label, from_point:[x,y], to_point:[x,y]} for every directed arrow "
        "you can observe between named nodes), 'uncertain' (unreadable scientific text, labels, "
        "numbers, ambiguous arrows or other issues affecting interpretation), and optional "
        "'advisories' (cosmetic observations that do not affect scientific readability or meaning). "
        "Record approximate pixel coordinates. Exact decorative region bounding boxes are not "
        "required; approximate bounds alone belong in advisories, not uncertain. Scientific labels, "
        "training/inference distinctions and numeric annotations must never be dismissed as cosmetic. "
        "Never mark something as seen "
        "if you cannot read it; put it in 'uncertain'. Do not use any blueprint node ids here. "
        "Counting an edge: report a directed edge only when you can follow one continuous drawn "
        "arrow shaft all the way to its arrowhead on the target node; record from_point on the "
        "source and to_point at that arrowhead. Two nodes that merely sit next to each other on "
        "the same row are NOT connected and must not be reported as an edge. A purely approximate "
        "bend position or inexact/slightly uncertain coordinates are NOT a reason to doubt an edge "
        "whose shaft and arrowhead you can actually see; do not put such a visible edge in "
        "'uncertain' over coordinates alone. Any real question about direction, which node the "
        "arrowhead ends on, or the label the edge belongs to still means the edge is uncertain."
    )


def caption_sha256(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("figure_caption_required")
    return sha256(text.encode("utf-8")).hexdigest()


def comparison_instruction(graph, caption=None):
    instruction = (
        "Map your earlier observations to the graph contract. Reply with exactly one JSON object "
        "and nothing else (no prose, no code fence, do not repeat or split it into several "
        "objects). Produce a JSON object with a "
        "'comparison' field and a 'caption_status' field. 'comparison' contains: 'nodes' keyed by "
        "blueprint node id, each {status: 'passed'|'blocked', observation_id, finding}; 'edges' as "
        "a list of {from, to, status, observation_id, finding, from_point, to_point}; 'unresolved' "
        "as a list; optional 'advisories' retains cosmetic observations. Every 'passed' entry MUST "
        "reference an observation_id you actually recorded. Mark 'blocked' for missing or unreadable "
        "scientific content and genuinely ambiguous connections. Approximate decorative geometry "
        "alone is advisory; do not demand exact bounding boxes not required by the graph. Preserve "
        "all actual unreadable labels, numbers and unresolved scientific uncertainties as blockers. "
        "'caption_status' is 'passed' only if, after reading the actual image, the figure labels "
        "are consistent with the caption below; otherwise 'blocked'."
    )
    if caption is not None:
        instruction += "\nCaption to verify against:\n" + caption
    if ((graph.get("semantics") or {}).get("panel_geometry") == "lanes-v2"):
        instruction += (
            "\nLane layout: this panel places each node on its own lane/cell; an arrow only "
            "exists where a drawn shaft reaches an arrowhead, never because two nodes share or "
            "sit near a row. If the figure printed any global dimensions or extra notes outside "
            "the node boxes, do not treat that printed text or any line near it as a new node, a "
            "new label, or a new connection; verify only each node's own concrete label and the "
            "listed structure."
        )
    instruction += "\nGraph contract:\n" + json.dumps(graph, ensure_ascii=False)
    return instruction


def unpack_comparison(payload):
    """Unwrap the model's compare output into (comparison, caption_status).

    The model returns ``{"comparison": {...}, "caption_status": ...}``; the entry
    must not nest ``comparison`` a second level deep or the gate cannot find the
    per-node/edge mapping.
    """
    if isinstance(payload, dict) and isinstance(payload.get("comparison"), dict):
        comparison = payload["comparison"]
        caption_status = payload.get("caption_status")
        extra = {k: v for k, v in payload.items() if k not in ("comparison", "caption_status")}
        for key, value in extra.items():
            comparison.setdefault(key, value)
        return comparison, caption_status
    if isinstance(payload, dict) and "nodes" in payload:
        return payload, payload.get("caption_status")
    raise ValueError("visual_review_output_not_comparison")


def data_url_info(url):
    """Parse a data URL file part into (sha256, dimensions) without storing base64."""
    if not isinstance(url, str) or not url.startswith("data:"):
        return None, None
    header, _, b64 = url.partition(",")
    if not b64:
        return None, None
    try:
        data = base64.b64decode(b64, validate=True)
    except Exception:
        return None, None
    import struct
    digest = sha256(data).hexdigest()
    dimensions = None
    if data.startswith(b"\x89PNG\r\n\x1a\n") and len(data) >= 24 and data[12:16] == b"IHDR":
        width, height = struct.unpack(">II", data[16:24])
        dimensions = [width, height]
    elif data.startswith(b"\xff\xd8"):
        i = 2
        while i + 4 <= len(data):
            if data[i] != 255:
                break
            marker = data[i + 1]
            if marker in (0xd9, 0xda):
                break
            if marker in (0xd8, 0x01) or 0xd0 <= marker <= 0xd7:
                i += 2
                continue
            size = int.from_bytes(data[i + 2:i + 4], "big")
            if size < 2 or i + 2 + size > len(data):
                break
            if marker in (0xc0, 0xc1, 0xc2) and size >= 8:
                height, width = struct.unpack(">HH", data[i + 5:i + 9])
                dimensions = [width, height]
                break
            i += size + 2
    return digest, dimensions


def native_attachment_summary(part):
    """Return a compact summary of a native-preprocessed attachment: ids, mime,
    preview hash and dimensions, never the base64 payload."""
    digest, dimensions = data_url_info(part.get("url"))
    return {
        "part_id": part.get("id"),
        "mime": part.get("mime"),
        "filename": part.get("filename"),
        "preview_sha256": digest,
        "preview_dimensions": dimensions,
    }


def convert_point(point, src_size, dst_size):
    """Scale a coordinate from one pixel space (src) to another (dst)."""
    if not isinstance(point, list) or len(point) != 2:
        return point
    if not src_size or not dst_size or src_size[0] == 0 or src_size[1] == 0:
        return point
    sx, sy = src_size
    dx, dy = dst_size
    return [round(point[0] * dx / sx), round(point[1] * dy / sy)]


def resolve_preview_size(attachments, original_dimensions):
    """Select the native preview dimensions if present, else the original size."""
    for summary in attachments:
        dims = summary.get("preview_dimensions")
        if dims and dims != list(original_dimensions):
            return tuple(dims)
    return tuple(original_dimensions)
