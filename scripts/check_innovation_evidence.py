"""Read-only offline checking, with no project, model or training side effects."""
import argparse,json,sys
from pathlib import Path
sys.dont_write_bytecode=True
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.innovation_evidence import InnovationEvidence,check_evidence


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence',type=Path)
    parser.add_argument('--proposal',type=Path,action='append',default=[])
    parser.add_argument('--schema',action='store_true')
    args=parser.parse_args()
    if args.schema:print(json.dumps(InnovationEvidence.model_json_schema(),ensure_ascii=False,indent=2));return
    if args.evidence is None:parser.error('--evidence is required')
    try:
        result=check_evidence(json.loads(args.evidence.read_text()),[json.loads(p.read_text()) for p in args.proposal])
    except (ValueError,OSError) as error:
        print(json.dumps({'structural_checks_passed':False,'error':str(error),'execution_authorized':False},ensure_ascii=False));raise SystemExit(2)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
