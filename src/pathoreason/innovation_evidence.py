"""Offline deliverable checks, never scientific verification or execution authority."""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,model_validator

Cell=Literal['domain_architecture','domain_training_evaluation','ml_architecture','ml_training_evaluation']
FAIRNESS={'split_features','sampling','capacity','initialization','optimizer','schedule_stopping',
          'selection_metric','seeds_repeats','search_opportunities','execution_precision'}

class Record(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True,allow_inf_nan=False)

class Source(Record):
    id:str=Field(min_length=1)
    location:str=Field(min_length=1)
    kind:Literal['primary_paper','official_code','implementation','raw_result','receipt','secondary']
    access:Literal['unread','search_excerpt','abstract','full_text','code','raw']
    locator:str|None=None
    reading_receipt:str|None=None
    applicable_conditions:list[str]=Field(min_length=1)
    counterevidence:list[str]
    unverified:list[str]
    @model_validator(mode='after')
    def actual_reading(self):
        if self.access in {'full_text','code','raw'} and (not self.locator or not self.reading_receipt):
            raise ValueError('reading_locator_and_receipt_required')
        return self

class Query(Record):
    text:str=Field(min_length=1)
    date:str=Field(min_length=1)
    receipt:str=Field(min_length=1)

class Coverage(Record):
    cell:Cell
    queries:list[Query]
    source_ids:list[str]
    synthesis:str=Field(min_length=1)
    contradictions:list[str]
    unverified:list[str]
    status:Literal['covered','unresolved']
    gap_reason:str|None=None

class Observation(Record):
    id:str=Field(min_length=1)
    statement:str=Field(min_length=1)
    source_ids:list[str]=Field(min_length=1)

class Hypothesis(Record):
    id:str=Field(min_length=1)
    statement:str=Field(min_length=1)
    observation_ids:list[str]=Field(min_length=1)
    competing_ids:list[str]=Field(min_length=1)
    missing_evidence:list[str]=Field(min_length=1)
    discriminator:str=Field(min_length=1)

class Claim(Record):
    id:str=Field(min_length=1)
    text:str=Field(min_length=1)
    level:Literal['observation','mechanism','causal','global_optimum']
    status:Literal['observed','hypothesis','supported','inconclusive']
    design:Literal['single_split','finite_search','retention_probe','resource_pilot','discriminating_control','causal_identification','proof']
    source_ids:list[str]=Field(min_length=1)
    requires_full_text:bool=False
    limitations:list[str]=Field(min_length=1)
    @model_validator(mode='after')
    def inference_boundary(self):
        if self.level!='observation' and self.status in {'supported','observed'}:
            allowed={'mechanism':{'discriminating_control','causal_identification','proof'},
                     'causal':{'causal_identification'},'global_optimum':{'proof'}}
            if self.design not in allowed[self.level]:raise ValueError('unsupported_generalization')
        return self

class Assessment(Record):
    rating:Literal['low','medium','high','unknown']
    basis:str=Field(min_length=1)

class Priority(Record):
    evidence:Assessment
    substantive_difference:Assessment
    falsifiability:Assessment
    data_availability:Assessment
    information_value:Assessment
    cost:Assessment

class Condition(Record):
    title:str=Field(min_length=1)
    question:str=Field(min_length=1)
    criterion:str=Field(min_length=1)

class Readout(Record):
    name:str=Field(min_length=1)
    definition:str=Field(min_length=1)
    source_ref:str=Field(min_length=1)
    interpretation_limit:str=Field(min_length=1)

class Experiment(Record):
    change:str=Field(min_length=1)
    fixed:list[str]=Field(min_length=1)
    expected_mechanism:str=Field(min_length=1)
    competing_ids:list[str]=Field(min_length=1)
    controls:list[Condition]=Field(min_length=1)
    readouts:list[Readout]=Field(min_length=1)
    success:list[str]=Field(min_length=1)
    negative:list[str]=Field(min_length=1)
    inconclusive:list[str]=Field(min_length=1)
    cost_basis_refs:list[str]=Field(min_length=1)
    cost_estimate:str=Field(min_length=1)
    stopping_conditions:list[str]=Field(min_length=1)

