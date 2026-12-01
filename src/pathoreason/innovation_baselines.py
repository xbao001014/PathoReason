"""Discover declared validation receipts without rewriting research outputs."""
import json
import math
import statistics
from pathlib import Path

from .contracts import canonical_digest
from .innovation_loop_contracts import LoopMetric
from .persistence import Conflict
from .settings import ROOT
from .training_files import relative

PROFILE_PATH = ROOT/'config/innovation-baseline-metrics.json'


def metric_profiles(path=None):
    path=Path(path or PROFILE_PATH)
    if path.is_symlink():raise ValueError('innovation_baseline_metric_profiles_invalid')
    with path.open('rb') as stream:blob=stream.read(65537)
    if len(blob)>65536:raise ValueError('innovation_baseline_metric_profiles_invalid')
    raw=json.loads(blob)
    if (not isinstance(raw,dict) or set(raw)!= {'schema','metrics'} or raw['schema']!='pathoreason.baseline-metric-profiles/1'
            or not isinstance(raw['metrics'],list) or not 1<=len(raw['metrics'])<=16):
        raise ValueError('innovation_baseline_metric_profiles_invalid')
    profiles=[LoopMetric.model_validate(p) for p in raw['metrics']]
    for p in profiles:
        relative(p.file)
        if p.target is not None or p.improvement is not None or any('test' in k.lower() or 'holdout' in k.lower() for k in p.path):
            raise ValueError('innovation_baseline_validation_profile_required')
    if len({canonical_digest(p.model_dump()) for p in profiles})!=len(profiles):
        raise ValueError('innovation_baseline_metric_profiles_duplicate')
    return profiles


def group_key(unit):
    # Exact bindings are conservative: different inputs/splits, implementations
    # or arguments never become repeat runs just because model parameters match.
    return canonical_digest(dict(
        parameters={k:v for k,v in unit['parameters'].items() if k not in ('seed','fold','run')},
        entrypoint=unit['entrypoint'],args=unit.get('args',[]),
        split_input_id=unit.get('split_input_id'),input_ids=sorted(unit['input_ids'])))


def discover_metric(training,experiment,units,profiles,read_metrics):
    attempts=experiment['attempts']
    complete=[next((a for a in reversed(attempts) if a['unit_id']==u['id']
        and a['status']=='completed' and a['scope_digest']==experiment['scope_digest']),None) for u in units]
    if any(a is None for a in complete):return None
    candidates=[]
    for metric in profiles:
        if not all(metric.file in a.get('files',{}) for a in complete):continue
        values=[];receipts=[];missing=False
        # Check every bound file even if an earlier repeat lacks this schema;
        # fallback cannot hide a changed checksum in another repeat.
        for unit in units:
            try:score=read_metrics(training,experiment,[unit['id']],metric.model_dump(),attempts=attempts)
            except ValueError as exc:
                if str(exc)!='innovation_loop_metric_path_missing':raise
                missing=True;continue
            values.extend(score['values']);receipts.extend(score['receipts'])
        if not missing:
            candidates.append((metric,dict(values=values,receipts=receipts,mean=statistics.mean(values))))
    if not candidates:return None
    chosen,score=candidates[0]
    for metric,other in candidates[1:]:
        if (metric.name!=chosen.name or metric.direction!=chosen.direction or
                any(not math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-12)
                    for a,b in zip(score['values'],other['values'],strict=True))):
            raise Conflict('innovation_baseline_metric_evidence_ambiguous')
    return chosen,score
