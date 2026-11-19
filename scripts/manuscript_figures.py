"""Read-only manuscript figure preflight and editable SVG rendering."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pathoreason.legacy import _checked_path
from pathoreason.manuscript_diagram import render_diagram
from pathoreason.manuscript_figures import check_figures
from pathoreason.settings import settings
from pathoreason.study_io import workspace
from pathoreason.manuscript_semantics import contract_ref, expected
from pathoreason.service import Service


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check")
    check.add_argument("--project", required=True)
    check.add_argument("--manuscript", required=True)
    check.add_argument("--manifest", required=True)
    diagram = commands.add_parser("diagram")
    diagram.add_argument("--graph", type=Path, required=True)
    diagram.add_argument("--svg", type=Path, required=True)
    diagram.add_argument("--enable-svg-generation", action="store_true")
    evidence = commands.add_parser("evidence")
    evidence.add_argument("--project", required=True)
    evidence.add_argument("--output", required=True)
    genreq = commands.add_parser("genrequest")
    genreq.add_argument("--project", required=True)
    genreq.add_argument("--graph", required=True)
    genreq.add_argument("--output", required=True)
    genreq.add_argument("--style", default=None, help='JSON object of enumerated style keys')
    genreq.add_argument("--focus", default=None, help='JSON array of canonical node ids')
    panels = commands.add_parser("panels")
    panels.add_argument("--project", required=True)
    panels.add_argument("--output", required=True,
                        help="new project-relative directory for the deterministic panel group + one request per panel")
    panels.add_argument("--style", default=None, help='JSON object of enumerated style keys')
    panels.add_argument("--focus", default=None, help='JSON array of canonical node ids')
    numeric = commands.add_parser("numeric")
    numeric.add_argument("--project", required=True)
    numeric.add_argument("--manuscript", required=True, help="project-relative draft path")
    numeric.add_argument("--caption", default=None, help="optional project-relative caption file")
    args = parser.parse_args()
    try:
        if args.command == "diagram":
            if not args.enable_svg_generation:
                raise ValueError("svg_generation_requires_explicit_opt_in: pass --enable-svg-generation after user enablement")
            result = render_diagram(json.loads(args.graph.read_text(encoding="utf-8")))
            with args.svg.open("xb") as stream:
                stream.write(result)
            print(json.dumps({"status":"rendered","svg":str(args.svg)},ensure_ascii=False))
            return 0
        service = Service()
        root = workspace(args.project, settings(),service.store)
        reference = contract_ref(service,args.project)
        if args.command == "evidence":
            if not reference:
                raise ValueError("semantic_contract_not_enrolled")
            report = expected(root,reference)
            from pathoreason.study_io import output_dir
            destination = output_dir(root,args.output)
            for name,value in (("graph.json",report["graph"]),("binding.json",{
                "semantic_contract":reference,"source_refs":report["source_refs"],
                "main_condition":report["main_condition"],"mode":report["mode"]})):
                (destination/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+"\n")
            for name,value in (("method.md",report["blocks"]["method"]),("results.md",report["blocks"]["results"]),
                               ("caption.md",report["caption"])):
                (destination/name).write_text(value+"\n")
            derived=report.get("derived",[])
            (destination/"derived.json").write_text(json.dumps(derived,ensure_ascii=False,indent=2)+"\n")
            (destination/"derived.md").write_text(
                ("<!-- 派生句（verbatim，按需粘贴到结果段落） -->\n"
                 + "\n\n".join("- "+claim["text"] for claim in derived) + "\n"
                 if derived else ""))
            print(json.dumps({"status":"prepared","path":args.output,"main_condition":report["main_condition"],
                              "mode":report["mode"],"semantic_contract":reference,
                              "derived_claims":len(derived)},ensure_ascii=False))
            return 0
        if args.command == "genrequest":
            from hashlib import sha256
            from pathoreason.manuscript_generation import build_generation_request
            graph_path = _checked_path(root, args.graph)
            blueprint = {"path": args.graph, "sha256": sha256(graph_path.read_bytes()).hexdigest()}
            style = json.loads(args.style) if args.style else None
            focus = json.loads(args.focus) if args.focus else None
            body = build_generation_request(root, blueprint, style=style, focus=focus, reference=reference)
            destination = output_dir(root, args.output)
            (destination / "request.json").write_text(
                json.dumps(body, ensure_ascii=False, indent=2) + "\n")
            print(json.dumps({"status": "prepared",
                              "request": args.output.rstrip('/') + "/request.json"},
                             ensure_ascii=False))
            return 0
        if args.command == "panels":
            if not reference:
                raise ValueError("semantic_contract_not_enrolled")
            out = _panels(root, reference, args.output, args.style, args.focus)
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if args.command == "numeric":
            from pathoreason.manuscript_derived import check_places
            from pathoreason.manuscript_semantics import _raw_round_values
            if not reference:
                raise ValueError("semantic_contract_not_enrolled")
            report = expected(root, reference)
            contract = json.loads(_checked_path(root, reference["path"]).read_bytes())
            round_values = _raw_round_values(root, contract, report)
            draft = _checked_path(root, args.manuscript).read_bytes()
            caption = (report["caption"] if args.caption is None
                       else _checked_path(root, args.caption).read_text(encoding="utf-8-sig"))
            result = check_places(report["derived"], draft, round_values, caption)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            # A blocked precheck must fail the command so a caller cannot mistake
            # a located finding for a pass (text is checked even when figures block).
            return 0 if result["status"] == "passed" else 1
        draft = _checked_path(root, args.manuscript).read_bytes()
        manifest = json.loads(_checked_path(root, args.manifest).read_bytes())
        # Bind the host key's data_root the same way the application gate does, so a
        # real CLI check verifies the signed visual review instead of failing with
        # visual_review_host_key_unavailable. The key itself is never read or passed
        # by the drafting agent; only the configured data_root location is forwarded.
        review_scope = {"data_root": settings()["data_root"], "project_id": args.project}
        report = check_figures(root, args.manuscript, draft, manifest,
                               semantic_contract=reference, review_scope=review_scope)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(json.dumps({"status":"blocked","error":str(exc)},ensure_ascii=False))
        return 1


def _panels(root, reference, output, style, focus):
    """Write the deterministic panel group + one host-rendered request per panel.

    Layout is fixed by the frozen contract: no panel number, node or edge can be
    added by the caller. Each panel request binds its own panel graph (first in
    ``sources``) followed by the frozen contract's source files, and each panel
    also gets a ``caption.md`` and an index entry so the paid call, visual review
    and gate all read the same paths. This only prepares reviewable inputs; the
    paid call still goes through study_io.py image, which re-verifies each panel.
    """
    from pathlib import Path
    from pathoreason.study_io import output_dir
    from pathoreason.manuscript_panels import canonical_panels, method_figure_layout, load_contract
    from pathoreason.manuscript_generation import build_generation_request
    from hashlib import sha256
    contract = load_contract(root, reference)
    destination = output_dir(root, output)
    report = canonical_panels(root, reference)
    group = report["group"]
    frozen_sources = [item["path"] for item in report["spec"]["source_refs"]]
    (destination / "panels.json").write_text(json.dumps(group, ensure_ascii=False, indent=2) + "\n")
    panel_mode = method_figure_layout(contract) == "panels"
    panels = []
    for spec in group["panels"]:
        folder = destination / ("panel-%d%s" % (spec["panel"], spec["tag"]))
        folder.mkdir()
        graph_path = folder / "graph.json"
        graph_path.write_text(json.dumps(spec["graph"], ensure_ascii=False, indent=2) + "\n")
        graph_rel = (Path(output) / folder.name / "graph.json").as_posix()
        blueprint = {"path": graph_rel, "sha256": sha256(graph_path.read_bytes()).hexdigest()}
        panel = {"panel": spec["panel"], "tag": spec["tag"],
                 "parent_graph_sha256": group["graph_sha256"]}
        sources = [graph_rel, *frozen_sources]
        built = build_generation_request(root, blueprint, style=json.loads(style) if style else None,
                                         focus=json.loads(focus) if focus else None,
                                         sources=sources, reference=reference)
        built["panel"] = panel
        (folder / "request.json").write_text(json.dumps(built, ensure_ascii=False, indent=2) + "\n")
        caption = "图 1%s. 方法面板 %s。" % (spec["tag"], spec["title"])
        (folder / "caption.md").write_text(caption + "\n")
        panels.append({"panel": spec["panel"], "tag": spec["tag"], "title": spec["title"],
                       "graph": graph_rel,
                       "caption": (Path(output) / folder.name / "caption.md").as_posix(),
                       "request": (Path(output) / folder.name / "request.json").as_posix()})
    return {"status": "prepared", "panel_mode": panel_mode,
            "graph_sha256": group["graph_sha256"], "panels": panels}


if __name__ == "__main__":
    raise SystemExit(main())
