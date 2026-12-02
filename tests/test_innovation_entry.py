"""Mode consent precedes any first innovation turn; isolated receipts and fake runtime."""
import asyncio
import json
from pathlib import Path
import pytest
from pathoreason.stages import StageSwitch
from pathoreason.persistence import Conflict
from pathoreason.innovation_loop_contracts import LoopStart
from test_p1_service import fixture
from test_goals import start,finish,accepted
from test_stages import deliver
from test_innovation_loops import experiment


async def ready_baseline(fixture):
    s,r,v,cid,tid,request=await start(fixture)
    with s.store.connect(True) as db:
        w=s.stages.get(db,v.project_id);w['stage_id']='baseline';s.stages.save(db,w,'synthetic_baseline_setup')
    base=experiment(s,v.project_id,cid)
    deliver(s,cid,tid,v.workspace,base['run_id']);await finish(s,r,tid)
    r.hold=False
    async def call(*a,**k):return []
    r.call=call
    return s,r,v,cid,request,base,s.stages.view(cid)


def test_unspecified_mode_does_not_switch_or_dispatch(fixture):
    async def case():
        s,r,v,cid,_,_,stage=await ready_baseline(fixture)
        count=len(r.calls);budget=s.formal.view(v.project_id).model_dump()
        with pytest.raises(Conflict,match='innovation_mode_required'):
            await s.stages.switch(cid,StageSwitch(expected_revision=stage.revision))
        assert s.stages.view(cid)==stage and len(s.store.conversations(v.project_id))==1
        await s.goals.tick();assert len(r.calls)==count and s.formal.view(v.project_id).model_dump()==budget
        await s.close()
    asyncio.run(case())


def test_guided_handoff_persists_choice_and_only_then_activates_goal(fixture):
    async def case():
        s,r,v,cid,_,_,stage=await ready_baseline(fixture)
        old=s.goals.view(cid);called=[];s.goals.start=lambda:called.append(True)
        result=await s.stages.switch(cid,StageSwitch(expected_revision=stage.revision,innovation_mode='guided',innovation_preferences='关注跨种子稳定性'))
        assert result.innovation_mode=='guided' and not result.innovation_entry_pending and called==[True]
        assert s.goals.view(result.conversation_id).id==old.id
        assert s.goals.view(result.conversation_id).state=='active'
        assert s.goals.view(result.conversation_id).turns_used==old.turns_used
        assert result.incoming_handoff==stage.handoff
        assert 'one idea at a time' in s.stages.prompt(result.conversation_id)
        assert '关注跨种子稳定性' in s.stages.prompt(result.conversation_id)
        with s.store.connect() as db:g=s.goals._latest(db,result.conversation_id)
        assert g['user_instructions'][-1]['source']=='innovation_mode_choice'
        await s.close()
    asyncio.run(case())


def test_autonomous_handoff_waits_without_first_idea_and_replays_exact_choice(fixture):
    async def case():
        s,r,v,cid,request,_,stage=await ready_baseline(fixture)
        called=[];s.goals.start=lambda:called.append(True)
        budget=s.formal.view(v.project_id).budget.model_dump();used=s.formal.view(v.project_id).used_turns
        choice=StageSwitch(expected_revision=stage.revision,innovation_mode='autonomous',innovation_preferences='优先稳定性')
        result=await s.stages.switch(cid,choice)
        assert result.innovation_entry_pending and result.innovation_mode=='autonomous'
        assert result.innovation_preferences=='优先稳定性'
        assert s.goals.view(result.conversation_id) is None and s.goals.view(cid).state=='paused'
        assert s.stages.view(result.conversation_id).incoming_handoff==stage.handoff
        await s.goals.tick();assert not s.store.turns(result.conversation_id) and called==[]
        with pytest.raises(Conflict,match='innovation_loop_setup_required'):
            await s.submit(result.conversation_id,{**request,'request_key':'premature','text':'先开始第一个想法'})
        assert s.formal.view(v.project_id).used_turns==used and s.formal.view(v.project_id).budget.model_dump()==budget
        assert (await s.stages.switch(cid,choice)).conversation_id==result.conversation_id
        for changed in [dict(innovation_mode='guided'),dict(innovation_preferences='不同偏好')]:
            with pytest.raises(Conflict,match='stage_switch_choice_changed'):
                await s.stages.switch(cid,choice.model_copy(update=changed))
        assert len(s.store.conversations(v.project_id))==2
        await s.close()
    asyncio.run(case())


def test_delegation_starts_in_handoff_window_with_exact_context_and_single_goal(fixture):
    async def case():
        s,r,v,cid,_,base,stage=await ready_baseline(fixture)
        dest=(await s.stages.switch(cid,StageSwitch(expected_revision=stage.revision,innovation_mode='autonomous'))).conversation_id
        s.goals.start=lambda:None;r.hold=True
        body=LoopStart(request_key='synthetic_delegation',baseline_experiment_id=base['id'],baseline_unit_ids=['unit_base'],max_seconds=300)
        loop=await s.loops.start(dest,body);await accepted(s,s.store.turns(dest)[0]['id'])
        assert loop.conversation_id==dest and len(s.store.conversations(v.project_id))==2
        view=s.stages.view(dest);assert not view.innovation_entry_pending and view.innovation_mode=='autonomous'
        assert view.incoming_handoff==stage.handoff and s.goals.view(dest).id==loop.goal_id
        assert 'FIVE-STAGE WORKFLOW' in r.calls[-1][3] and 'source_stage' in r.calls[-1][3]
        assert 'one idea at a time' not in r.calls[-1][3]
        again=await s.loops.start(dest,body);assert again.id==loop.id and len(s.store.turns(dest))==1
        await s.close()
    asyncio.run(case())


def test_existing_innovation_switch_preserves_drafts_and_rebinds_stage_context(fixture):
    async def case():
        s,r,v,cid,request,base,stage=await ready_baseline(fixture)
        dest=(await s.stages.switch(cid,StageSwitch(expected_revision=stage.revision,innovation_mode='guided'))).conversation_id
        # Existing guided preparation is retained when the user delegates a loop.
        with s.store.connect(True) as db:
            g=s.goals._latest(db,dest);g.update(state='waiting_input',reason='agent_needs_input');s.goals._save(db,g,'synthetic_wait')
        draft=experiment(s,v.project_id,dest,name='prepared',status='draft')
        r.hold=True
        body=LoopStart(request_key='switch_existing',baseline_experiment_id=base['id'],baseline_unit_ids=['unit_base'],max_seconds=300)
        loop=await s.loops.start(dest,body);assert loop.conversation_id!=dest
        new=s.stages.view(loop.conversation_id)
        assert new.conversation_id==loop.conversation_id and new.incoming_handoff==stage.handoff
        assert new.innovation_mode=='autonomous' and not new.innovation_entry_pending
        assert s.goals.view(dest).state=='paused' and s.goals.view(dest).continued_in==loop.conversation_id
        assert s.training.account.view(draft['id'],v.project_id)['plan']==draft['plan']
        assert (await s.loops.start(dest,body)).conversation_id==loop.conversation_id
        await s.close()
    asyncio.run(case())
