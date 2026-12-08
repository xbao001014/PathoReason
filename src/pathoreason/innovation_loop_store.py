"""Durable innovation-loop state; writes require a serialized caller transaction."""
import json
import time
from .contracts import canonical_digest
from .persistence import Conflict, Missing, encoded, uid
from .innovation_loop_budget import boot_identity, used_seconds, remaining_seconds, TERMINAL


def request_payload(body):
    raw=body.model_dump(mode='json')
    for key in ('provider_id','selection_revision'):
        if raw.get(key) is None:raw.pop(key,None)
    return raw

class LoopStore:
    def __init__(self, store):
        self.store = store
        with store.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS innovation_loops(
                    id TEXT PRIMARY KEY, project_id TEXT NOT NULL,
                    conversation_id TEXT NOT NULL, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS innovation_loop_events(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, loop_id TEXT NOT NULL, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS innovation_loop_requests(
                    conversation_id TEXT NOT NULL, request_key TEXT NOT NULL,
                    digest TEXT NOT NULL, document TEXT NOT NULL,
                    PRIMARY KEY(conversation_id, request_key));
                CREATE TABLE IF NOT EXISTS innovation_loop_experiments(
                    experiment_id TEXT PRIMARY KEY, loop_id TEXT NOT NULL,
                    round_id TEXT NOT NULL, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS innovation_loop_rounds(
                    id TEXT PRIMARY KEY, loop_id TEXT NOT NULL, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS innovation_loop_aliases(
                    conversation_id TEXT PRIMARY KEY, loop_id TEXT NOT NULL);
            ''')

    def get(self, db, loop_id):
        row = db.execute('SELECT document FROM innovation_loops WHERE id=?', (loop_id,)).fetchone()
        if not row:
            raise Missing('innovation_loop_not_found')
        return json.loads(row[0])

    def latest(self, db, conversation_id):
        row = db.execute('SELECT document FROM innovation_loops WHERE conversation_id=? ORDER BY rowid DESC LIMIT 1',
                         (conversation_id,)).fetchone()
        if row:return json.loads(row[0])
        row=db.execute('SELECT l.document FROM innovation_loops l JOIN innovation_loop_aliases a ON a.loop_id=l.id WHERE a.conversation_id=?',
                       (conversation_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def save(self, db, doc, kind, **details):
        doc['revision'] += 1
        db.execute('UPDATE innovation_loops SET document=? WHERE id=?', (encoded(doc), doc['id']))
        db.execute('INSERT INTO innovation_loop_events(loop_id,document) VALUES(?,?)',
                   (doc['id'], encoded({'kind': kind, 'at': time.time(), 'revision': doc['revision'], **details})))

    def prior(self, db, cid, key, payload):
        row = db.execute('SELECT digest,document FROM innovation_loop_requests WHERE conversation_id=? AND request_key=?',
                         (cid, key)).fetchone()
        if row:
            if row[0] != canonical_digest(payload):
                raise Conflict('innovation_loop_request_conflict')
            return json.loads(row[1])

    def remember(self, db, cid, key, payload, result):
        db.execute('INSERT INTO innovation_loop_requests VALUES(?,?,?,?)',
                   (cid, key, canonical_digest(payload), encoded(result)))

    def create(self, db, cid, pid, body, baseline, boundary,routing=None):
        payload = request_payload(body)
        old = self.prior(db, cid, 'start:' + body.request_key, payload)
        if old:
            return self.get(db, old['loop_id'])
        for row in db.execute('SELECT document FROM innovation_loops WHERE project_id=?', (pid,)):
            if json.loads(row[0])['state'] not in TERMINAL:
                raise Conflict('innovation_loop_project_already_active')
        doc = dict(id=uid('loop'), project_id=pid, conversation_id=cid, revision=0, state='active',
                   reason=None, goal_id=None, max_seconds=body.max_seconds, minimum_rounds=body.minimum_rounds, charged_seconds=0.,
                   active_since=time.time(), active_monotonic=time.monotonic(), clock_boot_id=boot_identity(),
                   baseline=baseline, boundary=boundary, metric=body.metric.model_dump(mode='json'),
                   suggestions=body.suggestions, direction_constraint=body.direction_constraint, best_result=None,
                   research_strategy=body.research_strategy,
                   request_template={k: payload[k] for k in ('model', 'reasoning_effort', 'output_limit_tokens')
                                     if payload[k] is not None})
        if routing:doc['request_template'].update(provider_id=routing.provider_id,selection_revision=routing.selection_revision)
        db.execute('INSERT INTO innovation_loops VALUES(?,?,?,?)', (doc['id'], pid, cid, encoded(doc)))
        self.save(db, doc, 'user_started', baseline=baseline, boundary_digest=canonical_digest(boundary))
        self.remember(db, cid, 'start:' + body.request_key, payload, {'loop_id': doc['id']})
        return doc

    def transition(self, db, doc, state, reason, *, clock=None):
        clock = clock or {}
        if doc['state'] in TERMINAL:
            raise Conflict('innovation_loop_already_terminal')
        if state == 'paused' or state in TERMINAL:
            doc['charged_seconds'] = used_seconds(doc, **clock)
            doc['active_since'] = None
            doc['active_monotonic'] = None
        elif doc['state'] == 'paused':
            doc.update(active_since=clock.get('wall', time.time()),
                       active_monotonic=clock.get('monotonic', time.monotonic()),
                       clock_boot_id=clock.get('boot', boot_identity()))
        doc.update(state=state, reason=reason)
        self.save(db, doc, 'state_changed', state=state, reason=reason)

    def require_active(self, db, loop_id):
        doc = self.get(db, loop_id)
        if doc['state'] != 'active':
            raise Conflict('innovation_loop_not_active')
        if remaining_seconds(doc) <= 0:
            raise Conflict('innovation_loop_time_exhausted')
        return doc
