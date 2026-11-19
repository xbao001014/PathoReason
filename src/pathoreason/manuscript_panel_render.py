"""Host-orchestrated, resumable rendering of canonical method-figure panels.

The deterministic panel group is prepared by the ``panels`` command. This module
renders original raster candidates and independent signed reviews by reusing the
existing paid entry (:func:`pathoreason.study_io.generate_image`) and host review
entry (:mod:`scripts.manuscript_visual_review`); it does not create a second
provider path or review format.

Job state and its lock live under trusted deployment storage, keyed by project
and frozen panel-group hash, and bind exactly one project-relative manuscript
output. A rerun cannot move the job to another output or change its cumulative
bounds. State is written before a paid dispatch, so an interrupted or concurrent
run cannot silently pay twice. Only an authenticated terminal visual block may
allocate another paid candidate for that panel; ordinary passed panel bytes are
reused unchanged.
"""
from __future__ import annotations

import fcntl
import importlib.util
import io
import json
import os
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

from .legacy import read_verified_file
from .manuscript_figures import _read as _read_figure_ref
from .manuscript_generation import build_generation_request
from .manuscript_panels import (
    canonical_panels, load_contract, method_figure_layout, verify_panel_graph,
)
from .manuscript_raster_review import (
    check_panel_generation_archive, check_raster, image_size,
)
from .manuscript_visual_review import (
    check_request_binding, check_review, review_prompt_sha256,
    verify_attestation,
)
from .settings import settings
from .study_io import generate_image, output_dir, workspace

SCHEMA = "pathoreason.panel-render-job/1"
DEFAULT_PER_PANEL_CAP = 5
MAX_PER_PANEL_CAP = 10
MAX_CUMULATIVE_CALLS = 100


# ---------------------------------------------------------------------------
# Safe paths and deterministic preparation
# ---------------------------------------------------------------------------

def _validate_output(name):
    if not isinstance(name, str):
        raise ValueError("invalid_output_path")
    parts = Path(name).parts
    if (not parts or Path(name).is_absolute()
            or any(part in {".", ".."} for part in name.split("/"))
            or "\\" in name):
        raise ValueError("invalid_output_path")


def _safe_path(base, relative, *, directory=False, missing_ok=False):
    """Resolve a project-relative path without following any symlink."""
    if not isinstance(relative, str) or not relative:
        raise ValueError("invalid_evidence_path")
    parts = relative.split("/")
    if (Path(relative).is_absolute() or any(part in {"", ".", ".."} for part in parts)
            or "\\" in relative):
        raise ValueError("invalid_evidence_path")
    base = Path(base)
    path = base
    for part in parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("panel_path_symlink")
    try:
        path.resolve().relative_to(base.resolve())
    except ValueError:
        raise ValueError("panel_path_outside_project") from None
    if directory:
        if not path.is_dir():
            if missing_ok:
                return None
            raise ValueError("panel_directory_missing")
    elif not path.is_file():
        if missing_ok:
            return None
        raise ValueError("panel_file_missing")
    return path


def _reuse_dir(root, name):
    _validate_output(name)
    path = root
    for part in Path(name).parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("symlink_output_path")
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_file(path, blob, reuse):
    if path.exists():
        if not reuse:
            raise ValueError("panel_preparation_conflict: %s" % path.name)
        if path.read_bytes() != blob:
            raise ValueError("panel_preparation_conflict: %s" % path)
        return
    path.write_bytes(blob)


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"


