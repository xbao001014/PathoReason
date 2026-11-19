"""Render source-derived method graphs as auditable, editable SVG."""
from heapq import heappop, heappush
import re
from unicodedata import east_asian_width
from xml.etree import ElementTree as ET

NS = "http://www.w3.org/2000/svg"
ID = re.compile(r"[a-z][a-z0-9_]{0,39}\Z")
INK = "#243950"


def graph_parts(graph):
    if not isinstance(graph, dict):
        raise ValueError("diagram_graph_invalid")
    nodes, edges = graph.get("nodes"), graph.get("edges")
    if not isinstance(nodes, dict) or not 2 <= len(nodes) <= 32 or not isinstance(edges, list) or not 1 <= len(edges) <= 64:
        raise ValueError("diagram_graph_invalid")
    occupied = set()
    for name, node in nodes.items():
        if not ID.fullmatch(name) or "__" in name or not isinstance(node, dict):
            raise ValueError("diagram_node_invalid")
        label, pos = node.get("label"), node.get("at")
        if (not isinstance(label, str) or not 1 <= len(label.splitlines()) <= 4
            or any(not line.strip() or len(line) > 34 for line in label.splitlines())
            or not isinstance(pos, list) or len(pos) != 2
            or any(type(x) is not int or not 0 <= x <= 12 for x in pos)
            or tuple(pos) in occupied):
            raise ValueError(f"diagram_node_layout_invalid: {name}")
        occupied.add(tuple(pos))
    pairs = set()
    connected = set()
    for edge in edges:
        if not isinstance(edge, dict):
            raise ValueError("diagram_edge_invalid")
        src, dst = edge.get("from"), edge.get("to")
        if not isinstance(src, str) or not isinstance(dst, str) or src not in nodes or dst not in nodes or src == dst or (src, dst) in pairs:
            raise ValueError(f"diagram_edge_invalid: {src} -> {dst}")
        if not all(isinstance(edge.get(field), str) and edge[field].strip() for field in ("source", "locator")):
            raise ValueError(f"diagram_edge_source_missing: {src} -> {dst}")
        pairs.add((src, dst))
        connected.update((src, dst))
    if connected != nodes.keys():
        raise ValueError("diagram_isolated_node")
    return nodes, edges


def _grid(boxes, ports):
    xs = sorted({x for l, _, r, _ in boxes.values() for x in (l-20, r+20)} | {p[0] for p in ports})
    ys = sorted({y for _, t, _, b in boxes.values() for y in (t-16, b+16)} | {p[1] for p in ports})
    grid = {}
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            if any(l-6 < x < r+6 and t-6 < y < b+6 for l,t,r,b in boxes.values()):
                continue
            grid[x,y] = [
                ((u,v), direction) for u,v,direction in
                [(xs[k],y,1) for k in (i-1,i+1) if 0 <= k < len(xs)] +
                [(x,ys[k],2) for k in (j-1,j+1) if 0 <= k < len(ys)]
                if not any((t-6 < y < b+6 and min(x,u) < r+6 and max(x,u) > l-6) if direction == 1
                           else (l-6 < x < r+6 and min(y,v) < b+6 and max(y,v) > t-6)
                           for l,t,r,b in boxes.values())
            ]
    return grid


def _route(grid, start, finish, used):
    def distance(a,b):
        return abs(a[0]-b[0])+abs(a[1]-b[1])
    queue = [(distance(start,finish),0,start,0)]
    best = {(start,0):0}
    prev = {}
    while queue:
        _,cost,pos,direction = heappop(queue)
        state = pos,direction
        if cost != best[state]:
            continue
        if pos == finish:
            route = [pos]
            while state in prev:
                state = prev[state]
                route.append(state[0])
            return list(reversed(route))
        for nxt, axis in grid.get(pos, ()):
            step = tuple(sorted((pos,nxt)))
            candidate = cost + distance(pos,nxt) + 25*bool(direction and direction!=axis) + 110*used.get(step,0)
            if candidate < best.get((nxt,axis),float("inf")):
                best[nxt,axis] = candidate
                prev[nxt,axis] = state
                heappush(queue,(candidate+distance(nxt,finish),candidate,nxt,axis))
    raise ValueError("diagram_no_route")


