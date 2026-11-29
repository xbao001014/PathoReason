"""Real frozen stdlib worker; no patient data and no research model invocation."""
import asyncio,json,time
from test_p1_service import fixture,settled
from test_training_executor import environment,setup_plan,wait
from test_innovation_loops import experiment,tool
from test_goals import accepted
from test_research_graph_strategy import select,node_ref
from pathoreason.innovation_loop_contracts import LoopStart
from pathoreason.training_contracts import TrainingPlan


def test_graph_receipts_update_through_deadline_without_phantom_review(fixture,environment):
    script='''import pathlib,os,time,json
out=pathlib.Path(os.environ['PATHOREASON_OUTPUT_DIR'])
(out/'checkpoint.json').write_text('synthetic checkpoint')
time.sleep(2)
(out/'result.json').write_text('synthetic completion')
(out/'metrics.json').write_text(json.dumps({'best_val_macro_auc':0.60}))
'''
    s,r,v,cid,request,task,child,body,_=setup_plan(fixture,environment,script,units=2,study_turns=10)
    plan=child.plan.model_dump()
    for unit in plan['units']:unit['output_files'].append('metrics.json')
    child=s.training.prepare(v.project_id,cid,body.model_copy(update={'idempotency_key':'graph-metric-plan','plan':TrainingPlan.model_validate(plan)}),{'kind':'engineering_fixture'})
    base=experiment(s,v.project_id,cid);s.goals.start=lambda:None;r.hold=True
    async def case():
        loop=await s.loops.start(cid,LoopStart(request_key='graph-frozen-worker',baseline_experiment_id=base['id'],baseline_unit_ids=['unit_base'],max_seconds=60.,research_strategy='graph'))
        tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        candidate,decision=select(s,cid,tid)
        raw=s.training.account.view(child.id,v.project_id)
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Synthetic minimal intervention',rationale='Trace real receipts',graph_plan=node_ref(candidate),graph_decision=node_ref(decision)))
        launch=await asyncio.to_thread(s.loops.call,tool(s,tid,'execute',raw))
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            current=await asyncio.to_thread(s.training.view,child.id,v.project_id)
            if current.attempts:break
            await asyncio.sleep(.05)
        assert current.attempts
        graph=s.loops.graph.snapshot(cid)
        assert any(n.type=='experiment' and n.execution_state=='running' for n in graph.nodes)
        with s.store.connect(True) as db:
            doc=s.loops.ledger.get(db,loop.id);doc['max_seconds']=.001
            s.loops.ledger.save(db,doc,'synthetic_admission_deadline')
        await s.loops.tick()
        done=await asyncio.to_thread(wait,s,child.id,v.project_id,15)
        assert done.status=='completed' and len(done.attempts)==2
        r.hold=False;await settled(s,tid);await s.loops.tick()
        final=s.loops.graph.snapshot(cid)
        assert final.loop_state=='time_exhausted'
        exp=next(n for n in final.nodes if n.type=='experiment')
        assert exp.facts['run_id']==launch['run_id'] and exp.facts['metric']['mean']==.60
        assert exp.facts['needs_review'] and exp.execution_state=='completed'
        assert not any(n.type=='review' for n in final.nodes)
        await s.close()
    asyncio.run(case())