class Fairness(Record):
    dimension:str
    baseline:str=Field(min_length=1)
    candidate:str=Field(min_length=1)
    status:Literal['matched','different','unknown']
    source_ids:list[str]
    consequence_and_action:str=Field(min_length=1)

class MethodCheck(Record):
    parameter:str=Field(min_length=1)
    equation:str=Field(min_length=1)
    domain_and_normalization:str=Field(min_length=1)
    limit_and_direction:str=Field(min_length=1)
    implementation_source_id:str
    independent_check_ref:str|None=None
    status:Literal['checked','unresolved']

class Candidate(Record):
    proposal_id:str=Field(min_length=1)
    proposal_revision:str=Field(min_length=1)
    hypothesis_id:str
    mechanism_family:str=Field(min_length=1)
    novelty:Literal['routine','task_adaptation','mechanism_hypothesis']
    closest_source_ids:list[str]
    substantive_difference:str=Field(min_length=1)
    priority:Priority
    experiment:Experiment
    fairness:list[Fairness]
    parameterized_mechanism:bool
    method_checks:list[MethodCheck]

class Update(Record):
    hypothesis_id:str
    previous_status:str=Field(min_length=1)
    revised_status:str=Field(min_length=1)
    evidence_and_remaining_uncertainty:str=Field(min_length=1)

class Review(Record):
    receipt_source_id:str
    original_question:str=Field(min_length=1)
    observation_ids:list[str]=Field(min_length=1)
    missing_units_and_failures:list[str]
    hypothesis_updates:list[Update]=Field(min_length=1)
    action:Literal['continue','revise','park','stop']
    next_question:str=Field(min_length=1)
    next_discriminator:str=Field(min_length=1)
    scope_status:Literal['unchanged','requires_review']
    budget_reference:str=Field(min_length=1)
    stopping_reason:str=Field(min_length=1)

