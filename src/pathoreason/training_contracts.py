"""Experiment-owned compute contracts. Never share a conversation allowance."""
from .experiment_presentation import ExperimentPresentation
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator
from .contracts import Identifier

class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True,allow_inf_nan=False,strict=True)

class TrainingBudget(Strict):
    max_wall_seconds:float=Field(gt=0,le=30*86400)
    max_gpu_seconds:float=Field(ge=0,le=30*86400)
    max_unit_seconds:float=Field(gt=0,le=7*86400)
    max_attempts_per_unit:int=Field(ge=1,le=10)
    @model_validator(mode='after')
    def bounds(self):
        if self.max_unit_seconds>self.max_wall_seconds:raise ValueError('unit_limit_exceeds_experiment_limit')
        return self

class TrainingInput(Strict):
    id:Identifier
    path:str=Field(min_length=1,max_length=4096)
    sha256:str=Field(pattern=r'^[a-f0-9]{64}$')
    role:Literal['development','sealed']
    subject_id:str=Field(min_length=1,max_length=160)
    prior_test_exposures:int|None=Field(default=None,ge=0)

class TrainingUnit(Strict):
    id:Identifier
    label:str=Field(min_length=1,max_length=160)
    phase:Literal['fit','evaluate']='fit'
    entrypoint:str=Field(min_length=1,max_length=300)
    args:list[str]=Field(default_factory=list,max_length=100)
    input_ids:list[Identifier]=Field(default_factory=list,max_length=100000)
    split_input_id:Identifier|None=None
    pilot_samples:list[Identifier]|None=None
    depends_on:list[Identifier]=Field(default_factory=list,max_length=1000)
    parameters:dict=Field(default_factory=dict)
    output_files:list[str]=Field(min_length=1,max_length=100)

class GpuExecutionProfile(Strict):
    precision:Literal['fp32','bf16']='fp32'
    cpu_prefetch:int=Field(default=0,ge=0,le=4)
    gpu_prefetch:int=Field(default=0,ge=0,le=2)

class GpuPilotSpec(Strict):
    parent_experiment_id:Identifier
    parent_plan_digest:str=Field(pattern=r'^[a-f0-9]{64}$')
    profiles:list[GpuExecutionProfile]=Field(min_length=2,max_length=8)
    sample_bags:int=Field(default=4,ge=2,le=16)
    repeats:int=Field(default=2,ge=2,le=4)
    warmup_steps:int=Field(default=1,ge=1,le=4)
    measured_steps:int=Field(default=4,ge=2,le=16)
    max_loss_relative_error:float=Field(default=0.02,gt=0,le=0.1)
    max_gradient_relative_error:float=Field(default=0.05,gt=0,le=0.2)
    min_speedup:float=Field(default=1.05,ge=1.0,le=2.0)
    min_vram_headroom:float=Field(default=0.15,ge=0.05,le=0.5)
    @model_validator(mode='after')
    def baseline(self):
        if self.measured_steps<self.sample_bags:raise ValueError('gpu_pilot_must_measure_each_sample')
        if self.profiles[0]!=GpuExecutionProfile():raise ValueError('gpu_pilot_fp32_baseline_required')
        if len({(x.precision,x.cpu_prefetch,x.gpu_prefetch) for x in self.profiles})!=len(self.profiles):raise ValueError('gpu_pilot_duplicate_profile')
        return self

