"""Muse Phase 4 integration for local notes, recall, and scheduled summaries."""
import sqlite3
from pathlib import Path
from threading import RLock
from uuid import uuid4

from .autonomy_loop import TimerQueue
from .memory_consolidator import Episode, MemoryConsolidator, normalize_text
from .planner import prepare
from ..classifier import classify
from ..phase3 import Dispatcher
from .reflector import summarize


class Phase4Sidecar:
    def __init__(self, agent):
        self.agent = agent
        config = agent.config.get("phase4")
        self.config = dict(config) if isinstance(config, dict) else {}
        if not isinstance(self.config.get("autonomy"), dict):
            self.config["autonomy"] = {}
        self.timers = TimerQueue()
        self.store = None
        self._lock = RLock()

    def status(self):
        enabled = self.config.get("enabled") is True
        return {"enabled": enabled, "ready": enabled, "recipes": ["remember", "recall", "classify", "memory_summary", "draft_email", "draft_event"]}

    def _blocked(self):
        if not self.status()["enabled"]:
            return "phase4_disabled"
        if self.agent.is_killed() or self.agent.is_paused():
            return "stopped_or_paused"
        return None

    def _memory(self):
        if self.store is None:
            db = self.config.get("memory_db")
            if db is None or db == "":
                db = "jarvis_phase4.db"
            if not isinstance(db, (str, Path)) or not str(db).strip():
                raise ValueError("invalid memory database path")
            if db != ":memory:":
                db = Path(self.agent.config_path).resolve().parent / Path(db).expanduser()
                db.parent.mkdir(parents=True, exist_ok=True)
            self.store = MemoryConsolidator(db)
        return self.store

    def run_recipe(self, name, slots):
        blocked = self._blocked()
        if blocked:
            return {"ok": False, "error": blocked, "plan_id": ""}
        try:
            values = prepare(name, slots)
        except ValueError as exc:
            return {"ok": False, "error": str(exc), "plan_id": ""}
        with self._lock:
            # A pause can arrive while a recipe waits for an earlier write.
            blocked = self._blocked()
            if blocked:
                return {"ok": False, "error": blocked, "plan_id": ""}
            try:
                result = self._execute(name, values)
            except (OSError, RuntimeError, sqlite3.Error, ValueError) as exc:
                return {"ok": False, "error": str(exc), "plan_id": ""}
            if not result["ok"]:
                return {**result, "plan_id": ""}
            return {**result, "plan_id": uuid4().hex}

    def _execute(self, name, values):
        if name in ("draft_email", "draft_event"):
            return Dispatcher().handle_intent(name, values)
        if name == "classify":
            result = classify(values["text"])
        elif name == "remember":
            note = Episode(intent="note", verb="remember", params=values)
            store = self._memory()
            # A different process may own SQLite's write lock for seconds.
            # Check the flags after acquiring that lock, before inserting.
            with store.batch():
                blocked = self._blocked()
                if blocked:
                    return {"ok": False, "error": blocked}
                result = store.record_episode(note)
        elif name == "recall":
            query = normalize_text(values["text"])
            result = []
            for episode in reversed(self._memory().list_episodes(intent="note")):
                text = episode.params.get("text")
                if isinstance(text, str) and query in normalize_text(text):
                    result.append(text)
                    if len(result) == 20:
                        break
        else:
            result = summarize(self._memory())
        return {"ok": True, "result": result}

    def register_trigger(self, *, trigger_id, recipe_name, next_fire_at, slots=None,
                         period_seconds=0, one_shot=True, description=""):
        if self._blocked() or self.config.get("autonomy", {}).get("enabled") is not True:
            return {"ok": False, "error": "scheduler_disabled_or_stopped"}
        try:
            checked = prepare(recipe_name, {} if slots is None else slots)
            with self._lock:
                self.timers.register(trigger_id, recipe_name, checked, next_fire_at, period_seconds, one_shot)
        except (ValueError, TypeError, OverflowError) as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "trigger_id": trigger_id}

    def tick(self):
        enabled = self.status()["enabled"]
        results = {}
        with self._lock:
            if not self._blocked() and self.config["autonomy"].get("enabled") is True:
                for key, item in self.timers.due_items():
                    name, slots, _, _ = item
                    result = self.run_recipe(name, slots)
                    if result.get("error") in ("stopped_or_paused", "phase4_disabled"):
                        break
                    self.timers.complete(key, item)
                    results[key] = result
        return {"enabled": enabled, "killed": self.agent.is_killed(), "fired": len(results), "results": results}

    def close(self):
        with self._lock:
            if self.store is not None:
                self.store.close()
                self.store = None
