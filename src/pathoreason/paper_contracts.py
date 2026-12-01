"""Paper-guided preparation: source claims, adaptation and user decisions are distinct."""
from __future__ import annotations

import re
from typing import Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator
from .contracts import Identifier, Digest

ASPECTS = ('question', 'cohort', 'eligibility', 'unit', 'modalities', 'endpoint',
           'steps', 'methods', 'comparators', 'split', 'validation', 'interpretation', 'limitations')
Aspect = Literal['question','cohort','eligibility','unit','modalities','endpoint',
                 'steps','methods','comparators','split','validation','interpretation','limitations']

class PaperModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

class PaperReference(PaperModel):
    kind: Literal['link','pdf']
    locator: str = Field(default='', max_length=2000)
    filename: str = Field(default='', max_length=240)
    sha256: Digest | None = None

    @model_validator(mode='after')
    def valid(self):
        if self.kind == 'pdf':
            if not self.sha256 or not self.filename.lower().endswith('.pdf'):
                raise ValueError('paper_pdf_identity_required')
            if '/' in self.filename or '\\' in self.filename:
                raise ValueError('paper_filename_invalid')
            if self.locator:self.locator=PaperReference(kind='link',locator=self.locator).locator
        else:
            value = self.locator
            if re.fullmatch(r'(?:doi:)?10\.\d{4,9}/\S+', value, re.I):
                self.locator = 'https://doi.org/' + re.sub(r'^doi:', '', value, flags=re.I)
            else:
                url = urlsplit(value)
                if url.scheme not in ('https','http') or not url.hostname or url.username or url.password:
                    raise ValueError('paper_link_invalid')
            if self.sha256 or self.filename:
                raise ValueError('paper_link_has_no_file_identity')
        return self

class PaperOrigin(PaperModel):
    mode: Literal['paper_guided'] = 'paper_guided'
    target: str = Field(min_length=1, max_length=2000)
    borrow: str = Field(default='', max_length=2000)
    reference: PaperReference

class PaperOriginChange(PaperModel):
    request_key: Identifier
    expected_revision: int = Field(ge=1)
    origin: PaperOrigin

class PaperCitation(PaperModel):
    document_id: Identifier
    page: int = Field(ge=1, le=300)
    section: str = Field(default='', max_length=200)
    figure_table: str = Field(default='', max_length=120)
    quote: str = Field(min_length=8, max_length=1200)

class PaperFact(PaperModel):
    id: Identifier
    aspect: Aspect
    status: Literal['reported','unknown','conflicting']
    statement: str = Field(min_length=1, max_length=2400)
    citations: list[PaperCitation] = Field(default_factory=list, max_length=8)

    @model_validator(mode='after')
    def evidence(self):
        if self.status == 'reported' and not self.citations:
            raise ValueError('paper_fact_location_required')
        if self.status == 'conflicting' and len(self.citations) < 2:
            raise ValueError('paper_conflict_requires_both_sources')
        if self.status == 'conflicting' and len({(c.document_id,c.page,c.quote) for c in self.citations}) < 2:
            raise ValueError('paper_conflict_requires_distinct_evidence')
        return self

class PaperPattern(PaperModel):
    schema_version: Literal['pathoreason.paper-pattern/1'] = 'pathoreason.paper-pattern/1'
    title: str = Field(min_length=1, max_length=300)
    core_question: str = Field(min_length=1, max_length=2400)
    reading_coverage: Literal['full_text','abstract_only','partial','unreadable']
    facts: list[PaperFact] = Field(min_length=13, max_length=100)
    limitations: list[str] = Field(min_length=1, max_length=30)

    @model_validator(mode='after')
    def complete(self):
        if {f.aspect for f in self.facts} != set(ASPECTS):
            raise ValueError('paper_all_aspects_required_mark_unknown_when_absent')
        if len({f.id for f in self.facts}) != len(self.facts):
            raise ValueError('paper_fact_ids_not_unique')
        return self

class AdaptationItem(PaperModel):
    fact_id: Identifier
    decision: Literal['retain','adjust','not_applicable','pending']
    new_design: str = Field(min_length=1, max_length=2400)
    reason: str = Field(min_length=1, max_length=2400)

