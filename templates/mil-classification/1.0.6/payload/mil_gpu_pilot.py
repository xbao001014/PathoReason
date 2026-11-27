"""Task-local, bounded resource comparisons; no scientific hyperparameter search."""
from collections import deque
from contextlib import nullcontext
import hashlib
import json
import math
from pathlib import Path
import statistics
import time

SCHEMA='mil-gpu-pilot/1'


def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()


def precision_context(profile,device):
    if profile['precision']=='fp32':return nullcontext()
    import torch
    return torch.autocast(device_type='cuda',dtype=torch.bfloat16)


class DevicePrefetch:
    def __init__(self,loader,depth,device):self.loader=loader;self.depth=depth;self.device=device
    def __len__(self):return len(self.loader)
    def __iter__(self):
        import torch
        stream=torch.cuda.Stream(device=self.device);iterator=iter(self.loader);queue=deque()
        def append():
            try:batch=next(iterator)
            except StopIteration:return
            with torch.cuda.stream(stream):
                copied=[x.pin_memory().to(self.device,non_blocking=True) if x.device.type=='cpu' else x for x in batch]
                event=torch.cuda.Event();event.record(stream)
            queue.append((copied,event))
        for _ in range(self.depth):append()
        while queue:
            batch,event=queue.popleft();current=torch.cuda.current_stream(self.device);current.wait_event(event)
            for value in batch:value.record_stream(current)
            append()
            yield batch


def execution_loader(loader,profile,device):
    if profile['cpu_prefetch']:
        from mil_performance import PrefetchLoader
        loader=PrefetchLoader(loader,profile['cpu_prefetch'])
    if profile['gpu_prefetch']:loader=DevicePrefetch(loader,profile['gpu_prefetch'],device)
    return loader


def select_profile(rows,spec):
    groups={i:[r for r in rows if r['profile_index']==i and r['status']=='passed'] for i in range(len(spec['profiles']))}
    if len(groups[0])!=spec['repeats']:raise ValueError('gpu_pilot_baseline_incomplete')
    for i in groups:
        seen=[r for r in rows if r['profile_index']==i]
        if len(groups[i])!=spec['repeats'] and not any(r['status'] in {'rejected','unsupported','oom'} for r in seen):
            raise ValueError('gpu_pilot_trial_incomplete')
    baseline=min(r['seconds'] for r in groups[0]);eligible=[0]
    for i,values in groups.items():
        if i and len(values)==spec['repeats'] and max(r['seconds'] for r in values)<=baseline/spec['min_speedup']:eligible.append(i)
    return min(eligible,key=lambda i:(statistics.median(r['seconds'] for r in groups[i]),i))


def verify_report(report,spec,unit,snapshot,gpu_uuid):
    if (report.get('schema')!=SCHEMA or report.get('status')!='passed' or report.get('unit_id')!=unit['id']
        or report.get('snapshot_id')!=snapshot or report.get('gpu_uuid')!=gpu_uuid
        or report.get('spec_digest')!=fingerprint(spec) or report.get('parameters_digest')!=fingerprint(unit['parameters'])
        or report.get('sample_ids')!=unit['pilot_samples']):raise ValueError('gpu_pilot_report_binding_mismatch')
    rows=report.get('trials',[])
    if not isinstance(rows,list) or len(rows)>len(spec['profiles'])*spec['repeats']:raise ValueError('gpu_pilot_bad_trials')
    identities=set()
    for row in rows:
        i=row['profile_index'];repeat=row['repeat']
        if type(i) is not int or not 0<=i<len(spec['profiles']) or type(repeat) is not int or not 0<=repeat<spec['repeats']:raise ValueError('gpu_pilot_bad_trial_identity')
        if (i,repeat) in identities:raise ValueError('gpu_pilot_duplicate_trial')
        identities.add((i,repeat))
        if row['status']=='passed':
            for key in ['seconds','bags_per_second','peak_allocated_bytes','peak_reserved_bytes','total_vram_bytes','loss_relative_error','gradient_relative_error']:
                value=row[key]
                if type(value) not in (int,float) or not math.isfinite(value) or value<0:raise ValueError('gpu_pilot_bad_measurement')
            if row['seconds']<=0 or row['total_vram_bytes']<=0 or row['measured_bags']!=spec['measured_steps']:raise ValueError('gpu_pilot_bad_measurement')
            if abs(row['bags_per_second']-row['measured_bags']/row['seconds'])>1e-5*max(1,row['bags_per_second']):raise ValueError('gpu_pilot_throughput_mismatch')
            if (row['loss_relative_error']>spec['max_loss_relative_error'] or row['gradient_relative_error']>spec['max_gradient_relative_error']
                or row.get('finite_gradients') is not True or row.get('weight_update') is not True):raise ValueError('gpu_pilot_numerics_failed')
            if not 0<row['peak_allocated_bytes']<=row['peak_reserved_bytes']:raise ValueError('gpu_pilot_bad_measurement')
            if row['peak_reserved_bytes']>row['total_vram_bytes']*(1-spec['min_vram_headroom']):raise ValueError('gpu_pilot_headroom_failed')
        elif row['status'] not in {'rejected','unsupported','oom'}:raise ValueError('gpu_pilot_incomplete')
    choice=select_profile(rows,spec)
    if report.get('selected_index')!=choice:raise ValueError('gpu_pilot_selection_mismatch')
    return spec['profiles'][choice]


