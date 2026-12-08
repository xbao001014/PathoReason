import {formalApi} from './FormalStudy';
import type {ResearchStageView,SupplementStart,SupplementReturn} from './generated';

export function supplementPlanText(text:string):string|null{
 const match=text.trim().match(/^(?:请|帮我)?(?:规划补充实验|补充实验|返回补充实验|做补充实验)[，,:：]\s*(.+)$/s);
 return match&&match[1].length<=2000?match[1]:null;
}

export function supplementIntent(text:string):'plan'|'draft'|'choose'|'return'|null{
 const t=text.trim().replace(/[。！!]$/,'').replace(/^(请|帮我)/,'').replace(/吧$/,'');
 if(supplementPlanText(text))return 'plan';
 if(/^(规划补充实验|补充实验|返回补充实验|做补充实验)$/.test(t))return 'plan';
 if(/^(基于现有证据起草|进入稿件阶段|开始写论文)$/.test(t))return 'draft';
 if(/^(返回分析|结束补充并返回分析|结束本批并返回分析)$/.test(t))return 'return';
 return /^(继续|下一步|下一阶段|进入下一阶段|切换并继续|好|好的)$/.test(t)?'choose':null;
}
export async function supplementRequest(cid:string,action:'start'|'return',body:SupplementStart|SupplementReturn,expectedBatch?:string){
 try{return await formalApi<ResearchStageView>('/conversations/'+cid+'/stage/supplement'+(action==='return'?'/return':''),{method:'POST',body:JSON.stringify(body)});}
 catch(error){
  try{const state=await formalApi<ResearchStageView>('/conversations/'+cid+'/stage'),b=state.supplement;
   if(action==='start'&&b&&b.origin_conversation_id===cid&&b.request_key===body.request_key)return state;
   if(action==='return'&&b&&b.id===expectedBatch&&b.status==='returned'&&state.stage_id==='analysis')return state;
  }catch{/* Unknown results stay unknown; keep the same request key on retry. */}
  throw error;
 }
}
export const supplementErrors:Record<string,string>={
 stage_changed:'阶段已更新，请查看最新交接后操作。',stage_goal_changed:'任务状态已变化，请核对最新进展。',
 stage_switch_choice_changed:'本次交接已按另一选择处理，请打开当前阶段会话。',
 supplement_question_changed:'来源分析的问题已变化，请重新选择当前问题。',
 supplement_question_required:'请选择一个问题，或填写要补充研究的问题。',
 supplement_changed:'补充批次已更新，请查看当前会话。',
 stage_evidence_changed:'来源分析或实验材料发生变化，请核对版本后再交接。',
 stage_training_not_terminal:'训练仍在执行或结果待核对，请先处理执行记录。',
 stage_active_turn:'当前回合尚未结束，请稍后操作。',runtime_busy:'模型会话仍在处理，请稍后重试，已有进展保留。',
 supplement_bounded_batch_required:'本批按选定问题推进，请在训练方案中审阅范围与预算后启动。',
 supplement_return_verification_failed:'交接核验未通过，请核对来源分析与补充材料。',
 supplement_output_evidence_changed:'补充实验输出与完成回执不一致，请先核对执行记录。',
};
