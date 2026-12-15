try:
    import pyautogui
except Exception:
    from PIL import Image as _FallbackPILImage

    class _HeadlessPoint:
        def __init__(self, x: int = 0, y: int = 0):
            self.x = x
            self.y = y
        def __iter__(self):
            yield self.x
            yield self.y
        def __getitem__(self, idx):
            return (self.x, self.y)[idx]

    class _HeadlessPyAutoGUI:
        FAILSAFE = False
        PAUSE = 0.01
        _pos = [500, 500]
        _size = (1920, 1080)

        def size(self):
            return self._size

        def position(self):
            return _HeadlessPoint(self._pos[0], self._pos[1])

        def moveTo(self, x=None, y=None, duration=0.0, **_kw):
            if x is not None:
                self._pos[0] = int(x)
            if y is not None:
                self._pos[1] = int(y)

        def click(self, x=None, y=None, clicks=1, interval=0.0, button="left", **_kw):
            self.moveTo(x, y)

        def doubleClick(self, x=None, y=None, interval=0.0, button="left", **_kw):
            self.moveTo(x, y)

        def rightClick(self, x=None, y=None, **_kw):
            self.moveTo(x, y)

        def mouseDown(self, x=None, y=None, button="left", **_kw):
            self.moveTo(x, y)

        def mouseUp(self, x=None, y=None, button="left", **_kw):
            self.moveTo(x, y)

        def dragTo(self, x=None, y=None, duration=0.0, button="left", **_kw):
            self.moveTo(x, y)

        def scroll(self, clicks, x=None, y=None, **_kw):
            pass

        def hscroll(self, clicks, x=None, y=None, **_kw):
            pass

        def write(self, message, interval=0.0, **_kw):
            pass

        def typewrite(self, message, interval=0.0, **_kw):
            pass

        def press(self, keys, presses=1, interval=0.0, **_kw):
            pass

        def keyDown(self, key, **_kw):
            pass

        def keyUp(self, key, **_kw):
            pass

        def hotkey(self, *args, **_kw):
            pass

        def screenshot(self, region=None, **_kw):
            w, h = (region[2], region[3]) if region else self._size
            return _FallbackPILImage.new("RGB", (max(1, int(w)), max(1, int(h))), color=(240, 240, 240))

    pyautogui = _HeadlessPyAutoGUI()
import random
import time
import math
import ctypes
from typing import Optional

# Enable Windows DPI Awareness for precise coordinate targeting
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-Monitor DPI Aware
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


# Disable PyAutoGUI fail-safe to prevent automation crashes when targeting screen corners
pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0.01


