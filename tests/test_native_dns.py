import asyncio,json,os
from pathlib import Path
import pytest
from pathoreason.native_dns import servers,resolver_document,launch_command,install_resolver
from pathoreason.provider_errors import provider_error_code
from pathoreason.runtime import visible_response
from test_p1_service import fixture,settled


@pytest.mark.parametrize('bad',[None,'223.5.5.5',['example.org'],['1.1.1.1;id'],['0.0.0.0'],['::'],['127.0.0.1'],['224.0.0.1'],['1.1.1.1']*3,[1]])
def test_invalid_resolver_configuration_is_rejected(bad):
    with pytest.raises(ValueError,match='native_dns_servers_invalid'):servers({'native_dns_fallback_servers':bad})


def test_resolver_retains_host_dns_and_search_before_opt_in_fallback():
    original='nameserver 127.0.0.53\nsearch tail.example\noptions edns0 trust-ad timeout:7 attempts:4 rotate\n'
    result=resolver_document(original,['223.5.5.5'])
    assert result.index('nameserver 127.0.0.53')<result.index('nameserver 223.5.5.5')
    assert 'search tail.example' in result and 'edns0 trust-ad' in result
    assert 'timeout:1 attempts:1' in result and 'rotate' not in result and 'timeout:7' not in result
    assert servers({})==[] and servers({'native_dns_fallback_servers':['223.5.5.5','223.5.5.5']})==['223.5.5.5']


def test_dns_count_remains_compatible_with_resolver_limits():
    result=resolver_document('nameserver 127.0.0.53\nnameserver 192.0.2.1\nnameserver 192.0.2.2\n',['223.5.5.5','223.6.6.6'])
    assert [l for l in result.splitlines() if l.startswith('nameserver')]==['nameserver 127.0.0.53','nameserver 223.5.5.5','nameserver 223.6.6.6']


def test_disabled_dns_is_a_noop_and_enabled_dns_preserves_command_and_identity(tmp_path,monkeypatch):
    command=['/native/opencode','serve','--port','8528'];root=Path(__file__).resolve().parents[1]
    assert launch_command(command,{},tmp_path,root,'/python') is command
    monkeypatch.setattr('pathoreason.native_dns.shutil.which',lambda _: '/usr/bin/unshare')
    cmd=launch_command(command,{'native_dns_fallback_servers':['223.5.5.5']},tmp_path,root,'/python')
    assert cmd[:6]==['/usr/bin/unshare','--user','--map-current-user','--keep-caps','--mount','--propagation']
    assert '--map-root-user' not in cmd and cmd[-4:]==command
    p=tmp_path/'opencode-resolv.conf';assert p.exists() and p.stat().st_mode&0o077==0


def test_missing_namespace_support_never_silently_changes_host_resolution(tmp_path,monkeypatch):
    monkeypatch.setattr('pathoreason.native_dns.shutil.which',lambda _:None)
    with pytest.raises(RuntimeError,match='native_dns_namespace_unavailable'):launch_command(['native'],{'native_dns_fallback_servers':['223.5.5.5']},tmp_path,tmp_path,'python')
    assert not (tmp_path/'opencode-resolv.conf').exists()


def test_direct_execution_cannot_bind_the_host_resolver(tmp_path):
    source=tmp_path/'resolver';source.write_text('nameserver 223.5.5.5\n')
    user=str(Path('/proc/self/ns/user').readlink());mount=str(Path('/proc/self/ns/mnt').readlink())
    with pytest.raises(RuntimeError,match='native_dns_private_namespace_required'):install_resolver(source,user,mount)


@pytest.mark.parametrize('message,code',[
 ('[Errno -3] Temporary failure in name resolution','runtime_provider_dns_failed'),
 ('getaddrinfo ENOTFOUND example.invalid','runtime_provider_dns_failed'),
 ('EAI_AGAIN','runtime_provider_dns_failed'),
 ('AI_APICallError: Cannot connect to API: Unable to connect. Is the computer able to access the url?','runtime_provider_connection_failed'),
 ('connect ECONNREFUSED 192.0.2.1:443','runtime_provider_connection_failed'),
 ('ConnectTimeout','runtime_provider_connection_failed'),
])
def test_connection_errors_do_not_become_quota_or_generic_errors(message,code):
    assert provider_error_code({'type':'retry','message':message})==code
    v=visible_response([{'info':{'id':'m','role':'assistant','parentID':'u','error':{'name':'APIError','data':{'message':message+' PRIVATE_KEY_SENTINEL'}}},'parts':[]}],'u')
    assert v['error']==code and 'PRIVATE_KEY_SENTINEL' not in json.dumps(v)


@pytest.mark.parametrize('native_message,code',[
 ('Cannot connect to API: Unable to connect.','runtime_provider_connection_failed'),
 ('Temporary failure in name resolution','runtime_provider_dns_failed'),
])
def test_retry_is_stopped_once_with_specific_safe_error(fixture,native_message,code):
    s,c,req,r=fixture
    async def retry(directory):return {sid:{'type':'retry','message':native_message+' PRIVATE_KEY_SENTINEL'} for sid in r.sessions}
    r.status=retry
    async def case():
        result=await s.submit(c['id'],req);tid=result['turn']['id'];await settled(s,tid)
        row=s.store.turn(tid);assert json.loads(row['document'])['error_code']==code
        assert row['status']=='failed' and r.abort_called and len(r.calls)==1
        assert 'PRIVATE_KEY_SENTINEL' not in json.dumps(row)
        await s.close()
    asyncio.run(case())
