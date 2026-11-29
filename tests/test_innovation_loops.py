"""Isolated host/Agent control fixtures; no research model or patient training."""
import asyncio
import json
import time
from pathlib import Path
import pytest
from test_p1_service import fixture,settled
from test_p5_entry import study,formal_runtime
from test_goals import accepted,finish
from pathoreason.persistence import Conflict,encoded,uid
from pathoreason.training_contracts import TrainingPlan
from pathoreason.training_service import plan_scope
from pathoreason.training_files import digest,file_digest
from pathoreason.innovation_loop_contracts import LoopStart,LoopControl,LoopTool
from pathoreason.innovation_loops import InnovationLoops,read_metrics
from pathoreason.goals import GoalCheckpoint


def experiment(s,pid,cid,name='base',score=.65,status='completed',parameters=None):
    plan=TrainingPlan(title='Synthetic '+name,task_id='task_fixture',snapshot_id='a'*64,environment_id='b'*64,
        protocol='Synthetic fixed development comparison',units=[dict(id='unit_'+name,label=name,
        entrypoint='runner.py',parameters=parameters or {'seed':42,'fold':0,'model_name':'synthetic'},output_files=['metrics.json'])]).model_dump()
    doc=dict(id='exp_'+name,project_id=pid,conversation_id=cid,revision=1,plan=plan,
             plan_digest=digest(plan),scope_digest=plan_scope(plan),status=status,authorized=status=='completed',
             budget=None,run_id='train_'+name if status=='completed' else None,controller=None,error=None)
    with s.training.account.db() as db:
        db.execute('INSERT INTO training_experiments VALUES(?,?,?)',(doc['id'],pid,json.dumps(doc)))
        if status=='completed':
            output=s.data/'synthetic-receipts'/name;output.mkdir(parents=True)
            path=output/'metrics.json';path.write_text(json.dumps({'best_val_macro_auc':score}))
            attempt=dict(id='attempt_'+name,experiment_id=doc['id'],unit_id='unit_'+name,run_id=doc['run_id'],
                         status='completed',phase='fit',scope_digest=doc['scope_digest'],plan_digest=doc['plan_digest'],
                         charged_seconds=1.,observed_seconds=1.,gpu=False,output=str(output),files={'metrics.json':file_digest(path)})
            db.execute('INSERT INTO training_attempts VALUES(?,?,?,?)',(attempt['id'],doc['id'],attempt['unit_id'],json.dumps(attempt)))
    return doc


async def started(fixture,target=None,seconds=30.,direction='maximize',research_strategy='legacy'):
    s,_,_,r=fixture;formal_runtime(r);v=study(s,turns=20)
    cid=s.store.conversations(v.project_id)[0]['id'];s.goals.start=lambda:None;r.hold=True
    base=experiment(s,v.project_id,cid)
    body=LoopStart(research_strategy=research_strategy,request_key='loop_start',baseline_experiment_id=base['id'],baseline_unit_ids=['unit_base'],
                   max_seconds=seconds,metric={'target':target,'direction':direction})
    view=await s.loops.start(cid,body)
    tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
    return s,r,v,cid,view,tid,body


def tool(s,tid,operation,doc,**kwargs):
    return LoopTool(turn_id=tid,grant=s.guidance.grant(tid),operation=operation,
                    idempotency_key=uid('req'),experiment_id=doc['id'],expected_revision=doc['revision'],**kwargs)


def review_round(s,tid,v,cid,name,score,*,confirmation=False,parent=None):
    child=experiment(s,v.project_id,cid,name,status='draft')
    proposed=s.loops.call(tool(s,tid,'propose',child,hypothesis='Synthetic distinct hypothesis '+name,
                             rationale='Test receipt driven decisions',confirmation=confirmation,parent_round_id=parent))
    with s.training.account.db() as db:
        raw=s.training.account.get(db,child['id']);raw.update(status='completed',run_id='train_'+name)
        s.training.account.save(db,raw)
        output=s.data/'synthetic-receipts'/name;output.mkdir(parents=True)
        path=output/'metrics.json';path.write_text(json.dumps({'best_val_macro_auc':score}))
        attempt=dict(id='attempt_'+name,experiment_id=child['id'],unit_id='unit_'+name,run_id=raw['run_id'],
                     status='completed',phase='fit',scope_digest=raw['scope_digest'],plan_digest=raw['plan_digest'],
                     charged_seconds=1.,observed_seconds=1.,gpu=False,output=str(output),files={'metrics.json':file_digest(path)})
        db.execute('INSERT INTO training_attempts VALUES(?,?,?,?)',(attempt['id'],raw['id'],attempt['unit_id'],json.dumps(attempt)))
    reviewed=s.loops.call(tool(s,tid,'review',raw,conclusion='Synthetic evidence only',next_action='Choose another discriminating direction'))
    return raw,proposed,reviewed


