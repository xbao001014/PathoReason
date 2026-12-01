"""Synthetic platform handoffs: no real service restart, model or GPU execution."""
import asyncio
import json
import os
from pathlib import Path
import time

import pytest

from test_p1_service import fixture
from test_goals import start, accepted, finish
from pathoreason.contracts import canonical_digest
from pathoreason.goals import GoalCheckpoint, GoalControl
from pathoreason.persistence import Conflict
from pathoreason.platform_maintenance import PlatformMaintenance, MaintenanceTool, MaintenanceRecovery, atomic_json
from pathoreason.platform_maintenance_worker import run_job, Deployment


async def prepared(fixture,monkeypatch):
    s,r,v,cid,tid,_=await start(fixture)
    root=s.data/'synthetic-platform'
    for name,content in {'src/pathoreason/example.py':'VALUE = 1\n','scripts/service.py':'# never executed\n','tests/test_example.py':'# synthetic regression profile\n'}.items():
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(content)
    registry={'schema':'pathoreason.platform-maintenance/1','components':{'example':{'paths':['src/pathoreason/example.py','tests/test_example.py'],'tests':['tests/test_example.py']}},'deadline_seconds':60,'test_timeout_seconds':10}
    (root/'config').mkdir();(root/'config/platform-maintenance.json').write_text(json.dumps(registry))
    s.config['platform_maintenance_enabled']=True
    m=PlatformMaintenance(s,root);s.maintenance=m;spawns=[]
    monkeypatch.setattr(m,'spawn',spawns.append)
    (root/'src/pathoreason/example.py').write_text('VALUE = 2\n')
    body=MaintenanceTool(turn_id=tid,grant=s.guidance.grant(tid),operation='request',request_key='repair-example',components=['example'],reason='Authorized synthetic platform repair')
    return s,r,v,cid,tid,m,body,spawns


async def waiting(fixture,monkeypatch,checkpoint=True):
    s,r,v,cid,tid,m,body,spawns=await prepared(fixture,monkeypatch)
    result=m.call(body)
    if checkpoint:
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=s.guidance.grant(tid),expected_revision=s.goals.view(cid).revision,
            outcome='waiting',summary='Synthetic platform maintenance requested',wait_for=result['wait_for']))
    await finish(s,r,tid)
    return s,r,v,cid,tid,m,result['id'],spawns


class FakeDeployment:
    def __init__(self,manager,*,loaded=False,fail=None):
        self.manager=manager;self.loaded=loaded;self.fail=fail;self.calls=[]
    def check_source(self,job):
        if time.time()>job['deadline']:raise TimeoutError('maintenance_deadline')
        if self.manager.manifest()!=job['candidate']:raise Conflict('maintenance_candidate_changed')
    def test(self,job):
        self.calls.append('test')
        if self.fail=='test':raise Conflict('maintenance_regression_failed')
    def idle(self,job):return True
    def sleep(self):raise AssertionError('Unexpected polling in this fixture')
    def already_loaded(self,job):return self.loaded
    def reload(self,job):
        self.calls.append('reload');self.loaded=True
        self.manager.loaded_manifest=job['candidate'];self.manager.loaded_digest=job['candidate_digest']
    def verify(self,job):
        self.calls.append('verify');self.check_source(job)
        if self.fail=='verify' or not self.loaded or not self.manager.get(job['id']).get('tests_passed'):
            raise Conflict('maintenance_verification_failed')
        self.manager.loaded_manifest=job['candidate'];self.manager.loaded_digest=job['candidate_digest']
        self.manager.update(job['id'],verification_pid=os.getpid())


@pytest.mark.parametrize('checkpoint',[True,False])
def test_registered_maintenance_waits_without_model_polling_and_resumes_once(fixture,monkeypatch,checkpoint):
    async def case():
        s,r,v,cid,tid,m,rid,spawns=await waiting(fixture,monkeypatch,checkpoint)
        before=s.formal.view(v.project_id)
        assert s.goals.view(cid).state=='waiting'
        assert s.goals.view(cid).wait_for.kind=='platform_maintenance'
        assert spawns==[rid]
        for _ in range(3):await s.goals.tick()
        assert len(r.calls)==1 and s.formal.view(v.project_id).used_turns==before.used_turns
        driver=FakeDeployment(m);assert run_job(m,rid,driver)
        assert m.get(rid)['status']=='completed'
        run_job(m,rid,driver)
        assert driver.calls==['test','reload','verify']
        await s.goals.tick();assert s.goals.view(cid).state=='active'
        await s.goals.tick();follow=s.store.turns(cid)[-1]['id'];await accepted(s,follow)
        assert len(r.calls)==2 and s.formal.view(v.project_id).used_turns==before.used_turns+1
        assert s.formal.view(v.project_id).budget==before.budget
        assert not s.goals.view(cid).scientific_approval and not s.training.list(v.project_id)
        await s.close()
    asyncio.run(case())


