"""Progress from real host receipts, even when the model omits checkpoint evidence."""
import asyncio
import json
import os

from test_p1_service import fixture
from test_innovation_loops import started, review_round, experiment, tool
from test_goals import checkpoint, finish, accepted
from pathoreason.goals import GoalCheckpoint


def test_negative_review_resets_stagnation_but_repeated_receipts_do_not(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        # Reproduce D6: previous turns already consumed the stagnation threshold.
        with s.store.connect(True) as db:
            g=s.goals._latest(db,cid);g['stagnant_turns']=2
            db.execute('UPDATE research_goals SET document=? WHERE id=?',(json.dumps(g),g['id']))
        raw,_,_=review_round(s,tid,v,cid,'negative',.60)
        checkpoint(s,cid,tid)
        await finish(s,r,tid)
        goal=s.goals.view(cid)
        assert goal.state=='active'
        assert {e['kind'] for e in goal.evidence}=={'training_attempt','innovation_review'}
        with s.store.connect() as db:
            saved=s.goals._latest(db,cid)
            assert saved['stagnant_turns']==0
            fingerprints=saved['processed_evidence']
        # Changing review prose and replaying the same results grants no extra progress.
        for i in range(2):
            await s.goals.tick();tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
            s.loops.call(tool(s,tid,'review',raw,conclusion='Reworded '+str(i),next_action='Another summary'))
            checkpoint(s,cid,tid);await finish(s,r,tid)
        assert s.goals.view(cid).reason=='goal_no_progress'
        with s.store.connect() as db:assert s.goals._latest(db,cid)['processed_evidence']==fingerprints
        await s.close()
    asyncio.run(case())


def test_completed_attempt_without_review_counts_but_foreign_or_changed_bytes_do_not(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        raw,proposal,_=review_round(s,tid,v,cid,'bound',.61)
        experiment(s,v.project_id,cid,'unbound',score=.99)
        with s.store.connect(True) as db:
            item=json.loads(db.execute('SELECT document FROM innovation_loop_rounds WHERE id=?',(proposal['round_id'],)).fetchone()[0])
            item['state']='proposed'
            db.execute('UPDATE innovation_loop_rounds SET document=? WHERE id=?',(json.dumps(item),item['id']))
            from pathoreason.innovation_loop_progress import progress
            receipts,_=progress(s,db,tid)
            assert [e['id'] for e in receipts]==['attempt_bound']
        (s.data/'synthetic-receipts/bound/metrics.json').write_text('{"best_val_macro_auc":0.99}')
        with s.store.connect() as db:assert progress(s,db,tid)==([],None)
        checkpoint(s,cid,tid);await finish(s,r,tid)
        with s.store.connect() as db:assert not s.goals._latest(db,cid)['processed_evidence']
        await s.close()
    asyncio.run(case())


def test_running_bound_experiment_waits_without_model_polling_or_stagnation(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        raw=experiment(s,v.project_id,cid,'running',status='draft')
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Wait fixture',rationale='Real bound run'))
        with s.training.account.db() as db:
            from pathoreason.training_account import identity,boot_id
            raw.update(status='running',run_id='train_wait',
                       controller={'pid':os.getpid(),'identity':identity(os.getpid()),'boot_id':boot_id()})
            s.training.account.save(db,raw)
            g=s.goals._latest(db,cid);g['stagnant_turns']=2
            db.execute('UPDATE research_goals SET document=? WHERE id=?',(json.dumps(g),g['id']))
        checkpoint(s,cid,tid);await finish(s,r,tid)
        goal=s.goals.view(cid)
        assert goal.state=='waiting' and goal.wait_for.run_id=='train_wait'
        await s.goals.tick()
        assert len(r.calls)==1 and s.goals.view(cid).state=='waiting'
        await s.close()
    asyncio.run(case())


def test_new_failed_attempt_is_progress_without_claiming_scientific_success(fixture):
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=120.)
        raw,_,_=review_round(s,tid,v,cid,'failed',.60)
        with s.training.account.db() as db:
            attempt=s.training.account.attempts(db,raw['id'])[0]
            attempt.update(status='failed',files={},error='synthetic execution failure')
            db.execute('UPDATE training_attempts SET document=? WHERE id=?',(json.dumps(attempt),attempt['id']))
            raw['status']='failed';s.training.account.save(db,raw)
        checkpoint(s,cid,tid);await finish(s,r,tid)
        assert s.goals.view(cid).state=='active'
        assert [e['kind'] for e in s.goals.view(cid).evidence]==['training_attempt']
        assert not s.goals.view(cid).scientific_approval
        await s.close()
    asyncio.run(case())


def test_frozen_experiment_budget_is_not_cut_to_parent_remaining_time(fixture,monkeypatch):
    from pathoreason.training_files import digest
    from pathoreason.training_service import plan_scope
    async def case():
        s,r,v,cid,loop,tid,_=await started(fixture,seconds=60.)
        raw=experiment(s,v.project_id,cid,'bounded',status='draft')
        raw['plan']['proposed_budget']=dict(max_wall_seconds=600.,max_gpu_seconds=0.,max_unit_seconds=200.,max_attempts_per_unit=1)
        raw.update(plan_digest=digest(raw['plan']),scope_digest=plan_scope(raw['plan']))
        with s.training.account.db() as db:s.training.account.save(db,raw)
        s.loops.call(tool(s,tid,'propose',raw,hypothesis='Finite longer experiment',rationale='May finish after admissions close'))
        # Allocation only; real worker coverage lives in test_innovation_loop_executor.
        monkeypatch.setattr(s.training,'launch',lambda eid,pid,actor,revision:s.training.view(eid,pid))
        s.loops.call(tool(s,tid,'execute',raw))
        allocated=s.training.account.view(raw['id'])['budget']
        assert allocated['max_wall_seconds']==600. and allocated['max_unit_seconds']==200.
        assert s.loops.view(cid).max_seconds==60.
        await s.close()
    asyncio.run(case())
