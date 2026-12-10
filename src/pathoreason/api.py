from __future__ import annotations
import asyncio,json,fcntl,os,hmac
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI,HTTPException,Request,Depends
from fastapi.responses import JSONResponse,Response,StreamingResponse,FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,ConfigDict,Field
from .settings import ROOT,settings,credential
from .stages import ResearchStageView,StageAssign,StageSwitch
from .supplement_contracts import SupplementStart,SupplementReturn
from .manuscript import ReviewDecision,RevisionRoute
from .manuscript_preflight import ManuscriptPreflightInput
from .service import Service,NotReady
from .persistence import Conflict,Missing,Gone,encoded
from .conversation_lifecycle import ManagedConversation,ConversationLifecycleView,DeleteConversationInput
from .project_lifecycle import ManagedProject,ProjectLifecycleView,ProjectActionInput,DeleteProjectInput
from .codex_auth import CodexAuth
from . import contracts as c
from .context import ContextView,HandoffBundle
from .formal_contracts import FormalArtifact
from .formal import StudyCreate,StudyView,EntryStatus,NativePermission,PermissionReply
from .paper_contracts import PaperView, PaperOriginChange, PaperDecision, PaperTool, PaperPackage
from .paper_extract import MAX_PDF
from .permission_settings import PermissionSettingsView,PermissionSettingsUpdate
from .hardware import HardwareSnapshot
from .data_browser import DataBrowser, DataBrowserError, BrowserCatalog, PreviewQuery, QueryPreview, QuerySummary, SnapshotInput, SnapshotResult
from .gpu_settings import GpuSettingsView,GpuSettingsUpdate
from .schema_v2 import ProjectDomainView,ArtifactRecord,ContextSnapshotV2,LegacyHistoryEntry,TransferBundle,RuntimeConfiguration
from .business import BusinessRequest,BusinessView,BusinessArtifact
from typing import Literal
from .guidance import GuidanceView,Selection,OfferInput
from .task_workspaces import TaskCodeRequest
from .goals import GoalCheckpoint,GoalControl,GoalView,GoalRecoveryInput
from .budget_settings import BudgetSettingsUpdate,BudgetSettingsView
from .training_contracts import TrainingView,TrainingToolInput,TrainingDecision,TrainingAuditQuery
from .innovation_loop_contracts import LoopStart,LoopControl,LoopView,LoopTool,LoopBaseline,LoopAdvance
from .research_graph_contracts import GraphSnapshot,GraphChanges
from .research_link_contracts import ResearchContext
from .research_map import ResearchMapView,project_map
from .research_workbench import ResearchWorkbenchView, project_snapshot
from .workbench_outcomes import review_material
from .training_progress import TrainingProgressView,TrainingTelemetryView,project_progress,telemetry
from .provider_settings import ProviderSettings,ProviderSettingsView,ProviderSettingsUpdate
from .research_tasks import ResearchTaskIntent,ResearchTaskRoute,route_catalog,resolve_research_task

class ProjectInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    title:str=Field(min_length=1,max_length=120)
    objective:str=Field(min_length=1,max_length=4000)
class ConversationInput(BaseModel):
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    title:str=Field(default='新的研究对话',min_length=1,max_length=120)
from .reasoning import ReasoningEffort,ReasoningOptions

class TurnInput(BaseModel):
    provider_id:str|None=Field(default=None,max_length=100)
    selection_revision:int|None=Field(default=None,ge=0,strict=True)
    goal_mode:Literal['single','continuous']='single'
    guidance_selection:Selection|None=None
    model_config=ConfigDict(extra='forbid',str_strip_whitespace=True)
    request_key:c.Identifier
    text:str=Field(min_length=1,max_length=16000)
    model:str=Field(default='deepseek-v4-pro',max_length=100)
    reasoning_effort:ReasoningEffort|None=None
    output_limit_tokens:int|None=Field(default=None,ge=1,le=65536,strict=True)
    skill_id:str|None=None
    execution_mode:Literal['discuss','synthetic','research']='discuss'
    artifact_ids:list[c.Identifier]=Field(default_factory=list,max_length=20)
from .timing import TurnTiming

class ToolTarget(BaseModel):
    kind:Literal['file','directory','script','website','skill','experiment','pattern']
    label:str=Field(min_length=1,max_length=1024)
    action:Literal['read','write','edit','delete','run']|None=None

class ToolSummary(BaseModel):
    targets:list[ToolTarget]=Field(default_factory=list,max_length=12)
    target_count:int=Field(default=0,ge=0)
    operation:str|None=None
    working_directory:str|None=Field(default=None,max_length=1024)
    kind:str|None=None
    repeat_key:str|None=None
    id:str;name:str;status:str
    summary:str|None=None
    duration_ms:int|None=Field(default=None,ge=0)
class Usage(BaseModel):
    last_reasoning_tokens:int|None=None
    last_output_tokens:int|None=None
    finish_reason:str|None=None
    activity_phase:Literal['waiting','thinking','tool','responding']|None=None
    input_tokens:int|None=None
    output_tokens:int|None=None
    context_tokens:int|None=None
    context_limit_tokens:int|None=None
    context_source:str|None=None
    source:str|None=None
    scope:str|None=None
    compaction_observed:bool=False
    cumulative_input_tokens:int|None=None
    cumulative_output_tokens:int|None=None
    cached_input_tokens:int|None=None
    cost:float|None=None
class TurnView(BaseModel):
    origin:Literal['user','goal']='user'
    goal_id:str|None=None
    timing:TurnTiming|None=None
    guidance:GuidanceView|None=None
    turn:c.Turn
    reasoning_effort:ReasoningEffort|None=None
    user_text:str
    text:str
    tools:list[ToolSummary]
    usage:Usage
    artifact_ids:list[str]
    report_id:str|None
