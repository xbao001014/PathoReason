import json
from pathlib import Path
import runpy

import pytest

from pathoreason.training_performance_preflight import SCHEMA, fit_policy, read_fit_receipt


def test_seed_reuses_only_matching_performance_policy_and_no_eval_probe(tmp_path):
    plan={'plan':{'snapshot_id':'code','memory_gib':32}}
    request={'source_files':{'mil_performance.py':{}},
             'environment':{'id':'env','binding':{'distributions':{'torch':'frozen'}}}}
    unit={'phase':'fit','entrypoint':'runner.py','args':['{inputs}'],'parameters':{'model':'AB_MIL','seed':17}}
    files=[{'id':'train','path':'/approved/train','sha256':'same_bytes'}]
    gpu={'uuid':'verified_gpu'}
    cache={}
    policy=fit_policy(plan,request,unit,files,[],gpu,lambda:700,cache)
    assert policy['mode']=='probe' and policy['seconds']==30
    result={'schema':SCHEMA,'key':policy['key'],'status':'measured','seconds':9,'selected_depth':2,
            'trials':[{'depth':depth,'seconds':seconds,'bags':24,'peak_allocated_bytes':1024}
                      for depth,seconds in ((0,2),(2,1),(2,1),(0,2))]}
    output=tmp_path/'performance-preflight.json'
    output.write_text(json.dumps(result))
    assert read_fit_receipt(tmp_path,policy,cache)['observation']=='task_reported'
    other_seed={**unit,'parameters':{**unit['parameters'],'seed':23}}
    assert fit_policy(plan,request,other_seed,files,[],gpu,lambda:700,cache)=={
        'mode':'reuse','key':policy['key'],'selected_depth':2}
    assert fit_policy(plan,request,other_seed,files,[],{'uuid':'different_gpu'},lambda:700,cache)['mode']=='probe'
    assert fit_policy(plan,request,other_seed,[{**files[0],'sha256':'different'}],[],gpu,lambda:700,cache)['mode']=='probe'
    assert fit_policy(plan,request,{**unit,'phase':'evaluate'},files,[],gpu,lambda:700,cache) is None
    assert fit_policy(plan,{**request,'source_files':{}},unit,files,[],gpu,lambda:700,cache)['mode']=='disabled'
    output.write_text(json.dumps({**result,'key':'unrelated'}))
    assert read_fit_receipt(tmp_path,policy,{})['status']=='task_did_not_report'


def test_ordered_prefetch_preserves_batches_and_surfaces_exception():
    template=Path(__file__).resolve().parents[1]/'templates/mil-classification/1.0.3/payload/mil_performance.py'
    module=runpy.run_path(str(template))
    for depth in (1,2,4):
        original=list(range(32))
        loader=module['PrefetchLoader'](original,depth)
        assert len(loader)==len(original)
        assert list(loader)==original
        assert list(loader)==original

    def broken():
        yield 7
        raise ValueError('failed load')
    it=iter(module['PrefetchLoader'](broken(),2))
    assert next(it)==7
    with pytest.raises(ValueError,match='failed load'):
        next(it)


def test_short_probe_requires_repeatable_improvement_over_warm_baseline():
    template=Path(__file__).resolve().parents[1]/'templates/mil-classification/1.0.3/payload/mil_performance.py'
    select=runpy.run_path(str(template))['selected_depth']
    rows=[{'depth':d,'seconds':s} for d,s in (
        (0,1.8),(1,1.1),(2,0.9),(4,0.7),(4,1.3),(2,0.85),(1,1.1),(0,1.0))]
    assert select(rows)==2
    assert select([r for r in rows if r['depth']!=2])==0
    assert select(rows[:-1])==0
