import {useCallback,useEffect,useMemo,useRef,useState} from 'react';
import {createReadGate} from './readCache';
import type {ModelSelectionView,ModelSelectionUpdate} from './generated';
export type SelectionPatch=Pick<ModelSelectionUpdate,'model'|'reasoning_effort'|'output_limit_tokens'>;
const messages:Record<string,string>={provider_settings_stale:'模型设置已被其他窗口修改，已读取最新设置，请重新选择。',provider_switch_busy:'模型连接正在切换，请稍后重试。',model_not_configured:'当前连接不支持此模型，请重新选择。',reasoning_effort_not_supported:'当前模型不支持此思考档位。',output_limit_not_supported:'当前模型不支持此输出上限。'};
async function request(body?:ModelSelectionUpdate):Promise<ModelSelectionView>{
 const response=await fetch('/api/v1/settings/model',{cache:'no-store',...(body?{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 const value=await response.json().catch(()=>{throw new Error('模型设置服务暂时不可用，请稍后重试。');});
 if(!response.ok)throw new Error(messages[value.detail]||'模型设置未保存，请稍后重试。');return value;
}
export function useModelSelection(enabled:boolean,onError:(e:unknown)=>void){
 const [value,setValue]=useState<ModelSelectionView|null>(null),[busy,setBusy]=useState(false);
 const current=useRef(value),pending=useRef(false),channel=useRef<BroadcastChannel|null>(null),error=useRef(onError);error.current=onError;
 const accept=useCallback((next:ModelSelectionView)=>{if(!current.current||next.revision>=current.current.revision){if(JSON.stringify(next)===JSON.stringify(current.current))return;current.current=next;setValue(next);}},[]);
 const reads=useMemo(()=>createReadGate(async()=>{const next=await request();accept(next);return current.current!;}),[accept]);
 const refresh=useCallback(()=>reads.request(),[reads]);
 useEffect(()=>{if(!enabled)return;void refresh().catch(e=>error.current(e));
  const sync=()=>{if(document.visibilityState==='visible')void refresh().catch(()=>{});};
  const timer=setInterval(()=>{if(document.visibilityState==='visible')void reads.poll().catch(()=>{});},15000);window.addEventListener('focus',sync);document.addEventListener('visibilitychange',sync);
  const bc=typeof BroadcastChannel!=='undefined'?new BroadcastChannel('pathoreason-model-selection'):null;channel.current=bc;if(bc)bc.onmessage=sync;
  return()=>{clearInterval(timer);window.removeEventListener('focus',sync);document.removeEventListener('visibilitychange',sync);bc?.close();channel.current=null;};
 },[enabled,refresh,reads]);
 async function change(patch:SelectionPatch){
  const old=current.current;if(pending.current||!old)throw new Error('模型设置正在同步，请稍后重试。');
  pending.current=true;setBusy(true);
  try{const next=await request({expected_revision:old.revision,provider_revision:old.provider_revision,provider_id:old.provider_id,...patch});accept(next);channel.current?.postMessage(next.revision);return next;}
  catch(e){try{await refresh();}catch{}throw e;}finally{pending.current=false;setBusy(false);}
 }
 return {value,busy:enabled&&(busy||!value),refresh,change};
}
export type ModelSelectionController=ReturnType<typeof useModelSelection>;
