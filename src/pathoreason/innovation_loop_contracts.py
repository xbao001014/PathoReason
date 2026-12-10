"""Explicit user delegation, separate from Agent-authored experiment plans."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .contracts import Identifier
from .reasoning import ReasoningEffort
from .research_graph_contracts import GraphMutation,GraphRef


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)


class LoopMetric(Record):
    name: str = Field(default='macro_auc', min_length=1, max_length=80)
    path: list[str] = Field(default_factory=lambda: ['best_val_macro_auc'], min_length=1, max_length=8)
    file: str = Field(default='metrics.json', min_length=1, max_length=200)
    direction: Literal['maximize', 'minimize'] = 'maximize'
    target: float | None = None
    improvement: float | None = Field(default=None, gt=0)

    @model_validator(mode='after')
    def unambiguous(self):
        if self.target is not None and self.improvement is not None:
            raise ValueError('innovation_loop_target_or_improvement')
        if any(not p or len(p)>100 for p in self.path):
            raise ValueError('innovation_loop_invalid_metric_path')
        return self


class LoopStart(Record):
    provider_id:str|None=None
    selection_revision:int|None=Field(default=None,ge=0,strict=True)
    request_key: Identifier
    baseline_experiment_id: Identifier
    baseline_unit_ids: list[Identifier] = Field(min_length=1, max_length=1000)
    max_seconds: float = Field(gt=0, le=30*86400)
    minimum_rounds: int = Field(default=1, ge=1, le=1000, description='Minimum executed and reviewed rounds before Agent completion; deadline and user stop still apply.')
    metric: LoopMetric = Field(default_factory=LoopMetric)
    suggestions: str = Field(default='', max_length=4000)
    direction_constraint: str = Field(default='', max_length=2000)
    model: str = Field(default='deepseek-v4-pro', min_length=1, max_length=100)
    reasoning_effort: ReasoningEffort | None = None
    output_limit_tokens: int | None = Field(default=None, ge=1, le=65536)
    research_strategy: Literal['graph','legacy'] = 'graph'


class LoopControl(Record):
    provider_id:str|None=None
    selection_revision:int|None=Field(default=None,ge=0,strict=True)
    request_key: Identifier
    expected_revision: int = Field(ge=1)
    action: Literal['pause', 'resume', 'finish', 'cancel', 'extend', 'revise']
    additional_seconds: float | None = Field(default=None, gt=0, le=30*86400)
    target: float | None = None
    improvement: float | None = Field(default=None, gt=0)
    suggestions: str | None = Field(default=None, max_length=4000)
    direction_constraint: str | None = Field(default=None, max_length=2000)
    model: str | None = Field(default=None,min_length=1,max_length=100)
    reasoning_effort: ReasoningEffort | None = None
    output_limit_tokens: int | None = Field(default=None,ge=1,le=65536)

    @model_validator(mode='after')
    def extension(self):
        if (self.action == 'extend' and self.additional_seconds is None
                or self.additional_seconds is not None and self.action not in ('extend','resume')):
            raise ValueError('innovation_loop_extension_required')
        edits={'target','improvement','suggestions','direction_constraint'} & self.model_fields_set
        if (self.action=='revise')!=bool(edits):raise ValueError('innovation_loop_revision_fields_required')
        if self.target is not None and self.improvement is not None:raise ValueError('innovation_loop_target_or_improvement')
        if self.action!='resume' and any(getattr(self,k) is not None for k in ('model','reasoning_effort','output_limit_tokens')):
            raise ValueError('innovation_loop_model_settings_require_resume')
        return self


class LoopAdvance(Record):
    request_key: Identifier
    expected_revision: int = Field(ge=1)
    expected_workflow_revision: int = Field(ge=1)
    expected_goal_revision: int = Field(ge=1)


class LoopNextStep(Record):
    workflow_revision: int
    goal_revision: int
    can_advance: bool
    blocker: str | None = None
    reviewed_rounds: int
    completed_fit_units: int
    unreviewed_experiments: int


class LoopTool(Record):
    turn_id: Identifier
    grant: str = Field(min_length=1, max_length=128)
    operation: Literal['inspect', 'propose', 'execute', 'review', 'graph_inspect', 'graph_update', 'planning_inspect', 'planning_draft']
    graph_scope: Literal['project','loop'] | None = Field(default=None,exclude_if=lambda value:value is None)
    idempotency_key: Identifier | None = None
    experiment_id: Identifier | None = None
    expected_revision: int | None = Field(default=None, ge=1, description='Current concrete experiment revision from training inspect; not the loop or goal revision.')
    hypothesis: str = Field(default='', max_length=2000)
    rationale: str = Field(default='', max_length=3000)
    parent_round_id: Identifier | None = None
    conclusion: str = Field(default='', max_length=3000)
    next_action: str = Field(default='', max_length=2000)
    confirmation: bool = False
    comparison_unit_ids: list[Identifier] = Field(default_factory=list, max_length=1000, description='Fit units of one candidate across its seeds/folds; exclude control models and other hyperparameter candidates.')
    graph: GraphMutation | None = None
    graph_plan: GraphRef | None = None
    graph_decision: GraphRef | None = None
    graph_review: GraphRef | None = None


class LoopView(Record):
    schema_version: Literal['pathoreason.innovation-loop/1'] = 'pathoreason.innovation-loop/1'
    id: str
    project_id: str
    conversation_id: str
    revision: int
    state: Literal['active', 'pausing', 'paused', 'finishing', 'blocked', 'waiting_input',
                   'completed', 'target_met', 'time_exhausted', 'cancelled']
    reason: str | None = None
    goal_id: str | None = None
    max_seconds: float
    minimum_rounds: int = 1
    used_seconds: float
    remaining_seconds: float
    baseline: dict
    metric: LoopMetric
    suggestions: str
    direction_constraint: str
    best_result: dict | None = None
    rounds: list[dict] = Field(default_factory=list)
    events: list[dict] = Field(default_factory=list)
    project_allowance: dict = Field(default_factory=dict)
    next_step: LoopNextStep | None = None
    scientific_approval: Literal[False] = False


class LoopBaseline(Record):
    key: str
    experiment_id: str
    unit_ids: list[str]
    title: str
    model: str
    mean: float
    metric: LoopMetric
