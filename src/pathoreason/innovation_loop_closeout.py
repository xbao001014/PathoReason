"""User-chosen, receipt-bound handoff after exploration ends; no model or training call.

This creates platform handoff metadata from existing Agent reviews, not a new research
report or an Agent completion checkpoint. Scientific assessment belongs to analysis.
"""
import json

from .contracts import canonical_digest
from .goals import GoalEvidence
from .innovation_loop_contracts import LoopNextStep
from .persistence import Conflict, encoded, now
from .stages import StageSwitch


ELIGIBLE = {'time_exhausted', 'completed', 'target_met'}
UNRESOLVED = {'queued', 'running', 'waiting_resource', 'stopping', 'needs_reconciliation'}


def rounds_and_experiments(s, db, doc):
    rounds = [json.loads(r[0]) for r in db.execute(
        'SELECT document FROM innovation_loop_rounds WHERE loop_id=? ORDER BY rowid', (doc['id'],))]
    experiments = [json.loads(r[0]) for r in db.execute(
        'SELECT t.document FROM training_experiments t JOIN innovation_loop_experiments e '
        "ON e.experiment_id=t.id WHERE e.loop_id=? AND COALESCE(json_extract(t.document,'$.plan.purpose'),'formal')='formal' ORDER BY t.rowid", (doc['id'],))]
    return rounds, experiments


def receipt_snapshot(s, db, doc, *, verify=False):
    from .innovation_loops import read_metrics
    rounds, experiments = rounds_and_experiments(s, db, doc)
    reviewed = {r['experiment_id']: r for r in rounds if r['state'] == 'reviewed' and r.get('result')}
    receipts, completed, unreviewed, unresolved = [], 0, 0, False
    for e in experiments:
        attempts = s.training.account.attempts(db, e['id'])
        if e['status'] in UNRESOLVED or any(a['status'] in ('running', 'unknown') for a in attempts):
            unresolved = True
            if verify: raise Conflict('stage_training_not_terminal')
        units = sorted({a['unit_id'] for a in attempts if a['status'] == 'completed' and a.get('phase') == 'fit'})
        completed += len(units)
        if units and e['id'] not in reviewed: unreviewed += 1
        if verify and e['id'] in reviewed:
            r = reviewed[e['id']]
            if e['plan_digest'] != r['plan_digest']:
                raise Conflict('innovation_loop_reviewed_plan_changed')
            actual = read_metrics(s.training, e, r['comparison_unit_ids'], doc['metric'], attempts=attempts)
            if actual['receipts'] != r['result']['receipts']:
                raise Conflict('innovation_loop_metric_evidence_changed')
        receipts.append({'experiment_id': e['id'], 'run_id': e.get('run_id'), 'status': e['status'],
                         'plan_digest': e['plan_digest'], 'scope_digest': e['scope_digest'],
                         'task_id': e['plan']['task_id'], 'snapshot_id': e['plan']['snapshot_id'],
                         'environment_id': e['plan']['environment_id'], 'evaluation': e['plan']['evaluation'],
                         'budget': e.get('budget'),
                         'completed_fit_units': units, 'attempts': attempts})
    return {'rounds': rounds, 'experiments': receipts, 'reviewed_rounds': len(reviewed),
            'completed_fit_units': completed, 'unreviewed_experiments': unreviewed,
            'execution_unresolved': unresolved}


def next_step(s, db, doc):
    if doc['state'] not in ELIGIBLE: return None
    w = s.stages.get(db, doc['project_id'])
    goal = s.goals._latest(db, doc['conversation_id'])
    if not w or w['conversation_id'] != doc['conversation_id'] or w['stage_id'] != 'innovation': return None
    blocker = None
    snap = receipt_snapshot(s, db, doc)
    if not snap['completed_fit_units']: blocker = 'innovation_loop_no_completed_fit'
    if snap['execution_unresolved']: blocker = 'stage_training_not_terminal'
    try:
        s.stages.idle_training(db, doc['project_id'])
    except Conflict as exc:
        blocker = str(exc)
    if not goal or goal['id'] != doc.get('goal_id') or goal.get('continued_in'):
        blocker = 'innovation_loop_goal_changed'
    elif goal['state'] not in ('budget_exhausted', 'completed', 'waiting_input'):
        blocker = 'innovation_loop_goal_changed'
    return LoopNextStep(workflow_revision=w['revision'], goal_revision=goal['revision'] if goal else 0,
                        can_advance=blocker is None, blocker=blocker,
                        **{k: snap[k] for k in ('reviewed_rounds', 'completed_fit_units', 'unreviewed_experiments')})


def evidence_from_checkpoints(s, db, doc):
    """Only immutable artifacts already verified in this goal's settled Agent turns.

    Preserve exact source references, newest first (including errata), and re-read
    bytes. Never infer a scientific summary by parsing arbitrary report text.
    """
    selected = {}
    for row in db.execute('SELECT g.checkpoint FROM goal_turns g JOIN turns t ON t.id=g.turn_id '
                          "WHERE g.goal_id=? AND g.processed=1 AND t.status='completed' "
                          'AND g.checkpoint IS NOT NULL ORDER BY t.created_at DESC', (doc['goal_id'],)):
        for ref in json.loads(row[0]).get('verified_evidence', []):
            if ref['kind'] == 'artifact' and ref['id'] not in selected and len(selected) < 24:
                selected[ref['id']] = ref
    expected = list(selected.values())
    actual = s.goals.evidence(doc['project_id'], GoalEvidence(artifact_ids=list(selected)))
    if actual != expected: raise Conflict('stage_evidence_changed')
    return actual


