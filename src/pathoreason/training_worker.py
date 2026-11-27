"""Detached matrix supervisor. Does not import an Agent's task or read its grants."""
from contextlib import contextmanager
import fcntl,json,os,stat,subprocess,sys,time,xml.etree.ElementTree as ET
from pathlib import Path
from .training_account import TrainingAccount
from .training_files import canonical,digest,file_digest,input_identity,verify_tree,relative,atomic,InputVerifier,validate_input_references
from .training_bindings import preflight_bindings
from .training_fast_inputs import FastInputs, PREPARATION_SECONDS
from .training_input_supply import InputPageCache
from .training_performance_preflight import fit_policy, read_fit_receipt
from .training_sandbox import run_unit
from .innovation_loop_budget import require_experiment


def gpu_binding(uuid):
    inventory=subprocess.run(['nvidia-smi','-q','-x','-i',uuid],capture_output=True,text=True,timeout=15,check=True)
    rows=ET.fromstring(inventory.stdout).findall('gpu')
    if len(rows)!=1 or rows[0].findtext('uuid')!=uuid:raise ValueError('training_gpu_identity_changed')
    if rows[0].findall('processes/process_info'):raise ValueError('training_gpu_busy')
    minor=int(rows[0].findtext('minor_number'));device=Path('/dev/nvidia'+str(minor)).stat()
    if not stat.S_ISCHR(device.st_mode) or os.minor(device.st_rdev)!=minor:raise ValueError('training_gpu_device_mismatch')
    return {'uuid':uuid,'minor':minor}



@contextmanager
def acquire_gpu(account, eid, run_id, gpu_uuid, gpu_locks):
    if not gpu_uuid:
        yield None
        return
    with open(Path(gpu_locks) / (gpu_uuid + '.lock'), 'a') as lock:
        while True:
            with account.db() as db:
                require_experiment(db,eid)
                current = account.get(db, eid)
                if current['run_id'] != run_id or current['status'] not in ('running', 'waiting_resource'):
                    raise InterruptedError('training_stop_requested')
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                gpu = gpu_binding(gpu_uuid)
            except (BlockingIOError, ValueError) as exc:
                fcntl.flock(lock, fcntl.LOCK_UN)
                if not isinstance(exc, BlockingIOError) and str(exc) != 'training_gpu_busy':
                    raise
                with account.db() as db:
                    current = account.get(db, eid)
                    if current['run_id'] != run_id or current['status'] not in ('running', 'waiting_resource'):
                        raise InterruptedError('training_stop_requested')
                    current.update(status='waiting_resource', error='training_gpu_busy')
                    account.save(db, current)
                time.sleep(2)
                continue
            with account.db() as db:
                current = account.get(db, eid)
                if current['run_id'] != run_id or current['status'] not in ('running', 'waiting_resource'):
                    raise InterruptedError('training_stop_requested')
                if current['status'] != 'running':
                    current.update(status='running', error=None)
                    account.save(db, current)
            yield gpu
            return


def prepare_inputs(files, verifier, page_cache, fast_inputs, check):
    verified = {}
    for item in files:
        path = item['path']
        hash_reads = verifier.hash_reads
        verifier.verify(path, item['sha256'], check, error='training_input_changed')
        identity = verifier.entries[path]['identity']
        verified[path] = identity
        if verifier.hash_reads != hash_reads:
            page_cache.warmed[path] = identity
    verifier.save()
    mounted, fast_receipt = fast_inputs.prepare(verified, {f['path']: f['sha256'] for f in files}, check)
    if mounted:
        return mounted, {'schema': 'training-input-supply/1', 'status': 'fast_storage',
                         'fast_storage': fast_receipt}
    return {}, {**page_cache.prepare(verified, check), 'fast_storage': fast_receipt}


