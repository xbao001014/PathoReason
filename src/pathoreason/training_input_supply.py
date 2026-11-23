"""Best-effort host page-cache warming for already verified training inputs."""
import fcntl
import os
import time
from pathlib import Path

from .training_files import stat_identity

_GIB = 1024**3
_MIN_BYTES = 128 * 1024**2
_MAX_BYTES = 64 * _GIB
_READ_BYTES = 8 * 1024**2
_MAX_SECONDS = 300
_BUDGET_FRACTION = 0.08


def available_cache_bytes():
    try:
        total = next(
            int(line.split()[1]) * 1024
            for line in Path('/proc/meminfo').read_text().splitlines()
            if line.startswith('MemAvailable:')
        )
    except (OSError, StopIteration, ValueError, IndexError):
        return 0
    return max(0, min(_MAX_BYTES, total - max(8 * _GIB, total // 5)))


class InputPageCache:
    """A controller remembers files it has already read during this run."""

    def __init__(self):
        self.warmed = {}
        self.lock_path = Path(f'/run/user/{os.getuid()}/pathoreason-input-warmup.lock')

    def prepare(self, verified, check):
        total = sum(identity[2] for identity in verified.values())
        pending = [(path, identity) for path, identity in verified.items()
                   if identity != self.warmed.get(path)]
        receipt = {
            'schema': 'training-input-supply/1',
            'verified_files': len(verified),
            'verified_bytes': total,
            'previously_read_files': len(verified) - len(pending),
            'preload_files': 0,
            'preload_bytes': 0,
            'preload_seconds': 0.0,
        }
        if not pending:
            return dict(receipt, status='already_read' if verified else 'no_inputs')
        pending_bytes = sum(identity[2] for _, identity in pending)
        if pending_bytes < _MIN_BYTES:
            return dict(receipt, status='small_input')

        try:
            fd = os.open(self.lock_path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        except OSError:
            return dict(receipt, status='lock_unavailable')
        with os.fdopen(fd, 'wb') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return dict(receipt, status='concurrent_preload')
            except OSError:
                return dict(receipt, status='lock_unavailable')
            capacity = available_cache_bytes() - (total - pending_bytes)
            if capacity < _MIN_BYTES:
                return dict(receipt, status='cache_capacity')

            started = time.monotonic()
            allowance = min(_MAX_SECONDS, check() * _BUDGET_FRACTION)
            if allowance < 1:
                return dict(receipt, status='short_budget')
            deadline = started + allowance
            status = self._read(pending, check, deadline, capacity, receipt)
            return dict(receipt, status=status, preload_seconds=round(time.monotonic() - started, 3))

    def _read(self, pending, check, deadline, capacity, receipt):
        # Nearby inode allocations often reduce seeks on rotational storage.
        pending.sort(key=lambda entry: entry[1][:2])
        buffer = bytearray(_READ_BYTES)
        next_check = 0.0
        for path, identity in pending:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, 'rb', buffering=0) as stream:
                    if stat_identity(os.fstat(fd)) != identity:
                        raise ValueError('training_input_changed')
                    unread = identity[2]
                    while unread:
                        remaining = capacity - receipt['preload_bytes']
                        if remaining <= 0:
                            return 'capacity_limit'
                        now = time.monotonic()
                        if now >= deadline:
                            return 'time_limit'
                        if now >= next_check:
                            check()
                            next_check = now + 0.25
                        size = stream.readinto(memoryview(buffer)[:min(remaining, unread)])
                        if not size:
                            raise ValueError('training_file_changed_during_read')
                        receipt['preload_bytes'] += size
                        unread -= size
                    if stat_identity(os.fstat(fd)) != identity:
                        raise ValueError('training_input_changed_during_read')
            except (InterruptedError, TimeoutError):
                raise
            except OSError:
                return 'read_unavailable'
            self.warmed[path] = identity
            receipt['preload_files'] += 1
        return 'preloaded'