class PaperGap(PaperModel):
    description: str = Field(min_length=1, max_length=1600)
    blocking: bool

class PaperAdaptation(PaperModel):
    schema_version: Literal['pathoreason.paper-adaptation/1'] = 'pathoreason.paper-adaptation/1'
    goal: Literal['transfer','reproduction'] = 'transfer'
    objective: str = Field(min_length=1, max_length=2400)
    items: list[AdaptationItem] = Field(min_length=13, max_length=100)
    data_gaps: list[PaperGap] = Field(default_factory=list, max_length=30)
    minimum_validation: list[str] = Field(min_length=1, max_length=30)
    costs: str = Field(min_length=1, max_length=2400)
    supported_conclusions: list[str] = Field(min_length=1, max_length=30)
    unsupported_steps: list[str] = Field(default_factory=list, max_length=30)
    comparability_limits: str = Field(min_length=1, max_length=2400)

class PaperPackage(PaperModel):
    pattern: PaperPattern
    adaptation: PaperAdaptation

    @model_validator(mode='after')
    def aligned(self):
        facts = {f.id:f for f in self.pattern.facts}
        items = self.adaptation.items
        if len({i.fact_id for i in items}) != len(items) or {i.fact_id for i in items} != set(facts):
            raise ValueError('paper_adaptation_must_cover_each_fact')
        if any(i.decision == 'retain' and facts[i.fact_id].status != 'reported' for i in items):
            raise ValueError('paper_unknown_or_conflicting_fact_cannot_be_retained')
        return self

class PaperDecision(PaperModel):
    request_key: Identifier
    expected_revision: int = Field(ge=1)
    package_id: Identifier
    action: Literal['adopt','revise']
    feedback: str = Field(default='', max_length=4000)

    @model_validator(mode='after')
    def feedback_required(self):
        if self.action == 'revise' and not self.feedback:
            raise ValueError('paper_revision_feedback_required')
        return self

class PaperTool(PaperModel):
    turn_id: Identifier
    grant: str = Field(min_length=1, max_length=128, pattern=r'^[A-Za-z0-9_-]+$')
    operation: Literal['inspect','read','attach','submit']
    expected_revision: int | None = Field(default=None, ge=1)
    request_key: Identifier | None = None
    document_id: Identifier | None = None
    page: int = Field(default=1, ge=1, le=300)
    count: int = Field(default=1, ge=1, le=5)
    path: str | None = Field(default=None, min_length=1, max_length=500)
    role: Literal['main','supplement'] = 'main'
    format: Literal['pdf','text'] = 'pdf'
    coverage: Literal['full_text','abstract_only','partial'] = 'partial'
    source_url: str = Field(default='', max_length=2000)
    package: PaperPackage | None = None

    @model_validator(mode='after')
    def arguments(self):
        if self.operation in ('attach','submit') and (not self.request_key or not self.expected_revision):
            raise ValueError('paper_mutation_revision_and_key_required')
        if self.operation == 'read' and not self.document_id:
            raise ValueError('paper_document_required')
        if self.operation == 'attach' and not self.path:
            raise ValueError('paper_source_path_required')
        if self.operation == 'submit' and (self.package is None) == (self.path is None):
            raise ValueError('paper_submit_package_or_path_required')
        if self.source_url:
            PaperReference(kind='link', locator=self.source_url)
        return self

class PaperView(PaperModel):
    schema_version: Literal['pathoreason.paper-guidance/1'] = 'pathoreason.paper-guidance/1'
    workflow_template: Literal['paper-preparation/1'] = 'paper-preparation/1'
    project_id: str
    revision: int
    digest: str
    origin: PaperOrigin
    phase: Literal['source_needed','preparing','awaiting_adoption','adopted','revision_requested','source_changed']
    documents: list[dict] = Field(default_factory=list)
    packages: list[dict] = Field(default_factory=list)
    decisions: list[dict] = Field(default_factory=list)
    history: list[dict] = Field(default_factory=list)
    next_action: str
    execution_authority: Literal[False] = False

