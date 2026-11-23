import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
import tempfile

import pytest

from pathoreason.training_contracts import TrainingPlan
from pathoreason.training_fast_inputs import FastInputs, rotational
from pathoreason.training_files import file_digest, input_identity
from test_p1_service import fixture
from test_training_executor import approve, budget, environment, setup_plan, wait


def test_fast_copy_rejects_mismatched_bytes_and_removes_partial(tmp_path):
    cache = FastInputs(tmp_path)
    source = tmp_path / 'original'
    source.write_bytes(b'approved')
    target = tmp_path / 'copy'
    with pytest.raises(ValueError, match='training_input_changed'):
        cache._copy(str(source), input_identity(source), '0' * 64, target, float('inf'), lambda: None)
    assert not target.exists() and not target.with_suffix('.partial').exists()



def test_mount_failure_restores_original_file_before_worker(tmp_path):
    unshare = shutil.which('unshare')
    if not unshare:
        pytest.skip('Private mount namespace tool is unavailable')
    original, later, staged, missing = [tmp_path / name for name in ('original', 'later', 'staged', 'missing')]
    original.write_bytes(b'abc')
    later.write_bytes(b'abc')
    staged.write_bytes(b'xyz')
    staged.chmod(0o400)
    restriction = Path(__file__).resolve().parents[1] / 'src/pathoreason/training_restrictions.py'
    code = '''
import json,os,runpy,sys
entry, original, staged, later, missing, parent = sys.argv[1:]
mount = runpy.run_path(entry)['mount_input_copies']
print(json.dumps({'result': mount({original: staged, later: missing}, [original, later], parent),
                  'original': open(original).read()}))
'''
    process = subprocess.run([unshare, '--user', '--map-root-user', '--mount', '--propagation', 'private',
                              sys.executable, '-I', '-B', '-c', code, str(restriction), str(original),
                              str(staged), str(later), str(missing), os.readlink('/proc/self/ns/mnt')],
                             capture_output=True, text=True, timeout=15)
    if process.returncode and 'unshare failed' in process.stderr:
        pytest.skip('Private mount namespace is unavailable')
    assert process.returncode == 0, process.stderr
    assert json.loads(process.stdout) == {
        'result': {'status': 'mount_unavailable', 'mounted_files': 0}, 'original': 'abc'}
    assert original.read_bytes() == b'abc'


def test_verified_fast_copy_keeps_original_path_in_dispatched_worker(fixture, environment, tmp_path):
    slow = Path('/data/bxn/PathoReason-dev/acceptance')
    if not slow.is_dir() or not os.access(slow, os.W_OK):
        pytest.skip('Slow-device integration fixture directory is unavailable')
    if rotational(tmp_path.stat().st_dev) is not False or tmp_path.stat().st_dev == slow.stat().st_dev:
        pytest.skip('Integration requires separate local fast and slow devices')
    script = '''
import errno, hashlib, json, os
from pathlib import Path
manifest = json.loads(Path(os.environ['PATHOREASON_INPUT_MANIFEST']).read_text())
feature, = manifest['files']
path = Path(feature['path'])
with path.open('rb') as stream:
    assert hashlib.file_digest(stream, 'sha256').hexdigest() == feature['sha256']
try:
    fd = os.open(path, os.O_WRONLY)
except OSError as exc:
    assert exc.errno in (errno.EACCES, errno.EROFS, errno.EPERM)
else:
    os.close(fd)
    raise AssertionError('input must be read-only')
out = Path(os.environ['PATHOREASON_OUTPUT_DIR'])
for name in ('checkpoint.json', 'result.json'):
    (out / name).write_text(json.dumps({'path': str(path), 'device': path.stat().st_dev}))
'''
    with tempfile.TemporaryDirectory(dir=slow) as source_dir:
        s, runtime, study, cid, _, _, plan, tool, _ = setup_plan(fixture, environment, script)
        source = Path(source_dir) / 'feature.bin'
        with source.open('wb') as stream:
            stream.write(b'original')
            os.posix_fallocate(stream.fileno(), 0, 128 * 1024**2)
        digest = file_digest(source)
        source_identity = input_identity(source)
        s.config['training_input_roots'] = [source_dir]
        cache_root = tmp_path / 'fast-cache'
        s.config['training_fast_cache'] = str(cache_root)
        raw = tool.plan.model_dump()
        raw['input_verification'] = 'sha256_cached'
        raw['inputs'] = [{'id': 'feature', 'path': str(source), 'sha256': digest,
                          'role': 'development', 'subject_id': 'synthetic', 'prior_test_exposures': 0}]
        for unit in raw['units']:
            unit['input_ids'] = ['feature']
        revised = tool.model_copy(update={'experiment_id': plan.id, 'expected_revision': plan.revision,
                                          'plan': TrainingPlan.model_validate(raw)})
        prepared = s.training.prepare(study.project_id, cid, revised, {'kind': 'fixture'})
        approve(s, cid, prepared, budget(wall=180, unit=60))
        result = wait(s, plan.id, study.project_id, seconds=65)
        assert result.status == 'completed', result.model_dump()
        assert result.scope_digest == prepared.scope_digest and not runtime.calls
        receipts = [a['launch_spec']['input_supply']['fast_storage'] for a in result.attempts]
        assert [r['copied_bytes'] for r in receipts] == [source.stat().st_size, 0]
        assert all(r['status'] == 'staged' and r['staged_files'] == 1 for r in receipts)
        for attempt in result.attempts:
            out = Path(attempt['output'])
            isolation = json.loads((out / 'isolation.json').read_text())
            assert isolation['filesystem_namespace'] is True
            assert isolation['input_storage'] == {'status': 'fast_storage', 'mounted_files': 1}
            assert json.loads((out / 'result.json').read_text()) == {
                'path': str(source), 'device': tmp_path.stat().st_dev}
        assert file_digest(source) == digest and input_identity(source) == source_identity
        assert not (cache_root / 'active').exists()
