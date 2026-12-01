import {useEffect,useState} from 'react';
import {ComposerSelect} from './ComposerSelect';
import {statusTone} from './status';
import './baselineResults.css';

type Arm={id:string;label:string;auc_mean:number|null;auc_sd:number|null;ensemble_auc:number|null;ensemble_ci95:number[]|null;auprc_mean:number|null;brier_mean:number|null;seed_icc:number|null;by_seed:{seed:number;value:number|null}[]};
export type BaselineReport={artifact_id:string;title:string;sha256:string;report_artifact_id:string|null;test_subjects:number|null;test_positives:number|null;seeds:number[];arms:Arm[];comparisons:{id:string;label:string;delta:number|null;ci95:number[]|null}[];late_fusion:{label:string;auc_mean:number|null;auc_sd:number|null}[];binding:{state:string;experiment_id:string;run_id:string;conversation_id:string|null;status:string|null;total:number|null;completed:number|null;fits_completed:number|null;evaluations_completed:number|null;failed_attempts:number|null};key_findings:string[];limitations:string[];warnings:string[];scientific_approval:false};
const val=(n:number|null|undefined)=>typeof n==='number'&&Number.isFinite(n)?n.toFixed(3):'—';
const mean=(m:number|null,s:number|null)=>m==null?'—':s==null?val(m):`${val(m)} ± ${val(s)}`;
const ci=(r:number[]|null)=>r?`${val(r[0])}–${val(r[1])}`:'未报告';
const signed=(n:number|null)=>n==null?'—':`${n>0?'+':''}${val(n)}`;
export function BaselineResults({reports,onArtifact,onConversation}:{reports:BaselineReport[];onArtifact:(id:string)=>void;onConversation:(id:string)=>void}){
 const [selected,setSelected]=useState('');
 useEffect(()=>{if(!reports.some(r=>r.artifact_id===selected))setSelected(reports[0]?.artifact_id||'');},[reports,selected]);
 const r=reports.find(r=>r.artifact_id===selected)||reports[0];if(!r)return null;
 const bound=r.binding.state==='matched';
 return <section className="rw-card br-results" aria-label="基线实验结果">
  <header><div><h2>基线实验结果</h2><p className="rw-caption">锁定测试汇总 · 各训练种子的平均表现与平均预测分数分别展示</p></div><span className={'status-badge status-'+statusTone(bound?'completed':'unknown')}>{bound?'已绑定完成回执':'运行关联待核对'}</span></header>
  {reports.length>1&&<div className="br-selector"><ComposerSelect variant="form" label="结果报告版本" value={r.artifact_id} options={reports.map(x=>({value:x.artifact_id,label:x.title}))} onChange={setSelected}/></div>}
  <div className="br-context"><span>测试样本 <strong>{r.test_subjects??'未报告'}</strong></span><span>阳性 <strong>{r.test_positives??'未报告'}</strong></span><span>训练种子 <strong>{r.seeds.length||'未报告'}</strong></span>{r.binding.total!=null&&<span>完成单元 <strong>{r.binding.completed} / {r.binding.total}</strong></span>}{r.binding.failed_attempts!=null&&r.binding.failed_attempts>0&&<span>保留失败尝试 <strong>{r.binding.failed_attempts}</strong></span>}</div>
  <div className="rw-table-scroll br-table" tabIndex={0} role="region" aria-label="基线测试指标，可横向滚动"><table><thead><tr><th scope="col">比较方案</th><th scope="col">测试 AUC<br/><span>种子均值 ± SD</span></th><th scope="col">平均预测分数 AUC</th><th scope="col">平均预测分数 AUC 的 95% CI</th></tr></thead><tbody>{r.arms.map(a=><tr key={a.id}><th scope="row">{a.label}</th><td>{mean(a.auc_mean,a.auc_sd)}</td><td>{val(a.ensemble_auc)}</td><td>{ci(a.ensemble_ci95)}</td></tr>)}</tbody></table></div>
  <p className="rw-caption">SD 描述训练种子间波动；95% CI 属于平均预测分数的 AUC，不能当作种子均值的置信区间。数值来自已登记汇总报告，未在界面重新计算或完成独立科学审核。</p>
  {r.comparisons.length>0&&<details className="br-details" open><summary>配对比较与不确定性</summary><div className="rw-table-scroll" tabIndex={0} role="region" aria-label="配对 AUC 差值与置信区间"><table><thead><tr><th>比较</th><th>平均 ΔAUC</th><th>配对 bootstrap 95% CI</th><th>区间读数</th></tr></thead><tbody>{r.comparisons.map(c=><tr key={c.id}><th scope="row">{c.label}</th><td>{signed(c.delta)}</td><td>{ci(c.ci95)}</td><td>{!c.ci95?'未报告':c.ci95[0]<=0&&c.ci95[1]>=0?'CI 跨 0':'CI 不跨 0'}</td></tr>)}</tbody></table></div><p className="rw-caption">区间是否跨 0 只描述本报告的比较，不替代多重比较核查或独立科学审核。</p></details>}
  <details className="br-details"><summary>更多指标、种子分数与晚融合</summary><div className="rw-table-scroll" tabIndex={0} role="region" aria-label="更多测试指标"><table><thead><tr><th>方案</th><th>AUPRC 均值</th><th>Brier 均值</th><th>种子间 ICC</th>{r.seeds.map(s=><th key={s}>种子 {s} AUC</th>)}</tr></thead><tbody>{r.arms.map(a=><tr key={a.id}><th scope="row">{a.label}</th><td>{val(a.auprc_mean)}</td><td>{val(a.brier_mean)}</td><td>{val(a.seed_icc)}</td>{r.seeds.map(s=><td key={s}>{val(a.by_seed.find(v=>v.seed===s)?.value)}</td>)}</tr>)}</tbody></table></div>{r.late_fusion.length>0&&<div className="rw-table-scroll"><table><thead><tr><th>晚融合方案</th><th>测试 AUC：种子均值 ± SD</th></tr></thead><tbody>{r.late_fusion.map(a=><tr key={a.label}><th scope="row">{a.label}</th><td>{mean(a.auc_mean,a.auc_sd)}</td></tr>)}</tbody></table></div>}</details>
  {(r.limitations.length>0||r.warnings.length>0)&&<details className="br-details" open><summary>研究限制与核验范围</summary><ul>{[...r.warnings,...r.limitations].map((x,i)=><li key={i}>{x}</li>)}</ul></details>}
  <p className="rw-caption">测试评估已发生；后续复用该测试集不能视为新的盲测。运行完成回执与汇总数值的独立复算分别核验。</p>
  <div className="rw-buttons"><button className="outline-button" onClick={()=>onArtifact(r.report_artifact_id||r.artifact_id)}>查看完整报告</button><button className="outline-button" onClick={()=>onArtifact(r.artifact_id)}>查看原始 JSON</button>{r.binding.conversation_id&&<button className="outline-button" onClick={()=>onConversation(r.binding.conversation_id!)}>查看实验来源</button>}</div>
  <details className="br-details"><summary>来源与运行身份</summary><dl><dt>汇总来源</dt><dd>{r.title}</dd><dt>实验</dt><dd>{r.binding.experiment_id||'未声明'}</dd><dt>报告关联运行</dt><dd>{r.binding.run_id||'未声明'}</dd><dt>文件 SHA-256</dt><dd>{r.sha256}</dd></dl></details>
 </section>;
}
