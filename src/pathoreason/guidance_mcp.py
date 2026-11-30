"""Structured dialogue tool; no filesystem or compute execution surface."""
import sys,json,urllib.request,urllib.error
from pathlib import Path
from pydantic import ValidationError
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from pathoreason.guidance import OfferInput
from pathoreason.goals import GoalCheckpoint
from pathoreason.training_contracts import TrainingToolInput
from pathoreason.innovation_loop_contracts import LoopTool
from pathoreason.manuscript_preflight import ManuscriptPreflightInput
from pathoreason.settings import settings
from pathoreason.bridge_feedback import http_failure

def validation_result(exc):
    # Do not echo input values or Pydantic context: both can contain the grant.
    issues = exc.errors(include_input=False, include_context=False, include_url=False)[:10]
    next_step='Correct the listed fields and retry. Copy turn_id, grant and the current goal revision from trusted turn context; never invent or print the grant.'
    if any('graph_node_identity_revision_required' in e.get('msg','') for e in issues):
        next_step+=' For a new graph node omit id and set node.expected_revision=0. To update an existing node supply its exact id and current node revision. graph.expected_graph_revision is separate; source_refs belong on node, and content.kind selects its typed content.'
    if any(e.get('loc')==('evidence',) and e.get('type')=='model_type' for e in issues):
        next_step+=' checkpoint.evidence must be an object with artifact_ids, files and task_check_ids lists, not an array or string. Use {} only when there is no evidence to attach. wait_for is a separate object containing kind and the actual registered run_id; completion still requires real evidence.'
    if any(e.get('loc',())[:1]==('graph',) for e in issues):
        next_step+=' Graph node writes use graph.expected_graph_revision plus graph.node containing title, public_summary, source_refs, optional parent, and content.kind. Put source_refs on node, not inside content. Node type and evidence_state are host-managed; do not submit them.'
    return {'content': [{'type': 'text', 'text': json.dumps({
        'error': 'invalid_tool_arguments',
        'issues': issues,
        'next': next_step
    }, ensure_ascii=False)}], 'isError': True}


