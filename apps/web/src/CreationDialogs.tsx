import {useEffect,useId,useRef,useState,type ReactNode} from 'react';
import {ComposerSelect} from './ComposerSelect';
import {Info} from './BusinessPanel';
import {requestId} from './requestId';
import type {Conversation,ConversationTitleView,ManagedProject,ResearchProject,StudyView} from './generated';
import './projectSpace.css';

const messages:Record<string,string>={project_archived:'项目已归档，请先恢复项目。',project_deleted:'项目已删除。',project_deletion_pending:'项目清理尚未完成。',formal_server_only:'正式试验仅在服务器开放。',idempotency_key_conflict:'创建参数已变化，请先核对原来的创建结果。',conversation_title_changed:'会话名称已在其他窗口修改，请在会话管理中核对。'};
class RequestFailure extends Error{constructor(message:string,readonly status?:number){super(message);}}
async function request<T>(url:string,body?:unknown,method='POST'):Promise<T>{
 let response:Response;
 try{response=await fetch(url,{method:body===undefined?'GET':method,headers:{'Content-Type':'application/json'},...(body===undefined?{}:{body:JSON.stringify(body)})});}
 catch{throw new RequestFailure('连接中断，创建结果尚未确认。');}
 const value=await response.json().catch(()=>null);
 if(!response.ok){const detail=typeof value?.detail==='string'?value.detail:'';throw new RequestFailure(messages[detail]||(response.status===422?'请检查名称、研究目标和额度的填写范围。':'请求未完成，请核对后重试。'),response.status);}
 if(!value)throw new RequestFailure('响应不完整，创建结果尚未确认。');
 return value;
}
function uncertain(error:unknown){return !(error instanceof RequestFailure)||error.status===undefined||error.status>=500;}
function message(error:unknown){return error instanceof Error?error.message:'请求未完成。';}

function Frame({title,busy,close,children}:{title:string;busy:boolean;close:()=>void;children:ReactNode}){
 const ref=useRef<HTMLDialogElement>(null),id=useId();
 useEffect(()=>{const dialog=ref.current!,previous=document.activeElement;dialog.showModal();return()=>{dialog.close();if(previous instanceof HTMLElement&&previous.isConnected)previous.focus();};},[]);
 return <dialog ref={ref} className="creation-dialog" aria-labelledby={id} onCancel={e=>{e.preventDefault();if(!busy)close();}} onClick={e=>{if(e.target===ref.current&&!busy)close();}}><header><h2 id={id}>{title}</h2><button className="icon-button" aria-label="关闭" disabled={busy} onClick={close}>×</button></header>{children}</dialog>;
}

export function ProjectCreationDialog({formal:initialFormal,server,close,onCreated,onInspect}:{formal:boolean;server:boolean;close:()=>void;onCreated:(pid:string,cid?:string)=>Promise<void>;onInspect:()=>Promise<void>}){
 const [formal,setFormal]=useState(initialFormal&&server),[title,setTitle]=useState(''),[objective,setObjective]=useState(''),[turns,setTurns]=useState(40),[seconds,setSeconds]=useState(7200);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[unknown,setUnknown]=useState(false),[created,setCreated]=useState(false);
 const lock=useRef(false),key=useRef(requestId()),projectId=useRef(''),conversation=useRef<Conversation|null>(null),formalAttempted=useRef(false);
 const fieldsLocked=created||unknown||formalAttempted.current;
 async function create(){
  if(lock.current||unknown)return;lock.current=true;setBusy(true);setError('');
  let phase:'project'|'conversation'|'open'='project';
  try{
   if(!projectId.current){
    if(formal){formalAttempted.current=true;const study=await request<StudyView>('/api/v2/formal-studies',{request_key:key.current,title:title.trim(),objective:objective.trim(),budget:{max_turns:turns,max_wall_seconds:seconds}});projectId.current=study.project_id;}
    else{const p=await request<ResearchProject>('/api/v1/research-projects',{title:title.trim(),objective:objective.trim()});projectId.current=p.id;}
    setCreated(true);
   }
   phase='conversation';
   if(!formal&&!conversation.current)conversation.current=await request<Conversation>('/api/v1/research-projects/'+projectId.current+'/conversations',{title:'新的研究对话'});
   phase='open';await onCreated(projectId.current,conversation.current?.id);
  }catch(e){
   const unconfirmed=phase!=='open'&&uncertain(e);
   // Formal creation already has a server-side idempotency key; standard POSTs do not.
   if(unconfirmed&&!(formal&&phase==='project'))setUnknown(true);
   if(formal&&phase==='project'&&!unconfirmed)formalAttempted.current=false;
   setError(phase==='open'?'项目已创建，但暂时无法打开。请重试打开。':phase==='conversation'?'项目已创建，首个会话'+(unconfirmed?'的创建结果尚未确认，请查看已建项目。':'创建失败。重试只会补建会话。 '+message(e)):message(e));
  }finally{lock.current=false;setBusy(false);}
 }
 async function inspect(){if(lock.current)return;lock.current=true;setBusy(true);setError('');try{if(projectId.current)await onCreated(projectId.current);else{await onInspect();close();}}catch(e){setError(message(e));}finally{lock.current=false;setBusy(false);}}
 return <Frame title="新建项目" busy={busy} close={close}><form className="dialog-body" onSubmit={e=>{e.preventDefault();void create();}} aria-busy={busy}>
  {server&&<label><span className="creation-type-label">项目类型<Info text="普通项目用于成果解读与合成任务；正式试验提供研究工作区、独立 Agent 额度和研究阶段管理。创建项目本身不调用模型。"/></span><ComposerSelect label="项目类型" variant="form" value={formal?'formal':'standard'} disabled={busy||fieldsLocked} options={[{value:'standard',label:'普通项目'},{value:'formal',label:'正式试验'}]} onChange={value=>setFormal(value==='formal')}/></label>}
  <label>项目名称<input autoFocus required maxLength={120} value={title} disabled={busy||fieldsLocked} onChange={e=>setTitle(e.target.value)} placeholder="例如：病理图像机制研究"/></label>
  <label>研究目标<textarea required maxLength={4000} value={objective} disabled={busy||fieldsLocked} onChange={e=>setObjective(e.target.value)} placeholder="描述你希望回答的研究问题"/></label>
  {formal&&<><details className="creation-budget"><summary>初始额度 · {turns} 回合 / {seconds%60===0?seconds/60+' 分钟':seconds+' 秒'}</summary><div className="formal-budget-fields"><label>模型回合上限<input type="number" min={1} max={1000} required disabled={busy||fieldsLocked} value={turns} onChange={e=>setTurns(Number(e.target.value))}/></label><label>Agent 时间上限（秒）<input type="number" min={60} max={86400} required disabled={busy||fieldsLocked} value={seconds} onChange={e=>setSeconds(Number(e.target.value))}/></label></div></details><p>创建后，发送消息将使用此独立预算并可能产生模型费用。训练与生图需另行确认具体操作。</p></>}
  {error&&<p className="creation-error status-text status-danger" role="alert">{error}</p>}
  <footer><button type="button" disabled={busy} onClick={close}>取消</button>{unknown?<button type="button" className="primary-button" disabled={busy} onClick={()=>void inspect()}>{projectId.current?'查看已建项目':'刷新并查看项目'}</button>:<button className="primary-button" disabled={busy||!title.trim()||!objective.trim()}>{busy?'正在创建…':created?(formal||conversation.current?'打开项目':'补建首个会话'):formalAttempted.current?'核对并完成创建':'创建项目'}</button>}</footer>
 </form></Frame>;
}

