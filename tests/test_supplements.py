"""Generic, synthetic bounded supplement round trips. No patient/model calls."""
import asyncio
import json
from pathlib import Path
import pytest
from test_p1_service import fixture
from test_goals import start,accepted,finish
from test_innovation_loops import experiment
from pathoreason.goals import GoalCheckpoint
from pathoreason.stages import StageHandoff,StageSwitch
from pathoreason.supplement_contracts import SupplementStart,SupplementReturn
from pathoreason.persistence import Conflict


async def analysis(fixture):
    s,r,v,cid,tid,request=await start(fixture,limit=30)
    with s.store.connect(True) as db:
        w=s.stages.get(db,v.project_id);w['stage_id']='analysis';s.stages.save(db,w,'synthetic_analysis')
    p=Path(v.workspace)/'outputs/analysis-v1.md';p.write_text('Synthetic uncertain evidence; not scientific approval.')
    w=s.stages.view(cid)
    s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
        outcome='completed',summary='Analysis delivered with open questions',evidence={'files':['outputs/analysis-v1.md']},
        stage_handoff=StageHandoff(stage_id='analysis',workflow_revision=w.revision,summary='Synthetic analysis v1',
            limitations=['One synthetic split only'],open_questions=['Does the matched control reproduce the signal?','Does the sensitivity analysis change the conclusion?'],next_action='Write only supported descriptive claims')))
    await finish(s,r,tid);r.hold=False
    async def call(*args,**kwargs):return []
    r.call=call
    return s,r,v,cid,tid,request


def choice(s,cid,key='supp-start',**kwargs):
    w=s.stages.view(cid);g=s.goals.view(cid)
    return SupplementStart(request_key=key,expected_revision=w.revision,expected_goal_revision=g.revision,
        question_ids=[w.supplement_questions[0].id],**kwargs)


async def branch(fixture):
    s,r,v,cid,tid,request=await analysis(fixture)
    body=choice(s,cid);w=await s.supplements.start(cid,body)
    return s,r,v,cid,w.conversation_id,body


def returning(s,cid,key='supp-return'):
    return SupplementReturn(request_key=key,expected_revision=s.stages.view(cid).revision,expected_goal_revision=s.goals.view(cid).revision)


def test_selection_starts_planning_without_new_training_or_budget(fixture):
    async def case():
        s,r,v,cid,tid,_=await analysis(fixture)
        before=s.goals.view(cid);limits=s.formal.view(v.project_id).budget.model_dump();calls=len(r.calls)
        original=s.stages.view(cid).handoff
        body=choice(s,cid);new=await s.supplements.start(cid,body)
        assert new.stage_id=='innovation' and new.stage_label=='补充实验 · 第 1 批'
        assert new.supplement.questions[0].text=='Does the matched control reproduce the signal?'
        assert new.supplement.status=='active' and new.supplement.experiments==0
        assert s.goals.view(new.conversation_id).id==before.id
        assert s.goals.view(new.conversation_id).turns_used==before.turns_used and len(r.calls)==calls
        assert s.formal.view(v.project_id).budget.model_dump()==limits
        assert new.incoming_handoff==original and not new.scientific_approval
        assert s.goals.view(cid).continued_in==new.conversation_id
        assert (await s.supplements.start(cid,body)).conversation_id==new.conversation_id
        with pytest.raises(Conflict,match='choice_changed'):await s.stages.switch(cid,StageSwitch(expected_revision=body.expected_revision))
        r.hold=True;await s.goals.tick();follow=s.store.turns(new.conversation_id)[-1]['id'];await accepted(s,follow)
        assert 'BOUNDED SUPPLEMENTAL BATCH' in r.calls[-1][3]
        assert 'user selected these questions' in r.calls[-1][3]
        assert 'HOST AUTONOMOUS INNOVATION DELEGATION' not in r.calls[-1][3]
        await s.close()
    asyncio.run(case())


