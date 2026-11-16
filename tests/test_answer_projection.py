import asyncio,json
import pytest
from pathoreason.runtime import visible_response
from pathoreason.answer_projection import refresh_answer
from pathoreason.persistence import Conflict
from test_p1_service import fixture,settled


def native(finish='stop',completed=True,text='最终结论。[证据](artifact:art_test)',parent='u',mid='a'):
    return {'info':{'id':mid,'role':'assistant','parentID':parent,'time':{'completed':10} if completed else {},'finish':finish,'tokens':{'input':12,'output':7}},'parts':[{'type':'text','text':text},{'type':'reasoning','text':'PRIVATE_SENTINEL'}]}


@pytest.mark.parametrize('finish,completed,expected',[('tool-calls',True,''),(None,False,''),('stop',True,'最终结论。[证据](artifact:art_test)'),('length',True,'最终结论。[证据](artifact:art_test)')])
def test_only_terminal_answer_is_public(finish,completed,expected):
    step=native('tool-calls',text='INTERMEDIATE_SENTINEL',mid='step')
    step['parts'].append({'id':'tool','type':'tool','tool':'read','state':{'status':'completed','input':{'filePath':'/fixture'},'output':'TOOL_SECRET'}})
    final=native(finish,completed)
    result=visible_response([step,final,native(text='UNRELATED',parent='other')],'u')
    assert result['text']==expected
    assert 'SENTINEL' not in json.dumps(result) and 'TOOL_SECRET' not in json.dumps(result)
    assert len(result['tools'])==1 and result['usage']['input_tokens']==24
    assert result['error']==('runtime_output_limit' if finish=='length' else None)


def test_later_incomplete_message_does_not_reuse_old_answer():
    result=visible_response([native(text='OLD'),native(None,False,mid='new')],'u')
    assert result['text']=='' and not result['complete']
    # Codex compatibility path keeps its existing public text protocol.
    assert visible_response([native(None,False,text='PUBLIC')],'u',final_text_only=False)['text']=='PUBLIC'


def test_historical_projection_is_verified_reversible_and_deleted_with_chat(fixture):
    s,c,request,r=fixture
    async def case():
        t=await s.submit(c['id'],request);tid=t['turn']['id'];await settled(s,tid)
        row=s.store.turn(tid);sid=s.store.conversation(c['id'])['native_session'];mid=row['native_message_id']
        final=row['text'];s.store.update(tid,text='INTERMEDIATE_SENTINEL\n\n'+final)
        original=s.store.turn(tid);timing=s.store.timing(tid)
        async def messages(*args):return [{'info':{'id':mid,'role':'user'},'parts':[]},native('tool-calls',text='INTERMEDIATE_SENTINEL',parent=mid,mid='step'),native(text=final,parent=mid)]
        r.messages=messages
        receipt=await refresh_answer(s.store,r,tid)
        assert receipt['display_chars']==len(final)
        assert s.view(original)['text']==final and s.store.turn(tid)==original and s.store.timing(tid)==timing
        s.store.update(tid,text='changed');assert s.view(s.store.turn(tid))['text']=='changed'
        async def call(*args):return []
        async def delete(*args):pass
        r.call=call;r.delete_session=delete
        await s.conversations.delete(c['id'])
        with s.store.connect() as db:assert not db.execute('select 1 from turn_answer_projection').fetchone()
    asyncio.run(case())


@pytest.mark.parametrize('case',['missing','uncompleted','mismatch'])
def test_history_rejects_unverified_source(fixture,case):
    s,c,request,r=fixture
    async def run():
        t=await s.submit(c['id'],request);tid=t['turn']['id'];await settled(s,tid);original=s.store.turn(tid);mid=original['native_message_id']
        async def messages(*args):
            return [] if case=='missing' else [{'info':{'id':mid,'role':'user'},'parts':[]},native(completed=case!='uncompleted',text='UNVERIFIED',parent=mid)]
        r.messages=messages
        with pytest.raises(Conflict,match='answer_source_'):await refresh_answer(s.store,r,tid)
        assert s.store.turn(tid)==original
    asyncio.run(run())


def test_failed_native_step_does_not_expose_intermediate_text():
    m=native(None,text='INTERMEDIATE_SENTINEL');m['info']['error']={'name':'MessageAbortedError'}
    result=visible_response([m],'u')
    assert result['text']=='' and result['error']=='MessageAbortedError'
