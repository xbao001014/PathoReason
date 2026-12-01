"""Independent application-only reload worker with pinned code and bounded tests."""
import asyncio
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import time
import urllib.request

from .contracts import canonical_digest
from .persistence import Conflict
from .platform_maintenance import TERMINAL
from .runtime import OpenCode


def run_job(manager, rid, driver):
    """No model call, research execution, budget edit or unbounded retry here."""
    manager.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    lock=manager.directory/'worker.lock'
    if lock.is_symlink():raise ValueError('maintenance_symlink_rejected')
    with lock.open('a') as stream:
        try:fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return False
        job=manager.get(rid)
        if job['status'] in TERMINAL:return True
        try:
            if not manager.enabled:raise Conflict('platform_maintenance_not_enabled')
            if manager.target(job)=='cancelled':
                manager.update(rid,status='cancelled',error='maintenance_target_changed');return True
            driver.check_source(job)
            # A worker lost during stop/start is never allowed to blindly replay it.
            if job['status'] in ('reloading','verifying'):
                driver.verify(job)
                manager.update(rid,status='completed',verified_digest=job['candidate_digest'])
                return True
            manager.update(rid,status='validating')
            driver.test(job)
            driver.check_source(job)
            manager.update(rid,status='waiting_idle',tests_passed=True)
            while True:
                if time.time()>job['deadline']:raise TimeoutError('maintenance_idle_deadline')
                target=manager.target(job)
                if target=='cancelled':
                    manager.update(rid,status='cancelled',error='maintenance_target_changed');return True
                if target=='ready' and driver.idle(job):break
                driver.sleep()
            driver.check_source(job)
            if not driver.already_loaded(job):
                manager.update(rid,status='reloading')
                driver.reload(job)
            manager.update(rid,status='verifying')
            driver.verify(job)
            manager.update(rid,status='completed',verified_digest=job['candidate_digest'])
        except Exception as exc:
            manager.update(rid,status='failed',error=(type(exc).__name__+':'+str(exc))[:600])
        return True