def _port(box, side, index, count):
    l,t,r,b = box
    if side in ("left","right"):
        x = l if side == "left" else r
        y = t + (b-t)*(index+1)//(count+1)
        return (x,y), (x+(-20 if side=="left" else 20),y)
    x = l + (r-l)*(index+1)//(count+1)
    y = t if side == "top" else b
    return (x,y), (x,y+(-16 if side=="top" else 16))


def _connections(nodes, edges, boxes):
    ports = {}
    for i, edge in enumerate(edges):
        src,dst = edge["from"],edge["to"]
        a,b = nodes[src]["at"],nodes[dst]["at"]
        if a[0] != b[0]:
            s,t = ("right","left") if a[0] < b[0] else ("left","right")
            axis = 1
        else:
            s,t = ("bottom","top") if a[1] < b[1] else ("top","bottom")
            axis = 0
        ports.setdefault((src,s),[]).append((b[axis],i,0))
        ports.setdefault((dst,t),[]).append((a[axis],i,1))
    tips = {}
    for (node,side), values in ports.items():
        for j, (_,i,end) in enumerate(sorted(values)):
            tips[i,end] = _port(boxes[node],side,j,len(values))
    grid = _grid(boxes,[outer for _,outer in tips.values()])
    used = {}
    for i, edge in enumerate(edges):
        start, first = tips[i,0]
        end, last = tips[i,1]
        route = _route(grid,first,last,used)
        for a,b in zip(route,route[1:]):
            step = tuple(sorted((a,b)))
            used[step] = used.get(step,0)+1
        points = [start,*route,end]
        # Keep bends and omit collinear grid vertices.
        yield edge, [points[0], *[b for a,b,c in zip(points,points[1:],points[2:])
                                  if (a[0]==b[0]) != (b[0]==c[0])], points[-1]]


def _element(parent, tag, **attrs):
    return ET.SubElement(parent,tag,{k.replace("_","-"):str(v) for k,v in attrs.items()})


