"""Baseline discovery uses immutable validation receipts, not test scores or guesses."""
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pathoreason.innovation_baselines import metric_profiles,group_key
from pathoreason.innovation_loop_contracts import LoopStart
from pathoreason.innovation_loops import InnovationLoops
from pathoreason.training_files import file_digest,digest
from pathoreason.training_service import plan_scope
from test_p1_service import fixture


def evidence(tmp_path,style='alternate'):
    units=[];attempts=[];inputs=[]
    for view in ('first','second'):
        split='partition_'+view
        inputs.append(dict(id=split,path=str(tmp_path/(split+'.csv')),sha256=('a' if view=='first' else 'b')*64,role='development'))
        for index,seed in enumerate((3,11)):
            uid=f'fit_{view}_{seed}';out=tmp_path/uid;out.mkdir()
            score=(.6 if view=='first' else .7)+index*.02
            payload={'best_val_macro_auc':score} if style=='legacy' else {'epochs':[{'validation_macro_auc':score}]}
            (out/'metrics.json').write_text(json.dumps(payload));files={'metrics.json':file_digest(out/'metrics.json')}
            if style!='legacy':
                (out/'best-epoch.json').write_text(json.dumps({'epoch':4,'validation_macro_auc':score}))
                files['best-epoch.json']=file_digest(out/'best-epoch.json')
            units.append(dict(id=uid,label=f'Synthetic {view} seed {seed}',phase='fit',entrypoint='runner.py',
                input_ids=[split],split_input_id=split,args=['{device}'],parameters={'model_name':'synthetic','seed':seed},output_files=list(files)))
            attempts.append(dict(id='attempt_'+uid,unit_id=uid,run_id='run_synthetic',status='completed',
                scope_digest='scope_synthetic',phase='fit',output=str(out),files=files))
    plan=dict(purpose='formal',title='Synthetic comparison',task_id='task_fixture',snapshot_id='a'*64,
        environment_id='b'*64,protocol='Synthetic validation comparison',gpu_uuid=None,memory_gib=16,inputs=inputs,units=units)
    raw=dict(id='exp_synthetic',project_id='prj_synthetic',plan=plan,scope_digest='scope_synthetic',attempts=attempts)
    view=SimpleNamespace(id=raw['id'],plan=SimpleNamespace(**plan))
    training=SimpleNamespace(list=lambda pid:[view],view=lambda eid,pid:view,
        account=SimpleNamespace(view=lambda eid,pid:raw))
    host=SimpleNamespace(s=SimpleNamespace(formal=SimpleNamespace(mode=lambda cid:{'project_id':raw['project_id']}),training=training))
    return host,raw


def listing(host):return InnovationLoops.baselines(host,'conv_synthetic')


@pytest.mark.parametrize('style',['legacy','alternate'])
def test_complete_repeat_groups_keep_distinct_data_views_and_recorded_metric(tmp_path,style):
    host,raw=evidence(tmp_path,style);before=copy.deepcopy(raw)
    rows=listing(host)
    assert len(rows)==2 and {len(r.unit_ids) for r in rows}=={2}
    assert set(rows[0].unit_ids).isdisjoint(rows[1].unit_ids)
    assert [r.mean for r in rows]==pytest.approx([.61,.71])
    assert rows[0].title!=rows[1].title and all('2 次拟合' in r.title for r in rows)
    assert all(r.metric.file==('metrics.json' if style=='legacy' else 'best-epoch.json') for r in rows)
    assert raw==before and [r.key for r in listing(host)]==[r.key for r in rows]
    # The exact descriptor consumed by LoopStart remains usable; no baseline
    # metric migration, result rewrite or research start is needed to enumerate.
    for row in rows:
        body=LoopStart(request_key='synthetic-preflight',baseline_experiment_id=row.experiment_id,
            baseline_unit_ids=row.unit_ids,max_seconds=1,metric=row.metric)
        anchor,boundary=InnovationLoops.baseline(host,raw['project_id'],body)
        assert anchor['metric']['mean']==row.mean and len(anchor['metric']['receipts'])==2
        assert len(boundary['splits'])==1 and boundary['evaluation']=='development_only'
    assert raw==before


@pytest.mark.parametrize('fault',['missing_attempt','failed','scope','unregistered','changed','nan','bool','string','no_field'])
def test_invalid_or_incomplete_repeats_are_not_partial_baselines(tmp_path,fault):
    host,raw=evidence(tmp_path);a=raw['attempts'][1]
    if fault=='missing_attempt':raw['attempts'].remove(a)
    if fault=='failed':a['status']='failed'
    if fault=='scope':a['scope_digest']='foreign_scope'
    if fault=='unregistered':a['files'].pop('best-epoch.json')
    if fault=='changed':(Path(a['output'])/'best-epoch.json').write_text('{"validation_macro_auc":0.99}')
    if fault in ('nan','bool','string','no_field'):
        score={'nan':float('nan'),'bool':True,'string':'0.9','no_field':None}[fault]
        path=Path(a['output'])/'best-epoch.json';path.write_text(json.dumps({} if fault=='no_field' else {'validation_macro_auc':score}));a['files']['best-epoch.json']=file_digest(path)
    before=copy.deepcopy(raw);rows=listing(host)
    assert len(rows)==1 and all('second' in uid for uid in rows[0].unit_ids)
    assert raw==before


