import {useEffect,useRef,useState} from 'react';
import type {PaperAdaptation,PaperOrigin,PaperPattern,PaperView as RawView} from './generated';
import {requestId} from './requestId';
import {fileDigest} from './fileDigest';
import {readSnapshots} from './readCache';
import {statusTone} from './status';
import './paper-guidance.css';

type Source={id:string;role:string;format:string;status:string;coverage:string;integrity:string;page_count:number|null;sha256:string;source_url:string};
type Package={id:string;origin_revision:number;current:boolean;stale:boolean;created_at:string;pattern:PaperPattern;adaptation:PaperAdaptation;artifacts:Record<string,string>};
type View=Omit<RawView,'documents'|'packages'|'decisions'>&{documents:Source[];packages:Package[];decisions:{package_id:string;action:string;feedback:string}[]};
const aspects:Record<string,string>={question:'研究问题',cohort:'队列',eligibility:'纳排标准',unit:'分析单位',modalities:'输入模态',endpoint:'标签／终点',steps:'研究步骤',methods:'方法',comparators:'比较对象',split:'数据划分',validation:'验证与统计',interpretation:'解释证据',limitations:'局限'};
const decisions:Record<string,string>={retain:'沿用',adjust:'调整',not_applicable:'不适用',pending:'待确认'};
const coverage:Record<string,string>={full_text:'全文来源',abstract_only:'仅摘要',partial:'部分来源',unreadable:'尚无法读取'};
const states:Record<string,string>={source_changed:'来源已变化',source_needed:'待补充来源',preparing:'方案准备中',awaiting_adoption:'待采用方案',adopted:'已采用方案',revision_requested:'待修订方案'};
const extraction:Record<string,string>={extracted:'文字已提取',extraction_insufficient:'提取不足',extraction_failed:'提取失败',encrypted:'加密 PDF'};
function failure(code:string){return ({paper_origin_changed:'来源或目标已变化，请刷新后核对。',paper_package_changed:'已有更新的方案，请刷新后核对。',paper_active_turn:'请等待当前回合结束后修改或采纳。',paper_pdf_identity_changed:'PDF 与当前登记文件不同，请先更新论文来源。',paper_pdf_signature_invalid:'文件不是有效 PDF。',paper_pdf_too_large:'PDF 不能超过 20 MB。',paper_source_too_large:'文件超过接收上限。',project_archived:'项目已归档，请先恢复。'} as Record<string,string>)[code]||'操作未完成，请刷新核对已有记录后重试。';}

