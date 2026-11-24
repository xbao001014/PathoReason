"""Record a local operator's pre-access failure review without launching a run.

A qualified operator must review the frozen control flow as well as the log.
An exception name or missing result alone is insufficient.
"""
import argparse
import json
import os
from pathlib import Path
import pwd
import re
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from pathoreason.persistence import Store
from pathoreason.settings import settings
from pathoreason.task_workspaces import TaskWorkspaces
from pathoreason.training_contracts import TrainingAuditQuery
from pathoreason.training_files import digest, file_digest
from pathoreason.training_service import Training


def collect_evidence(training, doc, attempt):
    audit = training.audit(doc['project_id'], doc['id'], TrainingAuditQuery(
        run_id=attempt['run_id'], unit_id=attempt['unit_id'], audit_limit=1))
    row, = audit['attempts']
    if (audit['evaluation'] != 'independent_holdout' or row['attempt_id'] != attempt['id']
            or row['phase'] != 'evaluate' or row['status'] != 'failed'
            or row['input_manifest']['status'] != 'matches_frozen_plan'
            or row['launch_spec']['status'] != 'recorded_before_dispatch'):
        raise ValueError('training_holdout_review_evidence_incomplete')
    output = Path(row['output_directory'])
    files = {entry.name for entry in output.iterdir()}
    expected = {'worker.log', 'isolation.json', 'device-check.json', 'tmp', 'home'}
    if not {'worker.log', 'isolation.json'} <= files or files - expected:
        raise ValueError('training_holdout_review_task_artifacts_present')
    log = output / 'worker.log'
    if not 0 < log.stat().st_size <= 1024**2:
        raise ValueError('training_holdout_review_log_unavailable')
    return {
        'failed_snapshot_id': audit['source']['snapshot_id'],
        'failed_entrypoint_sha256': row['entrypoint']['sha256'],
        'failed_manifest_sha256': row['input_manifest']['reference']['sha256'],
        'failed_launch_digest': digest(attempt['launch_spec']),
        'failed_log_sha256': file_digest(log),
        'failed_isolation_sha256': file_digest(output / 'isolation.json'),
        'recovery_snapshot_id': doc['plan']['snapshot_id'],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment_id')
    parser.add_argument('attempt_id')
    parser.add_argument('--expected-revision', required=True, type=int)
    parser.add_argument('--reason', required=True)
    parser.add_argument('--confirm-no-sealed-read', action='store_true',
                        help='Attest that the reviewed control flow did not read sealed input or produce test results.')
    parser.add_argument('--record', action='store_true', help='Save the review and require fresh user approval.')
    args = parser.parse_args()
    if not all(re.fullmatch('[A-Za-z0-9_-]{1,128}', item) for item in (args.experiment_id, args.attempt_id)):
        parser.error('invalid experiment or attempt identifier')
    reason = args.reason.strip()
    if not reason or len(reason) > 3000:
        parser.error('provide a review rationale of at most 3000 characters')
    if args.record and not args.confirm_no_sealed_read:
        parser.error('--record requires --confirm-no-sealed-read after review')
    cfg = settings()
    data = Path(cfg['data_root'])
    store = Store(data/'state/pathoreason.sqlite3')
    workspaces = TaskWorkspaces(store, data)
    training = Training(SimpleNamespace(config=cfg, data=data, store=store,
                                        task_code=SimpleNamespace(workspaces=workspaces)))
    doc = training.account.view(args.experiment_id)
    if doc['revision'] != args.expected_revision:
        raise ValueError('training_revision_conflict')
    attempt = next((a for a in doc['attempts'] if a['id'] == args.attempt_id), None)
    if attempt is None:
        raise ValueError('training_attempt_not_found')
    task = workspaces.get(doc['project_id'], doc['plan']['task_id'])
    workspaces.verify_snapshot(task, doc['plan']['snapshot_id'])
    evidence = collect_evidence(training, doc, attempt)
    evidence['attestation'] = 'failed_before_sealed_input_read' if args.confirm_no_sealed_read else 'pending_operator_review'
    result = {'experiment_id': doc['id'], 'revision': doc['revision'], 'evidence': evidence}
    if args.record:
        result['review'] = training.account.record_holdout_retry(
            doc['id'], doc['revision'], attempt['id'], evidence, pwd.getpwuid(os.geteuid()).pw_name, reason)
        result['revision'] = training.account.view(doc['id'])['revision']
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
