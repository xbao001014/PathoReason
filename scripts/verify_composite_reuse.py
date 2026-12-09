"""Compare an explicitly preserved panel with its actual composite region."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.manuscript_composite import verify_component


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True)
    parser.add_argument('--target', required=True)
    parser.add_argument('--source-box', nargs=4, type=int, required=True,
                        metavar=('LEFT', 'TOP', 'RIGHT', 'BOTTOM'))
    parser.add_argument('--target-box', nargs=4, type=int, required=True,
                        metavar=('LEFT', 'TOP', 'RIGHT', 'BOTTOM'))
    parser.add_argument('--resample', choices=('lanczos', 'nearest', 'bicubic'), default='lanczos')
    args = parser.parse_args()
    try:
        result = verify_component(args.source, args.target, args.source_box,
                                  args.target_box, args.resample)
    except (OSError, ValueError) as exc:
        print(json.dumps({'status': 'error', 'error': str(exc)}))
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result['status'] == 'matched' else 1


if __name__ == '__main__':
    raise SystemExit(main())
