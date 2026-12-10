"""Public research records. Scientific assessments never grant execution authority."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .contracts import Identifier


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)


Assessment = Literal['not_assessed','preliminary_support','not_supported','indeterminate','needs_confirmation']
EvidenceState = Literal['unverified','verified','missing','changed','comparison_mismatch']
ExecutionState = Literal['draft','registered','queued','running','waiting_resource','stopping','completed','failed','stopped','paused','cancelled','budget_exhausted','needs_reconciliation','unknown']


class GraphRef(Record):
    kind: Literal['node','round','experiment','run','attempt','artifact']
    id: Identifier
    revision: int | None = Field(default=None, ge=1)
    sha256: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')


class Hypothesis(Record):
    kind: Literal['hypothesis'] = 'hypothesis'
    observation: str = Field(min_length=1,max_length=2000)
    explanation: str = Field(min_length=1,max_length=2000)
    competing_explanations: list[str] = Field(min_length=1,max_length=8)
    discriminating_question: str = Field(min_length=1,max_length=1200)


class ControlBinding(Record):
    experiment: GraphRef
    unit_ids: list[Identifier] = Field(min_length=1,max_length=1000)


class Candidate(Record):
    kind: Literal['plan'] = 'plan'
    baseline_relevance: str = Field(min_length=1,max_length=1500)
    differences: str = Field(min_length=1,max_length=1500)
    method_kind: Literal['routine_optimization','known_mechanism_adaptation','mechanism_hypothesis']
    parent_model: ControlBinding
    changed: list[str] = Field(min_length=1,max_length=12)
    fixed: list[str] = Field(min_length=1,max_length=12)
    controls: list[str] = Field(min_length=1,max_length=12)
    readouts: list[str] = Field(min_length=1,max_length=12)
    expected_seconds: float = Field(gt=0,le=30*86400)
    stop_conditions: list[str] = Field(min_length=1,max_length=8)


class Review(Record):
    kind: Literal['review'] = 'review'
    observations: list[str] = Field(min_length=1,max_length=12)
    evidence_validity: Literal['valid','engineering_failure','measurement_failure','comparison_mismatch','incomplete']
    hypothesis_change: str = Field(min_length=1,max_length=1500)
    missing_controls: list[str] = Field(default_factory=list,max_length=12)
    next_questions: list[str] = Field(min_length=1,max_length=8)
    claim_scope: Literal['configuration','method_effect','mechanism'] = 'configuration'
    attribution: Literal['none','seed_noise','method_effect','mechanism'] = 'none'
    matched_controls: list[ControlBinding] = Field(default_factory=list,max_length=12)


class DeferredOption(Record):
    node: GraphRef
    reason: str = Field(min_length=1,max_length=1000)


class Decision(Record):
    kind: Literal['decision'] = 'decision'
    selected: GraphRef
    action: Literal['deepen','add_control','repair_measurement','confirm','backtrack','explore']
    baseline_relevance: str = Field(min_length=1,max_length=1500)
    expected_information: str = Field(min_length=1,max_length=1500)
    expected_seconds: float = Field(gt=0,le=30*86400)
    deferred: list[DeferredOption] = Field(default_factory=list,max_length=12)


class Knowledge(Record):
    kind: Literal['knowledge'] = 'knowledge'
    level: Literal['experiment','branch','cumulative']
    statement: str = Field(min_length=1,max_length=2000)
    category: Literal['observation','implementation_issue','comparison_limit','mechanism_hypothesis']
    applicability: str = Field(min_length=1,max_length=2000)
    supersedes: GraphRef | None = None


Content = Annotated[Hypothesis | Candidate | Review | Decision | Knowledge, Field(discriminator='kind')]


class NodeWrite(Record):
    id: Identifier | None = None
    expected_revision: int = Field(default=0,ge=0)
    title: str = Field(min_length=1,max_length=200)
    public_summary: str = Field(min_length=1,max_length=2000)
    parent: GraphRef | None = None
    source_refs: list[GraphRef] = Field(min_length=1,max_length=24)
    content: Content
    assessment: Assessment = 'not_assessed'
    limitations: list[str] = Field(default_factory=list,max_length=12)
    disposition: Literal['open','deferred','closed'] = 'open'
    proposal_artifact_ids: list[Identifier] = Field(default_factory=list,max_length=12,exclude_if=lambda value:not value)

    @model_validator(mode='after')
    def constraints(self):
        if self.proposal_artifact_ids and not isinstance(self.content,Candidate):raise ValueError('graph_proposal_binding_requires_plan')
        if (self.id is None)!=(self.expected_revision==0):raise ValueError('graph_node_identity_revision_required')
        if self.assessment!='not_assessed' and not self.limitations:raise ValueError('graph_assessment_limitations_required')
        if any(not value.strip() or len(value)>2000 for value in self.limitations):raise ValueError('graph_invalid_limitations')
        if isinstance(self.content,Review) and self.content.evidence_validity!='valid' and self.assessment in ('preliminary_support','not_supported'):
            raise ValueError('graph_invalid_evidence_requires_uncertainty')
        return self


class EdgeWrite(Record):
    source: GraphRef
    target: GraphRef
    relation: Literal['supports','questions','reuses','needs_evidence','selects','revises']
    public_summary: str = Field(min_length=1,max_length=1000)
    source_refs: list[GraphRef] = Field(min_length=1,max_length=24)


class GraphMutation(Record):
    expected_graph_revision: int = Field(ge=0)
    node: NodeWrite | None = None
    edge: EdgeWrite | None = None

    @model_validator(mode='after')
    def one(self):
        if (self.node is None)==(self.edge is None):raise ValueError('graph_one_mutation_required')
        return self


class GraphNode(Record):
    id: str
    loop_id: str
    project_id: str
    type: Literal['baseline','hypothesis','plan','experiment','review','decision','knowledge']
    revision: int
    title: str
    public_summary: str
    parent_id: str | None = None
    parent_known: bool = True
    source_refs: list[GraphRef] = Field(default_factory=list)
    execution_state: ExecutionState = 'unknown'
    evidence_state: EvidenceState = 'unverified'
    assessment: Assessment = 'not_assessed'
    assessment_by: str | None = None
    limitations: list[str] = Field(default_factory=list)
    disposition: Literal['open','deferred','closed'] = 'open'
    content: dict = Field(default_factory=dict)
    facts: dict = Field(default_factory=dict)
    created_by: dict
    created_at: str
    updated_at: str
    origin: Literal['host_projection','agent']


class GraphEdge(Record):
    id: str
    revision: int
    loop_id: str
    source_id: str
    source_revision: int
    target_id: str
    target_revision: int
    relation: str
    public_summary: str
    source_refs: list[GraphRef]
    origin: Literal['host_projection','agent']
    created_by: dict = Field(default_factory=dict)
    created_at: str


class GraphSnapshot(Record):
    schema_version: Literal['pathoreason.research-graph/1'] = 'pathoreason.research-graph/1'
    loop_id: str
    project_id: str
    graph_revision: int
    loop_state: str
    loop_reason: str | None = None
    strategy: str = 'legacy'
    baseline_node_id: str
    current_node_id: str | None = None
    best_node_id: str | None = None
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    scientific_approval: Literal[False] = False


class GraphChanges(Record):
    loop_id: str
    after: int
    graph_revision: int
    changes: list[dict]
    reset_required: bool = False
    has_more: bool = False
    meta: dict = Field(default_factory=dict)