def test_negative_completed_batch_automatically_returns_to_analysis_v2(fixture):
    async def case():
        s,r,v,source,cid,body=await branch(fixture)
        r.hold=True;await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        run=experiment(s,v.project_id,cid,'supp_control',score=.55)
        p=Path(v.workspace)/'outputs/supplement-v1.md';p.write_text('Synthetic control did not support improvement.')
        w=s.stages.view(cid);question=w.supplement.questions[0].id
        h=StageHandoff(stage_id='innovation',workflow_revision=w.revision,summary='Negative supplemental control',
            limitations=['Synthetic only'],next_action='Update analysis with negative evidence',training_run_ids=[run['run_id']],
            supplement_findings=[{'question_id':question,'status':'not_supported','summary':'No gain in the synthetic matched control.','training_run_ids':[run['run_id']]}])
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
            outcome='completed',summary='Supplement batch delivered',evidence={'files':['outputs/supplement-v1.md']},stage_handoff=h))
        await finish(s,r,tid)
        assert s.stages.view(cid).status=='ready'
        r.hold=False
        await s.goals.tick();dest=s.stages.view(cid)
        assert dest.stage_id=='analysis' and dest.analysis_version==2 and dest.conversation_id!=cid
        dest=s.stages.view(dest.conversation_id)
        assert dest.supplement.status=='returned' and dest.incoming_handoff['supplement_findings'][0]['status']=='not_supported'
        assert dest.incoming_handoff['source_analysis']['agent_report']['summary']=='Synthetic analysis v1'
        assert Path(v.workspace,'outputs/analysis-v1.md').read_text().startswith('Synthetic uncertain')
        assert not dest.scientific_approval
        follow=s.store.turns(dest.conversation_id)[-1]['id'];await accepted(s,follow)
        assert '结果分析 v2' in s.goals.view(dest.conversation_id).objective
        assert 'supplement_auto_return' in r.calls[-1][3]
        await s.close()
    asyncio.run(case())


def test_early_return_without_any_training_is_honest_and_idempotent(fixture):
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        before=s.goals.view(cid);limits=s.formal.view(v.project_id).budget.model_dump()
        body=returning(s,cid);dest=await s.supplements.finish(cid,body)
        assert dest.stage_id=='analysis' and dest.analysis_version==2
        assert dest.incoming_handoff['source']=='user_requested_supplement_return'
        assert dest.incoming_handoff['supplement_findings'][0]['status']=='not_tested'
        assert s.goals.view(dest.conversation_id).turns_used==before.turns_used
        assert s.formal.view(v.project_id).budget.model_dump()==limits
        assert (await s.supplements.finish(cid,body)).conversation_id==dest.conversation_id
        assert len(s.store.conversations(v.project_id))==3
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('field',['expected_revision','expected_goal_revision'])
def test_stale_start_does_not_create_partial_batch(fixture,field):
    async def case():
        s,r,v,cid,tid,_=await analysis(fixture)
        with pytest.raises(Conflict):await s.supplements.start(cid,choice(s,cid).model_copy(update={field:999}))
        assert s.stages.view(cid).stage_id=='analysis' and s.stages.view(cid).status=='ready'
        assert s.stages.view(cid).supplement is None and len(s.store.conversations(v.project_id))==1
        await s.close()
    asyncio.run(case())


def test_changed_source_evidence_and_unknown_question_are_rejected(fixture):
    async def case():
        s,r,v,cid,tid,_=await analysis(fixture)
        with pytest.raises(Conflict,match='question_changed'):
            await s.supplements.start(cid,choice(s,cid).model_copy(update={'question_ids':['q_unknown']}))
        Path(v.workspace,'outputs/analysis-v1.md').write_text('Changed bytes')
        with pytest.raises(Conflict,match='evidence_changed'):await s.supplements.start(cid,choice(s,cid))
        assert s.stages.view(cid).status=='ready' and len(s.store.conversations(v.project_id))==1
        await s.close()
    asyncio.run(case())


