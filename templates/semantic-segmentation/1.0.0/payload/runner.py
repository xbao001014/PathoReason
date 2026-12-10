"""Task-local semantic segmentation entrypoint for the shared controlled worker."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from segmentation_execution import preflight,run


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('operation',choices=['preflight','train'])
    parser.add_argument('--config')
    parser.add_argument('--phase',choices=['fit','evaluate'],default='fit')
    parser.add_argument('--report')
    args=parser.parse_args()
    if args.operation=='preflight':
        report=preflight()
        if args.report:
            with open(args.report,'x',encoding='utf-8') as f:json.dump(report,f,indent=2)
        else:print(json.dumps(report))
        return
    if not os.environ.get('PATHOREASON_INPUT_MANIFEST') or not os.environ.get('PATHOREASON_OUTPUT_DIR'):
        raise ValueError('controlled_training_worker_required')
    if not args.config:raise ValueError('config_input_required')
    binding=json.loads(Path(os.environ['PATHOREASON_INPUT_MANIFEST']).read_text())
    if binding.get('phase')!=args.phase:raise ValueError('segmentation_unit_phase_mismatch')
    dependencies=binding.get('dependencies',[])
    allowed={str(Path(f['path']).resolve()) for f in binding['files']+dependencies}
    def registered(path):
        p=Path(path).resolve()
        if str(p) not in allowed:raise ValueError('segmentation_input_not_registered')
        return p
    cfg=json.loads(registered(args.config).read_text())
    data=json.loads(registered(cfg['dataset_manifest']).read_text())
    for row in data['tiles']:
        registered(row['image_path']);registered(row.get('mask_path') or row['annotation_path'])
    checkpoint=None
    if args.phase=='evaluate':
        if cfg.get('checkpoint_unit_id'):
            matches=[d for d in dependencies if d['unit_id']==cfg['checkpoint_unit_id'] and d['name']=='checkpoint.pt']
            if len(matches)!=1:raise ValueError('segmentation_checkpoint_dependency_required')
            checkpoint=registered(matches[0]['path'])
        else:checkpoint=registered(cfg['checkpoint'])
    run(args.config,os.environ['PATHOREASON_OUTPUT_DIR'],args.phase,checkpoint_path=checkpoint)


if __name__=='__main__':main()