export function ConversationCreationDialog({project,close,onCreated,onInspect}:{project:ManagedProject;close:()=>void;onCreated:(conversation:Conversation)=>Promise<void>;onInspect:()=>Promise<void>}){
 const [title,setTitle]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[unknown,setUnknown]=useState(false),[created,setCreated]=useState(false);
 const lock=useRef(false),conversation=useRef<Conversation|null>(null),named=useRef(false);
 async function create(){
  if(lock.current||unknown)return;lock.current=true;setBusy(true);setError('');
  let phase:'create'|'name'|'open'='create';
  try{
   if(!conversation.current){conversation.current=await request<Conversation>('/api/v1/research-projects/'+project.id+'/conversations',{title:title.trim()||'新的研究对话'});setCreated(true);}
   phase='name';
   if(title.trim()&&!named.current){
    // Mark explicit names as manual so first-turn automatic naming cannot overwrite them.
    const current=await request<ConversationTitleView>('/api/v1/conversations/'+conversation.current.id+'/title');
    if(current.title!==title.trim()||current.source!=='manual')await request('/api/v1/conversations/'+conversation.current.id+'/title',{title:title.trim(),expected_revision:current.revision??0},'PUT');
    named.current=true;
   }
   phase='open';await onCreated(conversation.current);
  }catch(e){if(phase==='create'&&uncertain(e))setUnknown(true);setError(phase==='create'?message(e):phase==='name'?'会话已创建，名称保存尚未完成。重试只会保存名称。 '+message(e):'会话已创建，但暂时无法打开。请重试打开。');}
  finally{lock.current=false;setBusy(false);}
 }
 async function inspect(){if(lock.current)return;lock.current=true;setBusy(true);try{await onInspect();close();}catch(e){setError(message(e));}finally{lock.current=false;setBusy(false);}}
 return <Frame title="新建会话" busy={busy} close={close}><form className="dialog-body" onSubmit={e=>{e.preventDefault();void create();}} aria-busy={busy}>
  <p className="creation-project-name">所属项目：{project.title}</p>
  <label>会话名称（选填）<input autoFocus maxLength={120} disabled={busy||created||unknown} value={title} onChange={e=>setTitle(e.target.value)} placeholder="留空，首轮交流后自动命名"/></label>
  {error&&<p className="creation-error status-text status-danger" role="alert">{error}</p>}
  <footer><button type="button" disabled={busy} onClick={close}>取消</button>{unknown?<button type="button" className="primary-button" disabled={busy} onClick={()=>void inspect()}>查看项目会话</button>:<button className="primary-button" disabled={busy}>{busy?'正在创建…':created?(title.trim()&&!named.current?'保存名称并打开':'打开会话'):'创建会话'}</button>}</footer>
 </form></Frame>;
}
