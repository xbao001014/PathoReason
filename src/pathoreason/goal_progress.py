"""Current-turn source receipts supplement checkpoints in ordinary research goals.

Only host-registered, reverified receipts count. File recency, tool success and
model prose never create progress, completion or execution authority.
"""
import json

from .contracts import canonical_digest
from .persistence import Conflict, Missing


def source_progress(service, db, tid):
    turn = service.store.turn(tid)
    frozen = service.goals.frozen_config(db, tid)
    if frozen.get('execution_scope', 'standard') != 'standard':
        return []
    document = json.loads(turn['document'])
    expected = dict(turn_id=tid, conversation_id=turn['conversation_id'],
                    runtime_binding_id=document['runtime_binding_id'],
                    runtime_config_digest=document['config_digest'])
    result, seen = [], set()
    for table, kind in [('task_code_checks', 'check'), ('task_code_snapshots', 'snapshot')]:
        rows = db.execute(f'''SELECT r.document, t.document AS task FROM {table} r
            JOIN task_code_tasks t ON t.id=r.task_id
            WHERE t.project_id=? AND json_extract(r.document,'$.actor.turn_id')=?
            ORDER BY r.rowid DESC LIMIT 16''', (turn['project_id'], tid)).fetchall()
        for row in rows:
            receipt, task = json.loads(row['document']), json.loads(row['task'])
            actor = receipt.get('actor', {})
            if (actor.get('kind') != 'agent' or any(actor.get(k) != v for k, v in expected.items())
                    or receipt.get('task_id') != task['id']
                    or receipt.get('revision') != task['revision']
                    or receipt.get('code') != task['code']):
                continue
            if kind == 'check' and receipt.get('status') != 'passed':
                continue
            try:
                service.task_code.workspaces.current(task)
                if kind == 'snapshot':
                    service.task_code.workspaces.verify_snapshot(task, receipt['id'])
            except (ValueError, OSError, Conflict, Missing):
                continue
            # Match the graph's existing source fingerprint: a new receipt ID,
            # Git commit, summary or freeze of identical code is not new work.
            source = {name: item['sha256'] for name, item in receipt['code']['files'].items()
                      if name.endswith('.py') or name == 'requirements.lock'}
            if not source:
                continue
            digest = canonical_digest({'kind': 'checked_research_source', 'files': source})
            if digest in seen:
                continue
            seen.add(digest)
            result.append(dict(kind='task_source_check', id=receipt['id'], task_id=task['id'],
                               revision=task['revision'], sha256=digest,
                               scope='source_structure_only', receipt_kind=kind))
    return result


def progress(service, db, tid):
    from .innovation_loop_progress import progress as loop_progress

    evidence, waiting = loop_progress(service, db, tid)
    waiting = service.maintenance.for_turn(tid) or waiting
    # Graph delegations retain their stricter experiment/graph progress policy.
    loop = service.loops.for_turn(db, tid)
    if loop and loop['state'] == 'active' and loop.get('research_strategy', 'legacy') == 'graph':
        return evidence, waiting
    return [*evidence, *source_progress(service, db, tid)], waiting
