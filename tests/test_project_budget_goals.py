import asyncio,json
from pathlib import Path
import pytest
from test_p1_service import fixture
from test_goals import start,checkpoint,finish,accepted
from test_budget_settings import change,goal as goal_change
from pathoreason.goals import GoalControl
from pathoreason.service import Service


def test_new_goal_continues_past_eight_and_stops_at_project_cap(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture,limit=10)
        assert s.goals.view(cid).turn_limit_mode=='project'
        for i in range(10):
            file=Path(v.workspace)/'outputs'/f'node-{i}.json';file.write_text(json.dumps({'node':i}))
            checkpoint(s,cid,tid,evidence={'files':[f'outputs/node-{i}.json']});await finish(s,r,tid)
            await s.goals.tick()
            if i<9:
                tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
                assert s.goals.view(cid).state=='active'
        g=s.goals.view(cid);assert g.turns_used==10 and g.reason=='acceptance_budget_exhausted'
        assert s.formal.view(v.project_id).used_turns==10 and len(r.calls)==10
        assert '"max_turns": null' in r.calls[-1][3]
        await s.close()
    asyncio.run(case())


def test_project_mode_still_stops_after_two_stagnant_turns(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        for i in range(2):
            checkpoint(s,cid,tid);await finish(s,r,tid);await s.goals.tick()
            if i==0:tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        assert s.goals.view(cid).reason=='goal_no_progress' and len(r.calls)==2
        await s.close()
    asyncio.run(case())


def test_legacy_limit_and_explicit_switch_preserve_pause_usage_and_restart(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        # An old persisted document has no policy field.
        with s.store.connect(True) as db:
            g=s.goals._latest(db,cid);g.pop('turn_limit_mode');g['max_turns']=1
            db.execute('update research_goals set document=? where id=?',(json.dumps(g),g['id']))
        checkpoint(s,cid,tid);await finish(s,r,tid);await s.goals.tick()
        assert s.goals.view(cid).reason=='goal_turn_limit' and s.goals.view(cid).turn_limit_mode=='fixed'
        g=s.goals.view(cid);body=change('share_project',goal={'goal_id':g.id,'expected_revision':g.limit_revision,'turn_limit_mode':'project'})
        result=await s.budgets.update(cid,body)
        assert result.goal.state=='paused' and result.goal.turns_used==1 and result.goal.max_turns==1
        assert result.project.budget_revision==0 and not result.exhausted
        restored=Service(s.store,r,s.config);restored.goals.start=lambda:None
        assert restored.goals.view(cid).turn_limit_mode=='project'
        await restored.goals.tick();assert len(r.calls)==1
        await restored.goals.control(cid,GoalControl(expected_revision=restored.goals.view(cid).revision,action='resume'))
        await restored.goals.tick();await accepted(restored,restored.store.turns(cid)[-1]['id'])
        assert len(r.calls)==2
        await restored.close();await s.close()
    asyncio.run(case())


def test_explicit_limit_remains_fixed_and_switch_resume_is_once(fixture):
    async def case():
        s,r,v,cid,tid,_=await start(fixture)
        await s.budgets.update(cid,change('fixed',goal=goal_change(s,cid,1)))
        checkpoint(s,cid,tid);await finish(s,r,tid);await s.goals.tick()
        g=s.goals.view(cid);assert g.turn_limit_mode=='fixed' and g.state=='budget_exhausted'
        body=change('share_resume',goal={'goal_id':g.id,'expected_revision':g.limit_revision,'turn_limit_mode':'project'},resume={'goal_id':g.id,'expected_revision':g.revision})
        await s.budgets.update(cid,body);await s.budgets.update(cid,body)
        await s.goals.tick();await accepted(s,s.store.turns(cid)[-1]['id'])
        assert len(r.calls)==2 and s.goals.view(cid).turns_used==2
        await s.close()
    asyncio.run(case())
