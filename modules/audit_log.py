"""Rotating JSONL metadata. Keep free text and action arguments out of logs."""

from __future__ import annotations

import json
import os
import stat
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Mapping, Optional

from modules.safety_gate import audit_action


# ---- Null audit log -------------------------------------------------------

class NullAuditLog:
    """No-op audit log. Use when logging is disabled or path is unset."""

    enabled = False

    def record(self, **_kwargs: Any) -> None:  # noqa: D401 - stub
        return None

    def record_gate(self, *_args: Any, **_kwargs: Any) -> None:
        return None

    def close(self) -> None:
        return None

    def path(self) -> Optional[str]:
        return None


def _replace_with_retry(src: str, dst: Optional[str]) -> None:
    """Rename/remove, tolerating transient Windows sharing violations.

    Antivirus and search indexers briefly lock files on Windows; a single
    PermissionError must not lose the rotation (and with it, records).
    ``dst=None`` removes ``src``.
    """
    deadline = time.monotonic() + 10
    while True:
        try:
            if dst is None:
                os.remove(src)
            else:
                os.replace(src, dst)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


# ---- File-backed audit log ------------------------------------------------

_DEFAULT_MAX_BYTES = 50 * 1024 * 1024  # 50 MB
_DEFAULT_BACKUPS = 5


