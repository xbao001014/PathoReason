"""Small, actionable HTTP/validation receipts without request values or grants."""
import json,re


def http_failure(exc,fallback='bridge_request_failed'):
    result={'error':fallback,'http_status':exc.code}
    try:detail=json.loads(exc.read(65536)).get('detail')
    except (ValueError,AttributeError):return result
    if isinstance(detail,str) and re.fullmatch(r'[a-zA-Z0-9_.:-]{1,300}',detail):result['error']=detail
    elif isinstance(detail,list):
        result['error']='invalid_request_fields'
        result['issues']=[{'loc':e.get('loc',[]),'type':e.get('type','invalid')} for e in detail[:10] if isinstance(e,dict)]
    if result['error']=='publish_result_area_required':
        result['next']='Publish a non-sensitive result or summary under outputs/, figures/ or manuscript/. The registered training plan remains available in Training; do not move or overwrite its source to hide this failure.'
    hints={
        'training_turn_authority_required':'Check that the turn is still running, then copy the exact turn_id and grant from the trusted CURRENT turn capability. Never reconstruct a grant or reuse one from earlier turns. This error alone does not establish a lost loop or conversation binding. Correct the call without creating replacement experiments, repeating pilots or adding budget. A stopped turn must remain stopped.',
        'graph_revision_conflict':'Read innovation graph_inspect, use its current graph_revision, and retry only the intended graph record. Graph revision is independent of loop and experiment revisions; no new user approval is needed.',
        'graph_selected_plan_and_decision_required':'This delegation uses the research graph. Save a typed hypothesis, candidate plan and branch decision with graph_update, then propose with exact graph_plan and graph_decision node references. Do not bypass the graph or ask for routine training authorization.',
        'graph_structured_review_required':'Save a typed graph review with the actual experiment reference, observed evidence validity, limitations and next questions, then submit innovation review with graph_review. Missing or invalid measurements remain indeterminate.',
        'graph_matched_controls_required':'The requested seed-noise/method/mechanism attribution needs real matched_controls experiment references and unit_ids. Without them preserve uncertainty, use attribution=none and configuration scope, record missing controls and choose a useful follow-up; do not invent controls.',
        'graph_matched_seed_split_controls_missing':'These controls do not cover the candidate seeds and frozen patient splits. Preserve the result as screening/indeterminate evidence, or plan the missing matched controls. Comparing variant seed43/44 against control seed42 cannot isolate a method effect.',
        'graph_artifact_loop_binding_required':'This artifact has no verified checkpoint binding to this loop. Reference the original registered experiment or attempt instead, or bind the real artifact in the current goal checkpoint; do not forge ownership or widen the loop.',
        'graph_reference_revision_conflict':'The referenced object changed. Inspect the graph and original evidence, preserve old findings and limitations, and save the appropriate new revision with the current source identity.',
        'innovation_loop_budget_remaining_continue':'This is a budget-only research delegation and time remains. Minimum rounds, a mechanism answer, negative results, a plateau or a summary do not authorize completion. Save a continue checkpoint with the next useful experiment inside the frozen boundary; no new user approval is required for another in-scope direction. Preserve results and consumed budget.',
        'innovation_loop_target_not_met_continue':'The explicit user target has not been met by confirmed comparable evidence. Save a continue checkpoint with the next discriminating experiment or confirmation. Do not weaken the target or replace it with a mechanism question, round count or report delivery.',
        'innovation_loop_finalize_with_remaining_time':'A new training allocation no longer fits the remaining-time finalization reserve. Save findings and negative results, then record a resource blocker for the insufficient remaining run time. Do not poll, request routine additional approval, or claim completed; the host will close the delegation at its deadline unless the user controls it.',
        'training_gpu_selection_mismatch':'The plan does not match the user-selected conversation GPU. Use list.execution_defaults.gpu and prepare the same experiment with that GPU UUID; do not silently fall back to CPU. The user can explicitly review CPU in Training if intended.',
        'training_gpu_unavailable':'The selected GPU failed the isolated PyTorch device check. Inspect the frozen environment and preserved worker.log; do not silently fall back to CPU.',
        'training_unit_attempt_limit':'The current user-approved attempt window is exhausted. Repair the cause on the SAME experiment, prepare a reviewable plan and ask the user to review it in Training. A new user approval resets the per-unit window; historical attempts, cumulative time and test exposures remain. Do not routinely request a larger retry limit or create a replacement experiment.',
        'training_input_reference_not_declared':'A CSV path column references a file absent from this unit input_ids. Register each referenced regular file with its actual subject_id, role and prior exposure; scripts/training_inputs.py can hash and bind a task-authored reference list into a NEW plan. Re-prepare the SAME experiment. Do not grant whole directories, copy the dataset unnecessarily, bypass the worker, or reset attempts.',
        'training_input_outside_project':'This file is outside project/study storage and the configured training input roots. Request a narrowly scoped operator input catalog root if needed; root eligibility never grants a worker directory-wide access. Then explicitly register each file in the plan.',
        'training_file_access_denied':'Inspect the preserved worker.log. Reads require declared per-unit input files or dependencies; writes belong in the precreated output directory. Correct the plan/task and re-prepare the SAME experiment without resetting consumed budget or attempts.',
        'training_absolute_path_required':'Use an absolute path for input files. plan_path alone also accepts a path relative to the current project workspace.',
        'training_parent_traversal_forbidden':'Remove parent-directory (..) traversal. Use a regular file inside the current project; do not move files across projects.',
        'training_path_must_not_traverse_links':'The file or one of its parent directories is a symbolic link. Use independent regular files inside the current project; do not disable path checks.',
        'training_argument_placeholder_unknown':'Only {inputs}, {output} and {device} are supported in unit args. {inputs} is a JSON manifest containing files, dependencies and parameters, not a config path. Adapt a task-owned entrypoint to read this manifest and apply each unit seed/parameters, then check and freeze a new snapshot. Do not launch through bash to bypass prepare.',
        'snapshot_not_registered':'Read task-code-workspaces inspect/list or the actual freeze receipt, and copy the complete registered snapshot ID for this task. Do not reconstruct a digest from its prefix or invent an ID. This is a plan reference error, not a missing training backend.',
        'guidance_goal_scope_conflict':'An unfinished goal cannot offer direction-only clarify choices. For a decision that advances authorized work, including summaries or saved reports without training, correct the option to continue (inherits scope), or inspect for read-only work. Never widen user permissions. Record a user-requested pause/cancel with a checkpoint.',
        'goal_outside_turn_scope':'The turn is bound to the goal, but its frozen dialogue scope forbids file/task/run evidence. This is not missing tool approval. Correct the checkpoint in this turn: blocked, blocker kind=input explaining scope, and no out-of-scope evidence. Do not claim completion or repeat the same failing checkpoint. If uncorrected, the controller stops with the scope error.'
    }
    hint=hints.get(result['error'].split(':',1)[0])
    if hint:result['next']=hint
    return result


def validation_failure(exc):
    return {'error':'invalid_tool_arguments','issues':exc.errors(include_input=False,include_context=False,include_url=False)[:10]}