class ConversationView(BaseModel):
    context:ContextView|None=None
    conversation:c.Conversation
    turns:list[TurnView]

class SkillStage(BaseModel):
    id:str;title:str;description:str;skill_ids:list[str];cross_stage:bool=False
class SkillCategory(BaseModel):
    id:str;title:str;description:str;stages:list[SkillStage]

class Fact(BaseModel):
    label:str;value:str
class StageView(BaseModel):
    id:str;title:str;kind:str;current:bool
class WorkbenchView(BaseModel):
    project_id:str;facts:list[Fact];stages:list[StageView];stage_note:str
class CompactionView(BaseModel):
    auto:bool;prune:bool;reserved_tokens:int
class RuntimeStatus(BaseModel):
    project_routing_enabled:bool=False
    provider_management:bool=False
    provider_id:str|None=None
    provider_title:str|None=None
    environment:str="bxn-server"
    business_enabled:bool=True
    runtime:str;version:str|None=None;connected:bool;credential_present:bool;model:str;readiness:str;compaction:CompactionView;inference_verified:bool;codex_server_inference_enabled:bool
class AuthStatus(BaseModel):
    state:str;account_type:str|None=None;server_inference_enabled:bool=False;login_id:str|None=None;verification_url:str|None=None;user_code:str|None=None;message:str|None=None

@asynccontextmanager
async def lifespan(app):
    cfg=settings();lock_path=Path(cfg['data_root'])/'runtime/control/app.lock';lock_path.parent.mkdir(parents=True,exist_ok=True)
    with lock_path.open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        app.state.service=Service();app.state.service.seed();app.state.auth=CodexAuth(cfg['codex_binary'])
        if cfg.get('primary_runtime')=='codex':
            try:await app.state.service.runtime.health()
            except Exception:pass
        app.state.service.data_browser=DataBrowser(app.state.service)
        await app.state.service.recover()
        yield
        await app.state.service.close();await app.state.auth.close()

app=FastAPI(title='PathoReason',version='0.6.15',lifespan=lifespan)
from .read_transport import ReadTransportMiddleware
from .platform_maintenance import MaintenanceTool, MaintenanceRecovery
app.add_middleware(ReadTransportMiddleware)
def service():return app.state.service

@app.get('/api/v2/research-task-catalog')
async def research_task_catalog():
    return {**route_catalog(),'published_templates':service().task_code.workspaces.catalog()}

@app.post('/api/v2/research-task-routing/preview',response_model=ResearchTaskRoute)
async def research_task_preview(body:ResearchTaskIntent):
    return resolve_research_task(body)

@app.middleware('http')
async def security(request,call_next):
    host=request.headers.get('host','').split(':')[0]
    cfg=getattr(getattr(request.app.state,'service',None),'config',{})
    if host not in ('127.0.0.1','localhost','testserver',*cfg.get('allowed_hosts',[])):return JSONResponse({'detail':'host_not_allowed'},status_code=403)
    origin=request.headers.get('origin')
    if request.method not in ('GET','HEAD','OPTIONS') and origin and urlsplit(origin).netloc!=request.headers.get('host'):
        return JSONResponse({'detail':'origin_not_allowed'},status_code=403)
    response=await call_next(request)
    if '/data-browser/' in request.url.path or '/settings/provider' in request.url.path:response.headers['Cache-Control']='no-store'
    response.headers['X-Content-Type-Options']='nosniff';response.headers['Referrer-Policy']='same-origin'
    return response

@app.exception_handler(Missing)
async def missing(_,exc):return JSONResponse({'detail':str(exc)},status_code=404)
@app.exception_handler(Gone)
async def gone(_,exc):return JSONResponse({'detail':str(exc)},status_code=410)
@app.exception_handler(Conflict)
async def conflict(_,exc):return JSONResponse({'detail':str(exc)},status_code=409)
@app.exception_handler(NotReady)
async def not_ready(_,exc):return JSONResponse({'detail':str(exc)},status_code=503)
from .runtime import RuntimePermissionsUnavailable
@app.exception_handler(RuntimePermissionsUnavailable)
async def permissions_unavailable(_,exc):
    return JSONResponse({'detail':'runtime_permissions_unavailable','message':'审批服务异常，暂时无法读取待确认操作。请停止本轮，或在服务恢复后核对并恢复。'},status_code=503)
@app.exception_handler(ValueError)
async def bad_input(_,exc):return JSONResponse({'detail':str(exc)},status_code=422)

from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
@app.exception_handler(RequestValidationError)
async def invalid_request(request,exc):
    if request.url.path.startswith('/api/v1/settings/provider'):
        return JSONResponse({'detail':'provider_configuration_invalid'},status_code=422,headers={'Cache-Control':'no-store'})
    return await request_validation_exception_handler(request,exc)


@app.exception_handler(DataBrowserError)
async def data_browser_error(_,exc):
    return JSONResponse({'detail':exc.code},status_code=exc.status,headers={'Cache-Control':'no-store'})

def data_browser():
    s=service()
    if not hasattr(s,'data_browser'):s.data_browser=DataBrowser(s)
    return s.data_browser

@app.get('/api/v2/data-browser/catalog',response_model=BrowserCatalog)
def data_browser_catalog():return data_browser().catalog()

@app.post('/api/v2/data-browser/query',response_model=QueryPreview)
def data_browser_query(body:PreviewQuery):return data_browser().query(body)

@app.get('/api/v2/data-browser/recent',response_model=list[QuerySummary])
def data_browser_recent():return data_browser().recent()

