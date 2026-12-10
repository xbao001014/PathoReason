"""Research intent routing, separate from model choice and execution authority.

The Agent interprets natural language and supplies an explicit task and observed
assets. This module resolves capabilities and missing inputs deterministically;
it does not guess a task from a disease name, path, or successful tool call.
"""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

TaskType = Literal['mil_classification', 'semantic_segmentation', 'survival',
                   'object_detection', 'instance_segmentation', 'unspecified']
ResearchRoute = Literal['baseline_improvement', 'method_comparison',
                        'clinical_association', 'paper_adaptation']
AssetType = Literal['wsi', 'rgb_images', 'patch_features', 'slide_features',
                    'patient_labels', 'region_polygons', 'semantic_masks',
                    'instance_masks', 'boxes', 'points', 'survival_times',
                    'survival_events', 'subject_mapping']


class ObservedAsset(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    kind: AssetType
    source: str = Field(min_length=1, max_length=4096)
    status: Literal['observed', 'reported', 'missing', 'unknown'] = 'unknown'
    evidence_artifact_ids: list[str] = Field(default_factory=list, max_length=20)
    note: str = Field(default='', max_length=1000)


class ResearchTaskIntent(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    schema_version: Literal['pathoreason.research-task-intent/1'] = 'pathoreason.research-task-intent/1'
    objective: str = Field(min_length=1, max_length=4000)
    task_type: TaskType
    research_route: ResearchRoute = 'baseline_improvement'
    endpoint: str = Field(min_length=1, max_length=500)
    input_unit: Literal['patient', 'slide', 'region', 'pixel', 'object', 'unknown'] = 'unknown'
    evaluation_unit: Literal['patient', 'slide', 'region', 'pixel', 'object', 'unknown'] = 'unknown'
    split_unit: Literal['patient', 'case', 'slide', 'unknown'] = 'patient'
    classes: list[str] = Field(default_factory=list, max_length=128)
    annotation_coverage: Literal['exhaustive', 'partial', 'unknown', 'not_applicable'] = 'unknown'
    assets: list[ObservedAsset] = Field(default_factory=list, max_length=50)
    selection_reason: str = Field(min_length=1, max_length=2000)

    @model_validator(mode='after')
    def coherent(self):
        if len(self.classes) != len(set(self.classes)):
            raise ValueError('duplicate_target_class')
        if self.task_type == 'semantic_segmentation' and self.evaluation_unit == 'object':
            raise ValueError('object_evaluation_requires_instance_or_detection_task')
        if self.task_type == 'mil_classification' and self.evaluation_unit == 'pixel':
            raise ValueError('pixel_evaluation_requires_segmentation_task')
        return self


class ResearchTaskRoute(BaseModel):
    model_config = ConfigDict(extra='forbid')
    schema_version: Literal['pathoreason.research-task-route/1']
    intent: ResearchTaskIntent
    intent_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    workflow: dict
    status: Literal['needs_task_choice','adapter_not_implemented','needs_data','preparation_available']
    adapter: dict | None
    missing_inputs: list[list[AssetType]]
    preparation_checks: list[str] = Field(default_factory=list)
    next_action: str
    execution_authorized: Literal[False] = False
    execution_ready: Literal[False] = False


ADAPTERS = {
    'mil_classification': {
        'title': '患者/切片级 MIL 分类', 'template_family': 'mil-classification',
        'implementation': 'existing_mil_template',
        'metrics': ['AUROC', 'AUPRC', 'balanced_accuracy', 'calibration'],
        'requirements': [('patch_features', 'slide_features'), ('patient_labels',), ('subject_mapping',)],
    },
    'semantic_segmentation': {
        'title': '组织区域语义分割', 'template_family': 'semantic-segmentation',
        'implementation': 'segmentation_adapter',
        'metrics': ['per_class_dice', 'per_class_iou', 'macro_dice', 'annotated_pixel_coverage'],
        'requirements': [('wsi', 'rgb_images'), ('region_polygons', 'semantic_masks'), ('subject_mapping',)],
    },
    'survival': {
        'title': '生存结局研究', 'template_family': None, 'implementation': 'planning_only',
        'metrics': ['c_index', 'time_dependent_auc', 'integrated_brier_score'],
        'requirements': [('survival_times',), ('survival_events',), ('subject_mapping',)],
    },
    'object_detection': {
        'title': '病灶/细胞检出', 'template_family': None, 'implementation': 'planning_only',
        'metrics': ['precision', 'recall', 'average_precision'],
        'requirements': [('wsi', 'rgb_images'), ('boxes', 'points'), ('subject_mapping',)],
    },
    'instance_segmentation': {
        'title': '细胞/病灶实例分割', 'template_family': None, 'implementation': 'planning_only',
        'metrics': ['panoptic_quality', 'instance_dice', 'object_recall'],
        'requirements': [('wsi', 'rgb_images'), ('instance_masks',), ('subject_mapping',)],
    },
}

STAGE_LABELS = {
    'data': '数据与任务定义', 'baseline': '方法实现与基线实验',
    'innovation': '研究改进与比较实验', 'analysis': '分析与验证', 'manuscript': '论文与成果交付',
}


def workflow_definition(route: ResearchRoute) -> dict:
    stages = ['data', 'baseline']
    if route == 'baseline_improvement':
        stages.append('innovation')
    stages += ['analysis', 'manuscript']
    return {'template_id': f'research-{route}/1', 'stages': stages,
            'stage_labels': {s: STAGE_LABELS[s] for s in stages},
            'required_evidence': {s: ('completed_run' if s in ('baseline', 'innovation') else 'artifacts') for s in stages}}


def route_catalog() -> dict:
    return {'schema_version': 'pathoreason.research-task-catalog/1',
            'task_types': {k: {a: b for a, b in v.items() if a != 'requirements'} for k, v in ADAPTERS.items()},
            'research_routes': ['baseline_improvement', 'method_comparison', 'clinical_association', 'paper_adaptation'],
            'authority': 'Routing proposes a typed research task. It does not authorize or launch training.'}


def resolve_research_task(intent: ResearchTaskIntent | dict) -> dict:
    intent = intent if isinstance(intent, ResearchTaskIntent) else ResearchTaskIntent.model_validate(intent)
    raw = intent.model_dump(mode='json')
    fingerprint = hashlib.sha256(json.dumps(raw, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    base = {'schema_version': 'pathoreason.research-task-route/1', 'intent': raw,
            'intent_sha256': fingerprint, 'workflow': workflow_definition(intent.research_route),
            'execution_authorized': False, 'execution_ready': False}
    if intent.task_type == 'unspecified':
        return {**base, 'status': 'needs_task_choice', 'adapter': None, 'missing_inputs': [],
                'next_action': 'Clarify whether the expected output is a patient/slide label, a pixel mask, objects, or a time-to-event estimate.'}
    adapter = ADAPTERS[intent.task_type]
    observed = {a.kind for a in intent.assets if a.status == 'observed'}
    missing = [list(alternatives) for alternatives in adapter['requirements'] if not observed.intersection(alternatives)]
    checks = []
    if intent.task_type == 'semantic_segmentation':
        checks += ['image_polygon_coordinate_alignment', 'class_mapping_and_overlap_policy', 'patient_grouped_split']
        if intent.annotation_coverage != 'exhaustive':
            checks.append('ignore_unannotated_pixels')
        if len(intent.classes) < 2:
            checks.append('confirm_target_class_mapping')
    elif intent.task_type == 'mil_classification':
        checks += ['patient_label_definition', 'patient_grouped_split', 'feature_source_and_row_alignment']
    elif intent.task_type == 'survival':
        checks += ['time_origin_and_event_coding', 'censoring_and_followup_coverage']
    if adapter['implementation'] == 'planning_only':
        status = 'adapter_not_implemented'
        action = 'Prepare the research design and implement a task-specific execution adapter; do not substitute a MIL classifier.'
    elif missing:
        status = 'needs_data'
        action = 'Inspect the missing input groups; reported or unknown assets are not verified inputs.'
    else:
        status = 'preparation_available'
        action = 'Prepare the task-local dataset, implementation and checks using the selected adapter; obtain execution readiness from the training service.'
    return {**base, 'status': status, 'adapter': {k: v for k, v in adapter.items() if k != 'requirements'},
            'missing_inputs': missing, 'preparation_checks': checks, 'next_action': action}


def profile_stages(workflow: dict | None, legacy: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Read a frozen opt-in definition; legacy workflows retain their old stages."""
    profile = (workflow or {}).get('research_profile')
    if not profile:
        return list(legacy)
    intent = ResearchTaskIntent.model_validate(profile['intent'])
    checked = resolve_research_task(intent)
    if profile.get('intent_sha256') != checked['intent_sha256']:
        raise ValueError('research_task_intent_changed')
    expected = workflow_definition(intent.research_route)
    if profile.get('workflow') != expected:
        raise ValueError('research_workflow_definition_changed')
    return [(s, expected['stage_labels'][s]) for s in expected['stages']]


def task_context(workflow: dict) -> dict | None:
    """Carry the selected question and rationale without copying asset inventories."""
    profile=workflow.get('research_profile')
    if not profile:return None
    return {'task_id':workflow.get('research_task_id'),'intent_sha256':profile['intent_sha256'],
            **{k:v for k,v in profile['intent'].items() if k not in ('assets','schema_version')}}
