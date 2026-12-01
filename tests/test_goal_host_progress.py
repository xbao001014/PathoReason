"""Ordinary research preparation must survive a missing model checkpoint."""
import asyncio
import hashlib
import json
from pathlib import Path

import pytest

from test_p1_service import fixture
from test_goals import start, accepted, finish, checkpoint
from pathoreason.goal_progress import source_progress
from pathoreason.goals import GoalControl
from pathoreason.task_workspaces import TaskWorkspaces, TaskCodeRequest


def task_source(s, pid, tid):
    root=s.data/'progress-templates';template=root/'example/1';template.mkdir(parents=True)
    files={'runner.py':'print("synthetic preparation")\n','requirements.lock':'# stdlib only\n'}
    manifest={'template_id':'example','version':'1','entrypoints':['runner.py'],'files':[]}
    for name,content in files.items():
        (template/name).write_text(content)
        manifest['files'].append(dict(source=name,destination=name,sha256=hashlib.sha256(content.encode()).hexdigest()))
    (template/'manifest.json').write_text(json.dumps(manifest))
    s.task_code.workspaces=TaskWorkspaces(s.store,s.data,root)
    return task_call(s,tid,'create','create-source',template='example/1',objective='Synthetic preparation')


def task_call(s,tid,operation,key,**kwargs):
    return s.task_code.call(TaskCodeRequest(turn_id=tid,grant=s.guidance.grant(tid),
        operation=operation,idempotency_key=key,**kwargs))


def receipts(s,tid):
    with s.store.connect() as db:return source_progress(s,db,tid)


