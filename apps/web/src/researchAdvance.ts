import type {LoopAdvance,LoopView,ResearchStageView} from './generated';
import {formalApi} from './FormalStudy';

export function nextStepIntent(text:string):'advance'|'choose'|null{
 const value=text.trim().replace(/[。！!]$/,'').replace(/^(请|帮我)/,'').replace(/吧$/,'');
 if(/^(整理成果并进入分析|结束探索并进入分析|进入结果分析(?:与科学审核)?|进入分析|进入下一(?:阶段|环节)|下一阶段|切换并继续)$/.test(value))return 'advance';
 return /^(继续|下一步|好|好的|按你说的来)$/.test(value)?'choose':null;
}
export async function advanceResearch(cid:string,value:LoopView,requestKey:string){
 const info=value.next_step;
 if(!info?.can_advance)throw Error(info?.blocker||'stage_changed');
 const body:LoopAdvance={request_key:requestKey,expected_revision:value.revision,
  expected_workflow_revision:info.workflow_revision,expected_goal_revision:info.goal_revision};
 try{return await formalApi<ResearchStageView>('/conversations/'+cid+'/innovation-loop/advance',{method:'POST',body:JSON.stringify(body)});}
 catch(error){
  // A lost response may follow a committed transfer. Read its persisted receipt
  // before offering a retry; do not dispatch a second model or duplicate transfer.
  try{const stage=await formalApi<ResearchStageView>('/conversations/'+cid+'/stage');
   if(stage.stage_id==='analysis'&&stage.conversation_id!==cid){
    // The public history omits handoff bodies. Read the destination's exact
    // incoming package instead of depending on private history fields.
    const destination=await formalApi<ResearchStageView>('/conversations/'+stage.conversation_id+'/stage');
    const receipt=destination.incoming_handoff as {source_conversation?:string;loop_closeout?:{loop_id?:string}}|undefined;
    if(destination.stage_id==='analysis'&&receipt?.source_conversation===cid&&receipt.loop_closeout?.loop_id===value.id)return destination;
   }
  }catch{/* Preserve the original failure when reconciliation is unavailable. */}
  throw error;
 }
}

export const nextStepErrors:Record<string,string>={
 innovation_loop_revision_conflict:'研究状态已变化，请查看更新后的进展再选择。',
 stage_changed:'阶段状态已变化，请查看当前阶段后重试。',stage_goal_changed:'任务状态已变化，请查看最新进展后重试。',
 innovation_loop_goal_changed:'此研究的任务已调整，请在当前任务中核对后续工作。',
 stage_active_turn:'当前回合尚未结束，请稍后交接。',runtime_busy:'模型会话仍在处理，请稍后重试；已准备的交接会保留。',
 stage_training_not_terminal:'仍有训练在运行或执行结果待核对，请在执行记录中处理后交接。',
 innovation_loop_no_completed_fit:'尚无已完成的拟合回执，请先在研究记录中核对实验状态。',
 stage_evidence_changed:'交接材料或回执版本发生变化，请先核对原材料。',
 innovation_loop_metric_evidence_changed:'已复盘指标的文件与原回执不一致，请先核对实验记录。',
 innovation_loop_reviewed_plan_changed:'已复盘实验的方案版本发生变化，请先核对实验记录。',
 innovation_loop_stage_closed:'此轮研究已进入阶段交接，请从阶段入口继续。',
};