def test_unresolved_training_blocks_early_return_without_stopping_it(fixture):
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        e=experiment(s,v.project_id,cid,'unresolved',status='draft')
        with s.store.connect(True) as db:
            e.update(status='needs_reconciliation');s.training.account.save(db,e)
        assert not s.stages.view(cid).supplement.can_return
        with pytest.raises(Conflict,match='training_not_terminal'):await s.supplements.finish(cid,returning(s,cid))
        assert s.stages.view(cid).stage_id=='innovation'
        with s.store.connect() as db:assert s.training.account.get(db,e['id'])['status']=='needs_reconciliation'
        await s.close()
    asyncio.run(case())


def test_findings_must_cover_selected_questions_and_current_batch_receipts(fixture):
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        r.hold=True;await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        Path(v.workspace,'outputs/supplement.md').write_text('Synthetic evidence')
        w=s.stages.view(cid)
        def submit(findings,runs=[]):
            s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
                outcome='completed',summary='Candidate handoff',evidence={'files':['outputs/supplement.md']},
                stage_handoff=StageHandoff(stage_id='innovation',workflow_revision=w.revision,summary='Candidate',limitations=['Synthetic'],next_action='Return to analysis',training_run_ids=runs,supplement_findings=findings)))
        with pytest.raises(ValueError,match='findings_required'):submit([])
        question=w.supplement.questions[0].id
        with pytest.raises(ValueError,match='test_receipt_required'):
            submit([{'question_id':question,'status':'supported','summary':'Unsupported claim without execution'}])
        old=experiment(s,v.project_id,source,'old_analysis_control')
        with pytest.raises(Conflict,match='outside_batch'):
            submit([{'question_id':question,'status':'supported','summary':'Wrong run','training_run_ids':[old['run_id']]}],[old['run_id']])
        await s.close()
    asyncio.run(case())


def test_custom_question_and_repeated_supplement_versions(fixture):
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        original_return=returning(s,cid)
        dest=await s.supplements.finish(cid,original_return)
        r.hold=True;await s.goals.tick();tid=s.store.turns(dest.conversation_id)[-1]['id'];await accepted(s,tid)
        Path(v.workspace,'outputs/analysis-v2.md').write_text('Analysis v2; untested questions retained.')
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(dest.conversation_id).revision,
            outcome='completed',summary='Analysis v2 delivered',evidence={'files':['outputs/analysis-v2.md']},stage_handoff=StageHandoff(
                stage_id='analysis',workflow_revision=dest.revision,summary='Analysis v2',limitations=['No new fits'],next_action='Choose next step',open_questions=[])))
        await finish(s,r,tid);r.hold=False;w=s.stages.view(dest.conversation_id)
        body=SupplementStart(request_key='custom-second',expected_revision=w.revision,expected_goal_revision=s.goals.view(w.conversation_id).revision,
            question_text='A new bounded question not listed in the original handoff')
        second=await s.supplements.start(w.conversation_id,body)
        assert second.supplement.number==2 and second.supplement.analysis_version==2
        assert len(second.supplement.questions)==1 and 'new bounded question' in second.supplement.questions[0].text
        assert second.incoming_handoff['agent_report']['summary']=='Analysis v2'
        revision=second.revision
        assert (await s.supplements.finish(cid,original_return)).conversation_id==second.conversation_id
        assert s.stages.view(second.conversation_id).revision==revision
        await s.close()
    asyncio.run(case())


async def untested_handoff(s,r,v,cid):
    r.hold=True;await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
    Path(v.workspace,'outputs/untested.md').write_text('Synthetic unavailable resource; no fit executed.')
    w=s.stages.view(cid)
    s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
        outcome='completed',summary='Unexecuted question retained',evidence={'files':['outputs/untested.md']},
        stage_handoff=StageHandoff(stage_id='innovation',workflow_revision=w.revision,summary='No experiment run',
            limitations=['No execution'],next_action='Review untested question',supplement_findings=[
                {'question_id':q.id,'status':'not_tested','summary':'Synthetic resource unavailable'} for q in w.supplement.questions])))
    await finish(s,r,tid);r.hold=False


