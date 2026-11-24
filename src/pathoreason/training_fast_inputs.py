"""Verified, reusable read-only input copies on a faster local filesystem."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import time

from .training_files import atomic, canonical, file_digest, stat_identity

GIB = 1024**3
MIN_BYTES = 128 * 1024**2
MAX_BYTES = 64 * GIB
RESERVE_BYTES = 64 * GIB
CHUNK_BYTES = 4 * 1024**2
PREPARATION_SECONDS = 3600


def rotational(device):
    node = Path(f'/sys/dev/block/{os.major(device)}:{os.minor(device)}').resolve()
    for root in (node, *node.parents):
        try:
            value = (root / 'queue/rotational').read_text().strip()
            return {'0': False, '1': True}.get(value)
        except FileNotFoundError:
            pass
        except OSError:
            break
    return None


class FastInputs:
    def __init__(self, root=None):
        base = Path(root) if root else Path.home() / '.cache/PathoReason/training-fast-inputs'
        self.root = base / 'persistent-v1'
        self.objects = self.root / 'objects'
        self.catalog = self.root / 'catalog.json'
        self.lease = None

    def _lock(self, name):
        return os.fdopen(os.open(self.root / name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'r+b')

    def _open(self, device):
        for directory in (self.root.parent, self.root, self.objects):
            canonical(directory).mkdir(mode=0o700, parents=True, exist_ok=True)
            info = directory.stat()
            if info.st_dev != device or info.st_uid != os.getuid() or info.st_mode & 0o077:
                return False
        unshare = shutil.which('unshare')
        if not unshare:
            return False
        probe = subprocess.run([unshare, '--user', '--map-root-user', '--mount',
                                '--propagation', 'private', '/usr/bin/true'],
                               capture_output=True, timeout=5)
        return probe.returncode == 0

    def _device(self):
        for parent in (self.root, *self.root.parents):
            if parent.exists():
                return canonical(parent).stat().st_dev
        raise OSError('training_fast_filesystem_unknown')

    def _read_catalog(self, check):
        entries = {}
        try:
            with canonical(self.catalog).open() as stream:
                recorded = json.load(stream)
        except (FileNotFoundError, ValueError):
            recorded = {}
        for key, entry in recorded.items() if isinstance(recorded, dict) else ():
            if not re.fullmatch('[a-f0-9]{64}', key) or not isinstance(entry, dict):
                continue
            try:
                path = self.objects / key
                info = path.lstat()
                if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
                        and not info.st_mode & 0o222 and entry['identity'] == stat_identity(info)
                        and isinstance(entry.get('last_use'), (int, float))):
                    # A rapid same-size rewrite can alias Linux timestamp ticks.
                    # Only settled cache identities can skip a fresh content hash.
                    if time.time_ns() - info.st_ctime_ns >= 2_000_000_000 or file_digest(path, check) == key:
                        entries[key] = entry
            except (FileNotFoundError, KeyError, TypeError):
                continue
        return entries

    def _make_room(self, entries, required, missing_bytes):
        def room():
            accounted = sum(entry['identity'][2] for entry in entries.values())
            return min(MAX_BYTES - accounted, shutil.disk_usage(self.root).free - RESERVE_BYTES)

        if self.lease is None:
            with self._lock('leases.lock') as leases:
                try:
                    fcntl.flock(leases, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return room()
                # Remove interrupted writes and evict least recently used objects
                # only when no worker can still be resolving or reading them.
                for path in self.objects.iterdir():
                    if path.name not in entries:
                        path.unlink()
                oldest = sorted(set(entries) - required, key=lambda key: entries[key]['last_use'])
                for key in oldest:
                    if room() >= missing_bytes:
                        break
                    (self.objects / key).unlink()
                    del entries[key]
        return room()

    def prepare(self, verified, digests, check):
        start = time.monotonic()
        result = {'status': 'unavailable', 'candidate_files': 0, 'staged_files': 0,
                  'staged_bytes': 0, 'copied_bytes': 0, 'seconds': 0.0}

        def finish(status, bindings=None):
            bindings = bindings or {}
            result.update(status=status, staged_files=len(bindings),
                          staged_bytes=sum(verified[path][2] for path in bindings),
                          seconds=round(time.monotonic() - start, 3))
            return bindings, result

        try:
            device = self._device()
            if rotational(device) is not False:
                return finish('fast_filesystem_unavailable')
            slow = {identity[0] for identity in verified.values()
                    if identity[0] != device and rotational(identity[0]) is True}
            candidates = [(path, identity) for path, identity in verified.items() if identity[0] in slow]
            result['candidate_files'] = len(candidates)
            if sum(identity[2] for _, identity in candidates) < MIN_BYTES:
                return finish('inputs_on_fast_storage_or_small')
            if not self._open(device):
                return finish('fast_cache_unavailable')

            deadline = time.monotonic() + check()
            with self._lock('catalog.lock') as lock:
                while True:
                    check()
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        time.sleep(0.25)

                entries = self._read_catalog(check)
                try:
                    return self._prepare_locked(candidates, digests, entries, result, deadline, check, finish)
                finally:
                    atomic(self.catalog, entries)
        except (InterruptedError, TimeoutError):
            raise
        except (OSError, subprocess.SubprocessError):
            return finish('fast_storage_io_unavailable')

    def _prepare_locked(self, candidates, digests, entries, result, deadline, check, finish):
        required = {}
        for path, identity in sorted(candidates, key=lambda pair: pair[1][:2]):
            digest = digests[path]
            if not re.fullmatch('[a-f0-9]{64}', digest):
                raise ValueError('training_fast_input_digest_invalid')
            required.setdefault(digest, (path, identity))
        missing = {key: value for key, value in required.items() if key not in entries}
        needed = sum(identity[2] for _, identity in missing.values())
        if (sum(identity[2] for _, identity in required.values()) > MAX_BYTES
                or self._make_room(entries, set(required), needed) < needed):
            return finish('storage_capacity')

        for key, (path, identity) in missing.items():
            check()
            target = self.objects / key
            if not self._copy(path, identity, key, target, deadline, check):
                raise TimeoutError('training_input_preparation_deadline')
            entries[key] = {'identity': stat_identity(target.stat()), 'last_use': time.time()}
            result['copied_bytes'] += identity[2]

        bindings = {}
        for path, identity in candidates:
            key = digests[path]
            target = self.objects / key
            if entries[key]['identity'][2] != identity[2] or stat_identity(Path(path).stat()) != identity:
                raise ValueError('training_input_changed')
            entries[key]['last_use'] = time.time()
            bindings[path] = str(target)

        if self.lease is None:
            self.lease = self._lock('leases.lock')
            fcntl.flock(self.lease, fcntl.LOCK_SH)
        return finish('staged', bindings)

    def _copy(self, path, identity, expected, out, deadline, check):
        temp = out.with_suffix('.partial')
        digest = hashlib.sha256()
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, 'rb') as source, temp.open('xb') as target:
                if stat_identity(os.fstat(fd)) != identity:
                    raise ValueError('training_input_changed')
                while block := source.read(CHUNK_BYTES):
                    if time.monotonic() >= deadline:
                        return False
                    check()
                    if shutil.disk_usage(out.parent).free < RESERVE_BYTES + len(block):
                        raise OSError('training_fast_cache_reserve')
                    digest.update(block)
                    target.write(block)
                if stat_identity(os.fstat(fd)) != identity or digest.hexdigest() != expected:
                    raise ValueError('training_input_changed_during_fast_copy')
                target.flush()
                os.fsync(target.fileno())
            temp.chmod(0o400)
            temp.replace(out)
            return True
        finally:
            temp.unlink(missing_ok=True)

    def close(self):
        if self.lease is not None:
            self.lease.close()
            self.lease = None
