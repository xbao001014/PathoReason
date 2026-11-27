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


def experiment_limit(db, experiment_id):
    """Legacy experiments have no parent limit. Membership cannot be forged by tasks."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='innovation_loop_experiments'").fetchone():
        return True, float('inf')
    row = db.execute('''SELECT l.document FROM innovation_loops l
        JOIN innovation_loop_experiments e ON e.loop_id=l.id WHERE e.experiment_id=?''',
        (experiment_id,)).fetchone()
    if not row:
        return True, float('inf')
    doc = json.loads(row[0])
    return doc['state'] == 'active', remaining_seconds(doc)


def require_experiment(db, experiment_id):
    enabled, remaining = experiment_limit(db, experiment_id)
    if not enabled:
        raise InterruptedError('innovation_loop_not_active')
    if remaining <= 0:
        raise TimeoutError('innovation_loop_time_exhausted')
    return remaining
