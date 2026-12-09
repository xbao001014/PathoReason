"""Typed, study-scoped read-only manuscript preflight over the dialogue bridge.

Ordinary reading uses native read/glob/grep. The only manuscript checks that used
to tempt a shell call (numeric text preflight, the full figure gate and panel job
status) are exposed here with the active turn grant. The caller cannot name a
project: the project, stage and execution scope all come from the authorized
turn. Nothing in this module writes, reviews, generates or pays.
"""
from __future__ import annotations

import hmac
import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .contracts import Identifier, canonical_digest
from .legacy import _checked_path
from .manuscript_derived import check_places
from .manuscript_figures import check_figures
from .manuscript_panel_render import panel_render_status
from .manuscript_semantics import _raw_round_values, contract_ref, expected
from .permission_settings import PermissionSettings, formal_rules
from .persistence import Conflict, Missing
from .study_io import workspace

Operation = Literal['check', 'numeric', 'status']

HINTS = {
    'visual_review_host_key_unavailable': 'The host visual-review key is not available to this deployment; do not self-author a passed review.',
    'panel_generation_reference': 'The panel receipt is missing the host reference image or the provider reference hash; preserve the paid receipt and do not retry payment.',
    'panel_generation_archive': 'The immutable paid request/candidate archive is missing or inconsistent; do not pay again.',
    'render_job_locked': 'Another render-panels run holds this job lock. Inspect status instead of starting a concurrent paid run.',
    'render_job_canonical_drift': 'The canonical panel group changed. Use a new output version; do not reset or overwrite the existing job.',
    'paid_image_approval_required': 'The user must already authorize this paid image scope; approve once for this job without widening it.',
}