def verify_package(s, db, package):
    closeout = package['loop_closeout']
    doc = s.loops.ledger.get(db, closeout['loop_id'])
    if doc['revision'] != closeout['loop_revision'] or doc['state'] not in ELIGIBLE:
        raise Conflict('innovation_loop_revision_conflict')
    snap = receipt_snapshot(s, db, doc, verify=True)
    if canonical_digest(snap) != closeout['receipts_digest']:
        raise Conflict('stage_evidence_changed')


async def advance(s, cid, body):
    """Prepare once, then use the normal evidence-bound stage transfer.

    If native idle checking temporarily fails, the prepared handoff and request
    survive. Retrying reuses the same revision/transfer without another model call.
    """
    payload = body.model_dump(mode='json')
    key = 'advance:' + body.request_key
    async with s.lock:
        s.formal.mode(cid); s.store.conversation(cid, writable=True)
        with s.store.connect(True) as db:
            prior = s.loops.ledger.prior(db, cid, key, payload)
            if prior:
                prepared_revision = prior['prepared_revision']
            else:
                doc = s.loops.ledger.latest(db, cid)
                if not doc or doc['conversation_id'] != cid or doc['revision'] != body.expected_revision:
                    raise Conflict('innovation_loop_revision_conflict')
                info = next_step(s, db, doc)
                if not info or info.workflow_revision != body.expected_workflow_revision:
                    raise Conflict('stage_changed')
                if info.goal_revision != body.expected_goal_revision: raise Conflict('stage_goal_changed')
                if not info.can_advance: raise Conflict(info.blocker)
                if s.store.active(): raise Conflict('stage_active_turn')
                w = s.stages.get(db, doc['project_id'])
                goal = s.goals._latest(db, cid)
                if w['status'] == 'active':
                    snap = receipt_snapshot(s, db, doc, verify=True)
                    evidence = evidence_from_checkpoints(s, db, doc)
                    source_turn = s.store.turn(goal['last_turn_id'])
                    package = {
                        'schema': 'research-stage-handoff/1', 'project_id': doc['project_id'],
                        'source_conversation': cid, 'source_turn_id': goal['last_turn_id'],
                        'source_turn_status': source_turn['status'],
                        'source_config_digest': json.loads(source_turn['document'])['config_digest'],
                        'source_goal_id': goal['id'], 'source_stage': 'innovation',
                        'source': 'user_requested_loop_closeout', 'scientific_approval': False,
                        'host_report': {
                            'summary': f"本轮探索已结束：{snap['reviewed_rounds']} 轮已复盘，{snap['completed_fit_units']} 个拟合单元已完成。",
                            'decisions': ['用户选择结束本轮探索，进入结果分析与科学审核。'],
                            'limitations': ['交接仅核验已有回执与材料，不代表方法有效、独立验证或科学审核通过。',
                                            '未复盘、失败与未执行的方案保留；在分析阶段明确其证据范围。'],
                            'open_questions': ['核对累计实验、负结果、勘误及比较口径，判断哪些结论仍需验证。'],
                            'next_action': '读取交接中的既有 Agent 复盘、成果及更正说明，整理结果分析并开展科学审核；不新增训练或测试评估。',
                        },
                        'verified_evidence': evidence,
                        'upstream_evidence': [{'stage_id': h['stage_id'], 'digest': h['handoff']['digest'],
                                               'references': h['handoff']['verified_evidence']}
                                              for h in w['history'] if h.get('handoff') and h['kind'] == 'stage_switched'],
                        'training_references': [{k: e[k] for k in ('experiment_id', 'run_id', 'status', 'plan_digest', 'scope_digest',
                                                                  'task_id', 'snapshot_id', 'environment_id', 'evaluation', 'budget')}
                                                | {'completed_fit_units': len(e['completed_fit_units'])}
                                                for e in snap['experiments'][-32:]],
                        'source_round_ids': [r['id'] for r in snap['rounds']],
                        'agent_reviews': [{'source_round_id': r['id'], 'source_experiment_id': r['experiment_id'],
                                           'hypothesis': r['hypothesis'], 'conclusion': r.get('conclusion'),
                                           'next_action': r.get('next_action'), 'result': r.get('result')}
                                          for r in [r for r in snap['rounds'] if r['state'] == 'reviewed'][-12:]],
                        'loop_closeout': {'loop_id': doc['id'], 'loop_revision': doc['revision'],
                                          'state': doc['state'], 'goal_state_before': goal['state'],
                                          'max_seconds': doc['max_seconds'], 'charged_seconds': doc['charged_seconds'],
                                          'baseline': doc['baseline'], 'metric': doc['metric'],
                                          'boundary_digest': canonical_digest(doc['boundary']),
                                          'receipts_digest': canonical_digest(snap),
                                          'unreviewed_experiments': snap['unreviewed_experiments']},
                        'authority': 'Host receipt index and attributed existing Agent reviews; no new research conclusion or training authority.',
                        'created_at': now(),
                    }
                    package['digest'] = canonical_digest(package)
                    w.update(status='ready', handoff=package)
                    s.stages.save(db, w, 'user_requested_loop_closeout')
                    goal.update(state='waiting_input', reason='stage_handoff_ready', wait_for=None)
                    s.goals._save(db, goal, 'user_requested_loop_closeout')
                elif w['status'] != 'ready': raise Conflict('stage_changed')
                prepared_revision = w['revision']
                s.loops.ledger.remember(db, cid, key, payload, {'prepared_revision': prepared_revision})
    return await s.stages.switch(cid, StageSwitch(expected_revision=prepared_revision))
