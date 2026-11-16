import asyncio,json,io
import pytest
from urllib.error import HTTPError
from test_p1_service import fixture,settled
from pathoreason.provider_errors import provider_error_code
from pathoreason.runtime import visible_response
from pathoreason.training_files import canonical,validate_arguments
from pathoreason.bridge_feedback import http_failure

@pytest.mark.parametrize('error,expected',[
 ({'message':'You exceeded your current quota, please check your plan and billing details.'},'runtime_provider_quota_exceeded'),
 ({'data':{'responseBody':'{"error":{"code":"insufficient_quota"}}'}},'runtime_provider_quota_exceeded'),
 ({'type':'retry','message':'Too many requests'},'runtime_provider_rate_limited'),
 ({'message':'Rate limit reached for tokens per minute'},'runtime_provider_rate_limited'),
 ({'statusCode':429},None),({'message':'Internal Server Error'},None),
])
def test_provider_classification(error,expected):assert provider_error_code(error)==expected

@pytest.mark.parametrize('message,code',[
 ('You exceeded your current quota','runtime_provider_quota_exceeded'),
 ('Rate limit exceeded','runtime_provider_rate_limited'),
 ('Service unavailable','runtime_retry_blocked')])
def test_retry_stops_once_and_saves_safe_code(fixture,message,code):
 s,c,req,r=fixture
 async def retry(directory):return {sid:{'type':'retry','message':message+' SECRET_SENTINEL'} for sid in r.sessions}
 r.status=retry
 async def case():
  result=await s.submit(c['id'],req);tid=result['turn']['id'];await settled(s,tid)
  row=s.store.turn(tid)
  assert row['status']=='failed' and json.loads(row['document'])['error_code']==code
  assert r.abort_called and len(r.calls)==1
  assert 'SECRET_SENTINEL' not in json.dumps(row)
  await s.close()
 asyncio.run(case())

def test_terminal_native_quota_error_is_classified():
 result=visible_response([{'info':{'id':'m','role':'assistant','parentID':'u','error':{'name':'APIError','data':{'message':'You exceeded your current quota SECRET_SENTINEL'}}},'parts':[]}],'u')
 assert result['error']=='runtime_provider_quota_exceeded'
 assert 'SECRET_SENTINEL' not in json.dumps(result)

def test_path_errors_are_distinct(tmp_path):
 with pytest.raises(ValueError,match='absolute_path_required'):canonical('relative.json')
 with pytest.raises(ValueError,match='parent_traversal_forbidden'):canonical(tmp_path/'..'/'other')
 (tmp_path/'alias').symlink_to(tmp_path,target_is_directory=True)
 with pytest.raises(ValueError,match='traverse_links'):canonical(tmp_path/'alias'/'plan.json')

def test_supported_arguments_and_corrective_hint():
 validate_arguments([{'id':'u','args':['--manifest','{inputs}','--out={output}','--device={device}','{"seed":17}']}])
 for error in ['snapshot_not_registered','training_argument_placeholder_unknown:unit_0','training_parent_traversal_forbidden']:
  exc=HTTPError('http://localhost',422,'invalid',{},io.BytesIO(json.dumps({'detail':error}).encode()))
  result=http_failure(exc)
  assert result['error']==error and result['next']


def test_quota_stops_goal_with_provider_guidance(fixture):
 from test_p5_entry import study,formal_runtime
 s,_,request,r=fixture;formal_runtime(r);v=study(s)
 cid=s.store.conversations(v.project_id)[0]['id']
 s.goals.start=lambda:None
 async def retry(directory):return {sid:{'type':'retry','message':'You exceeded your current quota'} for sid in r.sessions}
 r.status=retry
 async def case():
  result=await s.submit(cid,{**request,'text':'Synthetic preparation','skill_id':None,'artifact_ids':[],'execution_mode':'research','goal_mode':'continuous'})
  tid=result['turn']['id'];await settled(s,tid);s.goals.process(tid)
  goal=s.goals.view(cid)
  assert goal.state=='blocked' and goal.reason=='runtime_provider_quota_exceeded'
  assert '百炼控制台' in goal.summary and '追加项目额度不能解除' in goal.summary
  assert goal.turns_used==1 and len(r.calls)==1
  await s.close()
 asyncio.run(case())
