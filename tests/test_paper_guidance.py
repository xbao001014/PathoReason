"""Isolated engineering fixtures, not evidence that a research model read a paper."""
import asyncio
import copy
import hashlib
import io
import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from test_p1_service import fixture, settled
from test_p5_entry import formal_runtime
from pathoreason.contracts import canonical_digest
from pathoreason.paper_contracts import ASPECTS, PaperPackage, PaperOriginChange, PaperDecision, PaperTool
from pathoreason.formal import StudyCreate
from pathoreason.paper_extract import extract_pdf, MAX_PDF
from pathoreason.persistence import Conflict, Missing, Store
from pathoreason.service import Service

QUOTE='Synthetic cohort used patient-level separation and an independent validation cohort.'

def pdf(text=QUOTE,encrypted=False):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    writer=PdfWriter();page=writer.add_blank_page(width=612,height=792)
    if text:
        font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
        stream=DecodedStreamObject();stream.set_data(('BT /F1 12 Tf 50 700 Td ('+text+') Tj ET').encode())
        page[NameObject('/Contents')]=writer._add_object(stream)
    if encrypted:writer.encrypt('fixture-password')
    out=io.BytesIO();writer.write(out);return out.getvalue()

def study(s,key='paper_one',reference=None):
    s.config['execution_environment']='bxn-server'
    return s.formal.create(StudyCreate(request_key=key,title='Paper fixture',objective='Adapt a research route',
        budget={'max_turns':4,'max_wall_seconds':60},origin={'target':'Synthetic new object',
        'reference':reference or {'kind':'link','locator':'10.1234/synthetic-paper'}}))

def attach(s,pid,raw=None,key='source_one',**kwargs):
    raw=pdf() if raw is None else raw
    return s.paper.attach(pid,s.paper.view(pid).revision,key,raw,coverage='full_text',user=True,**kwargs)

def package(view,**changes):
    document=view.documents[0]['id'] if view.documents else 'paperdoc_missing'
    facts=[{'id':'fact_'+aspect,'aspect':aspect,'status':'unknown','statement':'Not reported in available source','citations':[]} for aspect in ASPECTS]
    facts[0].update(status='reported',statement='Synthetic source question',citations=[{'document_id':document,'page':1,'quote':QUOTE}])
    value={'pattern':{'title':'Synthetic source','core_question':'Synthetic scientific question',
        'reading_coverage':'full_text','facts':facts,'limitations':['Engineering fixture, not scientific evidence']},
        'adaptation':{'goal':'transfer','objective':'Independent question for a new object',
            'items':[{'fact_id':f['id'],'decision':'adjust' if f['status']=='reported' else 'pending','new_design':'Draft pending actual data','reason':'New object needs its own definition'} for f in facts],
            'data_gaps':[{'description':'Target cohort missing','blocking':True}],
            'minimum_validation':['Verify cohort then use supported public execution'],
            'costs':'No compute authorized by preparation','supported_conclusions':['No experimental conclusion yet'],
            'unsupported_steps':['Unavailable synthetic assay executor'],
            'comparability_limits':'Different object and endpoint cannot be numerically ranked against the original paper'}}
    value.update(changes);return value

def submit(s,pid,key='package_one',value=None):
    v=s.paper.view(pid)
    return s.paper.submit(pid,v.revision,key,value or package(v),{'kind':'engineering_fixture'})

def decision(view,action='adopt',key='adopt_one',**changes):
    p=next(p for p in view.packages if p['current'])
    return PaperDecision(request_key=key,expected_revision=view.revision,package_id=p['id'],action=action,**changes)

def test_creation_is_idempotent_source_bound_and_does_not_call_model_or_initialize_fake_stages(fixture):
    s,_,_,runtime=fixture;v=study(s);pid=v.project_id
    assert study(s).project_id==pid and v.research_mode=='paper_guided'
    assert s.paper.view(pid).origin.reference.locator=='https://doi.org/10.1234/synthetic-paper'
    with s.store.connect() as db:
        assert s.stages.get(db,pid) is None
        assert db.execute('SELECT COUNT(*) FROM paper_origins WHERE project_id=?',(pid,)).fetchone()[0]==1
    for field,value in [('target','Other object'),('borrow','Changed intent')]:
        body=StudyCreate(request_key='paper_one',title='Paper fixture',objective='Adapt a research route',budget={'max_turns':4,'max_wall_seconds':60},origin={'target':'Synthetic new object','reference':{'kind':'link','locator':'10.1234/synthetic-paper'},field:value})
        with pytest.raises(Conflict,match='idempotency'):s.formal.create(body)
    assert v.used_turns==0 and not runtime.calls