def test_missing_checkpoint_uses_real_source_receipt_and_bounded_continuation(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        task=task_source(s,v.project_id,tid)
        check=task_call(s,tid,'check','check-source',task_id=task['id'],expected_revision=1)
        task_call(s,tid,'freeze','freeze-source',task_id=task['id'],expected_revision=1,check_id=check['id'])
        with s.store.connect(True) as db:
            saved=s.goals._latest(db,cid);saved['stagnant_turns']=1
            db.execute('UPDATE research_goals SET document=? WHERE id=?',(json.dumps(saved),saved['id']))
        await finish(s,r,tid)
        goal=s.goals.view(cid)
        assert goal.state=='active' and goal.reason=='goal_checkpoint_missing'
        assert len(goal.evidence)==1 and goal.evidence[0]['kind']=='task_source_check'
        assert not goal.scientific_approval and s.training.list(v.project_id)==[]
        with s.store.connect() as db:assert s.goals._latest(db,cid)['stagnant_turns']==0
        before=s.formal.view(v.project_id).used_turns
        await s.goals.tick();follow=s.store.turns(cid)[-1]['id'];await accepted(s,follow)
        prompt=r.calls[-1][3]
        assert 'CURRENT AUTOMATIC CONTINUATION' in prompt and '"checkpoint_recorded": false' in prompt
        assert check['id'] in prompt and 'source_structure_only' in prompt
        assert prompt.index('CURRENT AUTOMATIC CONTINUATION')>prompt.index('Artifacts attached to THIS turn')
        assert s.formal.view(v.project_id).used_turns==before+1
        # Still stops after genuinely empty follow-ups; no unlimited repair loop.
        await finish(s,r,follow);await s.goals.tick()
        last=s.store.turns(cid)[-1]['id'];await accepted(s,last);await finish(s,r,last)
        assert s.goals.view(cid).reason=='goal_no_progress'
        await s.close()
    asyncio.run(case())


def test_rechecking_or_refreezing_same_source_does_not_mint_progress(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        task=task_source(s,v.project_id,tid)
        for index in range(3):
            check=task_call(s,tid,'check','check-'+str(index),task_id=task['id'],expected_revision=1)
            task_call(s,tid,'freeze','freeze-'+str(index),task_id=task['id'],expected_revision=1,check_id=check['id'])
            # Explicit checkpoint checks and host checks share the same fingerprint.
            checkpoint(s,cid,tid,evidence={'task_check_ids':[check['id']]})
            await finish(s,r,tid)
            if index<2:
                await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        assert s.goals.view(cid).reason=='goal_no_progress'
        with s.store.connect() as db:assert len(s.goals._latest(db,cid)['processed_evidence'])==1
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('damage',['dirty','failed','revision','actor','foreign_project','wrong_turn','changed_check_code','dialogue'])
def test_unverified_foreign_failed_or_out_of_scope_receipt_is_not_progress(fixture,damage):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        task=task_source(s,v.project_id,tid)
        check=task_call(s,tid,'check','check',task_id=task['id'],expected_revision=1)
        if damage=='dirty':(Path(task['code_path'])/'runner.py').write_text('print("changed after check")\n')
        elif damage=='dialogue':
            frozen=s.goals.frozen_config
            s.goals.frozen_config=lambda db,turn:{**frozen(db,turn),'execution_scope':'dialogue'}
        else:
            if damage=='failed':check['status']='failed'
            elif damage=='revision':check['revision']+=1
            elif damage=='actor':check['actor']['runtime_config_digest']='0'*64
            elif damage=='wrong_turn':check['actor']['turn_id']='turn_foreign'
            elif damage=='changed_check_code':check['code']['files']['runner.py']['sha256']='0'*64
            other=s.store.create_project('Unrelated project','Synthetic scope check')['id'] if damage=='foreign_project' else None
            with s.store.connect(True) as db:
                if damage=='foreign_project':db.execute('UPDATE task_code_tasks SET project_id=? WHERE id=?',(other,task['id']))
                db.execute('UPDATE task_code_checks SET document=? WHERE id=?',(json.dumps(check),check['id']))
        assert receipts(s,tid)==[]
        await s.close()
    asyncio.run(case())


def test_freeze_of_previously_checked_source_is_bound_to_current_turn(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        task=task_source(s,v.project_id,tid)
        check=task_call(s,tid,'check','check',task_id=task['id'],expected_revision=1)
        # Simulate a check registered before this turn, with no new check now.
        with s.store.connect(True) as db:
            check['actor']['turn_id']='turn_previous'
            db.execute('UPDATE task_code_checks SET document=? WHERE id=?',(json.dumps(check),check['id']))
        assert receipts(s,tid)==[]
        snap=task_call(s,tid,'freeze','freeze',task_id=task['id'],expected_revision=1,check_id=check['id'])
        assert receipts(s,tid)[0]['receipt_kind']=='snapshot'
        path=Path(snap['path'])/'code/runner.py';path.chmod(0o644);path.write_text('print("tampered snapshot")\n')
        assert receipts(s,tid)==[]
        await s.close()
    asyncio.run(case())


def test_pause_is_preserved_even_when_current_turn_has_source_receipts(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        task=task_source(s,v.project_id,tid)
        task_call(s,tid,'check','check',task_id=task['id'],expected_revision=1)
        await s.goals.control(cid,GoalControl(expected_revision=s.goals.view(cid).revision,action='pause'))
        r.hold=False
        await s.close()
        s.goals.process(tid)
        assert s.goals.view(cid).state=='paused'
    asyncio.run(case())


def test_continuation_reply_is_bounded_and_never_treated_as_authority(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        checkpoint(s,cid,tid)
        await finish(s,r,tid)
        s.store.update(tid,text='x'*6000+' UNTRUSTED_PRIOR_REPLY')
        await s.goals.tick();follow=s.store.turns(cid)[-1]['id'];await accepted(s,follow)
        footer=s.goals.continuation_prompt(follow)
        assert 'UNTRUSTED_PRIOR_REPLY' in footer and '"reply_truncated": true' in footer
        assert len(footer)<6000 and 'grants no authority' in footer
        with s.store.connect(True) as db:
            db.execute('UPDATE goal_turns SET parent_turn_id=? WHERE turn_id=?',('turn_foreign',follow))
        # A foreign/missing parent must never be imported as continuation context.
        assert s.goals.continuation_prompt(follow)==''
        await s.close()
    asyncio.run(case())


def test_runtime_failure_stays_blocked_despite_verified_source(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        task=task_source(s,v.project_id,tid)
        task_call(s,tid,'check','check',task_id=task['id'],expected_revision=1)
        assert receipts(s,tid)
        s.state(tid,'failed','runtime_output_limit')
        s.goals.process(tid)
        assert s.goals.view(cid).state=='blocked'
        assert s.goals.view(cid).reason=='runtime_output_limit'
        await s.close()
    asyncio.run(case())


def test_receipt_context_survives_restart_without_replaying_parent(fixture):
    from pathoreason.service import Service
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        task=task_source(s,v.project_id,tid)
        check=task_call(s,tid,'check','check',task_id=task['id'],expected_revision=1)
        await finish(s,r,tid);await s.close()
        restored=Service(s.store,r,s.config);restored.goals.start=lambda:None
        await restored.goals.tick()
        follow=restored.store.turns(cid)[-1]['id'];await accepted(restored,follow)
        assert len(r.calls)==2 and check['id'] in r.calls[-1][3]
        assert '"checkpoint_recorded": false' in r.calls[-1][3]
        assert restored.formal.view(v.project_id).used_turns==2
        await restored.close()
    asyncio.run(case())