def test_start_binds_same_project_goal_and_budget_and_replay_does_not_restart(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture)
        assert view.baseline['metric']['mean']==.65 and view.goal_id==s.goals.view(cid).id
        assert s.formal.view(v.project_id).used_turns==1
        assert s.formal.view(v.project_id).budget.max_turns==1000
        first=(s.loops.current(cid)['active_since'],view.max_seconds)
        again=await s.loops.start(cid,body)
        assert again.id==view.id and len(s.store.turns(cid))==1
        assert first==(s.loops.current(cid)['active_since'],again.max_seconds)
        assert 'HOST AUTONOMOUS INNOVATION DELEGATION' in r.calls[-1][3]
        await s.close()
    asyncio.run(case())


def test_two_rounds_update_best_and_unmet_target_cannot_complete(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture,target=.9)
        _,first,_=review_round(s,tid,v,cid,'first',.66)
        _,second,_=review_round(s,tid,v,cid,'second',.72,parent=first['round_id'])
        assert s.loops.view(cid).best_result['mean']==.72
        path=Path(v.workspace)/'outputs/review.md';path.write_text('Synthetic two-round result, target unmet')
        with pytest.raises(Conflict,match='target_not_met_continue'):
            s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),
                expected_revision=s.goals.view(cid).revision,outcome='completed',summary='Cannot finish',evidence={'files':['outputs/review.md']}))
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),
            expected_revision=s.goals.view(cid).revision,outcome='continue',summary='Two rounds reviewed',
            next_action='Propose a third distinct hypothesis',evidence={'files':['outputs/review.md']}))
        await finish(s,r,tid);await s.goals.tick()
        follow=s.store.turns(cid)[-1]['id'];await accepted(s,follow)
        assert follow!=tid and s.goals.view(cid).state=='active'
        assert len(s.loops.view(cid).rounds)==2 and s.loops.view(cid).state=='active'
        await s.close()
    asyncio.run(case())


def test_confirmation_requires_prior_screening_and_complete_matching_evidence(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture,target=.7)
        child=experiment(s,v.project_id,cid,'premature',status='draft')
        with pytest.raises(Conflict,match='confirmation_requires_screening'):
            s.loops.call(tool(s,tid,'propose',child,hypothesis='Premature claim',rationale='Synthetic',confirmation=True))
        _,parent,_=review_round(s,tid,v,cid,'screen',.72)
        _,_,result=review_round(s,tid,v,cid,'confirm',.71,confirmation=True,parent=parent['round_id'])
        assert result['result']['confirmed']
        path=Path(v.workspace)/'outputs/result.md';path.write_text('Synthetic confirmed result')
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),
            expected_revision=s.goals.view(cid).revision,outcome='completed',summary='Synthetic threshold confirmed',
            evidence={'files':['outputs/result.md']}))
        await finish(s,r,tid)
        assert s.loops.view(cid).state=='target_met'
        assert s.loops.view(cid).scientific_approval is False
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('change,error',[
    ({'memory_gib':32},'resource_outside'),
    ({'gpu_uuid':'GPU-12345678-1234-1234-1234-123456789012'},'resource_outside'),
    ({'evaluation':'previously_exposed'},'validation_only'),
    ({'inputs':[{'id':'file_foreign','path':'/foreign','sha256':'0'*64,'role':'development','subject_id':'foreign'}]},'input_outside')])
def test_delegation_rejects_resource_data_and_test_scope_changes(fixture,change,error):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture)
        doc=experiment(s,v.project_id,cid,'foreign',status='draft');doc['plan'].update(change)
        with pytest.raises(Conflict,match=error):s.loops.validate_plan(s.loops.current(cid),doc['plan'])
        await s.close()
    asyncio.run(case())