def test_ordinary_creation_keeps_the_old_digest_and_stages(fixture):
    s,_,_,_=fixture;s.config['execution_environment']='bxn-server'
    body=StudyCreate(request_key='ordinary',title='Ordinary',objective='Ordinary objective',budget={'max_turns':1,'max_wall_seconds':60})
    v=s.formal.create(body)
    payload=body.model_dump(mode='json');payload.pop('origin');payload.pop('task_routing');payload['budget'].pop('max_turn_wall_seconds')
    with s.store.connect() as db:
        assert db.execute('SELECT input_digest FROM formal_studies WHERE project_id=?',(v.project_id,)).fetchone()[0]==canonical_digest(payload)
        assert s.stages.get(db,v.project_id)['stage_id']=='data'
    assert v.research_mode=='standard' and s.paper.view(v.project_id) is None

@pytest.mark.parametrize('locator',['javascript:alert(1)','file:///etc/passwd','https://user:password@example.test/paper'])
def test_source_identity_rejects_unsafe_link_schemes_or_credentials(fixture,locator):
    s,*_=fixture
    with pytest.raises(ValidationError):study(s,reference={'kind':'link','locator':locator})

def test_pdf_original_is_exclusive_hashed_extracted_bounded_and_replay_safe(fixture):
    s,_,_,runtime=fixture;raw=pdf();sha=hashlib.sha256(raw).hexdigest()
    v=study(s,reference={'kind':'pdf','filename':'fixture.pdf','sha256':sha});pid=v.project_id
    view=attach(s,pid,raw);d=view.documents[0]
    assert view.revision==2 and d['sha256']==sha and d['status']=='extracted' and 'pages' not in d
    assert s.paper.read(pid,d['id'],1)['pages'][0]['text'].strip()==QUOTE
    assert s.paper.attach(pid,1,'source_one',raw,coverage='full_text',user=True).revision==2
    with pytest.raises(Conflict,match='identity'):attach(s,pid,pdf('Different source bytes'),key='different')
    assert s.paper.view(pid).revision==2 and not runtime.calls
    with pytest.raises(ValueError,match='page_not'):s.paper.read(pid,d['id'],2)

@pytest.mark.parametrize('raw,status',[(pdf(''),'extraction_insufficient'),(pdf(encrypted=True),'encrypted'),(b'%PDF-1.7\ninvalid','extraction_failed')])
def test_scanned_encrypted_and_failed_sources_do_not_claim_full_text(fixture,raw,status):
    s,*_=fixture;pid=study(s).project_id;view=attach(s,pid,raw)
    assert view.documents[0]['status']==status
    with pytest.raises(ValueError,match='full_text_not_available'):submit(s,pid)

def test_pdf_content_and_size_rejection_has_no_state_change(fixture):
    s,*_=fixture;pid=study(s).project_id
    for raw in (b'not pdf', b'%PDF-'+b'x'*MAX_PDF):
        with pytest.raises(ValueError):attach(s,pid,raw)
    assert s.paper.view(pid).revision==1 and s.paper.view(pid).documents==[]

def test_abstract_only_cannot_become_full_text_or_an_unlocated_fact(fixture):
    s,*_=fixture;pid=study(s).project_id
    view=s.paper.attach(pid,1,'abstract',QUOTE.encode(),format='text',coverage='abstract_only',user=True)
    with pytest.raises(ValueError,match='full_text'):submit(s,pid)
    value=package(view);value['pattern']['reading_coverage']='abstract_only'
    result=submit(s,pid,value=value)
    assert result.packages[0]['pattern']['reading_coverage']=='abstract_only'
    value['pattern']['facts'][0]['citations'][0]['quote']='Fabricated source quote'
    with pytest.raises(ValueError,match='quote_not_found'):submit(s,pid,key='bad_quote',value=value)
    value['pattern']['facts'][0]['citations'][0]['page']=2
    with pytest.raises(ValueError,match='quote_not_found'):submit(s,pid,key='bad_page',value=value)

def test_unknown_original_parameters_cannot_be_silently_retained(fixture):
    s,*_=fixture;pid=study(s).project_id;view=attach(s,pid);value=package(view)
    value['adaptation']['items'][1]['decision']='retain'
    with pytest.raises(ValidationError,match='unknown_or_conflicting'):PaperPackage.model_validate(value)
    value=package(view);value['pattern']['facts'].pop()
    with pytest.raises(ValidationError):PaperPackage.model_validate(value)