class ManuscriptPreflightInput(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    turn_id: Identifier
    grant: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    operation: Operation
    manuscript: str | None = Field(default=None, max_length=1024)
    manifest: str | None = Field(default=None, max_length=1024)
    caption: str | None = Field(default=None, max_length=1024)
    output: str | None = Field(default=None, max_length=1024)


SENSITIVE = re.compile(
    r'(^|/)(?:\.env(?:\..*)?|image-generation[^/]*\.json|opencode-password|'
    r'business-token|guidance-token)(?:/|$)|/\.config/pathoreason/')


def _manuscript_path(root, relative, suffixes):
    if not isinstance(relative, str) or not relative.startswith('manuscript/'):
        raise ValueError('manuscript_preflight_manuscript_path_required')
    if (not relative.lower().endswith(tuple(suffixes)) or Path(relative).is_absolute()
            or '\\' in relative or any(part in {'', '.', '..'} for part in relative.split('/'))
            or SENSITIVE.search(relative)):
        raise ValueError('manuscript_preflight_path_invalid')
    try:
        return _checked_path(root, relative)
    except ValueError as exc:
        raise ValueError('manuscript_preflight_path_invalid: %s' % exc) from None


def _manuscript_output(root, relative):
    if not isinstance(relative, str) or not relative.startswith('manuscript/'):
        raise ValueError('manuscript_preflight_manuscript_output_required')
    if (Path(relative).is_absolute() or '\\' in relative
            or any(part in {'', '.', '..'} for part in relative.split('/'))
            or SENSITIVE.search(relative)):
        raise ValueError('manuscript_preflight_path_invalid')
    path = root
    for part in relative.split('/'):
        path = path / part
        if path.is_symlink():
            raise ValueError('manuscript_preflight_path_symlink')
    try:
        path.resolve().relative_to(root.resolve())
    except ValueError:
        raise ValueError('manuscript_preflight_path_outside_project') from None
    if path.exists() and not path.is_dir():
        raise ValueError('manuscript_preflight_output_not_directory')
    return relative


def _hint(error):
    prefix = str(error).split(':', 1)[0]
    return HINTS.get(prefix)


class ManuscriptPreflight:
    def __init__(self, service):
        self.s = service

    def _authority(self, body):
        row = self.s.store.turn(body.turn_id)
        if (row['status'] != 'running'
                or not hmac.compare_digest(body.grant, self.s.guidance.grant(body.turn_id))):
            raise Conflict('manuscript_preflight_turn_authority_required')
        record = self.s.formal.record(row['project_id'])
        if not record:
            raise Conflict('formal_study_required')
        turn = json.loads(row['document'])
        with self.s.store.connect() as db:
            frozen_row = db.execute('SELECT document FROM runtime_configs WHERE digest=?',
                                    (turn['config_digest'],)).fetchone()
            stage = self.s.stages.get(db, row['project_id'])
            context = db.execute('SELECT document FROM turn_guidance_context WHERE turn_id=?',
                                 (body.turn_id,)).fetchone()
        if not frozen_row:
            raise Conflict('runtime_configuration_changed')
        frozen = json.loads(frozen_row[0])
        if canonical_digest(frozen) != turn['config_digest']:
            raise Conflict('runtime_configuration_changed')
        # This is the manuscript owner conversation, not just any formal turn.
        if not stage or stage.get('stage_id') != 'manuscript' or stage.get('conversation_id') != row['conversation_id']:
            raise Conflict('manuscript_stage_required')
        scope = frozen.get('execution_scope', 'standard')
        if scope == 'dialogue':
            raise Conflict('manuscript_preflight_outside_turn_scope')
        if context:
            selected = json.loads(context[0])
            option = next((item for item in selected['proposal']['options']
                           if item['id'] == selected.get('selected_option_id')), None)
            if option and option.get('scope') == 'clarify':
                raise Conflict('manuscript_preflight_outside_turn_scope')
        policy = (PermissionSettings.from_stored(frozen['permission_settings'])
                  if frozen.get('permission_settings') else PermissionSettings())
        rules = formal_rules(record['workspace'], policy, scope)
        read_action = next(rule['action'] for rule in reversed(rules)
                           if rule['permission'] == 'read' and rule['pattern'] == '*')
        if read_action == 'deny':
            raise Conflict('manuscript_preflight_outside_turn_scope')
        return row, record

    def call(self, body):
        row, record = self._authority(body)
        pid = row['project_id']
        root = workspace(pid, self.s.config, self.s.store)
        if body.operation == 'check':
            if not body.manuscript or not body.manifest:
                raise ValueError('manuscript_preflight_check_paths_required')
            draft_path = _manuscript_path(root, body.manuscript, ('.md',))
            manifest_path = _manuscript_path(root, body.manifest, ('.json',))
            draft = draft_path.read_bytes()
            manifest = json.loads(manifest_path.read_bytes())
            reference = contract_ref(self.s, pid)
            try:
                # Early drafts may not have published figures yet. Once all
                # declared IDs exist, use the same path/hash binding as the
                # author gate instead of reporting a misleading file-only pass.
                registered = {}
                ids = manifest.get('artifact_ids', []) if isinstance(manifest, dict) else []
                for ident in ids if isinstance(ids, list) else []:
                    if not isinstance(ident, str):
                        registered = None
                        break
                    try:
                        art = self.s.store.artifact(ident, pid)
                    except Missing:
                        registered = None
                        break
                    registered[ident] = (
                        (art.get('source_ref') or {}).get('resource_id'), art['sha256'])
                report = check_figures(
                    root, body.manuscript, draft, manifest,
                    registered=registered,
                    semantic_contract=reference,
                    review_scope={'data_root': self.s.config['data_root'],
                                  'project_id': pid})
            except (ValueError, OSError) as exc:
                error = str(exc)
                result = {'status': 'blocked', 'operation': 'check',
                          'project_id': pid, 'error': error}
                hint = _hint(error)
                if hint:
                    result['next'] = hint
                return result
            return {'status': report.get('status', 'passed'), 'operation': 'check',
                    'project_id': pid, 'report': report,
                    'artifact_bindings_checked': registered is not None}
        if body.operation == 'numeric':
            if not body.manuscript:
                raise ValueError('manuscript_preflight_numeric_path_required')
            reference = contract_ref(self.s, pid)
            if not reference:
                raise ValueError('semantic_contract_not_enrolled')
            report = expected(root, reference)
            contract = json.loads(_checked_path(root, reference['path']).read_bytes())
            round_values = _raw_round_values(root, contract, report)
            draft_path = _manuscript_path(root, body.manuscript, ('.md',))
            draft = draft_path.read_bytes()
            caption = None
            if body.caption is not None:
                caption = _manuscript_path(root, body.caption, ('.md', '.txt')).read_text(encoding='utf-8-sig')
            elif body.manifest is not None:
                manifest_path = _manuscript_path(root, body.manifest, ('.json',))
                manifest = json.loads(manifest_path.read_bytes())
                figures = manifest.get('figures') if isinstance(manifest.get('figures'), list) else []
                captions = [item.get('caption') for item in figures
                            if isinstance(item, dict) and isinstance(item.get('caption'), str)]
                if captions:
                    caption = captions
            if caption is None:
                caption = report['caption']
            result = check_places(report['derived'], draft, round_values, caption)
            return {'status': result['status'], 'operation': 'numeric',
                    'project_id': pid, 'result': result}
        if body.operation == 'status':
            if not body.output:
                raise ValueError('manuscript_preflight_status_output_required')
            _manuscript_output(root, body.output)
            result = panel_render_status(pid, body.output, self.s.config)
            return {'status': result.get('status'), 'operation': 'status',
                    'project_id': pid, 'job': result}
        raise ValueError('manuscript_preflight_operation_invalid')