class Deployment:
    def __init__(self, manager):
        self.manager=manager;self.s=manager.s;self.root=manager.root
        self.data=self.s.data;self.control=self.data/'runtime/control'

    def sleep(self):time.sleep(1)

    def check_source(self, job):
        if time.time()>job['deadline']:raise TimeoutError('maintenance_deadline')
        if canonical_digest(self.manager.registry())!=job['registry_digest']:
            raise Conflict('maintenance_registry_changed')
        if self.manager.manifest()!=job['candidate']:
            raise Conflict('maintenance_candidate_changed')

    def test(self, job):
        # Only the host's pinned component profiles can supply test arguments.
        registry=self.manager.registry()
        expected=sorted({p for c in job['components'] for p in registry['components'][c]['tests']})
        if job['tests']!=expected:raise Conflict('maintenance_test_profile_changed')
        archive=self.manager.directory/(job['id']+'.candidate.tar.gz')
        with tarfile.open(archive,'w:gz') as output:
            for name,digest in job['candidate'].items():
                path=self.root/name
                if hashlib.sha256(path.read_bytes()).hexdigest()!=digest:
                    raise Conflict('maintenance_candidate_changed')
                output.add(path,arcname=name,recursive=False)
        archive.chmod(0o600)
        limit=min(job['test_timeout'],max(1,job['deadline']-time.time()))
        with (self.manager.directory/(job['id']+'.pytest.log')).open('wb') as log:
            result=subprocess.run([sys.executable,'-m','pytest','-q',*expected],cwd=self.root,
                env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},stdin=subprocess.DEVNULL,
                stdout=log,stderr=subprocess.STDOUT,timeout=limit)
        if result.returncode:raise Conflict('maintenance_regression_failed')

    def busy(self, db, job):
        if db.execute("SELECT 1 FROM turns WHERE status IN ('queued','running','interrupt_requested','recovery_required') LIMIT 1").fetchone():return True
        if db.execute("SELECT 1 FROM context_operations WHERE status IN ('running','recovery_required') LIMIT 1").fetchone():return True
        if db.execute("SELECT 1 FROM training_experiments WHERE json_extract(document,'$.status') IN ('queued','running','waiting_resource','stopping') LIMIT 1").fetchone():return True
        if db.execute("SELECT 1 FROM training_attempts WHERE json_extract(document,'$.status') IN ('queued','running','waiting_resource','stopping') LIMIT 1").fetchone():return True
        return bool(db.execute("SELECT 1 FROM research_goals WHERE id!=? AND (json_extract(document,'$.state')='active' OR (json_extract(document,'$.state')='waiting' AND json_extract(document,'$.wait_for.kind')!='platform_maintenance')) LIMIT 1",(job['goal_id'],)).fetchone())

    def idle(self, job):
        with self.s.store.connect() as db:
            if self.busy(db,job):return False
            dirs=[r[0] for r in db.execute('SELECT DISTINCT directory FROM conversations WHERE native_session IS NOT NULL')]
        async def check():
            runtime=OpenCode(self.data,self.s.config['opencode_port'],self.s.config)
            for directory in dirs:
                statuses=await runtime.call('GET','/session/status',directory)
                if any(v.get('type')!='idle' for v in statuses.values()):return False
                if await runtime.call('GET','/permission',directory):return False
            return True
        return asyncio.run(check())

    def runtime(self):
        with urllib.request.urlopen('http://127.0.0.1:'+str(self.s.config['api_port'])+'/api/v2/platform-maintenance/runtime',timeout=3) as response:
            return json.load(response)

    def already_loaded(self, job):return self.runtime()['loaded_digest']==job['candidate_digest']

    def process(self, name):
        doc=json.loads((self.control/(name+'.json')).read_text())
        fields=Path('/proc/'+str(doc['pid'])+'/stat').read_text().split()
        if fields[2]=='Z' or fields[21]!=doc['identity']:raise Conflict('maintenance_process_identity_changed')
        return {k:doc[k] for k in ('pid','identity','port')}

    def service(self, operation):
        return subprocess.run([sys.executable,str(self.root/'scripts/service.py'),operation],cwd=self.root,
                              check=True,stdin=subprocess.DEVNULL,timeout=25,capture_output=True)

    def reload(self, job):
        native=self.process('opencode');app=self.process('app')
        cwd=Path('/proc/'+str(app['pid'])+'/cwd').resolve()
        if cwd!=self.root.resolve() or app['port']!=self.s.config['api_port']:
            raise Conflict('maintenance_application_identity_mismatch')
        marker=self.control/'delivery-maintenance'
        with marker.open('x') as stream:stream.write(job['id'])
        stopped=False
        try:
            with self.s.store.connect(True) as db:
                if self.manager.target(job)!='ready' or self.busy(db,job):raise Conflict('maintenance_activity_changed')
                self.check_source(job)
                backup=self.manager.directory/(job['id']+'.before.sqlite3')
                with sqlite3.connect('file:'+str(self.s.store.path)+'?mode=ro',uri=True) as source:
                    with sqlite3.connect(backup) as destination:source.backup(destination)
                backup.chmod(0o600)
                self.manager.update(job['id'],before_app=app,before_native=native)
                # The write lock fences turn creation until the app has stopped.
                self.service('stop-app');stopped=True
            self.service('start')
            for _ in range(50):
                try:
                    if self.already_loaded(job):break
                except (OSError,ValueError):pass
                time.sleep(.2)
            else:raise Conflict('maintenance_application_not_ready')
            if self.process('opencode')!=native:raise Conflict('maintenance_native_identity_changed')
            if self.process('app')['pid']==app['pid']:raise Conflict('maintenance_application_not_reloaded')
        finally:
            # If startup failed, leave the marker for explicit recovery rather
            # than letting the watchdog repeatedly start an unverified version.
            if marker.exists() and marker.read_text()==job['id']:
                try:healthy=self.already_loaded(job)
                except (OSError,ValueError):healthy=False
                if not stopped or healthy:marker.unlink()

    def verify(self, job):
        self.check_source(job)
        runtime=self.runtime()
        if runtime.get('loaded_digest')!=job['candidate_digest']:
            raise Conflict('maintenance_loaded_source_mismatch')
        saved=self.manager.get(job['id'])
        if saved.get('before_native') and self.process('opencode')!=saved['before_native']:
            raise Conflict('maintenance_native_identity_changed')
        if saved.get('before_app') and runtime.get('pid')==saved['before_app']['pid']:
            raise Conflict('maintenance_reload_outcome_unknown')
        if not saved.get('tests_passed'):
            raise Conflict('maintenance_test_receipt_missing')
        self.manager.update(job['id'],verification_pid=runtime['pid'])