def test_main_supplement_conflicts_keep_both_locations_and_transfer_limits(fixture):
    s,*_=fixture;pid=study(s).project_id;attach(s,pid)
    other='Supplement describes a different cohort definition and validation procedure.'
    view=attach(s,pid,pdf(other),key='supplement',role='supplement')
    value=package(view);fact=value['pattern']['facts'][0]
    fact['status']='conflicting';fact['citations'].append({'document_id':view.documents[1]['id'],'page':1,'quote':other})
    result=submit(s,pid,value=value)
    assert len(result.packages[0]['pattern']['facts'][0]['citations'])==2
    assert result.packages[0]['adaptation']['goal']=='transfer'
    assert result.execution_authority is False

def test_exact_adoption_new_package_target_change_and_budget_survive_restore(fixture):
    s,_,_,runtime=fixture;pid=study(s).project_id;attach(s,pid);view=submit(s,pid)
    chosen=decision(view);accepted=s.paper.decide(pid,chosen)
    assert accepted.phase=='adopted' and accepted.decisions[0]['execution_authority'] is False
    assert s.paper.decide(pid,chosen).phase=='adopted'
    before=s.formal.view(pid).model_dump()
    new=s.new_conversation(pid,'Second conversation')
    restored=Service(Store(s.store.path),runtime,s.config)
    assert restored.paper.view(pid).phase=='adopted' and s.formal.view(pid).model_dump()==before
    assert 'paperpkg_' in restored.paper.prompt(pid)
    origin=restored.paper.view(pid).origin.model_copy(update={'target':'Changed research object'})
    changed=restored.paper.change_origin(pid,PaperOriginChange(request_key='new_target',expected_revision=2,origin=origin))
    assert changed.phase=='preparing' and changed.packages[0]['stale'] and changed.history[1]['origin']['target']=='Synthetic new object'
    with pytest.raises(Conflict,match='origin_changed'):restored.paper.decide(pid,decision(accepted,key='stale'))
    assert restored.paper.decide(pid,chosen).phase=='preparing'  # A retry acknowledges history, never re-adopts it.
    assert restored.formal.view(pid).model_dump()==before and not runtime.calls
    assert restored.store.conversation(new['id'])['project_id']==pid

def test_revision_feedback_and_new_version_do_not_reuse_old_adoption(fixture):
    s,*_=fixture;pid=study(s).project_id;attach(s,pid);view=submit(s,pid)
    view=s.paper.decide(pid,decision(view,action='revise',feedback='Clarify the patient grouping'))
    assert view.phase=='revision_requested'
    value=package(view);value['adaptation']['objective']='Revised scientific question'
    revised=submit(s,pid,key='package_two',value=value)
    assert revised.phase=='awaiting_adoption' and len(revised.packages)==2
    with pytest.raises(Conflict,match='package_changed'):s.paper.decide(pid,decision(view,key='old_version'))

def test_tampered_original_or_package_blocks_adoption_and_cross_project_sources_are_rejected(fixture):
    s,*_=fixture;pid=study(s).project_id;view=attach(s,pid);result=submit(s,pid)
    source=view.documents[0];root=Path(s.formal.record(pid)['workspace'])
    (root/source['path']).write_bytes(b'tampered')
    assert s.paper.view(pid).documents[0]['integrity']=='changed'
    assert s.paper.view(pid).phase=='source_changed'
    with pytest.raises(ValueError,match='evidence changed'):s.paper.decide(pid,decision(result))
    with pytest.raises(ValueError):s.paper.read(pid,source['id'],1)
    other=study(s,key='other').project_id
    with pytest.raises(Missing):s.paper.read(other,source['id'],1)

def test_symlink_source_and_output_paths_never_follow_links(fixture,tmp_path):
    s,*_=fixture;pid=study(s).project_id;root=Path(s.formal.record(pid)['workspace'])
    outside=tmp_path/'outside';outside.mkdir();(root/'inputs/papers').symlink_to(outside,target_is_directory=True)
    with pytest.raises((ValueError,OSError)):attach(s,pid)
    assert not list(outside.iterdir()) and s.paper.view(pid).revision==1

def test_native_tool_is_turn_and_scope_bound_and_cannot_adopt(fixture):
    s,_,request,runtime=fixture;formal_runtime(runtime);runtime.hold=True
    pid=study(s).project_id;cid=s.store.conversations(pid)[0]['id'];attach(s,pid)
    async def case():
        submitted=await s.submit(cid,{**request,'skill_id':None,'artifact_ids':[]})
        tid=submitted['turn']['id']
        for _ in range(40):
            if s.store.turn(tid)['status']=='running':break
            await asyncio.sleep(.02)
        grant=s.guidance.grant(tid)
        assert s.paper.call(PaperTool(turn_id=tid,grant=grant,operation='inspect')).project_id==pid
        with pytest.raises(Conflict,match='authority'):s.paper.call(PaperTool(turn_id=tid,grant='wrong',operation='inspect'))
        with pytest.raises(ValidationError):PaperTool(turn_id=tid,grant=grant,operation='adopt')
        with pytest.raises(Conflict,match='active_turn'):s.paper.decide(pid,PaperDecision(request_key='active_decision',expected_revision=2,package_id='paperpkg_missing',action='adopt'))
        await s.interrupt(tid);await settled(s,tid)
        with pytest.raises(Conflict,match='authority'):s.paper.call(PaperTool(turn_id=tid,grant=grant,operation='inspect'))
    asyncio.run(case())

