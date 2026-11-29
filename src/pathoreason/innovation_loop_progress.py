"""Host receipts supplement progress detection, never scientific completion authority."""
import json

from .contracts import canonical_digest
from .persistence import Conflict


def progress(service, db, tid):
    from .innovation_loops import read_metrics, RUNNING

    loop = service.loops.for_turn(db, tid)
    if not loop or loop['state'] != 'active':
        return [], None
    evidence, waiting = [], None
    if loop.get('research_strategy','legacy')=='graph':
        for row in db.execute('''SELECT c.document FROM task_code_checks c JOIN task_code_tasks t ON t.id=c.task_id
                WHERE t.project_id=? AND json_extract(c.document,'$.actor.turn_id')=?
                AND json_extract(c.document,'$.status')='passed'
                AND json_extract(c.document,'$.revision')=t.revision''',(loop['project_id'],tid)):
            check=json.loads(row[0]);files=check['code']['files']
            source={name:value['sha256'] for name,value in files.items() if name.endswith('.py') or name=='requirements.lock'}
            if source:evidence.append({'kind':'task_source_check','id':check['id'],
                'sha256':canonical_digest({'kind':'checked_research_source','files':source}),'scope':'source_structure_only'})
    for row in db.execute('''SELECT e.experiment_id,r.document FROM innovation_loop_experiments e
            JOIN innovation_loop_rounds r ON r.id=e.round_id AND r.loop_id=e.loop_id WHERE e.loop_id=?''', (loop['id'],)):
        item = json.loads(row[1])
        experiment = service.training.account.get(db, row[0], loop['project_id'])
        attempts = service.training.account.attempts(db, experiment['id'])
        if experiment['status'] in RUNNING and experiment.get('run_id'):
            waiting = {'kind': 'training_run', 'run_id': experiment['run_id']}
        valid = []
        for attempt in attempts:
            if (attempt['status'] not in ('completed', 'failed', 'budget_exhausted', 'stopped')
                    or attempt.get('charged_seconds') is None
                    or attempt.get('scope_digest') != experiment['scope_digest']
                    or attempt.get('plan_digest') != experiment['plan_digest']):
                continue
            if attempt['status'] == 'completed' and experiment['plan'].get('purpose','formal')=='formal':
                # Verify the small declared metric, not arbitrary multi-GB checkpoints.
                try:
                    score = read_metrics(service.training, experiment, [attempt['unit_id']], loop['metric'],
                                         attempts=[attempt])
                except (ValueError, OSError, Conflict, KeyError):
                    continue
                files = score['receipts']
            else:
                files = attempt.get('files', {})  # Pilot receipts and terminal failures are bounded host progress.
            receipt = {k: attempt[k] for k in ('id', 'run_id', 'unit_id', 'status', 'scope_digest', 'plan_digest')}
            receipt['files'] = files
            valid.append(attempt['id'])
            evidence.append({'kind': 'training_attempt', 'id': attempt['id'],
                             'sha256': canonical_digest(receipt), 'experiment_id': experiment['id']})
        if (item['experiment_id']==experiment['id'] and item['state'] == 'reviewed' and item.get('plan_digest') == experiment['plan_digest']
                and item.get('experiment_status') == experiment['status']):
            expected = (item.get('result') or {}).get('receipts', [])
            if expected and not all(r['attempt_id'] in valid for r in expected):
                continue
            if not valid:
                continue
            # Rewording the same review must not mint progress.
            receipt = {'id': item['id'], 'plan_digest': item['plan_digest'],
                       'experiment_status': item['experiment_status'], 'attempts': sorted(valid)}
            evidence.append({'kind': 'innovation_review', 'id': item['id'],
                             'sha256': canonical_digest(receipt), 'experiment_id': experiment['id']})
    return evidence, waiting
