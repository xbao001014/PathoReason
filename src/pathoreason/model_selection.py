"""Deployment-wide next-request selection, separate from native connection revision."""
import copy
import fcntl
import json
from pydantic import BaseModel, ConfigDict, Field
from .provider_config import atomic_private, effective_settings, private_directory
from .provider_settings import ProviderSettings
from .persistence import Conflict
from .reasoning import ReasoningEffort, ReasoningOptions
from .output_settings import OutputOptions, configured_options, validate_output
from .routing_contracts import ProviderOption
from .contracts import ModelDescriptor


class ModelSelectionView(BaseModel):
    project_id:str|None=None
    provider_profiles:list[ProviderOption]=Field(default_factory=list)
    catalog:list[ModelDescriptor]=Field(default_factory=list)
    revision: int
    provider_revision: int
    provider_id: str
    model: str
    reasoning_effort: ReasoningEffort
    output_limit_tokens: int
    reasoning_options: list[ReasoningOptions]
    output_options: list[OutputOptions]


class ModelSelectionUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0,strict=True)
    provider_revision: int = Field(ge=1,strict=True)
    provider_id: str = Field(max_length=100)
    model: str = Field(max_length=100)
    reasoning_effort: ReasoningEffort | None = None
    output_limit_tokens: int | None = Field(default=None,ge=1,le=65536,strict=True)


class ModelSelection:
    def __init__(self, service): self.s=service

    def view(self):
        value=ProviderSettings(self.s).current()
        if value['revision']!=self.s.config.get('provider_revision'):
            raise Conflict('provider_switch_busy')
        profile=value['profiles'][value['active']]
        model=profile['model'];saved=profile.get('model_preferences',{}).get(model,{})
        reasoning=self.s.reasoning_options(value['active']);outputs=configured_options(self.s.routing.config(value['active']) if self.s.routing.enabled else self.s.config)
        effort=next(o for o in reasoning if o['model']==model)
        output=next(o for o in outputs if o.model==model)
        return ModelSelectionView(revision=value.get('selection_revision',0),provider_revision=value['revision'],
            provider_id=value['active'],model=model,
            reasoning_effort=saved.get('reasoning_effort') if saved.get('reasoning_effort') in effort['efforts'] else effort['default'],
            output_limit_tokens=saved.get('output_limit_tokens') if saved.get('output_limit_tokens') in output.choices else output.default,
            reasoning_options=reasoning,output_options=outputs)

    async def update(self, body):
        async with self.s.lock:
            directory=private_directory(self.s.config)
            with (directory/'update.lock').open('a') as lock:
                try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError: raise Conflict('provider_switch_busy') from None
                current=self.view()
                if (body.expected_revision,body.provider_revision,body.provider_id)!=(current.revision,current.provider_revision,current.provider_id):
                    raise Conflict('provider_settings_stale')
                effort=next((o for o in current.reasoning_options if o.model==body.model),None)
                output=next((o for o in current.output_options if o.model==body.model),None)
                if not effort or not output: raise ValueError('model_not_configured')
                value=copy.deepcopy(ProviderSettings(self.s).current());profile=value['profiles'][value['active']]
                preferences=profile.setdefault('model_preferences',{}).setdefault(body.model,{})
                selected_effort=body.reasoning_effort or preferences.get('reasoning_effort',effort.default)
                selected_output=body.output_limit_tokens or preferences.get('output_limit_tokens',output.default)
                if selected_effort not in effort.efforts: raise ValueError('reasoning_effort_not_supported')
                validate_output(body.model,selected_output,self.s.routing.config(current.provider_id) if self.s.routing.enabled else self.s.config)
                preferences.update(reasoning_effort=selected_effort,output_limit_tokens=selected_output)
                profile['model']=body.model;value['selection_revision']=current.revision+1
                atomic_private(directory/'profiles.json',(json.dumps(value,indent=2)+'\n').encode())
                self.s.config=effective_settings(self.s.config);self.s.runtime.config=self.s.config
                return self.view()
