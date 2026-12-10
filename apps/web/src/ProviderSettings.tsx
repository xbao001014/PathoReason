import type {ModelSelectionController} from './useModelSelection';
import {modelDisplayName} from './modelNames';
import {useEffect,useRef,useState} from 'react';
import {ComposerSelect} from './ComposerSelect';
import type {PoolView,ProviderSettingsView,ProviderSettingsUpdate,RuntimeStatus,OutputOptions} from './generated';
import './provider-settings.css';

const messages:Record<string,string>={provider_switch_busy:'有任务或工具审批尚未结束，请处理完成后再保存共享连接。',provider_settings_stale:'共享连接已被其他窗口更新，已读取最新配置，请重新核对。',provider_key_missing:'请先为此服务商配置 API Key。',provider_key_invalid:'API Key 格式无效，请检查空格或换行。',provider_endpoint_invalid:'请填写此服务商支持的 HTTPS API 地址。',provider_configuration_invalid:'连接配置无效，请核对后重试。',provider_switch_failed:'连接加载失败，已恢复原配置。',provider_rollback_failed:'连接恢复失败，请联系维护者核对。',provider_runtime_unavailable:'执行引擎暂时无法核对，请稍后重试。',model_not_configured:'请选择此服务商支持的模型。'};
async function request(body?:ProviderSettingsUpdate,signal?:AbortSignal):Promise<ProviderSettingsView>{
 const response=await fetch('/api/v1/settings/providers',{cache:'no-store',signal,...(body?{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 const value=await response.json().catch(()=>{throw new Error('连接设置服务暂时不可用，请稍后重试。');});if(!response.ok)throw new Error(messages[value.detail]||'连接设置未保存，请稍后重试。');return value;
}

export function ProviderPanel({runtime,onApplied,selection,projectTitle}:{selection:ModelSelectionController;runtime:RuntimeStatus;projectTitle?:string;onApplied:()=>Promise<void>}){
 const [value,setValue]=useState<ProviderSettingsView|null>(null),[selected,setSelected]=useState(''),[endpoint,setEndpoint]=useState(''),[key,setKey]=useState('');
 const [defaultProvider,setDefaultProvider]=useState(''),[defaultModel,setDefaultModel]=useState(''),[pending,setPending]=useState(''),[error,setError]=useState(''),[notice,setNotice]=useState('');
 const [pool,setPool]=useState<PoolView|null>(null),[capacity,setCapacity]=useState(1),[poolBusy,setPoolBusy]=useState(false),[poolNote,setPoolNote]=useState('');
 const mounted=useRef(true),submitting=useRef(false),poolPending=useRef(false),selectedRef=useRef(selected);selectedRef.current=selected;
 const busy=Boolean(pending),locked=busy||selection.busy,synced=selection.value;
 const profile=value?.profiles.find(p=>p.id===selected),active=value?.profiles.find(p=>p.id===value.active),defaultProfile=value?.profiles.find(p=>p.id===defaultProvider);
 const currentConnection=value?.profiles.find(p=>p.id===synced?.provider_id);
 const effortOption=synced?.reasoning_options.find(o=>o.model===synced.model),outputOption=synced?.output_options.find(o=>o.model===synced.model);
 function load(v:ProviderSettingsView,preferred?:string){const p=v.profiles.find(p=>p.id===(preferred||v.active))||v.profiles[0];setValue(v);setSelected(p.id);setEndpoint(p.base_url);setKey('');setDefaultProvider(v.active);setDefaultModel(v.profiles.find(p=>p.id===v.active)!.model);}
 useEffect(()=>{mounted.current=true;const controller=new AbortController();request(undefined,controller.signal).then(v=>{if(mounted.current)load(v);}).catch(e=>{if(mounted.current&&e.name!=='AbortError')setError(e.message);});return()=>{mounted.current=false;controller.abort();};},[]);
 useEffect(()=>{let live=true;setPool(null);setPoolNote('');if(!runtime.project_routing_enabled||!selected)return;fetch('/api/v2/settings/provider-pools/'+selected,{cache:'no-store'}).then(async r=>{if(!r.ok)throw new Error('接口并发读取失败，请重新打开设置。');return r.json() as Promise<PoolView>;}).then(v=>{if(live){setPool(v);setCapacity(v.max_concurrent_turns!);}}).catch(e=>{if(live)setPoolNote(e.message);});return()=>{live=false;};},[selected,runtime.project_routing_enabled]);
 function choose(id:string){const p=value!.profiles.find(p=>p.id===id)!;setSelected(id);setEndpoint(p.base_url);setKey('');setError('');setNotice('');}
 async function save(kind:'connection'|'default'){
  if(submitting.current||locked||!value||!profile||!defaultProfile)return;
  const target=kind==='connection'?profile:defaultProfile;
  submitting.current=true;setPending(kind);setError('');setNotice('');
  try{
   const result=await request({expected_revision:value.revision,expected_selection_revision:runtime.project_routing_enabled?value.selection_revision:synced?.revision??value.selection_revision,provider_id:target.id as ProviderSettingsUpdate['provider_id'],base_url:kind==='connection'?endpoint.trim():target.base_url,model:kind==='connection'?target.model:defaultModel,api_key:kind==='connection'?key.trim()||null:null,set_as_default:kind==='default'});
   if(mounted.current){load(result,selectedRef.current);setNotice(kind==='connection'?'共享连接已保存，默认服务商与模型保持原值。':'初始默认模型已保存，项目已有的独立选择保留。');}
   await onApplied();
  }catch(e){if(mounted.current){setError(e instanceof Error?e.message:'设置未保存，请重试。');try{const latest=await request();if(mounted.current)load(latest,selectedRef.current);}catch{/* Keep the failure visible; do not replay a write. */}}}
  finally{submitting.current=false;if(mounted.current){setPending('');setKey('');}}
 }
 async function savePool(){if(!pool||poolPending.current)return;poolPending.current=true;setPoolBusy(true);setPoolNote('');const target=selected;try{const response=await fetch('/api/v2/settings/provider-pools/'+target,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_revision:pool.revision,max_concurrent_turns:capacity})});if(!response.ok)throw new Error(response.status===409?'并发设置已变化，请重新打开设置核对。':'并发设置未保存，请重试。');const next=await response.json() as PoolView;if(mounted.current&&selectedRef.current===target){setPool(next);setCapacity(next.max_concurrent_turns!);setPoolNote('并发上限已保存，等待中的任务将按新上限派发。');}await selection.refresh();}catch(e){if(mounted.current&&selectedRef.current===target)setPoolNote(e instanceof Error?e.message:'并发设置未保存');}finally{poolPending.current=false;if(mounted.current)setPoolBusy(false);}}
 const connectionDirty=Boolean(profile&&(key.trim()||endpoint.trim()!==profile.base_url));
 return <div className="provider-settings" aria-label="模型与连接设置" aria-busy={busy}>
  <section className="settings-card provider-project-settings" aria-label="本项目模型设置">
   <div className="settings-section-heading"><div><h3>{runtime.project_routing_enabled?'本项目模型设置':'当前模型设置'}</h3>{projectTitle&&<p className="settings-project-name" title={projectTitle}>{projectTitle}</p>}</div><span className="settings-badge">自动保存</span></div>
   <p className="provider-hint">{runtime.project_routing_enabled?'本项目的会话共用，修改用于后续回合；已提交回合保留原参数。':'修改用于后续回合，已提交回合保留原参数。'}</p>
   {synced?<>
    <div className="provider-field provider-field-model"><span>服务商与模型</span><ComposerSelect label="当前项目接口与模型" variant="form" includeGroupInValue value={synced.project_id?synced.provider_id+'/'+synced.model:synced.model} disabled={locked} options={synced.project_id?synced.provider_profiles!.flatMap(p=>p.models.map(m=>({value:p.id+'/'+m,label:modelDisplayName(m),group:p.title,disabled:!p.credential_present,description:p.credential_present?undefined:'请先在服务商连接管理中配置 Key'}))):synced.reasoning_options.map(o=>({value:o.model,label:modelDisplayName(o.model)}))} onChange={v=>{const [provider,...parts]=v.split('/');void selection.change(synced.project_id?{provider_id:provider,model:parts.join('/')}:{model:v}).catch(e=>setError(e.message));}}/>{currentConnection&&<p className="provider-hint">当前 API：{currentConnection.base_url}</p>}</div>
    <div className="provider-field"><span>思考强度</span><ComposerSelect label="项目思考强度" variant="form" value={synced.reasoning_effort} disabled={locked} options={(effortOption?.efforts||[]).map(v=>({value:v,label:({none:'关闭思考',low:'低',high:'高',max:'最高'})[v]}))} onChange={v=>void selection.change({model:synced.model,reasoning_effort:v as 'none'|'low'|'high'|'max'}).catch(e=>setError(e.message))}/><p className="provider-hint">控制模型的推理档位，支持的选项随模型变化。</p></div>
    {outputOption&&<OutputLimitSettings option={outputOption} value={synced.output_limit_tokens} busy={locked} onChange={v=>void selection.change({model:synced.model,output_limit_tokens:v}).catch(e=>setError(e.message))}/>}
   </>:<p className="provider-hint" role="status">{runtime.project_routing_enabled&&!projectTitle?'请先选择项目，再设置该项目使用的模型。':'正在读取模型设置…'}</p>}
  </section>
  <details className="settings-card settings-disclosure" open={!projectTitle&&!synced||undefined}>
   <summary><span className="settings-summary"><span className="settings-section-title">服务商连接管理</span><span className="provider-hint">系统共享 · 地址、密钥、初始默认与并发</span></span></summary>
   <div className="settings-disclosure-body">
    <p className="provider-hint">连接供所有项目共用。修改地址、密钥或初始默认模型，需在任务与审批结束后保存。</p>
    {value&&profile&&defaultProfile?<>
     <section className="settings-subsection" aria-label="共享连接配置"><div className="settings-subsection-heading"><h4>连接配置</h4><span className="settings-badge">手动保存</span></div>
      <fieldset disabled={locked}>
       <div className="provider-field"><span>正在配置的服务商</span><ComposerSelect label="正在配置的服务商" variant="form" value={selected} options={value.profiles.map(p=>({value:p.id,label:p.title}))} onChange={choose} disabled={locked}/><p className="provider-hint">此处选择要编辑的连接；项目使用哪个服务商，由上方“服务商与模型”决定。</p></div>
       <label>API 地址<input type="url" value={endpoint} onChange={e=>{setEndpoint(e.target.value);setNotice('');}} autoComplete="off" spellCheck={false}/></label>
       <label>API Key<input type="password" value={key} onChange={e=>{setKey(e.target.value);setNotice('');}} autoComplete="new-password" maxLength={512} spellCheck={false} placeholder={profile.credential_present?'已保存；留空保留原 Key':'填写此服务商的 Key'} aria-describedby="provider-key-note"/></label>
       <p id="provider-key-note" className="provider-hint">{profile.credential_present?'密钥已保存，不会显示或回传。留空保留原值。':'此服务商尚未配置密钥。'}</p>
      </fieldset>
      <div className="provider-actions"><button className="primary-button" disabled={locked||!connectionDirty||(!profile.credential_present&&!key.trim())} onClick={()=>void save('connection')}>{pending==='connection'?'正在保存…':'保存共享连接'}</button></div>
     </section>
     <section className="settings-subsection" aria-label="项目初始默认设置"><div className="settings-subsection-heading"><h4>项目初始默认</h4><span className="settings-badge">手动保存</span></div>
      <p className="provider-hint">当前默认：{active?.title} · {modelDisplayName(active?.model)}。新项目首次使用时采用此选择，已有项目的独立选择保留。</p>
      <div className="provider-field provider-field-model"><span>默认服务商与模型</span><ComposerSelect label="初始默认服务商与模型" variant="form" includeGroupInValue value={defaultProvider+'/'+defaultModel} disabled={locked||connectionDirty} options={value.profiles.flatMap(p=>p.models.map(m=>({value:p.id+'/'+m,label:modelDisplayName(m),group:p.title,disabled:!p.credential_present,description:p.credential_present?undefined:'请先保存此服务商的 API Key'})))} onChange={v=>{const [provider,...parts]=v.split('/');setDefaultProvider(provider);setDefaultModel(parts.join('/'));setNotice('');}}/></div>
      {connectionDirty&&<p className="provider-hint">请先保存上方连接修改，再调整初始默认模型。</p>}
      <div className="provider-actions"><button className="outline-button" disabled={locked||connectionDirty||!defaultProfile.credential_present||(defaultProvider===value.active&&defaultModel===active?.model)} onClick={()=>void save('default')}>{pending==='default'?'正在设置…':'设为初始默认'}</button></div>
     </section>
    </>:<p className="provider-hint">正在读取共享连接…</p>}
    {runtime.project_routing_enabled&&pool&&pool.provider_id===selected&&<section className="settings-subsection provider-pool-settings" aria-label="共享接口并发"><div className="settings-subsection-heading"><h4>接口并发</h4><span className="settings-badge">手动保存</span></div><p className="provider-hint">所有项目共用 {profile?.title} 的并发上限，每个项目内按顺序执行。降低上限后，已派发任务继续完成。</p><label>最多同时执行的任务数<input aria-label="接口并发上限" type="number" min={1} max={8} step={1} value={capacity} disabled={poolBusy||busy} onChange={e=>setCapacity(Number(e.target.value))}/></label><div className="provider-actions"><button className="outline-button" disabled={poolBusy||busy||!Number.isInteger(capacity)||capacity<1||capacity>8||capacity===pool.max_concurrent_turns} onClick={()=>void savePool()}>{poolBusy?'正在保存…':'保存并发上限'}</button></div></section>}
    {poolNote&&<p className="settings-feedback" role="status">{poolNote}</p>}
   </div>
  </details>
  {error&&<p role="alert" className="settings-feedback settings-error">{error}</p>}
  {notice&&<p role="status" className="settings-feedback">{notice}</p>}
 </div>;
}

export function OutputLimitSettings({option,value,busy,onChange}:{option:OutputOptions;value:number;busy:boolean;onChange:(value:number)=>void}){
 return <div className="provider-field"><span>单次输出上限</span><ComposerSelect label="设置输出上限" variant="form" value={String(value)} disabled={busy} options={option.choices.map(v=>({value:String(v),label:(v/1024)+'K',description:v===option.default?'默认最大档位':undefined}))} onChange={v=>onChange(Number(v))}/><p className="provider-hint">思考与正文合计，默认最大 {option.default/1024}K tokens；手动选择按模型记忆。</p></div>;
}