def prepare_panels(root, reference, output, style=None, focus=None, reuse=False):
    """Write the canonical panel group, one graph/caption/request per panel."""
    contract = load_contract(root, reference)
    destination = _reuse_dir(root, output) if reuse else output_dir(root, output)
    report = canonical_panels(root, reference)
    group = report["group"]
    frozen_sources = [item["path"] for item in report["spec"]["source_refs"]]
    _write_file(destination / "panels.json", _json_bytes(group), reuse)
    panel_mode = method_figure_layout(contract) == "panels"
    panels = []
    style_value = json.loads(style) if isinstance(style, str) and style else style
    focus_value = json.loads(focus) if isinstance(focus, str) and focus else focus
    for spec in group["panels"]:
        folder = destination / ("panel-%d%s" % (spec["panel"], spec["tag"]))
        if folder.exists():
            if not reuse or folder.is_symlink() or not folder.is_dir():
                raise ValueError("panel_preparation_conflict: %s" % folder.name)
        else:
            folder.mkdir()
        graph_path = folder / "graph.json"
        graph_blob = _json_bytes(spec["graph"])
        _write_file(graph_path, graph_blob, reuse)
        graph_rel = (Path(output) / folder.name / "graph.json").as_posix()
        blueprint = {"path": graph_rel, "sha256": sha256(graph_blob).hexdigest()}
        panel = {"panel": spec["panel"], "tag": spec["tag"],
                 "parent_graph_sha256": group["graph_sha256"]}
        sources = [graph_rel, *frozen_sources]
        built = build_generation_request(root, blueprint, style=style_value,
                                         focus=focus_value, sources=sources,
                                         reference=reference)
        built["panel"] = panel
        _write_file(folder / "request.json", _json_bytes(built), reuse)
        caption = "图 1%s. 方法面板 %s。" % (spec["tag"], spec["title"])
        _write_file(folder / "caption.md", (caption + "\n").encode("utf-8"), reuse)
        panels.append({"panel": spec["panel"], "tag": spec["tag"], "title": spec["title"],
                       "graph": graph_rel,
                       "caption": (Path(output) / folder.name / "caption.md").as_posix(),
                       "request": (Path(output) / folder.name / "request.json").as_posix()})
    return {"status": "prepared", "panel_mode": panel_mode,
            "graph_sha256": group["graph_sha256"], "panels": panels}


# ---------------------------------------------------------------------------
# Trusted job state
# ---------------------------------------------------------------------------

def _job_locations(cfg, project_id, graph_sha256):
    directory = Path(cfg["data_root"]) / "panel-renders" / project_id / graph_sha256
    return directory, directory / "job.json", directory / "job.lock"


def _atomic_json(path, value):
    # Runtime cfg and host paths stay in memory; the job only persists stable,
    # non-secret identity/counters needed to resume the same bound output.
    persisted = {key: item for key, item in value.items()
                 if key not in ("data_root", "config")}
    tmp = path.with_name(path.name + ".tmp-" + str(os.getpid()))
    tmp.write_bytes(_json_bytes(persisted))
    os.replace(tmp, path)


def _load_job(job_file):
    job_file = Path(job_file)
    if job_file.is_symlink():
        raise ValueError("render_job_corrupt: symlink")
    if not job_file.exists():
        return None
    try:
        value = json.loads(job_file.read_bytes())
    except (ValueError, OSError, UnicodeError) as exc:
        raise ValueError("render_job_corrupt: unreadable") from exc
    if not isinstance(value, dict) or value.get("schema_version") != SCHEMA:
        raise ValueError("render_job_corrupt: schema")
    for key in ("project_id", "graph_sha256", "output"):
        if not isinstance(value.get(key), str) or not value[key]:
            raise ValueError("render_job_corrupt: %s" % key)
    if not isinstance(value.get("panels"), dict):
        raise ValueError("render_job_corrupt: panels")
    return value


def _file_ref(root, rel, expected=None):
    if not isinstance(rel, str):
        return None
    path = _safe_path(root, rel, missing_ok=True)
    if path is None:
        return None
    blob = path.read_bytes()
    digest = sha256(blob).hexdigest()
    if expected is not None and digest != expected:
        return None
    return {"path": rel, "sha256": digest, "blob": blob}


def _paths_for(output, panel, tag, number):
    panel_rel = "%s/panel-%d%s" % (output, panel, tag)
    base = panel_rel if number == 1 else "%s/attempt-%d" % (panel_rel, number)
    return {
        "panel": panel_rel,
        "generation": base + "/generation",
        "audit": base + "/audit",
        "graph": panel_rel + "/graph.json",
        "caption": panel_rel + "/caption.md",
        "request": panel_rel + "/request.json",
    }


