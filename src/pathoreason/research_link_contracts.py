"""Version-pinned provenance, independent of scientific and execution status."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .contracts import Identifier


class ResearchReference(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    kind: Literal['artifact', 'node', 'experiment']
    id: Identifier
    loop_id: Identifier | None = None
    revision: int | None = Field(default=None, ge=1)
    sha256: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')

    @model_validator(mode='after')
    def identity(self):
        if self.kind == 'node' and (not self.loop_id or self.revision is None):
            raise ValueError('research_node_loop_and_revision_required')
        if self.kind != 'node' and self.loop_id is not None:
            raise ValueError('research_loop_only_for_node')
        return self


class ResearchContext(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    relation: Literal['describes', 'informs', 'analyses', 'references', 'adapted_from', 'independent']
    sources: list[ResearchReference] = Field(default_factory=list, max_length=100)
    reason: str = Field(min_length=1, max_length=2000)

    @model_validator(mode='after')
    def references_or_reason(self):
        if (self.relation == 'independent') != (not self.sources):
            raise ValueError('research_sources_or_explicit_independence_required')
        return self


class ResearchLink(ResearchContext):
    id: str
    source_sha256: str
    recorded_at: str
    actor: dict
