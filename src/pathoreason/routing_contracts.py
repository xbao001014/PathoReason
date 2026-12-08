"""Project routing and provider capacity are separate from research authority."""
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field

class RoutingSnapshot(BaseModel):
    project_id:str
    selection_revision:int
    provider_id:str
    provider_revision:int
    model:str
    endpoint:str

class ProviderOption(BaseModel):
    id:str
    title:str
    model:str
    models:list[str]
    credential_present:bool
    max_concurrent_turns:int=1
    pool_revision:int=0

class PoolUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    expected_revision:int=Field(ge=0,strict=True)
    max_concurrent_turns:int=Field(ge=1,le=8,strict=True)

class PoolView(BaseModel):
    provider_id:str
    revision:int=0
    max_concurrent_turns:int=1
    in_use:int=0

class DispatchView(BaseModel):
    enabled:bool=False
    project_id:str
    conversation_id:str
    provider_id:str|None=None
    provider_title:str|None=None
    state:Literal['idle','queued','running','permission_wait','recovery_required']='idle'
    position:int|None=None
    active:int=0
    limit:int=1
    blockers:list[dict]=Field(default_factory=list)