def _candidate(root, generation):
    candidate_rel = generation + "/candidate/candidate.json"
    ref = _file_ref(root, candidate_rel)
    if ref is None:
        return None
    try:
        document = json.loads(ref["blob"])
    except (ValueError, UnicodeError):
        return None
    if not isinstance(document, dict):
        return None
    image_name = document.get("image")
    if not isinstance(image_name, str) or not image_name or "/" in image_name or "\\" in image_name:
        image_name = None
    image = None
    image_rel = None
    for name in ([image_name] if image_name else []) + ["original.png", "original.jpg", "original.jpeg"]:
        image_rel = generation + "/candidate/" + name
        image = _file_ref(root, image_rel)
        if image is not None:
            break
    return {"document": document, "candidate": ref, "image": image, "image_rel": image_rel}


def _attempt(output, panel, tag, number, **extra):
    value = {"attempt": number, **_paths_for(output, panel, tag, number)}
    for key in ("dispatch", "reason", "error", "request_sha256", "caption_sha256",
                "graph_sha256", "generation_sha256", "image_sha256", "review_status"):
        if key in extra:
            value[key] = extra[key]
    return value


def _freeze_attempt_refs(root, attempt, spec, group):
    """Freeze the canonical prepared graph/caption bytes for this attempt.

    Attempts must carry the exact refs used by the paid entry and reviewer; they
    are not re-derived from a later caller or an edited manuscript directory.
    """
    graph_blob = _read_figure_ref(root, {"path": attempt["graph"],
                                        "sha256": attempt.get("graph_sha256")},
                                  "graph") if attempt.get("graph_sha256") else _safe_path(
                                      root, attempt["graph"]).read_bytes()
    graph = json.loads(graph_blob)
    verify_panel_graph(group, graph, spec["panel"])
    attempt["graph_sha256"] = sha256(graph_blob).hexdigest()
    caption_blob = _safe_path(root, attempt["caption"]).read_bytes()
    expected = ("图 1%s. 方法面板 %s。\n" % (spec["tag"], spec["title"])).encode("utf-8")
    if caption_blob != expected:
        raise ValueError("panel_caption_not_canonical")
    attempt["caption_sha256"] = sha256(caption_blob).hexdigest()
    return graph, caption_blob.decode("utf-8")


def _discover_first_attempt(root, output, panel, tag):
    paths = _paths_for(output, panel, tag, 1)
    has_generation = _safe_path(root, paths["generation"], directory=True, missing_ok=True) is not None
    has_audit = _safe_path(root, paths["audit"], directory=True, missing_ok=True) is not None
    if not has_generation and not has_audit:
        return None
    attempt = _attempt(output, panel, tag, 1)
    candidate = _candidate(root, paths["generation"])
    if candidate is not None:
        attempt["dispatch"] = "succeeded"
        attempt["image_sha256"] = candidate["image"]["sha256"] if candidate["image"] else None
    else:
        attempt["dispatch"] = "unknown" if has_generation else "not_dispatched"
    return attempt


def _panel_state(job, spec, root):
    record = job.setdefault("panels", {}).setdefault(spec["tag"], {
        "panel": spec["panel"], "tag": spec["tag"], "title": spec["title"],
        "status": "not_started", "attempts": [], "reason": None})
    if not record.get("attempts"):
        first = _discover_first_attempt(root, job["output"], spec["panel"], spec["tag"])
        if first is not None:
            record["attempts"].append(first)
    return record