def test_schema_fallback_cannot_hide_a_changed_receipt_in_another_repeat(tmp_path):
    host,raw=evidence(tmp_path);a=raw['attempts'][1]
    (Path(a['output'])/'metrics.json').write_text('{"unrecognized":true}')
    assert len(listing(host))==1


@pytest.mark.parametrize('conflict',[False,True])
def test_equivalent_profiles_use_priority_but_conflicting_per_seed_scores_are_rejected(tmp_path,conflict):
    host,raw=evidence(tmp_path)
    for index,a in enumerate(raw['attempts'][:2]):
        path=Path(a['output'])/'metrics.json'
        # Equal means are insufficient: every paired repeat must agree.
        path.write_text(json.dumps({'best_val_macro_auc':(.62-index*.02) if conflict else (.6+index*.02)}))
        a['files']['metrics.json']=file_digest(path)
    rows=listing(host)
    if conflict:assert len(rows)==1 and 'second' in rows[0].unit_ids[0]
    else:assert len(rows)==2 and rows[0].metric.file=='metrics.json'


def test_only_fit_receipts_and_registered_profiles_are_discovered(tmp_path):
    host,raw=evidence(tmp_path)
    raw['plan']['units'].append({**raw['plan']['units'][0],'id':'sealed_evaluation','phase':'evaluate'})
    assert len(listing(host))==2
    for a in raw['attempts']:
        a['files'].pop('best-epoch.json')
        path=Path(a['output'])/'other.json';path.write_text('{"test_auc":0.99,"validation_macro_auc":0.9}')
        a['files']['other.json']=file_digest(path)
    assert not listing(host)  # no arbitrary JSON scan or max(epochs) derivation


@pytest.mark.parametrize('field',['entrypoint','args','split_input_id','input_ids','parameters'])
def test_group_identity_preserves_non_repeat_comparison_conditions(field):
    u=dict(entrypoint='runner.py',args=['{device}'],split_input_id='a',input_ids=['a','b'],parameters={'model':'synthetic','seed':3})
    v=copy.deepcopy(u);v['parameters']['seed']=11
    assert group_key(u)==group_key(v)
    v['input_ids'].reverse();assert group_key(u)==group_key(v)
    replacements={'entrypoint':'other.py','args':['--different-protocol'],'split_input_id':'b','input_ids':['a'],'parameters':{'model':'synthetic','lr':.001,'seed':11}}
    v[field]=replacements[field];assert group_key(u)!=group_key(v)


@pytest.mark.parametrize('fault',['schema','empty','duplicate','target','test_path','escape','size','not_object'])
def test_metric_profile_registry_is_explicit_bounded_and_validation_only(tmp_path,fault):
    profiles=[p.model_dump() for p in metric_profiles()];raw={'schema':'pathoreason.baseline-metric-profiles/1','metrics':profiles}
    if fault=='schema':raw['schema']='unknown'
    if fault=='empty':raw['metrics']=[]
    if fault=='duplicate':raw['metrics'].append(profiles[0])
    if fault=='target':profiles[0]['target']=.9
    if fault=='test_path':profiles[0]['path']=['test_auc']
    if fault=='escape':profiles[0]['file']='../metrics.json'
    if fault=='not_object':raw=[]
    path=tmp_path/'profiles.json';path.write_text(json.dumps(raw) if fault!='size' else ' '*65537)
    with pytest.raises(ValueError):metric_profiles(path)


def test_discovered_alternate_metric_can_start_a_synthetic_delegation(fixture):
    import asyncio
    from test_p5_entry import study,formal_runtime
    from test_goals import accepted
    from test_innovation_loops import experiment
    async def case():
        s,_,_,r=fixture;formal_runtime(r);v=study(s,turns=20)
        cid=s.store.conversations(v.project_id)[0]['id'];s.goals.start=lambda:None;r.hold=True
        base=experiment(s,v.project_id,cid)
        with s.training.account.db() as db:
            raw=s.training.account.get(db,base['id']);raw['plan']['units'][0]['output_files'].append('best-epoch.json')
            raw.update(plan_digest=digest(raw['plan']),scope_digest=plan_scope(raw['plan']));s.training.account.save(db,raw)
            a=s.training.account.attempts(db,raw['id'])[0];out=Path(a['output'])
            (out/'metrics.json').write_text('{"epochs":[]}');(out/'best-epoch.json').write_text('{"validation_macro_auc":0.65}')
            a.update(plan_digest=raw['plan_digest'],scope_digest=raw['scope_digest'],files={n:file_digest(out/n) for n in ['metrics.json','best-epoch.json']})
            db.execute('UPDATE training_attempts SET document=? WHERE id=?',(json.dumps(a),a['id']))
        row,=s.loops.baselines(cid);before=s.training.account.view(base['id'])
        body=LoopStart(research_strategy='legacy',request_key='synthetic-discovered-start',baseline_experiment_id=row.experiment_id,
            baseline_unit_ids=row.unit_ids,max_seconds=30,metric=row.metric)
        loop=await s.loops.start(cid,body);await accepted(s,s.store.turns(loop.conversation_id)[-1]['id'])
        assert loop.metric.file=='best-epoch.json' and loop.metric.path==['validation_macro_auc']
        assert loop.baseline['metric']['mean']==.65 and s.training.account.view(base['id'])==before
        assert len(loop.rounds)==0 and len(s.training.list(v.project_id))==1
        assert (await s.loops.start(cid,body)).id==loop.id
        await s.close()
    asyncio.run(case())
