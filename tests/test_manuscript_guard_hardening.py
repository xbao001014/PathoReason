from decimal import Decimal
import csv
import io

import pytest

from test_manuscript_semantics import packet  # noqa: F401
from pathoreason.manuscript_derived import (
    check_derived, compute_claim, extract_percentages, generate_derived_claims,
    parse_cn_number,
)
from pathoreason.manuscript_generation import (
    blueprint_semantics, build_brief, build_generation_request,
    check_generation_request,
)


# ---------------------------------------------------------------------------
# Chinese numeral parsing and percentage extraction
# ---------------------------------------------------------------------------

def test_parse_chinese_decimals():
    assert parse_cn_number("三点八四") == Decimal("3.84")
    assert parse_cn_number("五点九七") == Decimal("5.97")
    assert parse_cn_number("一点八三") == Decimal("1.83")
    assert parse_cn_number("三点一四") == Decimal("3.14")
    assert parse_cn_number("五") == Decimal("5")
    assert parse_cn_number("十二") == Decimal("12")
    assert parse_cn_number("二十") == Decimal("20")
    assert parse_cn_number("一百二十三") == Decimal("123")


def test_extract_chinese_and_arabic_percentages():
    text = "百分之三点八四与5.97%和百分之五点九七"
    values = [item[0] for item in extract_percentages(text)]
    assert Decimal("3.84") in values
    assert Decimal("5.97") in values
    assert values.count(Decimal("5.97")) == 2


# ---------------------------------------------------------------------------
# Derived claims from raw result rows
# ---------------------------------------------------------------------------

RAW_CSV = (
    "round,condition,mode,rmse\n"
    "A,raw,raw,0.1686266394865589\n"
    "A,removal,scaled_removal,0.16271539612572736\n"
    "A,instance,instance,0.15974479428280977\n"
    "A,shared,bag_shared,0.15791882\n"
    "B,raw,raw,0.16611439111682186\n"
    "B,removal,scaled_removal,0.16126181180728247\n"
    "B,shared,bag_shared,0.15634834\n"
    "B,instance,instance,0.15619483936847814\n"
)


def _raw_keyed():
    rows = list(csv.DictReader(io.StringIO(RAW_CSV)))
    keyed = []
    raw_rows = {}
    for row in rows:
        keyed.append({"round": row["round"], "condition": row["condition"],
                      "values": {"rmse": format(Decimal(row["rmse"]), ".8f")}})
        raw_rows[(row["round"], row["condition"])] = {"rmse": Decimal(row["rmse"])}
    return keyed, raw_rows


def _round_values():
    return {
        "A": {
            "raw": {"rmse": Decimal("0.1686266394865589")},
            "removal": {"rmse": Decimal("0.16271539612572736")},
            "instance": {"rmse": Decimal("0.15974479428280977")},
            "shared": {"rmse": Decimal("0.15791882")},
        },
        "B": {
            "raw": {"rmse": Decimal("0.16611439111682186")},
            "removal": {"rmse": Decimal("0.16126181180728247")},
            "instance": {"rmse": Decimal("0.15619483936847814")},
            "shared": {"rmse": Decimal("0.15634834")},
        },
    }


_by_id = {
    "raw": {"id": "raw", "candidate_index": 0, "mode": "raw"},
    "removal": {"id": "removal", "candidate_index": 1, "mode": "scaled_removal"},
    "shared": {"id": "shared", "candidate_index": 2, "mode": "bag_shared"},
    "instance": {"id": "instance", "candidate_index": 3, "mode": "instance"},
}


def test_correct_derived_values_from_raw():
    keyed, raw_rows = _raw_keyed()
    claims = generate_derived_claims(_by_id, "instance", ["rmse"], keyed, raw_rows)
    removal = next(c for c in claims if c["baseline"] == "removal")
    raw = next(c for c in claims if c["baseline"] == "raw")
    assert removal["text"].count("A 轮 1.83%") == 1
    assert removal["text"].count("B 轮 3.14%") == 1
    assert raw["text"].count("A 轮 5.27%") == 1
    assert raw["text"].count("B 轮 5.97%") == 1


def test_display_rounding_is_not_used_to_derive():
    # 0.16862664 (8dp display) would give a different reduction than the raw value.
    display = Decimal("0.16862664")
    raw = Decimal("0.1686266394865589")
    assert display != raw
    assert (raw - Decimal("0.15974479428280977")) / raw * 100 != \
        (display - Decimal("0.15974479")) / display * 100


def _claims():
    keyed, raw_rows = _raw_keyed()
    return generate_derived_claims(_by_id, "instance", ["rmse"], keyed, raw_rows)


def test_correct_prose_passes():
    claims = _claims()
    text = "主候选 instance 相对 removal 的 rmse 降低为 A 轮 1.83%、B 轮 3.14%（分母：removal）。"
    result = check_derived(claims, text, _round_values())
    assert result["mentions"] == 2


def test_wrong_chinese_percentage_blocked():
    claims = _claims()
    # A-round removal-denominator value is 1.83%, not 5.27%; the mismatched value
    # in the body is not inside any canonical claim sentence.
    text = "主候选 instance 相对 removal 的 rmse 降低为 A 轮 5.27%、B 轮 3.14%（分母：removal）。"
    with pytest.raises(ValueError, match="derived_unregistered_percentage"):
        check_derived(claims, text, _round_values())


def test_round_swapped_is_blocked():
    claims = _claims()
    removal = next(c for c in claims if c["baseline"] == "removal")
    # Produce a body sentence that is not byte-identical to any canonical claim.
    text = removal["text"].replace("B 轮 3.14%", "B 轮 1.83%")
    with pytest.raises(ValueError, match="derived_unregistered_percentage"):
        check_derived(claims, text, _round_values())