@app.get('/api/v2/data-browser/queries/{query_id}',response_model=QueryPreview)
def data_browser_preview(query_id:str):return data_browser().get(query_id)[0]

@app.get('/api/v2/data-browser/snapshots',response_model=list[QuerySummary])
def data_browser_snapshots(project_id:str):return data_browser().snapshots(project_id)

@app.get('/api/v2/data-browser/snapshots/{project_id}/{query_id}',response_model=QueryPreview)
def data_browser_saved_preview(project_id:str,query_id:str):return data_browser().load_snapshot(project_id,query_id)

@app.post('/api/v2/data-browser/snapshots',response_model=SnapshotResult)
async def data_browser_snapshot(body:SnapshotInput):
    async with service().lock:
        return await asyncio.to_thread(data_browser().save,body)


@app.get('/api/v1/research-projects/{pid}/business',response_model=BusinessView)
async def business_view(pid:str):
    if not service().config.get('business_enabled',True):
        service().store.project(pid)
        return BusinessView(project_id=pid,status='unavailable',revision='0'*64,error_type='business_environment_unavailable')
    return await asyncio.to_thread(service().business.inspect,pid)

@app.post('/internal/business',response_model=BusinessView,include_in_schema=False)
async def business_call(body:BusinessRequest,request:Request):
    if not service().config.get('business_enabled',True):raise HTTPException(403,'business_environment_unavailable')
    expected='Bearer '+service().business.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'business_bridge_auth_required')
    return await asyncio.to_thread(service().business.call,body)

@app.post('/internal/guidance',include_in_schema=False)
async def offer_guidance(body:OfferInput,request:Request):
    expected='Bearer '+service().guidance.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'guidance_bridge_auth_required')
    async with service().lock:return service().guidance.publish(body)

@app.post('/internal/task-code',include_in_schema=False)
async def task_code_call(body:TaskCodeRequest,request:Request):
    expected='Bearer '+service().guidance.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'task_code_bridge_auth_required')
    async with service().lock:
        return await asyncio.to_thread(service().task_code.call,body)

@app.get('/api/v2/formal-studies/{pid}/tasks')
async def task_code_view(pid:str):
    if not service().formal.record(pid):raise HTTPException(404,'formal_study_not_found')
    return service().task_code.workspaces.list(pid)

@app.get('/api/v2/conversations/{cid}/goal',response_model=GoalView|None)
async def goal_view(cid:str):return service().goals.view(cid)

@app.get('/api/v2/conversations/{cid}/innovation-loop',response_model=LoopView|None)
async def innovation_loop_view(cid:str,response:Response):
    response.headers['Cache-Control']='no-store'
    return service().loops.view(cid)

@app.get('/api/v2/conversations/{cid}/innovation-loop/baselines',response_model=list[LoopBaseline])
async def innovation_loop_baselines(cid:str,response:Response):
    response.headers['Cache-Control']='no-store'
    return await asyncio.to_thread(service().loops.baselines,cid)

@app.get('/api/v2/research-projects/{pid}/research-map',response_model=ResearchMapView)
async def research_map_index(pid:str,response:Response):
    response.headers['Cache-Control']='no-store'
    return await asyncio.to_thread(project_map,service(),pid)

@app.get('/api/v2/conversations/{cid}/innovation-loop/graph',response_model=GraphSnapshot)
async def research_graph_snapshot(cid:str,loop_id:str|None=None):
    return await asyncio.to_thread(service().loops.graph.snapshot,cid,viewer=True,loop_id=loop_id)

@app.get('/api/v2/conversations/{cid}/innovation-loop/graph/changes',response_model=GraphChanges)
async def research_graph_changes(cid:str,after:int=0,limit:int=200,loop_id:str|None=None):
    return await asyncio.to_thread(service().loops.graph.changes,cid,after,limit,viewer=True,loop_id=loop_id)

@app.get('/api/v2/conversations/{cid}/innovation-loop/graph/nodes/{nid}')
async def research_graph_node(cid:str,nid:str,before:int|None=None,loop_id:str|None=None):
    return await asyncio.to_thread(service().loops.graph.detail,cid,nid,before,viewer=True,loop_id=loop_id)

@app.post('/api/v2/conversations/{cid}/innovation-loop',response_model=LoopView)
async def innovation_loop_start(cid:str,body:LoopStart):return await service().loops.start(cid,body)

@app.post('/api/v2/conversations/{cid}/innovation-loop/control',response_model=LoopView)
async def innovation_loop_control(cid:str,body:LoopControl):return await service().loops.control(cid,body)

@app.post('/api/v2/conversations/{cid}/innovation-loop/advance',response_model=ResearchStageView)
async def innovation_loop_advance(cid:str,body:LoopAdvance):
    from .innovation_loop_closeout import advance
    return await advance(service(),cid,body)

@app.post('/internal/innovation-loop',include_in_schema=False)
async def innovation_loop_tool(body:LoopTool,request:Request):
    expected='Bearer '+(service().data/'runtime/control/guidance-token').read_text().strip()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'innovation_loop_bridge_auth_required')
    async with service().lock:
        return await asyncio.to_thread(service().loops.call,body)

@app.get('/api/v2/conversations/{cid}/budget-settings',response_model=BudgetSettingsView)
async def budget_settings_view(cid:str):return service().budgets.view(cid)

@app.put('/api/v2/conversations/{cid}/budget-settings',response_model=BudgetSettingsView)
async def budget_settings_update(cid:str,body:BudgetSettingsUpdate):return await service().budgets.update(cid,body)

@app.post('/api/v2/conversations/{cid}/goal',response_model=GoalView)
async def goal_control(cid:str,body:GoalControl):return await service().goals.control(cid,body)

