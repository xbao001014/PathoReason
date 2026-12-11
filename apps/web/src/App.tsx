import {supplementIntent,supplementPlanText,supplementRequest,supplementErrors} from './supplementActions';
import {innovationEntryIntent} from './innovationEntryIntent';
import {advanceResearch,nextStepIntent,nextStepErrors} from './researchAdvance';
import {useModelSelection,type ModelSelectionController} from './useModelSelection';
import {OutputLimitSettings} from './ProviderSettings';
import {ModelSettings as Settings} from './ModelSettings';
import {requestId} from './requestId';
import './artifactPreview.css';
import {guideActionReason,type GuideContext} from './guideActions';
import type {GuideAction,GuideTarget} from './usageGuideContent';
import {ProjectActions,clearProjectCache} from './ProjectActions';
import type {ManagedProject,ProjectLifecycleView} from './generated';
import {StagePanel} from './StagePanel';
import {ResearchStageProvider} from './ResearchStageContext';
import {conversationTab,type ConversationTab} from './ConversationTabs';
import {ProjectSpace} from './ProjectSpace';
import {ProjectCreationDialog,ConversationCreationDialog} from './CreationDialogs';
import {PaperGuidancePanel} from './PaperGuidance';
import {ContextIndicator} from './ContextIndicator';
import {ConversationHistory,type HistoryHandle} from './ConversationHistory';
import {BudgetSettings} from './BudgetSettings';
import {GoalPanel} from './GoalPanel';
import {ComposerSettingIcon} from './ComposerSetting';
import {ResearchWorkbench} from './ResearchWorkbench';
import {ResearchMap} from './ResearchMap';
import {ReadState} from './ReadState';
import {lazy,Suspense,memo,useCallback,useEffect,useRef,useState,type ReactNode} from 'react';
import {createRefreshScheduler} from './refreshScheduler';
import {readSnapshots,readCatalog,invalidateReadCaches,projectReadKey,createReadGate} from './readCache';
import {ConversationActions,clearConversationCache} from './ConversationActions';
import {HardwarePage,GpuSelector} from './Hardware';
import {Guidance} from './Guidance';
import type {Choice,GuidanceView} from './generated';
import {TurnProcess} from './TurnProcess';
import {TimeEvidence} from './TimeEvidence';
import {ContextPanel} from './ContextPanel';
import {formalApi,StudySummary,NativePermissions} from './FormalStudy';
import {Provenance,LegacyHistory,resolveArtifact} from './Provenance';
import {PermissionSettings} from './PermissionSettings';
import {ComposerSelect} from './ComposerSelect';
import {SkillCommandInput} from './SkillCommandInput';
import {resolveSkillMessage,skillOptions} from './skillCommands';
import {modelDisplayName} from './modelNames';
import {BusinessPanel,Info} from './BusinessPanel';
import {statusTone,statusLabel,factTone} from './status';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type {ResearchProject,Conversation,ManagedConversation,ConversationLifecycleView,ConversationView,ArtifactIndex as LegacyArtifactIndex,BusinessArtifact,FormalArtifact,StudyView,SkillDefinition,ModelDescriptor,RuntimeStatus,SkillCategory,WorkbenchView,TurnView,ReasoningOptions,OutputOptions} from './generated';

type ArtifactIndex=LegacyArtifactIndex|BusinessArtifact|FormalArtifact;
const DataBrowser=lazy(()=>import('./DataBrowser').then(module=>({default:module.DataBrowser})));
const UsageGuide=lazy(()=>import('./UsageGuide').then(module=>({default:module.UsageGuide})));
const API='/api/v1';
const factOrder=['完整研究目标','已完成开发单元','论文状态','独立科学审核','投稿就绪'];
function ArtifactHeading({title}:{title:string}){const match=/^(.+?) · (\d{4}-\d{2}-\d{2}T\d{2}:\d{2})$/.exec(title);return <><h3>{match?match[1]:title}</h3>{match&&<time className="artifact-time" dateTime={match[2]}>{match[2].replace('T',' ')}</time>}</>;}

const ERROR:Record<string,string>={runtime_provider_dns_failed:'模型接口域名解析失败，尚未获得提供商响应。请检查引擎 DNS 与网络；原有研究和消耗保留，连接恢复后可继续。',runtime_provider_connection_failed:'执行引擎无法连接模型接口，尚未获得提供商响应。请检查网络、DNS、代理或接口服务状态；追加研究额度不能修复连接。',project_model_selection_changed:'项目接口或模型已更新，请核对当前选择后重新发送；草稿已保留。',provider_pool_busy:'当前接口并发已满，请稍后再压缩，或选择其他接口。',innovation_mode_required:'请先选择创新研究方式。',innovation_loop_setup_required:'请先在自主研究中设置基线与总时间，再启动研究。',stage_switch_choice_changed:'此交接已按另一选择完成，请打开当前阶段会话。',runtime_permissions_unavailable:'审批服务异常，本轮等待核对。可停止本轮，或在服务恢复后点击“核对并恢复”；不会重复派发。',project_archived:'项目已归档，请先恢复项目。',project_deleted:'项目已删除。',project_deletion_pending:'项目清理未完成，请在项目管理中核对。',goal_scope_recovery_required:'本轮受对话范围限制，请使用任务栏的原范围恢复入口。',goal_scope_recovery_not_available:'可恢复的任务范围已变化，请查看最新状态。',output_limit_not_supported:'当前模型不支持所选输出上限，请重新选择。',output_profile_reload_required:'输出配置尚未加载，请核对原生配置后再恢复。',runtime_output_limit:'模型达到单次输出上限，本轮未完成。可在连接与模型设置中调整输出上限，再到任务进度栏恢复；不会自动重复消耗。',runtime_empty_response:'模型未返回公开回复或工具结果，本轮已停止，请核对模型状态后重试。',goal_context_recovery_required:'请使用目标卡片中的上下文恢复入口。',goal_context_recovery_not_available:'目标已变化，请查看最新状态。',context_budget_exhausted:'本项目压缩次数已用完，可使用同项目换窗接续。',goal_changed:'目标状态已更新，请查看最新进度。',goal_turn_limit:'已达到目标独立回合上限，可在“额度”中追加回合或改为共用项目额度。',goal_turn_still_active:'上一轮尚未停止，请稍后继续。',goal_cannot_resume:'请先核对目标状态与剩余额度。',guidance_not_available:'这个选项已处理或方案已变化，请查看最新回复。',guidance_not_found:'当前会话中找不到该选项，请刷新。',guidance_text_mismatch:'选项内容发生变化，请刷新后选择。',turn_time_limit:'Agent 时间预算已用完，已保留完成的工作和当前产物。',turn_wall_time_limit:'本轮达到总历时上限，已保留当前产物；后台任务需另行核对。',conversation_archived:'会话已归档，请恢复后继续。',conversation_deleted:'会话已删除。',conversation_deletion_pending:'会话正在清理，暂不可继续。',reasoning_effort_not_supported:'此模型暂不支持所选思考强度。',reasoning_variant_reload_required:'思考强度配置尚未加载，请重新检查模型连接。',formal_study_required:'请新建正式试验项目后使用此功能。',formal_server_only:'正式试验在服务器环境开放。',permission_outcome_requires_native_reconciliation:'上次操作确认结果未知，请核对原生执行状态；不会自动重复执行。',context_operation_unresolved:'上次压缩结果尚未确认，请导出快照开启新会话。',context_window_requires_compaction_or_handoff:'当前内容超出所选模型窗口，请先压缩或通过快照开启新会话。',context_model_switch_requires_handoff:'当前窗口占用未知，请通过快照开启新会话后切换模型。',model_context_limit_unknown:'此模型的上下文限额尚未确认，暂不能发送。',model_tool_support_unknown:'此模型的工具支持尚未确认。',model_not_available:'此模型在当前环境不可用。',runtime_credentials_reload_required:'凭据已配置，请在连接设置中重新检查连接以加载。',acceptance_budget_exhausted:'项目额度已用完，请在对话框下方的“额度”中调整。',deepseek_credential_missing:'DeepSeek 访问凭据尚未配置，请前往连接设置。',runtime_busy:'已有回合正在处理，请等待或停止后再发送。',skill_unavailable:'这个场景尚未接入执行能力。',skill_requires_project_artifacts:'这个项目尚未绑定成果。请先切换至已有成果的项目。',artifact_revision_changed:'来源文件发生变化，请核对成果版本后再使用。',dispatch_outcome_unknown:'正在核对原生会话，请勿重复发送。',runtime_connection_lost:'执行引擎连接中断，可核对并恢复已有回合。',runtime_provider_quota_exceeded:'模型提供商额度超限，自动重试已停止。请核对当前提供商的账户余额、可用额度和模型调用额度；使用百炼时请查看百炼控制台。具体额度类型以提供商记录为准。PathoReason 项目回合/工作时间与提供商额度独立，追加项目额度不能解除此错误。处理后再继续，已有成果和消耗保留。',runtime_provider_rate_limited:'模型提供商请求限流，自动重试已停止。请稍后继续，或核对提供商的请求频率、每分钟 token 与并发限制；追加项目额度不能解除限流。已有成果和消耗保留。',runtime_retry_blocked:'模型提供商请求失败，自动重试已停止。此历史记录未保存具体原因，可能涉及提供商额度、限流或服务异常。请按报错时间核对提供商控制台；百炼额度超限需检查账户及模型调用额度，追加 PathoReason 项目额度不能解除。已有成果和消耗保留。',runtime_interrupted_without_completion:'执行引擎中断了本轮，已保留当前内容。'};
async function api<T>(path:string,options?:RequestInit):Promise<T>{if(options?.method&&!['GET','HEAD'].includes(options.method.toUpperCase()))readSnapshots.clear();const response=await fetch(API+path,{cache:'no-store',...options,headers:{'Content-Type':'application/json',...options?.headers}});if(!response.ok){const body=await response.json().catch(()=>({}));const code=typeof body.detail==='string'?body.detail:'请求未完成，请重试。';throw Object.assign(new Error(ERROR[code]||code),{code,status:response.status});}return response.json();}
function remembered(key:string,fallback=''){try{return localStorage.getItem('pathoreason:'+key)||fallback;}catch{return fallback;}}
function remember(key:string,value:string){try{localStorage.setItem('pathoreason:'+key,value);}catch{/* server history remains authoritative */}}
const icons:Record<string,string>={tree:'M10 3h4v4h-4V3Zm2 4v5M5 16v-4h14v4M3 16h4v4H3v-4Zm7 0h4v4h-4v-4Zm7 0h4v4h-4v-4Zm-5-4v4',database:'M4 6c0-4 16-4 16 0s-16 4-16 0Zm0 0v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0',hardware:'M6 6h12v12H6V6Zm3 3h6v6H9V9ZM9 3v3m6-3v3M9 18v3m6-3v3M3 9h3m-3 6h3m12-6h3m-3 6h3',collapse:'M4 4h16v16H4V4Zm9 0v16m-3-11-3 3 3 3',expand:'M4 4h16v16H4V4Zm4 0v16m4-11 3 3-3 3',tools:'m14 6 4 4m-8 4-5 5-2-2 5-5m2 2 4-4a5 5 0 0 0 6-6l-3 3-3-3 3-3a5 5 0 0 0-6 6l-3 3 2 2Z',chat:'M4 4h16v12H9l-5 4V4Z',grid:'M4 4h6v6H4V4Zm10 0h6v6h-6V4ZM4 14h6v6H4v-6Zm10 0h6v6h-6v-6Z',plus:'M12 5v14M5 12h14',arrow:'M12 19V5m-6 6 6-6 6 6',close:'m6 6 12 12M18 6 6 18',folder:'M3 7h7l2-3h9v16H3V7Z',doc:'M6 3h8l4 4v14H6V3Zm8 0v5h4M9 12h6m-6 4h6',settings:'M4 7h16M4 17h16M8 4v6m8 4v6',menu:'M4 6h16M4 12h16M4 18h16',stop:'M6 6h12v12H6V6Z',link:'m9 15 6-6m-7 3-2 2a3 3 0 0 0 4 4l2-2m0-8 2-2a3 3 0 0 1 4 4l-2 2',down:'m7 10 5 5 5-5',check:'m5 12 4 4L19 6'};
function Icon({name}:{name:string}){return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={icons[name]||icons.doc}/></svg>;}
function Dialog({title,close,children,wide=false,className=''}:{title:string;close:()=>void;children:ReactNode;wide?:boolean;className?:string}){const ref=useRef<HTMLDialogElement>(null);useEffect(()=>{const d=ref.current!;d.showModal();return()=>d.close();},[]);return <dialog className={[wide?'wide':'',className].filter(Boolean).join(' ')} ref={ref} onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===ref.current)close();}}><header><h2>{title}</h2><button aria-label="关闭" className="icon-button" onClick={close}><Icon name="close"/></button></header>{children}</dialog>;}
const active=(status:string)=>['queued','running','interrupt_requested','recovery_required'].includes(status);
const statusText:Record<string,string>={queued:'等待处理',running:'正在处理',interrupt_requested:'正在停止',completed:'已完成',interrupted:'已停止',failed:'未完成',recovery_required:'需要核对连接'};

