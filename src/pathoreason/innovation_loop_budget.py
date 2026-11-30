"""Standard-library budget checks shared with frozen training supervisors."""
import json
import time
from pathlib import Path

TERMINAL = {'completed', 'target_met', 'time_exhausted', 'cancelled'}
LIVE = {'active', 'pausing', 'finishing', 'blocked', 'waiting_input'}


def boot_identity():
    return Path('/proc/sys/kernel/random/boot_id').read_text().strip()


def used_seconds(doc, *, wall=None, monotonic=None, boot=None):
    used = doc['charged_seconds']
    if doc.get('active_since') is not None:
        elapsed = max(0., (time.time() if wall is None else wall) - doc['active_since'])
        if doc.get('clock_boot_id') == (boot_identity() if boot is None else boot):
            elapsed = max(elapsed, (time.monotonic() if monotonic is None else monotonic)
                          - doc['active_monotonic'])
        used += elapsed
    return max(0., used)


def remaining_seconds(doc, **clock):
    return max(0., doc['max_seconds'] - used_seconds(doc, **clock))


def finalization_reserve_seconds(doc):
    """Host admission reserve, not the estimate of any particular candidate."""
    return min(300., max(1., doc['max_seconds'] * 0.05))


def experiment_limit(db, experiment_id):
    """Legacy experiments have no parent limit. Membership cannot be forged by tasks."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='innovation_loop_experiments'").fetchone():
        return True, float('inf')
    row = db.execute('''SELECT l.document,e.document FROM innovation_loops l
        JOIN innovation_loop_experiments e ON e.loop_id=l.id WHERE e.experiment_id=?''',
        (experiment_id,)).fetchone()
    if not row:
        return True, float('inf')
    doc = json.loads(row[0])
    admission = json.loads(row[1]).get('admitted_run')
    if admission and (doc['state']=='active' or doc['state']=='finishing' and doc.get('reason')=='time_exhausted'):
        current = db.execute('SELECT document FROM training_experiments WHERE id=?', (experiment_id,)).fetchone()
        current = json.loads(current[0]) if current else {}
        if (current.get('status') in ('queued','running','waiting_resource') and current.get('authorized')
                and all(current.get(k)==admission[k] for k in ('run_id','plan_digest','scope_digest'))):
            # Only this admitted run may drain, within its frozen experiment/unit budgets.
            elapsed = max(0., used_seconds(doc)-admission['loop_used_seconds'])
            return True, max(0., min(admission['expires_at']-time.time(), admission['max_seconds']-elapsed))
    return doc['state'] == 'active', remaining_seconds(doc)


def require_experiment(db, experiment_id):
    enabled, remaining = experiment_limit(db, experiment_id)
    if not enabled:
        raise InterruptedError('innovation_loop_not_active')
    if remaining <= 0:
        raise TimeoutError('innovation_loop_time_exhausted')
    return remaining
