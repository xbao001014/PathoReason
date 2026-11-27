"""One executor fit unit with an explicitly bound train/validation CSV."""
import json
import os
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from input_bindings import resolve_split_input
from mil_unit_config import configuration, runtime_compatibility
from mil_gpu_pilot import execution_loader, precision_context


def main():
    manifest = json.loads(Path(os.environ['PATHOREASON_INPUT_MANIFEST']).read_text())
    split = resolve_split_input(manifest)
    params = manifest['parameters']
    output = Path(os.environ['PATHOREASON_OUTPUT_DIR'])
    device = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('PATHOREASON_DEVICE', 'cpu')
    # Input resolution is independent of model loading, GPU access and training.
    import mil_execution as mil
    runtime_compatibility()
    config = configuration(params, split['path'])
    config_path = output/'unit-config.json'
    config_path.write_text(json.dumps(config, indent=2))
    vendor = Path(__file__).resolve().parent/'vendor'
    report_path = output/'preflight-report.json'
    report = mil.preflight(str(config_path), vendor)
    report_path.write_text(json.dumps(report, indent=2))
    if report['status'] != 'passed':
        raise ValueError('MIL preflight failed')
    components = mil.prepare_training(str(config_path), vendor, str(report_path), device)
    train, val = mil.trainval_loaders(components)
    profile = manifest.get('execution_profile')
    if str(device).startswith('cuda') and profile is None:
        raise ValueError('gpu_pilot_frozen_profile_required')
    train = execution_loader(train, profile, device) if profile else mil.profile_train_loader(components, train, vendor, device)
    import torch
    epochs = []
    for epoch in range(1, params['num_epochs'] + 1):
        with precision_context(profile or {'precision':'fp32'}, device):
            loss, elapsed = mil.train_epoch(components, train, device, epoch)
        result = mil.validate_epoch(components, val, device)
        record = {'epoch': epoch, 'train_loss': loss, 'train_seconds': elapsed, 'validation': result}
        epochs.append(record)
        (output/f'epoch-{epoch}.json').write_text(json.dumps(record, default=str))
        torch.save({'model': components.model.state_dict()}, output/f'epoch-{epoch}.pt')
    (output/'metrics.json').write_text(json.dumps({'model_name': params['model_name'],
        'seed': params['seed'], 'split_input_id': split['id'], 'execution_profile': profile, 'epochs': epochs}, default=str))


if __name__ == '__main__':
    main()