@app.post('/api/v2/conversations/{cid}/goal/context-recovery',response_model=GoalView)
async def goal_context_recovery(cid:str,body:GoalRecoveryInput):return await service().goals.recover_context(cid,body)

@app.post('/internal/goal-checkpoint',include_in_schema=False)
async def goal_checkpoint(body:GoalCheckpoint,request:Request):
    expected='Bearer '+service().guidance.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'goal_bridge_auth_required')
    async with service().lock:return service().goals.checkpoint(body)

@app.post('/internal/manuscript-preflight',include_in_schema=False)
async def manuscript_preflight(body:ManuscriptPreflightInput,request:Request):
    expected='Bearer '+service().guidance.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'manuscript_preflight_bridge_auth_required')
    return await asyncio.to_thread(service().manuscript_preflight.call,body)

@app.get('/api/v2/formal-studies/{pid}/paper-guidance',response_model=PaperView|None)
async def paper_guidance(pid:str,response:Response):
    response.headers['Cache-Control']='no-store'
    return await asyncio.to_thread(service().paper.view,pid)

@app.put('/api/v2/formal-studies/{pid}/paper-guidance',response_model=PaperView)
async def paper_origin_change(pid:str,body:PaperOriginChange):
    async with service().lock:
        return await asyncio.to_thread(service().paper.change_origin,pid,body)

@app.put('/api/v2/formal-studies/{pid}/paper-guidance/pdf',response_model=PaperView)
async def paper_pdf_upload(pid:str,request:Request,expected_revision:int,request_key:c.Identifier,
                           role:Literal['main','supplement']='main'):
    if request.headers.get('content-type','').split(';')[0].strip()!='application/pdf':
        raise HTTPException(415,'paper_pdf_content_type_required')
    size=0;chunks=[]
    async for chunk in request.stream():
        size+=len(chunk)
        if size>MAX_PDF:raise HTTPException(413,'paper_pdf_too_large')
        chunks.append(chunk)
    async with service().lock:
        return await asyncio.to_thread(service().paper.attach,pid,expected_revision,request_key,b''.join(chunks),
            role=role,format='pdf',coverage='full_text',user=True)

@app.post('/api/v2/formal-studies/{pid}/paper-guidance/decision',response_model=PaperView)
async def paper_decision(pid:str,body:PaperDecision):
    async with service().lock:
        return await asyncio.to_thread(service().paper.decide,pid,body)

@app.get('/api/v2/formal-studies/{pid}/paper-guidance/documents/{did}/content')
async def paper_source_content(pid:str,did:str):
    with service().store.connect() as db:
        origin=service().paper._required(db,pid)
        documents=service().paper._documents(db,pid)
    if did not in origin['document_ids']:raise Missing('paper_document_not_current')
    document=documents[did]
    raw=await asyncio.to_thread(service().paper._source_bytes,pid,document)
    return Response(raw,media_type='application/pdf' if document['format']=='pdf' else 'text/plain',
        headers={'Cache-Control':'no-store','Content-Security-Policy':"sandbox; default-src 'none'"})

@app.get('/api/v2/formal-studies/{pid}/paper-guidance/packages/{package_id}',response_model=PaperPackage)
async def paper_package_content(pid:str,package_id:str,response:Response):
    response.headers['Cache-Control']='no-store'
    view=await asyncio.to_thread(service().paper.view,pid)
    package=next((p for p in view.packages if p['id']==package_id),None) if view else None
    if not package:raise Missing('paper_package_not_found')
    for aid in package['artifacts'].values():service().artifact_bytes(service().store.artifact(aid,pid))
    return PaperPackage(pattern=package['pattern'],adaptation=package['adaptation'])

@app.post('/internal/paper-guidance',include_in_schema=False)
async def paper_guidance_tool(body:PaperTool,request:Request):
    expected='Bearer '+service().guidance.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'paper_bridge_auth_required')
    async with service().lock:
        return await asyncio.to_thread(service().paper.call,body)


@app.post('/internal/manuscript-revision-route',include_in_schema=False)
async def manuscript_revision_route(body:RevisionRoute,request:Request):
    expected='Bearer '+service().guidance.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'goal_bridge_auth_required')
    async with service().lock:return service().manuscripts.route_revision(body)


@app.get('/api/v2/conversations/{cid}/training',response_model=list[TrainingView])
async def training_list(cid:str):
    conv=service().formal.mode(cid)
    return await asyncio.to_thread(service().training.list,conv['project_id'])

@app.get('/api/v2/conversations/{cid}/training/{eid}/audit')
async def training_audit(cid:str,eid:str,response:Response,query:TrainingAuditQuery=Depends()):
    conv=service().formal.mode(cid)
    response.headers['Cache-Control']='no-store'
    return await asyncio.to_thread(service().training.audit,conv['project_id'],eid,query)

@app.post('/api/v2/conversations/{cid}/training/{eid}',response_model=TrainingView)
async def training_decision(cid:str,eid:str,body:TrainingDecision):
    async with service().lock:
        result=await asyncio.to_thread(service().training.decide,cid,eid,body)
        service().goals.start()
        return result

@app.post('/internal/training',include_in_schema=False)
async def training_tool(body:TrainingToolInput,request:Request):
    expected='Bearer '+service().guidance.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'training_bridge_auth_required')
    # Environment copying can take minutes; never hold the global conversation
    # lock while a user may need to stop a different background experiment.
    return await asyncio.to_thread(service().training.call,body)

@app.get('/api/v2/conversations/{cid}/stage',response_model=ResearchStageView|None)
async def stage_view(cid:str,response:Response):
    response.headers['Cache-Control']='no-store'
    return service().stages.view(cid)

