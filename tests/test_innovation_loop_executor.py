"""Real isolated stdlib worker; never patient data or a research model."""
import asyncio
import json
import shutil
import time
from pathlib import Path
from test_p1_service import fixture,settled
from test_training_executor import environment,setup_plan,wait
from test_innovation_loops import experiment,tool
from test_goals import accepted
from pathoreason.innovation_loop_contracts import LoopStart
from pathoreason.training_contracts import TrainingPlan, TrainingToolInput
from pathoreason.training_files import file_digest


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


def test_frozen_worker_reuses_completed_loop_checkpoint_without_human_approval(fixture, environment):
    script='''import json,os,pathlib
out=pathlib.Path(os.environ['PATHOREASON_OUTPUT_DIR'])
spec=json.load(open(os.environ['PATHOREASON_INPUT_MANIFEST']))
files=spec['files']
value=json.load(open(files[0]['path']))['value'] if files else 0.125
(out/'checkpoint.json').write_text(json.dumps({'value':value}))
(out/'result.json').write_text(json.dumps({'value':value,'reused_checkpoint':bool(files)}))
'''
    s,r,v,cid,request,task,parent,body,_=setup_plan(fixture,environment,script,units=1,study_turns=10)
    base=experiment(s,v.project_id,cid);s.goals.start=lambda:None;r.hold=True
    async def case():
        loop=await s.loops.start(cid,LoopStart(request_key='derived-worker-chain',baseline_experiment_id=base['id'],
            baseline_unit_ids=['unit_base'],max_seconds=120.))
        tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        raw=s.training.account.view(parent.id,v.project_id)
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic producer',rationale='Create a checkpoint'))
        receipt=await asyncio.to_thread(s.loops.call,tool(s,tid,'execute',raw))
        done=await asyncio.to_thread(wait,s,parent.id,v.project_id,20)
        assert done.status=='completed',done.model_dump()
        attempt=done.attempts[0]
        source=Path(attempt['output'])/'checkpoint.json'
        copied=Path(task['code_path']).parent/'inputs'/'copied-checkpoint.json'
        copied.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,copied)
        plan=parent.plan.model_dump()
        plan.update(title='Synthetic checkpoint consumer',inputs=[dict(id='checkpoint',path=str(copied),
            sha256=file_digest(copied),role='development',subject_id='synthetic-derived-checkpoint',prior_test_exposures=0)])
        plan['units'][0]['input_ids']=['checkpoint']
        prepared=s.training.call(TrainingToolInput(turn_id=tid,grant=s.guidance.grant(tid),operation='prepare',
            idempotency_key='derived-consumer-prepare',plan=TrainingPlan.model_validate(plan)))
        child=s.training.account.view(prepared['id'],v.project_id)
        proposal=s.loops.call(tool(s,tid,'propose',child,hypothesis='Synthetic consumer',rationale='Reuse exact checkpoint bytes'))
        assert proposal['derived_inputs'][0]['origin']['run_id']==receipt['run_id']
        launched=await asyncio.to_thread(s.loops.call,tool(s,tid,'execute',child))
        result=await asyncio.to_thread(wait,s,child['id'],v.project_id,20)
        assert result.status=='completed',result.model_dump()
        assert json.loads((Path(result.attempts[0]['output'])/'result.json').read_text())=={
            'value':0.125,'reused_checkpoint':True}
        assert launched['run_id']!=receipt['run_id']
        assert s.loops.view(cid).state=='active' and s.loops.view(cid).max_seconds==120.
        await s.close()
    asyncio.run(case())
