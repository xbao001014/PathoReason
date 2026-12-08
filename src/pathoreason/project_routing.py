"""Project selections and durable provider tickets; never grant research authority."""
import asyncio,json,time
from contextlib import asynccontextmanager
from .persistence import ACTIVE,Conflict,Missing,encoded,now
from .provider_config import PROVIDERS,key_for,state,scoped_settings
from .routing_contracts import RoutingSnapshot,ProviderOption,PoolView,DispatchView

CAPACITY=('reserved','running','permission_dispatching','recovery_required')

class ProjectRouting:
    def __init__(self,s):
        self.s=s;self.worker=None;self.pump_lock=asyncio.Lock()
        self.enabled=bool(s.runtime_name=='opencode' and s.config.get('provider_profiles_enabled') and s.config.get('project_routing_enabled'))
        if self.enabled:
            with s.store.connect(True) as db:
                db.executescript('''CREATE TABLE IF NOT EXISTS project_model_selections(project_id TEXT PRIMARY KEY,revision INTEGER NOT NULL,document TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS provider_pool_settings(provider_id TEXT PRIMARY KEY,revision INTEGER NOT NULL,limit_count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS provider_dispatches(ticket_id TEXT PRIMARY KEY,project_id TEXT NOT NULL,provider_id TEXT NOT NULL,state TEXT NOT NULL,ready_at REAL,document TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS provider_dispatch_queue ON provider_dispatches(provider_id,state,ready_at);''')
    def required(self):
        if not self.enabled:raise ValueError('project_routing_unavailable')
    def config(self,provider_id):return scoped_settings(self.s.config,provider_id)
    def _selection(self,db,pid):
        row=db.execute('SELECT revision,document FROM project_model_selections WHERE project_id=?',(pid,)).fetchone()
        if row:return row['revision'],json.loads(row['document'])
        profiles=state(self.s.config);provider=profiles['active'];model=profiles['profiles'][provider]['model']
        last=db.execute('SELECT document FROM turns WHERE project_id=? ORDER BY rowid DESC LIMIT 1',(pid,)).fetchone()
        if last:
            old=json.loads(last[0])['model']
            if old['provider'] in PROVIDERS:
                provider=old['provider'];model=old['model'] if old['model'] in PROVIDERS[provider]['models'] else profiles['profiles'][provider]['model']
        return 0,{'provider_id':provider,'model':model,'preferences':{}}
    def options(self):
        profiles=state(self.s.config)['profiles']
        return [ProviderOption(id=pid,title=spec['title'],model=profiles[pid]['model'],models=spec['models'],credential_present=bool(key_for(self.s.config,pid)),max_concurrent_turns=self.pool(pid).max_concurrent_turns,pool_revision=self.pool(pid).revision) for pid,spec in PROVIDERS.items()]
    def view(self,pid):
        self.required();self.s.store.project(pid)
        from .model_selection import ModelSelectionView
        from .output_settings import configured_options
        value=state(self.s.config)
        if value['revision']!=self.s.config.get('provider_revision'):raise Conflict('provider_switch_busy')
        with self.s.store.connect() as db:revision,raw=self._selection(db,pid)
        provider=raw['provider_id'];model=raw['model'];cfg=self.config(provider)
        reasoning=self.s.reasoning_options(provider);outputs=configured_options(cfg)
        effort=next((o for o in reasoning if o['model']==model),None);output=next((o for o in outputs if o.model==model),None)
        if not effort or not output:raise ValueError('model_not_configured')
        prefs=raw.get('preferences',{}).get(provider+':'+model) or value['profiles'][provider].get('model_preferences',{}).get(model,{})
        return ModelSelectionView(project_id=pid,revision=revision,provider_revision=value['revision'],provider_id=provider,model=model,
            reasoning_effort=prefs.get('reasoning_effort') if prefs.get('reasoning_effort') in effort['efforts'] else effort['default'],
            output_limit_tokens=prefs.get('output_limit_tokens') if prefs.get('output_limit_tokens') in output.choices else output.default,
            reasoning_options=reasoning,output_options=outputs,provider_profiles=self.options(),catalog=self.s.models(provider))
    async def update(self,pid,body):
        self.required();self.s.store.project(pid,writable=True)
        from .output_settings import configured_options,validate_output
        async with self.s.lock:
            provider=body.provider_id
            if provider not in PROVIDERS:raise ValueError('provider_not_configured')
            if not key_for(self.s.config,provider):raise ValueError('provider_key_missing')
            cfg=self.config(provider);reasoning=self.s.reasoning_options(provider);outputs=configured_options(cfg)
            effort=next((o for o in reasoning if o['model']==body.model),None);output=next((o for o in outputs if o.model==body.model),None)
            if not effort or not output:raise ValueError('model_not_configured')
            with self.s.store.connect(True) as db:
                revision,raw=self._selection(db,pid)
                if revision!=body.expected_revision or body.provider_revision!=state(self.s.config)['revision']:raise Conflict('provider_settings_stale')
                preferences=raw.setdefault('preferences',{}).setdefault(provider+':'+body.model,{})
                selected_effort=body.reasoning_effort or preferences.get('reasoning_effort',effort['default'])
                selected_output=body.output_limit_tokens or preferences.get('output_limit_tokens',output.default)
                if selected_effort not in effort['efforts']:raise ValueError('reasoning_effort_not_supported')
                validate_output(body.model,selected_output,cfg)
                preferences.update(reasoning_effort=selected_effort,output_limit_tokens=selected_output)
                raw.update(provider_id=provider,model=body.model)
                db.execute('INSERT OR REPLACE INTO project_model_selections VALUES(?,?,?)',(pid,revision+1,encoded(raw)))
        return self.view(pid)
    def snapshot(self,pid,request):
        selected=self.view(pid)
        if request.get('provider_id') is not None and request['provider_id']!=selected.provider_id:raise Conflict('project_model_selection_changed')
        if request.get('selection_revision') is not None and request['selection_revision']!=selected.revision:raise Conflict('project_model_selection_changed')
        return RoutingSnapshot(project_id=pid,selection_revision=selected.revision,provider_id=selected.provider_id,provider_revision=selected.provider_revision,model=request['model'],endpoint=self.config(selected.provider_id)['provider']['endpoint'])
    def _alive_sql(self):
        return "(t.status IN ('queued','running','interrupt_requested','recovery_required') OR c.status IN ('running','recovery_required'))"
    def _tickets(self,db,provider=None):
        return db.execute("SELECT p.* FROM provider_dispatches p LEFT JOIN turns t ON t.id=p.ticket_id LEFT JOIN context_operations c ON c.id=p.ticket_id WHERE "+self._alive_sql()+(" AND p.provider_id=?" if provider else "")+" ORDER BY p.ready_at,p.rowid",(provider,) if provider else ()).fetchall()
    def pool(self,provider_id,db=None):
        if provider_id not in PROVIDERS:raise ValueError('provider_not_configured')
        if not self.enabled:return PoolView(provider_id=provider_id)
        if db is None:
            with self.s.store.connect() as conn:return self.pool(provider_id,conn)
        row=db.execute('SELECT revision,limit_count FROM provider_pool_settings WHERE provider_id=?',(provider_id,)).fetchone()
        tickets=self._tickets(db,provider_id)
        return PoolView(provider_id=provider_id,revision=row[0] if row else 0,max_concurrent_turns=row[1] if row else 1,in_use=sum(r['state'] in CAPACITY for r in tickets))
    def update_pool(self,provider_id,body):
        self.required()
        with self.s.store.connect(True) as db:
            current=self.pool(provider_id,db)
            if current.revision!=body.expected_revision:raise Conflict('provider_pool_changed')
            db.execute('INSERT OR REPLACE INTO provider_pool_settings VALUES(?,?,?)',(provider_id,current.revision+1,body.max_concurrent_turns))
        return self.pool(provider_id)
    def bind(self,db,turn,snapshot):
        if not self.enabled:return
        document={'kind':'turn','routing':snapshot.model_dump(),'created_at':now()}
        db.execute('INSERT INTO provider_dispatches VALUES(?,?,?,?,?,?)',(turn.id,turn.project_id,snapshot.provider_id,'queued',time.time(),encoded(document)))
        self._wait(db,turn.id,True)
    def _wait(self,db,tid,opening):
        row=db.execute('SELECT document FROM turn_timing WHERE turn_id=?',(tid,)).fetchone()
        if not row:return
        doc=json.loads(row[0]);waits=doc.setdefault('host_waits',{})
        if opening:
            if not any(v[1] is None for v in waits.values()):waits[str(len(waits))]=[time.time(),None]
        else:
            for value in waits.values():
                if value[1] is None:value[1]=time.time()
        db.execute('UPDATE turn_timing SET document=? WHERE turn_id=?',(encoded(doc),tid))
    def restore(self,tid):
        if not self.enabled:return
        row=self.s.store.turn(tid);turn=json.loads(row['document'])
        with self.s.store.connect(True) as db:
            if db.execute('SELECT 1 FROM provider_dispatches WHERE ticket_id=?',(tid,)).fetchone():return
            frozen=json.loads(db.execute('SELECT document FROM runtime_configs WHERE digest=?',(turn['config_digest'],)).fetchone()[0])
            provider=(frozen.get('routing') or {}).get('provider_id') or turn['model']['provider']
            doc={'kind':'turn','routing':frozen.get('routing'),'created_at':row['created_at'],'legacy_provider':provider}
            pending=row['dispatch_state']=='pending'
            db.execute('INSERT INTO provider_dispatches VALUES(?,?,?,?,?,?)',(tid,row['project_id'],provider,'queued' if pending else 'recovery_required',time.time(),encoded(doc)))
            if pending:self._wait(db,tid,True)
    def register_context(self,op,pid,provider):
        if not self.enabled:return
        with self.s.store.connect(True) as db:
            db.execute('INSERT OR IGNORE INTO provider_dispatches VALUES(?,?,?,?,?,?)',(op['id'],pid,provider,'queued',time.time(),encoded({'kind':'context','created_at':now()})))
    def claim(self,tid):
        if not self.enabled:return True
        with self.s.store.connect(True) as db:
            row=db.execute('SELECT * FROM provider_dispatches WHERE ticket_id=?',(tid,)).fetchone()
            if not row:return False
            if not any(r['ticket_id']==tid for r in self._tickets(db)):return False
            if row['state'] in CAPACITY:return True
            tickets=self._tickets(db,row['provider_id']);ready=[r for r in tickets if r['state']=='queued' or (r['state']=='permission_wait' and r['ready_at'] is not None)]
            if not ready or ready[0]['ticket_id']!=tid:return False
            if row['provider_id'] not in PROVIDERS:raise Conflict('legacy_provider_requires_reconciliation')
            if self.pool(row['provider_id'],db).in_use>=self.pool(row['provider_id'],db).max_concurrent_turns:return False
            db.execute("UPDATE provider_dispatches SET state='reserved',ready_at=NULL WHERE ticket_id=?",(tid,));self._wait(db,tid,False)
            return True
    def running(self,tid):
        if self.enabled:
            with self.s.store.connect(True) as db:db.execute("UPDATE provider_dispatches SET state='running' WHERE ticket_id=?",(tid,))
    def recovery(self,tid):
        if self.enabled:
            with self.s.store.connect(True) as db:
                db.execute("UPDATE provider_dispatches SET state='recovery_required',ready_at=NULL WHERE ticket_id=? AND state<>'finished'",(tid,));self._wait(db,tid,False)
    def finish(self,tid):
        if self.enabled:
            with self.s.store.connect(True) as db:
                db.execute("UPDATE provider_dispatches SET state='finished',ready_at=NULL WHERE ticket_id=?",(tid,));self._wait(db,tid,False)
                for r in db.execute('SELECT request_id,document FROM formal_permissions WHERE turn_id=?',(tid,)).fetchall():
                    doc=json.loads(r['document'])
                    if doc.get('state')=='waiting_dispatch':doc.update(state='cancelled',reason='source_turn_ended');db.execute('UPDATE formal_permissions SET document=? WHERE request_id=?',(encoded(doc),r['request_id']))
    def permissions_observed(self,tid,requests):
        if not self.enabled:return
        with self.s.store.connect(True) as db:
            row=db.execute('SELECT state FROM provider_dispatches WHERE ticket_id=?',(tid,)).fetchone()
            if not row:return
            decisions=[json.loads(r[0]) for r in db.execute('SELECT document FROM formal_permissions WHERE turn_id=?',(tid,))]
            if any(d.get('state')=='dispatching' for d in decisions):return
            if requests and row[0] in ('reserved','running','recovery_required'):
                db.execute("UPDATE provider_dispatches SET state='permission_wait',ready_at=NULL WHERE ticket_id=?",(tid,));self._wait(db,tid,True)
            elif not requests and row[0]=='permission_wait':
                # An external/unknown resolution is observed, never replayed.
                db.execute("UPDATE provider_dispatches SET state='recovery_required',ready_at=NULL WHERE ticket_id=?",(tid,));self._wait(db,tid,False)
    def permission_state(self,rid):
        if not self.enabled:return None
        with self.s.store.connect() as db:row=db.execute('SELECT document FROM formal_permissions WHERE request_id=?',(rid,)).fetchone()
        return json.loads(row[0]).get('state') if row else None
    async def reply(self,cid,rid,reply):
        conv=self.s.formal.mode(cid);active=[r for r in self.s.store.active() if r['conversation_id']==cid]
        if len(active)!=1 or active[0]['status']=='interrupt_requested':raise Conflict('no_unique_active_turn')
        with self.s.store.connect() as db:prior=db.execute('SELECT document FROM formal_permissions WHERE request_id=?',(rid,)).fetchone()
        if prior:
            doc=json.loads(prior[0])
            if doc.get('reply')==reply and doc.get('state')=='waiting_dispatch':return {'status':'queued'}
            raise Conflict('permission_outcome_requires_native_reconciliation')
        requests=await self.s.formal.pending(cid);request=next((r for r in requests if r.id==rid),None)
        if not request:raise Missing('permission_not_found')
        if reply=='always' and not request.always:raise Conflict('permission_session_patterns_unavailable')
        tid=active[0]['id'];self.permissions_observed(tid,[rid])
        record={'request':request.model_dump(),'reply':reply,'at':now(),'state':'waiting_dispatch','native_session':conv['native_session']}
        with self.s.store.connect(True) as db:
            db.execute('INSERT INTO formal_permissions VALUES(?,?,?,?)',(rid,cid,tid,encoded(record)))
            db.execute('UPDATE provider_dispatches SET ready_at=? WHERE ticket_id=?',(time.time(),tid))
        self.start()
        if self.claim(tid):await self._deliver(rid,cid,tid,record);return {'status':'acknowledged'}
        return {'status':'queued'}
    async def _deliver(self,rid,cid,tid,record):
        conv=self.s.store.conversation(cid);turn=self.s.store.turn(tid)
        if turn['status'] not in ('queued','running','recovery_required') or conv['native_session']!=record['native_session']:raise Conflict('permission_source_changed')
        record['state']='dispatching'
        with self.s.store.connect(True) as db:
            db.execute('UPDATE formal_permissions SET document=? WHERE request_id=?',(encoded(record),rid));db.execute("UPDATE provider_dispatches SET state='permission_dispatching' WHERE ticket_id=?",(tid,))
        await self.s.runtime.call('POST','/permission/'+rid+'/reply',conv['directory'],{'reply':record['reply']})
        record['state']='acknowledged'
        with self.s.store.connect(True) as db:
            db.execute('UPDATE formal_permissions SET document=? WHERE request_id=?',(encoded(record),rid));db.execute("UPDATE provider_dispatches SET state='running' WHERE ticket_id=?",(tid,))
    async def pump(self):
        if not self.enabled:return
        async with self.pump_lock:
            with self.s.store.connect() as db:rows=db.execute("SELECT request_id,conversation_id,turn_id,document FROM formal_permissions WHERE json_extract(document,'$.state')='waiting_dispatch' ORDER BY rowid").fetchall()
            for row in rows:
                tid=row['turn_id'];doc=json.loads(row['document'])
                try:turn=self.s.store.turn(tid)
                except Missing:continue
                if turn['status'] not in ACTIVE:self.finish(tid);continue
                if turn['status']=='interrupt_requested':
                    doc.update(state='cancelled',reason='source_turn_stopping')
                    with self.s.store.connect(True) as db:db.execute('UPDATE formal_permissions SET document=? WHERE request_id=?',(encoded(doc),row['request_id']))
                    continue
                requests=await self.s.formal.pending(row['conversation_id'])
                if not any(p.id==row['request_id'] for p in requests):
                    doc.update(state='resolved_elsewhere')
                    with self.s.store.connect(True) as db:db.execute('UPDATE formal_permissions SET document=? WHERE request_id=?',(encoded(doc),row['request_id']))
                    continue
                if self.claim(tid):await self._deliver(row['request_id'],row['conversation_id'],tid,doc)
    def dispatch_view(self,cid):
        conv=self.s.store.conversation(cid);pid=conv['project_id'];result=DispatchView(enabled=self.enabled,project_id=pid,conversation_id=cid)
        if not self.enabled:return result
        with self.s.store.connect() as db:
            tickets=self._tickets(db);own=next((r for r in tickets if r['project_id']==pid and (r['ticket_id'] in {t['id'] for t in self.s.store.active(pid)} or json.loads(r['document']).get('kind')=='context')),None)
            if own:
                provider=own['provider_id'];pool=self.pool(provider,db) if provider in PROVIDERS else None
                ready=[r for r in tickets if r['provider_id']==provider and (r['state']=='queued' or r['state']=='permission_wait' and r['ready_at'] is not None)]
                result.provider_id=provider;result.provider_title=PROVIDERS.get(provider,{}).get('title',provider);result.active=pool.in_use if pool else 1;result.limit=pool.max_concurrent_turns if pool else 1
                result.state='queued' if own['state']=='queued' or own['state']=='permission_wait' and own['ready_at'] is not None else 'permission_wait' if own['state']=='permission_wait' else 'recovery_required' if own['state']=='recovery_required' else 'running'
                if result.state=='queued':result.position=next((i+1 for i,r in enumerate(ready) if r['ticket_id']==own['ticket_id']),None)
                for r in tickets:
                    if r['project_id']==pid or r['provider_id']!=provider or r['state'] not in CAPACITY:continue
                    project=self.s.store.project(r['project_id']);result.blockers.append({'project_id':r['project_id'],'title':project['title'],'state':r['state']})
        return result
    def start(self):
        if self.enabled and not self.s.stopping and (self.worker is None or self.worker.done()):self.worker=asyncio.create_task(self._loop())
    async def _loop(self):
        while not self.s.stopping:
            try:await self.pump()
            except asyncio.CancelledError:raise
            except Exception:
                import logging
                logging.exception('Provider permission queue reconciliation failed')
            await asyncio.sleep(.5)
    async def close(self):
        if self.worker:self.worker.cancel();await asyncio.gather(self.worker,return_exceptions=True)
