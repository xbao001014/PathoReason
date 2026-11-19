"""Immutable archive of the exact paid generation request bytes, stored before payment.

The per-output ``request.json`` lives inside the project workspace and can be moved,
overwritten or deleted by the research Agent after the fact. That makes it a weak
provenance record: the CESC closeout found a paid request whose saved bytes could no
longer be recomputed after the Agent moved it.

The provider helper records ``candidate.json.request_sha256 = sha256(request bytes)``.
This module keeps a second, immutable copy of those *exact* request bytes under the
deployment data root, named by that same SHA-256, so a formal draft gate can find the
archive directly from ``candidate.request_sha256`` and re-verify the paid call even
after the project-side copy changed:

* ``<data_root>/generation-requests/<project_id>/requests/<sha256>.json`` is the
  request file bytes copied atomically and exclusively (``xb``); it is never
  rewritten, so the SHA always matches the stored content;
* ``<data_root>/generation-requests/<project_id>/events/<sha256>.jsonl`` is an
  append-only lifecycle log (dispatched / failed / succeeded). Appends never modify
  an earlier line, and a failure record is preserved even when a later retry
  succeeds;
* ``<data_root>/generation-requests/<project_id>/candidates/<sha256>.json`` records
  the provider receipt binding (candidate.json bytes SHA, image SHA, status).

The request file only contains ``config`` with provider/model/api_key_env/size (the
host drops the api_key before writing it), so no credential is archived. Reference
PNGs are recorded by their original-byte SHA in the request's ``reference/receipt``
sub-object and re-verified by the gate.

Re-using the same output number (retry) for an already archived request is refused
so a failed paid call is not silently paid twice; a *different* output/prompt is a
legitimate regeneration and archives under a different SHA.
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

SCHEMA = "pathoreason.generation-request-archive/2"
EVENT_SCHEMA = "pathoreason.generation-request-event/1"
CANDIDATE_SCHEMA = "pathoreason.generation-receipt-binding/1"
SAFE_PROJECT = re.compile(r"prj_[A-Za-z0-9_-]+")


def _now():
    return datetime.now(timezone.utc).isoformat()


def root_for(data_root):
    return Path(data_root) / "generation-requests"


def _project_dir(data_root, project_id):
    if not SAFE_PROJECT.fullmatch(str(project_id)):
        raise ValueError("invalid_project_id")
    return root_for(data_root) / project_id


def archive_request_bytes(data_root, project_id, request_bytes):
    """Atomically copy the exact request bytes under their own SHA-256.

    Exclusive create: an existing file with identical bytes is tolerated (idempotent
    re-check), anything else is a collision. Returns the digest and archive path.
    """
    if not isinstance(request_bytes, (bytes, bytearray)) or not request_bytes:
        raise ValueError("generation_request_bytes_required")
    digest = sha256(request_bytes).hexdigest()
    try:
        json.loads(request_bytes.decode("utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise ValueError("generation_request_not_json") from exc
    directory = _project_dir(data_root, project_id) / "requests"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (digest + ".json")
    if target.exists():
        if target.read_bytes() != bytes(request_bytes):
            raise ValueError("generation_request_archive_collision")
        return {"path": str(target), "request_sha256": digest, "created": False}
    tmp = directory / (".tmp-" + digest + "-" + _now().replace(":", ""))
    with tmp.open("xb") as stream:
        stream.write(bytes(request_bytes))
    try:
        # An exclusive hardlink fails if the target appeared meanwhile; fall back
        # to an exclusive copy check so the bytes can never be silently replaced.
        import os as _os
        _os.link(tmp, target)
        tmp.unlink()
    except FileExistsError:
        tmp.unlink()
        if target.read_bytes() != bytes(request_bytes):
            raise ValueError("generation_request_archive_collision") from None
    return {"path": str(target), "request_sha256": digest, "created": True}


def append_event(data_root, project_id, digest, event, detail=None):
    """Append a lifecycle event; never rewrites prior lines."""
    if not re.fullmatch(r"[a-f0-9]{64}", str(digest)):
        raise ValueError("generation_request_archive_reference_invalid")
    directory = _project_dir(data_root, project_id) / "events"
    directory.mkdir(parents=True, exist_ok=True)
    record = {"schema_version": EVENT_SCHEMA, "event": event, "at": _now(),
              "request_sha256": digest}
    if detail is not None:
        record["detail"] = detail
    with (directory / (digest + ".jsonl")).open("ab") as stream:
        stream.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
    return record


def bind_candidate_receipt(data_root, project_id, digest, candidate_path, candidate):
    """Bind the provider receipt bytes to the archived request. Never silently lost."""
    if not isinstance(candidate, dict):
        raise ValueError("generation_candidate_invalid")
    path = Path(candidate_path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("generation_candidate_missing")
    blob = path.read_bytes()
    if candidate.get("request_sha256") != digest:
        raise ValueError("generation_candidate_request_mismatch")
    if candidate.get("status") not in ("pending_review", "reviewed", "failed", "requested"):
        raise ValueError("generation_candidate_status_invalid")
    binding = {
        "schema_version": CANDIDATE_SCHEMA,
        "project_id": project_id,
        "request_sha256": digest,
        "candidate_path": str(candidate_path),
        "candidate_sha256": sha256(blob).hexdigest(),
        "status": candidate.get("status"),
        "image_sha256": candidate.get("sha256"),
        "reference_image_count": candidate.get("reference_image_count"),
    }
    directory = _project_dir(data_root, project_id) / "candidates"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (digest + ".json")
    payload = json.dumps(binding, ensure_ascii=False, indent=2) + "\n"
    if target.exists():
        existing = json.loads(target.read_text(encoding="utf-8"))
        if existing.get("candidate_sha256") != binding["candidate_sha256"]:
            raise ValueError("generation_candidate_binding_collision")
        bind_candidate_receipt_bytes(data_root, project_id, digest, blob, candidate)
        return existing
    with target.open("xb") as stream:
        stream.write(payload.encode("utf-8"))
    # Keep the exact provider candidate.json bytes too, so the gate recomputes the
    # content hash even if the project copy is moved/overwritten later.
    bind_candidate_receipt_bytes(data_root, project_id, digest, blob, candidate)
    return binding


def load_archive(data_root, project_id, digest):
    """Read archived request bytes and verify the SHA equals the file name."""
    if not re.fullmatch(r"[a-f0-9]{64}", str(digest)):
        raise ValueError("generation_request_archive_reference_invalid")
    target = _project_dir(data_root, project_id) / "requests" / (digest + ".json")
    if target.is_symlink() or not target.is_file():
        raise ValueError("generation_request_archive_missing")
    blob = target.read_bytes()
    if sha256(blob).hexdigest() != digest:
        raise ValueError("generation_request_archive_changed")
    return {"bytes": blob, "request_sha256": digest,
            "request": json.loads(blob.decode("utf-8")), "path": str(target)}


def verify_request_binding(archive, request_path, blueprint_sha256=None, panel=None):
    """Preflight: archived request matches the project request and its bindings.

    The archived bytes must equal the project ``request.json`` bytes when that path
    still exists (the archive survives even if it was moved), bind the same
    blueprint/graph hash and the same panel identity. The reference PNG SHA, when
    present in the request's ``reference/receipt``, is re-verified separately by the
    gate against the actual reference bytes.
    """
    request = archive["request"]
    if request_path is not None and Path(request_path).is_file():
        if Path(request_path).read_bytes() != archive["bytes"]:
            raise ValueError("generation_request_archive_differs_from_project_request")
    if blueprint_sha256 is not None:
        bound = (request.get("blueprint") or {}).get("sha256")
        if bound != blueprint_sha256:
            raise ValueError("generation_archive_blueprint_mismatch")
    request_panel = request.get("panel")
    if panel is not None:
        if not isinstance(request_panel, dict) or request_panel.get("panel") != panel:
            raise ValueError("generation_archive_panel_mismatch")
    return True


CANDIDATE_DOC_DIR = "candidate-documents"
REFERENCE_DIR = "references"


def archive_reference_image(data_root, project_id, image_bytes):
    """Store the host composition-reference PNG bytes under their SHA-256.

    The archive request records the reference receipt (PNG SHA/size). Saving the
    exact reference bytes separately lets a reviewer match the provider receipt's
    reference_image SHA to this archive even after the project-side copy moved.
    """
    if not isinstance(image_bytes, (bytes, bytearray)) or not image_bytes:
        raise ValueError("reference_image_bytes_required")
    digest = sha256(image_bytes).hexdigest()
    directory = _project_dir(data_root, project_id) / REFERENCE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (digest + ".png")
    if target.exists():
        if target.read_bytes() != bytes(image_bytes):
            raise ValueError("reference_image_archive_collision")
        return digest
    with target.open("xb") as stream:
        stream.write(bytes(image_bytes))
    return digest


def load_reference_image(data_root, project_id, digest):
    if not re.fullmatch(r"[a-f0-9]{64}", str(digest)):
        raise ValueError("reference_image_reference_invalid")
    target = _project_dir(data_root, project_id) / REFERENCE_DIR / (digest + ".png")
    if target.is_symlink() or not target.is_file():
        raise ValueError("reference_image_archive_missing")
    blob = target.read_bytes()
    if sha256(blob).hexdigest() != digest:
        raise ValueError("reference_image_archive_changed")
    return blob


def bind_candidate_receipt_bytes(data_root, project_id, digest, candidate_bytes, candidate):
    """Store the exact provider candidate.json bytes under the request digest.

    The provider receipt is small JSON; keeping its exact bytes lets the gate
    recompute ``candidate_sha256`` even if the project-side copy is later moved or
    overwritten. Never overwrites: a differing second copy is a collision.
    """
    if not isinstance(candidate, dict):
        raise ValueError("generation_candidate_invalid")
    directory = _project_dir(data_root, project_id) / CANDIDATE_DOC_DIR
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / (digest + ".json")
    payload = bytes(candidate_bytes)
    if target.exists():
        if target.read_bytes() != payload:
            raise ValueError("generation_candidate_document_collision")
        return target
    with target.open("xb") as stream:
        stream.write(payload)
    return target


def load_candidate_document(data_root, project_id, digest):
    """Return the exact archived provider candidate.json bytes and parsed dict."""
    target = _project_dir(data_root, project_id) / CANDIDATE_DOC_DIR / (digest + ".json")
    if target.is_symlink() or not target.is_file():
        raise ValueError("generation_candidate_document_missing")
    blob = target.read_bytes()
    return blob, json.loads(blob.decode("utf-8"))


def verify_candidate_binding(data_root, project_id, digest):
    """Return the archived candidate binding + parsed candidate document."""
    target = _project_dir(data_root, project_id) / "candidates" / (digest + ".json")
    if not target.is_file():
        raise ValueError("generation_candidate_binding_missing")
    binding = json.loads(target.read_text(encoding="utf-8"))
    if binding.get("request_sha256") != digest:
        raise ValueError("generation_candidate_binding_mismatch")
    binding["document"] = None
    try:
        blob, document = load_candidate_document(data_root, project_id, digest)
    except ValueError:
        return binding
    if sha256(blob).hexdigest() != binding.get("candidate_sha256"):
        raise ValueError("generation_candidate_document_changed")
    binding["document"] = document
    return binding
