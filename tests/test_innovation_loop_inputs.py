"""Derived files inherit only completed, byte-verified, same-loop authority."""
import asyncio
import json
import shutil
from pathlib import Path

import pytest

from test_p1_service import fixture
from test_innovation_loops import started, experiment, tool
from pathoreason.persistence import Conflict
from pathoreason.training_files import digest, file_digest
from pathoreason.training_service import plan_scope


def save_plan(s, doc):
    doc['plan_digest'] = digest(doc['plan'])
    doc['scope_digest'] = plan_scope(doc['plan'])
    with s.training.account.db() as db:
        s.training.account.save(db, doc)
    return doc


def producer(s, v, cid, tid):
    parent = experiment(s, v.project_id, cid, 'producer', status='draft')
    parent['plan']['units'][0]['output_files'].append('checkpoint.bin')
    save_plan(s, parent)
    s.loops.call(tool(s, tid, 'propose', parent, hypothesis='Synthetic trained producer',
                      rationale='A host-bound checkpoint for the next direction'))
    output = s.data/'synthetic-receipts/producer'
    output.mkdir(parents=True)
    (output/'checkpoint.bin').write_bytes(b'synthetic checkpoint; no task data')
    (output/'metrics.json').write_text('{"best_val_macro_auc":0.66}')
    parent.update(status='completed', authorized=True, run_id='train_producer')
    attempt = dict(id='attempt_producer', experiment_id=parent['id'], unit_id='unit_producer',
                   run_id=parent['run_id'], status='completed', phase='fit',
                   scope_digest=parent['scope_digest'], plan_digest=parent['plan_digest'],
                   output=str(output), files={name: file_digest(output/name)
                                             for name in ('metrics.json', 'checkpoint.bin')})
    with s.training.account.db() as db:
        s.training.account.save(db, parent)
        db.execute('INSERT INTO training_attempts VALUES(?,?,?,?)',
                   (attempt['id'], parent['id'], attempt['unit_id'], json.dumps(attempt)))
    return parent, attempt


def consumer(s, v, cid, attempt, copy=True):
    source = Path(attempt['output'])/'checkpoint.bin'
    path = source
    if copy:
        path = s.data/'studies'/v.project_id/'copied-checkpoint.bin'
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, path)
    child = experiment(s, v.project_id, cid, 'consumer', status='draft')
    child['plan']['inputs'] = [dict(id='checkpoint', path=str(path), sha256=file_digest(source),
                                    role='development', subject_id='derived-checkpoint', prior_test_exposures=0)]
    child['plan']['units'][0]['input_ids'] = ['checkpoint']
    return save_plan(s, child)


@pytest.mark.parametrize('copy', [False, True])
def test_same_loop_completed_checkpoint_and_copy_register_without_another_approval(fixture, copy):
    async def case():
        s, r, v, cid, loop, tid, _ = await started(fixture, seconds=300)
        parent, attempt = producer(s, v, cid, tid)
        child = consumer(s, v, cid, attempt, copy)
        before = s.loops.current(cid)['boundary']
        request = tool(s, tid, 'propose', child, hypothesis='Reuse completed checkpoint',
                       rationale='Next development experiment')
        receipt = s.loops.call(request)
        assert s.loops.call(request) == receipt
        provenance = receipt['derived_inputs'][0]
        assert provenance['origin']['experiment_id'] == parent['id']
        assert provenance['origin']['attempt_id'] == attempt['id']
        assert provenance['origin']['sha256'] == child['plan']['inputs'][0]['sha256']
        assert s.loops.current(cid)['boundary'] == before
        assert s.loops.view(cid).rounds[-1]['derived_inputs'] == receipt['derived_inputs']
        # Recheck inside the final dispatch transaction, not just at proposal time.
        with s.store.connect(True) as db:
            s.loops.launch_guard(db, child)
        (Path(attempt['output'])/'checkpoint.bin').write_bytes(b'changed after proposal')
        with s.store.connect(True) as db:
            with pytest.raises(Conflict, match='input_outside_delegation'):
                s.loops.launch_guard(db, child)
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('case_name', [
    'other_loop', 'other_project', 'unbound', 'parent_failed', 'attempt_failed',
    'wrong_scope', 'undeclared_output', 'changed_plan', 'source_changed',
    'copy_changed', 'sealed_input', 'exposed_input', 'historically_sealed',
    'symlink_copy', 'hardlink_copy', 'unrelated_bytes'])
