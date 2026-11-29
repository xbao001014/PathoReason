import json
import time
import pytest
from pathoreason.persistence import Store, Conflict
from pathoreason.innovation_loop_store import LoopStore
from pathoreason.innovation_loop_contracts import LoopStart
from pathoreason.innovation_loop_budget import used_seconds, remaining_seconds, experiment_limit, require_experiment


@pytest.fixture
def ledger(tmp_path):
    store=Store(tmp_path/'state.sqlite3')
    return store,LoopStore(store)


def create(store,ledger,key='start'):
    body=LoopStart(research_strategy='legacy',request_key=key,baseline_experiment_id='exp_base',baseline_unit_ids=['unit_base'],max_seconds=100.)
    with store.connect(True) as db:
        return ledger.create(db,'conv_fixture','prj_fixture',body,{'id':'exp_base'},{'inputs':[]})


def test_pause_resume_and_restart_preserve_elapsed_and_do_not_charge_pause(ledger):
    store,ledger=ledger;doc=create(store,ledger)
    start=doc['active_since'];mono=doc['active_monotonic'];boot=doc['clock_boot_id']
    with store.connect(True) as db:
        ledger.transition(db,doc,'paused','user_pause',clock=dict(wall=start+20,monotonic=mono+20,boot=boot))
    assert used_seconds(doc,wall=start+900,monotonic=mono+900)==pytest.approx(20)
    restored=LoopStore(Store(store.path))
    with store.connect(True) as db:
        doc=restored.get(db,doc['id'])
        restored.transition(db,doc,'active','user_resume',clock=dict(wall=start+900,monotonic=mono+900,boot=boot))
    assert remaining_seconds(doc,wall=start+910,monotonic=mono+910,boot=boot)==pytest.approx(70)


def test_monotonic_blocks_wall_clock_rollback_and_reboot_uses_persisted_epoch(ledger):
    doc=create(*ledger);start=doc['active_since'];mono=doc['active_monotonic'];boot=doc['clock_boot_id']
    assert used_seconds(doc,wall=start-100,monotonic=mono+35,boot=boot)==pytest.approx(35)
    assert used_seconds(doc,wall=start+40,monotonic=0,boot='new-boot')==pytest.approx(40)


def test_start_replay_does_not_mint_budget_or_reactivate_pause(ledger):
    store,ledger=ledger;doc=create(store,ledger)
    with store.connect(True) as db:ledger.transition(db,doc,'paused','user_pause')
    repeated=create(store,ledger)
    assert repeated['id']==doc['id'] and repeated['state']=='paused'
    with pytest.raises(Conflict,match='already_active'):create(store,ledger,'different')


def test_changed_start_payload_rejected(ledger):
    store,ledger=ledger;create(store,ledger)
    with store.connect(True) as db:
        with pytest.raises(Conflict,match='request_conflict'):
            ledger.create(db,'conv_fixture','prj_fixture',LoopStart(research_strategy='legacy',request_key='start',baseline_experiment_id='exp_base',baseline_unit_ids=['unit_base'],max_seconds=200.),{}, {})


def test_all_child_experiments_share_deadline_and_parent_state(ledger):
    store,ledger=ledger;doc=create(store,ledger)
    with store.connect(True) as db:
        for eid in ['exp_first','exp_second']:
            db.execute('INSERT INTO innovation_loop_experiments VALUES(?,?,?,?)',(eid,doc['id'],'round_fixture','{}'))
        assert require_experiment(db,'exp_first')<=100
        assert require_experiment(db,'exp_second')<=100
        doc['active_since']-=110;doc['active_monotonic']-=110
        ledger.save(db,doc,'fixture_elapsed')
        for eid in ['exp_first','exp_second']:
            with pytest.raises(TimeoutError,match='time_exhausted'):require_experiment(db,eid)
        assert experiment_limit(db,'exp_legacy')==(True,float('inf'))
        ledger.transition(db,doc,'paused','user_pause')
        with pytest.raises(InterruptedError,match='not_active'):require_experiment(db,'exp_first')


def test_legacy_database_and_terminal_state_keep_old_semantics(tmp_path,ledger):
    legacy=Store(tmp_path/'legacy.sqlite3')
    with legacy.connect() as db:assert experiment_limit(db,'exp_legacy')==(True,float('inf'))
    store,ledger=ledger;doc=create(store,ledger)
    with store.connect(True) as db:
        ledger.transition(db,doc,'time_exhausted','deadline')
        with pytest.raises(Conflict,match='already_terminal'):ledger.transition(db,doc,'active','resume')


def test_only_exact_admitted_run_can_drain_and_user_stop_wins(ledger):
    store,ledger=ledger;doc=create(store,ledger)
    with store.connect(True) as db:
        db.execute('CREATE TABLE training_experiments(id TEXT PRIMARY KEY,project_id TEXT,document TEXT)')
        current=dict(id='exp_running',status='running',authorized=True,run_id='run_original',
                     plan_digest='frozen-plan',scope_digest='frozen-scope')
        admission={k:current[k] for k in ('run_id','plan_digest','scope_digest')}
        admission.update(expires_at=time.time()+30,max_seconds=30.,loop_used_seconds=used_seconds(doc))
        db.execute('INSERT INTO training_experiments VALUES(?,?,?)',(current['id'],'prj_fixture',json.dumps(current)))
        db.execute('INSERT INTO innovation_loop_experiments VALUES(?,?,?,?)',
                   (current['id'],doc['id'],'round_fixture',json.dumps({'admitted_run':admission})))
        doc['max_seconds']=.00001
        ledger.transition(db,doc,'finishing','time_exhausted')
        assert 0<require_experiment(db,current['id'])<=30
        for key in ('run_id','plan_digest','scope_digest'):
            altered={**current,key:'different'}
            db.execute('UPDATE training_experiments SET document=?',(json.dumps(altered),))
            with pytest.raises(InterruptedError):require_experiment(db,current['id'])
        db.execute('UPDATE training_experiments SET document=?',(json.dumps(current),))
        ledger.transition(db,doc,'pausing','user_pause')
        with pytest.raises(InterruptedError):require_experiment(db,current['id'])