export function PaperGuidancePanel({pid,compact=false,canEdit=false,onDiscuss}:{pid:string;compact?:boolean;canEdit?:boolean;onDiscuss?:(text:string,ids:string[])=>void}){
 const [view,setView]=useState<View|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[refresh,setRefresh]=useState(0),[feedback,setFeedback]=useState('');
 const [target,setTarget]=useState(''),[borrow,setBorrow]=useState(''),[link,setLink]=useState('');
 const [sourceFile,setSourceFile]=useState<File|null>(null),[supplement,setSupplement]=useState(false);
 const pending=useRef<{signature:string;key:string;revision?:number}|null>(null),lock=useRef(false);
 const base='/api/v2/formal-studies/'+encodeURIComponent(pid)+'/paper-guidance';
 useEffect(()=>{
  let live=true,polling=false,controller:AbortController|undefined;
  async function load(){if(polling||document.hidden)return;polling=true;controller=new AbortController();const timer=setTimeout(()=>controller?.abort(),20000),epoch=readSnapshots.epoch;
   try{const r=await fetch(base,{cache:'no-store',signal:controller.signal});if(!r.ok)throw new Error('论文研究材料读取失败。');const next:View|null=await r.json();if(next&&next.project_id!==pid)throw new Error('项目身份不匹配。');if(live&&epoch===readSnapshots.epoch){setView(next);setError('');}}
   catch(e){if(live)setError((e as Error).message);}finally{clearTimeout(timer);polling=false;}
  }
  void load();const timer=setInterval(load,10000);return()=>{live=false;controller?.abort();clearInterval(timer);};
 },[base,pid,refresh]);
 useEffect(()=>{if(view){setTarget(view.origin.target);setBorrow(view.origin.borrow||'');setLink(view.origin.reference.kind==='link'?view.origin.reference.locator||'':'');}},[view?.revision]);
 async function mutation(path:string,body:Record<string,unknown>,method='POST'){
  const signature=JSON.stringify({path,body,method});if(pending.current?.signature!==signature)pending.current={signature,key:requestId()};
  const r=await fetch(base+path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify({...body,request_key:pending.current.key})});
  const result=await r.json();if(!r.ok)throw new Error(failure(result.detail));readSnapshots.clear();setView(result);pending.current=null;return result as View;
 }
 async function act(work:()=>Promise<void>){if(lock.current||!canEdit)return;lock.current=true;setBusy(true);setError('');try{await work();}catch(e){setError((e as Error).message);}finally{lock.current=false;setBusy(false);}}
 if(!view&&!error)return null;
 if(!view)return <section className="paper-panel"><p role="alert">{error}</p><button onClick={()=>setRefresh(n=>n+1)}>重新读取论文材料</button></section>;
 const current=view.packages.find(p=>p.current),integrityChanged=view.documents.some(d=>d.integrity==='changed');
 const ids=current?Object.values(current.artifacts):[];
 async function decide(action:'adopt'|'revise'){
  if(!view||!current)return;
  await mutation('/decision',{expected_revision:view.revision,package_id:current.id,action,feedback:action==='revise'?feedback.trim():''});
  setFeedback('');
 }
 async function saveOrigin(){if(!view)return;const origin:PaperOrigin={...view.origin,target:target.trim(),borrow:borrow.trim(),reference:link.trim()?{kind:'link',locator:link.trim()}:view.origin.reference};await mutation('',{expected_revision:view.revision,origin},'PUT');}
 async function upload(){
  if(!view||!sourceFile)return;
  if(sourceFile.size>20*1024*1024||!sourceFile.name.toLowerCase().endsWith('.pdf'))throw new Error('请选择不超过 20 MB 的 PDF。');
  const sha256=await fileDigest(await sourceFile.arrayBuffer());
  const signature=JSON.stringify({operation:'upload',sha256,supplement});
  if(pending.current?.signature!==signature)pending.current={signature,key:requestId(),revision:view.revision};
  const r=await fetch(base+'/pdf?expected_revision='+pending.current.revision+'&request_key='+pending.current.key+'&role='+(supplement?'supplement':'main'),{method:'PUT',headers:{'Content-Type':'application/pdf'},body:sourceFile});
  const next=await r.json();if(!r.ok)throw new Error(failure(next.detail));readSnapshots.clear();setView(next);pending.current=null;setSourceFile(null);
 }
 const controls=<><p className="paper-next">{view.next_action}</p>{error&&<p role="alert" className="status-text status-danger">{error}</p>}{integrityChanged&&<p role="alert" className="status-text status-danger">原始来源文件发生变化，需重新登记和核对方案。</p>}
  {current&&view.phase==='awaiting_adoption'&&<div className="paper-decision"><button className="primary-button" disabled={!canEdit||busy||integrityChanged} onClick={()=>void act(()=>decide('adopt'))}>采用方案</button><label><span className="sr-only">方案修改意见</span><textarea value={feedback} maxLength={4000} disabled={!canEdit||busy} onChange={e=>setFeedback(e.target.value)} placeholder="提出修改或补充关键条件"/></label><button disabled={!canEdit||busy||!feedback.trim()} onClick={()=>void act(()=>decide('revise'))}>提出修改</button></div>}
  {view.phase==='adopted'&&<p>方案采纳仅记录当前设计；训练与科学／作者审核继续独立进行。</p>}
  {onDiscuss&&<div className="paper-buttons"><button disabled={!canEdit||busy} onClick={()=>onDiscuss(view.phase==='revision_requested'?'请按已保存的论文方案修改意见修订，保留原版本并提交新的拆解与适配方案。':'请读取本项目参考论文，核对原文事实与未知项，形成面向目标对象的路线拆解和适配方案；先提交方案，不启动训练。',ids)}>{view.phase==='revision_requested'?'在对话中修订方案':'在对话中分析论文'}</button></div>}</>;
 const materials=<>
  <div className="paper-sources"><h3>参考论文</h3>{view.origin.reference.kind==='link'?<a href={view.origin.reference.locator} target="_blank" rel="noreferrer">{view.origin.reference.locator}</a>:<p>{view.origin.reference.filename}</p>}{!view.documents.length&&<p>尚未接收可读取的正文。DOI／链接只登记论文身份。</p>}{view.documents.map(d=><article key={d.id}><strong>{d.role==='main'?'正文来源':'补充材料'}</strong><span className={'status-text status-'+statusTone(d.integrity==='changed'?'source_changed':d.status)}>{d.integrity==='changed'?'来源已变化':extraction[d.status]||d.status}</span><p>{coverage[d.coverage]} · {d.page_count??'未知'} {d.format==='pdf'?'页':'文本段'}</p><a href={base+'/documents/'+d.id+'/content'} target="_blank" rel="noreferrer">查看原始来源</a><details><summary>来源身份</summary><code>{d.sha256}</code>{d.source_url&&<p>{d.source_url}</p>}</details></article>)}</div>
  {current&&<><section><h3>{current.pattern.title}</h3><p>{current.pattern.core_question}</p><p>{coverage[current.pattern.reading_coverage]} · {current.adaptation.goal==='transfer'?'模式迁移':'原研究复现'}</p><p>{current.adaptation.objective}</p><div className="paper-table"><table><thead><tr><th>原设计</th><th>适配决定</th><th>新设计与依据</th></tr></thead><tbody>{current.pattern.facts.map(f=>{const item=current.adaptation.items.find(i=>i.fact_id===f.id);return <tr key={f.id}><td><strong>{aspects[f.aspect]}</strong><p>{f.statement}</p><span>{f.status==='unknown'?'原文未知':f.status==='conflicting'?'来源冲突':'原文报告'}</span>{(f.citations||[]).length>0&&<details><summary>原文位置</summary>{(f.citations||[]).map((c,i)=><blockquote key={i}><p>{view.documents.find(d=>d.id===c.document_id)?.role==='supplement'?'补充材料':'正文'} · {view.documents.find(d=>d.id===c.document_id)?.format==='text'?'文本段':'页'} {c.page} {c.section} {c.figure_table}</p>{c.quote}</blockquote>)}</details>}</td><td>{item?decisions[item.decision]:'待核对'}</td><td>{item?.new_design}<p>{item?.reason}</p></td></tr>;})}</tbody></table></div></section>
   <section><h3>最小验证与结论边界</h3><ul>{current.adaptation.minimum_validation.map((x,i)=><li key={i}>{x}</li>)}</ul><p>{current.adaptation.costs}</p><ul>{current.adaptation.supported_conclusions.map((x,i)=><li key={i}>{x}</li>)}</ul><p>{current.adaptation.comparability_limits}</p>{(current.adaptation.data_gaps||[]).length>0&&<><h3>数据缺口</h3><ul>{(current.adaptation.data_gaps||[]).map((x,i)=><li key={i}>{x.blocking?'关键缺口：':''}{x.description}</li>)}</ul></>}{(current.adaptation.unsupported_steps||[]).length>0&&<><h3>执行能力缺口</h3><ul>{current.adaptation.unsupported_steps!.map((x,i)=><li key={i}>{x}</li>)}</ul></>}<details><summary>原文与本次阅读局限</summary><ul>{current.pattern.limitations.map((x,i)=><li key={i}>{x}</li>)}</ul></details></section>
  </>}
  <details><summary>更新来源或目标</summary><form className="paper-edit" onSubmit={e=>{e.preventDefault();void act(saveOrigin);}}><label>目标对象<textarea required value={target} maxLength={2000} disabled={!canEdit||busy} onChange={e=>setTarget(e.target.value)}/></label><label>希望借鉴的部分<textarea value={borrow} maxLength={2000} disabled={!canEdit||busy} onChange={e=>setBorrow(e.target.value)}/></label><label>DOI／链接<input value={link} maxLength={2000} disabled={!canEdit||busy} onChange={e=>setLink(e.target.value)} placeholder="填写新来源以替换论文"/></label><p>更新会保留历史方案，并要求重新核对。</p><button disabled={!canEdit||busy||!target.trim()}>保存更新</button></form></details>
  <details><summary>上传正文或补充 PDF</summary><form className="paper-edit" onSubmit={e=>{e.preventDefault();void act(upload);}}><label>PDF（最多 20 MB）<input type="file" accept="application/pdf,.pdf" disabled={!canEdit||busy} onChange={e=>setSourceFile(e.target.files?.[0]||null)}/></label><label className="paper-checkbox"><input type="checkbox" disabled={!canEdit||busy} checked={supplement} onChange={e=>setSupplement(e.target.checked)}/>这是补充材料</label><button disabled={!canEdit||busy||!sourceFile}>接收并提取 PDF</button></form></details>
  {view.packages.length>1&&<details><summary>历史方案（{view.packages.length-1}）</summary>{view.packages.filter(p=>!p.current).map(p=><article key={p.id}><strong>{p.pattern.title}</strong><p>{p.stale?'来源或目标已变化':'已有后续版本'} · {new Date(p.created_at).toLocaleString('zh-CN')}</p><pre>{JSON.stringify({pattern:p.pattern,adaptation:p.adaptation},null,2)}</pre></article>)}</details>}
 </>;
 return <section className={'paper-panel'+(compact?' paper-compact':'')} aria-label="论文驱动研究"><header><h2>论文驱动研究</h2><span className={'status-text status-'+statusTone(view.phase)}>{states[view.phase]}</span><button disabled={busy} onClick={()=>setRefresh(n=>n+1)}>刷新</button></header><p className="paper-target">{view.origin.target}</p>{compact?<><details><summary>查看论文与适配方案</summary>{materials}</details>{controls}</>:<>{materials}{controls}</>}</section>;
}