def test_pause_resume_and_duplicate_pause_never_reactivate_old_work(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture)
        pause=LoopControl(request_key='pause',expected_revision=view.revision,action='pause')
        await s.loops.control(cid,pause)
        r.hold=False;await settled(s,tid);await s.loops.tick()
        paused=s.loops.view(cid);assert paused.state=='paused'
        charged=paused.used_seconds;await asyncio.sleep(.02)
        assert s.loops.view(cid).used_seconds==charged
        await s.loops.control(cid,pause)
        assert s.loops.view(cid).state=='paused'
        await s.loops.control(cid,LoopControl(request_key='resume',expected_revision=paused.revision,action='resume'))
        assert s.loops.view(cid).state=='active' and s.loops.view(cid).used_seconds>=charged
        await s.loops.control(cid,pause)
        assert s.loops.view(cid).state=='active'  # replay cannot change a newer state
        await s.close()
    asyncio.run(case())


def test_expiration_aborts_model_and_settles_without_another_model_call(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture)
        with s.store.connect(True) as db:
            doc=s.loops.ledger.get(db,view.id);doc['active_since']-=60;doc['active_monotonic']-=60
            s.loops.ledger.save(db,doc,'fixture_expired')
        await s.loops.tick();r.hold=False;await settled(s,tid);await s.goals.tick()
        assert s.loops.view(cid).state=='time_exhausted' and len(r.calls)==1
        assert s.goals.view(cid).state=='budget_exhausted'
        assert s.formal.view(v.project_id).used_turns==1
        expired=s.loops.view(cid)
        await s.loops.control(cid,LoopControl(request_key='extend-expired',expected_revision=expired.revision,action='extend',additional_seconds=120.))
        extended=s.loops.view(cid)
        assert extended.state=='paused' and extended.max_seconds==150.
        assert s.goals.view(cid).state=='paused'
        await s.loops.control(cid,LoopControl(request_key='resume-extended',expected_revision=extended.revision,action='resume'))
        assert s.loops.view(cid).state=='active' and s.loops.view(cid).used_seconds>=expired.used_seconds
        await s.close()
    asyncio.run(case())


def test_metrics_cannot_be_forged_changed_or_selected_from_test(fixture):
    s,_,_,r=fixture;v=study(s,turns=20);cid=s.store.conversations(v.project_id)[0]['id']
    doc=experiment(s,v.project_id,cid);metric=LoopStart(research_strategy='legacy',request_key='x',baseline_experiment_id=doc['id'],baseline_unit_ids=['unit_base'],max_seconds=30).metric.model_dump()
    with pytest.raises(ValueError,match='validation_metric_required'):
        read_metrics(s.training,doc,['unit_base'],{**metric,'path':['test','auc']})
    path=s.data/'synthetic-receipts/base/metrics.json';path.write_text('{"best_val_macro_auc":0.99}')
    with pytest.raises(Conflict,match='metric_evidence_changed'):read_metrics(s.training,doc,['unit_base'],metric)


def test_existing_waiting_goal_gets_separate_conversation_and_start_replay(fixture):
    from test_goals import start
    async def case():
        s,r,v,cid,tid,old_request=await start(fixture)
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
            outcome='needs_input',summary='Historical task waits for a decision'))
        await finish(s,r,tid)
        original=s.goals.view(cid).model_dump();base=experiment(s,v.project_id,cid)
        body=LoopStart(research_strategy='legacy',request_key='new-loop',baseline_experiment_id=base['id'],baseline_unit_ids=['unit_base'],max_seconds=30.)
        loop=await s.loops.start(cid,body);await accepted(s,s.store.turns(loop.conversation_id)[-1]['id'])
        assert loop.conversation_id!=cid and loop.project_id==v.project_id
        assert s.goals.view(cid).model_dump()==original
        assert (await s.loops.start(cid,body)).id==loop.id
        assert len(s.store.conversations(v.project_id))==2
        await s.close()
    asyncio.run(case())


def test_completion_rechecks_reviewed_files_and_draft_is_not_an_experiment_result(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture)
        draft=experiment(s,v.project_id,cid,'not_run',status='draft')
        s.loops.call(tool(s,tid,'propose',draft,hypothesis='Not executed',rationale='Synthetic'))
        with pytest.raises(Conflict,match='terminal_receipt_required'):
            s.loops.call(tool(s,tid,'review',draft,conclusion='Cannot claim this result',next_action='Execute'))
        raw,_,_=review_round(s,tid,v,cid,'complete',.7)
        path=s.data/'synthetic-receipts/complete/metrics.json';path.write_text('{"best_val_macro_auc":0.99}')
        with s.store.connect(True) as db:
            with pytest.raises(Conflict,match='metric_evidence_changed'):s.loops.completion(db,tid)
        await s.close()
    asyncio.run(case())


