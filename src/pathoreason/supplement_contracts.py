"""Version-bound user choices for a bounded supplement/analysis round trip."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .contracts import Identifier


class Record(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)


class SupplementQuestion(Record):
    id: Identifier
    text: str


class SupplementFinding(Record):
    question_id: Identifier
    status: Literal['supported','not_supported','inconclusive','not_tested','reviewed_existing']
    summary: str = Field(min_length=1,max_length=1200)
    training_run_ids: list[Identifier] = Field(default_factory=list,max_length=12)


class SupplementStart(Record):
    request_key: Identifier
    expected_revision: int = Field(ge=1)
    expected_goal_revision: int = Field(ge=1)
    question_ids: list[Identifier] = Field(default_factory=list,max_length=16)
    question_text: str = Field(default='',max_length=2000)
    notes: str = Field(default='',max_length=2000)

    @model_validator(mode='after')
    def questions(self):
        if len(set(self.question_ids))!=len(self.question_ids):raise ValueError('supplement_duplicate_question')
        if not self.question_ids and not self.question_text:raise ValueError('supplement_question_required')
        return self


class SupplementReturn(Record):
    request_key: Identifier
    expected_revision: int = Field(ge=1)
    expected_goal_revision: int = Field(ge=1)


class SupplementView(Record):
    id: str
    request_key: str
    number: int
    status: Literal['active','ready','returned']
    origin_conversation_id: str
    origin_analysis_digest: str
    conversation_id: str
    analysis_conversation_id: str | None = None
    analysis_version: int
    questions: list[SupplementQuestion]
    findings: list[SupplementFinding] = Field(default_factory=list)
    experiments: int = 0
    completed_fit_units: int = 0
    can_return: bool = False
    return_blocker: str | None = None