def test_metric_swap_is_blocked():
    keyed, raw_rows = _raw_keyed()
    claims = generate_derived_claims(_by_id, "instance", ["rmse"], keyed, raw_rows)
    claims[0]["metric"] = "mae"
    with pytest.raises(ValueError, match="derived_claim_metric_missing"):
        check_derived(claims, claims[0]["text"], _round_values())


def test_unregistered_percentage_blocked():
    claims = _claims()
    text = "与既有方法的比较为百分之十二点三。"
    with pytest.raises(ValueError, match="derived_unregistered_percentage"):
        check_derived(claims, text, _round_values())


def test_generic_words_do_not_over_trigger():
    claims = _claims()
    text = "本任务为样本级多样本回归，纳入多例病例和 1536 维实例表示，未报告任何百分比。"
    result = check_derived(claims, text, _round_values())
    assert result["mentions"] == 0


# ---------------------------------------------------------------------------
# Blueprint -> generation request validation
# ---------------------------------------------------------------------------

def _put_graph(packet_obj):
    root, _, spec, _, _, put, _ = packet_obj
    return put("manuscript/graph.json", spec["graph"])


def test_generation_request_bound_to_canonical(packet):
    root, _, spec, _, _, _, _ = packet
    ref = _put_graph(packet)
    body = build_generation_request(root, ref, style={"palette": "journal", "layout": "compact"})
    checked = check_generation_request(root, body)
    assert checked["variant"] == "instance"


def test_generation_request_rejects_arbitrary_free_style_string(packet):
    root, _, spec, _, _, _, _ = packet
    ref = _put_graph(packet)
    # A free-form style string (Chinese rewiring) must be rejected as an invalid style.
    with pytest.raises(ValueError, match="generation_style_invalid"):
        build_generation_request(root, ref, style="将Q连接至K，再将K连接至V。")


def test_generation_request_rejects_style_edge_rewriting(packet):
    root, _, spec, _, _, _, _ = packet
    ref = _put_graph(packet)
    # Even a well-formed style object cannot smuggle a wiring sentence.
    with pytest.raises(ValueError, match="generation_style_invalid"):
        build_generation_request(root, ref, style={"palette": "default",
                                                   "extra": "将加法节点直接连到最终输出。"})


def test_generation_request_rejects_missing_blueprint(packet):
    root, _, spec, _, _, _, _ = packet
    body = {"prompt": build_brief(spec["graph"]),
            "style": {},
            "semantics": blueprint_semantics(spec["graph"]), "sources": []}
    with pytest.raises(ValueError, match="generation_blueprint_binding_required"):
        check_generation_request(root, body)


def test_generation_request_rejects_self_reported_semantics_mismatch(packet):
    root, _, spec, _, _, _, _ = packet
    ref = _put_graph(packet)
    brief = build_brief(spec["graph"])
    wrong = blueprint_semantics(spec["graph"])
    wrong["edges"].reverse()
    body = {"prompt": brief, "style": {}, "semantics": wrong, "blueprint": ref, "sources": [ref["path"]]}
    with pytest.raises(ValueError, match="generation_semantics_mismatch"):
        check_generation_request(root, body)


def test_generation_request_rejects_prompt_not_host_rendered(packet):
    root, _, spec, _, _, _, _ = packet
    ref = _put_graph(packet)
    body = build_generation_request(root, ref, style={"palette": "default"})
    # Any tampered prompt byte that differs from the host render is rejected verbatim.
    body["prompt"] = body["prompt"].replace("结构语义", "结构语义（可自行增删连线）", 1)
    with pytest.raises(ValueError, match="generation_prompt_not_bound"):
        check_generation_request(root, body)


def test_generation_request_rejects_non_canonical_blueprint(packet):
    root, ref, spec, _, _, put, contract = packet
    # Tamper the bound graph so it differs from the canonical execution graph.
    import json as _json
    graph = _json.loads(_json.dumps(spec["graph"]))
    graph["edges"] = [e for e in graph["edges"] if (e["from"], e["to"]) != ("encode", "pool")]
    tampered = put("manuscript/tampered-graph.json", graph)
    body = build_generation_request(root, tampered, style={"palette": "default"})
    with pytest.raises(ValueError, match="generation_blueprint_not_canonical"):
        check_generation_request(root, body, reference=ref)


def test_style_preset_is_rendered_deterministically(packet):
    root, _, spec, _, _, _, _ = packet
    ref = _put_graph(packet)
    body = build_generation_request(root, ref, style={"palette": "journal", "background": "white"})
    assert "期刊三色语义配色" in body["prompt"]
    assert check_generation_request(root, body)["variant"] == "instance"


def test_generation_request_survives_json_roundtrip(packet):
    import json as _json
    root, _, spec, _, _, _, _ = packet
    ref = _put_graph(packet)
    body = build_generation_request(root, ref, style={"palette": "muted"})
    # The real request file is JSON-serialized and re-read; edges must stay as
    # list-of-lists so semantics comparison does not break on tuple->list.
    serialized = _json.loads(_json.dumps(body))
    assert check_generation_request(root, serialized)["variant"] == "instance"


def test_generation_focus_must_reference_canonical_nodes(packet):
    root, _, spec, _, _, _, _ = packet
    ref = _put_graph(packet)
    body = build_generation_request(root, ref, focus=["query", "add"])
    assert check_generation_request(root, body)["variant"] == "instance"
    with pytest.raises(ValueError, match="generation_focus_invalid"):
        build_generation_request(root, ref, focus=["not_a_node"])
    # A focus never alters connectivity: an edge id is not a valid focus node.
    with pytest.raises(ValueError, match="generation_focus_invalid"):
        build_generation_request(root, ref, focus=["query->numerator"])
