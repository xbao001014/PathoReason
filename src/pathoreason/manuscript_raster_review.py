"""Bind a visual assessment to original raster bytes and a source-bound blueprint."""
import json
import struct
from .manuscript_diagram import graph_parts


def image_size(blob):
    if blob.startswith(b"\x89PNG\r\n\x1a\n") and len(blob) >= 33 and blob[12:16] == b"IHDR":
        width,height = struct.unpack(">II",blob[16:24])
        if width > 0 and height > 0:
            return width,height
    if blob.startswith(b"\xff\xd8"):
        i=2
        while i+4 <= len(blob):
            if blob[i] != 255:
                break
            marker=blob[i+1]
            if marker in (0xd9,0xda):
                break
            if marker in (0xd8,0x01) or 0xd0 <= marker <= 0xd7:
                i+=2
                continue
            size=int.from_bytes(blob[i+2:i+4],"big")
            if size < 2 or i+2+size > len(blob):
                break
            if marker in (0xc0,0xc1,0xc2) and size >= 8:
                height,width=struct.unpack(">HH",blob[i+5:i+9])
                if width > 0 and height > 0:
                    return width,height
            i+=size+2
    raise ValueError("raster_method_format_invalid")


def check_raster(root, entry, blob, graph, read_reference):
    nodes,edges=graph_parts(graph)
    width,height=image_size(blob)
    digest=entry["sha256"]
    origin=entry.get("origin","generated")
    if origin not in ("generated","provided"):
        raise ValueError("raster_method_origin_invalid")
    if origin=="generated":
        generation=json.loads(read_reference(root,entry.get("generation"),"generation"))
        if generation.get("sha256")!=digest or generation.get("status") not in ("pending_review","reviewed"):
            raise ValueError("raster_generation_image_mismatch")
    review=json.loads(read_reference(root,entry.get("visual_review"),"visual_review"))
    if (review.get("schema_version")!="pathoreason.raster-method-review/1"
        or review.get("status")!="passed"
        or review.get("review_method") not in ("multimodal","human")
        or not str(review.get("reviewer","")).strip()):
        raise ValueError("raster_visual_review_required")
    if (review.get("image_sha256")!=digest or review.get("graph_sha256")!=entry["diagram"]["sha256"]
        or review.get("image_dimensions")!=[width,height]):
        raise ValueError("raster_visual_review_version_mismatch")
    observed_nodes=review.get("nodes")
    if not isinstance(observed_nodes,dict) or observed_nodes.keys()!=nodes.keys():
        raise ValueError("raster_visual_node_coverage")
    if any(not isinstance(value,dict) or value.get("status")!="passed" or not str(value.get("finding","")).strip()
           for value in observed_nodes.values()):
        raise ValueError("raster_visual_node_unresolved")
    observed_edges=review.get("edges")
    if not isinstance(observed_edges,list) or len(observed_edges)!=len(edges):
        raise ValueError("raster_visual_edge_coverage")
    wanted={(edge["from"],edge["to"]) for edge in edges}
    seen=set()
    for edge in observed_edges:
        if not isinstance(edge,dict):
            raise ValueError("raster_visual_edge_invalid")
        pair=edge.get("from"),edge.get("to")
        if pair not in wanted or pair in seen or edge.get("status")!="passed" or not str(edge.get("finding","")).strip():
            raise ValueError("raster_visual_edge_unresolved")
        seen.add(pair)
        for field in ("from_point","to_point"):
            point=edge.get(field)
            if (not isinstance(point,list) or len(point)!=2
                or any(type(v) is not int for v in point)
                or not 0 <= point[0] < width or not 0 <= point[1] < height):
                raise ValueError("raster_visual_endpoint_outside_image")
    if review.get("caption_status")!="passed":
        raise ValueError("raster_visual_caption_unresolved")
    # Coordinates and findings are supplied by the visual reviewer. This checker
    # binds their coverage and version; it does not infer arrows from image pixels.
    return len(edges)
