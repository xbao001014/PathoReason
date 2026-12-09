"""Project creation data must reach the formal runtime, not just the ledger."""
import asyncio
import json
from pathlib import Path

from pathoreason.formal import StudyCreate
from pathoreason.persistence import Store, encoded
from pathoreason.service import Service
from test_p1_service import FakeRuntime, fixture, settled
from test_p5_entry import formal_runtime


def create(s, key='objective-context', objective='从原发灶影像预测区域结局\n按患者分组核对数据'):
    s.config['execution_environment']='bxn-server'
    return s.formal.create(StudyCreate(
        request_key=key, title='合成研究：初始信息持久化', objective=objective,
        budget={'max_turns':8, 'max_wall_seconds':120}))


def project_context(prompt):
    return json.loads(prompt.split('<project_context_json>\n',1)[1].split('\n</project_context_json>',1)[0])


def test_current_deployment_reaches_prompt_without_rewriting_creation_snapshot(fixture):
    s,_,_,_=fixture;s.config['api_port']=8631
    study=create(s);path=Path(study.workspace)/'AGENTS.md';before=path.read_bytes()
    s.config['api_port']=8641
    prompt=s.formal.instructions(study.project_id,s.formal.record(study.project_id))
    deployment=json.loads(prompt.split('<deployment_context_json>\n',1)[1].split('\n</deployment_context_json>',1)[0])
    assert deployment['api_base']=='http://127.0.0.1:8641'
    assert deployment['data_root']==str(s.data)
    assert 'do not guess ports' in prompt and path.read_bytes()==before


def test_creation_preserves_project_file_and_workspace_instructions(fixture):
    s,_,_,runtime=fixture
    study=create(s)
    root=Path(study.workspace)
    expected=s.store.project(study.project_id)
    original={name:(root/name).read_bytes() for name in ['project.json','study.json','AGENTS.md']}
    assert json.loads(original['project.json'])==expected
    context=project_context(original['AGENTS.md'].decode())
    assert context=={k:expected[k] for k in ['id','title','objective','revision']}
    assert Store(s.store.path).project(study.project_id)['objective']==expected['objective']
    assert create(s).project_id==study.project_id
    assert all((root/name).read_bytes()==content for name,content in original.items())
    assert not runtime.calls


def test_initial_purpose_reaches_first_later_and_reopened_conversations(fixture):
    s,_,request,runtime=fixture
    formal_runtime(runtime)
    study=create(s)
    cid=s.store.conversations(study.project_id)[0]['id']
    expected=s.store.project(study.project_id)
    request={**request,'skill_id':None,'artifact_ids':[], 'text':'请根据研究目的准备数据'}

    async def case():
        for index in range(2):
            result=await s.submit(cid,{**request,'request_key':f'purpose-{index}'})
            await settled(s,result['turn']['id'])
            assert project_context(runtime.calls[-1][3])['objective']==expected['objective']
        await s.close()
        # Native history is absent from this fresh service/runtime: authoritative
        # project data must still reach both existing and new conversations.
        fresh=FakeRuntime();formal_runtime(fresh)
        restored=Service(Store(s.store.path),fresh,s.config)
        try:
            new=restored.new_conversation(study.project_id,'另一个研究对话')
            for index,target in enumerate([cid,new['id']]):
                result=await restored.submit(target,{**request,'request_key':f'reloaded-{index}'})
                await settled(restored,result['turn']['id'])
                context=project_context(fresh.calls[-1][3])
                assert context=={k:expected[k] for k in ['id','title','objective','revision']}
        finally:
            await restored.close()
    asyncio.run(case())


def test_legacy_project_uses_frozen_objective_without_rewriting_evidence(fixture):
    s,_,request,runtime=fixture;formal_runtime(runtime)
    study=create(s);root=Path(study.workspace)
    (root/'project.json').unlink()
    # Match pre-fix studies: neither workspace metadata file contains the goal.
    (root/'AGENTS.md').write_text('# Historical workspace instructions\n')
    original={name:(root/name).read_bytes() for name in ['study.json','AGENTS.md']}
    cid=s.store.conversations(study.project_id)[0]['id']
    initial=s.store.project(study.project_id)['objective']
    other=create(s,'other-project','OTHER_PROJECT_OBJECTIVE')

    async def case():
        result=await s.submit(cid,{**request,'request_key':'legacy-purpose','skill_id':None,'artifact_ids':[]})
        await settled(s,result['turn']['id'])
        row=s.store.turn(result['turn']['id'])
        with s.store.connect() as db:
            snapshot=db.execute('SELECT document FROM context_snapshots WHERE turn_id=?',(row['id'],)).fetchone()[0]
            stored_study=db.execute('SELECT document FROM formal_studies WHERE project_id=?',(study.project_id,)).fetchone()[0]
        context=project_context(runtime.calls[-1][3])
        assert context['objective']==initial and context['id']==study.project_id
        assert 'OTHER_PROJECT_OBJECTIVE' not in runtime.calls[-1][3]
        # Later ledger changes cannot silently alter a submitted turn's goal.
        project=s.store.project(study.project_id)
        project.update(objective='A later explicit refinement',revision=2)
        with s.store.connect(True) as db:
            db.execute('UPDATE projects SET document=? WHERE id=?',(encoded(project),study.project_id))
        assert project_context(s.prompt(row))['objective']==initial
        next_turn=await s.submit(cid,{**request,'request_key':'refined-purpose','skill_id':None,'artifact_ids':[]})
        await settled(s,next_turn['turn']['id'])
        assert project_context(runtime.calls[-1][3])['objective']=='A later explicit refinement'
        assert not (root/'project.json').exists()
        assert all((root/name).read_bytes()==content for name,content in original.items())
        with s.store.connect() as db:
            assert db.execute('SELECT document FROM context_snapshots WHERE turn_id=?',(row['id'],)).fetchone()[0]==snapshot
            assert db.execute('SELECT document FROM formal_studies WHERE project_id=?',(study.project_id,)).fetchone()[0]==stored_study
        assert s.formal.view(other.project_id).used_turns==0
        await s.close()
    asyncio.run(case())
