"""Trusted dispatch policy and bounded task-reported fit measurements."""
import json
import math
import os
import stat

from .training_files import digest

DEPTHS = (0, 1, 2, 4)
SCHEMA = 'training-performance-preflight/1'


def fit_policy(doc, request, unit, files, dependencies, gpu, remaining, cache):
    if unit['phase'] != 'fit':
        return None
    if not gpu or 'torch' not in request['environment']['binding'].get('distributions', {}):
        return {'mode': 'disabled', 'reason': 'requires_cuda_pytorch'}
    if 'mil_performance.py' not in request['source_files']:
        return {'mode': 'disabled', 'reason': 'snapshot_has_no_performance_hook'}
    key = digest({
        'snapshot': doc['plan']['snapshot_id'],
        'environment': request['environment']['id'],
        'gpu': gpu['uuid'],
        'memory_gib': doc['plan']['memory_gib'],
        'entrypoint': unit['entrypoint'], 'args': unit['args'],
        'parameters': {k:v for k,v in unit['parameters'].items() if k != 'seed'},
        'inputs': [(f['id'], f['path'], f['sha256']) for f in files],
        'dependencies': [(f['unit_id'], f['name'], f['sha256']) for f in dependencies],
    })
    if key in cache:
        return {'mode': 'reuse', 'key': key, 'selected_depth': cache[key]}
    seconds = round(min(30, remaining()*0.05), 3)
    if seconds < 5:
        return {'mode': 'disabled', 'reason': 'short_remaining_budget'}
    return {'mode': 'probe', 'key': key, 'seconds': seconds}


def read_fit_receipt(output, policy, cache):
    if not policy:
        return None
    if policy['mode'] == 'disabled':
        return {'schema': SCHEMA, 'status': policy['reason'], 'selected_depth': 0}
    missing = {'schema': SCHEMA, 'status': 'task_did_not_report', 'key': policy['key']}
    path = output/'performance-preflight.json'
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 16_384:
                return missing
            raw = json.loads(stream.read(16_385))
        if not isinstance(raw, dict) or raw.get('schema') != SCHEMA or raw.get('key') != policy['key']:
            return missing
        status, depth, rows, seconds = (raw[k] for k in ('status','selected_depth','trials','seconds'))
        if type(depth) is not int or depth not in DEPTHS or type(seconds) not in (int,float) or not math.isfinite(seconds) or seconds < 0:
            return missing
        if not isinstance(rows,list) or len(rows)>8 or status not in ('measured','time_limit','probe_fallback','unsupported_loader','reused'):
            return missing
        clean = []
        for row in rows:
            step,elapsed,bags,peak = (row[k] for k in ('depth','seconds','bags','peak_allocated_bytes'))
            if (type(step) is not int or step not in DEPTHS or type(elapsed) not in (int,float)
                    or not math.isfinite(elapsed) or not 0<elapsed<=120
                    or type(bags) is not int or not 1<=bags<=40 or type(peak) is not int or peak<0):
                return missing
            clean.append({'depth':step,'seconds':elapsed,'bags':bags,'peak_allocated_bytes':peak})
        if policy['mode'] == 'reuse' and status == 'reused' and depth != policy['selected_depth']:
            return missing
        if policy['mode'] == 'probe' and status in ('measured','time_limit') and sum(row['depth']==0 for row in clean)>=2:
            if depth == 0 or sum(row['depth']==depth for row in clean)>=2:
                cache[policy['key']] = depth
        return {'schema':SCHEMA,'key':policy['key'],'status':status,'selected_depth':depth,
                'seconds':seconds,'trials':clean,'observation':'task_reported'}
    except (OSError, ValueError, KeyError, TypeError):
        return missing
