import type {ModelSelectionController} from './useModelSelection';
import {modelDisplayName} from './modelNames';
import {useEffect,useRef,useState} from 'react';
import {ComposerSelect} from './ComposerSelect';
import {statusTone} from './status';
import type {PoolView,ProviderSettingsView,RuntimeStatus,OutputOptions} from './generated';
import './provider-settings.css';

const messages:Record<string,string>={provider_switch_busy:'有正在执行的任务或未处理的工具审批，请先完成或暂停任务、处理审批后再切换。',
 provider_settings_stale:'配置已被其他窗口更新，请重新选择后保存。',provider_key_missing:'请填写此接入方式的 API Key。',
 provider_key_invalid:'API Key 格式无效，请检查是否包含空格或换行。',provider_endpoint_invalid:'请填写所选提供商的有效 HTTPS API 地址。',
 provider_configuration_invalid:'请检查配置内容后重试。',provider_switch_failed:'新配置加载失败，已恢复原配置。',
 provider_rollback_failed:'连接恢复失败，请联系维护者检查服务。',provider_runtime_unavailable:'模型服务暂时无法核对，请稍后重试。',model_not_configured:'请选择支持的模型。'};

async function request(init?:RequestInit):Promise<ProviderSettingsView>{
 const r=await fetch('/api/v1/settings/providers',{cache:'no-store',...init,headers:{'Content-Type':'application/json',...init?.headers}});
 const result=await r.json().catch(()=>{throw new Error('连接设置服务暂时不可用，请稍后重试。');});if(!r.ok)throw new Error(messages[result.detail]||'配置操作失败，请稍后重试。');return result;
}