@app.post('/api/v2/conversations/{cid}/stage',response_model=ResearchStageView)
async def stage_assign(cid:str,body:StageAssign):return await service().stages.assign(cid,body)

@app.post('/api/v2/conversations/{cid}/stage/switch',response_model=ResearchStageView)
async def stage_switch(cid:str,body:StageSwitch):return await service().stages.switch(cid,body)

@app.post('/api/v2/conversations/{cid}/stage/supplement',response_model=ResearchStageView)
async def supplement_start(cid:str,body:SupplementStart):return await service().supplements.start(cid,body)

@app.post('/api/v2/conversations/{cid}/stage/supplement/return',response_model=ResearchStageView)
async def supplement_return(cid:str,body:SupplementReturn):return await service().supplements.finish(cid,body)

@app.post('/api/v2/conversations/{cid}/stage/new-conversation',response_model=ResearchStageView)
async def open_stage_conversation(cid:str,body:StageSwitch):return await service().stages.open_conversation(cid,body)

@app.get('/api/v2/conversations/{cid}/manuscript-review')
async def manuscript_review(cid:str,response:Response):
    response.headers['Cache-Control']='no-store'
    return service().manuscripts.view(cid)

@app.post('/api/v2/conversations/{cid}/manuscript-review')
async def manuscript_decision(cid:str,body:ReviewDecision):return await service().manuscripts.decide(cid,body)

@app.get('/api/v2/conversations/{cid}/manuscript-review/{review_id}/materials/{artifact_id}')
async def manuscript_material(cid:str,review_id:str,artifact_id:str):
    raw,kind=service().manuscripts.archived_material(cid,review_id,artifact_id)
    safe=kind if kind in ('application/pdf','image/png','image/jpeg','image/webp','application/zip') else 'text/plain'
    headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; sandbox"}
    if safe=='application/zip':headers['Content-Disposition']='attachment; filename="manuscript-source.zip"'
    return Response(raw,media_type=safe,headers=headers)

@app.get('/health')
async def health():return {'status':'ok','name':'PathoReason','phase':'P5-entry','release':'0.6.98-p5-research-synthesis'}

@app.get('/api/v2/platform-maintenance/runtime')
async def maintenance_runtime():return service().maintenance.runtime()

@app.post('/internal/platform-maintenance',include_in_schema=False)
async def maintenance_tool(body:MaintenanceTool,request:Request):
    expected='Bearer '+service().guidance.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'maintenance_bridge_auth_required')
    async with service().lock:return await asyncio.to_thread(service().maintenance.call,body)

@app.post('/api/v2/conversations/{cid}/platform-maintenance')
async def maintenance_recovery(cid:str,body:MaintenanceRecovery):
    async with service().lock:
        result=await asyncio.to_thread(service().maintenance.recover_goal,cid,body)
        service().goals.start()
        return result

@app.get('/api/v2/conversations/{cid}/platform-maintenance/{rid}')
async def maintenance_status(cid:str,rid:str):
    conversation=service().store.conversation(cid)
    job=service().maintenance.get(rid,conversation['project_id'])
    if job['conversation_id']!=cid:raise Missing('platform_maintenance_not_found')
    return service().maintenance.view(job)
@app.get('/api/v1/research-projects',response_model=list[ManagedProject])
async def projects(include_archived:bool=False):return service().projects.list(include_archived)
@app.get('/api/v1/research-projects/{pid}/lifecycle',response_model=ProjectLifecycleView)
async def project_lifecycle(pid:str):return service().projects.view(pid)
@app.post('/api/v1/research-projects/{pid}/archive',response_model=ProjectLifecycleView)
async def archive_project(pid:str,body:ProjectActionInput):return await service().projects.archive(pid,body)
@app.post('/api/v1/research-projects/{pid}/restore',response_model=ProjectLifecycleView)
async def restore_project(pid:str,body:ProjectActionInput):return await service().projects.archive(pid,body,restore=True)
@app.delete('/api/v1/research-projects/{pid}',response_model=ProjectLifecycleView)
async def delete_project(pid:str,body:DeleteProjectInput):return await service().projects.delete(pid,body)
@app.post('/api/v1/research-projects/{pid}/deletion/reconcile',response_model=ProjectLifecycleView)
async def reconcile_project_deletion(pid:str,body:DeleteProjectInput):return await service().projects.delete(pid,body)
@app.post('/api/v1/research-projects',response_model=c.ResearchProject,status_code=201)
async def create_project(body:ProjectInput):return service().store.create_project(body.title,body.objective)
@app.get('/api/v1/research-projects/{pid}/conversations',response_model=list[ManagedConversation])
async def conversations(pid:str,include_archived:bool=False):return service().conversations.list(pid,include_archived)
@app.post('/api/v1/research-projects/{pid}/conversations',response_model=c.Conversation,status_code=201)
async def create_conversation(pid:str,body:ConversationInput):return service().new_conversation(pid,body.title)
from .conversation_titles import ConversationTitleView,ConversationTitleUpdate

@app.get('/api/v1/conversations/{cid}/title',response_model=ConversationTitleView)
async def conversation_title(cid:str):return service().titles.view(cid)

@app.put('/api/v1/conversations/{cid}/title',response_model=ConversationTitleView)
async def rename_conversation(cid:str,body:ConversationTitleUpdate):return await service().titles.rename(cid,body)

