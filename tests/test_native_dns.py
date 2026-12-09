import asyncio,json,os,shutil,subprocess,sys,textwrap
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
    assert cmd[6]=='slave'
    assert '--map-root-user' not in cmd and cmd[-4:]==command
    p=tmp_path/'opencode-resolv.conf';assert p.exists() and p.stat().st_mode&0o077==0


def test_dns_namespace_receives_late_mounts_and_keeps_resolver_private(tmp_path):
    """Make a shared fixture only inside an outer namespace, never on the host."""
    unshare=shutil.which('unshare')
    if not sys.platform.startswith('linux') or not unshare:pytest.skip('Linux unshare required')
    supported=subprocess.run([unshare,'--user','--map-current-user','--mount','--propagation','private','true'],capture_output=True)
    if supported.returncode:pytest.skip('unprivileged mount namespaces unavailable')
    root=Path(__file__).resolve().parents[1]
    child=textwrap.dedent('''
        import errno,json,os,sys,time
        from pathlib import Path
        p=Path(sys.argv[1]);(p/'ready').write_text('ready')
        deadline=time.monotonic()+8
        while not (p/'go').exists() and time.monotonic()<deadline:time.sleep(.01)
        status=dict(line.split(':',1) for line in Path('/proc/self/status').read_text().splitlines() if ':' in line)
        try:
            fd=os.open('/etc/resolv.conf',os.O_WRONLY|os.O_APPEND);os.close(fd);readonly=False
        except OSError as exc:readonly=exc.errno==errno.EROFS
        print(json.dumps({'late_mount_visible':(p/'late/marker').exists(),
            'capabilities_zero':all(int(status[k].strip(),16)==0 for k in ['CapInh','CapPrm','CapEff','CapAmb']),
            'resolver_readonly':readonly}))
    ''')
    parent=textwrap.dedent('''
        import ctypes,hashlib,json,os,subprocess,sys,time
        from pathlib import Path
        from pathoreason.native_dns import launch_command
        p=Path(sys.argv[1]);root=Path(sys.argv[2]);child=sys.argv[3]
        libc=ctypes.CDLL(None,use_errno=True)
        def mount(source,target,flags):
            if libc.mount(os.fsencode(source) if source else None,os.fsencode(target),None,flags,None):
                raise OSError(ctypes.get_errno(),'isolated mount fixture failed')
        mount(p,p,4096);mount(None,p,1<<20|16384)
        (p/'source').mkdir();(p/'late').mkdir();(p/'source/marker').write_text('fixture')
        original=hashlib.sha256(Path('/etc/resolv.conf').read_bytes()).hexdigest()
        cmd=launch_command([sys.executable,'-c',child,str(p)],{'native_dns_fallback_servers':['223.5.5.5']},p,root,sys.executable)
        proc=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            deadline=time.monotonic()+8
            while not (p/'ready').exists() and proc.poll() is None and time.monotonic()<deadline:time.sleep(.01)
            assert (p/'ready').exists(),'engine namespace did not start'
            assert not (p/'late/marker').exists()
            mount(p/'source',p/'late',4096);(p/'go').write_text('go')
            stdout,stderr=proc.communicate(timeout=10)
            assert proc.returncode==0,stderr
            result=json.loads(stdout)
            result['parent_resolver_unchanged']=hashlib.sha256(Path('/etc/resolv.conf').read_bytes()).hexdigest()==original
            print(json.dumps(result))
        finally:
            if proc.poll() is None:proc.kill();proc.communicate()
    ''')
    env=dict(os.environ,PYTHONPATH=str(root/'src'))
    result=subprocess.run([unshare,'--user','--map-current-user','--keep-caps','--mount','--propagation','private',sys.executable,'-c',parent,str(tmp_path),str(root),child],env=env,capture_output=True,text=True,timeout=25)
    assert result.returncode==0,result.stderr
    receipt=json.loads(result.stdout)
    assert receipt=={'late_mount_visible':True,'capabilities_zero':True,'resolver_readonly':True,'parent_resolver_unchanged':True}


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
