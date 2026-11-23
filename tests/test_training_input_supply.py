import fcntl
import os
from pathlib import Path

import pytest

from pathoreason import training_input_supply
from pathoreason.training_contracts import TrainingPlan
from pathoreason.training_files import file_digest, input_identity
from pathoreason.training_input_supply import InputPageCache
from test_p1_service import fixture
from test_training_executor import approve, budget, environment, setup_plan, wait


@pytest.fixture
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(training_input_supply, '_MIN_BYTES', 1)
    monkeypatch.setattr(training_input_supply, 'available_cache_bytes', lambda: 1024)
    result = InputPageCache()
    result.lock_path = tmp_path / 'preload.lock'
    return result


def test_preload_only_once_per_verified_identity(cache, tmp_path):
    feature = tmp_path / 'feature'
    feature.write_bytes(b'synthetic')
    files = {str(feature): input_identity(feature)}
    receipt = cache.prepare(files, lambda: 60)
    assert receipt['status'] == 'preloaded'
    assert receipt['preload_bytes'] == len(b'synthetic')
    again = cache.prepare(files, lambda: 60)
    assert again['status'] == 'already_read'
    assert again['preload_bytes'] == 0
    feature.write_bytes(b'mutated')
    assert cache.prepare({str(feature): input_identity(feature)}, lambda: 60)['status'] == 'preloaded'


def test_preload_keeps_budget_pressure_and_verified_identity_guards(cache, tmp_path, monkeypatch):
    feature = tmp_path / 'feature'
    feature.write_bytes(b'approved')
    files = {str(feature): input_identity(feature)}
    assert cache.prepare(files, lambda: 1)['status'] == 'short_budget'
    with open(cache.lock_path, 'wb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert cache.prepare(files, lambda: 60)['status'] == 'concurrent_preload'
    monkeypatch.setattr(training_input_supply, 'available_cache_bytes', lambda: 0)
    assert cache.prepare(files, lambda: 60)['status'] == 'cache_capacity'
    monkeypatch.setattr(training_input_supply, 'available_cache_bytes', lambda: 1024)
    def stop():
        raise InterruptedError('training_stop_requested')
    with pytest.raises(InterruptedError, match='training_stop_requested'):
        cache.prepare(files, stop)
    feature.write_bytes(b'new bytes')
    with pytest.raises(ValueError, match='training_input_changed'):
        cache.prepare(files, lambda: 60)


def test_large_input_preloads_up_to_available_capacity(cache, tmp_path, monkeypatch):
    path = tmp_path / 'feature'
    path.write_bytes(b'x' * 20)
    monkeypatch.setattr(training_input_supply, 'available_cache_bytes', lambda: 12)
    receipt = cache.prepare({str(path): input_identity(path)}, lambda: 60)
    assert receipt['status'] == 'capacity_limit'
    assert receipt['preload_bytes'] == 12
    assert receipt['preload_files'] == 0


def test_default_preload_in_dispatched_controller_keeps_original_inputs(fixture, environment):
    script = '''
import json, os
from pathlib import Path
manifest = json.loads(Path(os.environ['PATHOREASON_INPUT_MANIFEST']).read_text())
feature, = manifest['files']
with open(feature['path'], 'rb') as stream:
    assert stream.read(8) == b'baseline'
output = Path(os.environ['PATHOREASON_OUTPUT_DIR'])
for name in ('checkpoint.json', 'result.json'):
    (output / name).write_text(feature['path'])
'''
    s, runtime, study, cid, _, _, plan, tool, _ = setup_plan(fixture, environment, script)
    path = Path(study.workspace) / 'feature.bin'
    with path.open('wb') as stream:
        stream.write(b'baseline')
        os.posix_fallocate(stream.fileno(), 0, 128 * 1024**2)
    raw = tool.plan.model_dump()
    raw['input_verification'] = 'sha256_cached'
    raw['inputs'] = [{'id': 'feature', 'path': str(path), 'sha256': file_digest(path),
                      'role': 'development', 'subject_id': 'synthetic', 'prior_test_exposures': 0}]
    for unit in raw['units']:
        unit['input_ids'] = ['feature']
    revised = tool.model_copy(update={'experiment_id': plan.id, 'expected_revision': plan.revision,
                                      'plan': TrainingPlan.model_validate(raw)})
    prepared = s.training.prepare(study.project_id, cid, revised, {'kind': 'fixture'})
    approve(s, cid, prepared, budget(wall=180, unit=60))
    result = wait(s, plan.id, study.project_id)
    assert result.status == 'completed', result.model_dump()
    assert result.scope_digest == prepared.scope_digest and not runtime.calls
    first, second = [attempt['launch_spec']['input_supply'] for attempt in result.attempts]
    assert first['status'] == 'preloaded' and first['preload_bytes'] == path.stat().st_size
    assert second['status'] == 'already_read' and second['preload_bytes'] == 0
    for attempt in result.attempts:
        assert (Path(attempt['output']) / 'result.json').read_text() == str(path)
