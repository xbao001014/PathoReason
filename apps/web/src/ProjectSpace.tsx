import {useEffect,useLayoutEffect,useRef} from 'react';
import {ReadState} from './ReadState';
import {ConversationTabs,conversationTab,projectInTab,type ConversationTab} from './ConversationTabs';
import {OverflowTitle} from './OverflowTitle';
import type {ManagedProject,ManagedConversation} from './generated';
import './projectSpace.css';

function Search({label,placeholder=label,value,onChange}:{label:string;placeholder?:string;value:string;onChange:(value:string)=>void}){
 return <div className="project-space-search search"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/></svg><input type="search" aria-label={label} placeholder={placeholder} value={value} onChange={e=>onChange(e.target.value)}/>{value&&<button className="icon-button" aria-label={'清除'+label} onClick={()=>onChange('')}>×</button>}</div>;
}
function AddButton({label,title=label,className,onClick,disabled}:{label:string;title?:string;className:string;onClick:()=>void;disabled:boolean}){
 return <button className={'project-add-button '+className} aria-label={label} title={title} onClick={onClick} disabled={disabled}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg></button>;
}

type Props={
 projects:ManagedProject[];sessions:ManagedConversation[];pid:string;cid:string;tab:ConversationTab;
 projectsLoading:boolean;sessionsLoading:boolean;projectsError:string;sessionsError:string;busy:boolean;
 search:string;onSearch:(value:string)=>void;sessionSearch:string;onSessionSearch:(value:string)=>void;
 collapsed:boolean;visible:boolean;onToggle:()=>void;onTab:(value:ConversationTab)=>void;
 onSelectProject:(project:ManagedProject)=>void;onSelectSession:(session:ManagedConversation)=>void;
 onManageProject:(project:ManagedProject)=>void;onManageSession:(session:ManagedConversation)=>void;
 onNewProject:()=>void;onNewSession:(project:ManagedProject)=>void;
 onRetryProjects:()=>void;onRetrySessions:()=>void;
};

