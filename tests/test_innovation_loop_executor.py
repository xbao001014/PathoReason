"""Real isolated stdlib worker; never patient data or a research model."""
import asyncio
import time
from test_p1_service import fixture,settled
from test_training_executor import environment,setup_plan,wait
from test_innovation_loops import experiment,tool
from test_goals import accepted
from pathoreason.innovation_loop_contracts import LoopStart


def test_frozen_supervisor_stops_at_parent_deadline_without_app_tick(fixture,environment):
    script='''import pathlib,os,time
out=pathlib.Path(os.environ['PATHOREASON_OUTPUT_DIR'])
(out/'checkpoint.json').write_text('synthetic partial checkpoint')
time.sleep(30)
(out/'result.json').write_text('must not finish after parent deadline')
'''
    s,r,v,cid,request,task,child,body,_=setup_plan(fixture,environment,script,units=1,study_turns=10)
    base=experiment(s,v.project_id,cid);s.goals.start=lambda:None;r.hold=True
    async def case():
        loop=await s.loops.start(cid,LoopStart(request_key='real-worker-deadline',baseline_experiment_id=base['id'],
            baseline_unit_ids=['unit_base'],max_seconds=30.))
        tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        raw=s.training.account.view(child.id,v.project_id)
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic bounded sleep',rationale='Verify the frozen supervisor deadline'))
        receipt=await asyncio.to_thread(s.loops.call,tool(s,tid,'execute',raw))
        assert receipt['run_id']
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            current=await asyncio.to_thread(s.training.view,child.id,v.project_id)
            if current.attempts:break
            await asyncio.sleep(.05)
        assert current.attempts
        with s.store.connect(True) as db:
            doc=s.loops.ledger.get(db,loop.id);doc['active_since']-=60;doc['active_monotonic']-=60
            s.loops.ledger.save(db,doc,'synthetic_parent_deadline_elapsed')
        # No app tick or stop call: the detached account checks the parent itself.
        done=await asyncio.to_thread(wait,s,child.id,v.project_id,8)
        assert done.status in ('budget_exhausted','stopped')
        assert done.used_wall_seconds<15
        assert done.attempts[0]['charged_seconds']>0
        await s.loops.tick();r.hold=False;await settled(s,tid);await s.loops.tick()
        assert s.loops.view(cid).state=='time_exhausted'
        assert done.attempts[0]['run_id']==receipt['run_id']
        await s.close()
    asyncio.run(case())
