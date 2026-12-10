import asyncio
from pathlib import Path

from fastapi.testclient import TestClient
from test_p1_service import fixture,settled
from test_p5_entry import study,formal_runtime
from test_task_workspaces import setup
from test_research_task_routing import intent
from pathoreason.settings import ROOT
from pathoreason.task_workspaces import TaskCodeRequest


def test_semantic_task_materializes_checks_and_freezes_without_mil_fallback(setup):
    workspaces,pid,call=setup
    workspaces.templates=ROOT/'templates'
    q=intent('semantic_segmentation',['wsi','region_polygons','subject_mapping'],'method_comparison')
    task=call(template=None,research_intent=q)
    assert task['template']=='semantic-segmentation/1.0.0'
    assert task['research_profile']['intent']['task_type']=='semantic_segmentation'
    assert 'segmentation_execution' in (Path(task['code_path'])/'runner.py').read_text()
    check=call('check','seg_check',task_id=task['id'],expected_revision=1)
    assert check['status']=='passed' and not check['execution_ready']
    frozen=call('freeze','seg_freeze',task_id=task['id'],expected_revision=1,check_id=check['id'])
    assert frozen['task_id']==task['id']


def test_current_turn_routes_task_and_binds_optional_improvement_workflow(fixture):
    async def case():
        s,_,request,runtime=fixture;formal_runtime(runtime)
        v=study(s);cid=s.store.conversations(v.project_id)[0]['id'];runtime.hold=True
        turn=await s.submit(cid,{**request,'request_key':'seg_routing','skill_id':None,'artifact_ids':[]})
        tid=turn['turn']['id']
        for _ in range(100):
            if s.store.turn(tid)['status']=='running':break
            await asyncio.sleep(.01)
        q=intent('semantic_segmentation',['wsi','region_polygons','subject_mapping'],'method_comparison')
        task=s.task_code.call(TaskCodeRequest(turn_id=tid,grant=s.guidance.grant(tid),operation='create',
            objective='Compare region segmentation baselines',idempotency_key='typed_task',research_intent=q))
        assert task['template']=='semantic-segmentation/1.0.0'
        stage=s.stages.view(cid)
        assert stage.stage_count==4 and stage.stage_ids==['data','baseline','analysis','manuscript']
        assert task['workflow_binding']['workflow_revision']==stage.revision
        assert 'CURRENT RESEARCH WORKFLOW' in s.stages.prompt(cid)
        assert task['id'] in s.stages.prompt(cid) and q['selection_reason'] in s.stages.prompt(cid)
        from pathoreason.research_map import project_map
        from pathoreason.research_workbench import project_snapshot
        assert [x.id for x in project_map(s,v.project_id).stages]==stage.stage_ids
        projection=project_snapshot(s,v.project_id)
        for item in projection['tasks']:
            assert not {'innovation','innovation_runs'} & {x['id'] for x in item['stages']}
        assert not s.stages.bind_task_profile(v.project_id,task['research_profile'])['applied']
        assert s.stages.view(cid).revision==stage.revision
        runtime.hold=False;await settled(s,tid)
    asyncio.run(case())


def test_preview_api_preserves_task_granularity_and_execution_boundary():
    from pathoreason.api import app
    client=TestClient(app)
    q=intent('semantic_segmentation',['wsi','patient_labels','subject_mapping'])
    response=client.post('/api/v2/research-task-routing/preview',json=q)
    assert response.status_code==200
    value=response.json()
    assert value['status']=='needs_data' and not value['execution_authorized']
    assert value['adapter']['template_family']=='semantic-segmentation'
    q['task_type']='survival'
    value=client.post('/api/v2/research-task-routing/preview',json=q).json()
    assert value['status']=='adapter_not_implemented'
