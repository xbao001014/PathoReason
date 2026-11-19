"""Blueprint-bound generation briefs for enrolled method figures.

The generation request sent to the configured image model is derived entirely by
the host from the verified graph contract. There is no free-form prompt text: the
host renders a fixed style preamble from a small enumerated style schema, then the
deterministic semantic brief. A request that binds a different blueprint, omits the
canonical semantics, carries an unexpected style key, or whose prompt does not
match the host-rendered bytes is rejected before any paid image call.
"""
from __future__ import annotations

import json
import re

from .legacy import read_verified_file
from .manuscript_diagram import graph_parts

SCHEMA = "pathoreason.method-figure-brief/1"

MAX_STYLE_LENGTH = 600

LAYOUTS = {"auto", "compact", "standard"}
PALETTES = {"default", "muted", "journal"}
FONT_SIZES = {"small", "normal", "large"}
BACKGROUNDS = {"white", "transparent"}
LINE_STYLES = {"thin", "normal", "thick"}

_STYLE_KEYS = {
    "layout": LAYOUTS,
    "palette": PALETTES,
    "font_size": FONT_SIZES,
    "background": BACKGROUNDS,
    "line_style": LINE_STYLES,
}

_LAYOUT_TEXT = {
    "auto": "自适应布局",
    "compact": "紧凑布局",
    "standard": "标准布局",
}
_PALETTE_TEXT = {
    "default": "蓝紫绿灰四色语义配色",
    "muted": "低饱和语义配色",
    "journal": "期刊三色语义配色",
}
_FONT_TEXT = {"small": "小号字", "normal": "正常字号", "large": "大号字"}
_BACKGROUND_TEXT = {"white": "纯白背景", "transparent": "透明背景"}
_LINE_TEXT = {"thin": "细线细箭头", "normal": "标准线宽", "thick": "粗线"}


def _dimension_from_label(label, pattern):
    match = pattern.search(label)
    if not match:
        raise ValueError("generation_blueprint_dimension_unparseable")
    return int(match.group(1))


def blueprint_semantics(graph):
    """Extract the canonical semantic summary a generation request must honor."""
    nodes, edges = graph_parts(graph)
    semantics = graph.get("semantics")
    if not isinstance(semantics, dict) or not str(semantics.get("mode", "")).strip():
        raise ValueError("generation_blueprint_variant_missing")
    labels = {name: node["label"] for name, node in nodes.items()}
    panel = _panel_identity(semantics)
    # A panel sub-graph contains only part of the model, so a dimension that is
    # absent from the panel is reported as null rather than aborting the request.
    feature = _optional_dimension(labels.get("features", ""), re.compile(r"(\d+) dimensions"))
    hidden = _optional_dimension(labels.get("query", ""), re.compile(r"->\s*(\d+)"))
    abmil = _optional_dimension(labels.get("encode", ""), re.compile(r"->\s*(\d+)"))
    head = _optional_dimension(labels.get("head", ""), re.compile(r"->\s*(\d+)"))
    formulas = {}
    for name in ("kv", "kmean", "numerator", "denominator", "divide",
                 "residual_scale", "scale"):
        if name in labels:
            formulas[name] = labels[name]
    summary = {
        "schema_version": SCHEMA,
        "variant": semantics["mode"],
        "nodes": {name: labels[name] for name in sorted(nodes)},
        "edges": [list(edge) for edge in sorted((edge["from"], edge["to"]) for edge in edges)],
        "dimensions": {"feature": feature, "hidden": hidden, "abmil": abmil, "task_head": head},
        "formulas": {name: formulas[name] for name in sorted(formulas)},
    }
    if panel is not None:
        summary["panel"] = panel
    return summary


def _optional_dimension(label, pattern):
    if not label:
        return None
    match = pattern.search(label)
    return int(match.group(1)) if match else None


def _panel_identity(semantics):
    """Return the panel binding a sub-graph carries, or None for a full graph."""
    if not isinstance(semantics, dict):
        return None
    panel = semantics.get("panel")
    if panel is None:
        return None
    if (type(panel) is not int or not 1 <= panel <= 8
            or not re.fullmatch(r"[A-Ha-z0-9]{1,2}", str(semantics.get("tag", "")))
            or not re.fullmatch(r"[a-f0-9]{64}", str(semantics.get("parent_graph_sha256", "")))):
        raise ValueError("generation_panel_identity_invalid")
    return {"panel": panel, "tag": str(semantics["tag"]),
            "parent_graph_sha256": semantics["parent_graph_sha256"]}