class TrainingPlan(Strict):
    title:str=Field(min_length=1,max_length=160)
    task_id:Identifier
    snapshot_id:str=Field(pattern=r'^[a-f0-9]{64}$')
    environment_id:str=Field(pattern=r'^[a-f0-9]{64}$')
    protocol:str=Field(min_length=1,max_length=4000)
    evaluation:Literal['development_only','previously_exposed','independent_holdout']='development_only'
    input_verification:Literal['sha256_each_use','sha256_per_run','sha256_cached']='sha256_each_use'
    inputs:list[TrainingInput]=Field(default_factory=list,max_length=100000)
    units:list[TrainingUnit]=Field(min_length=1,max_length=1000)
    memory_gib:int=Field(default=16,ge=1,le=512)
    gpu_uuid:str|None=Field(default=None,pattern=r'^GPU-[a-fA-F0-9-]{36}$')
    proposed_budget:TrainingBudget|None=None
    purpose:Literal['formal','gpu_pilot']='formal'
    gpu_pilot:GpuPilotSpec|None=None
    execution_profiles:dict[str,GpuExecutionProfile]|None=None
    @model_validator(mode='after')
    def coherent(self):
        files={f.id:f for f in self.inputs}
        if self.purpose=='gpu_pilot' and (self.gpu_pilot is None or not self.gpu_uuid or self.evaluation!='development_only' or any(u.phase!='fit' for u in self.units)):
            raise ValueError('gpu_pilot_requires_cuda_development_fit')
        if self.purpose=='formal' and self.gpu_pilot is not None:raise ValueError('gpu_pilot_spec_on_formal_plan')
        if self.purpose=='gpu_pilot' and (self.execution_profiles is not None or any(u.entrypoint!='gpu_pilot_runner.py' or u.output_files!=['gpu-pilot.json'] or u.depends_on for u in self.units)):
            raise ValueError('gpu_pilot_bounded_entrypoint_required')
        if self.execution_profiles is not None and set(self.execution_profiles)!={u.id for u in self.units if u.phase=='fit'}:raise ValueError('execution_profile_matrix_mismatch')
        if len(files)!=len(self.inputs) or len({u.id for u in self.units})!=len(self.units):raise ValueError('duplicate_training_identity')
        if not any(u.phase=='fit' for u in self.units):raise ValueError('fit_matrix_required')
        for unit in self.units:
            if set(unit.input_ids)-files.keys():raise ValueError('unit_input_not_registered')
            if unit.split_input_id is not None and unit.split_input_id not in unit.input_ids:raise ValueError('training_split_input_not_bound')
            if unit.phase=='fit' and any(files[i].role=='sealed' for i in unit.input_ids):raise ValueError('sealed_input_in_fit')
            if unit.phase=='evaluate' and self.evaluation=='development_only':raise ValueError('test_evaluation_not_in_scope')
        done=set()
        # A declared topological order is deterministic and keeps all fits before evaluation.
        for unit in sorted(self.units,key=lambda u:u.phase=='evaluate'):
            if set(unit.depends_on)-done:raise ValueError('training_dependency_must_precede_unit')
            done.add(unit.id)
        subjects={}
        for f in self.inputs:
            if f.subject_id in subjects and subjects[f.subject_id]!=f.role:raise ValueError('subject_in_development_and_test')
            subjects[f.subject_id]=f.role
            if f.role=='sealed' and self.evaluation=='independent_holdout' and f.prior_test_exposures!=0:raise ValueError('independent_holdout_requires_known_zero_exposure')
        return self

class TrainingAuditQuery(Strict):
    run_id:Identifier|None=None
    unit_id:Identifier|None=None
    source_file:str|None=Field(default=None,max_length=300)
    audit_offset:int=Field(default=0,ge=0)
    audit_limit:int=Field(default=10,ge=1,le=25)

class TrainingToolInput(TrainingAuditQuery):
    turn_id:Identifier
    grant:str=Field(min_length=1,max_length=128)
    operation:Literal['list','inspect','audit','environment','prepare','repair','pilot_prepare','pilot_freeze','launch','stop','retry']
    idempotency_key:Identifier|None=None
    experiment_id:Identifier|None=None
    expected_revision:int|None=Field(default=None,ge=1)
    python:str|None=None
    extra_paths:list[str]=Field(default_factory=list,max_length=10)
    plan:TrainingPlan|None=None
    plan_path:str|None=Field(default=None,max_length=4096)
    snapshot_id:str|None=Field(default=None,pattern=r'^[a-f0-9]{64}$')
    include_plan:bool=False
    reason:str|None=Field(default=None,max_length=2000)

class TrainingExecutionSettings(Strict):
    gpu_uuid:str|None=Field(pattern=r'^GPU-[a-fA-F0-9-]{36}$')
    gpu_selection_revision:int=Field(ge=0)
    input_verification:Literal['sha256_each_use','sha256_per_run','sha256_cached']

class TrainingDecision(Strict):
    expected_revision:int=Field(ge=1)
    request_key:Identifier
    action:Literal['authorize','budget','stop','resume','cancel']
    budget:TrainingBudget|None=None
    acknowledge_unknown:bool=False
    execution:TrainingExecutionSettings|None=None

class TrainingAttemptWindow(Strict):
    id:str
    number:int=Field(ge=1)
    approved_revision:int=Field(ge=1)
    approved_at:float
    plan_digest:str

class TrainingView(Strict):
    planning:dict|None=Field(default=None,exclude_if=lambda value:value is None)
    research_binding:dict|None=Field(default=None,exclude_if=lambda value:value is None)
    presentation:ExperimentPresentation|None=None
    id:str
    project_id:str
    conversation_id:str
    revision:int
    plan:TrainingPlan
    plan_digest:str
    scope_digest:str
    status:str
    authorized:bool
    budget:TrainingBudget|None=None
    attempt_window:TrainingAttemptWindow|None=None
    used_wall_seconds:float
    used_gpu_seconds:float
    attempts:list[dict]
    events:list[dict]
    run_id:str|None=None
    error:str|None=None
    approval_ready:bool=True
    input_preflight:dict|None=None
    gpu_pilot_status:dict|None=None
    scientific_approval:Literal[False]=False