export function ProjectSpace(props:Props){
 const {projects,sessions,pid,cid,tab,projectsLoading,sessionsLoading,projectsError,sessionsError,busy,search,onSearch,sessionSearch,onSessionSearch,collapsed,visible}=props;
 const list=useRef<HTMLDivElement>(null);
 const query=search.trim().toLocaleLowerCase(),sessionQuery=sessionSearch.trim().toLocaleLowerCase();
 const eligible=projects.filter(p=>projectInTab(p,tab));
 const filtered=eligible.filter(p=>p.title.toLocaleLowerCase().includes(query));
 useLayoutEffect(()=>{
  const outer=list.current,controls=outer?.querySelector<HTMLElement>('.current-project .project-group-controls');
  if(!outer||!controls)return;
  const measure=()=>outer.style.setProperty('--project-sticky-height',(controls.getBoundingClientRect().height+8)+'px');
  measure();const observer=new ResizeObserver(measure);observer.observe(controls);return()=>observer.disconnect();
 },[pid,collapsed,tab,query,visible]);
 useEffect(()=>{
  if(!visible)return;
  const selected=list.current?.querySelector<HTMLElement>('.session-select.selected');
  const heading=list.current?.querySelector<HTMLElement>('.project-row.selected');
  // Keep a new or navigated session below its sticky project controls.
  (collapsed?heading:selected||heading)?.scrollIntoView({block:'nearest'});
 },[pid,cid,tab,collapsed,visible]);
 return <>
  <div className="project-space-tools">
   <div className="project-action-row"><Search label="搜索项目" value={search} onChange={onSearch}/><AddButton className="new-project-button" label="新建项目" onClick={props.onNewProject} disabled={busy}/></div>
   <ConversationTabs value={tab} onChange={props.onTab}/>
  </div>
  <div ref={list} className="project-list project-tree" id="conversation-tabpanel" role="tabpanel" aria-labelledby={'conversation-tab-'+tab} aria-busy={projectsLoading}>
   {projectsError&&<ReadState state="error" label="项目列表读取未完成" detail={projectsError} onRetry={props.onRetryProjects} retryLabel="重新读取项目" busy={projectsLoading} compact/>}
   {projectsLoading&&!projects.length&&!projectsError?<ReadState label="正在读取项目…" compact/>:filtered.map(p=>{
    const selected=p.id===pid,expanded=selected&&!collapsed;
    const rows=sessions.filter(s=>s.project_id===p.id&&conversationTab(s,p)===tab&&s.title.toLocaleLowerCase().includes(sessionQuery));
    return <div key={p.id} className={'project-group'+(selected?' current-project':'')}>
     <div className="project-group-controls">
      <div className="project-heading">
       <button className="project-conversations-toggle" aria-label={(expanded?'折叠':'展开')+'项目会话：'+p.title} aria-expanded={expanded} aria-controls={selected?'project-sessions-'+p.id:undefined} onClick={()=>selected?props.onToggle():props.onSelectProject(p)}><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true"><path d="m7 10 5 5 5-5"/></svg></button>
       <button className={'project-row '+(selected?'selected':'')} aria-current={selected?'true':undefined} onClick={()=>props.onSelectProject(p)}><OverflowTitle text={p.title}/>{p.compatibility_notice&&<small className="status-text status-warning" title={p.compatibility_notice}>历史版本 · 部分功能不支持</small>}{p.research_mode==='paper_guided'&&<small>论文驱动</small>}{p.deletion_state?<small className="status-text status-warning">待清理</small>:p.status==='archived'?<small>已归档</small>:null}</button>
       <button className="project-manage" aria-label={'管理项目：'+p.title} aria-haspopup="dialog" onClick={()=>props.onManageProject(p)}>⋯</button>
      </div>
      {expanded&&<div className="project-session-tools">
       {p.deletion_state?<button className="project-recover" onClick={()=>props.onManageProject(p)}>核对项目清理</button>:<>
        {p.status==='archived'&&<button className="project-recover" onClick={()=>props.onManageProject(p)}>恢复项目…</button>}
        <div className="project-action-row"><Search label="搜索本项目会话" placeholder="搜索会话" value={sessionSearch} onChange={onSessionSearch}/>{p.status==='active'&&tab==='open'&&<AddButton className="new-conversation" label={'在项目“'+p.title+'”中新建会话'} title="新建会话" onClick={()=>props.onNewSession(p)} disabled={busy}/>}</div>
       </>}
      </div>}
     </div>
     {selected&&<div className="session-list" id={'project-sessions-'+p.id} hidden={!expanded} aria-busy={sessionsLoading}>
      {sessionsError&&<ReadState state="error" label="会话列表读取未完成" detail={sessionsError} onRetry={props.onRetrySessions} retryLabel="重新读取会话" busy={sessionsLoading} compact/>}
      {sessionsLoading&&!sessions.length&&!sessionsError?<ReadState label="正在读取会话…" compact/>:!rows.length&&!sessionsError&&<div className="project-space-message" role="status"><p>{sessionQuery?'没有匹配的会话':p.deletion_state?'项目清理未完成':tab==='archived'?'暂无已归档会话':'暂无会话'}</p>{sessionQuery&&<button onClick={()=>onSessionSearch('')}>清除会话搜索</button>}</div>}
      {rows.map(s=><div className="session-row" key={s.id}><button className={'session-select '+(cid===s.id?'selected':'')} aria-current={cid===s.id?'true':undefined} onClick={()=>props.onSelectSession(s)}><OverflowTitle text={s.title}/>{s.deletion_state?<small className={'status-text status-'+(s.deletion_state==='failed'?'danger':'info')}>{s.deletion_state==='failed'?'清理未完成':'正在清理'}</small>:s.status==='archived'?<small>已归档</small>:null}</button><button className="session-manage" aria-label={'管理会话：'+s.title} aria-haspopup="dialog" disabled={busy||p.status==='archived'||Boolean(p.deletion_state)} onClick={()=>props.onManageSession(s)}>⋯</button></div>)}
     </div>}
    </div>;
   })}
   {!projectsLoading&&!projectsError&&!filtered.length&&<div className="project-space-message" role="status"><p>{query?'没有匹配的项目':tab==='archived'?'暂无已归档项目或会话':'暂无项目'}</p>{query&&<button onClick={()=>onSearch('')}>清除项目搜索</button>}</div>}
  </div>
 </>;
}
