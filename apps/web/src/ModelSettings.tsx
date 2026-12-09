import {useEffect,useRef,useState,type ReactNode} from 'react';
import type {RuntimeStatus,EntryStatus} from './generated';
import type {ModelSelectionController} from './useModelSelection';
import {ProviderPanel} from './ProviderSettings';
import {formalApi} from './FormalStudy';
import {modelDisplayName} from './modelNames';

export function ModelSettings({selection,runtime,projectTitle,close,onReload,flash,outputSettings}:{selection:ModelSelectionController;runtime:RuntimeStatus|null;projectTitle?:string;close:()=>void;onReload:()=>Promise<void>;flash:(e:unknown)=>void;outputSettings?:ReactNode}){
 const dialog=useRef<HTMLDialogElement>(null),[entry,setEntry]=useState<EntryStatus|null>(null),[working,setWorking]=useState(false);
 useEffect(()=>{const el=dialog.current!;el.showModal();let live=true;formalApi<EntryStatus>('/formal-entry').then(v=>{if(live)setEntry(v);}).catch(()=>{});return()=>{live=false;el.close();};},[]);
 async function reload(){setWorking(true);try{const r=await fetch('/api/v1/settings/provider/reload',{method:'POST',headers:{'Content-Type':'application/json'}});if(!r.ok)throw new Error('连接暂时无法重新加载，请在任务与审批结束后重试。');await onReload();}catch(e){flash(e);}finally{setWorking(false);}}
 return <dialog ref={dialog} className="connection-model-dialog" aria-labelledby="model-settings-title" onCancel={e=>{e.preventDefault();close();}} onClick={e=>{if(e.target===dialog.current)close();}}>
  <header><h2 id="model-settings-title">连接与模型设置</h2><button className="icon-button" aria-label="关闭" onClick={close}><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6"><path d="m6 6 12 12M18 6 6 18"/></svg></button></header>
  <div className="dialog-body settings-body">
   <p className="settings-engine-status"><span className={'connection-dot status-'+(runtime?.connected?'success':'warning')}/>{runtime?.connected?'执行引擎已连接':'执行引擎待连接'}<span className="provider-hint">服务商调用结果以任务回执为准</span></p>
   {runtime?.provider_management?<ProviderPanel selection={selection} runtime={runtime} projectTitle={projectTitle} onApplied={async()=>{await onReload();await selection.refresh();}}/>:<section className="settings-card settings-fallback"><h3>模型连接</h3><p className="provider-hint">当前模型：{modelDisplayName(runtime?.model)}。连接与密钥由执行环境管理。</p>{outputSettings}<div className="provider-actions"><button className="outline-button" disabled={working} onClick={()=>void reload()}>{working?'正在重新加载…':'重新加载连接'}</button></div></section>}
   {entry?.available&&<details className="settings-card settings-disclosure settings-resources"><summary><span className="settings-summary"><span className="settings-section-title">研究服务状态</span><span className="provider-hint">数据接口与生图服务 · 仅展示配置状态</span></span></summary><div className="settings-disclosure-body"><dl><dt>数据接口</dt><dd>已配置</dd><dt>Seedream 生图</dt><dd>{entry.seedream_credential_present?'密钥已配置':'待配置密钥'}</dd></dl><p className="provider-hint">配置状态不代表任务已验证可用，实际结果以任务回执为准。</p></div></details>}
  </div>
 </dialog>;
}
