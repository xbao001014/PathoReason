import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {createReadGate} from './readCache';
import type {ModelSelectionView,ModelSelectionUpdate} from './generated';
export type SelectionPatch=Pick<ModelSelectionUpdate,'model'|'reasoning_effort'|'output_limit_tokens'> & {provider_id?:string};
const messages:Record<string,string>={provider_settings_stale:'模型设置已被其他窗口修改，已读取最新设置，请重新选择。',provider_switch_busy:'模型连接正在切换，请稍后重试。',provider_key_missing:'此接口尚未配置 Key，请在连接设置中配置。',model_not_configured:'当前接口不支持此模型，请重新选择。',reasoning_effort_not_supported:'当前模型不支持此思考档位。',output_limit_not_supported:'当前模型不支持此输出上限。'};
async function request(url:string,body?:ModelSelectionUpdate):Promise<ModelSelectionView>{
 const response=await fetch(url,{cache:'no-store',...(body?{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 const value=await response.json().catch(()=>{throw new Error('模型设置服务暂时不可用，请稍后重试。');});
 if(!response.ok)throw new Error(messages[value.detail]||'模型设置未保存，请稍后重试。');return value;
}
export function useModelSelection(enabled:boolean,onError:(e:unknown)=>void,projectId?:string){
 const url=projectId?'/api/v2/research-projects/'+encodeURIComponent(projectId)+'/model-selection':'/api/v1/settings/model';
 const [value,setValue]=useState<ModelSelectionView|null>(null),[busyScope,setBusyScope]=useState('');
 const scope=useRef(url);scope.current=url;
 const current=useRef<{url:string;value:ModelSelectionView}|null>(null),pending=useRef(new Set<string>()),channel=useRef<BroadcastChannel|null>(null),error=useRef(onError);error.current=onError;
 const accept=useCallback((next:ModelSelectionView)=>{if(scope.current!==url)return;if(current.current?.url===url&&next.revision<current.current.value.revision)return;current.current={url,value:next};setValue(next);},[url]);
 const reads=useMemo(()=>createReadGate(async()=>{const next=await request(url);if(scope.current!==url)throw new Error('项目已切换，请在当前项目重新操作。');accept(next);return next;}),[url,accept]);
 const refresh=useCallback(()=>reads.request(),[reads]);
 useEffect(()=>{if(!enabled)return;void refresh().catch(e=>{if(scope.current===url)error.current(e);});
  const sync=()=>{if(document.visibilityState==='visible')void refresh().catch(()=>{});};
  const timer=setInterval(()=>{if(document.visibilityState==='visible')void reads.poll().catch(()=>{});},15000);window.addEventListener('focus',sync);document.addEventListener('visibilitychange',sync);
  const bc=typeof BroadcastChannel!=='undefined'?new BroadcastChannel('pathoreason-model-selection:'+url):null;channel.current=bc;if(bc)bc.onmessage=sync;
  return()=>{clearInterval(timer);window.removeEventListener('focus',sync);document.removeEventListener('visibilitychange',sync);bc?.close();if(channel.current===bc)channel.current=null;};
 },[enabled,refresh,reads,url]);
 async function change(patch:SelectionPatch){
  const old=current.current?.url===url?current.current.value:null;if(pending.current.has(url)||!old||scope.current!==url)throw new Error('模型设置正在同步，请稍后重试。');
  pending.current.add(url);setBusyScope(url);
  try{const next=await request(url,{expected_revision:old.revision,provider_revision:old.provider_revision,provider_id:old.provider_id,...patch});accept(next);if(scope.current===url)channel.current?.postMessage(next.revision);return next;}
  catch(e){if(scope.current===url)try{await refresh();}catch{}throw e;}finally{pending.current.delete(url);setBusyScope(previous=>previous===url?'':previous);}
 }
 const visible=value&&(projectId?value.project_id===projectId:!value.project_id)?value:null;
 return {value:visible,busy:enabled&&(busyScope===url||!visible),refresh,change};
}
export type ModelSelectionController=ReturnType<typeof useModelSelection>;