@app.get('/api/v1/conversations/{cid}/lifecycle',response_model=ConversationLifecycleView)
async def conversation_lifecycle(cid:str):return service().conversations.view(cid)
@app.post('/api/v1/conversations/{cid}/archive',response_model=ConversationLifecycleView)
async def archive_conversation(cid:str):return await service().conversations.archive(cid)
@app.post('/api/v1/conversations/{cid}/restore',response_model=ConversationLifecycleView)
async def restore_conversation(cid:str):return await service().conversations.archive(cid,restore=True)
@app.delete('/api/v1/conversations/{cid}',response_model=ConversationLifecycleView)
async def delete_conversation(cid:str,body:DeleteConversationInput):return await service().conversations.delete(cid)
@app.post('/api/v1/conversations/{cid}/deletion/reconcile',response_model=ConversationLifecycleView)
async def reconcile_conversation_deletion(cid:str,body:DeleteConversationInput):return await service().conversations.delete(cid)
@app.get('/api/v1/conversations/{cid}',response_model=ConversationView)
async def conversation(cid:str):
    row=service().store.conversation(cid)
    return {'context':service().context.view(cid),'conversation':json.loads(row['document']),'turns':[service().view(r) for r in service().store.turns(cid)]}
@app.post('/api/v1/conversations/{cid}/turns',response_model=TurnView,status_code=202)
async def submit(cid:str,body:TurnInput):return await service().submit(cid,body.model_dump(exclude=({'provider_id'} if body.provider_id is None else set())|({'selection_revision'} if body.selection_revision is None else set())|({'reasoning_effort'} if body.reasoning_effort is None else set())|({'guidance_selection'} if body.guidance_selection is None else set())|({'output_limit_tokens'} if body.output_limit_tokens is None else set())))
@app.post('/api/v1/turns/{tid}/interrupt',response_model=TurnView)
async def interrupt(tid:str):return await service().interrupt(tid)
@app.post('/api/v1/turns/{tid}/reconcile',response_model=TurnView)
async def reconcile(tid:str):
    row=service().store.turn(tid)
    if row['status']=='recovery_required':service().schedule(tid)
    return service().view(row)
@app.get('/api/v1/conversations/{cid}/events')
async def events(cid:str,request:Request,after:int=0,live:bool=False):
    service().store.conversation(cid)
    try:header_cursor=int(request.headers.get('last-event-id','0'))
    except ValueError:raise HTTPException(400,'invalid_event_cursor')
    if after<0 or header_cursor<0:raise HTTPException(400,'invalid_event_cursor')
    cursor=max(after,header_cursor)
    if live and cursor==0:cursor=service().store.event_cursor(cid)
    async def stream():
        nonlocal cursor
        ticks=0
        while not await request.is_disconnected():
            try:batch=service().store.events(cid,cursor)
            except (Gone,Conflict):return
            for event in batch:
                cursor=event['seq'];yield f'id: {cursor}\ndata: {encoded(event)}\n\n'
            ticks+=1
            if ticks%30==0:yield ': keepalive\n\n'
            await asyncio.sleep(.4)
    return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
@app.get('/api/v1/skills',response_model=list[c.SkillDefinition])
async def skills():return service().skills()
@app.get('/api/v1/skill-categories',response_model=list[SkillCategory])
async def skill_categories():return json.loads((ROOT/'config/skill-navigation.json').read_text())
@app.get('/api/v1/models',response_model=list[c.ModelDescriptor])
async def models():return service().models()
@app.get('/api/v1/models/reasoning',response_model=list[ReasoningOptions])
async def reasoning_models():return service().reasoning_options()
@app.get('/api/v1/research-projects/{pid}/artifacts',response_model=list[c.ArtifactIndex|BusinessArtifact|FormalArtifact])
async def artifacts(pid:str):return service().store.artifacts(pid)
@app.get('/api/v1/research-projects/{pid}/artifacts/{aid}/content')
async def content(pid:str,aid:str,download:bool=False):
    artifact=service().store.artifact(aid,pid)
    try:raw=service().artifact_bytes(artifact)
    except ValueError:raise HTTPException(409,'artifact_revision_changed')
    suffix=Path(artifact['relative_path']).suffix
    disposition='attachment' if download else 'inline'
    return Response(raw,media_type=artifact['media_type'],headers={'Content-Disposition':f'{disposition}; filename="{aid}{suffix}"','Cache-Control':'private, no-store','Content-Security-Policy':"sandbox; default-src 'none'"})
@app.get('/api/v1/research-projects/{pid}/workbench',response_model=WorkbenchView)
async def workbench(pid:str):
    project=service().store.project(pid);artifacts=service().store.artifacts(pid)
    facts=[];stages=[]
    for artifact in artifacts:
        if artifact['id']=='art_conclusions':
            data=json.loads(service().artifact_bytes(artifact));facts.extend([{'label':'已完成开发单元','value':str(data['execution']['completed_cells'])},{'label':'完整研究目标','value':'已达成' if data['goal_achieved_dev'] else '尚未达成'},{'label':'独立科学审核','value':'尚未完成'}])
        if artifact['id']=='art_pipeline':
            data=json.loads(service().artifact_bytes(artifact));facts.extend([{'label':'论文状态','value':'可供作者审阅' if data['status']=='review_delivery_ready' else data['status']},{'label':'投稿就绪','value':'是' if data['submission_ready'] else '否'}])
    for definition in service().domain.definitions(pid):
        if definition.workflow:
            stages=[{'id':n.id,'title':n.title,'kind':n.kind,'current':n.current} for n in definition.workflow.nodes]
    return {'project_id':pid,'facts':facts,'stages':stages,'stage_note':'历史实验冻结流程；独立复验与稿件各自保留来源和状态。' if stages else '尚未绑定研究流程。'}

@app.get('/api/v2/research-projects/{pid}/research-workbench',response_model=ResearchWorkbenchView)
def research_workbench(pid:str,response:Response):
    response.headers['Cache-Control']='private, no-store'
    return project_snapshot(service(),pid)