class FileAuditLog:
    """Append-only JSONL audit log with size-based rotation.

    A stable sidecar file coordinates rotation and appends between processes.
    Every writer closes the data file before another writer can rotate it.
    """

    def __init__(
        self,
        path: str,
        *,
        max_bytes: int = _DEFAULT_MAX_BYTES,
        backups: int = _DEFAULT_BACKUPS,
    ) -> None:
        if not path:
            raise ValueError("FileAuditLog requires a non-empty path")
        self._path = os.path.abspath(path)
        self._max_bytes = max(int(max_bytes), 1024)
        self._backups = max(int(backups), 0)
        self._lock = threading.Lock()
        if os.path.isdir(self._path):
            raise IsADirectoryError(self._path)
        os.makedirs(os.path.dirname(self._path) or ".", exist_ok=True)
        self.enabled = True

    # -- internal helpers ----------------------------------------------------

    @contextmanager
    def _writer(self):
        # Lock a stable name. Locking the data file itself would allow the
        # next writer to keep appending to a renamed backup after rotation.
        with self._lock, open(self._path + ".lock", "a+b") as lock:
            if os.name == "nt":
                import msvcrt
                # LK_LOCK gives up after ~10s and raises, which would drop
                # audit records under cross-process contention or slow
                # antivirus scanning. Poll with LK_NBLCK for up to a minute.
                deadline = time.monotonic() + 60
                while True:
                    lock.seek(0)
                    try:
                        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise
                        time.sleep(0.05)
                try:
                    yield
                finally:
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)

    def _finish_interrupted_line(self, size: int) -> int:
        """Preserve a torn record separately before appending another JSON line."""
        if size == 0:
            return 0
        with open(self._path, "r+b") as stream:
            stream.seek(size - 1)
            if stream.read(1) == b"\n":
                return size  # intact; no fsync needed on the hot path
            start = size
            while start:
                length = min(8192, start)
                start -= length
                stream.seek(start)
                index = stream.read(length).rfind(b"\n")
                if index >= 0:
                    start += index + 1
                    break
            stream.seek(start)
            fragment = stream.read()
            try:
                json.loads(fragment)
            except (ValueError, RecursionError):
                # Preserve the exact bytes even if a UTF-8 character was split.
                # Never truncate the original unless the recovery copy is durable.
                name = self._path + ".partial"
                try:
                    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                except FileExistsError:
                    import tempfile
                    fd, _ = tempfile.mkstemp(dir=os.path.dirname(name), prefix=os.path.basename(name) + ".")
                with os.fdopen(fd, "wb") as recovered:
                    recovered.write(fragment)
                    recovered.flush()
                    os.fsync(recovered.fileno())
                stream.truncate(start)
            else:
                stream.write(b"\n")
            stream.flush()
            os.fsync(stream.fileno())
            return os.fstat(stream.fileno()).st_size

    def _maybe_rotate(self) -> None:
        try:
            current = os.stat(self._path)
        except FileNotFoundError:
            return
        if not stat.S_ISREG(current.st_mode):
            raise OSError("Audit path must be a regular file")
        if self._finish_interrupted_line(current.st_size) < self._max_bytes:
            return
        if not self._backups:
            _replace_with_retry(self._path, None)
            return
        for index in range(self._backups - 1, 0, -1):
            src = f"{self._path}.{index}"
            if os.path.exists(src):
                _replace_with_retry(src, f"{self._path}.{index + 1}")
        _replace_with_retry(self._path, f"{self._path}.1")

    def _write_line(self, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        try:
            line = json.dumps(payload, ensure_ascii=False, default=str)
            with self._writer():
                self._maybe_rotate()
                # Binary append: text mode would translate \n to \r\n on
                # Windows, inflating sizes and confusing torn-line recovery.
                with open(self._path, "ab") as out:
                    out.write(line.encode("utf-8", errors="replace") + b"\n")
                    out.flush()
                    os.fsync(out.fileno())
        except Exception:
            # Failure must be visible to callers without taking down the host.
            return None
        return payload

    # -- public API ----------------------------------------------------------

    def record(
        self,
        *,
        action: str,
        risk: str = "low",
        target: str = "",
        params: Optional[Mapping[str, Any]] = None,
        result: Optional[Mapping[str, Any]] = None,
        job_id: Optional[int] = None,
        source: str = "executor",
    ) -> Optional[Dict[str, Any]]:
        """Record one executed action. Returns the payload that was written."""
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "epoch": time.time(),
            "kind": "action",
            "source": source if source in ("jarvis", "executor") else "other",
            "job_id": job_id if type(job_id) is int else None,
            "risk": risk if risk in ("low", "medium", "high") else "high",
            "action": audit_action(action),
            "success": result.get("success") if isinstance(result, dict)
                       and type(result.get("success")) is bool else None,
        }
        return self._write_line(payload)

    def record_gate(
        self,
        *,
        action: str,
        target: str,
        risk: str,
        needs_approval: bool,
        approved: Optional[bool] = None,
        job_id: Optional[int] = None,
        verb_required: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Record a gate decision (classification + approval outcome)."""
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "epoch": time.time(),
            "kind": "gate",
            "job_id": job_id if type(job_id) is int else None,
            "action": audit_action(action),
            "risk": risk if risk in ("low", "medium", "high") else "high",
            "needs_approval": bool(needs_approval),
            "approved": approved if type(approved) is bool else None,
        }
        return self._write_line(payload)

    def close(self) -> None:
        """Wait for any outstanding write. No handles persist between calls."""
        with self._lock:
            pass

    def path(self) -> Optional[str]:
        return self._path


# ---- factory --------------------------------------------------------------

def open_audit_log(config: Optional[Mapping[str, Any]] = None) -> object:
    """Return the audit log configured by `config['autonomy']` (or a null log).

    Recognised keys (all optional):
      - audit_log_enabled: bool (default True)
      - audit_log_path:    str  (~/.jarvis/audit.jsonl by default)
      - audit_log_max_bytes: int
      - audit_log_backups: int
    """
    cfg = dict(config or {})
    if not cfg.get("audit_log_enabled", True):
        return NullAuditLog()
    raw = str(cfg.get("audit_log_path") or "").strip()
    if not raw:
        home = os.path.expanduser("~")
        raw = os.path.join(home, ".jarvis", "audit.jsonl")
    raw = os.path.expandvars(os.path.expanduser(raw))
    try:
        return FileAuditLog(
            raw,
            max_bytes=int(cfg.get("audit_log_max_bytes") or _DEFAULT_MAX_BYTES),
            backups=int(cfg["audit_log_backups"] if cfg.get("audit_log_backups") not in (None, "") else _DEFAULT_BACKUPS),
        )
    except Exception:
        # If anything fails (bad path, FS locked), fall back to a null log so
        # the agent stays usable. The fallback path itself logs nothing —
        # silently best-effort.
        return NullAuditLog()


__all__ = [
    "NullAuditLog",
    "FileAuditLog",
    "open_audit_log",
]