def test_request_idempotency_and_read_only_scope_are_enforced(fixture,monkeypatch):
    async def case():
        s,r,v,cid,tid,m,body,spawns=await prepared(fixture,monkeypatch)
        a=m.call(body);b=m.call(body);assert a['id']==b['id']
        with pytest.raises(Conflict,match='idempotency'):
            m.call(body.model_copy(update={'reason':'Different intent'}))
        with pytest.raises(Conflict,match='grant'):
            m.call(body.model_copy(update={'grant':'wrong'}))
        original=s.goals.frozen_config
        monkeypatch.setattr(s.goals,'frozen_config',lambda db,turn:{**original(db,turn),'execution_scope':'inspection'})
        with pytest.raises(Conflict,match='outside_active_goal'):m.call(body)
        inspect=MaintenanceTool(turn_id=tid,grant=body.grant,operation='inspect',maintenance_id=a['id'])
        assert m.call(inspect)['id']==a['id']
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('fault',['unknown','unloaded_none','unreviewed','disabled','profile'])
def test_only_configured_components_and_tests_can_request_reload(fixture,monkeypatch,fault):
    async def case():
        s,r,v,cid,tid,m,body,_=await prepared(fixture,monkeypatch)
        if fault=='unknown':body=body.model_copy(update={'components':['arbitrary_shell']})
        if fault=='unloaded_none':(m.root/'src/pathoreason/example.py').write_text('VALUE = 1\n')
        if fault=='unreviewed':(m.root/'scripts/service.py').write_text('UNREVIEWED = True\n')
        if fault=='disabled':m.enabled=False
        if fault=='profile':
            p=m.registry_path;raw=json.loads(p.read_text());raw['components']['example']['tests']=['../../arbitrary.sh'];p.write_text(json.dumps(raw))
            m.loaded_manifest=m.manifest()
            (m.root/'src/pathoreason/example.py').write_text('VALUE = 3\n')
        with pytest.raises((Conflict,ValueError)):m.call(body)
        assert not list(m.directory.glob('maint_*.json'))
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('fault',['test','verify','source_changed','expired'])
def test_failed_or_changed_maintenance_never_resumes_research(fixture,monkeypatch,fault):
    async def case():
        s,r,v,cid,tid,m,rid,_=await waiting(fixture,monkeypatch)
        if fault=='source_changed':(m.root/'src/pathoreason/example.py').write_text('VALUE = 9\n')
        driver=FakeDeployment(m,fail=fault)
        if fault=='expired':
            with monkeypatch.context() as patch:
                patch.setattr(time,'time',lambda:m.get(rid)['deadline']+1)
                run_job(m,rid,driver)
        else:run_job(m,rid,driver)
        assert m.get(rid)['status']=='failed'
        await s.goals.tick()
        goal=s.goals.view(cid)
        assert goal.state=='blocked' and goal.reason=='goal_platform_maintenance_failed'
        assert len(r.calls)==1 and not s.training.list(v.project_id)
        await s.close()
    asyncio.run(case())


@pytest.mark.parametrize('change',['pause','cancel','new_goal'])
def test_user_controls_or_replaced_target_are_never_undone(fixture,monkeypatch,change):
    async def case():
        s,r,v,cid,tid,m,rid,_=await waiting(fixture,monkeypatch)
        if change=='new_goal':
            with s.store.connect(True) as db:
                g=s.goals._latest(db,cid);g['last_turn_id']='turn_other'
                db.execute('UPDATE research_goals SET document=? WHERE id=?',(json.dumps(g),g['id']))
        else:
            await s.goals.control(cid,GoalControl(expected_revision=s.goals.view(cid).revision,action=change))
        driver=FakeDeployment(m);run_job(m,rid,driver)
        assert m.get(rid)['status']=='cancelled' and not driver.calls
        assert len(r.calls)==1
        if change!='new_goal':assert s.goals.view(cid).state==('paused' if change=='pause' else 'cancelled')
        await s.close()
    asyncio.run(case())


def test_unknown_reload_result_is_not_blindly_replayed(fixture,monkeypatch):
    async def case():
        s,r,v,cid,tid,m,rid,_=await waiting(fixture,monkeypatch)
        m.update(rid,status='reloading',tests_passed=True)
        driver=FakeDeployment(m,loaded=False)
        run_job(m,rid,driver)
        assert driver.calls==['verify'] and m.get(rid)['status']=='failed'
        await s.close()
    asyncio.run(case())


def test_recovery_of_already_loaded_patch_still_verifies_and_preserves_budget(fixture,monkeypatch):
    async def case():
        s,r,v,cid,tid,m,body,spawns=await prepared(fixture,monkeypatch)
        s.goals.checkpoint(GoalCheckpoint(turn_id=tid,grant=body.grant,expected_revision=s.goals.view(cid).revision,
            outcome='blocked',summary='Platform reload is required',blocker={'kind':'platform','capability':'platform_maintenance','required_action':'Load tested repair'}))
        await finish(s,r,tid)
        m.loaded_manifest=m.manifest();m.loaded_digest=canonical_digest(m.loaded_manifest)
        budget=s.formal.view(v.project_id)
        b=MaintenanceRecovery(expected_revision=s.goals.view(cid).revision,request_key='recover-platform',components=['example'],reason='Load existing authorized repair')
        job=m.recover_goal(cid,b);assert m.recover_goal(cid,b)['id']==job['id']
        driver=FakeDeployment(m,loaded=True);run_job(m,job['id'],driver)
        assert driver.calls==['test','verify']
        await s.goals.tick();assert s.goals.view(cid).state=='active'
        assert s.formal.view(v.project_id)==budget
        await s.close()
    asyncio.run(case())


