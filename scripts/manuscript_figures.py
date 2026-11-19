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
            print(json.dumps({"status":"prepared","path":args.output,"main_condition":report["main_condition"],
                              "mode":report["mode"],"semantic_contract":reference},ensure_ascii=False))
            return 0
        draft = _checked_path(root, args.manuscript).read_bytes()
        manifest = json.loads(_checked_path(root, args.manifest).read_bytes())
        report = check_figures(root, args.manuscript, draft, manifest, semantic_contract=reference)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(json.dumps({"status":"blocked","error":str(exc)},ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