class InnovationEvidence(Record):
    schema_version:Literal['pathoreason.innovation-evidence/1']
    task_id:str=Field(min_length=1)
    revision:str=Field(min_length=1)
    mode:Literal['ideation','selected_candidate_review','receipt_review']
    frozen_context_refs:list[str]=Field(min_length=1)
    preserved_selected_proposal_ids:list[str]
    sources:list[Source]
    coverage:list[Coverage]
    observations:list[Observation]
    hypotheses:list[Hypothesis]
    claims:list[Claim]
    candidates:list[Candidate]
    diversity_or_no_candidate_reason:str|None=None
    reviews:list[Review]
    @model_validator(mode='after')
    def references_and_completeness(self):
        def unique(items,key):
            result={getattr(x,key):x for x in items}
            if len(result)!=len(items):raise ValueError('duplicate_identity:'+key)
            return result
        sources=unique(self.sources,'id');observations=unique(self.observations,'id');hypotheses=unique(self.hypotheses,'id')
        candidates=unique(self.candidates,'proposal_id');unique(self.claims,'id');cells=unique(self.coverage,'cell')
        if set(cells)!={'domain_architecture','domain_training_evaluation','ml_architecture','ml_training_evaluation'}:raise ValueError('four_review_cells_required')
        def refs(ids,allowed):
            if set(ids)-allowed.keys():raise ValueError('unresolved_reference:'+','.join(sorted(set(ids)-allowed.keys())))
        for cell in self.coverage:
            refs(cell.source_ids,sources)
            if cell.status=='covered' and (not cell.queries or not any(sources[x].kind in {'primary_paper','official_code'} and sources[x].access in {'full_text','code'} for x in cell.source_ids)):
                raise ValueError('coverage_requires_primary_reading')
            if cell.status=='unresolved' and not cell.gap_reason:raise ValueError('coverage_gap_reason_required')
        for o in self.observations:refs(o.source_ids,sources)
        for h in self.hypotheses:
            refs(h.observation_ids,observations);refs(h.competing_ids,hypotheses)
            if h.id in h.competing_ids:raise ValueError('hypothesis_cannot_compete_with_itself')
        for claim in self.claims:
            refs(claim.source_ids,sources)
            if claim.requires_full_text and any(sources[x].access not in {'full_text','code','raw'} for x in claim.source_ids):raise ValueError('summary_is_not_full_text_verification')
        if self.candidates and len(hypotheses)<2:raise ValueError('competing_hypotheses_before_candidates')
        for c in self.candidates:
            refs([c.hypothesis_id,*c.experiment.competing_ids],hypotheses);refs(c.closest_source_ids,sources)
            refs(c.experiment.cost_basis_refs,sources)
            refs([r.source_ref for r in c.experiment.readouts],sources)
            if c.hypothesis_id in c.experiment.competing_ids:raise ValueError('candidate_requires_alternative_explanation')
            dims=unique(c.fairness,'dimension')
            if set(dims)!=FAIRNESS:raise ValueError('fairness_dimensions_required')
            for f in c.fairness:
                refs(f.source_ids,sources)
                if f.status!='unknown' and not f.source_ids:raise ValueError('fairness_evidence_required')
            if c.parameterized_mechanism and not c.method_checks:raise ValueError('parameter_law_check_required')
            for m in c.method_checks:
                refs([m.implementation_source_id],sources)
                if m.independent_check_ref:refs([m.independent_check_ref],sources)
                if m.status=='checked' and (not m.independent_check_ref or sources[m.implementation_source_id].access!='code'):raise ValueError('method_check_evidence_required')
        if (not self.candidates or (self.mode=='ideation' and len({c.mechanism_family for c in self.candidates})<2)) and not self.diversity_or_no_candidate_reason:raise ValueError('diversity_or_no_candidate_reason_required')
        if self.mode!='ideation' and set(self.preserved_selected_proposal_ids)-candidates.keys():raise ValueError('selected_candidate_must_be_preserved')
        if self.mode=='receipt_review' and not self.reviews:raise ValueError('receipt_review_required')
        for r in self.reviews:
            refs([r.receipt_source_id],sources);refs(r.observation_ids,observations)
            if sources[r.receipt_source_id].kind!='receipt':raise ValueError('review_requires_actual_receipt_reference')
            for u in r.hypothesis_updates:refs([u.hypothesis_id],hypotheses)
        return self


def check_evidence(raw,proposals=()):
    """Check declarations and referential consistency; do not authenticate sources."""
    evidence=InnovationEvidence.model_validate(raw)
    from .research_workbench import InnovationProposal
    warnings=[]
    for proposal in proposals:
        p=InnovationProposal.model_validate(proposal)
        bound=next((c for c in evidence.candidates if c.proposal_id==p.proposal_id),None)
        if p.task_id!=evidence.task_id or bound is None or bound.proposal_revision!=p.revision:raise ValueError('proposal_evidence_binding_mismatch')
    warnings.extend('coverage_unresolved:'+c.cell for c in evidence.coverage if c.status=='unresolved')
    for c in evidence.candidates:
        warnings.extend('fairness_'+f.status+':'+c.proposal_id+':'+f.dimension for f in c.fairness if f.status!='matched')
        if not c.closest_source_ids:warnings.append('closest_prior_work_unresolved:'+c.proposal_id)
        if any(m.status=='unresolved' for m in c.method_checks):warnings.append('method_check_unresolved:'+c.proposal_id)
    return {'schema':'innovation-evidence-check/1','structural_checks_passed':True,'warnings':warnings,
            'sources_authenticated':False,'scientific_validity_verified':False,'execution_authorized':False}
