"""User feedback must resume its delegated loop in the same turn transaction."""
import asyncio
import json
from pathlib import Path

import pytest
from test_p1_service import fixture,settled
from test_innovation_loops import started
from test_goals import accepted,finish
from pathoreason.guidance import OfferInput
from pathoreason.goals import GoalCheckpoint
from pathoreason.innovation_loop_contracts import LoopControl
from pathoreason.persistence import Conflict


async def awaiting_feedback(fixture,structured=True):
    s,r,v,cid,loop,tid,_=await started(fixture,seconds=300)
    receipt=None
    if structured:
        receipt=s.guidance.publish(OfferInput(turn_id=tid,grant=s.guidance.grant(tid),kind='clarification',
            question='在当前冻结边界内选下一步？',options=[{'id':'inside','label':'在原边界内继续','scope':'continue'},
                                                     {'id':'inspect','label':'仅检查现有状态','scope':'inspect'}]))
    else:
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
            outcome='needs_input',summary='需要一个范围内的选择',next_action='等待反馈'))
    await finish(s,r,tid);await s.loops.tick()
    assert s.loops.view(cid).state=='waiting_input' and s.goals.view(cid).state=='waiting_input'
    return s,r,v,cid,loop,tid,receipt


def feedback_request(receipt,key='user_feedback'):
    return dict(request_key=key,text='在原边界内继续',model='deepseek-v4-pro',skill_id=None,
        execution_mode='research',goal_mode='continuous',artifact_ids=[],
        **({'guidance_selection':{'guidance_id':receipt['guidance_id'],'option_id':'inside'}} if receipt else {}))


@pytest.mark.parametrize('structured',[True,False])
def test_user_feedback_resumes_loop_before_native_dispatch_without_rebudget(fixture,structured):
    async def case():
        s,r,v,cid,loop,source,receipt=await awaiting_feedback(fixture,structured)
        before=s.loops.current(cid);limits=s.formal.view(v.project_id).budget.model_dump();count=len(r.calls)
        request=feedback_request(receipt)
        one,two=await asyncio.gather(s.submit(cid,request),s.submit(cid,request))
        tid=one['turn']['id'];assert tid==two['turn']['id']
        await accepted(s,tid)
        current=s.loops.current(cid)
        assert current['id']==before['id'] and current['goal_id']==before['goal_id'] and current['state']=='active'
        for key in ['baseline','boundary','metric','max_seconds','charged_seconds','active_since','active_monotonic','clock_boot_id']:
            assert current[key]==before[key]
        assert s.formal.view(v.project_id).budget.model_dump()==limits
        assert s.formal.view(v.project_id).used_turns==2 and len(r.calls)==count+1
        assert '在原边界内继续' in r.calls[-1][3]
        events=[e for e in s.loops.view(cid).events if e['kind']=='user_feedback_received']
        assert len(events)==1 and events[0]['turn_id']==tid
        if receipt:assert s.guidance.view(source).selected_turn_id==tid
        await s.close()
    asyncio.run(case())


def test_rejected_or_rolled_back_feedback_does_not_resume_or_consume_choice(fixture,monkeypatch):
    async def case():
        s,r,v,cid,loop,source,receipt=await awaiting_feedback(fixture)
        before=s.loops.current(cid);request=feedback_request(receipt)
        with pytest.raises(ValueError,match='text_mismatch'):
            await s.submit(cid,{**request,'text':'different hidden instruction'})
        assert s.loops.current(cid)==before and s.guidance.view(source).status=='available'
        original=s.loops.bind
        def fail(db,context,turn,request):
            original(db,context,turn,request)
            raise Conflict('synthetic_after_feedback_binding')
        monkeypatch.setattr(s.loops,'bind',fail)
        with pytest.raises(Conflict,match='after_feedback_binding'):await s.submit(cid,request)
        assert s.loops.current(cid)==before and s.guidance.view(source).status=='available'
        assert len(s.store.turns(cid))==1 and s.goals.view(cid).state=='waiting_input'
        await s.close()
    asyncio.run(case())