def test_context_handoff_retains_loop_deadline_and_authority(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture,seconds=60.)
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
            outcome='continue',summary='Synthetic saved progress',next_action='Continue'))
        await finish(s,r,tid)
        with s.store.connect(True) as db:
            goal=s.goals._latest(db,cid);goal.update(state='blocked',reason='context_window_requires_compaction_or_handoff')
            s.goals._save(db,goal,'synthetic_context_limit')
        before=s.loops.current(cid)
        r.hold=False  # Native session is idle after the completed synthetic turn.
        async def native_read(*args,**kwargs):return []
        r.call=native_read
        await s.loops.tick()
        after=s.loops.current(cid)
        assert after['id']==before['id'] and after['conversation_id']!=cid
        assert after['active_since']==before['active_since'] and after['max_seconds']==before['max_seconds']
        assert after['goal_id']==before['goal_id'] and after['state']=='active'
        await s.close()
    asyncio.run(case())


def test_loop_cannot_repair_old_experiments_or_launch_unbound_new_plan(fixture,monkeypatch):
    from pathoreason.training_contracts import TrainingToolInput
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture)
        before=s.training.account.view('exp_base',v.project_id)
        with pytest.raises(Conflict,match='experiment_outside_delegation'):
            s.training.call(TrainingToolInput(turn_id=tid,grant=s.guidance.grant(tid),operation='repair',
                experiment_id='exp_base',expected_revision=1,snapshot_id='a'*64,reason='Cannot touch baseline',idempotency_key='blocked'))
        child=experiment(s,v.project_id,cid,'unbound',status='draft')
        monkeypatch.setattr(s.training,'readiness',lambda:{'available':True})
        with pytest.raises(Conflict,match='propose_before_execute'):
            s.training.launch(child['id'],v.project_id,{'kind':'agent','turn_id':tid},1)
        assert s.training.account.view('exp_base',v.project_id)==before
        assert s.training.account.view(child['id'],v.project_id)['run_id'] is None
        await s.close()
    asyncio.run(case())


def test_target_revision_pauses_preserves_time_and_legacy_resume_controls_loop(fixture):
    from pathoreason.goals import GoalControl
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture)
        await s.loops.control(cid,LoopControl(request_key='revise',expected_revision=view.revision,action='revise',
            improvement=.02,suggestions='Synthetic revised priority'))
        r.hold=False;await settled(s,tid);await s.loops.tick()
        paused=s.loops.view(cid);assert paused.state=='paused'
        assert paused.baseline['target']==pytest.approx(.67) and paused.max_seconds==view.max_seconds
        assert paused.suggestions=='Synthetic revised priority'
        await s.goals.control(cid,GoalControl(expected_revision=s.goals.view(cid).revision,action='resume'))
        assert s.loops.view(cid).state=='active' and s.loops.view(cid).used_seconds>=paused.used_seconds
        await s.close()
    asyncio.run(case())