@app.get('/api/v2/research-projects/{pid}/research-workbench/reviews/{review_id}/materials/{artifact_id}')
def workbench_review_material(pid:str,review_id:str,artifact_id:str,download:bool=False):
    raw,kind=review_material(service(),pid,review_id,artifact_id)
    safe=kind if kind in ('application/pdf','image/png','image/jpeg','image/webp','application/zip') else 'text/plain'
    headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; sandbox"}
    # CSP sandbox disables Chromium's native PDF viewer (blank iframe). Restrict
    # embedding to this origin while allowing the browser's PDF object renderer.
    if safe=='application/pdf':
        if not raw.startswith(b'%PDF-'):raise Conflict('manuscript_pdf_signature_invalid')
        headers['Content-Security-Policy']="default-src 'none'; object-src 'self'; frame-ancestors 'self'"
    if download or safe=='application/zip':
        suffix={'application/pdf':'.pdf','image/png':'.png','image/jpeg':'.jpg','image/webp':'.webp','application/zip':'.zip'}.get(safe,'.txt')
        headers['Content-Disposition']='attachment; filename="'+artifact_id+suffix+'"'
    return Response(raw,media_type=safe,headers=headers)

@app.get('/api/v2/research-projects/{pid}/training-progress',response_model=TrainingProgressView)
def training_progress(pid:str,response:Response):
    response.headers['Cache-Control']='private, no-store'
    return project_progress(service(),pid)

@app.get('/api/v2/research-projects/{pid}/training-progress/{eid}/attempts/{aid}',response_model=TrainingTelemetryView)
def training_telemetry(pid:str,eid:str,aid:str,response:Response):
    response.headers['Cache-Control']='private, no-store'
    return telemetry(service(),pid,eid,aid)

@app.get('/api/v1/settings/status',response_model=RuntimeStatus)
async def runtime_status():
    try:health=await service().runtime.health()
    except Exception:health={'healthy':False}
    s=service();ready=s.credential_ready()
    from .provider_config import PROVIDERS
    pid=s.config.get('provider',{}).get('id','deepseek-direct')
    loaded=health.get('credential_loaded',True) and (not s.config.get('provider_profiles_enabled') or health.get('provider_revision')==s.config.get('provider_revision'))
    return {'project_routing_enabled':s.routing.enabled,'provider_management':bool(s.config.get('provider_profiles_enabled')),'provider_id':pid,'provider_title':PROVIDERS.get(pid,{}).get('title'),'runtime':s.runtime_name,'environment':s.config.get('execution_environment','bxn-server'),'business_enabled':s.config.get('business_enabled',True),'version':health.get('version'),'connected':health.get('healthy',False),'credential_present':ready,'model':s.config.get('codex',{}).get('model','deepseek-v4-pro') if s.runtime_name=='codex' else s.config.get('provider',{}).get('model','deepseek-v4-pro'),'readiness':'credential_missing' if not ready else 'runtime_unavailable' if not health.get('healthy') else 'reload_required' if not loaded else 'ready_for_inference_check','compaction':{'auto':True,'prune':False,'reserved_tokens':20000 if s.runtime_name=='opencode' else 0},'inference_verified':s.inference_verified(),'codex_server_inference_enabled':False}

