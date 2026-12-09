"""Stopped native commands cannot survive into the next prompt."""
import asyncio,json
import pytest
from pathoreason.runtime import OpenCode,RuntimePermissionsUnavailable
from pathoreason.persistence import Conflict
from test_project_routing import routed,body,permission
from test_goals import accepted
from test_p1_service import fixture,settled


def native(tmp_path):
    runtime=OpenCode(tmp_path,1);runtime.pending=[];runtime.actions=[];runtime.busy=False
    async def call(method,path,directory=None,body=None):
        runtime.actions.append((method,path,body))
        if path=='/permission':return list(runtime.pending)
        if path=='/session/status':return {'target':{'type':'busy' if runtime.busy else 'idle'}}
        if path=='/session/target/abort':runtime.busy=False;return True
        if path.startswith('/permission/'):
            rid=path.split('/')[2]
            assert body=={'reply':'reject'}
            runtime.pending=[p for p in runtime.pending if p['id']!=rid];return True
        raise AssertionError(path)
    runtime.call=call
    return runtime


def request(rid,session='target'):
    return {'id':rid,'sessionID':session,'permission':'bash','metadata':{},'patterns':['echo fixture']}


def test_abort_denies_pending_commands_before_return_and_preserves_other_sessions(tmp_path):
    r=native(tmp_path);r.busy=True;r.pending=[request('stopped'),request('unrelated','other')]
    asyncio.run(r.abort('target','/fixture'))
    assert r.pending==[request('unrelated','other')]
    assert r.actions[0][1]=='/session/target/abort'
    assert [a for a in r.actions if a[0]=='POST']==[
        ('POST','/session/target/abort',{}),('POST','/permission/stopped/reply',{'reply':'reject'})]
    receipts=list((tmp_path/'runtime/control').glob('permission-cancel-*.json'))
    assert len(receipts)==1 and json.loads(receipts[0].read_text())['request_ids']==['stopped']
    assert receipts[0].stat().st_mode&0o077==0


def test_next_prompt_reconciles_legacy_stopped_requests_without_aborting_any_session(tmp_path):
    r=native(tmp_path);r.pending=[request('legacy')]
    asyncio.run(r.ensure_session_ready('target','/fixture'))
    assert r.pending==[] and not any('/abort' in path for _,path,_ in r.actions)
    assert json.loads(next((tmp_path/'runtime/control').glob('*.json')).read_text())['reason']=='before_new_prompt'


def test_busy_session_is_not_cleaned_and_stuck_request_is_never_resent(tmp_path):
    r=native(tmp_path);r.busy=True;r.pending=[request('live')]
    with pytest.raises(Conflict,match='runtime_busy'):asyncio.run(r.ensure_session_ready('target','/fixture'))
    assert not any(m=='POST' for m,_,_ in r.actions)
    r.busy=False;original=r.call
    async def stuck(method,path,*args,**kwargs):
        if method=='POST':r.actions.append((method,path,kwargs.get('body')));return True
        return await original(method,path,*args,**kwargs)
    r.call=stuck
    with pytest.raises(RuntimePermissionsUnavailable):asyncio.run(r.ensure_session_ready('target','/fixture'))
    assert sum(m=='POST' for m,_,_ in r.actions)==1


def test_public_stop_has_one_cancellation_owner_and_next_turn_starts_clean(routed):
    s,r,req,create=routed;pid,cid=create('stop-permission');calls=[]
    original=r.abort
    async def abort(session,directory):
        calls.append(session)
        # Model the native adapter's reject-only cleanup at the cancellation boundary.
        r.permissions=[p for p in r.permissions if p['sessionID']!=session]
        await original(session,directory)
    r.abort=abort
    async def case():
        tid=(await s.submit(cid,body(s,pid,req,'first')))['turn']['id'];await accepted(s,tid)
        permission(s,r,tid,'stopped-request')
        await s.interrupt(tid);await settled(s,tid)
        assert s.store.turn(tid)['status']=='interrupted' and len(calls)==1 and not r.permissions
        r.abort_called=False
        next_tid=(await s.submit(cid,body(s,pid,req,'next')))['turn']['id'];await accepted(s,next_tid)
        assert len(calls)==1 and not await s.formal.pending(cid)
        await s.close()
    asyncio.run(case())