def test_changed_evidence_stops_auto_return_once_and_allows_explicit_retry(fixture):
    async def case():
        s,r,v,source,cid,_=await branch(fixture);await untested_handoff(s,r,v,cid)
        path=Path(v.workspace,'outputs/analysis-v1.md');saved=path.read_bytes();path.write_text('Altered source analysis')
        rev=s.stages.view(cid).revision
        await s.supplements.tick();w=s.stages.view(cid)
        assert w.stage_id=='innovation' and w.revision==rev+1
        assert w.supplement.return_blocker=='stage_evidence_changed'
        await s.supplements.tick();assert s.stages.view(cid).revision==w.revision
        path.write_bytes(saved)
        dest=await s.supplements.finish(cid,returning(s,cid))
        assert dest.stage_id=='analysis' and dest.analysis_version==2
        await s.close()
    asyncio.run(case())


def test_pause_is_respected_and_explicit_return_can_close_the_ready_batch(fixture):
    from pathoreason.goals import GoalControl
    async def case():
        s,r,v,source,cid,_=await branch(fixture);await untested_handoff(s,r,v,cid)
        await s.goals.control(cid,GoalControl(action='pause',expected_revision=s.goals.view(cid).revision))
        await s.supplements.tick()
        assert s.stages.view(cid).stage_id=='innovation' and s.goals.view(cid).state=='paused'
        dest=await s.supplements.finish(cid,returning(s,cid))
        assert dest.stage_id=='analysis' and s.goals.view(dest.conversation_id).state=='active'
        await s.close()
    asyncio.run(case())


def test_return_after_an_interrupted_turn_preserves_failure_and_can_dispatch_analysis(fixture):
    from test_p1_service import settled
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        r.hold=True;await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        await s.interrupt(tid);r.hold=False;await settled(s,tid);s.goals.process(tid)
        assert s.store.turn(tid)['status']=='interrupted'
        dest=await s.supplements.finish(cid,returning(s,cid))
        assert dest.incoming_handoff['source_turn_status']=='interrupted'
        r.hold=True;await s.goals.tick();next_tid=s.store.turns(dest.conversation_id)[-1]['id'];await accepted(s,next_tid)
        assert s.store.turn(tid)['status']=='interrupted' and next_tid!=tid
        await s.close()
    asyncio.run(case())


def test_a_supplement_cannot_start_an_open_ended_loop_or_increase_its_budget(fixture):
    from pathoreason.innovation_loop_contracts import LoopStart
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        base=experiment(s,v.project_id,source,'base_before_supplement')
        budget=s.formal.view(v.project_id).budget.model_dump()
        with pytest.raises(Conflict,match='bounded_batch_required'):
            await s.loops.start(cid,LoopStart(request_key='wrong-open-loop',baseline_experiment_id=base['id'],baseline_unit_ids=['unit_base_before_supplement'],max_seconds=300))
        assert s.loops.view(cid) is None and s.formal.view(v.project_id).budget.model_dump()==budget
        await s.close()
    asyncio.run(case())


def test_supplement_http_origin_and_project_readonly_guards(fixture,monkeypatch):
    from fastapi.testclient import TestClient
    import pathoreason.api as api
    from test_project_lifecycle import action
    s,r,v,cid,tid,_=asyncio.run(analysis(fixture));monkeypatch.setattr(api,'service',lambda:s)
    client=TestClient(api.app);body=choice(s,cid).model_dump(mode='json');url='/api/v2/conversations/'+cid+'/stage/supplement'
    assert client.post(url,json=body,headers={'Origin':'https://foreign.invalid'}).status_code==403
    response=client.post(url,json=body);assert response.status_code==200
    new=response.json()['conversation_id'];ret=returning(s,new).model_dump(mode='json')
    asyncio.run(s.projects.archive(v.project_id,action(s,v.project_id)))
    assert client.post('/api/v2/conversations/'+new+'/stage/supplement/return',json=ret).status_code==409
    asyncio.run(s.close())