@app.post('/api/v1/settings/provider/reload')
async def reload_provider():
    if service().config.get('provider_profiles_enabled'):
        try:return await ProviderSettings(service()).reload()
        except RuntimeError as exc:raise NotReady(str(exc)) from None
    async with service().lock:
        if service().store.active():raise Conflict('runtime_busy')
        if service().runtime_name=='codex':
            await service().runtime.health();return {'status':'checked'}
        process=await asyncio.create_subprocess_exec(str(ROOT/'.venv/bin/python'),str(ROOT/'scripts/service.py'),'restart-runtime',cwd=ROOT,env=dict(os.environ,PYTHONPATH=str(ROOT/'src')),stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
        await asyncio.wait_for(process.wait(),15)
        if process.returncode:raise NotReady('runtime_restart_failed')
        return {'status':'reloading'}

from .model_selection import ModelSelection,ModelSelectionView,ModelSelectionUpdate

@app.get('/api/v1/settings/model',response_model=ModelSelectionView)
async def model_selection():return ModelSelection(service()).view()

@app.put('/api/v1/settings/model',response_model=ModelSelectionView)
async def update_model_selection(body:ModelSelectionUpdate):return await ModelSelection(service()).update(body)

from .routing_contracts import PoolUpdate,PoolView,DispatchView

@app.get('/api/v2/research-projects/{pid}/model-selection',response_model=ModelSelectionView)
async def project_model_selection(pid:str):return service().routing.view(pid)

@app.put('/api/v2/research-projects/{pid}/model-selection',response_model=ModelSelectionView)
async def update_project_model_selection(pid:str,body:ModelSelectionUpdate):return await service().routing.update(pid,body)

@app.get('/api/v2/conversations/{cid}/dispatch',response_model=DispatchView)
async def project_dispatch(cid:str):return service().routing.dispatch_view(cid)

@app.get('/api/v2/settings/provider-pools/{provider_id}',response_model=PoolView)
async def provider_pool(provider_id:str):return service().routing.pool(provider_id)

@app.put('/api/v2/settings/provider-pools/{provider_id}',response_model=PoolView)
async def update_provider_pool(provider_id:str,body:PoolUpdate):return service().routing.update_pool(provider_id,body)

@app.get('/api/v1/settings/providers',response_model=ProviderSettingsView)
async def provider_settings():return ProviderSettings(service()).view()

@app.put('/api/v1/settings/providers',response_model=ProviderSettingsView)
async def update_provider_settings(body:ProviderSettingsUpdate):
    try:return await ProviderSettings(service()).update(body)
    except RuntimeError as exc:raise NotReady(str(exc)) from None

@app.get('/api/v1/settings/codex',response_model=AuthStatus)
async def codex_status():return await app.state.auth.status()
@app.post('/api/v1/settings/codex/login',response_model=AuthStatus)
async def codex_start():return await app.state.auth.start()
@app.post('/api/v1/settings/codex/cancel',response_model=AuthStatus)
async def codex_cancel():return await app.state.auth.cancel()

class CompactInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_key:c.Identifier
    model:str=Field(max_length=100)

@app.get('/api/v1/conversations/{cid}/context',response_model=ContextView)
async def context_view(cid:str):return service().context.view(cid)
@app.post('/api/v1/conversations/{cid}/context/reconcile',response_model=ContextView)
async def reconcile_context(cid:str):return await service().context.reconcile(cid)
@app.post('/api/v1/conversations/{cid}/compact')
async def compact_context(cid:str,body:CompactInput):return await service().context.compact(cid,body.request_key,body.model)
@app.get('/api/v1/conversations/{cid}/handoff',response_model=TransferBundle)
async def export_handoff(cid:str):return service().context.export(cid)
@app.post('/api/v1/handoffs/import')
async def import_handoff(body:HandoffBundle|TransferBundle):
    async with service().lock:
        if service().store.active():raise Conflict('runtime_busy')
        return service().context.import_bundle(body.model_dump(mode="json"))

@app.get('/api/v2/research-projects/{pid}/domain',response_model=ProjectDomainView)
async def domain_view(pid:str):return await asyncio.to_thread(service().domain.view,pid)
@app.get('/api/v2/research-projects/{pid}/legacy-history',response_model=list[LegacyHistoryEntry])
async def legacy_history(pid:str):return await asyncio.to_thread(service().domain.history,pid)
@app.get('/api/v2/research-projects/{pid}/artifacts/{aid}',response_model=ArtifactRecord)
async def artifact_record(pid:str,aid:str):return service().domain.resolve(pid,aid)
@app.get('/api/v2/turns/{tid}/context',response_model=ContextSnapshotV2)
async def context_snapshot(tid:str):return service().domain.context(tid)

@app.get('/api/v2/formal-entry',response_model=EntryStatus)
async def formal_entry():return service().formal.status()
@app.get('/api/v2/hardware',response_model=HardwareSnapshot)
async def hardware_snapshot():return await service().hardware.snapshot()
@app.get('/api/v2/conversations/{cid}/gpu-settings',response_model=GpuSettingsView)
async def gpu_settings(cid:str):return service().gpu_settings.view(cid)
@app.put('/api/v2/conversations/{cid}/gpu-settings',response_model=GpuSettingsView)
async def update_gpu_settings(cid:str,body:GpuSettingsUpdate):
    async with service().lock:return await service().gpu_settings.update(cid,body)
@app.post('/api/v2/formal-studies',response_model=StudyView,status_code=201)
async def create_study(body:StudyCreate):
    async with service().lock:return service().formal.create(body)
@app.get('/api/v2/research-projects/{pid}/study',response_model=StudyView|None)
async def study_view(pid:str):return service().formal.view(pid)
@app.get('/api/v2/conversations/{cid}/permission-settings',response_model=PermissionSettingsView)
async def permission_settings(cid:str):return service().formal.permissions.view(cid)
@app.put('/api/v2/conversations/{cid}/permission-settings',response_model=PermissionSettingsView)
async def update_permission_settings(cid:str,body:PermissionSettingsUpdate):
    async with service().lock:return await service().formal.permissions.update(cid,body)

@app.get('/api/v2/conversations/{cid}/permissions',response_model=list[NativePermission])
async def native_permissions(cid:str):return await service().formal.pending(cid)
@app.post('/api/v2/conversations/{cid}/permissions/{rid}')
async def permission_reply(cid:str,rid:str,body:PermissionReply):
    async with service().lock:return await service().formal.reply(cid,rid,body.reply)

class PublishInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    project_id:c.Identifier
    relative_path:str=Field(min_length=1,max_length=1000)
    title:str=Field(min_length=1,max_length=200)
    research_context:ResearchContext|None=None
    turn_id:c.Identifier|None=None
@app.post('/internal/formal/artifacts',response_model=FormalArtifact,include_in_schema=False)
async def publish_study_artifact(body:PublishInput,request:Request):
    expected='Bearer '+service().business.token()
    if not hmac.compare_digest(request.headers.get('authorization',''),expected):raise HTTPException(403,'business_bridge_auth_required')
    from .study_io import publish_artifact
    async with service().lock:
        return await asyncio.to_thread(publish_artifact,service(),body.project_id,body.relative_path,body.title,body.research_context,body.turn_id)

static=ROOT/'apps/web/dist'
if static.exists():
    app.mount('/assets',StaticFiles(directory=static/'assets'),name='assets')
@app.get('/')
async def index():
    if not (static/'index.html').exists():raise HTTPException(503,'frontend_not_built')
    return FileResponse(static/'index.html')

from .output_settings import OutputOptions,TurnOutputView,configured_options as output_options,turn_output
@app.get('/api/v2/models/output',response_model=list[OutputOptions])
def model_output_options():
    return output_options(service().config) if service().runtime_name=='opencode' else []

@app.get('/api/v2/turns/{tid}/output',response_model=TurnOutputView)
async def output_diagnostics(tid:str):
    return await turn_output(service(),tid)