def test_derived_authority_rejects_untrusted_or_changed_inputs(fixture, case_name):
    async def case():
        s, r, v, cid, loop, tid, _ = await started(fixture, seconds=300)
        parent, attempt = producer(s, v, cid, tid)
        child = consumer(s, v, cid, attempt)
        source = Path(attempt['output'])/'checkpoint.bin'
        target = Path(child['plan']['inputs'][0]['path'])
        with s.training.account.db() as db:
            if case_name == 'other_loop':
                db.execute('UPDATE innovation_loop_experiments SET loop_id=? WHERE experiment_id=?',
                           ('loop_foreign', parent['id']))
            elif case_name == 'other_project':
                db.execute('UPDATE training_experiments SET project_id=? WHERE id=?', ('prj_foreign', parent['id']))
            elif case_name == 'unbound':
                db.execute('DELETE FROM innovation_loop_experiments WHERE experiment_id=?', (parent['id'],))
            elif case_name == 'parent_failed':
                parent['status'] = 'failed'; s.training.account.save(db, parent)
            elif case_name in ('attempt_failed', 'wrong_scope', 'undeclared_output'):
                if case_name == 'attempt_failed': attempt['status'] = 'failed'
                elif case_name == 'wrong_scope': attempt['scope_digest'] = '0'*64
                else:
                    attempt['files']['undeclared.bin'] = attempt['files'].pop('checkpoint.bin')
                    shutil.copyfile(source, source.with_name('undeclared.bin'))
                db.execute('UPDATE training_attempts SET document=? WHERE id=?', (json.dumps(attempt), attempt['id']))
            elif case_name == 'changed_plan':
                parent['plan']['protocol'] = 'Changed scientific scope'; s.training.account.save(db, parent)
            elif case_name == 'historically_sealed':
                db.execute('INSERT INTO training_exposure VALUES(?,?,?)',
                           (v.project_id, 'derived-checkpoint', json.dumps({'count':0,'sealed':True})))
        if case_name == 'source_changed': source.write_bytes(b'changed source')
        elif case_name == 'copy_changed': target.write_bytes(b'changed copy')
        elif case_name == 'sealed_input': child['plan']['inputs'][0]['role'] = 'sealed'
        elif case_name == 'exposed_input': child['plan']['inputs'][0]['prior_test_exposures'] = 1
        elif case_name == 'symlink_copy': target.unlink(); target.symlink_to(source)
        elif case_name == 'hardlink_copy': target.unlink(); target.hardlink_to(source)
        elif case_name == 'unrelated_bytes':
            target.write_bytes(b'new patient data, not a checkpoint')
            child['plan']['inputs'][0]['sha256'] = file_digest(target)
        with pytest.raises(Conflict, match='input_outside_delegation|derived_input_changed'):
            s.loops.validate_plan(s.loops.current(cid), child['plan'])
        await s.close()
    asyncio.run(case())


def test_a_derived_csv_cannot_replace_the_frozen_patient_split(fixture):
    async def case():
        s, r, v, cid, loop, tid, _ = await started(fixture, seconds=300)
        _, attempt = producer(s, v, cid, tid)
        child = consumer(s, v, cid, attempt)
        child['plan']['units'][0]['split_input_id'] = 'checkpoint'
        delegation = s.loops.current(cid)
        delegation['boundary']['splits'] = [{'path':'/frozen/patients.csv', 'sha256':'0'*64}]
        with pytest.raises(Conflict, match='patient_split_changed'):
            s.loops.validate_plan(delegation, child['plan'])
        await s.close()
    asyncio.run(case())