def test_changed_training_outputs_cannot_be_reindexed_as_valid_evidence(fixture):
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        experiment(s,v.project_id,cid,'tampered_supplement',score=.55)
        (s.data/'synthetic-receipts/tampered_supplement/metrics.json').write_text('{"best_val_macro_auc":0.99}')
        with pytest.raises(Conflict,match='output_evidence_changed'):await s.supplements.finish(cid,returning(s,cid))
        assert s.stages.view(cid).stage_id=='innovation' and s.stages.view(cid).handoff is None
        await s.close()
    asyncio.run(case())


def test_existing_evidence_can_address_a_question_without_training(fixture):
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        r.hold=True;await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        Path(v.workspace,'outputs/receipt-audit.md').write_text('Synthetic audit resolves a reporting inconsistency using existing receipts.')
        w=s.stages.view(cid)
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
            outcome='completed',summary='Existing evidence audited',evidence={'files':['outputs/receipt-audit.md']},
            stage_handoff=StageHandoff(stage_id='innovation',workflow_revision=w.revision,summary='Audit completed',
                limitations=['No new independent validation'],next_action='Update analysis',supplement_findings=[
                    {'question_id':q.id,'status':'reviewed_existing','summary':'Resolved by inspecting existing receipts'} for q in w.supplement.questions])))
        await finish(s,r,tid);r.hold=False;await s.supplements.tick()
        dest=s.stages.view(s.stages.view(cid).conversation_id)
        assert dest.stage_id=='analysis' and dest.supplement.completed_fit_units==0
        assert dest.incoming_handoff['supplement_findings'][0]['status']=='reviewed_existing'
        await s.close()
    asyncio.run(case())


def test_same_stage_entry_keeps_the_supplement_and_its_prior_experiments(fixture):
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        r.hold=True;await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        experiment(s,v.project_id,cid,'before_new_window',score=.55)
        Path(v.workspace,'outputs/partial-preparation.md').write_text('Synthetic partial preparation; no stage handoff.')
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
            outcome='completed',summary='Preparation only',evidence={'files':['outputs/partial-preparation.md']}))
        await finish(s,r,tid);r.hold=False
        old=s.stages.view(cid);assert old.can_open_conversation
        dest=await s.stages.open_conversation(cid,StageSwitch(expected_revision=old.revision))
        assert dest.supplement.id==old.supplement.id and dest.supplement.conversation_id==dest.conversation_id
        assert dest.supplement.completed_fit_units==1 and dest.supplement.experiments==1
        await s.close()
    asyncio.run(case())


def test_new_analysis_cannot_silently_overwrite_its_source_version(fixture):
    async def case():
        s,r,v,source,cid,_=await branch(fixture)
        dest=await s.supplements.finish(cid,returning(s,cid))
        r.hold=True;await s.goals.tick();tid=s.store.turns(dest.conversation_id)[-1]['id'];await accepted(s,tid)
        Path(v.workspace,'outputs/analysis-v1.md').write_text('Accidentally overwritten old analysis')
        Path(v.workspace,'outputs/analysis-v2.md').write_text('A new analysis draft')
        with pytest.raises(Conflict,match='evidence_changed'):
            s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(dest.conversation_id).revision,
                outcome='completed',summary='New analysis',evidence={'files':['outputs/analysis-v2.md']},stage_handoff=StageHandoff(
                    stage_id='analysis',workflow_revision=dest.revision,summary='New analysis',limitations=['Synthetic'],next_action='Choose next step')))
        assert s.stages.view(dest.conversation_id).status=='active'
        await s.close()
    asyncio.run(case())
