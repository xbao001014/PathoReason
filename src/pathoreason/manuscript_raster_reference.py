"""Deterministic raster composition references for paid method-figure calls.

The Seedream chain accepts local PNG/JPEG reference images. When the canonical,
source-bound method graph is drawn by a generative model from text alone, arrows
land on the wrong nodes, normalization numerators/denominators swap places and
the residual -> AB-MIL -> regression-head path is rewired even when every label is
correct. This module renders a plain PNG *composition reference* from the same
canonical graph so the model has an exact layout to follow.

The reference is not a deliverable: it is a small, fixed-size PNG derived only
from the verified graph, never SVG, never a substitute for the original raster
candidate or for the independent visual review. The prompt is rendered by the
host with the same graph so connectivity, endpoints and labels are conveyed
twice (picture + words) and cannot be paraphrased away.
"""
from __future__ import annotations

import io

from .manuscript_diagram import INK, diagram_geometry, graph_parts

SCHEMA = "pathoreason.raster-reference/1"

# The SVG layout is authored at ~10 layout units per text line. Rendering at
# FONT_PX per line keeps raster text at least as readable as the vector diagram
# while the canvas is clamped to MAX_CANVAS on its largest side. Every derived
# coordinate is byte-for-byte reproducible from the graph alone.
FONT_PX = 22
LINE_UNITS = 10
MAX_CANVAS = 2800
MIN_CANVAS_HEIGHT = 1000
MARGIN = 72
FILL = (237, 244, 251)
WHITE = (255, 255, 255)
FONT_CANDIDATES = ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",)


def _font(size):
    from PIL import ImageFont
    for name in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    raise ValueError("raster_reference_font_missing: install DejaVu Sans or provide a bundled font")


def _extent(boxes):
    min_x = min(b[0] for b in boxes.values())
    min_y = min(b[1] for b in boxes.values())
    max_x = max(b[2] for b in boxes.values())
    max_y = max(b[3] for b in boxes.values())
    return min_x, min_y, max_x, max_y


def _fit_font(nodes, boxes, scale, measure):
    """Largest shared font no larger than FONT_PX that fits every box.

    Boxes keep the audited compact geometry (so routes and arrow ports match the
    SVG layout); instead of resizing boxes, the label font shrinks just enough
    that each authored-then-wrapped line fits inside its own box. This preserves
    the canonical routing while guaranteeing text stays inside its node.
    """
    size = FONT_PX
    while size > 8:
        font = _font(size)
        line_height = round(size * 1.25)
        fits = True
        for name, node in nodes.items():
            width_px = (boxes[name][2] - boxes[name][0]) * scale - 12
            height_px = (boxes[name][3] - boxes[name][1]) * scale
            wrapped = _wrap_label(node["label"], font, width_px, measure)
            if len(wrapped) * line_height > height_px:
                fits = False
                break
        if fits:
            return size
        size -= 1
    return 8


def _scale(boxes):
    """Pick a pixel-per-unit scale so one label line renders at FONT_PX.

    The largest canvas side is clamped to MAX_CANVAS; text never scales below the
    font floor, so a very wide graph simply fills the wider frame.
    """
    min_x, min_y, max_x, max_y = _extent(boxes)
    span = max(max_x - min_x, max_y - min_y)
    capped = (MAX_CANVAS - 2 * MARGIN) / span
    return min(FONT_PX / LINE_UNITS, capped)


def _canvas_size(boxes, scale):
    min_x, min_y, max_x, max_y = _extent(boxes)
    width = round((max_x - min_x) * scale + 2 * MARGIN)
    height = round((max_y - min_y) * scale + 2 * MARGIN)
    # Pad very wide, short layouts up to a usable frame height with white space;
    # node coordinates are never rescaled, the content is simply centred.
    return width, max(height, MIN_CANVAS_HEIGHT)


def _transform(boxes, scale, canvas):
    """Map layout units to pixels at ``scale``, centred within ``canvas``."""
    min_x, min_y, max_x, max_y = _extent(boxes)
    width, height = canvas
    offset_x = (width - (max_x - min_x) * scale) / 2 - min_x * scale
    offset_y = (height - (max_y - min_y) * scale) / 2 - min_y * scale

    def project(point):
        return round(point[0] * scale + offset_x), round(point[1] * scale + offset_y)

    return project


def _wrap_label(label, font, max_width, measure):
    """Deterministically wrap each authored line so no word escapes the box."""
    lines = []
    for raw in label.splitlines():
        current = ""
        for word in raw.split(" "):
            trial = word if not current else current + " " + word
            if current and measure.textlength(trial, font=font) > max_width:
                lines.append(current)
                current = word
            else:
                current = trial
        lines.append(current)
    return lines


