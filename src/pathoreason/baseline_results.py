"""Aggregate-only projection of registered baseline reports; no metric recomputation."""
import math
from pathlib import PurePosixPath

SCHEMA='pathoreason.baseline-results/1'


def number(value,lo=None,hi=None):
    if type(value) not in (int,float):return None
    try:
        return value if math.isfinite(value) and (lo is None or value>=lo) and (hi is None or value<=hi) else None
    except OverflowError:
        return None


def interval(value,lo=None,hi=None):
    if not isinstance(value,list) or len(value)!=2:return None
    a,b=(number(x,lo,hi) for x in value)
    return [a,b] if a is not None and b is not None and a<=b else None


def text(value):return value[:240] if isinstance(value,str) else ''
def lines(value):return [text(v) for v in value[:30] if isinstance(v,str)] if isinstance(value,list) else []


def run_binding(pid,doc,records):
    eid=doc.get('experiment_id');rid=doc.get('run_id');record=records.get(eid,{}) if isinstance(eid,str) else {}
    unknown=dict(state='unverified',experiment_id=text(eid),run_id=text(rid),conversation_id=None,
        status=None,total=None,completed=None,fits_completed=None,evaluations_completed=None,failed_attempts=None)
    e=record.get('experiment',{});attempts=record.get('attempts',[])
    if e.get('project_id')!=pid or e.get('plan',{}).get('purpose','formal')!='formal':return unknown
    units={u['id']:u for u in e['plan'].get('units',[])}
    same=[a for a in attempts if a.get('scope_digest')==e.get('scope_digest')]
    if not e.get('scope_digest') or not rid or not any(a.get('run_id')==rid and a.get('status')=='completed' for a in same):return unknown
    complete={a['unit_id'] for a in same if a.get('status')=='completed' and a['unit_id'] in units}
    return dict(state='matched' if units and len(complete)==len(units) and e.get('status')=='completed' else 'incomplete',
        experiment_id=text(eid),run_id=text(rid),conversation_id=e.get('conversation_id'),status=e.get('status'),
        total=len(units),completed=len(complete),fits_completed=sum(units[u]['phase']=='fit' for u in complete),
        evaluations_completed=sum(units[u]['phase']=='evaluate' for u in complete),
        failed_attempts=sum(a.get('status')=='failed' for a in attempts))


def source_stem(artifact):
    ref=artifact.get('source_ref')
    path=ref.get('resource_id') if isinstance(ref,dict) else None
    if not isinstance(path,str) or not path:return ''
    try:return str(PurePosixPath(path).with_suffix(''))
    except ValueError:return ''


def project_baseline_results(pid,artifacts,docs,records=None,outcomes=None,visible_conversations=None):
    records=records or {};reports=[];notices=[]
    for a in reversed(artifacts):
        doc=docs.get(a['id'],{})
        if doc.get('schema_version')!=SCHEMA:continue
        if a.get('project_id')!=pid or not isinstance(doc.get('arms'),dict) or not 1<=len(doc['arms'])<=64:
            notices.append(a['id']+'：基线汇总身份或格式无法核对');continue
        seeds=doc.get('seeds',[])
        if not isinstance(seeds,list) or len(seeds)>1000 or any(type(s) is not int for s in seeds) or len(set(seeds))!=len(seeds):
            notices.append(a['id']+'：基线汇总种子声明无法核对');continue
        arms=[];comparisons=[];late=[];warnings=[]
        for key,row in doc['arms'].items():
            if not isinstance(row,dict):continue
            values=row.get('auroc_by_seed',{});values=values if isinstance(values,dict) else {}
            by_seed=[dict(seed=s,value=number(values.get(str(s)),0,1)) for s in seeds]
            if any(v['value'] is None for v in by_seed):warnings.append('部分种子分数缺失或无效；不以现有分数重算均值。')
            arms.append(dict(id=text(key),label=text(row.get('label')) or text(key).replace('_',' '),
                auc_mean=number(row.get('auroc_mean'),0,1),auc_sd=number(row.get('auroc_sd'),0),
                ensemble_auc=number(row.get('auroc_mean_score'),0,1),ensemble_ci95=interval(row.get('auroc_mean_score_ci95'),0,1),
                auprc_mean=number(row.get('auprc_mean'),0,1),brier_mean=number(row.get('brier_mean'),0,1),
                seed_icc=number(row.get('seed_icc_2_1')),by_seed=by_seed))
        for key,row in (doc.get('comparisons',{}) if isinstance(doc.get('comparisons'),dict) else {}).items():
            if len(comparisons)>=64:break
            if isinstance(row,dict):comparisons.append(dict(id=text(key),label=text(row.get('label')) or text(key).replace('_minus_',' − ').replace('_',' '),
                delta=number(row.get('delta_mean'),-1,1),ci95=interval(row.get('paired_bootstrap_ci95'),-1,1)))
        for arm,methods in (doc.get('late_fusion',{}) if isinstance(doc.get('late_fusion'),dict) else {}).items():
            if not isinstance(methods,dict):continue
            for method,row in methods.items():
                if len(late)<64 and isinstance(row,dict):late.append(dict(label=text(arm).replace('_',' ')+' · '+text(method),
                    auc_mean=number(row.get('auroc_mean'),0,1),auc_sd=number(row.get('auroc_sd'),0)))
        binding=run_binding(pid,doc,records)
        if visible_conversations is not None and binding['conversation_id'] not in visible_conversations:
            binding['conversation_id']=None
        if binding['state']!='matched':warnings.append('实验完成回执尚未完整匹配；汇总数字不作为正式矩阵完成证明。')
        context=next((h for h in (outcomes or {}).get('handoffs',[]) if h.get('stage_id')=='baseline'
            and any(m.get('id')==a['id'] for m in h.get('materials',[]))),{})
        stem=source_stem(a)
        companions=[m for m in artifacts if m.get('project_id')==pid and m.get('media_type')=='text/markdown'
            and stem and source_stem(m)==stem]
        companion=companions[0]['id'] if companions and len({m.get('sha256') for m in companions})==1 else None
        count=doc.get('test_subjects');positive=doc.get('test_positives')
        count=count if type(count) is int and count>=0 else None
        positive=positive if type(positive) is int and positive>=0 and (count is None or positive<=count) else None
        reports.append(dict(artifact_id=a['id'],title=a.get('title','基线汇总'),sha256=a['sha256'],report_artifact_id=companion,
            test_subjects=count,test_positives=positive,seeds=seeds,arms=arms,comparisons=comparisons,late_fusion=late,
            binding=binding,key_findings=lines(context.get('key_findings')),limitations=lines(context.get('limitations')),
            warnings=list(dict.fromkeys(warnings)),source_type='registered_report',scientific_approval=False))
        if len(reports)>=20:break
    return reports,notices