def _boxes(nodes, compact):
    if not compact:
        boxes = {}
        for name,node in nodes.items():
            col,row = node["at"]
            x,y = 176+col*390,88+row*132
            half = max(65,max(map(len,node["label"].splitlines()))*5+12)
            boxes[name] = (x-half,y-40,x+half,y+40)
        return boxes

    def line_width(line):
        return sum(18 if east_asian_width(char) in ("F","W") else 15 if char in "MWmw@%" else 11
                   for char in line)

    widths = {name:max(62,max(map(line_width,node["label"].splitlines()))//2+14)
              for name,node in nodes.items()}
    column_widths = {}
    rows = sorted({node["at"][1] for node in nodes.values()})
    for name,node in nodes.items():
        column = node["at"][0]
        column_widths[column] = max(widths[name],column_widths.get(column,0))
    centers = {}
    cursor = 50
    for column,half in sorted(column_widths.items()):
        centers[column] = cursor+half
        cursor += 2*half+52
    boxes = {}
    for name,node in nodes.items():
        column,row = node["at"]
        x,y = centers[column],70+rows.index(row)*132
        w,h = widths[name],max(28,len(node["label"].splitlines())*10+8)
        boxes[name] = (x-w,y-h,x+w,y+h)
    return boxes


def diagram_geometry(graph, grow=0):
    """Compute the canonical layout and orthogonal routes shared by every renderer.

    Returns ``(compact, boxes, connections)`` where ``boxes`` maps node names to
    ``(left, top, right, bottom)`` and ``connections`` is the ordered list of
    ``(edge, [ (x, y), ... ])`` with the first/last points on the node borders and
    the last point being the arrow tip. Both the SVG vector diagram and the raster
    composition reference are drawn from this single geometry so a raster prompt
    can never silently disagree with the auditable source-bound graph.

    ``grow`` symmetrically enlarges each box vertically (0 keeps the SVG bytes
    unchanged) so a raster renderer can give multi-line labels breathing room
    while routing against the very boxes it will draw. It may be a single minimum
    height for every node or a ``{name: min_height}`` mapping.
    """
    nodes, edges = graph_parts(graph)
    layout = graph.get("layout","standard")
    if layout not in ("compact","standard"):
        raise ValueError("diagram_layout_invalid")
    compact = layout == "compact"
    boxes = _boxes(nodes,compact)
    if grow:
        needs = grow if isinstance(grow, dict) else {name: grow for name in boxes}
        grown = {}
        for name, (left, top, right, bottom) in boxes.items():
            half = max((bottom - top) / 2, needs.get(name, 0) / 2)
            centre = (top + bottom) / 2
            grown[name] = (left, centre - half, right, centre + half)
        boxes = grown
    return compact, boxes, list(_connections(nodes,edges,boxes))


def render_diagram(graph):
    nodes, edges = graph_parts(graph)
    layout = graph.get("layout","standard")
    if layout not in ("compact","standard"):
        raise ValueError("diagram_layout_invalid")
    compact = layout == "compact"
    boxes = _boxes(nodes,compact)
    min_x = min(b[0] for b in boxes.values())-29
    min_y = min(b[1] for b in boxes.values())-26
    max_x = max(b[2] for b in boxes.values())+29
    max_y = max(b[3] for b in boxes.values())+26
    svg = ET.Element("svg",xmlns=NS,viewBox=f"{min_x} {min_y} {max_x-min_x} {max_y-min_y}",role="img")
    for edge,points in _connections(nodes,edges,boxes):
        group = _element(svg,"g",id=f"edge_{edge['from']}__{edge['to']}")
        x,y = points[-1]
        a,b = points[-2]
        dx = (x>a)-(x<a)
        dy = (y>b)-(y<b)
        base_x,base_y = x-9*dx,y-9*dy
        line = " ".join(f"{u},{v}" for u,v in [*points[:-1],(base_x,base_y)])
        _element(group,"polyline",points=line,fill="none",stroke="#ffffff",stroke_width=6)
        _element(group,"polyline",points=line,fill="none",stroke=INK,stroke_width=2,stroke_linejoin="round")
        _element(group,"polygon",points=f"{x},{y} {base_x-5*dy},{base_y+5*dx} {base_x+5*dy},{base_y-5*dx}",fill=INK)
    for name,node in nodes.items():
        l,t,r,b = boxes[name]
        group = _element(svg,"g",id=f"node_{name}")
        _element(group,"rect",x=l,y=t,width=r-l,height=b-t,rx=8,fill="#edf4fb",stroke=INK,stroke_width=1.5)
        lines = node["label"].splitlines()
        for i,line in enumerate(lines):
            text = _element(group,"text",x=(l+r)//2,y=(t+b)//2+(2*i-len(lines)+1)*(10 if compact else 9)+(6 if compact else 5),
                            fill=INK,text_anchor="middle",font_family="DejaVu Sans, sans-serif",font_size=18 if compact else 14)
            text.text=line
    return ET.tostring(svg,encoding="utf-8",xml_declaration=True)


def verify_diagram(svg, graph):
    # Compare the actual SVG drawing tree to a recomputation from the source-bound graph.
    # This validates every visible shaft, arrowhead, port and label, and rejects masking,
    # CSS, transforms, substituted geometry and invisible ID-only auxiliary paths.
    if svg != render_diagram(graph):
        raise ValueError("diagram_svg_mismatch: render the submitted graph with manuscript_figures.py diagram")
    return len(graph["edges"])
