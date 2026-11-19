import asyncio
import pytest
from pydantic import ValidationError
from pathoreason.manuscript import IssueDecision,ReviewDecision
from pathoreason.persistence import Conflict
from test_p1_service import fixture
from test_manuscript_review import setup,request_review,finish,decision,accepted

@pytest.mark.parametrize('raw',[{}, {'rationale':''},{'rationale':'  '},{'rationale':'请保留原始限制说明。'}])
def test_accept_allows_optional_user_note(raw):
    choice=IssueDecision(issue_id='issue_one',decision='accept',**raw)
    assert choice.rationale==raw.get('rationale','').strip()

@pytest.mark.parametrize('kind',['modify','reject','defer'])
@pytest.mark.parametrize('raw',[{}, {'rationale':''},{'rationale':' \n\t '}])
def test_alternatives_require_a_real_explanation(kind,raw):
    with pytest.raises(ValidationError,match='manuscript_issue_rationale_required'):
        IssueDecision(issue_id='issue_one',decision=kind,**raw)
    assert IssueDecision(issue_id='issue_one',decision=kind,rationale='  具体条件  ').rationale=='具体条件'

async def at_review(fixture):
    s,r,v,cid,tid,body=await setup(fixture)
    for _ in range(2):
        request_review(s,v,cid,tid);await finish(s,r,tid)
        await s.manuscripts.decide(cid,decision(s,cid));await s.goals.tick()
        tid=s.store.turns(cid)[-1]['id'];await accepted(s,tid)
    request_review(s,v,cid,tid,issues=[{'id':'issue_one','finding':'Clarify the exploratory limitation'},{'id':'issue_two','finding':'Clarify the caption'}]);await finish(s,r,tid)
    return s,r,v,cid

def test_accept_without_reason_is_audited_once_at_the_exact_review_version(fixture,monkeypatch):
    from fastapi.testclient import TestClient
    import pathoreason.api as api
    s,r,v,cid=asyncio.run(at_review(fixture));monkeypatch.setattr(api,'service',lambda:s)
    client=TestClient(api.app);base='/api/v2/conversations/'+cid+'/manuscript-review'
    before=s.manuscripts.view(cid);budget=s.formal.view(v.project_id).model_dump();calls=len(r.calls)
    payload={'request_key':'accept_review','expected_revision':before['revision'],'action':'approve','issues':[{'issue_id':'issue_one','decision':'accept'},{'issue_id':'issue_two','decision':'accept','rationale':''}]}
    # Completeness and explicit alternatives remain enforced independently of notes.
    assert client.post(base,json={**payload,'issues':[payload['issues'][0]]}).status_code==422
    assert client.post(base,json={**payload,'issues':[payload['issues'][0],payload['issues'][0]]}).status_code==422
    assert client.post(base,json={**payload,'issues':[payload['issues'][0],{'issue_id':'issue_two','decision':'reject'}]}).status_code==422
    assert s.manuscripts.view(cid)==before
    response=client.post(base,json=payload);assert response.status_code==200,response.text
    after=response.json();assert after['index']==3 and after['gate']=='scientific' and not after['author_content_approved']
    receipt=after['history'][-1];assert receipt['source']=='user_review_ui' and receipt['packet']['digest']==before['pending']['digest']
    assert receipt['comment']=='' and [x['rationale'] for x in receipt['issues']]==['','']
    assert client.post(base,json=payload).json()['revision']==after['revision']
    assert client.post(base,json={**payload,'request_key':'stale_review'}).status_code==409
    assert s.formal.view(v.project_id).model_dump()==budget and len(r.calls)==calls
    client.close();asyncio.run(s.close())
