"""Deterministic, auditable split of a canonical method graph into figure panels.

A single dense method graph is hard for a generative image model to draw without
miswiring arrows or swapping numerator/denominator. Instead of letting the model
recompose many disconnected sub-glyphs in one picture, the host splits the *same*
verified canonical graph into a small group of logical panels and renders one
generation request (and one original PNG/JPEG candidate) per panel.

The split is fully deterministic and is itself a contract:

* every real directed edge of the full graph is assigned to exactly one panel, so
  the union of the panels' edges (including ``source``/``locator``) equals the full
  graph's edge set byte-for-byte -- no dropped, duplicated or re-pointed edge;
* a node may appear in several panels as a *bridge* (cross-panel connector), but a
  bridge always keeps the same stable id and the same canonical label -- no
  virtual data edges and no duplicated semantics;
* each panel is a normal graph object (same node/edge schema as the canonical
  graph) that also carries the parent graph hash, its panel number/tag and the
  main-condition semantics, so the existing raster renderer, the paid entry and
  the independent visual review work on an *exact canonical* panel graph;
* the panel number, node ids, edge list (with locator) and bridges are recorded so
  draft gating re-derives the split from the canonical graph and rejects any panel
  that drops, duplicates or re-points an edge, or swaps a bridge dimension.

The split can be pinned per adapter by semantic role. For the audited
``linear-context-abmil/1`` adapter the four logical panels are the input scaling /
QKV fork, the context statistics (numerator/denominator), the residual Add, and
AB-MIL pooling / task head. Generic graphs get structural cut-points; this does
not claim support for arbitrary adapters.
"""
from __future__ import annotations

import json
from hashlib import sha256

from .manuscript_diagram import graph_parts

SCHEMA = "pathoreason.method-figure-panels/1"
MAX_PANELS = 8
LETTERS = "ABCDEFGH"

# Named semantic roles for the audited adapter. Each panel is identified by the
# set of *sink* nodes whose real edges it owns; the shared producer nodes become
# bridges automatically. Nothing here depends on dataset size or dimension values.
ADAPTER_ROLE_PANELS = {
    "linear-context-abmil/1": [
        ("输入缩放与 QKV", ("scale", "norm", "query", "key", "value", "kv", "kmean")),
        ("上下文统计与分母", ("numerator", "denominator", "divide")),
        ("残差与 Add", ("project", "residual_scale", "add")),
        ("AB-MIL 池化与回归头", ("encode", "attention", "pool", "head", "output")),
    ]
}

# Explicit row order for a panel's input/merge columns (adapter + panel title ->
# left-to-right ordered node names). This only pins the vertical placement of
# nodes that already exist in the panel; it never adds, removes or re-points any
# edge. It is advisory: nodes not listed fall back to deterministic ordering.
PANEL_ROW_ORDER = {
    ("linear-context-abmil/1", "上下文统计与分母"): [
        ["kmean", "query", "kv"],
        ["denominator"],
        ["numerator"],
    ],
}


# ---------------------------------------------------------------------------
# Structural helpers (rank, connectivity, generic partition)
# ---------------------------------------------------------------------------

def _dag_levels(nodes, edges):
    """Longest-path level per node from real edges, tolerant of small cycles."""
    order = {name: i for i, name in enumerate(nodes)}
    rank = {name: 0 for name in nodes}
    for _ in range(len(nodes)):
        changed = False
        for edge in edges:
            src, dst = edge["from"], edge["to"]
            value = rank[src] + 1
            if value > rank[dst] < len(nodes):
                rank[dst] = value
                changed = True
        if not changed:
            break
    return rank, order


def _connected(nodes, edges):
    """True if the directed graph's underlying undirected graph is one component."""
    adjacency = {name: set() for name in nodes}
    for edge in edges:
        adjacency[edge["from"]].add(edge["to"])
        adjacency[edge["to"]].add(edge["from"])
    start = next(iter(nodes))
    seen, frontier = {start}, [start]
    while frontier:
        current = frontier.pop()
        for nxt in adjacency[current]:
            if nxt not in seen:
                seen.add(nxt)
                frontier.append(nxt)
    return seen == set(nodes)


def _graph_sha256(graph):
    return sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _edge_partition(graph):
    """Sorted ``(from, to)`` pairs so ``json.dumps(graph)`` need not be canonical."""
    _, edges = graph_parts(graph)
    return sorted((edge["from"], edge["to"]) for edge in edges)