def test_no_proof_or_foreign_run_can_unlock_a_goal(fixture,monkeypatch):
    async def case():
        s,r,v,cid,tid,m,rid,_=await waiting(fixture,monkeypatch)
        # A hand-written completed label without exact source proof is insufficient.
        m.update(rid,status='completed',verified_digest='0'*64)
        await s.goals.tick()
        assert s.goals.view(cid).state=='blocked'
        await s.close()
    asyncio.run(case())


def test_signed_request_and_completion_cannot_be_replaced(fixture,monkeypatch):
    async def case():
        s,r,v,cid,tid,m,rid,_=await waiting(fixture,monkeypatch)
        original=json.loads(m.path(rid).read_text())
        altered={**original,'tests':['tests/test_other.py']}
        atomic_json(m.path(rid),altered)
        with pytest.raises(Conflict,match='request_changed'):m.get(rid)
        atomic_json(m.path(rid),{**original,'status':'completed','tests_passed':True,
            'verification_pid':os.getpid(),'verified_digest':original['candidate_digest']})
        m.loaded_digest=original['candidate_digest']
        await s.goals.tick()
        assert s.goals.view(cid).state=='blocked' and len(r.calls)==1
        await s.close()
    asyncio.run(case())


def test_reload_uses_real_child_process_and_keeps_native_identity(fixture,monkeypatch):
    """Exercise the deployment fence/backup/HTTP verification using isolated child APIs."""
    import socket
    import subprocess
    import sys
    import urllib.request
    async def case():
        s,r,v,cid,tid,m,rid,_=await waiting(fixture,monkeypatch)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
        s.config['api_port']=port
        control=s.data/'runtime/control';control.mkdir(parents=True,exist_ok=True)
        def record(pid):return {'pid':pid,'identity':Path(f'/proc/{pid}/stat').read_text().split()[21],'port':port}
        native=record(os.getpid());atomic_json(control/'opencode.json',native)
        server="""import sys,os,json
from http.server import BaseHTTPRequestHandler,HTTPServer
class Handler(BaseHTTPRequestHandler):
 def do_GET(self):
  raw=json.dumps(dict(pid=os.getpid(),loaded_digest=sys.argv[2])).encode()
  self.send_response(200);self.end_headers();self.wfile.write(raw)
 def log_message(self,*args):pass
HTTPServer(('127.0.0.1',int(sys.argv[1])),Handler).serve_forever()
"""
        children=[]
        def launch(digest):
            child=subprocess.Popen([sys.executable,'-c',server,str(port),digest],cwd=m.root,
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            children.append(child);atomic_json(control/'app.json',record(child.pid))
            for _ in range(100):
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}',timeout=.2) as response:
                        if json.load(response)['pid']==child.pid:return
                except OSError:pass
                time.sleep(.02)
            raise AssertionError('Synthetic API did not start')
        try:
            launch(m.loaded_digest);old=children[-1].pid
            driver=Deployment(m)
            monkeypatch.setattr(driver,'idle',lambda job:True)
            monkeypatch.setattr(driver,'busy',lambda db,job:False)
            def service(operation):
                if operation=='stop-app':children[-1].terminate();children[-1].wait(timeout=3)
                elif operation=='start':launch(m.get(rid)['candidate_digest'])
                else:raise AssertionError(operation)
            monkeypatch.setattr(driver,'service',service)
            # Use a real subprocess regression profile in the isolated candidate.
            (m.root/'tests/test_example.py').write_text('def test_candidate():\n    assert 1 + 1 == 2\n')
            # The pinned receipt must be produced after the fixture test is written.
            # Rebuild the receipt before any deployment; immutable tampering is not used.
            m.path(rid).unlink()
            with s.store.connect() as db:goal=s.goals._latest(db,cid)
            m.create(goal,'repair-example',['example'],'Authorized synthetic platform repair')
            assert run_job(m,rid,driver)
            job=m.get(rid)
            assert job['status']=='completed',job.get('error')
            assert job['verification_pid']==children[-1].pid!=old
            assert driver.process('opencode')==native
            assert not (control/'delivery-maintenance').exists()
            assert (m.directory/(rid+'.before.sqlite3')).is_file()
            assert (m.directory/(rid+'.candidate.tar.gz')).is_file()
            assert len(r.calls)==1 and not s.training.list(v.project_id)
        finally:
            for child in children:
                if child.poll() is None:child.terminate();child.wait(timeout=3)
            await s.close()
    asyncio.run(case())
