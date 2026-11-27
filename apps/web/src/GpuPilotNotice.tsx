import type {TrainingView} from './generated';

const states:Record<string,string>={precision_review_required:'已有低精度配置尚未通过训练稳定性核验；请由 Agent 准备 FP32 执行配置，保留原测量和历史。',not_prepared:'正式训练需先完成 GPU 性能预实验。',draft:'请先确认 GPU 性能预实验的独立预算。',ready:'GPU 性能预实验已就绪。',queued:'GPU 性能预实验正在排队。',running:'正在比较执行配置的吞吐、显存和数值偏差。',waiting_resource:'GPU 性能预实验正在等待计算资源。',awaiting_freeze:'测量已完成，等待 Agent 核验报告并冻结执行配置。',failed:'预实验需要修复，正式训练继续等待。',budget_exhausted:'预实验预算已耗尽，正式训练继续等待。',stopped:'预实验已停止，正式训练继续等待。',cancelled:'预实验已取消，正式训练继续等待。',stale:'执行环境、数据或方案已变化，需要重新核验预实验。',frozen:'GPU 执行配置已核验并冻结，可确认正式实验预算。'};

export function GpuPilotNotice({view,onSelect}:{view:TrainingView;onSelect:(id:string)=>void}){
 const state=view.gpu_pilot_status;
 if(view.plan.purpose==='gpu_pilot')return <aside className="training-notice" aria-label="GPU 性能预实验说明"><strong>本次仅运行 GPU 性能预实验</strong><p>只在 FP32 下比较 CPU/GPU 预取，保持科研参数和有效 batch 不变；仅读取训练子样本。记录真实权重更新、吞吐、显存峰值及损失/梯度偏差。</p><p>预实验有独立预算；完成并冻结配置后，正式训练仍需单独确认。</p></aside>;
 if(!state)return null;
 const status=String(state.status),child=state.pilot_experiment_id;
 const measurements=(state.measurements&&typeof state.measurements==='object'?state.measurements:{}) as Record<string,Record<string,unknown>>;
 const metric=(id:string,key:string,scale=1)=>typeof measurements[id]?.[key]==='number'?(Number(measurements[id][key])/scale).toFixed(2):'—';
 return <aside className="training-notice" aria-label="GPU 预实验门禁"><strong>{status==='frozen'&&view.authorized?'本次训练使用已冻结的 GPU 执行配置。':states[status]||'GPU 预实验尚未完成核验，正式训练继续等待。'}</strong>{status!=='frozen'&&<p>预实验确认不会启动正式训练。报告缺失、超时或基线未通过时，正式训练保持等待。</p>}{state.measurement_reused_after_technical_repair===true&&<p>本次技术修复沿用此前测得的执行配置，未重新测量性能。</p>}{typeof child==='string'&&<button type="button" onClick={()=>onSelect(child)}>查看 GPU 性能预实验</button>}{view.plan.execution_profiles&&<details><summary>已冻结的执行配置</summary><ul>{Object.entries(view.plan.execution_profiles).map(([id,p])=><li key={id}>{id}：{(p.precision||'fp32').toUpperCase()}，CPU 预取 {p.cpu_prefetch}，GPU 预取 {p.gpu_prefetch}{measurements[id]&&<p>实测 {metric(id,'bags_per_second')} bag/秒 · 峰值预留显存 {metric(id,'peak_reserved_bytes',2**30)} GiB · 吞吐比 {metric(id,'speedup')}×</p>}</li>)}</ul></details>}</aside>;
}
