"""Paired memory peers using an encrypted outbox on a shared directory."""
import hashlib
import logging
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from cryptography.exceptions import InvalidTag
from .security import LIMIT, seal, unseal

TYPES = frozenset({"MEMORY_SYNC_DELTA", "MEMORY_SYNC_REQ", "MEMORY_SYNC_RESP",
                   "MEMORY_QUERY_REQ", "MEMORY_QUERY_RESP"})
LOG = logging.getLogger(__name__)
_COPY_GRACE = 5.0


def _replace_with_retry(src, dst, attempts=100):
    """Rename, tolerating transient Windows sharing violations (antivirus).

    Bounded by attempt count, not a monotonic deadline, so a stalled or
    mocked clock can never spin forever, and the inbox poll thread is not
    blocked for tens of seconds behind one locked file.
    """
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


def _unlink_with_retry(path, attempts=20):
    for attempt in range(attempts):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


def _revision(info):
    # st_ino/st_dev/st_ctime are unreliable on Windows (zero or differing
    # between stat and fstat), which made unchanged files look changed
    # and vice versa. Size + mtime is the portable change signal; the
    # delivered-check additionally compares a content digest.
    return info.st_size, info.st_mtime_ns


def _read_envelope(path):
    """Read a message file, tolerating transient Windows sharing locks.

    A newly appeared .jmsg is routinely locked briefly by antivirus or
    the sync provider. Retry the open for ~2s instead of giving up until
    the next poll; re-read if the file changed while reading.
    Returns (data, revision) or (None, revision) if still changing.
    """
    revision = None
    for attempt in range(40):
        try:
            with path.open("rb") as f:
                revision = _revision(os.fstat(f.fileno()))
                data = f.read(LIMIT + 29)
            if _revision(path.stat()) == revision:
                return data, revision
            # Changed under us (copy still arriving); read the new bytes.
            revision = _revision(path.stat())
        except PermissionError:
            if attempt == 39:
                raise
        time.sleep(0.05)
    return None, revision


@dataclass(frozen=True)
class Peer:
    peer_id: str


class MeshNode:
    def __init__(self, node_id, directory, peers):
        ids = [node_id, *peers]
        if any(not isinstance(x, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", x) for x in ids):
            raise ValueError("invalid device ID")
        if len({x.casefold() for x in ids}) != len(ids):
            raise ValueError("device IDs must be distinct")
        if any(not isinstance(key, bytes) or len(key) != 32 for key in peers.values()):
            raise ValueError("pairing keys must be 32 bytes")
        if len(set(peers.values())) != len(peers):
            raise ValueError("each pair needs a distinct key")
        self.node_id = node_id
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self._keys = dict(peers)
        self._handlers = {}
        self._lock = threading.Lock()
        self._inbox_lock = threading.Lock()
        self._incomplete = {}
        self._delivered = {}  # path -> revision handled but not yet unlinked
        self._stop = threading.Event()
        self._worker = None

    def get_peers(self):
        return [Peer(peer_id) for peer_id in self._keys]

    def on_message(self, kind, handler):
        if kind not in TYPES:
            raise ValueError("unknown memory message")
        with self._lock:
            self._handlers[kind] = handler

    def off_message(self, kind, handler):
        with self._lock:
            if self._handlers.get(kind) == handler:
                del self._handlers[kind]

    def send(self, peer_id, message):
        if peer_id not in self._keys or message.get("type") not in TYPES or self._stop.is_set():
            return False
        route = f"{peer_id}.{self.node_id}.{uuid4().hex}.jmsg"
        data = seal(self._keys[peer_id], message, route)
        with tempfile.NamedTemporaryFile(dir=self.directory, suffix=".part", delete=False) as out:
            temp = Path(out.name)
            try:
                out.write(data)
                out.flush()
                os.fsync(out.fileno())
            except BaseException:
                out.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            _replace_with_retry(temp, self.directory / route)
        finally:
            temp.unlink(missing_ok=True)
        return True

    def broadcast(self, message):
        return sum(self.send(peer, message) for peer in self._keys)

    def poll(self):
        if not self._inbox_lock.acquire(blocking=False):
            return
        try:
            self._poll_inbox()
        finally:
            self._inbox_lock.release()

    def _poll_inbox(self):
        paths = list(self.directory.glob(f"{self.node_id}.*.jmsg"))
        for missing in self._incomplete.keys() - set(paths):
            del self._incomplete[missing]
        for missing in self._delivered.keys() - set(paths):
            del self._delivered[missing]
        for path in paths:
            parts = path.name.split(".")
            if len(parts) != 4 or parts[1] not in self._keys or not re.fullmatch("[a-f0-9]{32}", parts[2]):
                continue
            sender = parts[1]
            revision = None
            try:
                if path.is_symlink() or not path.is_file():
                    continue
                data, revision = _read_envelope(path)
                if data is None:
                    continue
                digest = hashlib.sha256(data).digest()
                try:
                    message = unseal(self._keys[sender], data, path.name)
                except (InvalidTag, ValueError):
                    # A provider may expose the destination name before the
                    # copy finishes, and a first read on Windows can return
                    # truncated bytes for a file that is already complete
                    # on disk. Never deliver unfinished data, but re-read
                    # on every poll: skipping reads during the grace period
                    # left complete messages stuck for the full grace (and
                    # past short peer timeouts). Only reject once the same
                    # bytes have stayed invalid for the whole grace period.
                    pending = self._incomplete.get(path)
                    if pending and pending[0] == (revision, digest):
                        if time.monotonic() < pending[1]:
                            continue
                        raise
                    self._incomplete[path] = ((revision, digest),
                                              time.monotonic() + _COPY_GRACE)
                    continue
                self._incomplete.pop(path, None)
                if not isinstance(message, dict) or message.get("type") not in TYPES:
                    raise ValueError("unexpected memory message")
                with self._lock:
                    handler = self._handlers.get(message["type"])
                if handler is None:
                    continue
                if self._delivered.get(path) == (revision, digest):
                    # Already handled; only the unlink is outstanding (a
                    # transient Windows lock). Do not deliver twice.
                    _unlink_with_retry(path)
                    self._delivered.pop(path, None)
                    continue
                handler(sender, message)
                if _revision(path.stat()) == revision:
                    try:
                        _unlink_with_retry(path)
                    except OSError:
                        self._delivered[path] = (revision, digest)
                        raise
            except FileNotFoundError:
                continue
            except (InvalidTag, ValueError, TypeError, KeyError, RecursionError):
                try:
                    if _revision(path.stat()) == revision:
                        _replace_with_retry(path, path.with_suffix(".rejected"), attempts=20)
                        self._incomplete.pop(path, None)
                        LOG.warning("Rejected invalid memory envelope from %s", sender)
                except FileNotFoundError:
                    continue
                except OSError:
                    LOG.warning("Unable to set aside a message from %s. Retrying.", sender)
            except OSError:
                LOG.warning("Temporary inbox error for %s. Retrying.", sender)

    def start(self):
        with self._lock:
            if self._worker and self._worker.is_alive():
                return
            if self._stop.is_set():
                raise RuntimeError("node is closed")
            self._worker = threading.Thread(target=self._run, daemon=True)
            self._worker.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.poll()
            except Exception:
                LOG.exception("Memory inbox read failed; retrying")
            self._stop.wait(0.2)

    def close(self):
        self._stop.set()
        if self._worker and self._worker != threading.current_thread():
            self._worker.join()
