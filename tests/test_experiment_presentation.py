import json
import sqlite3
import pytest
from pathoreason.experiment_presentation import project_presentations

@pytest.fixture
def db():
    d=sqlite3.connect(':memory:')
    d.executescript('CREATE TABLE training_experiments(id TEXT,project_id TEXT,document TEXT); CREATE TABLE research_stage_events(id INTEGER PRIMARY KEY,project_id TEXT,document TEXT); CREATE TABLE research_workflows(project_id TEXT,document TEXT);')
    yield d
    d.close()

def experiment(db,eid,cid='baseline',at=20,purpose='formal',**extra):
    doc={'id':eid,'conversation_id':cid,'created_at':at,'plan':{'purpose':purpose,'title':'GPU性能预实验 · a misleading title'},**extra}
    db.execute('INSERT INTO training_experiments VALUES(?,?,?)',(eid,'p',json.dumps(doc)));return doc

def event(db,at,sid,cid,**extra):
    w={'stage_id':sid,'conversation_id':cid,'history':[],**extra};db.execute('INSERT INTO research_stage_events(project_id,document) VALUES(?,?)',('p',json.dumps({'at':at,'workflow':w})));return w

def test_origin_is_at_creation_not_current_stage_and_titles_do_not_classify(db):
    event(db,10,'baseline','baseline');event(db,30,'innovation','innovation')
    experiment(db,'formal');experiment(db,'new','innovation',40)
    before=db.total_changes;labels=project_presentations(db,'p')
    assert labels['formal'].kind=='formal' and labels['formal'].stage_label=='基线实验'
    assert labels['new'].stage_id=='innovation' and db.total_changes==before

def test_iso_dates_and_same_conversation_reassignment(db):
    event(db,'1970-01-01T00:00:10Z','baseline','same');event(db,'1970-01-01T00:00:30+00:00','analysis','same')
    experiment(db,'old','same',20);experiment(db,'new','same',40)
    out=project_presentations(db,'p');assert out['old'].stage_id=='baseline' and out['new'].stage_id=='analysis'

def test_pilot_inherits_formal_stage_and_explicit_parent_only(db):
    event(db,10,'baseline','baseline');event(db,30,'innovation','late')
    experiment(db,'formal',gpu_pilot_requirement={'pilot_experiment_id':'pilot'})
    experiment(db,'pilot','late',40,'gpu_pilot',plan={'title':'no prefix','purpose':'gpu_pilot','gpu_pilot':{'parent_experiment_id':'formal'}})
    out=project_presentations(db,'p');assert out['pilot'].kind=='gpu_pilot' and out['pilot'].stage_id=='baseline'
    assert out['pilot'].stage_source=='pilot_parent' and out['pilot'].parent_experiment_id=='formal'
    assert out['formal'].pilot_experiment_id=='pilot'

def test_foreign_parent_and_pilot_cycles_are_not_relations(db):
    foreign=experiment(db,'foreign');db.execute("UPDATE training_experiments SET project_id='other' WHERE id='foreign'")
    experiment(db,'pilot',at=40,purpose='gpu_pilot',plan={'purpose':'gpu_pilot','gpu_pilot':{'parent_experiment_id':'foreign'}})
    experiment(db,'cycle',at=40,purpose='gpu_pilot',plan={'purpose':'gpu_pilot','gpu_pilot':{'parent_experiment_id':'cycle'}})
    out=project_presentations(db,'p');assert 'foreign' not in out and out['pilot'].parent_experiment_id is None and out['cycle'].parent_experiment_id is None

def test_supplement_batch_survives_return_new_batch_and_same_stage_relocation(db):
    event(db,50,'innovation','supp_one',supplement={'status':'active','number':1,'conversation_ids':['supp_one','relocated']})
    experiment(db,'first','relocated',60)
    event(db,70,'analysis','analysis_two',supplement={'status':'returned','number':1,'conversation_ids':['supp_one','relocated']})
    event(db,90,'innovation','supp_two',supplement={'status':'active','number':2,'conversation_ids':['supp_two']})
    experiment(db,'second','supp_two',100)
    out=project_presentations(db,'p');assert out['first'].supplement_number==1 and out['first'].stage_label=='补充实验 · 第 1 批'
    assert out['second'].supplement_number==2

def test_missing_and_ambiguous_history_remain_unknown(db):
    experiment(db,'unknown','unmapped',None);experiment(db,'ambiguous','same',None)
    event(db,30,'analysis','other',history=[{'stage_id':'baseline','conversation_id':'same'},{'stage_id':'innovation','conversation_id':'same'}])
    out=project_presentations(db,'p');assert all(v.stage_source=='unknown' and v.stage_label=='阶段待核对' for v in out.values())

def test_legacy_explicit_history_and_legacy_formal_default(db):
    experiment(db,'legacy','old',None,plan={'title':'GPU性能预实验 · not a type'})
    event(db,30,'innovation','current',history=[{'stage_id':'baseline','conversation_id':'old'}])
    out=project_presentations(db,'p')['legacy'];assert out.kind=='formal' and out.stage_id=='baseline' and out.stage_source=='conversation_history'

def test_unknown_purpose_and_missing_tables(db):
    experiment(db,'future',purpose='future');assert project_presentations(db,'p')['future'].kind=='unknown'
    with sqlite3.connect(':memory:') as empty:assert project_presentations(empty,'p')=={}
