from copy import deepcopy
import ast
from hashlib import sha256
import json
from pathlib import Path

import pytest
from test_p1_service import fixture
import pathoreason.manuscript_semantics as semantics
from pathoreason.manuscript_diagram import render_diagram
from pathoreason.manuscript_figures import SCHEMA, check_figures


@pytest.fixture
def packet(tmp_path,monkeypatch):
    """Small source-bound study, independent of historical patient data."""
    config=tmp_path/'adapter'
    (config/'config').mkdir(parents=True)
    source=b'class Implemented:\n    def forward(self, x):\n        return x\n'
    digest=sha256(ast.dump(ast.parse(source).body[0],include_attributes=False).encode()).hexdigest()
    roles=('architecture','architecture_spec','abmil','outcome','execution')
    registry={semantics.ADAPTER:{'feature_dimension':256,'symbols':{r:{'Implemented':digest} for r in roles}}}
    (config/'config/manuscript-semantic-adapters.json').write_text(json.dumps(registry))
    monkeypatch.setattr(semantics,'ROOT',config)
    (tmp_path/'inputs').mkdir()
    refs={}
    def put(name,value):
        path=tmp_path/name
        path.parent.mkdir(exist_ok=True,parents=True)
        blob=value if isinstance(value,bytes) else json.dumps(value).encode()
        path.write_bytes(blob)
        return {'path':name,'sha256':sha256(blob).hexdigest()}
    for role in roles:refs[role]=put('inputs/'+role+'.py',source)
    recipes=[{'model':'AB_MIL'},
             {'model':'AB_MIL','feature_component':{'expression':'0.25 * x'}},
             {'model':'AB_MIL','feature_component':{'expression':'0.25 * x'},'architecture':{'modules':[{'kind':'linear_context_residual','version':1,'hidden_dim':16,'context_mode':'bag_shared'}]}},
             {'model':'AB_MIL','feature_component':{'expression':'0.25 * x'},'architecture':{'modules':[{'kind':'linear_context_residual','version':1,'hidden_dim':16}]}}]
    refs['plan']=put('inputs/plan.json',{'task':{'family':'regression','targets':[{'id':'fraction','kind':'continuous','transform':'identity'}]},'candidates':[{'recipe':r} for r in recipes]})
    refs['results']=put('inputs/results.csv',b'round,condition,rmse\nX,base,0.8\nX,removed,0.7\nX,shared,0.5\nX,local,0.6\n')
    refs['feature']=put('inputs/features.json',{'feature_dimension':512})
    contract={'schema_version':semantics.SCHEMA,'adapter':semantics.ADAPTER,'main_condition':'local',
              'conditions':[{'id':c,'candidate_index':i,'mode':m} for i,(c,m) in enumerate(
                  [('base','raw'),('removed','scaled_removal'),('shared','bag_shared'),('local','instance')])],
              'metrics':['rmse'],'sources':refs}
    reference=put('inputs/evidence.json',contract)
    spec=semantics.expected(tmp_path,reference)
    figure_ref=put('manuscript/figure.svg',render_diagram(spec['graph']))
    graph_ref=put('manuscript/graph.json',spec['graph'])
    manifest={'schema_version':SCHEMA,'semantic_contract':reference,'artifact_ids':['art_main'],'figures':[{
        'artifact_id':'art_main','figure_number':'1','file':figure_ref['path'],'kind':'diagram',
        'caption':spec['caption'],'sha256':figure_ref['sha256'],'sources':spec['source_refs'],'diagram':graph_ref}]}
    body='\n\n'.join(['# Study',spec['blocks']['method'],'![Method](figure.svg)',spec['caption'],spec['blocks']['results'],'Exploratory development evidence.'])
    return tmp_path,reference,spec,manifest,body,put,contract


def check(packet):
    root,ref,_,manifest,body,_,_=packet
    return check_figures(root,'manuscript/draft.md',body.encode(),manifest,semantic_contract=ref)


def test_correct_variant_results_and_paths(packet):
    result=check(packet)
    assert result['semantics']['mode']=='instance'
    assert result['semantics']['results'][-1]['values']['rmse']=='0.60000000'
    assert result['figures'][0]['diagram_edges']==24


@pytest.mark.parametrize('edge',[('scale','add'),('encode','pool'),('query','numerator'),('pool','head')])
def test_geometrically_valid_missing_required_input_is_blocked(packet,edge):
    _,_,spec,manifest,_,put,_=packet
    graph=deepcopy(spec['graph'])
    graph['edges']=[e for e in graph['edges'] if (e['from'],e['to'])!=edge]
    manifest['figures'][0]['diagram']=put('manuscript/wrong.json',graph)
    manifest['figures'][0]['file']='manuscript/figure.svg'
    manifest['figures'][0]['sha256']=put('manuscript/figure.svg',render_diagram(graph))['sha256']
    with pytest.raises(ValueError,match='semantic_data_path_mismatch'):
        check(packet)


def test_shared_query_cannot_replace_instance(packet):
    _,_,spec,manifest,_,put,_=packet
    graph=deepcopy(spec['graph'])
    graph['semantics']['mode']='bag_shared'
    manifest['figures'][0]['diagram']=put('manuscript/wrong-mode.json',graph)
    manifest['figures'][0]['sha256']=put('manuscript/figure.svg',render_diagram(graph))['sha256']
    with pytest.raises(ValueError,match='semantic_main_variant_mismatch'):check(packet)


def test_wrong_condition_number_and_unbound_abstract(packet):
    root,ref,spec,manifest,body,_,_=packet
    with pytest.raises(ValueError,match='semantic_results_block_mismatch'):
        check_figures(root,'manuscript/draft.md',body.replace('0.60000000','0.50000000').encode(),manifest,semantic_contract=ref)
    with pytest.raises(ValueError,match='semantic_unbound_numeric_claim'):
        check_figures(root,'manuscript/draft.md',(body+'\n\nAbstract RMSE = 0.5.').encode(),manifest,semantic_contract=ref)