const Markdown=memo(function Markdown({text,onArtifact}:{text:string;onArtifact:(id:string)=>void}){
 return <ReactMarkdown remarkPlugins={[remarkGfm]} urlTransform={url=>url.startsWith('artifact:')||/^https?:\/\//.test(url)?url:''} components={{a:({href,children})=>href?.startsWith('artifact:')?<button className="citation" onClick={()=>onArtifact(href.slice(9))}><Icon name="link"/>{children}</button>:<a href={href} target="_blank" rel="noreferrer">{children}</a>}}>{text}</ReactMarkdown>;
});

export function App(){
 const [projects,setProjects]=useState<ManagedProject[]>(()=>readSnapshots.get<ManagedProject[]>('projects')||[]),[pid,setPid]=useState(remembered('project')),[sessions,setSessions]=useState<ManagedConversation[]>([]),[cid,setCid]=useState(()=>remembered('conversation:'+remembered('project')));
 const [verifiedConversation,setVerifiedConversation]=useState(''),[conversationReadError,setConversationReadError]=useState('');
 const [conversationListCollapsed,setConversationListCollapsed]=useState(false);
 const [managingProject,setManagingProject]=useState<ManagedProject|null>(null),[projectsLoading,setProjectsLoading]=useState(true);
 const selectionTab=useRef<ConversationTab|null>(null);
 const [sessionTab,setSessionTab]=useState<ConversationTab>('open'),[sessionsLoading,setSessionsLoading]=useState(true),[projectsError,setProjectsError]=useState(''),[sessionsError,setSessionsError]=useState(''),[managing,setManaging]=useState<ManagedConversation|null>(null);
 const [conversationSnapshot,setConversation]=useState<ConversationView|null>(()=>readSnapshots.get<ConversationView>(projectReadKey(remembered('project'),'conversation:'+remembered('conversation:'+remembered('project'))))||null),[artifacts,setArtifacts]=useState<ArtifactIndex[]>([]),[skills,setSkills]=useState<SkillDefinition[]>([]),[deploymentModels,setModels]=useState<ModelDescriptor[]>([]);
 const conversation=conversationSnapshot?.conversation.id===cid&&conversationSnapshot.conversation.project_id===pid?conversationSnapshot:null;
 const conversationVerified=verifiedConversation===projectReadKey(pid,'conversation:'+cid)&&!projectsLoading&&!projectsError,restoring=Boolean(conversation&&!conversationVerified);
 const [innovationFocus,setInnovationFocus]=useState<{projectId:string;loopId:string;nodeId:string;requestId:number}|null>(null);
 const [runtime,setRuntime]=useState<RuntimeStatus|null>(null),[workbench,setWorkbench]=useState<WorkbenchView|null>(null),[view,setView]=useState<'chat'|'map'|'workbench'|'data'|'tools'|'hardware'>(()=>{const saved=remembered('view','chat');return saved==='map'||saved==='workbench'||saved==='data'||saved==='tools'||saved==='hardware'?saved:'chat';});
 const [outputOptions,setOutputOptions]=useState<OutputOptions[]>([]),[outputChoices,setOutputChoices]=useState<Record<string,number>>({});
 const [reasoningOptions,setReasoningOptions]=useState<ReasoningOptions[]>([]),[effortChoices,setEffortChoices]=useState<Record<string,string>>({});
 const effortLabels:Record<string,string>={none:'关闭思考',low:'思考 · 低',high:'思考 · 高',max:'思考 · 最高'};
 const [executionMode,setExecutionMode]=useState<'discuss'|'synthetic'|'research'>('discuss');
 const [draft,setDraft]=useState(''),[selectedSkill,setSelectedSkill]=useState<string|null>(null),[selectedArtifacts,setSelectedArtifacts]=useState<string[]>([]),[localModel,setModel]=useState('deepseek-v4-pro');
 const selection=useModelSelection(Boolean(runtime?.provider_management)&&(!runtime?.project_routing_enabled||Boolean(pid)),e=>flash(e),runtime?.project_routing_enabled?pid:undefined);
 const models=selection.value?.catalog?.length?selection.value.catalog:deploymentModels;
 const model=selection.value?.model||localModel;
 const route=selection.value?.project_id?{provider_id:selection.value.provider_id,selection_revision:selection.value.revision}:{};
 const managed=Boolean(runtime?.provider_management);
 const currentOutputs=selection.value?.output_options||outputOptions,currentReasoning=selection.value?.reasoning_options||reasoningOptions;
 const effortKey='reasoning:'+cid+':'+model,effort=effortChoices[effortKey]??remembered(effortKey,'high');
 const outputKey='output:'+cid+':'+model,outputOption=currentOutputs.find(o=>o.model===model);
 const savedOutput=outputChoices[outputKey]??Number(remembered(outputKey,String(outputOption?.default||65536)));
 const outputLimit=selection.value?.output_limit_tokens??(outputOption?.choices.includes(savedOutput)?savedOutput:outputOption?.default);
 const reasoning=currentReasoning.find(o=>o.model===model),effectiveEffort=selection.value?.reasoning_effort||(reasoning?.efforts.find(v=>v===effort)||reasoning?.default);
 const [panel,setPanel]=useState<'settings'|'new-project'|'context'|null>(null),[preview,setPreview]=useState<ArtifactIndex|null>(null),[mobile,setMobile]=useState(false),[notice,setNotice]=useState(''),[search,setSearch]=useState(''),[sessionSearch,setSessionSearch]=useState(''),[busy,setBusy]=useState(false);
 const [newSessionProject,setNewSessionProject]=useState<ManagedProject|null>(null);
 const creationFocus=useRef<{pid:string;cid?:string}|null>(null);
 const [categories,setCategories]=useState<SkillCategory[]>([]);
 const [projectCollapsed,setProjectCollapsed]=useState(remembered('project-collapsed')==='true'),[compact,setCompact]=useState(()=>window.matchMedia('(max-width:760px)').matches);
 const projectsVisible=compact?mobile:!projectCollapsed;
 const projectToggle=useRef<HTMLButtonElement>(null),projectCollapse=useRef<HTMLButtonElement>(null);
 const [budgetOpen,setBudgetOpen]=useState(false),[budgetRefresh,setBudgetRefresh]=useState(0);
 useEffect(()=>setBudgetOpen(false),[cid]);
 const [goalMode,setGoalMode]=useState<'single'|'continuous'>('continuous');
 const [study,setStudy]=useState<StudyView|null>(null),[studyProject,setStudyProject]=useState('');
 const workbenchJump=useRef<string|null>(null),history=useRef<HistoryHandle>(null);
 const conversationGeneration=useRef(0),input=useRef<HTMLTextAreaElement>(null),cidRef=useRef(cid),pidRef=useRef(pid),pending=useRef<{cid:string;signature:string;key:string}|null>(null);cidRef.current=cid;pidRef.current=pid;
 function businessPrompt(text:string){setExecutionMode('synthetic');remember('execution-mode:'+cid,'synthetic');setView('chat');editDraft(text);setTimeout(()=>input.current?.focus(),0);}
 function businessArtifact(id:string){api<ArtifactIndex[]>('/research-projects/'+pid+'/artifacts').then(items=>{if(pidRef.current!==pid)return;setArtifacts(items);const a=items.find(a=>a.id===id);if(a)setPreview(a);}).catch(flash);}
 const project=projects.find(p=>p.id===pid),turns=conversation?.turns||[],running=turns.find(t=>active(t.turn.status)),ready=runtime?.readiness==='ready_for_inference_check';
 const selectedConversation=sessions.find(s=>s.id===cid),deletionState=project?.deletion_state||selectedConversation?.deletion_state,readOnly=restoring||project?.status==='archived'||Boolean(project?.deletion_state)||selectedConversation?.status==='archived'||Boolean(deletionState)||conversation?.conversation.status==='archived';
 const commandSkills=skillOptions(skills,{formal:Boolean(study),synthetic:executionMode==='synthetic',legacy:Boolean(project?.resources.length),hasArtifacts:artifacts.length>0});
 function selectExplicitSkill(id:string){setSelectedSkill(id);if(cid)remember('skill:'+cid,id);}
 const guideContext:GuideContext={project:Boolean(project),projectArchived:project?.status==='archived',conversation:Boolean(cid&&conversation?.conversation.id===cid),formal:Boolean(study),readOnly:Boolean(readOnly),deleting:Boolean(deletionState),busy:busy||Boolean(running),ready,legacy:Boolean(project?.resources.length),hasArtifacts:artifacts.length>0,synthetic:executionMode==='synthetic',businessEnabled:runtime?.business_enabled!==false};
 const [guideFocus,setGuideFocus]=useState<{cid:string;target:GuideTarget} | null>(null);
 useEffect(()=>{
  if(!guideFocus)return;
  if(view!=='chat'||cid!==guideFocus.cid){setGuideFocus(null);return;}
  let done=false;
  const complete=()=>{done=true;setGuideFocus(null);};
  const locate=()=>{
   if(done)return;
   const target=guideFocus.target,labels:Partial<Record<GuideTarget,string>>={model:'选择基模',output:'设置输出上限',permission:'权限设置',gpu:'显卡设置'};
   if(['goal','training','review'].includes(target)){
    const panel=document.querySelector<HTMLElement>('.goal-panel:not([hidden])');if(!panel)return;
    const label=target==='goal'?'任务进度':target==='training'?'训练方案':'稿件审核';
    const tab=panel.querySelector<HTMLButtonElement>('[role="tab"][aria-label="'+label+'"]');
    if(!tab)return;
    const heading=panel.querySelector<HTMLButtonElement>('.goal-heading-toggle');
    if(heading?.getAttribute('aria-expanded')==='false'){heading.click();return;}
    complete();tab.click();tab.focus();tab.scrollIntoView({block:'nearest'});return;
   }
   const el=document.querySelector<HTMLButtonElement>(target==='stage'?'.stage-toggle':'button[aria-label="'+labels[target]+'"]');
   if(!el||el.disabled)return;
   complete();if(target!=='stage'||el.getAttribute('aria-expanded')==='false')el.click();el.focus();el.scrollIntoView({block:'nearest'});
  };
  const observer=new MutationObserver(locate);observer.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['hidden','aria-expanded','disabled']});
  locate();const timer=setTimeout(()=>{if(!done){complete();setNotice('当前对话尚未提供此入口，可先查看阶段或任务状态。');}},8000);
  return()=>{done=true;clearTimeout(timer);observer.disconnect();};
 },[guideFocus,view,cid]);
 function openGuideAction(action:GuideAction){
  const reason=guideActionReason(action,guideContext,skills);if(reason){setNotice(reason);return;}
  if(action.kind==='new'){setPanel('new-project');return;}
  if(action.kind==='settings'||action.kind==='context'){setPanel(action.kind);return;}
  if(action.kind==='project'){setManagingProject(project!);return;}
  if(action.kind==='conversation'){setManaging(selectedConversation!);return;}
  if(action.kind==='hardware'||action.kind==='workbench'){setView(action.kind);return;}
  setView('chat');
  if(action.kind==='budget')setBudgetOpen(true);
  if(action.kind==='focus'){if(action.target==='output')setPanel('settings');setGuideFocus({cid,target:action.target});}
  if(action.kind==='prompt'){
   editDraft(draft?draft+'\n\n'+action.text:action.text);
   if(action.skillId)selectExplicitSkill(action.skillId);
   setNotice('已追加到对话草稿，请核对内容'+(selectedSkill&&!action.skillId?'及已选能力':'')+'后发送。');
   setTimeout(()=>input.current?.focus(),0);
  }
 }
 const connectionTone=statusTone(ready?'connected':runtime?.readiness);
 const choiceLock=useRef(false);
 const flash=(error:unknown)=>setNotice(error instanceof Error?error.message:String(error));
 const runtimeReads=useRef(0);
 const runtimeStatusReads=useRef<ReturnType<typeof createReadGate<RuntimeStatus>>>();
 if(!runtimeStatusReads.current)runtimeStatusReads.current=createReadGate(async()=>{const next=await api<RuntimeStatus>('/settings/status');setRuntime(next);return next;});
 async function refreshRuntime(force=false){
  if(force)invalidateReadCaches();const sequence=++runtimeReads.current;
  const status=force?runtimeStatusReads.current!.request():runtimeStatusReads.current!.poll();
  const catalog=Promise.all([readCatalog('skills',()=>api<SkillDefinition[]>('/skills')),readCatalog('models',()=>api<ModelDescriptor[]>('/models')),readCatalog('categories',()=>api<SkillCategory[]>('/skill-categories')),readCatalog('reasoning',()=>api<ReasoningOptions[]>('/models/reasoning')),readCatalog('outputs',()=>formalApi<OutputOptions[]>('/models/output'))]).then(([s,m,g,e,o])=>{if(sequence!==runtimeReads.current)return;setOutputOptions(o);setReasoningOptions(e);setSkills(s);setModels(m);setCategories(g);setModel(current=>m.some(x=>x.model===current)?current:m[0]?.model||current);});
  await Promise.all([status,catalog]);
 }
 const refreshQueue=useRef<{id:string;generation:number;scheduler:ReturnType<typeof createRefreshScheduler>;controller:AbortController}>();
 const runningRef=useRef(Boolean(running));runningRef.current=Boolean(running);
 function refreshConversation(id:string,background=false){
  let queue=refreshQueue.current;
  if(!queue||queue.id!==id||queue.generation!==conversationGeneration.current){queue?.scheduler.dispose();queue?.controller.abort();const controller=new AbortController();queue={id,generation:conversationGeneration.current,controller,scheduler:createRefreshScheduler(()=>loadConversation(id,controller.signal))};refreshQueue.current=queue;}
  return background?queue.scheduler.poll():queue.scheduler.request();
 }
 async function loadConversation(id:string,signal?:AbortSignal){const generation=conversationGeneration.current,epoch=readSnapshots.epoch;let result:ConversationView;try{result=await api<ConversationView>('/conversations/'+id,{signal});}catch(e){if((e as Error).name==='AbortError')throw e;const code=(e as {code?:string}).code;if(code==='conversation_deleted'||code==='conversation_deletion_pending'||code==='project_deleted'||code==='project_deletion_pending'){readSnapshots.clear();conversationGeneration.current++;clearConversationCache(id);if(cidRef.current===id){setConversation(null);setDraft('');setSelectedSkill(null);setSelectedArtifacts([]);setPanel(null);pending.current=null;if(code==='conversation_deleted')setCid('');}await refreshProjects();if(!code?.startsWith('project_'))await refreshSessions(pidRef.current);return;}if(cidRef.current===id)setConversationReadError(e instanceof Error?e.message:'会话更新失败');throw e;}if(cidRef.current===id&&generation===conversationGeneration.current&&epoch===readSnapshots.epoch&&result.conversation.project_id===pidRef.current){readSnapshots.set(projectReadKey(pidRef.current,'conversation:'+id),result,epoch);setVerifiedConversation(projectReadKey(pidRef.current,'conversation:'+id));setConversationReadError('');setConversation(previous=>{
 if(!previous||previous.conversation.id!==result.conversation.id)return result;
 if(JSON.stringify(previous)===JSON.stringify(result))return previous;
 const prior=new Map(previous.turns.map(t=>[t.turn.id,t]));
 return {...result,turns:result.turns.map(t=>{const old=prior.get(t.turn.id);return old&&JSON.stringify(old)===JSON.stringify(t)?old:t;})};
 });const projectId=pidRef.current;formalApi<StudyView|null>('/research-projects/'+projectId+'/study').then(v=>{if(pidRef.current===projectId)setStudy(v);}).catch(()=>{});}}
 async function refreshProjects(){
  const epoch=readSnapshots.epoch;const list=await api<ManagedProject[]>('/research-projects?include_archived=true').catch(e=>{setProjectsLoading(false);setProjectsError(e.message);throw e;});if(epoch!==readSnapshots.epoch)return list;readSnapshots.set('projects',list,epoch);setProjectsError('');setProjects(old=>JSON.stringify(old)===JSON.stringify(list)?old:list);setProjectsLoading(false);
  if(!pidRef.current){const next=list.find(p=>p.status==='active'&&!p.deletion_state)||list[0];selectionTab.current=next?.status==='archived'&&!next.deletion_state?'archived':'open';setPid(next?.id||'');}
  else if(!list.some(p=>p.id===pidRef.current)){const removed=pidRef.current;try{const receipt=await api<ProjectLifecycleView>('/research-projects/'+removed+'/lifecycle');if(receipt.state==='deleted')clearProjectCache(removed,receipt.conversation_ids);}catch{}if(pidRef.current===removed){const next=list.find(p=>p.status==='active'&&!p.deletion_state)||list[0];selectionTab.current=next?.status==='archived'&&!next.deletion_state?'archived':'open';setPid(next?.id||'');}}
  return list;
 }
 async function projectChanged(result:ProjectLifecycleView){readSnapshots.clear();
  const removed=['deleting','failed','deleted'].includes(result.state);
  if(removed)clearProjectCache(result.project_id,result.conversation_ids);
  if(pidRef.current===result.project_id){conversationGeneration.current++;if(removed){setCid('');setConversation(null);setDraft('');setSelectedArtifacts([]);setSelectedSkill(null);setPreview(null);setPanel(null);pending.current=null;}selectionTab.current=result.state==='archived'?'archived':'open';setSessionTab(selectionTab.current);}
  await refreshProjects();remember('project-lifecycle-change',JSON.stringify({...result,at:Date.now()}));
 }
 function selectProject(project:ManagedProject){if(project.id!==pidRef.current)selectionTab.current=project.status==='archived'&&!project.deletion_state?'archived':sessionTab;setPid(project.id);setConversationListCollapsed(false);}
 useEffect(()=>{const refresh=createRefreshScheduler(async()=>{await refreshProjects();});const timer=setInterval(()=>{if(document.visibilityState==='visible')void refresh.poll().catch(()=>{});},8000);const changed=(e:StorageEvent)=>{if(e.key==='pathoreason:project-lifecycle-change'){readSnapshots.clear();try{const value=JSON.parse(e.newValue||'{}');if(['deleting','failed','deleted'].includes(value.state))clearProjectCache(value.project_id,value.conversation_ids);}catch{}void refresh.request().catch(()=>{});}};window.addEventListener('storage',changed);return()=>{refresh.dispose();clearInterval(timer);window.removeEventListener('storage',changed);};},[]);
 async function refreshSessions(projectId:string){if(!projectId||projects.find(p=>p.id===projectId)?.deletion_state)return;const epoch=readSnapshots.epoch;const list=await api<ManagedConversation[]>('/research-projects/'+projectId+'/conversations?include_archived=true').catch(e=>{if(pidRef.current===projectId){setSessionsError(e.message);setSessionsLoading(false);}throw e;});if(pidRef.current!==projectId||epoch!==readSnapshots.epoch)return;readSnapshots.set(projectReadKey(projectId,'sessions'),list,epoch);setSessionsError('');setSessions(old=>JSON.stringify(old)===JSON.stringify(list)?old:list);setProjects(old=>old.map(p=>p.id===projectId?{...p,open_conversations:list.filter(c=>conversationTab(c)==='open').length,archived_conversations:list.filter(c=>conversationTab(c)==='archived').length}:p));setSessionsLoading(false);if(!cidRef.current){const p=projects.find(p=>p.id===projectId),eligible=list.filter(s=>conversationTab(s,p)===sessionTab&&!s.deletion_state),saved=remembered('conversation:'+projectId);setCid(eligible.find(s=>s.id===saved)?.id||eligible[0]?.id||'');}const selected=list.find(s=>s.id===cidRef.current);if(cidRef.current&&!selected){clearConversationCache(cidRef.current);setCid('');setConversation(null);}if(selected?.deletion_state){conversationGeneration.current++;clearConversationCache(selected.id);setConversation(null);setDraft('');setSelectedSkill(null);setSelectedArtifacts([]);setPanel(null);pending.current=null;}}
 async function lifecycleChanged(result:ConversationLifecycleView){readSnapshots.clear();conversationGeneration.current++;const id=result.conversation_id;if(['deleting','failed','deleted'].includes(result.state)){clearConversationCache(id);if(cidRef.current===id){setConversation(null);setDraft('');setSelectedArtifacts([]);setSelectedSkill(null);setEffortChoices({});setPanel(null);pending.current=null;}}if(cidRef.current===id&&result.state==='deleted'){setCid('');setConversation(null);}if(['open','archived'].includes(result.state)&&managing?.project_id===pidRef.current){setSessionTab(result.state==='archived'?'archived':'open');setSearch('');setSessionSearch('');setCid(id);setView('chat');}await refreshSessions(pidRef.current);await refreshProjects();if(cidRef.current===id&&(result.state==='open'||result.state==='archived'))await refreshConversation(id);remember('lifecycle-change',JSON.stringify({id,state:result.state,at:Date.now()}));}
 useEffect(()=>{if(!pid)return;let reading=false;const timer=setInterval(()=>{if(reading||document.visibilityState!=='visible')return;reading=true;void refreshSessions(pid).catch(()=>{}).finally(()=>{reading=false;});},8000);const changed=(e:StorageEvent)=>{if(e.key==='pathoreason:lifecycle-change'){readSnapshots.clear();try{const v=JSON.parse(e.newValue||'{}');if(['deleting','failed','deleted'].includes(v.state)){conversationGeneration.current++;clearConversationCache(v.id);if(cidRef.current===v.id){setConversation(null);setDraft('');setSelectedSkill(null);setSelectedArtifacts([]);setPanel(null);pending.current=null;if(v.state==='deleted')setCid('');}}}catch{}refreshSessions(pid).catch(()=>{});}};window.addEventListener('storage',changed);return()=>{clearInterval(timer);window.removeEventListener('storage',changed);};},[pid]);
 // Align on selection/lifecycle changes, while allowing either list to be browsed independently.
 useEffect(()=>{if(selectedConversation)setSessionTab(conversationTab(selectedConversation,project));},[cid,selectedConversation?.status,selectedConversation?.deletion_state,project?.status,project?.deletion_state]);
 useEffect(()=>setConversationListCollapsed(false),[pid,cid]);
 useEffect(()=>setSessionSearch(''),[pid,sessionTab]);
 useEffect(()=>{const target=creationFocus.current;if(!target||pid!==target.pid||!cid||conversation?.conversation.id!==cid||conversation.conversation.project_id!==target.pid||view!=='chat'||panel||newSessionProject)return;if(target.cid&&target.cid!==cid)return;if(input.current&&!input.current.disabled){creationFocus.current=null;input.current.focus();}},[pid,cid,conversation,conversationVerified,view,panel,newSessionProject]);
 async function navigateConversation(next:string,turnId?:string){
  const projectId=pidRef.current;
  try{const v=await api<ConversationView>('/conversations/'+next);if(pidRef.current!==projectId||v.conversation.project_id!==projectId)return;
   if(turnId&&!v.turns.some(t=>t.turn.id===turnId)){flash('来源回合当前不可访问');return;}
   await refreshSessions(projectId);if(pidRef.current!==projectId)return;
   workbenchJump.current=turnId||null;setConversationListCollapsed(false);setSearch('');setSessionSearch('');setSessionTab(conversationTab(v.conversation,project));setCid(next);setView('chat');setMobile(false);
   requestAnimationFrame(()=>document.querySelector('.session-select.selected')?.scrollIntoView({block:'nearest'}));
  }catch(e){flash(e);}
 }
 async function refreshArtifacts(id:string,signal?:AbortSignal){const epoch=readSnapshots.epoch,items=await api<ArtifactIndex[]>('/research-projects/'+id+'/artifacts',{signal});if(pidRef.current!==id||epoch!==readSnapshots.epoch)return;readSnapshots.set(projectReadKey(id,'artifacts'),items,epoch);setArtifacts(old=>JSON.stringify(old)===JSON.stringify(items)?old:items);}
 useEffect(()=>{let live=true;const epoch=readSnapshots.epoch;api<ManagedProject[]>('/research-projects?include_archived=true').then(p=>{if(live&&epoch===readSnapshots.epoch){readSnapshots.set('projects',p,epoch);setProjects(p);setProjectsLoading(false);setProjectsError('');setPid(old=>p.some(x=>x.id===old)?old:p.find(x=>x.status==='active'&&!x.deletion_state)?.id||p[0]?.id||'');}}).catch(e=>{if(live){setProjectsLoading(false);setProjectsError(e.message);}});refreshRuntime().catch(flash);const timer=setInterval(()=>{if(document.visibilityState==='visible')void runtimeStatusReads.current!.poll().catch(()=>{});},10000);return()=>{live=false;clearInterval(timer);};},[]);
 useEffect(()=>{
  if(!pid||!project){if(!pid){setSessions([]);setCid('');setConversation(null);}return;}
  let live=true;const controller=new AbortController(),epoch=readSnapshots.epoch;
  const cachedSessions=readSnapshots.get<ManagedConversation[]>(projectReadKey(pid,'sessions'));
  setStudy(null);setStudyProject('');setSessions(cachedSessions||[]);setSessionsLoading(true);setSessionsError('');setManaging(null);setArtifacts(readSnapshots.get<ArtifactIndex[]>(projectReadKey(pid,'artifacts'))||[]);setWorkbench(null);setSelectedArtifacts([]);setPreview(null);
  if(project.deletion_state){setCid('');setConversation(null);setSessionsLoading(false);return;}
  const target=selectionTab.current||(project.status==='archived'?'archived':'open');selectionTab.current=null;setSessionTab(target);remember('project',pid);
  const saved=remembered('conversation:'+pid);setCid(saved||'');
  formalApi<StudyView|null>('/research-projects/'+pid+'/study',{signal:controller.signal}).then(v=>{if(live){setStudy(v);setStudyProject(pid);}}).catch(e=>{if(e.name!=='AbortError')flash(e);});
  api<ManagedConversation[]>('/research-projects/'+pid+'/conversations?include_archived=true',{signal:controller.signal}).then(rows=>{if(!live||epoch!==readSnapshots.epoch)return;readSnapshots.set(projectReadKey(pid,'sessions'),rows,epoch);setSessions(rows);setSessionsError('');setSessionsLoading(false);const eligible=rows.filter(c=>conversationTab(c,project)===target&&!c.deletion_state);setCid(eligible.find(c=>c.id===cidRef.current)?.id||eligible.find(c=>c.id===saved)?.id||eligible[0]?.id||'');}).catch(e=>{if(live&&e.name!=='AbortError'){setSessionsLoading(false);setSessionsError(e.message);}});
  return()=>{live=false;controller.abort();};
 },[pid,project?.status,project?.deletion_state]);
 useEffect(()=>{
  if(!pid||!project||project.deletion_state||(view==='chat'&&!conversation))return;
  const controller=new AbortController();void refreshArtifacts(pid,controller.signal).catch(e=>{if(e.name!=='AbortError')flash(e);});return()=>controller.abort();
 },[pid,view,Boolean(conversation),project?.status,project?.deletion_state]);
 useEffect(()=>{
  if(view!=='workbench'||!pid||!project||project.deletion_state||study||project.resources.some(r=>r.adapter==='auto_research.experiment'))return;
  let live=true;const controller=new AbortController();api<WorkbenchView>('/research-projects/'+pid+'/workbench',{signal:controller.signal}).then(v=>{if(live&&pidRef.current===pid)setWorkbench(v);}).catch(e=>{if(e.name!=='AbortError')flash(e);});return()=>{live=false;controller.abort();};
 },[pid,view,Boolean(study),project?.status,project?.deletion_state,artifacts.length]);
 useEffect(()=>{
  setVerifiedConversation('');setConversationReadError('');
  if(!cid||deletionState){setDraft('');setSelectedArtifacts([]);setSelectedSkill(null);setConversation(null);return;}
  remember('conversation:'+pid,cid);setGoalMode(remembered('goal-mode:'+cid)==='single'?'single':'continuous');setDraft(remembered('draft:'+cid));setExecutionMode(remembered('execution-mode:'+cid)==='synthetic'?'synthetic':'discuss');setSelectedSkill(remembered('skill:'+cid)||null);const savedModel=remembered('model:'+cid,runtime?.model||'deepseek-v4-pro');setModel(models.length&&!models.some(m=>m.model===savedModel)?runtime?.model||models[0].model:savedModel);try{setSelectedArtifacts(JSON.parse(remembered('refs:'+cid,'[]')));}catch{setSelectedArtifacts([]);}
  setConversation(readSnapshots.get<ConversationView>(projectReadKey(pid,'conversation:'+cid))||null);
  const report=(e:Error)=>{if(e.name!=='AbortError')flash(e);};
  void refreshConversation(cid).catch(report);
  const projectId=pid,eventsController=new AbortController(),artifactRefresh=createRefreshScheduler(()=>refreshArtifacts(projectId,eventsController.signal));
  const source=new EventSource(API+'/conversations/'+cid+'/events?live=true');let pendingRefresh:ReturnType<typeof setTimeout>|undefined;
  source.onopen=()=>{void refreshConversation(cid).then(()=>artifactRefresh.request()).catch(report);};
  source.onmessage=event=>{if(document.visibilityState!=='visible')return;if(!pendingRefresh)pendingRefresh=setTimeout(()=>{pendingRefresh=undefined;void refreshConversation(cid).catch(report);},120);try{if(JSON.parse(event.data).payload?.turn_status==='completed')void artifactRefresh.request().catch(report);}catch{}};
  let lastPoll=Date.now();const poll=setInterval(()=>{if(document.visibilityState==='visible'&&(runningRef.current||source.readyState!==EventSource.OPEN||Date.now()-lastPoll>=30000)){lastPoll=Date.now();void refreshConversation(cid,true).catch(()=>{});}},4000);
  const visible=()=>{if(document.visibilityState==='visible'){lastPoll=Date.now();void refreshConversation(cid).catch(report);}};document.addEventListener('visibilitychange',visible);
  return()=>{conversationGeneration.current++;refreshQueue.current?.scheduler.dispose();refreshQueue.current?.controller.abort();artifactRefresh.dispose();eventsController.abort();source.close();clearInterval(poll);clearTimeout(pendingRefresh);document.removeEventListener('visibilitychange',visible);};
 },[cid,deletionState]);
 useEffect(()=>{const media=window.matchMedia('(max-width:760px)');const change=()=>{setCompact(media.matches);setMobile(false);};media.addEventListener('change',change);return()=>media.removeEventListener('change',change);},[]);
 useEffect(()=>{remember('project-collapsed',String(projectCollapsed));},[projectCollapsed]);
 useEffect(()=>{if(!mobile)return;const close=(event:KeyboardEvent)=>{if(event.key==='Escape'&&!document.querySelector('dialog[open]')){setMobile(false);setTimeout(()=>projectToggle.current?.focus(),0);}};window.addEventListener('keydown',close);return()=>window.removeEventListener('keydown',close);},[mobile]);
 function collapseProjects(){if(compact)setMobile(false);else setProjectCollapsed(true);setTimeout(()=>projectToggle.current?.focus(),0);}
 function expandProjects(){if(compact)setMobile(true);else setProjectCollapsed(false);setTimeout(()=>projectCollapse.current?.focus(),0);}
 useEffect(()=>{remember('view',view);},[view]);
 useEffect(()=>{if(notice){const t=setTimeout(()=>setNotice(''),6500);return()=>clearTimeout(t);}},[notice]);
 useEffect(()=>{if(workbenchJump.current&&history.current?.jumpTo(workbenchJump.current))workbenchJump.current=null;},[view,cid,turns.length,turns.at(-1)?.text]);
 function editDraft(text:string){setDraft(text);if(cid)remember('draft:'+cid,text);}
 function updateRefs(ids:string[]){setSelectedArtifacts(ids);if(cid)remember('refs:'+cid,JSON.stringify(ids));}
 function writeGoalReply(text?:string){
  if(busy||running||readOnly||!cid)return;
  if(text&&!draft.includes(text))editDraft(draft.trim()?draft+'\n\n'+text:text);
  requestAnimationFrame(()=>input.current?.focus());
 }
 async function projectCreated(projectId:string,conversationId?:string){readSnapshots.clear();
  await refreshProjects();
  if(conversationId)remember('conversation:'+projectId,conversationId);
  selectionTab.current='open';setSessionTab('open');setSearch('');setSessionSearch('');setConversationListCollapsed(false);
  creationFocus.current={pid:projectId,cid:conversationId};setPid(projectId);setView('chat');setPanel(null);setProjectCollapsed(false);setMobile(false);
 }
 async function conversationCreated(created:Conversation){readSnapshots.clear();
  if(pidRef.current!==created.project_id)throw Error('当前项目已变化，请从所属项目查看新会话。');
  setSessions(rows=>[created,...rows.filter(row=>row.id!==created.id)]);
  setProjects(rows=>rows.map(p=>p.id===created.project_id?{...p,open_conversations:(p.open_conversations??0)+1}:p));
  creationFocus.current={pid:created.project_id,cid:created.id};setSessionTab('open');setSearch('');setSessionSearch('');setConversationListCollapsed(false);setCid(created.id);setView('chat');setNewSessionProject(null);setMobile(false);
 }
 async function changeGoalMode(value:string){
  const mode=value as 'single'|'continuous';
  try{if(mode==='single'&&cid){const goal=await formalApi<import('./generated').GoalView|null>('/conversations/'+cid+'/goal');if(goal&&['active','waiting'].includes(goal.state))await formalApi('/conversations/'+cid+'/goal',{method:'POST',body:JSON.stringify({action:'pause',expected_revision:goal.revision})});}setGoalMode(mode);remember('goal-mode:'+cid,mode);}
  catch(e){flash(e);}
 }
 async function send(){if(!draft.trim()||!cid||!conversation||!conversationVerified||studyProject!==pid||busy||selection.busy||running||readOnly)return;
 if(study){setBusy(true);try{const stage=await formalApi<import('./generated').ResearchStageView|null>('/conversations/'+cid+'/stage');const review=stage?.manuscript_review;
 if(stage?.conversation_id===cid&&review?.status==='awaiting_review'){
  if(/^(继续|下一步|好|好的|同意|通过|确认|开始)[。！!？?]?$/.test(draft.trim())){window.dispatchEvent(new CustomEvent('pathoreason:open-manuscript-review',{detail:cid}));flash('请先查看当前稿件版本，再选择通过、退回或补充事实。');return;}
  const signature='manuscript_feedback:'+draft.trim();if(!pending.current||pending.current.cid!==cid||pending.current.signature!==signature)pending.current={cid,signature,key:requestId()};
  await formalApi('/conversations/'+cid+'/manuscript-review',{method:'POST',body:JSON.stringify({request_key:pending.current.key,expected_revision:review.revision,action:'clarify',comment:draft.trim()})});window.dispatchEvent(new CustomEvent('pathoreason:stage-changed',{detail:cid}));pending.current=null;remember('draft:'+cid,'');setDraft('');await refreshConversation(cid);return;
 }
  const supplementAction=supplementIntent(draft);
  if(stage?.conversation_id===cid&&stage.stage_id==='analysis'&&stage.status==='ready'&&supplementAction&&supplementAction!=='return'){
   if(supplementAction==='draft'){const next=await formalApi<import('./generated').ResearchStageView>('/conversations/'+cid+'/stage/switch',{method:'POST',body:JSON.stringify({expected_revision:stage.revision})});remember('draft:'+cid,'');setDraft('');await navigateConversation(next.conversation_id);}
   else window.dispatchEvent(new CustomEvent('pathoreason:open-supplement',{detail:{cid,planning:supplementAction==='plan',text:supplementPlanText(draft)}}));
   return;
  }
  if(stage?.conversation_id===cid&&stage.stage_id==='innovation'&&stage.supplement?.status!=='returned'&&stage.supplement&&supplementAction==='return'){
   const goal=await formalApi<import('./generated').GoalView>('/conversations/'+cid+'/goal');
   const signature='supplement_return:'+JSON.stringify([stage.revision,goal.revision]);if(!pending.current||pending.current.cid!==cid||pending.current.signature!==signature)pending.current={cid,signature,key:requestId()};
   try{const next=await supplementRequest(cid,'return',{request_key:pending.current.key,expected_revision:stage.revision,expected_goal_revision:goal.revision},stage.supplement.id);pending.current=null;remember('draft:'+cid,'');setDraft('');await navigateConversation(next.conversation_id);}catch(e){const m=e instanceof Error?e.message:String(e);flash(supplementErrors[m]||m);}return;
  }
  const boundaryIntent=nextStepIntent(draft);
  if(stage?.conversation_id===cid&&stage.stage_id==='innovation'&&boundaryIntent){
   const loop=await formalApi<import('./generated').LoopView|null>('/conversations/'+cid+'/innovation-loop');
   if(loop?.next_step){
    if(boundaryIntent==='choose'){window.dispatchEvent(new CustomEvent('pathoreason:open-research-next-step',{detail:cid}));return;}
    const signature='loop_advance:'+JSON.stringify([loop.id,loop.revision,loop.next_step.workflow_revision,loop.next_step.goal_revision]);
    if(!pending.current||pending.current.cid!==cid||pending.current.signature!==signature)pending.current={cid,signature,key:requestId()};
    try{const next=await advanceResearch(cid,loop,pending.current.key);pending.current=null;remember('draft:'+cid,'');setDraft('');await navigateConversation(next.conversation_id);}catch(e){const message=e instanceof Error?e.message:String(e);flash(nextStepErrors[message]||message);}
    return;
   }
  }
 const innovationIntent=innovationEntryIntent(draft);
 if((/^(继续|下一阶段|进入下一阶段|继续下一阶段|切换会话|切换并继续)[。！!？?]?$/.test(draft.trim())||innovationIntent&&stage?.stage_id==='baseline')&&stage?.status==='ready'&&stage.conversation_id===cid){
  if(stage.stage_id==='baseline'&&!innovationIntent){window.dispatchEvent(new CustomEvent('pathoreason:choose-innovation-mode',{detail:cid}));return;}
  const next=await formalApi<import('./generated').ResearchStageView>('/conversations/'+cid+'/stage/switch',{method:'POST',body:JSON.stringify({expected_revision:stage.revision,...(innovationIntent?{innovation_mode:innovationIntent.mode,innovation_preferences:innovationIntent.preferences}:{})})});remember('draft:'+cid,'');setDraft('');await navigateConversation(next.conversation_id);return;
 }
 }catch(e){flash(e);return;}finally{setBusy(false);}}

let message;try{message=resolveSkillMessage(draft,selectedSkill,commandSkills);}catch(e){flash(e);return;}setBusy(true);const id=cid,body={text:message.text,model,...route,...(effectiveEffort?{reasoning_effort:effectiveEffort}:{}),...(outputLimit?{output_limit_tokens:outputLimit}:{}),skill_id:message.skillId,artifact_ids:selectedArtifacts,execution_mode:study?'research':executionMode,...(study?{goal_mode:goalMode}:{})};const signature=JSON.stringify(body);if(!pending.current||pending.current.cid!==id||pending.current.signature!==signature)pending.current={cid:id,signature,key:requestId()};try{await api<TurnView>('/conversations/'+id+'/turns',{method:'POST',body:JSON.stringify({...body,request_key:pending.current.key})});pending.current=null;remember('draft:'+id,'');remember('refs:'+id,'[]');remember('skill:'+id,'');if(cidRef.current===id){setDraft('');setSelectedArtifacts([]);setSelectedSkill(null);}await refreshConversation(id);}catch(e){flash(e);}finally{setBusy(false);}}
 async function chooseGuidance(guidance:GuidanceView,option:Choice){
  if(choiceLock.current||busy||selection.busy||running||readOnly||!cid||!conversation)return;
  choiceLock.current=true;setBusy(true);const id=cid;
  const text=option.label+(option.description?'：'+option.description:'');
  try{await api<TurnView>('/conversations/'+id+'/turns',{method:'POST',body:JSON.stringify({request_key:'choice_'+guidance.id,text,model,...route,...(effectiveEffort?{reasoning_effort:effectiveEffort}:{}),...(outputLimit?{output_limit_tokens:outputLimit}:{}),skill_id:null,artifact_ids:guidance.artifact_ids,execution_mode:'research',goal_mode:goalMode,guidance_selection:{guidance_id:guidance.id,option_id:option.id}})});await refreshConversation(id);}
  catch(e){flash(e);await refreshConversation(id).catch(()=>{});}
  finally{choiceLock.current=false;setBusy(false);}
 }
 async function stop(){if(!running||!conversationVerified)return;try{await api('/turns/'+running.turn.id+'/interrupt',{method:'POST'});await refreshConversation(cid);}catch(e){flash(e);}}
 function cite(artifact:ArtifactIndex){setPreview(null);setView('chat');updateRefs(selectedArtifacts.includes(artifact.id)?selectedArtifacts:[...selectedArtifacts,artifact.id]);editDraft(draft+(draft?'\n':'')+'请结合《'+artifact.title+'》解释：');input.current?.focus();}
 const openArtifact=useCallback(async(id:string)=>{const selectedPid=pid;try{const record=await resolveArtifact(selectedPid,id);if(pidRef.current===selectedPid)setPreview(record.artifact);}catch(e){setNotice(e instanceof Error?e.message:String(e));}},[pid]);
 function markdown(text:string){return <Markdown text={text} onArtifact={openArtifact}/>;}
 return <div className="app-shell">
 <aside className="navigation-rail" aria-label="固定导航">
  <span className="rail-brand" title="PathoReason" aria-label="PathoReason">Pr</span>
  <nav className="workspace-nav" aria-label="工作区导航">{([{id:'chat',label:'执行操作台',icon:'chat'},{id:'map',label:'研究脉络',icon:'tree'},{id:'workbench',label:'研究工作台',icon:'grid'},{id:'data',label:'数据查询',icon:'database'},{id:'tools',label:'指南与工具',icon:'doc'},{id:'hardware',label:'硬件设备',icon:'hardware'}] as const).map(item=><button key={item.id} aria-label={item.label} data-tooltip={item.label} aria-current={view===item.id?'page':undefined} className={view===item.id?'active':''} onClick={()=>{setView(item.id);setMobile(false);}}><Icon name={item.icon}/></button>)}</nav>
  <div className="rail-bottom">{!projectsVisible&&<button ref={projectToggle} className="rail-settings project-toggle" aria-label="展开项目空间" data-tooltip="展开项目空间" aria-controls="project-space" aria-expanded={projectsVisible} onClick={expandProjects}><Icon name="expand"/></button>}<button className="rail-settings" aria-label="连接与模型设置" data-tooltip="连接与模型设置" onClick={()=>{setPanel('settings');setMobile(false);}}><Icon name="settings"/><span className={'connection-dot status-'+connectionTone}/></button></div>
 </aside>
 {compact&&mobile&&<button className="drawer-shade" aria-label="关闭项目空间" onClick={()=>{setMobile(false);setTimeout(()=>projectToggle.current?.focus(),0);}}/>}
 <div className={'project-space-shell'+(projectsVisible?' is-open':' is-collapsed')} aria-hidden={!projectsVisible} ref={node=>{if(node)node.inert=!projectsVisible;}}>
 <aside id="project-space" aria-label="项目空间" className="sidebar project-sidebar">
  <header className="project-space-header"><div><strong className="project-wordmark">Patho<span className="project-wordmark-reason">Reason</span></strong><small>项目空间</small></div><button ref={projectCollapse} className="icon-button" aria-label="向左折叠项目空间" title="向左折叠项目空间" aria-controls="project-space" aria-expanded="true" onClick={collapseProjects}><Icon name="collapse"/></button></header>
  <ProjectSpace projects={projects} sessions={sessions} pid={pid} cid={cid} tab={sessionTab} projectsLoading={projectsLoading} sessionsLoading={sessionsLoading} projectsError={projectsError} sessionsError={sessionsError} busy={busy} search={search} onSearch={setSearch} sessionSearch={sessionSearch} onSessionSearch={setSessionSearch} collapsed={conversationListCollapsed} visible={projectsVisible} onToggle={()=>setConversationListCollapsed(value=>!value)} onTab={setSessionTab} onSelectProject={selectProject} onSelectSession={session=>{setCid(session.id);setView('chat');setMobile(false);}} onManageProject={setManagingProject} onManageSession={setManaging} onNewProject={()=>{setPanel('new-project');}} onNewSession={setNewSessionProject} onRetryProjects={()=>refreshProjects().catch(()=>{})} onRetrySessions={()=>refreshSessions(pid).catch(()=>{})}/>
  <div className="project-space-footer"><span className={'connection-dot status-'+connectionTone}/><span>{runtime?.environment||'bxn-server'}</span></div>
 </aside>
 </div>
 <main className="main-area">
 {view==='chat'?<ResearchStageProvider key={cid} cid={cid} enabled={Boolean(study&&cid&&!deletionState)} running={Boolean(running)}><section className="chat-layout"><div className="chat-title"><div className="chat-title-heading"><h1 title={conversation?.conversation.title}>{conversation?.conversation.title||project?.title||'研究对话'}</h1></div><div className="chat-title-actions">{study&&cid&&!deletionState&&<StagePanel key={cid} cid={cid} readOnly={Boolean(readOnly)} running={Boolean(running)} onChange={()=>refreshConversation(cid).catch(flash)} onError={flash} onNavigate={next=>navigateConversation(next)}/>}<button className={'runtime-badge status-'+connectionTone} onClick={()=>setPanel('settings')}><span className="connection-dot"/>{ready?(runtime?.runtime==='codex'?'Codex 已连接':'OpenCode 已连接'):'连接待配置'}<Icon name="down"/></button></div></div>
 <ConversationHistory key={cid} ref={history} turns={turns}>{conversation?.context?.handoff&&<div className="handoff-boundary">快照交接 · {String(conversation.context.handoff.source_runtime)} → {runtime?.runtime} · 历史操作不会重放</div>}{runtime?.business_enabled!==false&&project&&!project.resources.length&&!study&&<BusinessPanel pid={pid} onChange={()=>refreshArtifacts(pid).catch(flash)} onPrompt={businessPrompt} onArtifact={businessArtifact}/>}{deletionState?<div className="empty-state"><h2>会话清理未完成</h2></div>:turns.length===0&&Boolean(pid)&&(!conversationVerified||studyProject!==pid)?<div className="empty-state"><ReadState label="正在恢复项目与会话…"/></div>:turns.length===0?<div className="empty-state"><div className="empty-symbol"><Icon name="chat"/><span className="spark">✧</span></div><h2>开始研究对话</h2><div className="suggestions">{(study?['按项目目标检查现有数据，提出研究方案并准备对应任务，暂不训练','查看当前研究任务、已完成准备与下一步']:((project?.resources.length||runtime?.business_enabled===false)?['整理当前研究结论与证据边界','解释实例上下文与共享查询的差别','概括稿件中仍需作者确认的事项']:['接入一个独立 CPU 合成 MIL 任务并生成方案，等待我确认后执行','查看当前合成研究任务的状态'])).map((text,i)=><button key={text} onClick={()=>{if(study){editDraft(text);}else if(project?.resources.length||runtime?.business_enabled===false){editDraft(text);const s=skills.find(s=>s.id==='results_explanation');if(s)selectExplicitSkill(s.id);}else businessPrompt(text);}}><Icon name={i===1?'grid':'doc'}/><span>{text}</span><span>↗</span></button>)}</div>{artifacts.length>0&&<button className="text-link" onClick={()=>setView('workbench')}>{artifacts.length} 份成果已绑定 · 查看研究工作台 →</button>}</div>:<div className="messages">{turns.map(t=><article className="turn" id={t.turn.id} tabIndex={-1} key={t.turn.id}><div className={t.origin==='goal'?'automatic-turn':'user-message'}>{t.origin==='goal'?<><span>系统自动推进 · 沿用当前目标与授权</span><TimeEvidence value={t.turn.created_at} label="开始"/></>:<><span className="user-message-meta">你<TimeEvidence value={t.turn.created_at} label="提交"/></span><div>{t.user_text}</div></>}</div><div className="agent-message"><div className="agent-body"><div className="agent-meta"><span className="agent-avatar">Pr</span><strong>PathoReason</strong><span className="model-meta">{modelDisplayName(t.turn.model.model)}</span><span className={'turn-status status-badge status-'+statusTone(t.turn.status)}>{statusText[t.turn.status]}</span>{!active(t.turn.status)&&<TimeEvidence value={t.turn.finished_at} label="结束"/>}</div><TurnProcess view={t}/>{t.text?<div className="markdown">{markdown(t.text)}</div>:null}{t.turn.error_code&&<div className={'turn-error status-'+statusTone(t.turn.status)}>{ERROR[t.turn.error_code]||'本轮未完成（'+t.turn.error_code+'）。'}{t.turn.status==='recovery_required'&&<button onClick={()=>api('/turns/'+t.turn.id+'/reconcile',{method:'POST'}).catch(flash)}>核对并恢复</button>}{['failed','interrupted','recovery_required'].includes(t.turn.status)&&artifacts.length>0&&<button onClick={()=>setView('workbench')}>查看已有成果</button>}</div>}{t.guidance&&<Guidance value={t.guidance} disabled={busy||Boolean(running)||readOnly} onChoose={option=>chooseGuidance(t.guidance!,option)} onWrite={()=>input.current?.focus()}/>}{t.report_id&&<button className="report-card" onClick={()=>{const a=artifacts.find(a=>a.id===t.report_id);if(a)setPreview(a);}}><Icon name="doc"/><span>研究解读报告</span><span>↗</span></button>}</div></div></article>)}</div>}</ConversationHistory>
 {study&&<NativePermissions cid={cid} active={Boolean(running)&&conversationVerified}/>}<div className="composer-area">{study?.research_mode==='paper_guided'&&<PaperGuidancePanel key={pid} pid={pid} compact canEdit={!readOnly&&!running&&!busy} onDiscuss={(text,ids)=>{editDraft(draft?draft+'\n\n'+text:text);updateRefs([...new Set([...selectedArtifacts,...ids])]);setTimeout(()=>input.current?.focus(),0);}}/>}{study&&cid&&!deletionState&&<GoalPanel onOpenModelSettings={()=>setPanel('settings')} outputSettings={{model,reasoning_effort:effectiveEffort,output_limit_tokens:outputLimit}} selection={managed?selection:undefined} key={cid} latestTurn={turns.at(-1)} replyDisabled={busy||!ready} onReply={writeGoalReply} onChooseGuidance={chooseGuidance} onOutputSettings={(nextModel,nextEffort,nextLimit)=>{const outputKey='output:'+cid+':'+nextModel,effortKey='reasoning:'+cid+':'+nextModel;setOutputChoices(old=>({...old,[outputKey]:nextLimit}));setEffortChoices(old=>({...old,[effortKey]:nextEffort}));remember(outputKey,String(nextLimit));remember(effortKey,nextEffort);setModel(nextModel);remember('model:'+cid,nextModel);}} budgetRefresh={budgetRefresh} onBudget={()=>setBudgetOpen(true)} cid={cid} readOnly={Boolean(readOnly)} running={Boolean(running)} onChange={()=>refreshConversation(cid).catch(flash)} onError={flash} onNavigate={next=>navigateConversation(next)}/>}{project?.compatibility_notice&&<div className="connection-note" role="status">{project.compatibility_notice}</div>}{readOnly&&<div className="conversation-lifecycle-note" role={restoring?'status':undefined}><span>{restoring?(conversationReadError?'会话更新失败，保留上次内容。':'正在更新会话…'):project?.deletion_state?'项目清理未完成，请核对清理进度。':project?.status==='archived'?'项目已归档，恢复项目后可继续对话。':deletionState?'会话清理未完成，暂不可读取或继续对话。':'会话已归档，恢复后可继续对话。'}</span>{restoring?<button className="outline-button" onClick={()=>refreshConversation(cid).catch(flash)}>重新读取</button>:project&&(project.status==='archived'||project.deletion_state)?<button className="outline-button" onClick={()=>setManagingProject(project)}>{project.deletion_state?'核对清理':'管理项目'}</button>:selectedConversation&&<button className="outline-button" onClick={()=>setManaging(selectedConversation)}>{deletionState?'核对清理':'管理会话'}</button>}</div>}{!ready&&<div className="connection-note"><span>配置当前引擎连接后，即可开始研究对话。</span><button onClick={()=>setPanel('settings')}>连接设置 →</button></div>}<div className="composer">{(selectedSkill||selectedArtifacts.length>0)&&<div className="composer-tags">{selectedSkill&&<button onClick={()=>{setSelectedSkill(null);remember('skill:'+cid,'');}}><Icon name="doc"/>{skills.find(s=>s.id===selectedSkill)?.title||'结果解读'}<span>×</span></button>}{selectedArtifacts.map(a=><button key={a} onClick={()=>updateRefs(selectedArtifacts.filter(x=>x!==a))}><Icon name="link"/>{artifacts.find(x=>x.id===a)?.title}<span>×</span></button>)}</div>}<SkillCommandInput key={cid} inputRef={input} disabled={!cid||!conversation||busy||readOnly} locked={busy||Boolean(running)} value={draft} onChange={editDraft} onSelect={selectExplicitSkill} onSubmit={send} options={commandSkills}/><div className="composer-toolbar"><div className="composer-controls"><ComposerSelect label="选择基模" triggerLabel="模型" variant="model" icon={<ComposerSettingIcon name="model"/>} value={model} options={selection.value?selection.value.reasoning_options.map(m=>({value:m.model,label:modelDisplayName(m.model),group:selection.value?.provider_profiles?.find(p=>p.id===selection.value?.provider_id)?.title})):models.length?models.map(m=>({value:m.model,label:modelDisplayName(m.model)})):[{value:'deepseek-v4-pro',label:modelDisplayName('deepseek-v4-pro')}]} disabled={selection.busy||busy||Boolean(readOnly)} onChange={value=>{if(managed){void selection.change({model:value}).catch(flash);}else{setModel(value);remember('model:'+cid,value);}}}/>{reasoning&&effectiveEffort&&<ComposerSelect label="思考强度" triggerLabel="思考" intensity={effectiveEffort} icon={<ComposerSettingIcon name="thinking"/>} variant="mode" value={effectiveEffort} options={reasoning.efforts.map(value=>({value,label:effortLabels[value]}))} disabled={selection.busy||busy||Boolean(readOnly)} onChange={value=>{if(managed){void selection.change({model,reasoning_effort:value as 'none'|'low'|'high'|'max'}).catch(flash);return;}setEffortChoices(previous=>({...previous,[effortKey]:value}));remember(effortKey,value);}}/>}{study&&<ComposerSelect label="推进方式" triggerLabel={goalMode==='continuous'?'持续':'单次'} icon={<ComposerSettingIcon name={goalMode}/>} variant="mode" value={goalMode} disabled={busy||Boolean(running)||Boolean(readOnly)} options={[{value:'continuous',label:'持续推进（共用项目额度）'},{value:'single',label:'单次执行'}]} onChange={changeGoalMode}/>}{study&&cid&&!deletionState&&<BudgetSettings key={"budget:"+cid} cid={cid} open={budgetOpen} onOpen={setBudgetOpen} readOnly={Boolean(readOnly)} running={Boolean(running)} onSaved={v=>{setStudy(v);setBudgetRefresh(n=>n+1);refreshConversation(cid).catch(flash);}}/>}{study&&cid&&!readOnly&&<PermissionSettings key={cid} cid={cid} active={Boolean(running)}/>}{study&&cid&&!deletionState&&<GpuSelector key={'gpu:'+cid} cid={cid} disabled={busy||Boolean(running)||Boolean(readOnly)}/>}{studyProject===pid&&<Info text={study?'新目标在项目额度内持续推进，有效进展逐轮核对；已有目标沿用原限制，可在额度中调整。工具执行遵循当前对话权限设置，科研流程与审核门禁保持。':'合成验证允许在当前独立项目中接入任务、生成和修订方案。执行须在后续回合确认；仅使用 CPU 合成数据，最多 600 秒、1 次恢复。'}/>}</div>{running?<button className="send-button" onClick={stop} disabled={running.turn.status==='interrupt_requested'||!conversationVerified}><Icon name="stop"/>停止</button>:<button className="send-button" aria-label="发送消息" onClick={send} disabled={!draft.trim()||!cid||!conversation||!conversationVerified||studyProject!==pid||selection.busy||busy||!ready||readOnly}><Icon name="arrow"/></button>}</div></div><div className="composer-footer"><ContextIndicator context={conversation?.conversation.id===cid?conversation.context:null}/><button className="text-link" disabled={!cid||readOnly} onClick={()=>setPanel('context')}>上下文与交接</button></div></div></section></ResearchStageProvider>:view==='data'?<Suspense fallback={<section className="workbench rw" aria-label="数据查询" aria-busy="true"><ReadState label="正在打开数据查询…"/></section>}><DataBrowser pid={pid} conversationId={cid} projectTitle={project?.title||''} canSave={Boolean(project)&&project?.status==='active'&&!project?.deletion_state} canDiscuss={Boolean(study&&cid&&conversation)&&!readOnly&&!running&&!busy} onDiscuss={text=>{setView('chat');setExecutionMode('research');editDraft(draft?draft+'\n\n'+text:text);setSelectedSkill('pathology-data-api');remember('skill:'+cid,'pathology-data-api');setTimeout(()=>input.current?.focus(),0);}}/></Suspense>:view==='map'?<ResearchMap onInnovation={(loopId,nodeId)=>{setInnovationFocus({projectId:pid,loopId,nodeId,requestId:Date.now()});setView('workbench');}} paperGuided={study?.research_mode==='paper_guided'} structuredWorkbench={Boolean(study||project?.resources.some(r=>r.adapter==='auto_research.experiment'))} key={pid} pid={pid} projectTitle={project?.title||''} onConversation={navigateConversation} onArtifact={businessArtifact}/>:view==='hardware'?<HardwarePage/>:view==='tools'?<Suspense fallback={<section className="workbench rw" aria-label="指南与工具" aria-busy="true"><ReadState label="正在打开指南与工具…"/></section>}><UsageGuide key={pid+':'+cid} skills={skills} categories={categories} context={guideContext} cid={cid} projectTitle={project?.title||''} onAction={openGuideAction}/></Suspense>:study?.research_mode==='paper_guided'?<section className="workbench rw"><div className="workbench-content rw-content"><header className="rw-heading"><h1>研究工作台</h1></header><PaperGuidancePanel key={pid} pid={pid} canEdit={!readOnly&&!running&&!busy} onDiscuss={(text,ids)=>{setView('chat');editDraft(draft?draft+'\n\n'+text:text);updateRefs([...new Set([...selectedArtifacts,...ids])]);setTimeout(()=>input.current?.focus(),0);}}/><StudySummary study={study}/></div></section>:(study||project?.resources.some(r=>r.adapter==='auto_research.experiment'))?<ResearchWorkbench key={pid} pid={pid} innovationFocus={innovationFocus?.projectId===pid?innovationFocus:undefined} projectTitle={project?.title} onTrainingConversation={next=>navigateConversation(next)} studySummary={study?<StudySummary study={study}/>:undefined} canDiscuss={Boolean(cid)&&!readOnly} onArtifact={businessArtifact} onTurn={t=>navigateConversation(t.conversation_id,t.id)} onDiscuss={(text,ids)=>{setView('chat');setExecutionMode('research');editDraft(draft?draft+'\n\n'+text:text);updateRefs([...new Set([...selectedArtifacts,...ids])]);setTimeout(()=>input.current?.focus(),0);}}/>:<section className="workbench"><div className="workbench-content"><div className="workbench-heading"><div><h1>研究工作台</h1></div><button className="outline-button" onClick={()=>setView('chat')}><Icon name="chat"/>回到对话</button></div>{runtime?.business_enabled!==false&&project&&!project.resources.length&&!study&&<BusinessPanel pid={pid} workbench onChange={()=>refreshArtifacts(pid).catch(flash)} onPrompt={businessPrompt} onArtifact={businessArtifact}/>} {study&&<StudySummary study={study}/>} {workbench?.facts.length?<div className="facts">{[...workbench.facts].sort((a,b)=>(factOrder.indexOf(a.label)<0?99:factOrder.indexOf(a.label))-(factOrder.indexOf(b.label)<0?99:factOrder.indexOf(b.label))).map(f=><div key={f.label} className={f.label==='完整研究目标'?'fact-primary':''}><span>{f.label}</span><strong className={/^\d+$/.test(f.value)?'metric-number':'status-text status-'+factTone(f.label,f.value)}>{f.value}</strong></div>)}</div>:null}{Boolean(workbench?.stages.length)&&<section className="stage-section"><div className="section-heading"><h2>来源流程</h2><Info text={workbench?.stage_note||'原流程记录'}/></div><div className="stages">{workbench?.stages.map((s,i)=><div key={s.id} className={s.current?'current':''}><span className="stage-index">{s.current?<Icon name="check"/>:String(i+1).padStart(2,'0')}</span><div><strong>{s.title}</strong><small>{s.kind}{s.current?' · 来源当前阶段':''}</small></div></div>)}</div></section>}{project?.resources.some(r=>r.adapter==='auto_research.experiment')&&<LegacyHistory pid={pid}/>}<div className="section-heading"><h2>研究成果 <span>{artifacts.length}</span></h2></div><div className="artifact-grid">{artifacts.map(a=><button className="artifact-card" key={a.id} onClick={()=>setPreview(a)}>{a.media_type.startsWith('image/')?<div className="artifact-image"><img src={API+'/research-projects/'+pid+'/artifacts/'+a.id+'/content'} alt={a.title}/></div>:<div className={'artifact-cover '+(a.media_type==='application/pdf'?'pdf':'')}><Icon name="doc"/><span>{a.media_type==='application/pdf'?'PDF':a.media_type==='text/csv'?'CSV':a.media_type==='application/json'?'JSON':'MD'}</span></div>}<div className="artifact-info"><ArtifactHeading title={a.title}/><div><span>{a.schema_version==='pathoreason/3'?'研究产物 · 字节已核验':a.schema_version==='pathoreason/2'?'合成验证 · 字节已核验':a.storage_root==='pathoreason_artifacts'?'Agent 生成 · 待核对':'原始来源 · 字节已核验'}</span><span>↗</span></div></div></button>)}</div></div></section>}
 </main>
 {notice&&<div className="toast" role="status">{notice}<button aria-label="关闭提示" onClick={()=>setNotice('')}>×</button></div>}
 {managingProject&&<ProjectActions key={managingProject.id} project={managingProject} onChange={projectChanged} close={()=>setManagingProject(null)}/>}
 {managing&&<ConversationActions key={managing.id} conversation={managing} onChange={lifecycleChanged} close={()=>setManaging(null)}/>}
 {panel==='new-project'&&<ProjectCreationDialog server={runtime?.environment==='bxn-server'} close={()=>setPanel(null)} onCreated={projectCreated}/>}
 {newSessionProject&&<ConversationCreationDialog project={newSessionProject} close={()=>setNewSessionProject(null)} onCreated={conversationCreated} onInspect={async()=>{await refreshSessions(newSessionProject.id);setSearch('');setSessionSearch('');setSessionTab('open');setConversationListCollapsed(false);}}/>}
 {panel==='context'&&<Dialog title="上下文与交接" close={()=>setPanel(null)}><ContextPanel cid={cid} model={model} models={models} running={Boolean(running)} onImport={async projectId=>{setProjects(await api<ManagedProject[]>('/research-projects?include_archived=true'));setPid(projectId);setPanel(null);setView('chat');}}/></Dialog>}
 {panel==='settings'&&<Settings projectTitle={project?.title} outputSettings={!managed&&outputOption&&outputLimit?<OutputLimitSettings option={outputOption} value={outputLimit} busy={busy||Boolean(readOnly)} onChange={n=>{setOutputChoices(old=>({...old,[outputKey]:n}));remember(outputKey,String(n));}}/>:undefined} selection={selection} runtime={runtime} close={()=>setPanel(null)} onReload={async()=>{await refreshRuntime(true);}} flash={flash}/>}
 {preview&&<Preview key={preview.id} artifact={preview} pid={pid} close={()=>setPreview(null)} cite={()=>cite(preview)} markdown={markdown}/>}
 </div>;
}
function Preview({artifact:a,pid,close,cite,markdown}:{artifact:ArtifactIndex;pid:string;close:()=>void;cite:()=>void;markdown:(text:string)=>ReactNode}){const [text,setText]=useState(''),[error,setError]=useState('');const url=API+'/research-projects/'+pid+'/artifacts/'+a.id+'/content';useEffect(()=>{if(a.media_type.startsWith('text/')||a.media_type==='application/json'){fetch(url).then(async r=>{if(!r.ok)throw new Error('无法读取成果，来源可能已变化。');return r.text();}).then(setText).catch(e=>setError(e.message));}},[url]);return <Dialog title={a.title} close={close} wide className="artifact-preview"><div className="artifact-preview-body preview-scroll" tabIndex={0} role="region" aria-label="成果预览内容"><div className="preview-toolbar"><span className={'tag status-badge status-'+statusTone(a.schema_version==='pathoreason/2'?'passed':a.storage_root==='pathoreason_artifacts'?'pending':'passed')}>{a.schema_version==='pathoreason/3'?'研究产物 · 待审核':a.schema_version==='pathoreason/2'?'合成验证 · 已核验':a.storage_root==='pathoreason_artifacts'?'生成报告 · 待核对':'来源文件 · 已核验'}</span><div><a className="outline-button" href={url+'?download=true'}>下载</a><button className="primary-button" onClick={cite}><Icon name="chat"/>引用到对话</button></div></div><div className={"preview-content"+(a.media_type==='application/pdf'?' preview-content-pdf':'')}>{error?<p role="alert">{error}</p>:a.media_type==='application/pdf'?<iframe title="论文 PDF 预览" src={url}/>:a.media_type.startsWith('image/')?<img src={url} alt={a.title}/>:a.media_type==='application/json'?<pre>{text?JSON.stringify(JSON.parse(text),null,2):'正在读取…'}</pre>:<div className="markdown">{markdown(text)}</div>}</div><div className="preview-foot"><span>{(a.size_bytes/1024).toFixed(1)} KB</span><Provenance pid={pid} aid={a.id}/></div></div></Dialog>;}