# ---------------------------------------------------------------------------
# Panel graph assembly
# ---------------------------------------------------------------------------

def _relayout(panel_nodes, panel_edges, row_order=None):
    """Compact, readable grid: columns by longest-path level, rows de-clustered.

    ``row_order`` (a list of rows, each a left-to-right list of node names) pins
    the vertical grouping for nodes that already exist, so a multi-source
    statistics panel can place its inputs on one row and its merge braces above /
    below instead of letting lexicographic order force crossing routes. Nodes not
    listed keep the deterministic fallback.
    """
    names = list(panel_nodes)
    levels = {}
    for _ in range(len(names)):
        changed = False
        for edge in panel_edges:
            src, dst = edge["from"], edge["to"]
            value = levels.get(src, 0) + 1
            if value > levels.get(dst, 0):
                levels[dst] = value
                changed = True
        if not changed:
            break
    order = {name: i for i, name in enumerate(names)}
    columns = {}
    for name in names:
        columns.setdefault(levels.get(name, 0), []).append(name)
    # Pinned rows place nodes at (row, column): pins define the horizontal order
    # on each row while the longest-path level becomes the column, so an input row
    # can sit above a merge row without two nodes sharing one cell.
    pinned = _pinned_rows(row_order, panel_nodes, names)
    if pinned:
        for name, row in pinned.items():
            members = columns.get(levels.get(name, 0), [])
            col = members.index(name) if name in members else 0
            panel_nodes[name]["at"] = [min(col, 12), min(row, 12)]
    width = max(len(column) for column in columns.values()) if columns else 1
    for column, members in columns.items():
        unpinned = [name for name in members if name not in pinned]
        offset = (width - len(members)) // 2
        for row, name in enumerate(sorted(unpinned, key=order.get)):
            panel_nodes[name]["at"] = [min(column, 12), min(row + offset, 12)]


def _pinned_rows(row_order, panel_nodes, names):
    """Map existing node names to an explicit row index from ``row_order``."""
    if not row_order:
        return {}
    pinned = {}
    for row, row_names in enumerate(row_order):
        for name in row_names:
            if name in panel_nodes and name not in pinned:
                pinned[name] = row
    return pinned


def _row_order_for(adapter, title, mode):
    """Explicit row grouping for a panel, with a bag_shared-specific input row.

    For the statistics panel, a shared-query variant keeps ``query`` to the left of
    ``shared_query`` on the same input row, so the extra ``query -> shared_query``
    edge is never mistaken for a branch. Absent a pin, deterministic order applies.
    """
    rows = PANEL_ROW_ORDER.get((adapter, title))
    if rows is None:
        return None
    rows = [list(row) for row in rows]
    if mode == "bag_shared":
        for row in rows:
            if "query" in row:
                index = row.index("query")
                if "shared_query" not in row:
                    row.insert(index + 1, "shared_query")
                break
    return rows


def _panel_graph(graph, members, panel_edges, panel_number, tag, title):
    """Build a normal graph object for one panel, keeping canonical node labels
    and each edge's ``source``/``locator`` exactly. The ``semantics`` block keeps
    the main mode/condition and records parent-graph and panel identity."""
    nodes, _ = graph_parts(graph)
    panel_nodes = {name: {"label": nodes[name]["label"],
                          "at": list(nodes[name].get("at", [0, 0]))}
                   for name in sorted(members)}
    edges = [{"from": e["from"], "to": e["to"],
              "source": e["source"], "locator": e["locator"]} for e in panel_edges]
    parent = graph.get("semantics") or {}
    _relayout(panel_nodes, edges, _row_order_for(parent.get("adapter"), title, parent.get("mode")))
    return {
        "layout": "compact",
        "title": title,
        "nodes": panel_nodes,
        "edges": edges,
        "semantics": {
            **{key: parent[key] for key in ("adapter", "main_condition", "mode", "contract_sha256")
               if key in parent},
            "panel": panel_number,
            "tag": tag,
            "parent_graph_sha256": _graph_sha256(graph),
        },
    }


def _validate_panel_graph(panel):
    """Ensure the panel is a renderable graph (same checks as the canonical graph)."""
    graph_parts(panel)


# ---------------------------------------------------------------------------
# Panel group derivation
# ---------------------------------------------------------------------------