export function ProviderPanel({runtime,onApplied,selection}:{selection:ModelSelectionController;runtime:RuntimeStatus;onApplied:(model:string)=>Promise<void>}){
 const [value,setValue]=useState<ProviderSettingsView|null>(null),[selected,setSelected]=useState(''),[model,setModel]=useState('');
 const [endpoint,setEndpoint]=useState(''),[key,setKey]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[saved,setSaved]=useState(false);
 const [pool,setPool]=useState<PoolView|null>(null),[capacity,setCapacity]=useState(1),[poolBusy,setPoolBusy]=useState(false),[poolNote,setPoolNote]=useState('');
 const mounted=useRef(true),submitting=useRef(false),poolPending=useRef(false),selectedRef=useRef(selected);selectedRef.current=selected;
 useEffect(()=>{let live=true;setPool(null);setPoolNote('');if(!runtime.project_routing_enabled||!selected)return;fetch('/api/v2/settings/provider-pools/'+selected,{cache:'no-store'}).then(async r=>{if(!r.ok)throw new Error('接口并发设置读取失败');return r.json() as Promise<PoolView>;}).then(v=>{if(live){setPool(v);setCapacity(v.max_concurrent_turns!);}}).catch(e=>{if(live)setPoolNote(e.message);});return()=>{live=false;};},[selected,runtime.project_routing_enabled]);
 async function savePool(){if(!pool||poolPending.current)return;poolPending.current=true;setPoolBusy(true);setPoolNote('');const target=selected;try{const response=await fetch('/api/v2/settings/provider-pools/'+target,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_revision:pool.revision,max_concurrent_turns:capacity})});if(!response.ok)throw new Error(response.status===409?'并发设置已变化，请重新打开设置核对。':'并发设置未保存，请重试。');const next=await response.json() as PoolView;if(mounted.current&&selectedRef.current===target){setPool(next);setCapacity(next.max_concurrent_turns!);setPoolNote('并发设置已保存，等待中的任务将自动派发。');}await selection.refresh();}catch(e){if(mounted.current&&selectedRef.current===target)setPoolNote(e instanceof Error?e.message:'并发设置未保存');}finally{poolPending.current=false;if(mounted.current)setPoolBusy(false);}}
 function load(v:ProviderSettingsView){setValue(v);const p=v.profiles.find(p=>p.id===v.active)!;setSelected(p.id);setModel(p.model);setEndpoint(p.base_url);setKey('');}
 useEffect(()=>{mounted.current=true;const controller=new AbortController();request({signal:controller.signal}).then(v=>{if(mounted.current)load(v);}).catch(e=>{if(mounted.current&&e.name!=='AbortError')setError(e.message);});return()=>{mounted.current=false;controller.abort();};},[]);
 const profile=value?.profiles.find(p=>p.id===selected),active=value?.profiles.find(p=>p.id===value.active);
 function choose(id:string){const p=value!.profiles.find(p=>p.id===id)!;setSelected(id);setModel(p.model);setEndpoint(p.base_url);setKey('');setError('');setSaved(false);}
 const synced=selection.value,activeSelected=!runtime.project_routing_enabled&&selected===synced?.provider_id;
 const activeModel=activeSelected?synced!.model:model;
 const effortOption=synced?.reasoning_options.find(o=>o.model===synced.model),outputOption=synced?.output_options.find(o=>o.model===synced.model);
 async function changeModel(next:string){setSaved(false);if(activeSelected){try{await selection.change({model:next});}catch(e){setError(e instanceof Error?e.message:'模型设置未保存');}}else setModel(next);}
 async function save(){
  if(submitting.current||selection.busy||!value||!profile)return;
  submitting.current=true;setBusy(true);setError('');setSaved(false);
  try{
   const result=await request({method:'PUT',body:JSON.stringify({expected_revision:value.revision,expected_selection_revision:runtime.project_routing_enabled?value.selection_revision:synced?.revision??value.selection_revision,provider_id:selected,base_url:endpoint.trim(),model:activeModel,api_key:key.trim()||null})});
   if(mounted.current){load(result);setSaved(true);}
   await onApplied(result.profiles.find(p=>p.id===result.active)!.model);
  }catch(e){if(mounted.current){setError(e instanceof Error?e.message:'配置操作失败');try{const latest=await request();if(mounted.current)load(latest);}catch{/* Retain the actionable failure. */}}}
  finally{submitting.current=false;if(mounted.current){setBusy(false);setKey('');}}
 }
 return <section className="provider-settings" aria-label="模型接入设置" aria-busy={busy}>
  {runtime.project_routing_enabled&&synced?.project_id&&<section className="provider-project-settings" aria-label="当前项目模型设置">
   <h3>当前项目</h3><p className="provider-hint">选择用于后续回合，已提交回合保留原接口与参数。</p>
   <div className="provider-field"><span>接口与模型</span><ComposerSelect label="当前项目接口与模型" variant="form" includeGroupInValue value={synced.provider_id+'/'+synced.model} disabled={selection.busy||busy} options={synced.provider_profiles!.flatMap(p=>p.models.map(m=>({value:p.id+'/'+m,label:modelDisplayName(m),group:p.title,disabled:!p.credential_present,description:p.credential_present?undefined:'尚未配置 Key'})))} onChange={v=>{const [provider,...parts]=v.split('/');void selection.change({provider_id:provider,model:parts.join('/')}).catch(e=>setError(e.message));}}/></div>
   <div className="provider-field"><span>思考强度</span><ComposerSelect label="项目思考强度" variant="form" value={synced.reasoning_effort} disabled={selection.busy||busy} options={(effortOption?.efforts||[]).map(v=>({value:v,label:({none:'关闭思考',low:'低',high:'高',max:'最高'})[v]}))} onChange={v=>void selection.change({model:synced.model,reasoning_effort:v as 'none'|'low'|'high'|'max'}).catch(e=>setError(e.message))}/></div>
   {outputOption&&<OutputLimitSettings option={outputOption} value={synced.output_limit_tokens} busy={busy||selection.busy} onChange={v=>void selection.change({model:synced.model,output_limit_tokens:v}).catch(e=>setError(e.message))}/>}
  </section>}
  <div className="settings-heading"><div><h3>{runtime.project_routing_enabled?'共享接口连接':'模型接入'}</h3><p>{runtime.project_routing_enabled?'部署默认：':'当前：'}{active?.title||runtime.provider_title||'正在读取…'}</p></div>
   <span className={'tag status-badge status-'+statusTone(runtime.connected?'ready':'failed')}>{runtime.connected?'引擎已连接':'引擎未连接'}</span></div>
  {value&&profile&&<><fieldset disabled={busy||selection.busy}>
   <div className="provider-field"><span>接入方式</span><ComposerSelect label="接入方式" value={selected} options={value.profiles.map(p=>({value:p.id,label:p.title}))} onChange={choose} variant="form" disabled={busy||selection.busy}/></div>
   <label>API 地址<input type="url" value={endpoint} onChange={e=>{setEndpoint(e.target.value);setSaved(false);}} autoComplete="off" spellCheck={false}/></label>
   <div className="provider-field"><span>{runtime.project_routing_enabled?'部署默认模型':'当前模型'}</span><ComposerSelect label="连接默认模型" value={activeModel} options={profile.models.map(m=>({value:m,label:modelDisplayName(m)}))} onChange={v=>void changeModel(v)} variant="form" disabled={busy||selection.busy}/></div>
   {activeSelected&&synced&&<>
    <div className="provider-field"><span>思考强度</span><ComposerSelect label="设置思考强度" variant="form" value={synced.reasoning_effort} disabled={busy||selection.busy} options={(effortOption?.efforts||[]).map(v=>({value:v,label:({none:'关闭思考',low:'低',high:'高',max:'最高'})[v]}))} onChange={v=>void selection.change({model:synced.model,reasoning_effort:v as 'none'|'low'|'high'|'max'}).catch(e=>setError(e.message))}/></div>
   {outputOption&&<OutputLimitSettings option={outputOption} value={synced.output_limit_tokens} busy={busy||selection.busy} onChange={v=>void selection.change({model:synced.model,output_limit_tokens:v}).catch(e=>setError(e.message))}/>}
   </>}
   <label>API Key<input type="password" value={key} onChange={e=>{setKey(e.target.value);setSaved(false);}} autoComplete="new-password" maxLength={512} spellCheck={false} placeholder={profile.credential_present?'已保存；留空保留原 Key':'填写此接入方式的 Key'} aria-describedby="provider-key-note"/></label>
   <p id="provider-key-note" className="provider-hint">{profile.credential_present?'已保存的 Key 不会显示或回传。':'此接入方式尚未配置 Key。'}</p>
  </fieldset>
  <p className="provider-hint">{runtime.project_routing_enabled?'连接供所有项目共用；修改地址或 Key 需等待引擎空闲后保存并应用。项目接口选择在上方或输入框“模型”中即时生效。':'当前连接内的模型与参数选择即时同步到对话，按模型分别记忆。更换接入方式或 Key 后请保存并应用。'}</p>
  <div className="provider-actions"><button className="primary-button" disabled={busy||selection.busy||(!profile.credential_present&&!key.trim())} onClick={save}>{busy?'正在应用…':'保存并应用'}</button></div></>}
  {runtime.project_routing_enabled&&pool&&pool.provider_id===selected&&<section className="provider-pool-settings" aria-label="共享接口并发">
   <h3>接口并发</h3><p className="provider-hint">所有项目共用 {profile?.title} 的并发额度；每个项目仍串行。减少额度后，已派发任务继续完成。</p>
   <label>最多同时执行<input aria-label="接口并发上限" type="number" min={1} max={8} step={1} value={capacity} disabled={poolBusy} onChange={e=>setCapacity(Number(e.target.value))}/></label>
   <div className="provider-actions"><button disabled={poolBusy||!Number.isInteger(capacity)||capacity<1||capacity>8||capacity===pool.max_concurrent_turns} onClick={savePool}>{poolBusy?'正在保存…':'保存并发设置'}</button></div>
  </section>}
  {poolNote&&<p role="status">{poolNote}</p>}
  {error&&<p role="alert" className={'status-text status-'+statusTone('failed')}>{error}</p>}
  {saved&&<p role="status" className={'status-text status-'+statusTone('ready')}>配置已加载。实际模型调用结果以对话回执为准。</p>}
 </section>;
}

export function OutputLimitSettings({option,value,busy,onChange}:{option:OutputOptions;value:number;busy:boolean;onChange:(value:number)=>void}){
 return <div className="provider-field"><span>单次输出上限</span><ComposerSelect label="设置输出上限" variant="form" value={String(value)} disabled={busy} options={option.choices.map(v=>({value:String(v),label:(v/1024)+'K tokens'+(v===option.default?'（默认最大）':'')}))} onChange={v=>onChange(Number(v))}/><p className="provider-hint">默认使用当前模型已接通的最大档位（{option.default/1024}K）。思考与正文共用此上限；手动设置按模型记忆，作用于后续请求。</p></div>;
}
