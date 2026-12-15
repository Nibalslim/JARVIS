"""A caller-driven timer queue for named local recipes."""
import math
import threading
import time


class TimerQueue:
    def __init__(self):
        self._items = {}
        self._lock = threading.RLock()

    def register(self, trigger_id, name, slots, deadline, period, one_shot):
        deadline, period = float(deadline), float(period)
        if not isinstance(trigger_id, str) or not trigger_id.strip():
            raise ValueError("invalid_trigger")
        if not math.isfinite(deadline) or not math.isfinite(period) or period < 0:
            raise ValueError("invalid_time")
        if not one_shot and period <= 0:
            raise ValueError("invalid_period")
        with self._lock:
            self._items[trigger_id] = (name, slots, deadline, 0 if one_shot else period)

    def due_items(self):
        now = time.time()
        with self._lock:
            return [(key, item) for key, item in self._items.items() if item[2] <= now]

    def complete(self, key, item):
        """A replacement registered during execution owns its new deadline."""
        with self._lock:
            if self._items.get(key) is not item:
                return
            name, slots, _, period = item
            if period:
                self._items[key] = (name, slots, time.time() + period, period)
            else:
                del self._items[key]

    def take_due(self):
        with self._lock:
            due = self.due_items()
            for key, item in due:
                self.complete(key, item)
            return [(key, item[0], item[1]) for key, item in due]
