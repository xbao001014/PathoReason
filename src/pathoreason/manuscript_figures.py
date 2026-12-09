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
NUMBER = re.compile(r"(?:Figure|Fig\.?|图)\s*(S?[1-9][0-9]*[A-Ha-h]?)[.：:．。]\s*", re.IGNORECASE)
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


def check_figures(root, draft_path, draft, manifest, registered=None, semantic_contract=None, review_scope=None, *, check_arithmetic=True):
    if check_arithmetic:
        from .manuscript_table_arithmetic import check_table_arithmetic
        check_table_arithmetic(draft)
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
        panel_entry = _entry_panel(root, entry)
        if panel_entry is None:
            if not prefix or prefix[1].upper() != number or not _text(caption)[prefix.end():]:
                raise ValueError(f"figure_caption_number_mismatch: {number}")
        else:
            # Panel figures carry a sub-number like 1A; the panel tag is checked
            # against the caption by _check_panel_groups against the derived tag.
            if not prefix or not _text(caption)[prefix.end():]:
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
        graph = None
        if kind == "diagram" or diagram is not None:
            try:
                graph = json.loads(_read(root, diagram, "graph"))
                panel = (graph.get("semantics") or {}).get("panel")
                if panel is not None:
                    _check_panel_entry(root, entry, graph, panel, number, semantic_contract)
                    if path.lower().endswith(".svg"):
                        raise ValueError("panel_subgraph_requires_raster")
                    from .manuscript_raster_review import check_raster
                    edges = check_raster(root,entry,blob,graph,_read,review_scope)
                elif path.lower().endswith(".svg"):
                    from .manuscript_panels import panel_mode_enabled
                    if panel_mode_enabled(root, semantic_contract):
                        raise ValueError("panel_figure_required: a panel-mode method figure cannot collapse into one full-graph image; submit separate panel candidates")
                    edges = verify_diagram(blob, graph)
                else:
                    from .manuscript_panels import panel_mode_enabled
                    if panel_mode_enabled(root, semantic_contract):
                        raise ValueError("panel_figure_required: a panel-mode method figure cannot collapse into one full-graph image; submit separate panel candidates")
                    from .manuscript_raster_review import check_raster
                    edges = check_raster(root,entry,blob,graph,_read,review_scope)
                if any(edge["source"] not in source_paths for edge in graph["edges"]):
                    raise ValueError("diagram_edge_source_not_bound")
            except (ValueError, OSError, UnicodeError) as exc:
                raise ValueError(f"figure_diagram_invalid: {number} {exc}") from exc
        elif path.lower().endswith(".svg") and b'id="edge_' in blob:
            raise ValueError(f"figure_diagram_graph_required: {number}")
        report_entry={"figure_number": number, "file": path, "sha256": digest, "sources": sources, "diagram_edges": edges}
        panel=(graph.get("semantics") or {}).get("panel") if kind=="diagram" or diagram is not None else None
        if panel is not None:
            # Only canonical panel figures add a panel field, so legacy reports keep
            # their exact shape and comparisons stay valid.
            report_entry["panel"]=panel
        reports.append(report_entry)
    if set(links) != seen_paths:
        raise ValueError(f"figure_image_not_registered: {', '.join(sorted(set(links)-seen_paths))}")
    _check_panel_groups(root, draft_path, paragraphs, entries, semantic_contract)
    report = {"status": "passed", "manuscript_sha256": sha256(draft).hexdigest(), "figures": reports}
    if semantic_contract:
        from .manuscript_semantics import check_semantics
        report["semantics"] = check_semantics(root,draft,manifest,semantic_contract)
    elif manifest.get("semantic_contract"):
        raise ValueError("semantic_contract_not_approved: bind the evidence contract in the blueprint or intake")
    return report


def _entry_panel(root, entry):
    """Return the canonical panel number an entry binds, or None (non-panel)."""
    diagram = entry.get("diagram") if isinstance(entry, dict) else None
    if not isinstance(diagram, dict):
        return None
    try:
        blob = _read(root, diagram, "graph")
        graph = json.loads(blob)
    except (ValueError, OSError, UnicodeError):
        return None
    return (graph.get("semantics") or {}).get("panel")


