"""Aggregate projection only: no training or independent scientific validation."""
import copy
import json
import pytest
from pathoreason.baseline_results import project_baseline_results
from pathoreason.research_workbench import build_projection,project_snapshot
from pathoreason.study_io import publish_artifact
from test_research_workbench import artifact
from test_p1_service import fixture
from test_p5_entry import study


def sources():
    arts=[artifact('r','outputs/results-v1.json'),artifact('md','outputs/results-v1.md','text/markdown')]
    doc={'schema_version':'pathoreason.baseline-results/1','experiment_id':'e','run_id':'evaluation',
         'test_subjects':90,'test_positives':39,'seeds':[17,42],
         'arms':{'custom':{'auroc_mean':.63,'auroc_sd':.02,'auroc_mean_score':.65,
            'auroc_mean_score_ci95':[.53,.76],'auroc_by_seed':{'17':.61,'42':.65},
            'auprc_mean':.55,'brier_mean':.31,'seed_icc_2_1':.73,'patient_id':'private'}},
         'comparisons':{'custom_minus_control':{'delta_mean':.06,'paired_bootstrap_ci95':[-.04,.19]}},
         'late_fusion':{'custom':{'mean':{'auroc_mean':.62,'auroc_sd':.03}}},'strata':{'private':'hidden'}}
    e={'id':'e','project_id':'p','status':'completed','scope_digest':'frozen','conversation_id':'c',
       'plan':{'purpose':'formal','units':[{'id':'f','phase':'fit'},{'id':'v','phase':'evaluate'}]}}
    attempts=[{'unit_id':'f','status':'completed','scope_digest':'frozen','run_id':'fit'},
              {'unit_id':'v','status':'completed','scope_digest':'frozen','run_id':'evaluation'},
              {'unit_id':'v','status':'failed','scope_digest':'frozen','run_id':'failed'}]
    return arts,{'r':doc},{'e':{'experiment':e,'attempts':attempts}}


def project(arts,docs,records,**kwargs):
    return project_baseline_results('p',arts,docs,records,**kwargs)[0]


def test_exact_report_values_and_cross_run_completion_without_private_rows():
    a,d,e=sources();before=copy.deepcopy((a,d,e));r=project(a,d,e)[0]
    assert r['binding']==dict(state='matched',experiment_id='e',run_id='evaluation',conversation_id='c',
         status='completed',total=2,completed=2,fits_completed=1,evaluations_completed=1,failed_attempts=1)
    assert r['report_artifact_id']=='md' and r['test_subjects']==90 and r['test_positives']==39
    assert r['arms'][0]['ensemble_ci95']==[.53,.76] and r['comparisons'][0]['ci95']==[-.04,.19]
    assert r['arms'][0]['auc_mean']==.63 and not r['scientific_approval']
    assert 'private' not in json.dumps(r) and 'strata' not in r
    assert (a,d,e)==before


@pytest.mark.parametrize('change',['foreign','run','scope','missing_unit','not_complete','pilot','missing_scope','failed_run'])
def test_identity_or_completion_mismatch_cannot_claim_completed_matrix(change):
    a,d,e=sources();record=e['e'];exp=record['experiment']
    if change=='foreign':exp['project_id']='other'
    if change=='run':d['r']['run_id']='foreign-run'
    if change=='scope':record['attempts'][1]['scope_digest']='old'
    if change=='missing_unit':record['attempts'][0]['status']='failed'
    if change=='not_complete':exp['status']='stopped'
    if change=='pilot':exp['plan']['purpose']='gpu_pilot'
    if change=='missing_scope':exp['scope_digest']=None
    if change=='failed_run':d['r']['run_id']='failed'
    r=project(a,d,e)[0];assert r['binding']['state']!='matched' and r['warnings']
    assert r['arms'][0]['auc_mean']==.63


def test_missing_seed_invalid_numbers_and_unknown_schema_do_not_invent_metrics():
    a,d,e=sources();row=d['r']['arms']['custom'];row.update(auroc_mean=True,auroc_sd=10**1000,auroc_mean_score=float('inf'),auroc_mean_score_ci95=[.8,.2]);row['auroc_by_seed'].pop('42')
    r=project(a,d,e)[0];v=r['arms'][0]
    assert all(v[k] is None for k in ['auc_mean','auc_sd','ensemble_auc','ensemble_ci95'])
    assert v['by_seed'][1]['value'] is None and r['warnings']
    d['r']['schema_version']='pathoreason.baseline-results/999';assert project(a,d,e)==[]


def test_companion_ambiguity_versions_and_handoff_exact_binding():
    a,d,e=sources();a.append({**a[0],'id':'r2','source_ref':{'resource_id':'outputs/results-v2.json'}});d['r2']=copy.deepcopy(d['r'])
    a.extend([{**a[1],'id':'other-md','sha256':'b'*64},{**a[1],'id':'null','source_ref':None},{**a[1],'id':'empty','source_ref':{'resource_id':''}}])
    outcomes={'handoffs':[{'stage_id':'baseline','materials':[{'id':'r'}],
                          'limitations':['small cohort'],'key_findings':['point estimate']} ]}
    reports=project(a,d,e,outcomes=outcomes,visible_conversations=set())
    assert [r['artifact_id'] for r in reports]==['r2','r']
    assert reports[0]['limitations']==[] and reports[1]['limitations']==['small cohort']
    assert reports[1]['report_artifact_id'] is None and reports[1]['binding']['conversation_id'] is None


def test_workbench_revision_tracks_results_even_without_selected_baseline_task():
    a,d,e=sources();x=build_projection('p',a,d,[],training_records=e)
    assert len(x['baseline_results'])==1 and x['execution_authority'] is False
    d['r']['arms']['custom']['auroc_mean']=.64
    assert build_projection('p',a,d,[],training_records=e)['revision']!=x['revision']


def test_registered_source_sha_tampering_is_rejected_without_database_writes(fixture):
    s,_,_,_=fixture;v=study(s);_,d,_=sources();path=__import__('pathlib').Path(v.workspace)/'outputs/results-v1.json'
    path.write_text(json.dumps(d['r']));a=publish_artifact(s,v.project_id,'outputs/results-v1.json','测试汇总')
    with s.store.connect() as db:before=[tuple(r) for r in db.execute('SELECT * FROM artifacts')]
    assert len(project_snapshot(s,v.project_id)['baseline_results'])==1
    (s.data/'artifacts'/a.relative_path).write_text('{}')
    x=project_snapshot(s,v.project_id);assert not x['baseline_results'] and x['notices']
    with s.store.connect() as db:assert before==[tuple(r) for r in db.execute('SELECT * FROM artifacts')]