def test_omitted_contract_empty_figures_and_changed_code_blocked(packet):
    root,ref,spec,manifest,body,_,_=packet
    manifest.pop('semantic_contract')
    with pytest.raises(ValueError,match='semantic_contract_binding_required'):check(packet)
    manifest['semantic_contract']=ref
    with pytest.raises(ValueError,match='semantic_main_diagram_required'):
        semantics.check_semantics(root,body.encode(),{'semantic_contract':ref,'figures':[]},ref)
    (root/'inputs/outcome.py').write_text('changed')
    with pytest.raises(ValueError,match='source_changed'):check(packet)


def test_source_version_not_silently_accepted(packet):
    root,ref,_,manifest,body,put,contract=packet
    contract['sources']['outcome']=put('inputs/changed.py',b'class Implemented:\n    def forward(self, x):\n        return x + x\n')
    replacement=put('inputs/revision.json',contract)
    with pytest.raises(ValueError,match='semantic_adapter_source_unsupported'):
        semantics.expected(root,replacement)


def test_primary_scope_is_explicit_and_shared_is_supported(packet):
    root,_,_,_,_,put,contract=packet
    contract['main_condition']='shared'
    ref=put('inputs/shared-contract.json',contract)
    spec=semantics.expected(root,ref)
    assert spec['mode']=='bag_shared'
    assert ('query','shared_query') in {(e['from'],e['to']) for e in spec['graph']['edges']}
    assert ('shared_query','numerator') in {(e['from'],e['to']) for e in spec['graph']['edges']}


def test_duplicate_result_keys_fail(packet):
    root,_,_,_,_,put,contract=packet
    contract['sources']['results']=put('inputs/duplicates.csv',b'round,condition,rmse\nX,local,0.1\nX,local,0.2\n')
    with pytest.raises(ValueError,match='semantic_result_condition_invalid'):
        semantics.expected(root,put('inputs/duplicates.json',contract))


def test_real_checkpoint_rejects_wrong_path_and_report_then_settles_correct(fixture,packet):
    import asyncio
    import shutil
    from test_manuscript_review import setup,request_review,finish,accepted,decision
    from pathoreason.study_io import publish_artifact
    from pathoreason.manuscript import ReviewMaterial
    from pathoreason.persistence import Conflict

    async def run():
        s,r,v,cid,tid,_=await setup(fixture)
        request_review(s,v,cid,tid);await finish(s,r,tid)
        await s.manuscripts.decide(cid,decision(s,cid));await s.goals.tick()
        tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
        source,ref,spec,manifest,body,_,_=packet
        root=Path(v.workspace)
        shutil.copytree(source/'inputs',root/'inputs',dirs_exist_ok=True)
        (root/'manuscript').mkdir(exist_ok=True)
        with s.store.connect(True) as db:
            state=s.manuscripts.get(db,v.project_id)
            state['semantic_contract']=ref
            s.manuscripts.save(db,state,'test_semantic_intake')
        real=s.goals.checkpoint
        s.goals.checkpoint=lambda _:None
        request=request_review(s,v,cid,tid)
        s.goals.checkpoint=real
        def publish(role,path,blob):
            (root/path).write_bytes(blob)
            art=publish_artifact(s,v.project_id,path,role)
            request.manuscript_review.materials=[m for m in request.manuscript_review.materials if m.role!=role]
            request.manuscript_review.materials.append(ReviewMaterial(role=role,label=role,artifact_id=art.id))
            request.evidence.artifact_ids=[m.artifact_id for m in request.manuscript_review.materials]
            return art
        def candidate(version,text,graph):
            def local(name,data):
                path=f'manuscript/{version}-{name}'
                (root/path).write_bytes(data)
                return {'path':path,'sha256':sha256(data).hexdigest()}
            gref=local('graph.json',json.dumps(graph).encode())
            svg=render_diagram(graph)
            figure=publish('figure',f'manuscript/{version}-figure.svg',svg)
            mf=deepcopy(manifest)
            mf['artifact_ids']=[figure.id]
            row=mf['figures'][0]
            row.update(artifact_id=figure.id,file=f'manuscript/{version}-figure.svg',sha256=figure.sha256,diagram=gref)
            publish('figure_manifest',f'manuscript/{version}-manifest.json',json.dumps(mf).encode())
            publish('figure_audit',f'manuscript/{version}-audit.json',b'{}')
            draft=publish('manuscript',f'manuscript/{version}-draft.md',text.replace('](figure.svg)',f']({version}-figure.svg)').encode())
            request.manuscript_review.audited_manuscript_sha256=draft.sha256
        wrong=deepcopy(spec['graph'])
        wrong['edges']=[e for e in wrong['edges'] if (e['from'],e['to'])!=('encode','pool')]
        candidate('wrong-path',body,wrong)
        with pytest.raises(ValueError,match='semantic_data_path_mismatch'):real(request)
        candidate('wrong-number',body.replace('0.60000000','0.50000000'),spec['graph'])
        with pytest.raises(ValueError,match='semantic_results_block_mismatch'):real(request)
        candidate('correct',body,spec['graph'])
        real(request);await finish(s,r,tid)
        pending=s.manuscripts.view(cid)['pending']
        assert pending['figure_validation']['semantics']['mode']=='instance'
        (root/'inputs/results.csv').write_text('changed evidence')
        with pytest.raises(Conflict,match='manuscript_figure_evidence_changed'):
            await s.manuscripts.decide(cid,decision(s,cid))
        await s.close()
    asyncio.run(run())