def _group_by_sinks(nodes, edges, panels):
    """Assign each real edge to the panel that owns its ``to`` (sink) node.

    Bridges (edge ``from`` nodes outside the panel) are added as members; shared
    bridges stay at the same id/label. Every edge lands in exactly one panel.
    """
    owner = {}
    for index, (_title, sinks) in enumerate(panels):
        for name in sinks:
            if name not in nodes:
                raise ValueError("panel_role_unknown: %s" % name)
            if name in owner:
                raise ValueError("panel_role_shared: %s" % name)
            owner[name] = index
    groups = [{"nodes": set(sinks), "edges": []} for _title, sinks in panels]
    for edge in edges:
        index = owner.get(edge["to"])
        if index is None:
            raise ValueError("panel_edge_unassigned: %s -> %s" % (edge["from"], edge["to"]))
        groups[index]["nodes"].add(edge["from"])
        groups[index]["edges"].append(edge)
    return groups


def _structural_panels(nodes, edges):
    """Fallback split for graphs without a pinned adapter role table."""
    rank, _ = _dag_levels(nodes, edges)
    top = max(rank.values())
    if top < 2:
        return [("全部", tuple(nodes))]
    # Cut after the widest fan-out source and after the first multi-input sink.
    cut = max(1, top // 2)
    for name in nodes:
        incoming = sum(1 for edge in edges if edge["to"] == name)
        if incoming >= 2:
            cut = rank[name]
            break
    left = tuple(name for name in nodes if rank[name] < cut)
    right = tuple(name for name in nodes if rank[name] >= cut)
    return [("前半", left), ("后半", right)]


def derive_panels(graph, panels=None):
    """Return the ordered panel group for a canonical graph.

    ``panels`` overrides the default table with ``[(title, sink_node_ids), ...]``.
    For the audited adapter the four semantic panels are used; other graphs fall
    back to a two-way structural split. Whatever the grouping, the union of panel
    edges must equal the full graph's edge set exactly.
    """
    nodes, edges = graph_parts(graph)
    if not _connected(nodes, edges):
        raise ValueError("panel_graph_not_connected: fix the canonical graph before splitting")
    if panels is None:
        adapter = (graph.get("semantics") or {}).get("adapter")
        panels = ADAPTER_ROLE_PANELS.get(adapter) or _structural_panels(nodes, edges)
    panels = [(str(title), tuple(sinks)) for title, sinks in panels]
    if not panels or len(panels) > MAX_PANELS:
        raise ValueError("panel_group_size_invalid")
    groups = _group_by_sinks(nodes, edges, panels)
    covered = {name for group in groups for name in group["nodes"]}
    if covered != set(nodes):
        raise ValueError("panel_node_coverage_missing: %s" % sorted(set(nodes) - covered))
    return _materialize(graph, groups, panels)


def _materialize(graph, groups, panels_meta):
    specs = []
    for index, group in enumerate(groups):
        if not group["edges"]:
            raise ValueError("panel_edge_empty: panel %d" % (index + 1))
        tag = LETTERS[index] if index < len(LETTERS) else str(index + 1)
        title = panels_meta[index][0]
        members = set(group["nodes"])
        panel_graph = _panel_graph(graph, members, group["edges"], index + 1, tag, title)
        _validate_panel_graph(panel_graph)
        specs.append({
            "panel": index + 1,
            "tag": tag,
            "title": title,
            "graph": panel_graph,
            "nodes": sorted(members),
            "bridges": _bridges(members, groups),
            "edges": [{"from": e["from"], "to": e["to"],
                       "source": e["source"], "locator": e["locator"]}
                      for e in group["edges"]],
        })
    if _union_edges(specs) != _edge_partition(graph):
        raise ValueError("panel_edge_partition_not_exact")
    return {
        "schema_version": SCHEMA,
        "adapter": (graph.get("semantics") or {}).get("adapter"),
        "main_condition": (graph.get("semantics") or {}).get("main_condition"),
        "mode": (graph.get("semantics") or {}).get("mode"),
        "graph_sha256": _graph_sha256(graph),
        "panels": specs,
    }


def _union_edges(specs):
    union = []
    for spec in specs:
        union.extend((edge["from"], edge["to"]) for edge in spec["edges"])
    return sorted(union)


def _bridges(members, groups):
    """Nodes shared with another panel, i.e. cross-panel connectors."""
    counts = {}
    for group in groups:
        for name in group["nodes"]:
            counts[name] = counts.get(name, 0) + 1
    return sorted(name for name in members if counts.get(name, 0) > 1)


# ---------------------------------------------------------------------------
# Binding / verification
# ---------------------------------------------------------------------------

def canonical_panels(root, reference, read_reference=None):
    """Derive panels from the frozen evidence contract's canonical graph."""
    from .legacy import read_verified_file
    from .manuscript_semantics import expected
    read_reference = read_reference or read_verified_file
    spec = expected(root, reference)
    return {"group": derive_panels(spec["graph"]), "spec": spec}


def _normalized(panel_graph):
    """The full graph structure used for exact panel comparison."""
    nodes, edges = graph_parts(panel_graph)
    return {
        "layout": panel_graph.get("layout"),
        "nodes": {name: {"label": node["label"], "at": list(node["at"])}
                  for name, node in nodes.items()},
        "edges": sorted(({"from": e["from"], "to": e["to"],
                          "source": e["source"], "locator": e["locator"]} for e in edges),
                        key=lambda e: (e["from"], e["to"])),
    }


def verify_panel_graph(group, panel_graph, panel_number):
    """Require ``panel_graph`` to equal the derived canonical panel exactly.

    Comparison covers node ids + labels, geometry, and every edge's ``source`` and
    ``locator`` -- not just endpoint sets. A missing, duplicated or re-pointed
    edge, a changed bridge label/dimension, or a stale parent-hash is rejected.
    """
    if not isinstance(group, dict) or group.get("schema_version") != SCHEMA:
        raise ValueError("panel_group_invalid")
    panels = group.get("panels") or []
    match = next((p for p in panels if p.get("panel") == panel_number), None)
    if match is None:
        raise ValueError("panel_number_unknown: %s" % panel_number)
    semantics = panel_graph.get("semantics") or {}
    if semantics.get("panel") != panel_number or semantics.get("tag") != match["tag"]:
        raise ValueError("panel_identity_mismatch: panel %s" % panel_number)
    if semantics.get("parent_graph_sha256") != group.get("graph_sha256"):
        raise ValueError("panel_parent_hash_mismatch: panel %s" % panel_number)
    try:
        if _normalized(panel_graph) != _normalized(match["graph"]):
            raise ValueError("panel_graph_not_canonical: panel %s" % panel_number)
    except ValueError:
        raise
    except Exception as exc:  # malformed graph
        raise ValueError("panel_graph_invalid: panel %s" % panel_number) from exc
    return match


def load_contract(root, semantic_contract, read_reference=None):
    """Resolve and verify a frozen evidence contract from *either* form.

    Accepts a loaded dict (already read) or a ``{path, sha256}`` reference that is
    read via ``read_verified_file``. This is the single resolver every panel-mode
    decision (evidence, paid genrequest, formal gate) must use so the layout policy
    can never disagree between call sites.
    """
    if semantic_contract is None:
        return None
    if isinstance(semantic_contract, dict):
        if "path" in semantic_contract and "sha256" in semantic_contract and set(semantic_contract) <= {"path", "sha256"}:
            pass  # a reference, not a loaded contract
        else:
            return semantic_contract
    if not isinstance(semantic_contract, dict) or "path" not in semantic_contract or "sha256" not in semantic_contract:
        raise ValueError("panel_contract_reference_invalid")
    ref = {"path": semantic_contract["path"], "sha256": semantic_contract["sha256"]}
    from .manuscript_semantics import read_ref
    return json.loads(read_ref(root, ref))


def method_figure_layout(contract):
    """Return the explicit layout policy (``panels`` or ``single``).

    The frozen contract carries ``method_figure_layout``; an absent key means the
    legacy single-image route. Only the audited adapter has a pinned panel table.
    """
    if not isinstance(contract, dict):
        return "single"
    layout = contract.get("method_figure_layout", "single")
    if layout not in ("panels", "single"):
        raise ValueError("method_figure_layout_invalid")
    if layout == "panels" and str(contract.get("adapter", "")) not in ADAPTER_ROLE_PANELS:
        raise ValueError("panel_layout_adapter_unsupported")
    return layout


def panel_mode_enabled(root, semantic_contract, read_reference=None):
    """True only when the frozen contract explicitly opts into panel mode."""
    contract = load_contract(root, semantic_contract, read_reference)
    return method_figure_layout(contract) == "panels"