def _check_panel_entry(root, entry, graph, panel_number, number, semantic_contract):
    """Require a panel sub-graph to equal the derived canonical panel exactly.

    Submitting a panel also switches the whole project into panel mode: the frozen
    contract must explicitly declare ``method_figure_layout: panels``; otherwise a
    panel is smuggled under a legacy single-image contract and must be rejected.
    """
    from .manuscript_panels import canonical_panels, verify_panel_graph, panel_mode_enabled
    if semantic_contract is None:
        raise ValueError("panel_requires_semantic_contract")
    if not panel_mode_enabled(root, semantic_contract):
        raise ValueError("panel_requires_panel_contract: set method_figure_layout='panels' in the frozen evidence contract")
    group = canonical_panels(root, semantic_contract)["group"]
    try:
        verify_panel_graph(group, graph, panel_number)
    except ValueError as exc:
        raise ValueError(str(exc)) from None


def _check_panel_groups(root, draft_path, paragraphs, entries, semantic_contract):
    """Validate the canonical panel group appears exactly once, with stable numbers.

    Panel mode is a same-figure group: each panel is its own registered artifact,
    its own raster image, and its own adjacent, numbered, verbatim caption
    (e.g. ``图 1A.``), presented together (the manuscript may group them under one
    section). The gate checks, and no more: every panel of the derived canonical
    group is present exactly once, each maps to the SAME parent canonical graph and
    its own stable panel number, no extra/duplicate panel, and each panel caption
    sits next to its own image. A shared caption text is allowed but not required.
    Non-panel figures keep the existing one-caption-per-image rule.
    """
    from .manuscript_panels import canonical_panels, panel_mode_enabled
    by_panel = {}
    for entry in entries:
        diagram = entry.get("diagram") if isinstance(entry, dict) else None
        if not isinstance(diagram, dict):
            continue
        try:
            graph = json.loads(_read(root, diagram, "graph"))
        except (ValueError, OSError, UnicodeError):
            continue
        panel = (graph.get("semantics") or {}).get("panel")
        if panel is None:
            continue
        if panel in by_panel:
            raise ValueError("panel_duplicate_in_figure: %s" % panel)
        by_panel[panel] = (entry, graph)
    if not by_panel:
        if panel_mode_enabled(root, semantic_contract):
            raise ValueError("panel_figure_required: panel-mode project must present the separate method panels, not one collapsed image")
        return
    if semantic_contract is None:
        raise ValueError("panel_requires_semantic_contract")
    group = canonical_panels(root, semantic_contract)["group"]
    numbers = {spec["panel"] for spec in group["panels"]}
    group_sha = group.get("graph_sha256")
    if set(by_panel) != numbers:
        missing = sorted(numbers - set(by_panel))
        extra = sorted(set(by_panel) - numbers)
        raise ValueError("panel_coverage_mismatch: missing=%s extra=%s" % (missing, extra))
    parents = {(graph.get("semantics") or {}).get("parent_graph_sha256")
               for _entry, graph in by_panel.values()}
    if parents != {group_sha}:
        raise ValueError("panel_parent_mismatch")
    # Each panel caption is adjacent to the panel's own image and carries its own
    # stable number tag (e.g. 图 1A) matching the derived panel tag.
    tags = {spec["panel"]: spec["tag"] for spec in group["panels"]}
    index_by_path = {}
    for i, paragraph in enumerate(paragraphs):
        match = IMAGE.fullmatch(paragraph)
        if match:
            index_by_path[_path(draft_path, match[1] or match[2])] = i
    for panel, (entry, _graph) in by_panel.items():
        path = entry.get("file")
        i = index_by_path.get(path)
        if i is None:
            raise ValueError("panel_image_link_missing: panel %s" % panel)
        caption = entry.get("caption")
        if not isinstance(caption, str) or not caption.strip():
            raise ValueError("panel_caption_required: panel %s" % panel)
        tag = tags.get(panel, "")
        if not _caption_matches_tag(_text(caption), tag):
            raise ValueError("panel_caption_tag_mismatch: panel %s expected %s" % (panel, tag))
        neighbours = [paragraphs[j] for j in (i - 1, i + 1) if 0 <= j < len(paragraphs)]
        if not any(_text(p) == _text(caption) for p in neighbours):
            raise ValueError("figure_caption_not_adjacent: panel %s" % panel)


def _caption_matches_tag(text, tag):
    """True if the numbered caption's figure token carries this panel tag.

    ``NUMBER`` captures the whole token such as ``1A`` (main number + optional
    sub-tag), so the tag must be the trailing part of that token: ``图 1A.``
    matches panel A of figure 1, while ``图 1C.`` does not.
    """
    if not tag:
        return False
    match = NUMBER.match(text)
    if not match:
        return False
    return match.group(1).upper().endswith(tag.upper())
