"""Post-render layout checks for Matplotlib manuscript figures (no service dependency)."""
from math import isclose


def _inside(inner, outer, margin=0):
    return (outer.x0+margin <= inner.x0 <= inner.x1 <= outer.x1-margin
            and outer.y0+margin <= inner.y0 <= inner.y1 <= outer.y1-margin)


def check_at_risk(curve, table, times, rows, margin=3):
    """Check real display coordinates; rows contain the actual drawn Text artists."""
    if curve.figure != table.figure:
        raise ValueError("at_risk_requires_same_figure")
    figure = curve.figure
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    ticks = table.get_xticks()
    curve_ticks = curve.get_xticks()
    if (not curve.get_shared_x_axes().joined(curve, table) or len(times) != len(ticks)
        or len(times) != len(curve_ticks)
        or any(not isclose(t,tick,abs_tol=1e-8) or not isclose(t,c,abs_tol=1e-8)
               for t,tick,c in zip(times,ticks,curve_ticks))
        or any(not label.get_text().strip() or not label.get_visible() for label in table.get_xticklabels())):
        raise ValueError("at_risk_ticks_or_axis_mismatch")
    distances = []
    all_boxes = []
    for row in rows:
        if len(row) != len(times):
            raise ValueError("at_risk_missing_counts")
        for time, text in zip(times, row):
            bbox = text.get_window_extent(renderer)
            target_x = curve.transData.transform((time, 0))[0]
            offset = abs((bbox.x0+bbox.x1)/2-target_x)
            if offset > 1 or not text.get_visible() or not _inside(bbox, table.bbox, margin):
                raise ValueError(f"at_risk_count_alignment: {time:g}")
            distances.append(offset)
            all_boxes.append(bbox)
    if any(a.overlaps(b) for i,a in enumerate(all_boxes) for b in all_boxes[i+1:]):
        raise ValueError("at_risk_counts_overlap")
    return {"times":list(times), "max_center_offset_px":max(distances,default=0), "minimum_required_margin_px":margin}


def check_text_clearance(figure, **artists):
    """Verify drawn title/legend/facet extents fit the canvas and do not touch."""
    figure.canvas.draw()
    renderer = figure.canvas.get_renderer()
    boxes = {name:artist.get_window_extent(renderer) for name,artist in artists.items()}
    for name,box in boxes.items():
        if not artists[name].get_visible() or not _inside(box,figure.bbox,2):
            raise ValueError(f"figure_label_outside_canvas: {name}")
    for index,(name,box) in enumerate(boxes.items()):
        for other,value in list(boxes.items())[index+1:]:
            if box.overlaps(value):
                raise ValueError(f"figure_labels_overlap: {name}, {other}")
    return {name:[round(x,2) for x in box.bounds] for name,box in boxes.items()}
