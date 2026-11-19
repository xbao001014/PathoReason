from hashlib import sha256
import json
from xml.etree import ElementTree as ET

import pytest

from pathoreason.manuscript_diagram import render_diagram, verify_diagram
from pathoreason.manuscript_figures import SCHEMA, check_figures


def candidate(root):
    source = root/"recipe.json"
    source.write_text('{"model": "synthetic"}')
    graph = {
        "nodes": {
            "input":{"at":[0,1],"label":"Input"},
            "context":{"at":[1,0],"label":"Context"},
            "add":{"at":[2,1],"label":"Add"},
        },
        "edges": [{"from":a,"to":b,"source":"recipe.json","locator":"model"}
                  for a,b in (("input","context"),("context","add"),("input","add"))],
    }
    (root/"graph.json").write_text(json.dumps(graph))
    (root/"paper").mkdir()
    image = root/"figure.svg"
    image.write_bytes(render_diagram(graph))
    digest = lambda p:sha256((root/p).read_bytes()).hexdigest()
    manifest = {"schema_version":SCHEMA,"artifact_ids":["art_diagram"],"figures":[{
        "artifact_id":"art_diagram","figure_number":"1","kind":"diagram",
        "file":"figure.svg","caption":"Figure 1. Sourced graph.","sha256":digest("figure.svg"),
        "diagram":{"path":"graph.json","sha256":digest("graph.json")},
        "sources":[{"path":"recipe.json","sha256":digest("recipe.json")}],
    }]}
    body = b"Text.\n\n![Model diagram](../figure.svg)\n\n**Figure 1.** Sourced graph.\n"
    return graph, manifest, body


@pytest.mark.parametrize(("old","new","error"),[
    (b"![Model diagram](../figure.svg)\n\n",b"","figure_image_link_count"),
    (b"../figure.svg",b"../different.svg","figure_image_link_count"),
    (b"Sourced graph.",b"Changed caption.","figure_caption_not_adjacent"),
    (b"\n\n**Figure 1.",b"\n\nOther paragraph.\n\n**Figure 1.","figure_caption_not_adjacent"),
    (b"Text.",b"![Outside](https://example.org/image.svg)","figure_image_not_local"),
    (b"Text.",b"\x60\x60\x60md\n![Model diagram](../figure.svg)\n\x60\x60\x60",""),  # ignored in code
])
def test_body_link_and_caption(tmp_path,old,new,error):
    _,manifest,body=candidate(tmp_path)
    body=body.replace(old,new)
    if error:
        with pytest.raises(ValueError,match=error):
            check_figures(tmp_path,"paper/draft.md",body,manifest)
    else:
        assert check_figures(tmp_path,"paper/draft.md",body,manifest)["status"]=="passed"


def test_registered_file_and_source_versions(tmp_path):
    _,manifest,body=candidate(tmp_path)
    row=manifest["figures"][0]
    registry={"art_diagram":("figure.svg",row["sha256"])}
    report=check_figures(tmp_path,"paper/draft.md",body,manifest,registry)
    assert report["figures"][0]["diagram_edges"]==3
    with pytest.raises(ValueError,match="figure_registered_file_mismatch"):
        check_figures(tmp_path,"paper/draft.md",body,manifest,{"art_diagram":("other.svg",row["sha256"])})
    (tmp_path/"recipe.json").write_text("changed")
    with pytest.raises(ValueError,match="figure_source_changed_or_missing"):
        check_figures(tmp_path,"paper/draft.md",body,manifest,registry)


@pytest.mark.parametrize("damage",["hidden","head_removed","wrong_endpoint"])
def test_checks_actual_svg_geometry(tmp_path,damage):
    graph,manifest,body=candidate(tmp_path)
    image=tmp_path/"figure.svg"
    svg=ET.parse(image)
    arrow=next(g for g in svg.getroot() if g.get("id")=="edge_input__add")
    shaft,head=arrow[1],arrow[2]
    if damage=="hidden":
        shaft.set("opacity","0")
    elif damage=="head_removed":
        arrow.remove(head)
    else:
        head.set("points","0,0 2,4 4,2")
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    svg.write(image,encoding="utf-8",xml_declaration=True)
    manifest["figures"][0]["sha256"]=sha256(image.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match="diagram_svg_mismatch"):
        check_figures(tmp_path,"paper/draft.md",body,manifest)


def test_svg_routing_has_visible_head_at_intended_port(tmp_path):
    graph,_,_=candidate(tmp_path)
    svg=render_diagram(graph)
    root=ET.fromstring(svg)
    groups={el.get("id"):el for el in root}
    src=groups["node_input"][0].attrib
    dst=groups["node_add"][0].attrib
    bypass=groups["edge_input__add"]
    assert bypass[1].get("stroke")=="#243950"
    assert int(bypass[1].get("points").split()[0].split(",")[0]) == int(src["x"])+int(src["width"])
    assert int(bypass[2].get("points").split()[0].split(",")[0]) == int(dst["x"])
    assert verify_diagram(svg,graph)==3


def test_compact_layout_collapses_unused_columns(tmp_path):
    graph,_,_=candidate(tmp_path)
    graph["nodes"]["add"]["at"]=[7,1]
    standard=ET.fromstring(render_diagram(graph))
    graph["layout"]="compact"
    compact_svg=render_diagram(graph)
    compact=ET.fromstring(compact_svg)
    assert int(compact.get("viewBox").split()[2]) < int(standard.get("viewBox").split()[2]) / 2
    assert verify_diagram(compact_svg,graph)==3
