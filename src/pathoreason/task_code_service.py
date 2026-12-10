"""Current-turn capability wrapper for task source operations; no new budget."""
import hmac
import hashlib
import json
from pathlib import Path
from .persistence import Conflict
from .contracts import canonical_digest
from .settings import ROOT
from .task_workspaces import TaskWorkspaces
from .research_tasks import route_catalog


class TaskCodeService:
    def __init__(self,service):
        self.s=service
        self.workspaces=TaskWorkspaces(service.store,service.data,source_roots={
            'platform':ROOT,
            'mil_vendor':Path(service.config.get('legacy_root','/home/bxn/projects/auto-research'))/'engines/auto_mil/third_party/MIL_BASELINE'})

    def execution_readiness(self):
        # This is the actual public launch gate, not an Agent-authored readiness claim.
        return self.s.training.readiness() if hasattr(self.s,'training') else self.workspaces.execution_readiness()

    def call(self,body):
        row=self.s.store.turn(body.turn_id)
        self.s.store.conversation(row['conversation_id'],writable=True)
        if row['status']!='running':raise Conflict('task_code_turn_inactive')
        if not self.s.formal.record(row['project_id']):raise Conflict('formal_study_required')
        if not hmac.compare_digest(body.grant,self.s.guidance.grant(body.turn_id)):
            raise Conflict('task_code_grant_invalid')
        turn=json.loads(row['document'])
        with self.s.store.connect() as db:
            runtime=db.execute('SELECT document FROM runtime_configs WHERE digest=?',(turn['config_digest'],)).fetchone()
            context=db.execute('SELECT document FROM turn_guidance_context WHERE turn_id=?',(body.turn_id,)).fetchone()
        if not runtime:raise Conflict('task_code_runtime_binding_missing')
        frozen=json.loads(runtime[0])
        if canonical_digest(frozen)!=turn['config_digest']:raise Conflict('task_code_runtime_binding_changed')
        readonly=body.operation in ('list','inspect','inspect_update')
        if frozen.get('execution_scope')=='dialogue' or (frozen.get('execution_scope')=='inspection' and not readonly):
            raise Conflict('task_code_outside_turn_scope')
        context=json.loads(context[0]) if context else None
        option=next((x for x in context['proposal']['options'] if x['id']==context.get('selected_option_id')),None) if context else None
        scope=option['scope'] if option else None
        if scope=='clarify' or (scope=='inspect' and body.operation not in ('list','inspect','inspect_update')):
            raise Conflict('task_code_outside_turn_scope')
        actor={'kind':'agent','turn_id':body.turn_id,'conversation_id':row['conversation_id'],
               'runtime_binding_id':turn['runtime_binding_id'],'runtime_config_digest':turn['config_digest'],
               'model':turn.get('model'),'skill_sha256':hashlib.sha256((ROOT/'skills/task-code-workspaces/SKILL.md').read_bytes()).hexdigest()}
        result=self.workspaces.act(row['project_id'],body.model_dump(mode='json'),actor)
        if body.operation=='create' and result.get('research_profile'):
            study=self.s.formal.record(row['project_id'])
            if study.get('research_task_routing')==1:
                result={**result,'workflow_binding':self.s.stages.bind_task_profile(row['project_id'],result['research_profile'],result['id'])}
        return result

    def prompt(self):
        return ('\nResearch task routing catalog: '+json.dumps(route_catalog(),ensure_ascii=False)+
                '\nBefore creating a new research task, identify the requested output and observed assets. Pass research_intent to task_code.py create; task type, research route and model are separate choices. Use '+str(ROOT/'scripts/research_route.py')+' for a read-only typed route preview. A patient label uses mil_classification; a tissue pixel mask uses semantic_segmentation; cell instances, detection and survival must retain their own task types even while their execution adapters are unavailable. Never substitute a MIL classifier to satisfy another task. Confirm data geometry and annotation coverage before segmentation; unannotated regions are not automatically background. Route selection is not execution authorization. Existing tasks keep their frozen template and protocol.\n'+
                '\nAuthoritative training execution readiness: '+json.dumps(self.execution_readiness())+
                '\nUnavailable execution blocks training launch only. Independent adaptation, synthetic checks and source freezing do not require the training backend. If the backend is unavailable and the goal currently requires launch, report blocked with blocker={kind:platform,capability:training_execution,required_action:...}. For preparation-only goals, report a denied preparation tool as a permission blocker, and mention later training readiness separately; do not make the training backend a condition for resuming preparation. '
                'Do not ask the user to toggle compute.json, supply Git hashes, approve each source freeze or repeat a launch confirmation while the backend remains unavailable. '
                '\nCurrent published task template catalog: '+json.dumps(self.workspaces.catalog(),ensure_ascii=False)+'\nIndependent task code repositories are available through '+str(ROOT/'scripts/task_code.py')+
                '. For task creation, repair, source freezing or template updates, read '+str(ROOT/'skills/task-code-workspaces/SKILL.md')+
                '. Use the current dialogue capability turn_id/grant; never print the grant. '
                'Source freezing is not executable environment readiness or training authorization. '
                'Preserve old research scripts, failures, results, test exposure and budgets.\n')