def prepare_fit_inputs(account, eid, run_id, unit, files, verifier, page_cache, fast_inputs):
    account.start_input_preparation(eid, run_id, unit, PREPARATION_SECONDS)
    next_check = 0.
    deadline = 0.

    def check():
        nonlocal next_check, deadline
        now = time.monotonic()
        if now >= next_check or now >= deadline:
            deadline = now + account.input_preparation_limit(eid, run_id)
            next_check = now + 0.25
        return deadline - now

    try:
        mounted, receipt = prepare_inputs(files, verifier, page_cache, fast_inputs, check)
        account.input_preparation_limit(eid, run_id)
    except BaseException as exc:
        account.finish_input_preparation(eid, run_id, failure_status(exc), {'error': str(exc)})
        raise
    account.finish_input_preparation(eid, run_id, 'completed', receipt)
    return mounted, receipt


def failure_status(exc):
    if isinstance(exc, InterruptedError) or 'stop_requested' in str(exc):
        return 'stopped'
    if isinstance(exc, TimeoutError) or 'budget_exhausted' in str(exc) or 'attempt_limit' in str(exc):
        return 'budget_exhausted'
    return 'failed'


def execute_unit(account, doc, request, unit, view, slot, files, prepared, gpu, verifier, page_cache, fast_inputs, performance_cache):
    eid, run_id = doc['id'], doc['run_id']
    slot.mkdir()
    output = slot / 'output'
    inputs = slot / 'inputs'
    output.mkdir()
    inputs.mkdir()
    if prepared is not None:
        for f in files:
            if input_identity(f['path']) != verifier.entries[f['path']]['identity']:
                raise ValueError('training_input_changed_after_preparation')
    attempt = account.begin(eid, run_id, unit, str(output))
    if attempt is None:
        return
    aid = attempt['id']
    started = time.monotonic()

    def check():
        running, remaining = account.limits(eid, aid)
        if not running:
            raise InterruptedError('training_stop_requested')
        if remaining <= 0:
            raise TimeoutError('training_budget_or_unit_deadline')
        return remaining

    try:
        # Sealed inputs remain behind the original fit and exposure gate in begin().
        mounted, supply = prepared if prepared is not None else prepare_inputs(
            files, verifier, page_cache, fast_inputs, check)
        dependencies = []
        for dependency in unit['depends_on']:
            previous = next((a for a in reversed(view['attempts']) if a['unit_id'] == dependency
                             and a['status'] == 'completed' and a.get('scope_digest') == doc['scope_digest']), None)
            if not previous:
                raise ValueError('training_dependency_not_completed')
            for name, sha in previous['files'].items():
                path = str(canonical(Path(previous['output']) / relative(name)))
                if file_digest(path, check) != sha:
                    raise ValueError('training_dependency_output_changed')
                dependencies.append({'unit_id': dependency, 'name': name, 'path': path, 'sha256': sha})
        policy = None if doc['plan'].get('purpose')=='gpu_pilot' or doc['plan'].get('execution_profiles') else fit_policy(doc, request, unit, files, dependencies, gpu, check, performance_cache)
        active_policy = policy if policy and policy['mode'] != 'disabled' else None
        atomic(inputs/'manifest.json', {'files': files, 'dependencies': dependencies,
                                       'unit_id': unit['id'],
                                       'parameters': unit['parameters'], 'phase': unit['phase'],
                                       'split_input_id': unit.get('split_input_id'),
                                       'gpu_pilot': doc['plan'].get('gpu_pilot'),
                                       'pilot_samples': unit.get('pilot_samples'),
                                       'execution_profile': (doc['plan'].get('execution_profiles') or {}).get(unit['id']),
                                       'snapshot_id': doc['plan']['snapshot_id'],
                                       'gpu_uuid': doc['plan']['gpu_uuid'],
                                       **({'performance_preflight': active_policy} if active_policy else {})})
        args = [arg.replace('{inputs}', str(inputs/'manifest.json')).replace('{output}', str(output))
                .replace('{device}', 'cuda:0' if gpu else 'cpu') for arg in unit['args']]
        code = Path(request['snapshot']['path']) / 'code'
        run_unit(environment=request['environment'], code=code, inputs=inputs, output=output,
                 entrypoint=unit['entrypoint'], args=args, shared_files=[f['path'] for f in [*files, *dependencies]],
                 gpu=gpu, allowance=attempt['allowance'], check_limits=lambda: account.limits(eid, aid),
                 memory_gib=doc['plan']['memory_gib'], fast_inputs=mounted, require_fast_storage=bool(mounted),
                 record_launch=lambda value: account.record_launch(eid, aid, {
                     **value, 'input_supply': supply, **({'performance_preflight': policy} if policy else {})}))
        for f in files:
            verifier.verify(f['path'], f['sha256'], check, error='training_input_changed_after_execution')
        for f in dependencies:
            if file_digest(f['path'], check) != f['sha256']:
                raise ValueError('training_dependency_output_changed')
        results = {p: file_digest(output / relative(p), check) for p in unit['output_files']}
        verify_tree(code, request['source_files'])
        atomic(slot.parent/'input-verification.json', {
            'schema': 'training-input-verification/1', 'mode': doc['plan'].get('input_verification', 'sha256_each_use'),
            'distinct_files': len(verifier.seen), 'full_hash_reads': verifier.hash_reads,
            'bytes_hashed': verifier.bytes_hashed, 'identity_cache_hits': verifier.cache_hits})
        verifier.save()
        performance = read_fit_receipt(output, policy, performance_cache)
        account.finish(eid, aid, time.monotonic()-started, 'completed', files=results, performance=performance)
    except BaseException as exc:
        account.finish(eid, aid, time.monotonic()-started, failure_status(exc), error=str(exc))
        raise


