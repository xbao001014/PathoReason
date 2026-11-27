"""Train-only sampling for resource pilots; never infer roles from file names."""
import csv
from pathlib import Path


def train_rows(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as stream:
        rows=list(csv.DictReader(stream))
    result=[]
    for row in rows:
        path=(row.get('train_slide_path') or '').strip()
        if path:result.append({'path':path,'label':int(row['train_label'])})
    if len({r['path'] for r in result})!=len(result):raise ValueError('gpu_pilot_duplicate_training_path')
    if len(result)<2:raise ValueError('gpu_pilot_training_samples_required')
    return result


def choose_samples(inputs,split_id,count):
    files={f['id']:f for f in inputs};by_path={f['path']:f for f in inputs}
    rows=train_rows(files[split_id]['path'])
    ranked=sorted(rows,key=lambda r:(Path(r['path']).stat().st_size,r['path']))
    count=min(count,len(ranked));positions=sorted({round(i*(len(ranked)-1)/(count-1)) for i in range(count)})
    selected=[by_path[ranked[i]['path']]['id'] for i in positions]
    if any(files[i]['role']!='development' for i in selected):raise ValueError('gpu_pilot_development_only')
    return selected


def validate_pilot_inputs(plan):
    files={f['id']:f for f in plan['inputs']}
    for unit in plan['units']:
        split=unit.get('split_input_id');samples=unit.get('pilot_samples') or []
        if not split or len(samples)<2 or len(samples)!=len(set(samples)):raise ValueError('gpu_pilot_explicit_samples_required')
        allowed={r['path'] for r in train_rows(files[split]['path'])}
        if set(unit['input_ids'])!={split,*samples}:raise ValueError('gpu_pilot_unnecessary_input')
        if any(files[i]['role']!='development' or files[i]['path'] not in allowed for i in samples):raise ValueError('gpu_pilot_sample_outside_training')
