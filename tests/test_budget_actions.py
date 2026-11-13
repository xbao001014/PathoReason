import asyncio
import pytest
from test_p1_service import fixture
from test_goals import start,checkpoint,finish,accepted
from test_budget_settings import change,project,goal
from pathoreason.goals import GoalControl
from pathoreason.persistence import Conflict


def resume(s,cid):
    v=s.goals.view(cid)
    return {'goal_id':v.id,'expected_revision':v.revision}


def test_add_and_continue_is_atomic_idempotent_and_keeps_usage(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture,limit=1)
        await s.budgets.update(cid,change('limit',goal=goal(s,cid,1)))
        checkpoint(s,cid,tid);await finish(s,r,tid);await s.goals.tick()
        view=s.budgets.view(cid);assert set(view.exhausted)=={'project_turns','goal_turns'} and view.resume_available
        with pytest.raises(Conflict,match='goal_turn_limit'):
            await s.budgets.update(cid,change('incomplete',project=project(4),resume=resume(s,cid)))
        assert s.budgets.view(cid).project.budget_revision==0
        body=change('add_continue',project=project(4),goal=goal(s,cid,4),resume=resume(s,cid))
        result=await s.budgets.update(cid,body)
        assert result.goal.state=='active' and result.project.used_turns==1 and result.goal.turns_used==1
        await s.budgets.update(cid,body)
        await asyncio.gather(s.goals.tick(),s.goals.tick());follow=s.store.turns(cid)[-1]['id'];await accepted(s,follow)
        assert len(s.store.turns(cid))==2
        await s.goals.control(cid,GoalControl(expected_revision=s.goals.view(cid).revision,action='pause'))
        await s.budgets.update(cid,body)
        assert s.goals.view(cid).state=='paused'
        with s.store.connect() as db:assert db.execute("select count(*) from budget_changes where request_key='add_continue'").fetchone()[0]==1
        await s.close()
    asyncio.run(case())


def test_add_continue_does_not_bypass_fault_or_changed_goal(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        await finish(s,r,tid)
        with s.store.connect(True) as db:
            g=s.goals._latest(db,cid);g.update(state='blocked',reason='runtime_permissions_unavailable');s.goals._save(db,g,'fixture_fault')
        assert not s.budgets.view(cid).resume_available
        with pytest.raises(Conflict,match='budget_resume_blocked'):
            await s.budgets.update(cid,change(project=project(),resume=resume(s,cid)))
        assert s.formal.view(v.project_id).budget_revision==0
        await s.budgets.update(cid,change('save_only',project=project()))
        assert s.goals.view(cid).reason=='runtime_permissions_unavailable'
        old=resume(s,cid)
        await s.goals.control(cid,GoalControl(expected_revision=old['expected_revision'],action='pause'))
        with pytest.raises(Conflict,match='goal_changed'):
            await s.budgets.update(cid,change('stale',project=project(24,1),resume=old))
        assert s.formal.view(v.project_id).budget.max_turns==20
        await s.close()
    asyncio.run(case())
