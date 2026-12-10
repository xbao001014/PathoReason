"""Preview typed research routing; no data mutation, training, or approval."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from pathoreason.research_tasks import ResearchTaskIntent, route_catalog, resolve_research_task


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--catalog', action='store_true')
    mode.add_argument('--schema', action='store_true', help='Show the accepted research intent JSON schema')
    args = parser.parse_args()
    value = (ResearchTaskIntent.model_json_schema() if args.schema else
             route_catalog() if args.catalog else resolve_research_task(json.load(sys.stdin)))
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