def main(root):
    root = canonical(root)
    request = json.loads((root/'request.json').read_text())
    account = TrainingAccount(request['database'])
    eid, run_id = request['experiment_id'], request['run_id']
    with open(root/'controller.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            doc = account.claim(eid, run_id)
        except (InterruptedError, TimeoutError) as exc:
            account.state(eid, run_id, failure_status(exc), str(exc))
            return
        if not doc:
            return
        try:
            plan = doc['plan']
            if request.get('plan_digest') and (digest(plan)!=request['plan_digest'] or request['plan']!=plan):
                raise ValueError('training_frozen_plan_changed')
            if request.get('plan_digest') is not None and digest(plan)!=request['plan_digest']:
                raise ValueError('training_frozen_plan_changed')
            validate_input_references(plan)
            verification = plan.get('input_verification', 'sha256_each_use')
            verifier = InputVerifier(request.get('input_digest_cache') if verification == 'sha256_cached' else None,
                                     reuse=verification in ('sha256_per_run', 'sha256_cached'))
            page_cache = InputPageCache()
            performance_cache = {}
            verify_tree(Path(request['snapshot']['path'])/'code', request['source_files'])
            if request.get('input_preflight') is not None:
                receipt=preflight_bindings(plan,Path(request['snapshot']['path'])/'code')
                receipt['plan_digest']=digest(plan)
                if 'gpu_pilot_capable' in request['input_preflight']:
                    receipt['gpu_pilot_capable']='gpu-pilot-capability.json' in request['source_files']
                if receipt!=request['input_preflight']:raise ValueError('training_input_preflight_changed')
            env = request['environment']
            verify_tree(Path(env['path'])/'runtime', env['binding']['files'])
            for unit in sorted(plan['units'], key=lambda u: u['phase'] == 'evaluate'):
                view = account.view(eid)
                if any(a['unit_id'] == unit['id'] and a['status'] == 'completed'
                       and a.get('scope_digest') == doc['scope_digest'] for a in view['attempts']):
                    continue
                input_ids = set(unit['input_ids'])
                files = [f for f in plan['inputs'] if f['id'] in input_ids]
                fast_inputs = FastInputs(request.get('training_fast_cache'))
                try:
                    prepared = None
                    if unit['phase'] == 'fit':
                        prepared = prepare_fit_inputs(account, eid, run_id, unit, files, verifier, page_cache, fast_inputs)
                    with acquire_gpu(account, eid, run_id, plan['gpu_uuid'], request['gpu_locks']) as gpu:
                        execute_unit(account, doc, request, unit, view, root/unit['id'], files, prepared,
                                     gpu, verifier, page_cache, fast_inputs, performance_cache)
                finally:
                    fast_inputs.close()
            account.state(eid, run_id, 'completed')
        except BaseException as exc:
            account.state(eid, run_id, failure_status(exc), str(exc))


if __name__ == '__main__':
    main(sys.argv[1])
