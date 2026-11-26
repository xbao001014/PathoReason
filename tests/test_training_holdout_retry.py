import json
from pathlib import Path
from runpy import run_path

import pytest

from pathoreason.training_contracts import TrainingPlan
from pathoreason.training_files import file_digest
from test_p1_service import fixture
from test_task_workspaces import commit
from test_training_executor import approve, budget, environment, setup_plan, wait


def test_reviewed_retry_reuses_fit_preserves_exposures_and_consumes_review_once(fixture, environment):
    broken = '''import json,os
from pathlib import Path
manifest=json.loads(Path(os.environ["PATHOREASON_INPUT_MANIFEST"]).read_text())
output=Path(os.environ["PATHOREASON_OUTPUT_DIR"])
if manifest["phase"]=="evaluate":
    raise KeyError("missing test manifest key")
(output/"checkpoint.json").write_text("frozen model")
(output/"result.json").write_text("{}")
'''
    s, runtime, study, cid, _, task, draft, body, taskop = setup_plan(fixture, environment, broken, units=1)
    pid = study.project_id
    source = s.data/'projects'/pid/'holdout.json'
    source.write_text('{"synthetic":true}')
    raw = draft.plan.model_dump()
    raw['evaluation'] = 'independent_holdout'
    raw['inputs'] = [{'id':'sealed-file','path':str(source),'sha256':file_digest(source),
                      'role':'sealed','subject_id':'holdout-subject','prior_test_exposures':0}]
    for name in ('evalA','evalB'):
        raw['units'].append({'id':name,'label':name,'entrypoint':'runner.py','phase':'evaluate',
                             'input_ids':['sealed-file'],'depends_on':['unit_0'],'output_files':['result.json']})

    def prepare(old, plan):
        return s.training.prepare(pid,cid,body.model_copy(update={
            'experiment_id':old.id,'expected_revision':old.revision,'plan':TrainingPlan.model_validate(plan)
        }),{'kind':'fixture'})

    def exposure():
        with s.training.account.db() as db:
            return json.loads(db.execute(
                'SELECT document FROM training_exposure WHERE project_id=? AND subject_id=?',
                (pid,'holdout-subject')).fetchone()[0])

    draft = prepare(draft,raw)
    approve(s,cid,draft,budget(wall=90,unit=30))
    failed = wait(s,draft.id,pid)
    fit, first_eval = failed.attempts
    assert fit['status']=='completed' and first_eval['status']=='failed'
    initial_record = exposure()
    assert initial_record['count']==1

    repaired_text = broken.replace('    raise KeyError("missing test manifest key")',
        '    files={f["id"]:f for f in manifest["files"]}\n'
        '    assert json.loads(Path(files["sealed-file"]["path"]).read_text())["synthetic"]\n'
        '    assert any(d["name"]=="checkpoint.json" for d in manifest["dependencies"])\n'
        '    (output/"result.json").write_text("{\\"synthetic\\":true}")\n'
        '    raise SystemExit(0)')
    path = Path(task['code_path'])
    (path/'runner.py').write_text(repaired_text)
    commit(path)
    rev=taskop('revise','revise',task_id=task['id'],expected_revision=task['revision'],reason='Repair fixture')
    chk=taskop('check','recheck',task_id=task['id'],expected_revision=rev['revision'])
    snap=taskop('freeze','refreeze',task_id=task['id'],expected_revision=rev['revision'],check_id=chk['id'])
    repaired=prepare(failed,{**raw,'snapshot_id':snap['id']})
    with pytest.raises(ValueError,match='training_test_already_exposed'):
        approve(s,cid,repaired,key='unreviewed')
    assert exposure()==initial_record

    collect=run_path(str(Path(__file__).resolve().parents[1]/'scripts/review_training_holdout_retry.py'))['collect_evidence']
    account=s.training.account
    doc=account.view(repaired.id)
    unexpected=Path(first_eval['output'])/'result.json'
    unexpected.write_text('unexpected result')
    with pytest.raises(ValueError,match='task_artifacts_present'):
        collect(s.training,doc,first_eval)
    unexpected.unlink()
    evidence={**collect(s.training,doc,first_eval),'attestation':'failed_before_sealed_input_read'}
    review=account.record_holdout_retry(repaired.id,repaired.revision,first_eval['id'],evidence,
                                        'synthetic-reviewer','The frozen fixture raises before its input access.')
    waiting=s.training.view(repaired.id,pid)
    assert waiting.status=='draft' and not waiting.authorized
    assert waiting.used_wall_seconds==failed.used_wall_seconds
    assert waiting.attempts==failed.attempts and exposure()==initial_record
    waiting = prepare(waiting, {**raw, 'snapshot_id': snap['id']})
    assert waiting.status == 'draft' and not waiting.authorized

    # A stale receipt cannot authorize a modified plan and concurrent foreign
    # exposure must continue to block the original attempt.
    with account.db() as db:
        raw_doc=account.get(db,repaired.id)
        with pytest.raises(ValueError,match='training_test_already_exposed'):
            account.validate_pending_holdouts(db,{**raw_doc,'plan_digest':'a'*64},failed.attempts)
        changed={**initial_record,'count':2,'attempts':[*initial_record['attempts'],
            {'experiment_id':'another-exp','unit_id':'another-eval','run_id':'another-run'}]}
        db.execute('UPDATE training_exposure SET document=? WHERE project_id=? AND subject_id=?',
                   (json.dumps(changed),pid,'holdout-subject'))
        with pytest.raises(ValueError,match='training_test_already_exposed'):
            account.validate_pending_holdouts(db,raw_doc,failed.attempts)
        db.execute('UPDATE training_exposure SET document=? WHERE project_id=? AND subject_id=?',
                   (json.dumps(initial_record),pid,'holdout-subject'))

    approve(s,cid,waiting,budget(wall=90,unit=30),key='approved-retry')
    result=wait(s,repaired.id,pid)
    assert result.status=='completed', result.model_dump()
    assert result.attempts[0]==fit and result.attempts[1]==first_eval
    retry,other=result.attempts[2:]
    assert retry['unit_id']=='evalA' and retry['retry_review_id']==review['id']
    assert other['unit_id']=='evalB' and 'retry_review_id' not in other
    record=exposure()
    assert record['count']==3 and record['attempts'][0]==initial_record['attempts'][0]
    assert record['attempts'][1]['retry_review_id']==review['id']
    with account.db() as db:
        doc=account.get(db,repaired.id)
        assert doc['holdout_retry_reviews']['evalA']['consumed_attempt_id']==retry['id']
        with pytest.raises(ValueError,match='training_test_already_exposed'):
            account.validate_pending_holdouts(db,doc,[fit,first_eval,other])
    assert not runtime.calls
