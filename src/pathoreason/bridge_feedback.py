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