def _safe_coord(value, hi):
    """Coerce a coordinate to a finite float: junk/NaN -> 0, +/-inf -> the
    nearest bound. Keeps int(round(...)) in move_to from ever raising."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return 0.0
    if math.isnan(f):
        return 0.0
    if math.isinf(f):
        return float(hi) if f > 0 else 0.0
    return f


# B84: pyautogui's platform backends silently swallow any character
# that is missing from their keyboard map (the X11 _keyDown returns
# early) — Arabic/CJK/emoji text was "typed" with total success and
# never landed. HumanMouse therefore routes runs of unmappable
# characters through the clipboard (paste) instead, and raises when
# no paste path works rather than dropping text silently.
_PASTE_ROOT = None
_PASTE_ROOT_THREAD = None


def _keyboard_mapping():
    """The active pyautogui backend's char->key map, or None when it
    cannot be introspected (headless fallback / test stub) — in that
    case every character keeps the legacy write() behaviour."""
    mapping = getattr(pyautogui, "keyboardMapping", None)
    if isinstance(mapping, dict) and mapping:
        return mapping
    import sys as _sys
    for _name in ("pyautogui._pyautogui_x11", "pyautogui._pyautogui_win",
                  "pyautogui._pyautogui_osx"):
        _mod = _sys.modules.get(_name)
        if _mod is not None:
            _m = getattr(_mod, "keyboardMapping", None)
            if isinstance(_m, dict) and _m:
                return _m
    return None


class HumanMouse:
    """Natural, smooth, and robust mouse and keyboard automation engine."""

    def __init__(self, speed_factor: float = 1.0):
        self.screen_width, self.screen_height = pyautogui.size()
        self.speed_factor = max(0.2, float(speed_factor))

    def update_screen_size(self):
        """Update cached screen resolution in case of display changes."""
        self.screen_width, self.screen_height = pyautogui.size()
        return self.screen_width, self.screen_height

    def move_to(self, x: int, y: int, duration: Optional[float] = None):
        """Move mouse to (x, y) along a natural, continuous trajectory without stutter."""
        self.update_screen_size()
        current_x, current_y = pyautogui.position()
        target_x = max(0, min(self.screen_width - 1, int(round(_safe_coord(x, self.screen_width - 1)))))
        target_y = max(0, min(self.screen_height - 1, int(round(_safe_coord(y, self.screen_height - 1)))))

        dx = target_x - current_x
        dy = target_y - current_y
        distance = math.hypot(dx, dy)

        if distance < 3:
            pyautogui.moveTo(target_x, target_y)
            return

        # Calculate natural duration based on Fitts' Law approximation
        if duration is None:
            base_time = random.uniform(0.12, 0.25) / self.speed_factor
            distance_time = (distance / 2200.0) / self.speed_factor
            duration = min(1.2, base_time + distance_time)

        # B77: duration arrives from plan params — coerce junk to a
        # sane default and clamp, so a huge value cannot park the
        # executor in hours of sleep (the kill switch is only read
        # between steps, never inside this loop).
        try:
            duration = float(duration)
        except (TypeError, ValueError):
            duration = 0.25
        if not math.isfinite(duration):
            duration = 0.25
        duration = min(5.0, max(0.05, duration * random.uniform(0.95, 1.05)))

        # Quadratic Bézier control point for subtle natural curvature
        arc_strength = min(45.0, distance * 0.15) * random.uniform(-1.0, 1.0)
        length = max(1.0, distance)
        perp_x = -dy / length
        perp_y = dx / length
        ctrl_x = (current_x + target_x) / 2.0 + arc_strength * perp_x
        ctrl_y = (current_y + target_y) / 2.0 + arc_strength * perp_y

        # Number of interpolation steps based on duration (~60Hz)
        steps = max(12, min(50, int(duration * 60)))
        step_sleep = duration / float(steps)

        start_time = time.perf_counter()
        for i in range(1, steps + 1):
            t = i / float(steps)
            # Minimum-Jerk polynomial ease: s(t) = 10t^3 - 15t^4 + 6t^5
            s = 10.0 * (t ** 3) - 15.0 * (t ** 4) + 6.0 * (t ** 5)

            # Quadratic Bézier evaluation with eased parameter s
            one_minus_s = 1.0 - s
            px = (one_minus_s ** 2) * current_x + 2.0 * one_minus_s * s * ctrl_x + (s ** 2) * target_x
            py = (one_minus_s ** 2) * current_y + 2.0 * one_minus_s * s * ctrl_y + (s ** 2) * target_y

            pyautogui.moveTo(int(round(px)), int(round(py)))

            # Maintain accurate frame pacing
            elapsed = time.perf_counter() - start_time
            expected = i * step_sleep
            sleep_time = expected - elapsed
            if sleep_time > 0.001:
                time.sleep(sleep_time)

        # Ensure exact destination coordinate
        pyautogui.moveTo(target_x, target_y)

    def click(self, x: Optional[int] = None, y: Optional[int] = None, button: str = 'left', clicks: int = 1):
        """Click at (x, y) with natural human timing."""
        if x is not None and y is not None:
            self.move_to(x, y)

        time.sleep(random.uniform(0.02, 0.06))

        # B77: clicks arrives from plan params — coerce and clamp so
        # junk types cannot raise and a huge count cannot loop
        # forever inside one executor step.
        try:
            clicks = int(clicks)
        except (TypeError, ValueError, OverflowError):
            clicks = 1
        clicks = max(1, min(10, clicks))
        for i in range(clicks):
            pyautogui.mouseDown(button=button)
            time.sleep(random.uniform(0.04, 0.09))
            pyautogui.mouseUp(button=button)

            if i < clicks - 1:
                time.sleep(random.uniform(0.06, 0.12))

    def double_click(self, x: Optional[int] = None, y: Optional[int] = None, button: str = 'left'):
        """Double-click at coordinates."""
        self.click(x=x, y=y, button=button, clicks=2)

    def right_click(self, x: Optional[int] = None, y: Optional[int] = None):
        """Right-click at coordinates."""
        self.click(x=x, y=y, button='right', clicks=1)

    def drag_to(self, start_x: int, start_y: int, end_x: Optional[int] = None, end_y: Optional[int] = None, duration: Optional[float] = None, button: str = 'left'):
        """Drag from (start_x, start_y) to (end_x, end_y). Supports both 2-arg and 4-arg callers."""
        # Handle case where caller passed (end_x, end_y) as first 2 args
        if end_x is None or end_y is None:
            curr_x, curr_y = pyautogui.position()
            target_x, target_y = int(_safe_coord(start_x, 1000000000)), int(_safe_coord(start_y, 1000000000))
            from_x, from_y = curr_x, curr_y
        else:
            from_x, from_y = int(_safe_coord(start_x, 1000000000)), int(_safe_coord(start_y, 1000000000))
            target_x, target_y = int(_safe_coord(end_x, 1000000000)), int(_safe_coord(end_y, 1000000000))

        self.move_to(from_x, from_y)
        time.sleep(0.05)
        pyautogui.mouseDown(button=button)
        time.sleep(0.05)
        self.move_to(target_x, target_y, duration=duration or 0.4)
        time.sleep(0.05)
        pyautogui.mouseUp(button=button)

    def scroll(self, clicks: int, direction: str = 'down'):
        """Scroll with natural steps and correct Windows direction (positive=up, negative=down)."""
        try:
            count = abs(int(clicks))
        except (TypeError, ValueError, OverflowError):
            return
        if count == 0:
            return
        count = min(count, 100)  # B77: one call never scrolls unboundedly
        # In Windows PyAutoGUI: positive = up, negative = down
        scroll_dir = -1 if direction.lower() in {'down', 'd'} else 1
        per_click = scroll_dir

        for _ in range(count):
            pyautogui.scroll(per_click)
            time.sleep(random.uniform(0.02, 0.05))

    def type_like_human(self, text: str, wpm: int = 220):
        """Accurate typing with human speed variations without intentional typo corruption."""
        if not text:
            return
        text = str(text)  # B77: non-string payloads type their str()

        try:
            wpm = float(wpm)
        except (TypeError, ValueError):
            wpm = 220
        if not math.isfinite(wpm):
            wpm = 220
        chars_per_minute = max(60, wpm * 5)
        base_delay = 60.0 / float(chars_per_minute)

        pending_paste = ""
        for char in text:
            if not self._char_typeable(char):
                pending_paste += char
                continue
            if pending_paste:
                self._paste_text(pending_paste)
                pending_paste = ""
            pyautogui.write(char)
            # Subtle variation in inter-key interval
            delay = base_delay * random.uniform(0.8, 1.25)
            if char in {' ', '\n', '.', ',', '!', '?'}:
                delay += random.uniform(0.03, 0.08)
            time.sleep(delay)
        if pending_paste:
            self._paste_text(pending_paste)

    def _char_typeable(self, char: str) -> bool:
        """True iff pyautogui's backend has a key for `char` (B84)."""
        mapping = _keyboard_mapping()
        if mapping is None:
            return True
        return mapping.get(char) is not None

    def _paste_text(self, text: str) -> None:
        """Paste `text` at the current focus via the clipboard (B84).

        Tries pyperclip first (native on Windows), then a hidden Tk
        root that owns the clipboard selection. The previous clipboard
        content is restored afterwards (best effort). Raises
        RuntimeError when no mechanism works — the caller must not
        pretend the text was typed."""
        try:
            import pyperclip
            old = None
            try:
                old = pyperclip.paste()
            except Exception:
                pass
            pyperclip.copy(text)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.3)  # let the target read the selection first
            if old is not None:
                try:
                    pyperclip.copy(old)
                except Exception:
                    pass
            return
        except Exception:
            pass
        global _PASTE_ROOT, _PASTE_ROOT_THREAD
        import threading
        if (_PASTE_ROOT is not None
                and _PASTE_ROOT_THREAD != threading.get_ident()):
            raise RuntimeError(
                "clipboard paste owner lives on another thread")
        try:
            import tkinter
            if _PASTE_ROOT is None:
                _PASTE_ROOT = tkinter.Tk()
                _PASTE_ROOT.withdraw()
                _PASTE_ROOT_THREAD = threading.get_ident()
            root = _PASTE_ROOT
            old = None
            try:
                old = root.clipboard_get()
            except Exception:
                pass
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update()
            pyautogui.hotkey("ctrl", "v")
            # Pump events so the target's SelectionRequest is served
            # before the clipboard is restored.
            end = time.time() + 0.4
            while time.time() < end:
                root.update()
                time.sleep(0.02)
            if old is not None:
                try:
                    root.clipboard_clear()
                    root.clipboard_append(old)
                    root.update()
                except Exception:
                    pass
            return
        except Exception as exc:
            raise RuntimeError(
                "cannot type %d character(s) that have no keyboard "
                "mapping, and no clipboard paste path is available"
                % len(text)) from exc


# Global instance
human_mouse = HumanMouse()