def _refresh_attempt(root, attempt):
    candidate = _candidate(root, attempt["generation"])
    if candidate is not None:
        attempt["candidate"] = candidate["candidate"]["path"]
        attempt["candidate_sha256"] = candidate["candidate"]["sha256"]
        attempt["image"] = candidate["image"]["path"] if candidate["image"] else None
        attempt["image_sha256"] = candidate["image"]["sha256"] if candidate["image"] else None
        attempt["request_sha256"] = candidate["document"].get("request_sha256")
    for name, key in (("review-request.json", "review_request"),
                      ("raster-visual-review.json", "review"),
                      ("review-state.json", "review_state"),
                      ("failure-receipt.json", "failure_receipt")):
        ref = _file_ref(root, attempt["audit"] + "/" + name)
        if ref is not None:
            attempt[key] = ref["path"]
            attempt[key + "_sha256"] = ref["sha256"]
    return candidate


def _scope(job):
    return {"data_root": job["data_root"], "project_id": job["project_id"],
            "conversation": job.get("source_conversation"),
            "turn": job.get("source_turn")}


def _entry(attempt, caption):
    return {
        "sha256": attempt.get("image_sha256"),
        "origin": "generated",
        "generation": {"path": attempt.get("candidate"),
                       "sha256": attempt.get("candidate_sha256")},
        "visual_review": {"path": attempt.get("review"),
                          "sha256": attempt.get("review_sha256")},
        "review_request": {"path": attempt.get("review_request"),
                           "sha256": attempt.get("review_request_sha256")},
        "diagram": {"path": attempt.get("graph"),
                    "sha256": attempt.get("graph_sha256")},
        "caption": caption,
    }


def _review_state(root, job, group, spec, attempt, caption):
    """Return ``(status, reason)`` for one attempt without mutating job state."""
    candidate = _refresh_attempt(root, attempt)
    if candidate is None:
        dispatch = attempt.get("dispatch")
        if dispatch in ("dispatching", "dispatched", "unknown", "failed"):
            return "unknown", "paid_dispatch_unreconciled"
        return "not_started", "not_dispatched"
    document = candidate["document"]
    status = document.get("status")
    image = candidate["image"]
    if status in ("pending_review", "reviewed"):
        if image is None:
            return "corrupt", "original_image_missing"
        try:
            parsed, _caption_text = _freeze_attempt_refs(root, attempt, spec, group)
        except (ValueError, OSError, UnicodeError) as exc:
            return "corrupt", "canonical_graph_invalid: %s" % exc
        attempt["image_sha256"] = image["sha256"]
        entry = _entry(attempt, caption)
        scope = _scope(job)
        if attempt.get("review"):
            try:
                check_panel_generation_archive(
                    root, entry, image["blob"], parsed, document, scope,
                    json.loads((root / attempt["review"]).read_bytes()))
            except (ValueError, OSError, UnicodeError) as exc:
                return "corrupt", "paid_archive_invalid: %s" % exc
            try:
                check_raster(root, entry, image["blob"], parsed,
                             _read_figure_ref, scope)
                return "passed", None
            except (ValueError, OSError, UnicodeError):
                pass
            try:
                review = json.loads((root / attempt["review"]).read_bytes())
                request = json.loads((root / attempt["review_request"]).read_bytes())
                prompt_sha = review_prompt_sha256(document)
                width, height = image_size(image["blob"])
                check_review(review, image["sha256"], attempt["graph_sha256"],
                             prompt_sha, (width, height))
                check_request_binding(request, review, scope)
                verify_attestation(review, data_root=job["data_root"])
                from .manuscript_visual_review import caption_sha256
                signed = review.get("caption_sha256")
                transport = caption[:-1] if caption.endswith("\n") else caption + "\n"
                if signed not in (caption_sha256(caption), caption_sha256(transport)):
                    return "corrupt", "review_caption_mismatch"
                if review.get("status") == "blocked":
                    return "blocked", "verified_visual_block"
                return "corrupt", "finished_review_invalid"
            except (ValueError, OSError, UnicodeError, KeyError) as exc:
                return "corrupt", "review_invalid: %s" % exc
        return "pending_review", "review_not_completed"
    # Provider failure or ambiguity is preserved and never auto-repaid.
    return "unknown", "paid_dispatch_unreconciled"