def build_brief(graph):
    """Render the deterministic semantic brief for a generation request."""
    nodes, edges = graph_parts(graph)
    semantics = blueprint_semantics(graph)
    dims = semantics["dimensions"]
    mode = semantics["variant"]
    lines = ["结构语义（必须精确，不得增删节点或连线）："]
    panel = semantics.get("panel")
    if panel:
        lines.append("本图是零部件面板 %d%s（父图 %s），只绘制下列节点与连线，"
                     "边界节点是跨面板桥，照常绘制，不得延伸出本面板未列出的连线。"
                     % (panel["panel"], panel["tag"], panel["parent_graph_sha256"][:12]))
    lines.append(f"变体：{mode}（{'样本自身查询 q_i' if mode == 'instance' else '袋内共享查询 mean(Q)'}）。")
    for name, node in nodes.items():
        lines.append("节点 %s：%s" % (name, node['label'].replace("\n", " ")))
    lines.append("有向连线：")
    for from_id, to_id in semantics["edges"]:
        lines.append("  %s -> %s" % (from_id, to_id))
    dims = semantics["dimensions"]
    lanes_v2 = (graph.get("semantics") or {}).get("panel_geometry") == "lanes-v2"
    if lanes_v2:
        # A lanes-v2 panel must not print a box-external global-dimension line and
        # risk the model drawing it as extra text or extra connections; each node's
        # own concrete label (all listed above) already carries its dimensions, so
        # only the structure list is kept and the model is told not to add text.
        lines.append("每节点标签自含其维度；不要把维度当作框外新文字、新节点或新连线绘制。")
    elif all(dims[key] is not None for key in ("feature", "hidden", "abmil", "task_head")):
        lines.append("维度：输入特征 %d、隐藏宽 %d、AB-MIL 特征 %d、任务头输出 %d。"
                     % (dims["feature"], dims["hidden"], dims["abmil"], dims["task_head"]))
    else:
        present = ["%s=%s" % (label, dims[key]) for key, label in
                   (("feature", "输入特征"), ("hidden", "隐藏宽"),
                    ("abmil", "AB-MIL 特征"), ("task_head", "任务头输出"))
                   if dims[key] is not None]
        lines.append("维度（仅本面板出现的量）：" + ("、".join(present) if present else "无") + "。")
    return "\n".join(lines)


def normalize_style(style):
    """Coerce a style object to the restricted enum schema, or reject unknown keys."""
    if style is None:
        style = {}
    if not isinstance(style, dict):
        raise ValueError("generation_style_invalid")
    unknown = set(style) - set(_STYLE_KEYS)
    if unknown:
        raise ValueError("generation_style_invalid: unknown keys %s" % sorted(unknown))
    normalized = {}
    for key, allowed in _STYLE_KEYS.items():
        value = style.get(key)
        if value is None:
            continue
        if value not in allowed:
            raise ValueError("generation_style_invalid: %s=%r" % (key, value))
        normalized[key] = value
    return normalized


def render_style_preamble(style, focus):
    """Render a fixed style preamble from the normalized style and an optional focus.

    A focus may only reference canonical node/edge ids; the host renders it as a
    highlight instruction without altering connectivity.
    """
    pieces = []
    if style:
        if style.get("layout"):
            pieces.append(_LAYOUT_TEXT[style["layout"]])
        if style.get("palette"):
            pieces.append(_PALETTE_TEXT[style["palette"]])
        if style.get("font_size"):
            pieces.append(_FONT_TEXT[style["font_size"]])
        if style.get("background"):
            pieces.append(_BACKGROUND_TEXT[style["background"]])
        if style.get("line_style"):
            pieces.append(_LINE_TEXT[style["line_style"]])
    if focus:
        pieces.append("重点标注节点：" + "、".join(sorted(focus)))
    if not pieces:
        return ""
    return "样式：%s。扁平矢量、无渐变阴影、无照片；文字与线条不重叠、不出框、不被裁切。" % "、".join(pieces)


def resolve_focus(focus, graph):
    """Focus may list canonical node ids only; edges cannot be altered via focus."""
    if focus is None:
        return None
    if isinstance(focus, str):
        focus = [focus]
    if not isinstance(focus, list):
        raise ValueError("generation_focus_invalid")
    nodes = graph_parts(graph)[0]
    resolved = []
    for item in focus:
        if not isinstance(item, str) or item not in nodes:
            raise ValueError("generation_focus_invalid: %s" % item)
        resolved.append(item)
    return list(dict.fromkeys(resolved)) or None


