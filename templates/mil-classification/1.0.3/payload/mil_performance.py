"""Short, isolated loader comparison for compatible PyTorch MIL entrypoints."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
from pathlib import Path
import random
import statistics
import time


DEPTHS = (0, 1, 2, 4)
MIN_BAGS = 16
MAX_BAGS = 40
MIN_GAIN = 0.05


class PrefetchLoader:
    """Read one iterator in one thread. Return batches in its original order."""

    def __init__(self, loader, depth):
        self.loader = loader
        self.depth = depth

    def __len__(self):
        return len(self.loader)

    def __iter__(self):
        iterator = iter(self.loader)
        end = object()
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix='mil-input') as pool:
            pending = deque(pool.submit(next, iterator, end) for _ in range(self.depth))
            try:
                while pending:
                    batch = pending.popleft().result()
                    if batch is end:
                        break
                    pending.append(pool.submit(next, iterator, end))
                    yield batch
            finally:
                for future in pending:
                    future.cancel()


class ProbeDeadline(Exception):
    pass


class TimedLoader:
    def __init__(self, loader, deadline):
        self.loader = loader
        self.deadline = deadline

    def __len__(self):
        return len(self.loader)

    def __iter__(self):
        for batch in self.loader:
            if time.monotonic() >= self.deadline:
                raise ProbeDeadline
            yield batch


def selected_depth(rows):
    baseline = [row['seconds'] for row in rows if row['depth'] == 0]
    if len(baseline) < 2:
        return 0
    reference = min(baseline)
    speeds = {0: reference}
    for depth in DEPTHS[1:]:
        timings = [row['seconds'] for row in rows if row['depth'] == depth]
        if len(timings) >= 2 and max(timings) < reference*(1-MIN_GAIN):
            speeds[depth] = statistics.median(timings)
    return min(speeds, key=lambda d: (speeds[d], d))


def _choose_indices(dataset, count):
    return [i*len(dataset)//count for i in range(count)]


def profile_loader(loader, run_probe, device, *, thread_safe=False):
    """Probe throwaway model steps and wrap the original FIFO train loader.

    run_probe must construct independent model/optimizer state for each call.
    A caller opts in only when dataset reads do not depend on global RNG or
    mutate trainer state. Validation and sealed loaders are never passed here.
    """
    path = os.environ.get('PATHOREASON_INPUT_MANIFEST')
    output = os.environ.get('PATHOREASON_OUTPUT_DIR')
    if not path or not output or not thread_safe or not str(device).startswith('cuda'):
        return loader
    manifest = json.loads(Path(path).read_text())
    policy = manifest.get('performance_preflight')
    if (manifest.get('phase') != 'fit' or not isinstance(policy, dict)
            or policy.get('mode') not in ('probe', 'reuse')):
        return loader

    from torch.utils.data import DataLoader, RandomSampler, SequentialSampler, Subset, WeightedRandomSampler
    import numpy as np
    import torch

    key = policy['key']
    depth = 0
    rows = []
    started = time.monotonic()
    status = 'unsupported_loader'
    sampler = getattr(loader, 'sampler', None)
    ordered_sampler = type(sampler) is SequentialSampler or (
        type(sampler) in (RandomSampler, WeightedRandomSampler) and sampler.generator is not None)
    if (isinstance(loader, DataLoader) and ordered_sampler and loader.batch_size == 1
            and loader.num_workers == 0 and not loader.pin_memory and len(loader.dataset) >= MIN_BAGS):
        if policy['mode'] == 'reuse':
            choice = policy['selected_depth']
            depth = choice if type(choice) is int and choice in DEPTHS else 0
            status = 'reused'
        elif policy['mode'] == 'probe':
            seconds = min(30., policy['seconds'])
            count = min(MAX_BAGS, len(loader.dataset))
            sample = Subset(loader.dataset, _choose_indices(loader.dataset, count))
            deadline = started+seconds
            status = 'measured'
            py_state, np_state = random.getstate(), np.random.get_state()
            try:
                with torch.random.fork_rng(devices=[torch.device(device)]):
                    for candidate in (*DEPTHS, *reversed(DEPTHS)):
                        if time.monotonic() >= deadline:
                            status = 'time_limit'
                            break
                        probe = DataLoader(sample, batch_size=1, num_workers=0, shuffle=False,
                                           collate_fn=loader.collate_fn,
                                           generator=torch.Generator().manual_seed(0))
                        if candidate:
                            probe = PrefetchLoader(probe, candidate)
                        try:
                            elapsed, peak = run_probe(TimedLoader(probe, deadline))
                            if math.isfinite(elapsed) and elapsed > 0:
                                rows.append({'depth':candidate,'seconds':round(elapsed,6),'bags':count,
                                             'peak_allocated_bytes':peak})
                        except ProbeDeadline:
                            status = 'time_limit'
                            break
                        except (RuntimeError, OSError) as error:
                            status = 'probe_fallback'
                            print('PERFORMANCE_PREFLIGHT', type(error).__name__, flush=True)
                            if isinstance(error, torch.cuda.OutOfMemoryError):
                                torch.cuda.empty_cache()
                            break
            finally:
                random.setstate(py_state)
                np.random.set_state(np_state)
            if status != 'probe_fallback':
                depth = selected_depth(rows)

    receipt = {'schema':'training-performance-preflight/1','key':key,'status':status,
               'selected_depth':depth,'trials':rows,'seconds':round(time.monotonic()-started,3)}
    dest = Path(output)/'performance-preflight.json'
    with dest.open('x') as stream:
        json.dump(receipt,stream)
    print('PERFORMANCE_PREFLIGHT '+json.dumps(receipt),flush=True)
    return PrefetchLoader(loader,depth) if depth else loader