def test_explicit_big_loop_acceptance_requires_two_executed_reviews(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture)
        with s.store.connect(True) as db:
            doc=s.loops.ledger.get(db,view.id);doc['minimum_rounds']=2;s.loops.ledger.save(db,doc,'synthetic_two_round_acceptance')
        _,first,_=review_round(s,tid,v,cid,'first_real_review',.68)
        with s.store.connect(True) as db:
            with pytest.raises(Conflict,match='more_reviewed_rounds_required'):s.loops.completion(db,tid)
        review_round(s,tid,v,cid,'second_real_review',.69,parent=first['round_id'])
        with s.store.connect(True) as db:
            with pytest.raises(Conflict,match='budget_remaining_continue'):s.loops.completion(db,tid)
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('score', [.60, .75])
@pytest.mark.parametrize('answer_only', [False, True])
def test_time_only_loop_cannot_finish_after_reviews_or_shrink_to_a_subproblem(fixture, score, answer_only):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture,seconds=300.)
        with s.store.connect(True) as db:
            doc=s.loops.ledger.get(db,view.id);doc['minimum_rounds']=2;s.loops.ledger.save(db,doc,'synthetic_minimum')
        _,parent,_=review_round(s,tid,v,cid,'mechanism_first',score)
        review_round(s,tid,v,cid,'mechanism_second',score,parent=parent['round_id'])
        path=Path(v.workspace)/'outputs/mechanism-summary.md';path.write_text('Synthetic subproblem evidence')
        before=s.goals.view(cid).model_dump()
        with pytest.raises(Conflict,match='budget_remaining_continue'):
            s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),
                expected_revision=before['revision'],outcome='completed',summary='Mechanism answered; summary delivered',
                completion_criteria=['Finish this mechanism question'],answer_only=answer_only,
                evidence={'files':['outputs/mechanism-summary.md']}))
        assert s.goals.view(cid).model_dump()==before
        assert s.loops.view(cid).state=='active' and s.loops.view(cid).remaining_seconds>250
        # Correcting the rejected completion must actually schedule the next turn/experiment.
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),
            expected_revision=before['revision'],outcome='continue',summary='Keep negative and positive evidence',
            next_action='Try another in-scope optimization hypothesis',evidence={'files':['outputs/mechanism-summary.md']}))
        await finish(s,r,tid);await s.goals.tick()
        follow=s.store.turns(cid)[-1]['id'];await accepted(s,follow)
        assert follow!=tid and s.goals.view(cid).state=='active'
        r.hold=True
        review_round(s,follow,v,cid,'next_direction',score,parent=parent['round_id'])
        assert len(s.loops.view(cid).rounds)==3 and s.loops.view(cid).max_seconds==300.
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('direction,target,screen,confirmation', [
    ('maximize',.7,.75,.71), ('minimize',.6,.55,.59)])
def test_screened_target_hit_requires_confirmation_in_both_directions(fixture,direction,target,screen,confirmation):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture,target=target,seconds=300.,direction=direction)
        _,parent,_=review_round(s,tid,v,cid,'screened_hit',screen)
        with s.store.connect(True) as db:
            with pytest.raises(Conflict,match='target_not_met_continue'):s.loops.completion(db,tid)
        review_round(s,tid,v,cid,'confirmation_hit',confirmation,confirmation=True,parent=parent['round_id'])
        path=Path(v.workspace)/'outputs/confirmed.md';path.write_text('Synthetic confirmed target evidence')
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),
            expected_revision=s.goals.view(cid).revision,outcome='completed',summary='Confirmed target met',
            evidence={'files':['outputs/confirmed.md']}))
        await finish(s,r,tid)
        assert s.loops.view(cid).state=='target_met'
        await s.close()
    asyncio.run(case())


def test_real_blocker_is_not_completion_and_deadline_closes_with_unmet_target(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture,target=.9,seconds=300.)
        review_round(s,tid,v,cid,'negative',.60)
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),
            expected_revision=s.goals.view(cid).revision,outcome='blocked',summary='Synthetic GPU unavailable',
            blocker={'kind':'resource','required_action':'Restore the selected GPU'}))
        await finish(s,r,tid);await s.loops.tick()
        assert s.loops.view(cid).state=='blocked' and s.goals.view(cid).state=='blocked'
        with s.store.connect(True) as db:
            doc=s.loops.ledger.get(db,view.id);doc['active_since']-=600;doc['active_monotonic']-=600
            s.loops.ledger.save(db,doc,'synthetic_deadline')
        await s.loops.tick()
        assert s.loops.view(cid).state=='time_exhausted'
        assert s.goals.view(cid).state=='budget_exhausted'
        await s.close()
    asyncio.run(case())


def test_user_can_end_a_time_only_delegation_before_its_deadline(fixture):
    async def case():
        s,r,v,cid,view,tid,body=await started(fixture,seconds=300.)
        await s.loops.control(cid,LoopControl(request_key='explicit-user-finish',
            expected_revision=s.loops.view(cid).revision,action='finish'))
        r.hold=False;await settled(s,tid);await s.loops.tick()
        ended=s.loops.view(cid)
        assert ended.state=='completed' and ended.reason=='user_finish' and ended.remaining_seconds>250
        assert s.goals.view(cid).completion_scope=='not_complete'
        await s.close()
    asyncio.run(case())
