import type {ModelSelectionController} from './useModelSelection';
import {modelDisplayName} from './modelNames';
import {useEffect,useState} from 'react';
import type {OutputOptions,TurnOutputView,GoalControl,ReasoningOptions} from './generated';
type ReasoningEffort=NonNullable<GoalControl['reasoning_effort']>;
import {formalApi} from './FormalStudy';
import {ComposerSelect} from './ComposerSelect';

export function OutputRecovery({selection,turnId,busy,readOnly,onResume}:{selection?:ModelSelectionController;turnId:string;busy:boolean;readOnly:boolean;onResume:(effort:ReasoningEffort,limit:number,model:string)=>Promise<void>}){
 const [info,setInfo]=useState<TurnOutputView|null>(null),[options,setOptions]=useState<OutputOptions|null>(null),[error,setError]=useState('');
 const [capabilities,setCapabilities]=useState<ReasoningOptions[]>([]);
 const [effort,setEffort]=useState<ReasoningEffort>('high'),[limit,setLimit]=useState(8192);
 useEffect(()=>{let live=true;setInfo(null);setError('');Promise.all([formalApi<TurnOutputView>('/turns/'+turnId+'/output'),formalApi<OutputOptions[]>('/models/output'),fetch('/api/v1/models/reasoning').then(r=>r.json() as Promise<ReasoningOptions[]>)]).then(([v,all,efforts])=>{if(!live)return;setInfo(v);setCapabilities(efforts);setOptions(all.find(o=>o.model===v.model)||null);setLimit(v.output_limit_tokens||8192);setEffort(['none','low','high','max'].includes(v.reasoning_effort||'')?v.reasoning_effort as ReasoningEffort:'high');}).catch(e=>{if(live)setError(e.message);});return()=>{live=false;};},[turnId]);
 const current=selection?.value,chosenModel=current?.model||info?.model||'',chosenEffort=current?.reasoning_effort||effort,chosenLimit=current?.output_limit_tokens||limit;
 const chosenOutput=current?.output_options.find(o=>o.model===chosenModel)||options,chosenReasoning=(current?.reasoning_options||capabilities).find(o=>o.model===chosenModel);
 const locked=busy||Boolean(selection?.busy);
 const change=(patch:{reasoning_effort?:ReasoningEffort;output_limit_tokens?:number})=>{if(selection){void selection.change({model:chosenModel,...patch}).catch(e=>setError(e.message));}else{if(patch.reasoning_effort)setEffort(patch.reasoning_effort);if(patch.output_limit_tokens)setLimit(patch.output_limit_tokens);}};
 const count=(v:number|null|undefined)=>v==null?'未记录':v.toLocaleString();
 return <div className="output-recovery" aria-label="输出截断恢复">
  {info?<p className="output-usage">{info.model} 本次响应：思考 {count(info.reasoning_tokens)} · 正文 {count(info.output_tokens)} · 上限 {count(info.output_limit_tokens)} tokens</p>:<p>{error||'正在核对输出用量…'}</p>}
  {!readOnly&&info&&<form onSubmit={e=>{e.preventDefault();void onResume(chosenEffort,chosenLimit,chosenModel);}}>
   <p>恢复使用：{modelDisplayName(chosenModel)}</p><div className="output-recovery-fields"><label>单次输出上限<ComposerSelect label="恢复输出上限" variant="form" value={String(chosenLimit)} disabled={locked} options={(chosenOutput?.choices||[]).map(v=>({value:String(v),label:(v/1024)+'K tokens'}))} onChange={v=>change({output_limit_tokens:Number(v)})}/></label>
   <label>思考强度<ComposerSelect label="恢复思考强度" variant="form" value={chosenEffort} disabled={locked} options={(chosenReasoning?.efforts||[]).map(v=>({value:v,label:({none:'关闭思考',low:'低',high:'高',max:'最高'})[v]}))} onChange={v=>change({reasoning_effort:v as ReasoningEffort})}/></label></div>
   <p>思考与正文共用单次输出上限；调整不会增加项目总额度。恢复先核对已有成果，再按节点接续；再次截断会停止，不自动重试。</p>
   <button className="outline-button" type="submit" disabled={locked||!chosenOutput?.choices.includes(chosenLimit)||!chosenReasoning?.efforts.includes(chosenEffort)}>{busy?'正在恢复…':'按所选设置恢复'}</button>
   {error&&<p role="alert">{error}</p>}
  </form>}
 </div>;
}
