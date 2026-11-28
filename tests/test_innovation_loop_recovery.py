"""Explicit user recovery of historical premature completion; never reset usage."""
import asyncio
import json

import pytest

from test_p1_service import fixture
from test_innovation_loops import started, review_round
from test_goals import accepted, finish
from pathoreason.innovation_loop_contracts import LoopControl
from pathoreason.persistence import Conflict


async def legacy_completed(fixture):
    s,r,v,cid,view,tid,body=await started(fixture,seconds=300.)
    review_round(s,tid,v,cid,'historical',.60)
    await finish(s,r,tid)
    with s.store.connect(True) as db:
        doc=s.loops.ledger.get(db,view.id)
        doc.update(state='completed',reason='agent_completed_with_receipts',charged_seconds=7.,
                   active_since=None,active_monotonic=None)
        s.loops.ledger.save(db,doc,'synthetic_historical_premature_completion')
        goal=s.goals._latest(db,cid)
        goal.update(state='completed',completion_scope='evidence_bytes_verified',summary='Historical summary',
                    completion_criteria=['Answer one mechanism question'])
        s.goals._save(db,goal,'synthetic_historical_completion')
    return s,r,v,cid,doc,tid


def test_reopen_same_loop_keeps_history_and_drives_another_turn(fixture):
    async def case():
        s,r,v,cid,old,tid=await legacy_completed(fixture)
        before=s.loops.view(cid)
        request=LoopControl(request_key='user-reopen',expected_revision=before.revision,action='resume')
        resumed=await s.loops.control(cid,request)
        assert resumed.id==before.id and resumed.goal_id==before.goal_id and resumed.state=='active'
        assert resumed.max_seconds==300. and resumed.used_seconds>=7. and resumed.remaining_seconds<=293.
        assert resumed.baseline==before.baseline and resumed.rounds==before.rounds
        assert s.goals.view(cid).completion_scope=='not_complete'
        assert '持续探索' in s.goals.view(cid).completion_criteria[0]
        events=resumed.events
        saved=next(e for e in events if e['kind']=='user_reopened')
        assert saved['previous']['goal_summary']=='Historical summary'
        assert saved['previous']['completion_criteria']==['Answer one mechanism question']
        await s.loops.control(cid,request)
        assert len([e for e in s.loops.view(cid).events if e['kind']=='user_reopened'])==1
        await s.goals.tick()
        follow=s.store.turns(cid)[-1]['id'];await accepted(s,follow)
        assert follow!=tid and s.goals.view(cid).state=='active'
        assert 'continue exploring until the total budget ends' in r.calls[-1][3]
        await s.loops.control(cid,LoopControl(request_key='pause-again',expected_revision=s.loops.view(cid).revision,action='pause'))
        r.hold=False
        from test_p1_service import settled
        await settled(s,follow);await s.loops.tick()
        assert s.loops.view(cid).state=='paused'
        await s.loops.control(cid,request)
        assert s.loops.view(cid).state=='paused'  # old replay cannot undo a later pause
        await s.close()
    asyncio.run(case())


def test_extension_and_resume_are_atomic_and_do_not_repeat_the_increment(fixture):
    async def case():
        s,r,v,cid,old,tid=await legacy_completed(fixture)
        request=LoopControl(request_key='add-and-resume',expected_revision=old['revision'],
                            action='resume',additional_seconds=1200.)
        view=await s.loops.control(cid,request)
        assert view.state=='active' and view.max_seconds==1500. and 7.<=view.used_seconds<8.
        assert (await s.loops.control(cid,request)).max_seconds==1500.
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('state,reason,target',[
    ('completed','user_finish',None),('cancelled','user_cancel',None),
    ('target_met','agent_completed_with_receipts',.7),
    ('completed','agent_completed_with_receipts',.7)])
def test_user_stop_and_confirmed_target_states_are_not_reopened(fixture,state,reason,target):
    async def case():
        s,r,v,cid,old,tid=await legacy_completed(fixture)
        with s.store.connect(True) as db:
            doc=s.loops.ledger.get(db,old['id']);doc.update(state=state,reason=reason);doc['baseline']['target']=target
            s.loops.ledger.save(db,doc,'synthetic_terminal_variant')
        with pytest.raises(Conflict,match='already_terminal'):
            await s.loops.control(cid,LoopControl(request_key='do-not-reopen',expected_revision=doc['revision'],action='resume'))
        assert s.loops.view(cid).state==state
        await s.close()
    asyncio.run(case())


def test_reopen_refuses_another_active_loop_and_budget_failure_rolls_back(fixture):
    async def case():
        s,r,v,cid,old,tid=await legacy_completed(fixture)
        with s.store.connect(True) as db:
            other={**old,'id':'loop_other','state':'paused'}
            db.execute('INSERT INTO innovation_loops VALUES(?,?,?,?)',
                       (other['id'],v.project_id,'conv_other',json.dumps(other)))
        with pytest.raises(Conflict,match='project_already_active'):
            await s.loops.control(cid,LoopControl(request_key='conflict',expected_revision=old['revision'],action='resume'))
        with s.store.connect(True) as db:
            db.execute('DELETE FROM innovation_loops WHERE id=?',('loop_other',))
        from pydantic import ValidationError
        with pytest.raises(ValidationError):
            await s.loops.control(cid,LoopControl(request_key='too-large',expected_revision=old['revision'],
                action='resume',additional_seconds=86400.))
        after=s.loops.view(cid)
        assert after.state=='completed' and after.max_seconds==300. and after.used_seconds==7.
        assert s.goals.view(cid).state=='completed'
        assert not any(e['kind']=='user_reopened' for e in after.events)
        await s.close()
    asyncio.run(case())


def test_expired_loop_can_extend_and_resume_in_one_request(fixture):
    async def case():
        s,r,v,cid,old,tid=await legacy_completed(fixture)
        with s.store.connect(True) as db:
            doc=s.loops.ledger.get(db,old['id']);doc.update(state='time_exhausted',reason='time_exhausted',charged_seconds=301.)
            s.loops.ledger.save(db,doc,'synthetic_expiry')
            goal=s.goals._latest(db,cid);goal.update(state='budget_exhausted');s.goals._save(db,goal,'synthetic_expiry')
        result=await s.loops.control(cid,LoopControl(request_key='expired-resume',expected_revision=doc['revision'],
            action='resume',additional_seconds=120.))
        assert result.state=='active' and result.max_seconds==420. and result.used_seconds>=301.
        await s.close()
    asyncio.run(case())