# ---------------------------------------------------------------------------
# Host visual review entry
# ---------------------------------------------------------------------------

def _default_review(root, project_id, figure, blueprint, candidate, caption, output,
                    source_conversation, source_turn):
    path = Path(__file__).resolve().parents[2] / "scripts" / "manuscript_visual_review.py"
    spec = importlib.util.spec_from_file_location("pathoreason_visual_review_entry", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    args = SimpleNamespace(project=project_id, figure=figure, blueprint=blueprint,
                           candidate=candidate, caption=caption, output=output,
                           source_conversation=source_conversation,
                           source_turn=source_turn)
    buffer = io.StringIO()
    try:
        with redirect_stdout(buffer):
            import asyncio
            asyncio.run(module._main(args))
    except SystemExit:
        review_path = root / output / "raster-visual-review.json"
        if review_path.is_file():
            try:
                review = json.loads(review_path.read_bytes())
                if review.get("status") in ("passed", "blocked"):
                    return {"status": review["status"]}
            except (ValueError, OSError):
                pass
        failure = root / output / "failure-receipt.json"
        detail = "review_transport_failed"
        if failure.is_file():
            try:
                detail = json.loads(failure.read_bytes()).get("error") or detail
            except (ValueError, OSError):
                pass
        return {"status": "failed", "error": detail}
    review_path = root / output / "raster-visual-review.json"
    if review_path.is_file():
        try:
            return {"status": json.loads(review_path.read_bytes()).get("status")}
        except (ValueError, OSError):
            pass
    return {"status": "failed", "error": "review_not_written"}


def _review_panel(job, root, group, spec, panel_state):
    attempt = panel_state["attempts"][-1]
    candidate = _refresh_attempt(root, attempt)
    if candidate is None or candidate["image"] is None:
        return {"status": "failed", "error": "candidate_missing"}
    caption = None
    try:
        graph, caption = _freeze_attempt_refs(root, attempt, spec, group)
        check_panel_generation_archive(
            root, _entry(attempt, caption), candidate["image"]["blob"], graph,
            candidate["document"], _scope(job), None)
    except (ValueError, OSError, UnicodeError) as exc:
        # Never send an unbound paid candidate to the reviewer.
        return {"status": "blocked", "error": "paid_archive_invalid: %s" % exc}
    result = _default_review(
        root, job["project_id"], attempt["image"], attempt["graph"],
        attempt["candidate"], attempt["caption"], attempt["audit"],
        job.get("source_conversation"), job.get("source_turn"))
    _refresh_attempt(root, attempt)
    attempt["review_status"] = result.get("status")
    if result.get("status") in ("passed", "blocked"):
        attempt["reason"] = None if result["status"] == "passed" else "verified_visual_block"
        return result
    attempt["reason"] = result.get("error") or "review_transport_failed"
    return {"status": "failed", "error": attempt["reason"]}


# ---------------------------------------------------------------------------
# Bounds, dispatch and reporting
# ---------------------------------------------------------------------------

def _dispatch_exhaustion(job, panel_state, acknowledge):
    if not acknowledge:
        return "paid_image_approval_required"
    if int(job.get("image_calls", 0)) >= int(job.get("max_image_calls", 0)):
        return "cumulative_image_call_limit"
    if len(panel_state.get("attempts", [])) >= int(job.get("per_panel_cap", DEFAULT_PER_PANEL_CAP)):
        return "panel_attempt_limit"
    return None


def _render_one(job, job_file, root, group, spec, panel_state, acknowledge, cfg):
    while True:
        caption_path = _safe_path(root, "%s/panel-%d%s/caption.md" % (
            job["output"], spec["panel"], spec["tag"]))
        caption = caption_path.read_text(encoding="utf-8")
        attempts = panel_state.setdefault("attempts", [])
        status, reason = (("not_started", "not_dispatched") if not attempts
                          else _review_state(root, job, group, spec, attempts[-1], caption))
        if status == "passed":
            panel_state.update(status="passed", reason=None)
            return
        if status == "pending_review":
            host = _review_panel(job, root, group, spec, panel_state)
            _atomic_json(job_file, job)
            if host.get("status") == "failed":
                panel_state.update(status="recoverable",
                                   reason=host.get("error") or "review_transport_failed")
                return
            if host.get("status") == "blocked" and host.get("error"):
                panel_state.update(status="blocked", reason=host["error"])
                return
            continue
        if status in ("unknown", "corrupt", "failed"):
            # Unknown/corrupt/failed paid dispatches stay blocked and reconcilable.
            panel_state.update(status="blocked", reason=reason)
            return
        if status == "blocked" and reason != "verified_visual_block":
            panel_state.update(status="blocked", reason=reason)
            return
        if status not in ("blocked", "not_started"):
            panel_state.update(status="blocked", reason=reason)
            return
        exhausted = _dispatch_exhaustion(job, panel_state, acknowledge)
        if exhausted:
            panel_state.update(status="blocked", reason=exhausted)
            return
        number = max((item["attempt"] for item in attempts), default=0) + 1
        attempt = _attempt(job["output"], spec["panel"], spec["tag"], number,
                           dispatch="dispatching")
        try:
            _freeze_attempt_refs(root, attempt, spec, group)
        except (ValueError, OSError, UnicodeError) as exc:
            panel_state.update(status="blocked", reason="canonical_preparation_invalid: %s" % exc)
            return
        attempts.append(attempt)
        job["image_calls"] = int(job.get("image_calls", 0)) + 1
        _atomic_json(job_file, job)
        try:
            generate_image(job["project_id"], attempt["request"],
                           attempt["generation"], cfg)
        except Exception as exc:  # noqa: BLE001 - preserve every failed dispatch
            refreshed = _refresh_attempt(root, attempt)
            document = refreshed["document"] if refreshed is not None else {}
            attempt["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:300])
            if refreshed is not None and document.get("status") in ("pending_review", "reviewed"):
                attempt["dispatch"] = "succeeded"
            elif refreshed is not None and document.get("status") == "failed":
                attempt["dispatch"] = "failed"
                attempt["reason"] = "provider_failed"
            else:
                attempt["dispatch"] = "unknown"
                attempt["reason"] = "dispatch_unknown"
            _atomic_json(job_file, job)
            if attempt["dispatch"] != "succeeded":
                panel_state.update(status="blocked", reason=attempt["reason"])
                return
        else:
            _refresh_attempt(root, attempt)
            attempt["dispatch"] = "succeeded"
            _atomic_json(job_file, job)


def _manifest_sources(root, attempt):
    candidate = _candidate(root, attempt["generation"])
    if candidate is None:
        return []
    sources = candidate["document"].get("sources")
    if not isinstance(sources, list):
        return []
    result = []
    for item in sources:
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        relative = None
        if isinstance(path, str):
            try:
                relative = Path(path).relative_to(root).as_posix() if Path(path).is_absolute() else path
            except ValueError:
                relative = None
        result.append({"path": relative, "sha256": item.get("sha256"),
                       "role": item.get("role")})
    return result


def _report(job, root, group, panel_states):
    panels = []
    for spec in group["panels"]:
        state = panel_states[spec["tag"]]
        attempts = state.get("attempts", [])
        last = attempts[-1] if attempts else None
        panels.append({
            "panel": spec["panel"], "tag": spec["tag"], "title": spec["title"],
            "status": state.get("status"), "reason": state.get("reason"),
            "attempts": len(attempts), "attempt": last.get("attempt") if last else None,
            "graph": last.get("graph") if last else None,
            "graph_sha256": last.get("graph_sha256") if last else None,
            "caption": last.get("caption") if last else None,
            "caption_sha256": last.get("caption_sha256") if last else None,
            "request": last.get("request") if last else None,
            "image": last.get("image") if last else None,
            "image_sha256": last.get("image_sha256") if last else None,
            "candidate": last.get("candidate") if last else None,
            "candidate_sha256": last.get("candidate_sha256") if last else None,
            "generation": last.get("candidate") if last else None,
            "generation_sha256": last.get("candidate_sha256") if last else None,
            "review": last.get("review") if last else None,
            "review_sha256": last.get("review_sha256") if last else None,
            "review_request": last.get("review_request") if last else None,
            "review_request_sha256": last.get("review_request_sha256") if last else None,
            "review_status": last.get("review_status") if last else None,
            "sources": _manifest_sources(root, last) if last else [],
        })
    overall = "passed" if panels and all(item["status"] == "passed" for item in panels) else "blocked"
    return {"status": overall, "schema_version": SCHEMA,
            "project_id": job.get("project_id"), "output": job.get("output"),
            "graph_sha256": group.get("graph_sha256"),
            "max_image_calls": job.get("max_image_calls"),
            "per_panel_cap": job.get("per_panel_cap"),
            "image_calls": job.get("image_calls", 0), "panels": panels}


def _status_for_job(cfg, job, root, group):
    if job.get("graph_sha256") != group.get("graph_sha256"):
        raise ValueError("render_job_canonical_drift")
    panel_states = {}
    for spec in group["panels"]:
        record = (job.get("panels") or {}).get(spec["tag"], {
            "panel": spec["panel"], "tag": spec["tag"], "title": spec["title"],
            "status": "not_started", "attempts": [], "reason": None})
        caption_path = root / ("%s/panel-%d%s/caption.md" % (
            job["output"], spec["panel"], spec["tag"]))
        if not caption_path.is_file():
            record.update(status="blocked", reason="caption_missing")
        else:
            caption = caption_path.read_text(encoding="utf-8")
            if record.get("attempts"):
                status, reason = _review_state(root, job, group, spec,
                                               record["attempts"][-1], caption)
                mapped = {"passed": "passed", "blocked": "blocked",
                          "pending_review": "pending_review"}.get(status, "blocked")
                record.update(status=mapped, reason=reason)
        panel_states[spec["tag"]] = record
    return _report(job, root, group, panel_states)


def panel_render_status(project_id, output, cfg=None):
    """Read-only status for a render job; never creates or mutates state."""
    _validate_output(output)
    cfg = cfg or settings()
    from .service import Service
    from .manuscript_semantics import contract_ref
    service = Service()
    root = workspace(project_id, cfg, service.store)
    reference = contract_ref(service, project_id)
    if not reference:
        raise ValueError("semantic_contract_not_enrolled")
    group = canonical_panels(root, reference)["group"]
    _directory, job_file, _lock = _job_locations(cfg, project_id, group["graph_sha256"])
    job = _load_job(job_file)
    if job is None:
        return {"status": "missing", "schema_version": SCHEMA,
                "project_id": project_id, "output": output,
                "graph_sha256": group.get("graph_sha256"),
                "max_image_calls": None, "per_panel_cap": None, "image_calls": 0,
                "reason": "render_job_not_started",
                "panels": [{"panel": spec["panel"], "tag": spec["tag"],
                            "title": spec["title"], "status": "not_started",
                            "attempts": 0, "reason": "render_job_not_started"}
                           for spec in group["panels"]]}
    if job["project_id"] != project_id:
        raise ValueError("render_job_identity_mismatch")
    if job["output"] != output:
        raise ValueError("render_job_output_mismatch")
    job["data_root"] = cfg["data_root"]
    return _status_for_job(cfg, job, root, group)


def render_panels(project_id, output, max_image_calls=None, per_panel_cap=None,
                  approve_paid_image_calls=False, source_conversation=None,
                  source_turn=None, style=None, focus=None, status_only=False,
                  cfg=None):
    """Render or resume a canonical panel group. ``status_only`` is a pure read."""
    _validate_output(output)
    cfg = cfg or settings()
    from .service import Service
    from .manuscript_semantics import contract_ref
    service = Service()
    root = workspace(project_id, cfg, service.store)
    reference = contract_ref(service, project_id)
    if not reference:
        raise ValueError("semantic_contract_not_enrolled")
    if method_figure_layout(load_contract(root, reference)) != "panels":
        raise ValueError("panel_layout_required")
    if status_only:
        return panel_render_status(project_id, output, cfg)
    if max_image_calls is not None and not 0 <= int(max_image_calls) <= MAX_CUMULATIVE_CALLS:
        raise ValueError("max_image_calls_out_of_range")
    if per_panel_cap is not None and not 1 <= int(per_panel_cap) <= MAX_PER_PANEL_CAP:
        raise ValueError("per_panel_cap_out_of_range")
    # Derive the canonical group without writing, so the trusted job path and the
    # frozen bounds can be checked BEFORE any manuscript file is prepared.
    group = canonical_panels(root, reference)["group"]
    directory, job_file, lock_file = _job_locations(cfg, project_id, group["graph_sha256"])
    directory.mkdir(parents=True, exist_ok=True)
    lock_file.touch(exist_ok=True)
    with lock_file.open("rb") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"status": "blocked", "schema_version": SCHEMA,
                    "project_id": project_id, "output": output,
                    "graph_sha256": group.get("graph_sha256"),
                    "reason": "render_job_locked", "panels": []}
        job = _load_job(job_file)
        if job is None:
            if max_image_calls is None:
                raise ValueError("max_image_calls_required")
            effective_max = int(max_image_calls)
            effective_cap = int(per_panel_cap or DEFAULT_PER_PANEL_CAP)
        else:
            if job["project_id"] != project_id:
                raise ValueError("render_job_identity_mismatch")
            if job["output"] != output:
                raise ValueError("render_job_output_mismatch")
            if (max_image_calls is not None
                    and int(max_image_calls) != int(job.get("max_image_calls", -1))):
                raise ValueError("render_job_bounds_frozen")
            if (per_panel_cap is not None
                    and int(per_panel_cap) != int(job.get("per_panel_cap", -1))):
                raise ValueError("render_job_bounds_frozen")
            effective_max = int(job["max_image_calls"])
            effective_cap = int(job["per_panel_cap"])
            # First-dispatch identity is fixed; a CLI resume is a new calling turn
            # but must reconcile/resume the original review state.
            if job.get("source_conversation") is None and source_conversation is not None:
                job["source_conversation"] = source_conversation
            if job.get("source_turn") is None and source_turn is not None:
                job["source_turn"] = source_turn
        if effective_max < 0 or effective_max > MAX_CUMULATIVE_CALLS:
            raise ValueError("max_image_calls_out_of_range")
        if not 1 <= effective_cap <= MAX_PER_PANEL_CAP:
            raise ValueError("per_panel_cap_out_of_range")
        # Only now prepare the bound manuscript output: an invalid path, reused
        # job output or changed bound leaves the project untouched.
        prepared = prepare_panels(root, reference, output, style=style, focus=focus, reuse=True)
        if job is None:
            job = {"schema_version": SCHEMA, "project_id": project_id,
                   "output": output, "graph_sha256": group["graph_sha256"],
                   "max_image_calls": effective_max, "per_panel_cap": effective_cap,
                   "image_calls": 0, "panels": {},
                   "source_conversation": source_conversation,
                   "source_turn": source_turn}
        # Current trusted runtime facts are in-memory only; never persist cfg or
        # provider/credential values in the job file.
        job["data_root"] = cfg["data_root"]
        job["image_calls"] = max(int(job.get("image_calls", 0)),
                                 sum(len((job.get("panels") or {}).get(spec["tag"], {}).get("attempts", []))
                                     for spec in group["panels"]))
        panel_states = {spec["tag"]: _panel_state(job, spec, root) for spec in group["panels"]}
        _atomic_json(job_file, job)
        for spec in group["panels"]:
            _render_one(job, job_file, root, group, spec, panel_states[spec["tag"]],
                        approve_paid_image_calls, cfg)
            _atomic_json(job_file, job)
        report = _report(job, root, group, panel_states)
        report["prepared"] = prepared["panels"]
        return report
