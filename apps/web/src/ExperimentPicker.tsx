import {ComposerSelect} from './ComposerSelect';
import {statusTone,type StatusTone} from './status';
import type {ExperimentPresentation} from './generated';
import './experimentPicker.css';

export type ExperimentItem={id:string;status?:string;presentation?:ExperimentPresentation|null;gpu_pilot_status?:Record<string,unknown>|null;plan:{title:string;purpose?:string|null;gpu_pilot?:{parent_experiment_id:string}|null}};
export function experimentKind(item:ExperimentItem){return item.presentation?.kind||(['formal','gpu_pilot'].includes(item.plan.purpose||'')?item.plan.purpose!:'unknown');}
const kindTones:Record<string,StatusTone>={formal:'info',gpu_pilot:'warning',unknown:'neutral'};
export const experimentKindLabels:Record<string,string>={formal:'正式实验',gpu_pilot:'GPU 预实验',unknown:'类型待核对'};
export function experimentTitle(item:ExperimentItem){return experimentKind(item)==='gpu_pilot'?item.plan.title.replace(/^GPU\s*性能预实验\s*[·:：]\s*/,''):item.plan.title;}
export const experimentStage=(item:ExperimentItem)=>item.presentation?.stage_label||'阶段待核对';
export const experimentStageKey=(item:ExperimentItem)=>item.presentation?.supplement_number?`supplement:${item.presentation.supplement_number}`:item.presentation?.stage_id||'unknown';

export function ExperimentPicker({items,value,onChange,statusLabel,label='选择实验',disabled=false}:{items:ExperimentItem[];value:string;onChange:(id:string)=>void;statusLabel?:(status:string)=>string;label?:string;disabled?:boolean}){
 const order=['formal','gpu_pilot','unknown'];
 const options=order.flatMap(kind=>{const group=items.filter(x=>experimentKind(x)===kind);return group.map(x=>({value:x.id,label:experimentTitle(x),group:experimentKindLabels[kind]+` · ${group.length} 项`,tags:[experimentStage(x),{label:experimentKindLabels[kind],tone:kindTones[kind]}],description:[statusLabel?.(x.status||'')||x.status,x.presentation?.parent_experiment_id?`关联正式实验：${items.find(p=>p.id===x.presentation?.parent_experiment_id)?.plan.title||'不在当前列表'}`:''].filter(Boolean).join(' · ')}));});
 return <ComposerSelect label={label} variant="form" value={value} options={options} disabled={disabled} onChange={onChange}/>;
}
export function ExperimentIdentity({item,items,onChoose,statusLabel}:{item:ExperimentItem;items:ExperimentItem[];onChoose?:(id:string)=>void;statusLabel?:string}){
 const kind=experimentKind(item),parentId=item.presentation?.parent_experiment_id||item.plan.gpu_pilot?.parent_experiment_id,pilotId=item.presentation?.pilot_experiment_id||item.gpu_pilot_status?.pilot_experiment_id;
 const parent=items.find(x=>x.id===parentId),pilot=items.find(x=>x.id===pilotId),related=parent||pilot;
 const source=item.presentation?.stage_source;
 return <div className="experiment-identity" aria-label="实验归属" data-kind={kind} data-stage={experimentStageKey(item)}>
  <div className="experiment-tags"><span className="experiment-stage-tag" title={source==='pilot_parent'?'沿用关联正式实验的所属阶段':source==='conversation_history'?'根据明确的会话交接记录':source==='planning_record'?'按项目方案树的规划登记记录':source==='workflow_at_creation'?'按实验创建时的阶段记录':'尚无可核验的阶段归属'}>{experimentStage(item)}</span><span className={'experiment-kind-tag status-'+(kindTones[kind]||'neutral')}>{experimentKindLabels[kind]||experimentKindLabels.unknown}</span>{statusLabel&&<span role="status" className={'status-badge status-'+statusTone(item.status)}>{statusLabel}</span>}</div>
  {related&&onChoose?<button type="button" className="experiment-related" title={experimentTitle(related)} aria-label={(parent?'查看关联正式实验':'查看关联预实验')+'：'+experimentTitle(related)} onClick={()=>onChoose(related.id)}>关联实验<span aria-hidden="true">↗</span></button>:parentId&&<span className="experiment-relation-note">已关联正式实验，不在当前列表</span>}
 </div>;
}
