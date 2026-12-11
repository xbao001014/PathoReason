import {useEffect,useId,useRef,useState,type ReactNode} from 'react';
import {requestId} from './requestId';
import {fileDigest} from './fileDigest';
import type {Conversation,ConversationTitleView,ManagedProject,StudyView} from './generated';
import './projectSpace.css';

const messages:Record<string,string>={project_archived:'项目已归档，请先恢复项目。',project_deleted:'项目已删除。',project_deletion_pending:'项目清理尚未完成。',formal_server_only:'研究项目仅在服务器环境创建。',idempotency_key_conflict:'创建参数已变化，请先核对原来的创建结果。',conversation_title_changed:'会话名称已在其他窗口修改，请在会话管理中核对。'};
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

export function ProjectCreationDialog({server,close,onCreated}:{server:boolean;close:()=>void;onCreated:(pid:string)=>Promise<void>}){
 const [title,setTitle]=useState(''),[objective,setObjective]=useState(''),[turns,setTurns]=useState(40),[seconds,setSeconds]=useState(7200);
 const [mode,setMode]=useState<'standard'|'paper_guided'>('standard'),[target,setTarget]=useState(''),[borrow,setBorrow]=useState(''),[sourceType,setSourceType]=useState<'link'|'pdf'>('link'),[locator,setLocator]=useState(''),[file,setFile]=useState<File|null>(null);
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[created,setCreated]=useState(false);
 const lock=useRef(false),key=useRef(requestId()),projectId=useRef(''),attempted=useRef(false);
 const uploadKey=useRef(requestId()),uploaded=useRef(false);
 const fieldsLocked=created||attempted.current;
 async function create(){
  if(lock.current||!server)return;lock.current=true;setBusy(true);setError('');
  let phase:'project'|'open'='project';
  try{
   if(!projectId.current){
    let reference:unknown;
    if(mode==='paper_guided'){
     if(sourceType==='pdf'){
      if(!file||file.size>20*1024*1024||!file.name.toLowerCase().endsWith('.pdf'))throw new RequestFailure('请选择不超过 20 MB 的 PDF。',422);
      const bytes=await file.arrayBuffer();
      if(new TextDecoder().decode(bytes.slice(0,5))!=='%PDF-')throw new RequestFailure('文件内容不是 PDF，请重新选择。',422);
      reference={kind:'pdf',filename:file.name,sha256:await fileDigest(bytes)};
     }else reference={kind:'link',locator:locator.trim()};
    }
    attempted.current=true;
    const study=await request<StudyView>('/api/v2/formal-studies',{request_key:key.current,title:title.trim(),objective:mode==='paper_guided'?'借鉴参考论文的研究路线，面向'+target.trim()+'形成研究方案。':objective.trim(),budget:{max_turns:turns,max_wall_seconds:seconds},...(mode==='paper_guided'?{origin:{mode,target:target.trim(),borrow:borrow.trim(),reference}}:{})});
    if(!study.project_id)throw new RequestFailure('响应不完整，创建结果尚未确认。');
    projectId.current=study.project_id;setCreated(true);
   }
   if(mode==='paper_guided'&&sourceType==='pdf'&&!uploaded.current){
    const response=await fetch('/api/v2/formal-studies/'+projectId.current+'/paper-guidance/pdf?expected_revision=1&request_key='+uploadKey.current,{method:'PUT',headers:{'Content-Type':'application/pdf'},body:file});
    if(!response.ok)throw new RequestFailure('项目已创建，论文上传尚未完成。重试会沿用当前项目。',response.status);
    uploaded.current=true;
   }
   phase='open';await onCreated(projectId.current);
  }catch(e){
   if(phase==='project'&&!projectId.current&&!uncertain(e))attempted.current=false;
   setError(phase==='open'?'项目已创建，但暂时无法打开。请重试打开。':message(e));
  }finally{lock.current=false;setBusy(false);}
 }
 return <Frame title="新建研究项目" busy={busy} close={close}>{server?<form className="dialog-body" onSubmit={e=>{e.preventDefault();void create();}} aria-busy={busy}>
  <div className="creation-modes" role="group" aria-label="研究起点">{([{id:'standard',title:'研究项目',text:'从研究问题和手头数据开始'},{id:'paper_guided',title:'论文驱动研究',text:'从参考论文和新的研究对象开始'}] as const).map(item=><button type="button" key={item.id} disabled={busy||fieldsLocked} aria-pressed={mode===item.id} onClick={()=>setMode(item.id)}><strong>{item.title}</strong><span>{item.text}</span></button>)}</div>
  <label>项目名称<input autoFocus required maxLength={120} value={title} disabled={busy||fieldsLocked} onChange={e=>setTitle(e.target.value)} placeholder="例如：病理图像机制研究"/></label>
  {mode==='standard'?<label>研究目标<textarea required maxLength={4000} value={objective} disabled={busy||fieldsLocked} onChange={e=>setObjective(e.target.value)} placeholder="描述你希望回答的研究问题"/></label>:<>
   <div className="creation-source" role="group" aria-label="参考论文">
    <div className="creation-source-heading"><span>参考论文</span><div className="creation-source-options" role="group" aria-label="论文来源方式">{(['link','pdf'] as const).map(kind=><button type="button" key={kind} aria-pressed={sourceType===kind} disabled={busy||fieldsLocked} onClick={()=>setSourceType(kind)}>{kind==='link'?'链接':'PDF'}</button>)}</div></div>
    {sourceType==='link'?<input aria-label="论文 DOI 或链接" required maxLength={2000} value={locator} disabled={busy||fieldsLocked} onChange={e=>setLocator(e.target.value)} placeholder="粘贴 DOI 或论文链接"/>:<label className="creation-pdf-control">
     <input type="file" aria-label={file?'更换论文 PDF':'选择论文 PDF'} accept="application/pdf,.pdf" required={!file} disabled={busy||fieldsLocked} onChange={e=>setFile(e.target.files?.[0]||null)}/>
     <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z"/><path d="M14 2v6h6M8 13h8M8 17h5"/></svg>
     <span className="creation-pdf-details" aria-live="polite"><span className="creation-pdf-name">{file?.name||'选择 PDF 文件'}</span><span className="creation-pdf-meta">{file?(file.size>=1024*1024?(file.size/(1024*1024)).toFixed(1)+' MB':Math.ceil(file.size/1024)+' KB'):'最大 20 MB'}</span></span>
     <span className="creation-pdf-action">{file?'更换':'浏览'}</span>
    </label>}
   </div>
   <label>目标对象<textarea required maxLength={2000} value={target} disabled={busy||fieldsLocked} onChange={e=>setTarget(e.target.value)} placeholder="希望将论文思路用于哪个病种、终点或队列？"/></label>
   <label>希望借鉴的部分（选填）<textarea maxLength={2000} value={borrow} disabled={busy||fieldsLocked} onChange={e=>setBorrow(e.target.value)}/></label>
   <p>先拆解论文并确认适配方案。创建不调用模型；自动执行闭环尚未接入。</p>
  </>}
  <details className="creation-budget"><summary>初始额度 · {turns} 回合 / {seconds%60===0?seconds/60+' 分钟':seconds+' 秒'}</summary><div className="formal-budget-fields"><label>模型回合上限<input type="number" min={1} max={1000} required disabled={busy||fieldsLocked} value={turns} onChange={e=>setTurns(Number(e.target.value))}/></label><label>Agent 时间上限（秒）<input type="number" min={60} max={86400} required disabled={busy||fieldsLocked} value={seconds} onChange={e=>setSeconds(Number(e.target.value))}/></label></div></details>
  <p>创建后，发送消息将使用此独立预算并可能产生模型费用。训练与生图需另行确认具体操作。</p>
  {error&&<p className="creation-error status-text status-danger" role="alert">{error}</p>}
  <footer><button type="button" disabled={busy} onClick={close}>取消</button><button className="primary-button" disabled={busy||!title.trim()||(mode==='standard'?!objective.trim():!target.trim()||(sourceType==='link'?!locator.trim():!file))}>{busy?'正在创建…':created?(mode==='paper_guided'&&sourceType==='pdf'&&!uploaded.current?'上传论文并打开':'打开项目'):attempted.current?'核对并完成创建':'创建项目'}</button></footer>
 </form>:<div className="dialog-body"><p>研究项目仅在服务器环境创建。当前环境可查看和管理已有项目。</p><footer><button type="button" onClick={close}>关闭</button></footer></div>}</Frame>;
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