def test_api_source_upload_user_decision_origin_change_and_cache_boundaries(fixture,monkeypatch):
    from fastapi.testclient import TestClient
    import pathoreason.api as api
    s,*_=fixture;pid=study(s).project_id
    monkeypatch.setattr(api.app.state,'service',s,raising=False)
    client=TestClient(api.app)
    base='/api/v2/formal-studies/'+pid+'/paper-guidance'
    assert client.get(base).headers['cache-control']=='no-store'
    assert client.put(base+'/pdf?expected_revision=1&request_key=bad',content=b'x',headers={'Content-Type':'text/plain'}).status_code==415
    response=client.put(base+'/pdf?expected_revision=1&request_key=upload',content=pdf(),headers={'Content-Type':'application/pdf'})
    assert response.status_code==200
    did=response.json()['documents'][0]['id']
    assert client.get(base+'/documents/'+did+'/content').content==pdf()
    view=submit(s,pid)
    assert client.post(base+'/decision',json=decision(view).model_dump(mode='json')).json()['phase']=='adopted'
    assert client.post('/internal/paper-guidance',json={'turn_id':'turn_missing','grant':'test','operation':'inspect'}).status_code==403
    assert client.get('/api/v2/research-projects/'+pid+'/research-map').json()['stages'][0]['id']=='paper_source'
    client.close()

def test_same_package_with_new_retry_key_does_not_duplicate_versions(fixture):
    s,*_=fixture;pid=study(s).project_id;attach(s,pid)
    view=submit(s,pid);again=submit(s,pid,key='same_bytes_new_key')
    assert len(again.packages)==1 and again.packages[0]['id']==view.packages[0]['id']
    assert len(s.store.artifacts(pid))==2

def test_long_text_reads_are_bounded_numbered_chunks_not_pdf_pages(fixture):
    s,*_=fixture;pid=study(s).project_id
    view=s.paper.attach(pid,1,'long_text',('x'*60000+'tail').encode(),format='text',coverage='full_text',user=True)
    doc=view.documents[0];assert doc['page_count']==3 and doc['location_kind']=='text_chunk'
    first=s.paper.read(pid,doc['id'],1);assert len(first['pages'][0]['text'])==30000
    assert s.paper.read(pid,doc['id'],3)['pages'][0]['text']=='tail'

def test_project_deletion_purges_paper_source_and_plan_content_but_keeps_budget(fixture):
    from test_project_lifecycle import body
    from test_conversation_lifecycle import install_delete
    s,_,_,runtime=fixture;install_delete(runtime);pid=study(s).project_id;attach(s,pid);submit(s,pid)
    before=s.formal.record(pid)['budget']
    assert asyncio.run(s.projects.delete(pid,body(s,pid))).state=='deleted'
    with s.store.connect() as db:
        for table in ('paper_origins','paper_documents','paper_packages','paper_actions'):
            assert db.execute('SELECT COUNT(*) FROM '+table+' WHERE project_id=?',(pid,)).fetchone()[0]==0
        assert json.loads(db.execute('SELECT document FROM formal_studies WHERE project_id=?',(pid,)).fetchone()[0])['budget']==before

def test_mcp_paper_schema_and_dispatch_do_not_accept_agent_decisions(monkeypatch,tmp_path):
    from test_guidance_mcp import run_bridge, request
    results,calls=run_bridge(monkeypatch,tmp_path,[{'jsonrpc':'2.0','id':1,'method':'tools/list'},
        request({'turn_id':'turn_fixture','grant':'PRIVATE_GRANT_VALUE','operation':'adopt'},2,'paper'),
        request({'turn_id':'turn_fixture','grant':'PRIVATE_GRANT_VALUE','operation':'inspect'},3,'paper')],responder={'status':'ok'})
    tool=next(t for t in results[0]['result']['tools'] if t['name']=='paper')
    assert set(tool['inputSchema']['properties']['operation']['enum'])=={'inspect','read','attach','submit'}
    assert results[1]['result']['isError'] is True and len(calls)==1
    assert calls[0].full_url.endswith('/internal/paper-guidance')