def render_prompt(graph, style=None, focus=None):
    """Render the complete generation prompt from the blueprint, style, and focus."""
    style = normalize_style(style)
    focus = resolve_focus(focus, graph)
    brief = build_brief(graph)
    preamble = render_style_preamble(style, focus)
    if preamble:
        return preamble + "\n" + brief
    return brief


def check_generation_request(root, body, read_reference=None, reference=None):
    """Validate a generation request against its bound, canonical blueprint.

    The prompt must equal the host-rendered prompt for the blueprint plus the
    declared (enumerated) style and (canonical) focus; no arbitrary style string
    is ever accepted into the semantic prompt.
    """
    read_reference = read_reference or read_verified_file
    if not isinstance(body, dict):
        raise ValueError("generation_request_invalid")
    blueprint = body.get("blueprint")
    if (not isinstance(blueprint, dict) or not isinstance(blueprint.get("path"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", str(blueprint.get("sha256", "")))):
        raise ValueError("generation_blueprint_binding_required")
    try:
        graph = json.loads(read_reference(root, blueprint["path"], blueprint["sha256"]))
    except (ValueError, OSError, UnicodeError) as exc:
        raise ValueError("generation_blueprint_changed_or_missing") from exc
    if reference is not None:
        from .manuscript_semantics import expected
        if graph != expected(root, reference)["graph"]:
            from .manuscript_panels import canonical_panels, verify_panel_graph, method_figure_layout, load_contract
            panel = (graph.get("semantics") or {}).get("panel")
            if panel is None or method_figure_layout(load_contract(root, reference)) != "panels":
                raise ValueError("generation_blueprint_not_canonical: bind the host-generated graph from the frozen evidence contract")
            try:
                verify_panel_graph(canonical_panels(root, reference)["group"], graph, panel)
            except ValueError as exc:
                raise ValueError("generation_blueprint_not_canonical: %s" % exc) from None
    canonical = blueprint_semantics(graph)
    declared = body.get("semantics")
    if declared is not None and declared != canonical:
        raise ValueError("generation_semantics_mismatch: self-reported semantics do not match the verified blueprint")
    if "semantics" not in body:
        raise ValueError("generation_semantics_required: build the request from the verified blueprint")
    panel_block = body.get("panel")
    if panel_block is not None:
        identity = _panel_identity(panel_block)
        semantics_block = graph.get("semantics") or {}
        if (identity["panel"] != panel_block.get("panel")
                or identity["tag"] != str(panel_block.get("tag"))
                or identity["parent_graph_sha256"] != panel_block.get("parent_graph_sha256")
                or semantics_block.get("panel") != identity["panel"]
                or semantics_block.get("tag") != identity["tag"]
                or semantics_block.get("parent_graph_sha256") != identity["parent_graph_sha256"]):
            raise ValueError("generation_panel_binding_mismatch")
    style = body.get("style")
    style = normalize_style(style)
    focus = resolve_focus(body.get("focus"), graph)
    expected_prompt = render_prompt(graph, style, focus)
    prompt = body.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("generation_prompt_required")
    if prompt != expected_prompt:
        raise ValueError("generation_prompt_not_bound: the prompt must be host-rendered from the verified blueprint")
    return canonical


def build_generation_request(root, blueprint_ref, style=None, sources=None, reference=None, focus=None):
    """Build a generation request deterministically from a verified blueprint."""
    if not isinstance(blueprint_ref, dict) or set(blueprint_ref) != {"path", "sha256"}:
        raise ValueError("generation_blueprint_reference_invalid")
    graph = json.loads(read_verified_file(root, blueprint_ref["path"], blueprint_ref["sha256"]))
    if reference is not None:
        from .manuscript_semantics import expected
        if graph != expected(root, reference)["graph"]:
            from .manuscript_panels import canonical_panels, verify_panel_graph, method_figure_layout, load_contract
            panel = (graph.get("semantics") or {}).get("panel")
            if panel is None or method_figure_layout(load_contract(root, reference)) != "panels":
                raise ValueError("generation_blueprint_not_canonical")
            verify_panel_graph(canonical_panels(root, reference)["group"], graph, panel)
    canonical = blueprint_semantics(graph)
    style = normalize_style(style)
    focus = resolve_focus(focus, graph)
    prompt = render_prompt(graph, style, focus)
    body = {
        "prompt": prompt,
        "style": style or {},
        "focus": focus,
        "semantics": canonical,
        "blueprint": blueprint_ref,
        "sources": list(sources or []),
    }
    return body
