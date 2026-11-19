"""Check the exact Markdown, figure files, captions and evidence in a review packet."""
from hashlib import sha256
import json
import posixpath
import re
from urllib.parse import unquote, urlsplit

from .legacy import read_verified_file
from .manuscript_diagram import verify_diagram

SCHEMA = "pathoreason.figure-manifest/2"
SHA = re.compile(r"[a-f0-9]{64}\Z")
NUMBER = re.compile(r"(?:Figure|Fig\.?|图)\s*(S?[1-9][0-9]*)[.：:．。]\s*", re.IGNORECASE)
IMAGE = re.compile(r'^\s*!\[[^\]\n]*\]\(\s*(?:<([^<>\n]+)>|([^()\s]+))(?:\s+"[^"\n]*")?\s*\)\s*$', re.MULTILINE)
FENCE = re.compile(r"^[ ]{0,3}([\x60~]{3,})")
KINDS = {"plot", "diagram", "tissue", "illustration", "composite"}


def _text(value):
    return " ".join(value.replace("**", "").split())


def _paragraphs(body):
    fence = ""
    lines = []
    for line in re.sub(r"<!--.*?(?:-->|$)", "", body, flags=re.DOTALL).splitlines():
        marker = FENCE.match(line)
        if marker:
            part = marker[1]
            if not fence:
                fence = part
            elif part[0] == fence[0] and len(part) >= len(fence) and not line[marker.end():].strip():
                fence = ""
            lines.append("\x00")
        elif fence or line.startswith(("    ", "\t")):
            lines.append("\x00")
        else:
            lines.append(line)
    return [part.strip() for part in re.split(r"\n[ \t]*\n", "\n".join(lines)) if part.strip()]


def _path(draft_path, link):
    url = urlsplit(link)
    target = unquote(url.path)
    if url.scheme or url.netloc or url.query or url.fragment or target.startswith("/") or "\\" in target or "\x00" in target:
        raise ValueError(f"figure_image_not_local: {link}")
    result = posixpath.normpath(posixpath.join(posixpath.dirname(draft_path), target))
    if not target or result == ".." or result.startswith("../"):
        raise ValueError(f"figure_image_not_local: {link}")
    return result


def _read(root, ref, name):
    if not isinstance(ref, dict) or not isinstance(ref.get("path"), str) or not SHA.fullmatch(str(ref.get("sha256", ""))):
        raise ValueError(f"figure_{name}_reference_invalid")
    try:
        return read_verified_file(root, ref["path"], ref["sha256"])
    except (OSError, ValueError) as exc:
        raise ValueError(f"figure_{name}_changed_or_missing: {ref['path']}") from exc


def check_figures(root, draft_path, draft, manifest, registered=None, semantic_contract=None, review_scope=None):
    paragraphs = _paragraphs(draft.decode("utf-8-sig"))
    links = {}
    for i, paragraph in enumerate(paragraphs):
        match = IMAGE.fullmatch(paragraph)
        if match:
            path = _path(draft_path, match[1] or match[2])
            links.setdefault(path, []).append(i)
        elif re.search(r"(?<!\\)!\[|<img\b", paragraph, re.IGNORECASE):
            raise ValueError("figure_image_markup_invalid: use a standalone inline Markdown image")
    entries = manifest.get("figures", []) if isinstance(manifest, dict) else None
    ids = manifest.get("artifact_ids") if isinstance(manifest, dict) else None
    if not isinstance(entries, list) or not isinstance(ids, list) or len(entries) != len(ids):
        raise ValueError("figure_manifest_entries_invalid")
    if any(not isinstance(ident, str) or not ident for ident in ids) or len(set(ids)) != len(ids):
        raise ValueError("figure_manifest_artifacts_invalid")
    if ids and manifest.get("schema_version") != SCHEMA:
        raise ValueError(f"figure_manifest_version_required: {SCHEMA}")
    if not ids and not str(manifest.get("no_figures_reason", "")).strip():
        raise ValueError("figure_no_figures_reason_required")
    if registered is not None and set(ids) != registered.keys():
        raise ValueError("figure_manifest_artifacts_mismatch")
    reports = []
    seen_ids, seen_numbers, seen_paths, used_captions = set(), set(), set(), set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("figure_manifest_entry_invalid")
        ident, number, path, kind, caption, digest = (entry.get(key) for key in
            ("artifact_id", "figure_number", "file", "kind", "caption", "sha256"))
        number = str(number).upper()
        if (not isinstance(ident, str) or ident not in ids or not isinstance(path, str)
            or not isinstance(caption, str) or not isinstance(kind, str) or kind not in KINDS):
            raise ValueError(f"figure_manifest_entry_invalid: {number}")
        prefix = NUMBER.match(_text(caption))
        if not prefix or prefix[1].upper() != number or not _text(caption)[prefix.end():]:
            raise ValueError(f"figure_caption_number_mismatch: {number}")
        if ident in seen_ids or path in seen_paths or number in seen_numbers:
            raise ValueError(f"figure_duplicate_binding: {number}")
        seen_ids.add(ident); seen_paths.add(path); seen_numbers.add(number)
        positions = links.get(path, [])
        if len(positions) != 1:
            raise ValueError(f"figure_image_link_count: {number} {path} found {len(positions)}")
        i, = positions
        captions = [j for j in (i-1,i+1) if 0 <= j < len(paragraphs) and _text(paragraphs[j]) == _text(caption)]
        if len(captions) != 1 or captions[0] in used_captions:
            raise ValueError(f"figure_caption_not_adjacent: {number}")
        used_captions.add(captions[0])
        if registered is not None and registered[ident] != (path, digest):
            raise ValueError(f"figure_registered_file_mismatch: {number}")
        blob = _read(root, {"path": path, "sha256": digest}, "file")
        sources = entry.get("sources")
        if not isinstance(sources, list) or not sources:
            raise ValueError(f"figure_sources_required: {number}")
        source_paths = set()
        for source in sources:
            _read(root, source, "source")
            source_path = source["path"]
            if source_path in source_paths or source_path in (path, draft_path):
                raise ValueError(f"figure_source_invalid: {number} {source_path}")
            source_paths.add(source_path)
        diagram = entry.get("diagram")
        edges = 0
        if kind == "diagram" or diagram is not None:
            try:
                graph = json.loads(_read(root, diagram, "graph"))
                if path.lower().endswith(".svg"):
                    edges = verify_diagram(blob, graph)
                else:
                    from .manuscript_raster_review import check_raster
                    edges = check_raster(root,entry,blob,graph,_read,review_scope)
                if any(edge["source"] not in source_paths for edge in graph["edges"]):
                    raise ValueError("diagram_edge_source_not_bound")
            except (ValueError, OSError, UnicodeError) as exc:
                raise ValueError(f"figure_diagram_invalid: {number} {exc}") from exc
        elif path.lower().endswith(".svg") and b'id="edge_' in blob:
            raise ValueError(f"figure_diagram_graph_required: {number}")
        reports.append({"figure_number": number, "file": path, "sha256": digest, "sources": sources, "diagram_edges": edges})
    if set(links) != seen_paths:
        raise ValueError(f"figure_image_not_registered: {', '.join(sorted(set(links)-seen_paths))}")
    report = {"status": "passed", "manuscript_sha256": sha256(draft).hexdigest(), "figures": reports}
    if semantic_contract:
        from .manuscript_semantics import check_semantics
        report["semantics"] = check_semantics(root,draft,manifest,semantic_contract)
    elif manifest.get("semantic_contract"):
        raise ValueError("semantic_contract_not_approved: bind the evidence contract in the blueprint or intake")
    return report