def main():
    cfg=settings()
    for line in sys.stdin:
        try:
            req=json.loads(line)
            if 'id' not in req:continue
            method=req.get('method')
            if method=='initialize':result={'protocolVersion':'2024-11-05','capabilities':{'tools':{}},'serverInfo':{'name':'pathoreason_dialogue','version':'0.5.0'}}
            elif method=='ping':result={}
            elif method=='tools/list':result={'tools':[{'name':'offer','description':'Save a brief clarification or useful next-step choice in the UI. Use early when context already reveals a missing decision; do not audit files first. Use after actual delivery for a next step. One offer per turn; finish your reply after success. Never executes research or grants training. Copy turn_id/grant from current trusted dialogue capability. Within an active goal use clarification choices with continue scope for consequential decisions; the selection immediately advances the original goal without widening its authority. Do not ask for routine execution confirmations. Manuscript author gates are separate and must use the manuscript_review checkpoint, never an offer or automatic tool approval. clarify is direction-only and is rejected in unfinished active goals. Saving, publishing or consolidating a report is continue-scoped work, even when no new training is requested. Next-step offers require the current goal completion checkpoint first. options carry visible labels, optional descriptions and continue/clarify/plan/inspect scope. artifact_ids bind relevant registered artifacts.','inputSchema':OfferInput.model_json_schema()},{'name':'checkpoint','description':'Save one goal checkpoint before ending an active goal turn. In manuscript stage, use outcome=needs_input and manuscript_review to submit the current author gate with registered artifact roles and evidence. The model may request review but cannot approve it. Writing scope, draft/figures, per-issue review adjudication, scientific freeze and delivery each require a version-bound author decision. Ordinary continue and tool auto-approval cannot grant it. No unresolved blocking integrity issues may be waived. For an enrolled five-stage workflow, completion of the entire stage requires stage_handoff with the current stage_id/workflow_revision, summary, decisions, limitations, open_questions, next_action and completed training_run_ids for experiment stages, plus file/artifact evidence. This creates a visible switch reminder; do not start the next stage in this conversation or offer a duplicate choice. Stage completion never grants scientific approval. Use current turn_id/grant and goal revision from trusted context. Report continue with concrete next_action, completed with evidence, needs_input, blocked, paused or waiting for a registered run. For blockers include kind platform/permission/input/resource and required_action; an unavailable training executor uses capability=training_execution. goal_outside_turn_scope means frozen scope restriction, not a detached goal or missing permission; correct the checkpoint with a scope blocker and no forbidden file/task/run evidence. Completion is not scientific approval. Does not launch research.','inputSchema':GoalCheckpoint.model_json_schema()},{'name':'training','description':'Prepare and inspect generic frozen training experiments; manage authorized runs with independent training budgets. Read training-execution Skill first. environment freezes a configured Python runtime, prepare accepts inline plan or a project-local plan_path; never put a grant in the plan file. audit is read-only: bind experiment_id and optional run_id/unit_id/source_file; paginate with audit_offset/audit_limit. It verifies frozen source/controller and input manifests, exposes platform launch evidence when recorded, and marks task runtime/upstream facts unknown. Never infer activation from source options or request.json absence alone. Receipts are compact by default; inspect include_plan=true for full detail. prepare creates a concrete experiment for the user Training panel. For supported CUDA tasks, pilot_prepare creates a separate budgeted train-only GPU pre-experiment; after it completes, pilot_freeze verifies its reports and freezes precision/prefetch per unit. Formal approval is blocked until profiles are frozen; pilot approval never authorizes formal epochs. For code-only repairs of an approved experiment use repair with experiment_id, expected_revision, snapshot_id and reason, without plan/plan_path. It preserves approved scientific scope and auto-queues eligible retries in active continuous goals, retaining budgets and attempts. Keep repair notes out of protocol. User approval is required once for plan scope and compute limits; this tool cannot approve or increase budgets. Registered runs survive Agent turns. Preserve failures, prior exposure and consumed budget.','inputSchema':TrainingToolInput.model_json_schema()},{'name':'innovation','description':'Inspect and advance a user-created autonomous innovation delegation. No delegation means no authority. graph_inspect reads the global research graph; graph_update saves one typed hypothesis, plan, decision, review, knowledge or semantic edge with idempotency_key and graph.expected_graph_revision. Node references require exact revision. strategy=graph requires a saved candidate and decision before propose (graph_plan/graph_decision), and a typed review before review (graph_review). Missing matched seed/split controls cannot establish seed-noise or method/mechanism attribution. Graph edits never count as research progress. propose binds a new frozen formal experiment to a hypothesis, rationale and optional parent round; confirmation=true requires the original complete comparison slots. execute derives bounded child training authority from the delegation, including its separately prepared GPU pilot, never new total budget. If a pilot completes, use training pilot_freeze then execute the parent. review reads hash-bound validation metrics and records a conclusion and next_action. Preserve all failed branches. Use the ordinary waiting checkpoint with actual training run_id. A time-only delegation must explore until the host deadline; minimum rounds or a mechanism answer never authorize early completion. Only confirmed comparable evidence meeting an explicit user target can finish early. Target unmet means continue or a genuine blocker, never claim overall completion. Read baseline-innovation, innovation-experiments and innovation-checkpoint as relevant. Copy turn_id/grant from trusted current-turn context.','inputSchema':LoopTool.model_json_schema()},{'name':'preflight','description':'Run the typed, study-scoped read-only manuscript preflight for the CURRENT authorized turn: operation=check verifies the exact draft and figure manifest, operation=numeric checks abstract/body/caption percentages against the frozen derived registry, operation=status reads a panel render job. Copy turn_id/grant from trusted turn context. No project_id, arbitrary command, file write, image call or review is accepted. Ordinary reads/searches still use native read/glob/grep.','inputSchema':ManuscriptPreflightInput.model_json_schema()}]}
            elif method=='tools/call':
                name=req['params']['name']
                if name not in ('offer','checkpoint','training','preflight','innovation'):raise ValueError('unknown_tool')
                args=({'offer':OfferInput,'checkpoint':GoalCheckpoint,'training':TrainingToolInput,'preflight':ManuscriptPreflightInput,'innovation':LoopTool}[name]).model_validate(req['params']['arguments']).model_dump(mode='json')
                endpoint={'offer':'guidance','checkpoint':'goal-checkpoint','training':'training','preflight':'manuscript-preflight','innovation':'innovation-loop'}[name]
                token=Path(cfg['data_root'])/'runtime/control/guidance-token'
                if token.is_symlink() or token.stat().st_mode&0o077:raise ValueError('bridge_token_unavailable')
                request=urllib.request.Request(f"http://127.0.0.1:{cfg['api_port']}/internal/{endpoint}",data=json.dumps(args).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+token.read_text().strip()})
                try:
                    with urllib.request.urlopen(request,timeout=3600 if name in ('training','innovation') else 15) as response:value=json.load(response)
                    result={'content':[{'type':'text','text':json.dumps(value,ensure_ascii=False)}],'isError':False}
                except urllib.error.HTTPError as exc:
                    result={'content':[{'type':'text','text':json.dumps(http_failure(exc,'guidance_failed'))}],'isError':True}
            else:raise ValueError('unsupported_method')
            print(json.dumps({'jsonrpc':'2.0','id':req['id'],'result':result}),flush=True)
        except ValidationError as exc:
            print(json.dumps({'jsonrpc':'2.0','id':req.get('id'),'result':validation_result(exc)},ensure_ascii=False),flush=True)
        except Exception as exc:
            print(json.dumps({'jsonrpc':'2.0','id':req.get('id'),'error':{'code':-32603,'message':type(exc).__name__}}),flush=True)
if __name__=='__main__':main()