def test_expired_feedback_rejected_before_turn_or_choice_consumption(fixture):
    async def case():
        s,r,v,cid,loop,source,receipt=await awaiting_feedback(fixture)
        with s.store.connect(True) as db:
            d=s.loops.ledger.get(db,loop.id);d['active_since']-=1000;d['active_monotonic']-=1000;s.loops.ledger.save(db,d,'synthetic_expiry')
        before=s.loops.current(cid)
        with pytest.raises(Conflict,match='innovation_loop_time_exhausted'):await s.submit(cid,feedback_request(receipt))
        assert s.loops.current(cid)==before and len(s.store.turns(cid))==1 and s.guidance.view(source).status=='available'
        await s.close()
    asyncio.run(case())


def test_user_pause_survives_a_continuous_status_question(fixture):
    async def case():
        s,r,v,cid,loop,source,_=await awaiting_feedback(fixture,False)
        paused=await s.loops.control(cid,LoopControl(request_key='pause',expected_revision=s.loops.view(cid).revision,action='pause'))
        assert paused.state=='paused'
        before=s.loops.current(cid)
        request=feedback_request(None);request['text']='解释目前状态'
        r.hold=False
        turn=await s.submit(cid,request);await settled(s,turn['turn']['id'])
        assert s.loops.current(cid)==before and s.goals.view(cid).state=='paused'
        assert s.goals.link(turn['turn']['id']) is None
        await s.close()
    asyncio.run(case())


def test_pending_choice_does_not_hide_a_later_goal_failure(fixture):
    async def case():
        s,r,v,cid,loop,source,_=await awaiting_feedback(fixture,False)
        with s.store.connect(True) as db:
            g=s.goals._latest(db,cid);g.update(state='blocked',reason='goal_turn_failed');s.goals._save(db,g,'synthetic_legacy_failure')
        await s.loops.tick();view=s.loops.view(cid)
        assert view.state=='blocked' and view.reason=='goal_turn_failed'
        count=len(s.store.turns(cid))
        with pytest.raises(Conflict,match='innovation_loop_not_active'):await s.submit(cid,feedback_request(None))
        assert len(s.store.turns(cid))==count
        await s.close()
    asyncio.run(case())


def test_public_resume_recovers_a_consumed_pre_dispatch_feedback_failure(fixture,monkeypatch):
    async def case():
        s,r,v,cid,loop,source,receipt=await awaiting_feedback(fixture)
        before=s.loops.current(cid)
        # Historical binder consumed the choice but left its loop waiting.
        with monkeypatch.context() as m:
            m.setattr(s.loops,'bind',lambda *args:None)
            failed=await s.submit(cid,feedback_request(receipt));failed_tid=failed['turn']['id']
            await settled(s,failed_tid);s.goals.process(failed_tid)
        row=s.store.turn(failed_tid)
        assert row['status']=='failed' and row['dispatch_state']=='pending'
        assert json.loads(row['document'])['error_code']=='runtime_Conflict'
        assert s.guidance.view(source).selected_turn_id==failed_tid
        await s.loops.tick()
        view=s.loops.view(cid);assert view.state=='blocked'
        restored=await s.loops.control(cid,LoopControl(request_key='recover_feedback',expected_revision=view.revision,action='resume'))
        assert restored.id==loop.id and restored.goal_id==loop.goal_id and restored.state=='active'
        assert restored.max_seconds==before['max_seconds'] and restored.baseline==before['baseline']
        await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        assert tid!=failed_tid and s.store.turn(failed_tid)['status']=='failed'
        assert s.guidance.view(source).selected_turn_id==failed_tid
        assert '在原边界内继续' in r.calls[-1][3]
        assert len(s.store.turns(cid))==3
        await s.close()
    asyncio.run(case())
