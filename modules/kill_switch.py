"""Stop and pause flags shared by JARVIS processes under the same account."""
import os
import threading
import weakref
from pathlib import Path


class KillSwitch:
    def __init__(self, config, *, base_dir=None):
        raw = config.get("kill_switch_file") or "~/.jarvis/KILL"
        path = Path(os.path.expandvars(raw)).expanduser()
        if base_dir is not None and not path.is_absolute():
            path = Path(base_dir) / path
        self.kill_path = path.absolute()
        self.pause_path = self.kill_path.with_name("PAUSE")
        if self.pause_path == self.kill_path:
            self.pause_path = self.kill_path.with_name("PAUSE.pause")
        if "pause_switch_file" in config:
            pause = Path(os.path.expandvars(config["pause_switch_file"])).expanduser()
            if base_dir is not None and not pause.is_absolute():
                pause = Path(base_dir) / pause
            self.pause_path = pause.absolute()
            if self.pause_path.resolve() == self.kill_path.resolve():
                raise ValueError("Stop and pause need distinct files.")
        self._shortcut = config.get("kill_switch_hotkey", "ctrl+alt+k")
        self.hotkey = None
        self._unregister = None
        self._lock = threading.RLock()
        self._local_flags = set()

    def _active(self, path):
        with self._lock:
            if path in self._local_flags:
                return True
            try:
                path.lstat()
            except FileNotFoundError:
                return False
            except OSError:
                return True
            return True

    def _set(self, path):
        with self._lock:
            # Preserve a stop in this process if persistence fails.
            self._local_flags.add(path)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                with path.open("xb"):
                    pass
            except FileExistsError:
                pass
            self._local_flags.discard(path)

    def _clear(self, path):
        with self._lock:
            path.unlink(missing_ok=True)
            self._local_flags.discard(path)

    def trigger_kill(self):
        self._set(self.kill_path)

    def clear_kill(self):
        self._clear(self.kill_path)

    def should_stop(self):
        return self._active(self.kill_path)

    def trigger_pause(self):
        self._set(self.pause_path)

    def clear_pause(self):
        self._clear(self.pause_path)

    def should_pause(self):
        return self._active(self.pause_path)

    def start_hotkey(self, on_kill=None):
        with self._lock:
            if self._unregister is not None:
                return True
            if not self._shortcut or os.name != "nt":
                return False
            import keyboard
            switch_ref = weakref.ref(self)
            owner_callback = weakref.WeakMethod(on_kill) if getattr(on_kill, "__self__", None) else None
            standalone = None if owner_callback else on_kill

            def stop():
                switch = switch_ref()
                if switch is None:
                    return
                try:
                    switch.trigger_kill()
                finally:
                    callback = owner_callback() if owner_callback else standalone
                    if callback is not None:
                        callback()

            handle = keyboard.add_hotkey(self._shortcut, stop)
            self._unregister = weakref.finalize(self, keyboard.remove_hotkey, handle)
            self.hotkey = self._shortcut
            return True

    def close(self):
        with self._lock:
            if self._unregister is not None:
                self._unregister()
                self._unregister = None
                self.hotkey = None


def open_kill_switch(config=None, *, base_dir=None):
    cfg = config or {}
    return KillSwitch(cfg, base_dir=base_dir) if cfg.get("kill_switch_enabled", True) else None
