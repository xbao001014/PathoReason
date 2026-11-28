"""Resolve derived inputs from completed, host-recorded outputs in one delegation."""
import json

from .contracts import canonical_digest
from .persistence import Conflict
from .training_files import canonical, file_digest, relative


def science_digest(plan):
    return canonical_digest({k: v for k, v in plan.items()
                             if k not in {'snapshot_id', 'environment_id', 'execution_profiles', 'proposed_budget'}})


def derived_inputs(db, delegation, inputs):
    """Copies inherit content authority, never directory or patient-split authority."""
    if not inputs:
        return []
    candidates = {}
    rows = db.execute('''SELECT e.document, l.document FROM training_experiments e
        JOIN innovation_loop_experiments l ON l.experiment_id=e.id
        WHERE l.loop_id=? AND e.project_id=? ORDER BY e.rowid''',
        (delegation['id'], delegation['project_id'])).fetchall()
    for row in rows:
        experiment, membership = json.loads(row[0]), json.loads(row[1])
        plan = experiment['plan']
        if (experiment['project_id'] != delegation['project_id']
                or experiment['status'] != 'completed' or not experiment['authorized']
                or plan.get('purpose', 'formal') != 'formal'
                or plan['evaluation'] != 'development_only'
                or any(f['role'] != 'development' for f in plan['inputs'])
                or membership['science_digest'] != science_digest(plan)):
            continue
        units = {u['id']: u for u in plan['units'] if u['phase'] == 'fit'}
        for item in db.execute('SELECT document FROM training_attempts WHERE experiment_id=? ORDER BY rowid',
                               (experiment['id'],)):
            attempt = json.loads(item[0])
            unit = units.get(attempt['unit_id'])
            if (not unit or attempt['status'] != 'completed' or attempt.get('phase') != 'fit'
                    or attempt['scope_digest'] != experiment['scope_digest']):
                continue
            for name, sha in attempt.get('files', {}).items():
                if name not in unit['output_files']:
                    continue
                candidates.setdefault(sha, []).append(dict(
                    loop_id=delegation['id'], project_id=delegation['project_id'],
                    experiment_id=experiment['id'], unit_id=unit['id'],
                    attempt_id=attempt['id'], run_id=attempt['run_id'], file=name,
                    output=attempt['output'], sha256=sha,
                    plan_digest=attempt['plan_digest'], scope_digest=attempt['scope_digest']))

    receipts = []
    verified = set()
    for item in inputs:
        if item['role'] != 'development' or item.get('prior_test_exposures') not in (None, 0):
            raise Conflict('innovation_loop_input_outside_delegation')
        exposure = db.execute('SELECT document FROM training_exposure WHERE project_id=? AND subject_id=?',
                              (delegation['project_id'], item['subject_id'])).fetchone()
        if exposure:
            history = json.loads(exposure[0])
            if history.get('sealed') or (history.get('count') or 0) > 0:
                raise Conflict('innovation_loop_input_outside_delegation')
        origin = None
        for candidate in candidates.get(item['sha256'], []):
            try:
                source = canonical(candidate['output']) / relative(candidate['file'])
                key = (str(source), candidate['sha256'])
                if key not in verified:
                    if file_digest(source) != candidate['sha256']:
                        continue
                    verified.add(key)
                origin = {**candidate, 'path': str(source)}
                break
            except (OSError, ValueError):
                continue
        if origin is None:
            raise Conflict('innovation_loop_input_outside_delegation')
        try:
            if file_digest(canonical(item['path'])) != item['sha256']:
                raise ValueError('bytes changed')
        except (OSError, ValueError) as exc:
            raise Conflict('innovation_loop_derived_input_changed') from exc
        receipts.append({'input_id': item['id'], 'path': item['path'], 'sha256': item['sha256'],
                         'subject_id': item['subject_id'], 'origin': origin})
    return receipts
