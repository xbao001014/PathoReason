"""Durable, component-scoped application maintenance; never training authority."""
import fcntl
import fnmatch
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from pydantic import BaseModel, ConfigDict, Field
from .contracts import Identifier, canonical_digest
from .persistence import Conflict, Missing, now
from .settings import ROOT

TERMINAL = {'completed', 'failed', 'cancelled'}
BOUND = ('schema','id','project_id','conversation_id','goal_id','source_turn_id','intent',
         'components','tests','candidate','candidate_digest','registry_digest','test_timeout','deadline','created_at')


class MaintenanceRecovery(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    expected_revision: int = Field(ge=1)
    request_key: Identifier
    components: list[str] = Field(min_length=1, max_length=3)
    reason: str = Field(min_length=1, max_length=600)


class MaintenanceTool(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    turn_id: Identifier
    grant: str = Field(min_length=1, max_length=128)
    operation: str = Field(pattern=r'^(request|inspect)$')
    request_key: Identifier | None = None
    components: list[str] = Field(default_factory=list, max_length=3)
    reason: str = Field(default='', max_length=600)
    maintenance_id: str | None = Field(default=None, pattern=r'^maint_[0-9a-f]{32}$')


def read_json(path):
    if path.is_symlink() or any(p.is_symlink() for p in path.parents):
        raise ValueError('maintenance_symlink_rejected')
    if path.stat().st_size > 1024 * 1024:
        raise ValueError('maintenance_receipt_too_large')
    return json.loads(path.read_text())


def atomic_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink() or any(p.is_symlink() for p in path.parents):
        raise ValueError('maintenance_symlink_rejected')
    temporary=path.with_name(path.name+'.'+str(os.getpid())+'.tmp')
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'w') as stream:
            json.dump(value,stream,ensure_ascii=False);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


class PlatformMaintenance:
    def __init__(self, service, root=ROOT):
        self.s=service;self.root=Path(root)
        self.directory=service.data/'runtime/platform-maintenance'
        self.enabled=bool(service.config.get('platform_maintenance_enabled',False))
        self.registry_path=self.root/'config/platform-maintenance.json'
        self.loaded_manifest=self.manifest() if self.enabled else {}
        self.loaded_digest=canonical_digest(self.loaded_manifest)

    def registry(self):
        result=read_json(self.registry_path)
        if result.get('schema')!='pathoreason.platform-maintenance/1':
            raise ValueError('maintenance_registry_invalid')
        return result

    def manifest(self):
        paths=set()
        for directory in ['src/pathoreason','tests']:
            paths.update(p.relative_to(self.root).as_posix() for p in (self.root/directory).rglob('*.py'))
        for name in ['scripts/service.py','scripts/platform_maintenance_worker.py','config/platform-maintenance.json','config/innovation-baseline-metrics.json']:
            if (self.root/name).exists():paths.add(name)
        result={};total=0
        for name in sorted(paths):
            path=self.root/name
            if path.is_symlink() or any(p.is_symlink() for p in path.parents):
                raise ValueError('maintenance_source_symlink')
            blob=path.read_bytes();total+=len(blob)
            if len(blob)>4*1024*1024 or total>32*1024*1024:
                raise ValueError('maintenance_source_limit')
            result[name]=hashlib.sha256(blob).hexdigest()
        return result

    def runtime(self):
        return dict(enabled=self.enabled, pid=os.getpid(), loaded_digest=self.loaded_digest,
                    components=sorted(self.registry()['components']) if self.enabled else [])

    def path(self, rid):
        if not re.fullmatch(r'maint_[0-9a-f]{32}',rid):raise ValueError('maintenance_id_invalid')
        return self.directory/(rid+'.json')

    def sign(self, value):
        token=self.s.data/'runtime/control/guidance-token'
        if token.is_symlink() or token.stat().st_mode&0o077:raise ValueError('maintenance_token_unavailable')
        return hmac.new(token.read_bytes().strip(),canonical_digest(value).encode(),hashlib.sha256).hexdigest()

    def completion_signature(self, job):
        return self.sign(dict(binding=job['signature'],verified_digest=job.get('verified_digest'),
            verification_pid=job.get('verification_pid'),tests_passed=job.get('tests_passed'),purpose='maintenance_completed'))

    def get(self, rid, pid=None):
        try:job=read_json(self.path(rid))
        except FileNotFoundError:raise Missing('platform_maintenance_not_found') from None
        if not isinstance(job,dict) or any(k not in job for k in BOUND) or not isinstance(job.get('signature'),str):
            raise Conflict('maintenance_request_changed')
        if job.get('status') not in {'queued','validating','waiting_idle','reloading','verifying',*TERMINAL}:
            raise Conflict('maintenance_status_invalid')
        if job['id']!=rid or (pid and job['project_id']!=pid):raise Missing('platform_maintenance_not_found')
        if not hmac.compare_digest(job.get('signature',''),self.sign({k:job[k] for k in BOUND})):
            raise Conflict('maintenance_request_changed')
        return job

    def update(self, rid, **changes):
        if any(k in BOUND or k=='signature' for k in changes):raise ValueError('maintenance_binding_is_immutable')
        self.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        lock=self.directory/(rid+'.lock')
        if lock.is_symlink():raise ValueError('maintenance_symlink_rejected')
        with lock.open('a') as stream:
            fcntl.flock(stream,fcntl.LOCK_EX)
            job=self.get(rid)
            if job['status'] in TERMINAL:return job
            job.update(changes,updated_at=now())
            if job['status']=='completed':job['completion_signature']=self.completion_signature(job)
            job['events']=[*job['events'],dict(at=now(),status=job['status'],reason=job.get('reason',''))][-32:]
            atomic_json(self.path(rid),job)
            return job

    def view(self, job):
        return {k:job.get(k) for k in ('id','status','reason','components','candidate_digest','deadline','verified_digest','updated_at')}

    def create(self, goal, key, components, reason, *, recovery=False):
        if not self.enabled:raise Conflict('platform_maintenance_not_enabled')
        if not key or not reason or not components:raise ValueError('maintenance_request_fields_required')
        registry=self.registry();components=sorted(set(components))
        if any(c not in registry['components'] for c in components):raise ValueError('maintenance_component_unknown')
        rid='maint_'+canonical_digest([goal['project_id'],goal['conversation_id'],key])[:32]
        intent=dict(goal_id=goal['id'],source_turn_id=goal['last_turn_id'],components=components,reason=reason,recovery=recovery)
        if self.path(rid).exists():
            existing=self.get(rid,goal['project_id'])
            if existing['intent']!=intent:raise Conflict('maintenance_idempotency_conflict')
            return existing
        candidate=self.manifest()
        changed=[p for p in set(candidate)|set(self.loaded_manifest) if candidate.get(p)!=self.loaded_manifest.get(p)]
        allowed=[p for c in components for p in registry['components'][c]['paths']]
        if any(not any(fnmatch.fnmatchcase(p,pattern) for pattern in allowed) for p in changed):
            raise Conflict('maintenance_unreviewed_source_changes')
        if not changed and not recovery:raise Conflict('maintenance_no_unloaded_changes')
        tests=sorted({p for c in components for p in registry['components'][c]['tests']})
        if any(not re.fullmatch(r'tests/test_[a-zA-Z0-9_]+\.py',p) or not (self.root/p).is_file() for p in tests):
            raise ValueError('maintenance_test_profile_invalid')
        job=dict(schema='pathoreason.platform-maintenance/1',id=rid,project_id=goal['project_id'],
                 conversation_id=goal['conversation_id'],goal_id=goal['id'],source_turn_id=goal['last_turn_id'],
                 intent=intent,components=components,tests=tests,candidate=candidate,
                 candidate_digest=canonical_digest(candidate),registry_digest=canonical_digest(registry),
                 test_timeout=min(300,max(1,registry.get('test_timeout_seconds',240))),
                 deadline=time.time()+min(900,max(30,registry.get('deadline_seconds',600))),
                 status='queued',reason=reason,created_at=now(),updated_at=now(),events=[])
        job['signature']=self.sign({k:job[k] for k in BOUND})
        atomic_json(self.path(rid),job)
        if not recovery:atomic_json(self.directory/('turn-'+goal['last_turn_id']+'.json'),dict(id=rid))
        return job

    def spawn(self, rid):
        if not self.enabled:return
        self.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        with (self.directory/(rid+'.worker.log')).open('ab') as log:
            subprocess.Popen([sys.executable,str(self.root/'scripts/platform_maintenance_worker.py'),rid],
                cwd=self.root,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,
                env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})

    def call(self, body):
        row=self.s.store.turn(body.turn_id)
        self.s.store.conversation(row['conversation_id'],writable=True)
        if row['status']!='running' or not hmac.compare_digest(body.grant,self.s.guidance.grant(body.turn_id)):
            raise Conflict('maintenance_turn_or_grant_invalid')
        if body.operation=='inspect':
            if not body.maintenance_id:raise ValueError('maintenance_id_required')
            return self.view(self.get(body.maintenance_id,row['project_id']))
        with self.s.store.connect() as db:
            frozen=self.s.goals.frozen_config(db,body.turn_id)
            goal=self.s.goals._latest(db,row['conversation_id'])
        if (frozen.get('execution_scope','standard')!='standard' or not self.s.formal.record(row['project_id'])
                or not goal or goal['state']!='active' or goal['last_turn_id']!=body.turn_id):
            raise Conflict('maintenance_outside_active_goal')
        job=self.create(goal,body.request_key,body.components,body.reason)
        self.spawn(job['id'])
        return {**self.view(job),'wait_for':dict(kind='platform_maintenance',run_id=job['id']),
                'next':'Save a waiting checkpoint with this registered wait_for and finish. The independent maintenance worker verifies, reloads and resumes the same goal without training approval.'}

    def recover_goal(self, cid, body):
        self.s.store.conversation(cid,writable=True)
        with self.s.store.connect(True) as db:
            goal=self.s.goals._latest(db,cid)
            if not goal:raise Missing('goal_not_found')
            if goal['state']=='waiting' and (goal.get('wait_for') or {}).get('kind')=='platform_maintenance':
                job=self.get(goal['wait_for']['run_id'],goal['project_id'])
                if job['id']=='maint_'+canonical_digest([goal['project_id'],cid,body.request_key])[:32]:
                    return self.view(self.create(goal,body.request_key,body.components,body.reason,recovery=True))
            if (goal['revision']!=body.expected_revision or goal['state']!='blocked'
                    or (goal.get('blocker') or {}).get('kind')!='platform'):
                raise Conflict('maintenance_platform_blocker_required')
            frozen=self.s.goals.frozen_config(db,goal['last_turn_id'])
            if frozen.get('execution_scope','standard')!='standard' or not self.s.formal.record(goal['project_id']):
                raise Conflict('maintenance_outside_active_goal')
            if self.s.store.turn(goal['last_turn_id'])['status']!='completed':
                raise Conflict('maintenance_source_turn_unresolved')
            job=self.create(goal,body.request_key,body.components,body.reason,recovery=True)
            goal.update(state='waiting',reason='goal_platform_maintenance',
                        wait_for=dict(kind='platform_maintenance',run_id=job['id']),wait_started_at=now())
            self.s.goals._save(db,goal,'platform_maintenance_requested')
        self.spawn(job['id'])
        return self.view(job)

    def for_turn(self, tid):
        path=self.directory/('turn-'+tid+'.json')
        if not self.enabled or not path.exists():return None
        rid=read_json(path)['id'];job=self.get(rid)
        row=self.s.store.turn(tid)
        if (job['source_turn_id']!=tid or job['project_id']!=row['project_id']
                or job['conversation_id']!=row['conversation_id']):return None
        return dict(kind='platform_maintenance',run_id=rid) if job['status'] not in TERMINAL else None

    def validate_wait(self, row, rid):
        job=self.get(rid,row['project_id'])
        with self.s.store.connect() as db:goal=self.s.goals._latest(db,row['conversation_id'])
        if (job['conversation_id']!=row['conversation_id'] or not goal or job['goal_id']!=goal['id']
                or job['source_turn_id']!=row['id']):raise Conflict('maintenance_wait_scope_mismatch')

    def target(self, job):
        with self.s.store.connect() as db:
            row=db.execute('SELECT document FROM research_goals WHERE id=?',(job['goal_id'],)).fetchone()
            turn=db.execute('SELECT status FROM turns WHERE id=?',(job['source_turn_id'],)).fetchone()
        if not row or not turn:return 'cancelled'
        goal=json.loads(row[0]);wait=goal.get('wait_for') or {}
        if goal['project_id']!=job['project_id'] or goal['conversation_id']!=job['conversation_id'] or goal['last_turn_id']!=job['source_turn_id']:
            return 'cancelled'
        if goal['state']=='active' and turn[0] in ('queued','running'):return 'pending'
        if goal['state']=='waiting' and wait==dict(kind='platform_maintenance',run_id=job['id']) and turn[0]=='completed':return 'ready'
        return 'cancelled'

    def settle(self, goal):
        rid=goal['wait_for']['run_id'];job=self.get(rid,goal['project_id'])
        if job['status'] not in TERMINAL:return
        with self.s.store.connect(True) as db:
            current=self.s.goals._latest(db,goal['conversation_id'])
            if (not current or current['id']!=goal['id'] or current['revision']!=goal['revision']
                    or self.target(job)!='ready'):return
            verified=(job['status']=='completed' and job.get('tests_passed') is True
                      and job.get('verification_pid')==os.getpid()
                      and isinstance(job.get('completion_signature'),str)
                      and hmac.compare_digest(job['completion_signature'],self.completion_signature(job))
                      and job.get('verified_digest')==job['candidate_digest']
                      and self.loaded_digest==job['candidate_digest']
                      and canonical_digest(self.manifest())==job['candidate_digest'])
            current.pop('wait_for',None);current.pop('wait_started_at',None)
            if verified:
                current.update(state='active',reason='goal_platform_maintenance_completed',blocker=None,
                    stagnant_turns=0,next_action='平台维护已通过验证；核对原任务回执，推进原目标中下一项已就绪工作。',
                    maintenance_receipt={'id':rid,'source_digest':job['verified_digest']})
            else:
                current.update(state='blocked',reason='goal_platform_maintenance_failed',
                    summary='平台维护未通过验证，原研究与预算已保留。',
                    blocker=dict(kind='platform',capability='platform_maintenance',required_action=str(job.get('error','核对平台维护回执与当前加载版本。'))[:600]))
            self.s.goals._save(db,current,current['reason'])

    def recover(self):
        if not self.enabled or not self.directory.exists():return
        for path in sorted(self.directory.glob('maint_*.json'))[:128]:
            try:job=self.get(path.stem)
            except (Missing,Conflict,ValueError,OSError):continue
            if job['status'] not in TERMINAL:self.spawn(job['id'])

    def prompt(self):
        if not self.enabled:return ''
        return ('\nPlatform maintenance is available for these host-registered components: '+
                json.dumps(sorted(self.registry()['components']))+
                '. When an authorized platform-source repair requires API reload, request the native maintenance tool '
                '(or scripts/platform_maintenance.py), then checkpoint waiting with its actual registered wait_for. '
                'The separate worker runs fixed regression profiles, waits for idle, verifies loaded source and resumes '
                'the same goal. Do not restart this API from its own research turn or ask the user to relay a routine '
                'reload instruction. A source patch or passing local test is not a completed deployment. '
                'Unknown components, missing repair authority, failed checks and exhausted budgets remain blockers. '
                'This never approves GPU pilots, formal training, sealed-test access or manuscript content.\n')