def _numerics(factory,batch,profile,device,seed):
    import torch
    c=factory();c.model.train();torch.manual_seed(seed);torch.cuda.manual_seed_all(seed)
    x,y=batch[0].to(device).float(),batch[1].long().to(device)
    loss_fn=getattr(c,'loss_fn',None)
    with precision_context(profile,device):
        result=c.model(x,label=y) if loss_fn else c.model(x)
        loss=loss_fn(c.model,result,y,c.criterion) if loss_fn else c.criterion(result['logits'],y)
    if not torch.isfinite(loss):raise ValueError('nonfinite_loss')
    loss.backward()
    gradients=[p.grad.detach().float().reshape(-1) for p in c.model.parameters() if p.grad is not None]
    vector=torch.cat(gradients).cpu()
    if not torch.isfinite(vector).all() or vector.norm()==0:raise ValueError('nonfinite_or_zero_gradient')
    return float(loss.detach()),vector


def run_pilot(manifest,config,mil,vendor,device,output):
    import torch
    from torch.utils.data import DataLoader,Subset
    if not str(device).startswith('cuda'):raise ValueError('gpu_pilot_cuda_required')
    spec=manifest['gpu_pilot'];samples=manifest['pilot_samples'];files={f['id']:f for f in manifest['files']}
    def factory():return mil.build_components(config,vendor,device)
    c=factory();train,_=mil.trainval_loaders(c);del c
    lookup={str(path):i for i,path in enumerate(train.dataset.slide_path_list)}
    indices=[lookup[files[i]['path']] for i in samples]
    selected=Subset(train.dataset,indices)
    collate=train.collate_fn
    def loader(indices_to_use):
        return DataLoader(Subset(selected,indices_to_use),batch_size=1,num_workers=0,shuffle=False,
                          collate_fn=collate,generator=torch.Generator().manual_seed(config['General']['seed']))
    # The largest registered training bag also gates numerical equivalence.
    batch=next(iter(loader([len(samples)-1])))
    reference_loss,reference_gradient=_numerics(factory,batch,spec['profiles'][0],device,config['General']['seed'])
    del train
    report={'schema':SCHEMA,'status':'running','snapshot_id':manifest['snapshot_id'],'gpu_uuid':manifest['gpu_uuid'],
        'unit_id':manifest['unit_id'],'spec_digest':fingerprint(spec),'parameters_digest':fingerprint(manifest['parameters']),
        'sample_ids':samples,'trials':[],'effective_batch_size':1,'scientific_parameters_changed':False}
    path=Path(output)/'gpu-pilot.json'
    def save():
        temporary=path.with_suffix('.partial');temporary.write_text(json.dumps(report,allow_nan=False,indent=2)+'\n');temporary.replace(path)
    save()
    for i,profile in enumerate(spec['profiles']):
        for repeat in range(spec['repeats']):
            row={'profile_index':i,'repeat':repeat,'status':'rejected'}
            try:
                if profile['precision']=='bf16' and not torch.cuda.is_bf16_supported():
                    row.update(status='unsupported',error='bf16_unsupported');report['trials'].append(row);save();break
                loss,gradient=_numerics(factory,batch,profile,device,config['General']['seed'])
                loss_error=abs(loss-reference_loss)/max(abs(reference_loss),1e-6)
                grad_error=float((gradient-reference_gradient).norm()/reference_gradient.norm().clamp_min(1e-6))
                if loss_error>spec['max_loss_relative_error'] or grad_error>spec['max_gradient_relative_error']:raise ValueError('numerical_tolerance_exceeded')
                torch.cuda.empty_cache();c=factory()
                weights=next(p for p in c.model.parameters() if p.ndim>=2).detach().cpu().clone()
                warm=[j%len(samples) for j in range(spec['warmup_steps'])]
                with precision_context(profile,device):mil.train_epoch(c,execution_loader(loader(warm),profile,device),device,1)
                torch.cuda.synchronize(device);torch.cuda.reset_peak_memory_stats(device)
                measured=[j%len(samples) for j in range(spec['measured_steps'])]
                start=time.monotonic()
                with precision_context(profile,device):result=mil.train_epoch(c,execution_loader(loader(measured),profile,device),device,1)
                torch.cuda.synchronize(device);elapsed=time.monotonic()-start
                current=next(p for p in c.model.parameters() if p.ndim>=2)
                finite=all(p.grad is None or bool(torch.isfinite(p.grad).all()) for p in c.model.parameters())
                updated=not torch.equal(weights,current.detach().cpu())
                peak=torch.cuda.max_memory_allocated(device);reserved=torch.cuda.max_memory_reserved(device);total=torch.cuda.get_device_properties(device).total_memory
                if not finite or not updated or not math.isfinite(float(result[0])):raise ValueError('training_step_validation_failed')
                if reserved>total*(1-spec['min_vram_headroom']):raise ValueError('vram_headroom_exceeded')
                row.update(status='passed',seconds=elapsed,measured_bags=len(measured),bags_per_second=len(measured)/elapsed,
                    peak_allocated_bytes=peak,peak_reserved_bytes=reserved,total_vram_bytes=total,
                    loss_relative_error=loss_error,gradient_relative_error=grad_error,finite_gradients=finite,weight_update=updated)
                del c,weights,current
            except torch.cuda.OutOfMemoryError:
                row.update(status='oom',error='out_of_memory');torch.cuda.empty_cache()
            except (ValueError,RuntimeError,OSError) as error:row['error']=str(error)[:500]
            finally:
                c=None;weights=None;current=None;torch.cuda.empty_cache()
            report['trials'].append(row);save()
            if row['status']!='passed':break
    try:
        report['selected_index']=select_profile(report['trials'],spec);report['status']='passed'
        verify_report(report,spec,{'id':manifest['unit_id'],'parameters':manifest['parameters'],'pilot_samples':samples},manifest['snapshot_id'],manifest['gpu_uuid'])
    except ValueError as error:report.update(status='failed',error=str(error))
    save()
    if report['status']!='passed':raise ValueError('gpu_pilot_did_not_pass')
    return report