def render_reference_png(graph):
    """Render the canonical graph into an in-memory composition reference PNG."""
    nodes, _ = graph_parts(graph)
    compact, boxes, connections = diagram_geometry(graph)
    scale = _scale(boxes)
    canvas = _canvas_size(boxes, scale)
    project = _transform(boxes, scale, canvas)
    from PIL import Image, ImageDraw
    image = Image.new("RGB", canvas, WHITE)
    draw = ImageDraw.Draw(image)
    ink = tuple(int(INK.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    font_size = _fit_font(nodes, boxes, scale, draw)

    border = max(2, round(1.5 * scale))
    radius = max(6, round(8 * scale))
    projected = {name: (project((box[0], box[1])), project((box[2], box[3])))
                 for name, box in boxes.items()}
    for name in boxes:
        (left, top), (right, bottom) = projected[name]
        draw.rounded_rectangle([left, top, right, bottom], radius=radius, fill=FILL,
                               outline=ink, width=border)

    shaft = max(2, round((2 if compact else 1.6) * scale))
    gap = max(2, round(4 * scale))
    arrow = max(8, round(9 * scale))
    bar = max(4, round(9 * scale))
    for _edge, points in connections:
        screen = [project(p) for p in points]
        tip_x, tip_y = screen[-1]
        prev_x, prev_y = screen[-2]
        dx = (tip_x > prev_x) - (tip_x < prev_x)
        dy = (tip_y > prev_y) - (tip_y < prev_y)
        base_x, base_y = tip_x - bar * dx, tip_y - bar * dy
        line = [*screen[:-1], (base_x, base_y)]
        draw.line(line, fill=WHITE, width=shaft + 2 * gap, joint="curve")
        draw.line(line, fill=ink, width=shaft, joint="curve")
        draw.polygon(
            [(tip_x, tip_y), (base_x - arrow * dy, base_y + arrow * dx),
             (base_x + arrow * dy, base_y - arrow * dx)],
            fill=ink)

    font = _font(font_size)
    line_height = round(font_size * 1.25)
    pad = round(6 * scale)
    for name in boxes:
        (left, top), (right, bottom) = projected[name]
        lines = _wrap_label(nodes[name]["label"], font, (right - left) - 2 * pad, draw)
        y = (top + bottom) / 2 - len(lines) * line_height / 2
        for text in lines:
            draw.text((left + (right - left) / 2, y), text, font=font, fill=ink, anchor="ma")
            y += line_height

    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=False)
    return buffer.getvalue()


REFERENCE_CONSTRAINT = (
    "附图保留约束（附图只是构图参考，不是最终成图，也不得替代真实视觉核查）："
    "逐字保留附图中每个节点的文字、维度与端点；每条有向连线的起点、终点和方向必须与附图完全一致，"
    "不得跳连、重接或改变箭头所指；每个节点只出现一次，不得重复节点或复制子图；"
    "交叉或相邻的连线按附图绘制，线头不得悬空、箭头不得被节点遮挡；"
    "样式（配色、圆角、字体粗细）可以美化，但连线、端点、标签必须一次完整保留且清楚可读，"
    "不得用光影、渐变或装饰遮挡文字与连线，也不得删除附图里的任何元素。"
)


def render_prompt(graph, base_prompt):
    """Extend the host-rendered base prompt with the fixed reference constraint.

    ``base_prompt`` is the existing ``manuscript_generation.render_prompt`` output
    (style preamble + main-variant brief with every node label and directed edge),
    so it is kept verbatim and only the composition-reference instruction is
    appended. A missing base prompt is rejected rather than silently replaced by a
    weaker prompt that could drop the variant.
    """
    graph_parts(graph)
    if not isinstance(base_prompt, str) or not base_prompt.strip():
        raise ValueError("raster_reference_base_prompt_required")
    return base_prompt.rstrip() + "\n" + REFERENCE_CONSTRAINT


def _render_png_bytes(graph, python=None):
    """Render the PNG, using in-process Pillow or the existing legacy venv.

    The deterministic layout math is pure Python; only the bitmap is drawn with
    Pillow. If Pillow is not importable in the host interpreter, render through the
    legacy venv that already runs the figure-generation entry, so no extra install
    is introduced into the locked runtime.
    """
    try:
        import PIL  # noqa: F401
    except ImportError:
        import json
        import subprocess
        from pathlib import Path
        from .settings import ROOT
        if python is None:
            raise ValueError("raster_reference_renderer_missing: Pillow unavailable and no legacy interpreter provided")
        code = ("import json,sys;"
                "from pathoreason.manuscript_raster_reference import render_reference_png;"
                "sys.stdout.buffer.write(render_reference_png(json.loads(sys.stdin.buffer.read())))")
        env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
               "PYTHONPATH": str(Path(ROOT) / 'src')}
        result = subprocess.run([str(python), "-c", code],
                                input=json.dumps(graph, ensure_ascii=False).encode(),
                                env=env, capture_output=True, timeout=60)
        if result.returncode:
            raise ValueError("raster_reference_render_failed: legacy venv Pillow rendering failed")
        return result.stdout
    return render_reference_png(graph)


def build_reference(graph, base_prompt, python=None):
    """Render the reference PNG and the host-bound prompt from one graph.

    Returns ``(png_bytes, prompt, receipt)``. ``receipt`` carries only derived,
    checkable facts (graph and PNG SHA-256, dimensions, the exact prompt) so the
    host can record provenance and a reviewer can recompute it from the graph.
    """
    import json
    from hashlib import sha256
    from .manuscript_raster_review import image_size
    graph_parts(graph)
    png = _render_png_bytes(graph, python)
    prompt = render_prompt(graph, base_prompt)
    digest = sha256(png).hexdigest()
    width, height = image_size(png)
    receipt = {
        "schema_version": SCHEMA,
        "role": "composition_reference_not_deliverable",
        "graph_sha256": sha256(
            json.dumps(graph, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest(),
        "png_sha256": digest,
        "png_size_bytes": len(png),
        "png_dimensions": [width, height],
        "prompt": prompt,
        "prompt_sha256": sha256(prompt.encode("utf-8")).hexdigest(),
    }
    return png, prompt, receipt
