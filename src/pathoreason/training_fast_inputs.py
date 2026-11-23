"""Verified per-run input copies on a faster local filesystem."""
import fcntl
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import time

from .training_files import canonical, stat_identity

GIB = 1024**3
MIN_BYTES = 128 * 1024**2
MAX_BYTES = 64 * GIB
RESERVE_BYTES = 64 * GIB
CHUNK_BYTES = 4 * 1024**2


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
        self.root = Path(root) if root else Path.home() / '.cache/PathoReason/training-fast-inputs'
        self.work = None
        self.lock = None
        self.copies = {}

    def _open(self, device):
        if self.work:
            return True
        unshare = shutil.which('unshare')
        if not unshare:
            return False
        canonical(self.root).mkdir(mode=0o700, parents=True, exist_ok=True)
        st = self.root.stat()
        if st.st_dev != device or st.st_uid != os.getuid() or st.st_mode & 0o077:
            return False
        lock = os.fdopen(os.open(self.root / 'lock', os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'wb')
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            probe = subprocess.run([unshare, '--user', '--map-root-user', '--mount',
                                    '--propagation', 'private', '/usr/bin/true'],
                                   capture_output=True, timeout=5)
            if probe.returncode:
                return False
            # The lock lives for the controller's lifetime. This directory can
            # only be left behind by a controller that no longer holds it.
            work = self.root / 'active'
            if work.exists():
                shutil.rmtree(work)
            work.mkdir(mode=0o700)
            self.work, self.lock = work, lock
            return True
        finally:
            if self.lock is None:
                lock.close()

    def _device(self):
        for parent in (self.root, *self.root.parents):
            if parent.exists():
                return canonical(parent).stat().st_dev
        raise OSError('training_fast_filesystem_unknown')

    def prepare(self, verified, digests, check):
        start = time.monotonic()
        result = {'status': 'unavailable', 'staged_files': 0, 'staged_bytes': 0,
                  'copied_bytes': 0, 'seconds': 0.0}
        bindings = {}

        def finish(status):
            result.update(status=status, staged_files=len(bindings),
                          seconds=round(time.monotonic() - start, 3))
            return bindings, result

        try:
            device = self._device()
            if rotational(device) is not False:
                return finish('fast_filesystem_unavailable')
            devices = {identity[0] for identity in verified.values()}
            slow_devices = {source for source in devices if source != device and rotational(source) is True}
            candidates = [(path, identity) for path, identity in verified.items() if identity[0] in slow_devices]
            if sum(i[2] for _, i in candidates) < MIN_BYTES:
                return finish('inputs_on_fast_storage_or_small')
            if not self._open(device):
                return finish('fast_cache_unavailable')
            deadline = time.monotonic() + min(600, check() * 0.08)
            next_check = 0.0

            def check_copy():
                nonlocal next_check
                now = time.monotonic()
                if now >= next_check:
                    check()
                    next_check = now + 0.25
            remaining_bytes = MAX_BYTES - sum(entry[0][2] for entry in self.copies.values())
            room = max(0, min(remaining_bytes, shutil.disk_usage(self.root).free - RESERVE_BYTES))
            pending = []
            for path, ident in candidates:
                prior = self.copies.get(path)
                if prior and prior[0] == ident and prior[1] == digests[path]:
                    target = prior[2]
                    if stat_identity(target.stat()) != prior[3]:
                        raise ValueError('training_fast_copy_changed')
                    bindings[path] = str(target)
                    result['staged_bytes'] += ident[2]
                else:
                    pending.append((path, ident))
            for path, ident in sorted(pending, key=lambda pair: pair[1][:2]):
                if ident[2] > room:
                    continue
                if time.monotonic() >= deadline:
                    return finish('staging_time_limit')
                out = self.work / hashlib.sha256(os.fsencode(path)).hexdigest()
                if not self._copy(path, ident, digests[path], out, deadline, check_copy):
                    return finish('staging_time_limit')
                self.copies[path] = (ident, digests[path], out, stat_identity(out.stat()))
                bindings[path] = str(out)
                result['staged_bytes'] += ident[2]
                result['copied_bytes'] += ident[2]
                room -= ident[2]
        except (InterruptedError, TimeoutError):
            raise
        except (OSError, subprocess.SubprocessError):
            return finish('fast_storage_io_unavailable')
        return finish('staged' if len(bindings) == len(candidates) else 'storage_capacity')

    def _copy(self, path, ident, expected, out, deadline, check_copy):
        tmp = out.with_suffix('.partial')
        digest = hashlib.sha256()
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, 'rb') as source, tmp.open('xb') as target:
                if stat_identity(os.fstat(fd)) != ident:
                    raise ValueError('training_input_changed')
                while block := source.read(CHUNK_BYTES):
                    now = time.monotonic()
                    if now >= deadline:
                        return False
                    check_copy()
                    if shutil.disk_usage(self.root).free < RESERVE_BYTES + len(block):
                        raise OSError('training_fast_cache_reserve')
                    digest.update(block)
                    target.write(block)
                if stat_identity(os.fstat(fd)) != ident or digest.hexdigest() != expected:
                    raise ValueError('training_input_changed_during_fast_copy')
            tmp.chmod(0o400)
            tmp.replace(out)
            return True
        finally:
            tmp.unlink(missing_ok=True)

    def close(self):
        if self.lock:
            try:
                shutil.rmtree(self.work)
            finally:
                self.lock.close()
