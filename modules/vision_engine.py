import time
from PIL import ImageGrab, Image
import math
import unicodedata
from collections import deque
from datetime import datetime
from typing import Dict, Any, Optional, List, Tuple

from .api_client import create_api_client



# Words that strongly suggest a clickable button regardless of context.
_BUTTON_WORDS = frozenset({
    "ok", "cancel", "submit", "apply", "save", "delete", "close", "remove",
    "yes", "no", "next", "back", "done", "continue", "send", "open", "add",
    "search", "go", "start", "stop", "retry", "refresh", "login", "log in",
    "sign in", "sign up", "register", "confirm", "accept", "reject",
    "allow", "deny", "discard", "reset", "clear", "update", "edit",
})


class VisionEngine:
    """Enhanced vision engine with element classification, region queries,
    confidence filtering, screenshot caching and visual diff (Phase 2)."""

    def __init__(self, config: Dict):
        self.config = config
        self.api_client = create_api_client(config)

        self.screen_w, self.screen_h = 0, 0
        self._screenshot_cache: deque = deque(maxlen=10)
        self._default_min_confidence = 60

    def capture_screenshot(self, cache: bool = True) -> Image.Image:
        """Capture current screen.

        When ``cache=True`` (default) the image is appended to the rolling
        screenshot cache for later diff comparisons.
        """
        img = None
        try:
            import pyautogui
            img = pyautogui.screenshot()
        except Exception:
            try:
                img = ImageGrab.grab()
            except Exception:
                pass
        
        if img is None:
            try:
                import mss
                with mss.mss() as sct:
                    monitor = sct.monitors[1]
                    raw = sct.grab(monitor)
                    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
            except Exception:
                raise RuntimeError("No screen capture backend is available")
                
        self.screen_w, self.screen_h = img.size
        if cache:
            self._screenshot_cache.append((datetime.now(), img))
        return img

    def clear_cache(self) -> None:
        """Drop all cached screenshots (e.g. between unrelated sessions)."""
        self._screenshot_cache.clear()

    # ---- Phase 2A.3: region-based OCR + Phase 2A.1: confidence filter ----

    def extract_all_text(
        self,
        image: Optional[Image.Image] = None,
        min_confidence: Optional[int] = None,
        region: Optional[Tuple[int, int, int, int]] = None,
    ) -> Dict:
        """Extract all text from screen (or a specific region) with coordinates.

        Args:
            image: PIL image to scan; captures the screen if ``None``.
            min_confidence: drop OCR hits below this percent. Defaults to
                ``self._default_min_confidence`` (60).
            region: optional ``(x, y, width, height)`` crop of the screen.

        Returns:
            dict with ``elements`` (list of {text,x,y,width,height,confidence,type}),
            ``full_text``, and ``screen_size``.
        """
        threshold = self._default_min_confidence if min_confidence is None else float(min_confidence)
        if not 0 <= threshold <= 100:
            raise ValueError("confidence must be between 0 and 100")
        if image is None:
            image = self.capture_screenshot(cache=False)
        screen_size = image.size
        empty = {"elements": [], "full_text": "", "screen_size": screen_size}
        offset_x = offset_y = 0
        if region is not None:
            x, y, width, height = region
            offset_x, offset_y = max(0, x), max(0, y)
            right = min(image.width, x + width)
            bottom = min(image.height, y + height)
            if right <= offset_x or bottom <= offset_y:
                return empty
            image = image.crop((offset_x, offset_y, right, bottom))

        elements = []
        try:
            for index, row in enumerate(self.api_client.words(image)):
                try:
                    text = row["text"]
                    confidence = float(row["conf"])
                    x = int(row["left"])
                    y = int(row["top"])
                    width = int(row["width"])
                    height = int(row["height"])
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
                if not isinstance(text, str) or not text.strip() or not threshold <= confidence <= 100:
                    continue
                if not (0 <= x < x + width <= image.width and 0 <= y < y + height <= image.height):
                    continue
                elements.append({
                    "text": text,
                    "x": x + offset_x,
                    "y": y + offset_y,
                    "width": width,
                    "height": height,
                    "confidence": confidence,
                    "type": self.classify_element(text, width, height),
                    "ocr_row": index,
                    "ocr_line": tuple(row.get(key) for key in ("page_num", "block_num", "par_num", "line_num")),
                })
        except Exception as exc:
            return {**empty, "error": str(exc)}
        return {
            "elements": elements,
            "full_text": " ".join(element["text"] for element in elements),
            "screen_size": screen_size,
        }

    # ---- Phase 2A.2: element classification ----

    def classify_element(self, text: str, width: int, height: int) -> str:
        """Heuristic element-type classification.

        Returns one of ``"button"``, ``"input"``, ``"link"``, ``"icon"`` or
        ``"text"``. Cheap and explainable; replaces a more fragile ML call.
        """
        t = (text or "").strip().lower()
        if not t:
            return "icon"

        # Common action verbs are almost always buttons.
        if t in _BUTTON_WORDS:
            return "button"

        # Single short token with no spaces is usually an icon.
        if " " not in t and len(t) <= 3:
            return "icon"

        # URL / path / email-like → link.
        if any(c in t for c in "/:") and len(t) > 5:
            return "link"
        if "@" in t and "." in t.split("@")[-1]:
            return "link"

        # ALL-CAPS short token (e.g. "LOGIN", "OK") → button.
        if text.isupper() and len(t) <= 8 and " " not in t:
            return "button"

        # Wide-and-short rectangles tend to be inputs or buttons.
        if width > 0 and height > 0 and width > height * 4 and len(t) > 25:
            return "input"

        return "text"

    def find_element_by_text(
        self,
        target_text: str,
        *,
        min_confidence: Optional[int] = None,
        region: Optional[Tuple[int, int, int, int]] = None,
        element_type: Optional[str] = None,
    ) -> Optional[Dict]:
        """Find a single UI element by text (case-insensitive substring match).

        Args:
            target_text: substring to look for (case-insensitive).
            min_confidence: OCR confidence threshold; default 60.
            region: optional ``(x, y, w, h)`` crop to limit search.
            element_type: optional filter like ``"button"`` or ``"link"``.

        Returns:
            dict with keys ``found``, ``text``, ``x``, ``y``, ``confidence``,
            ``type``; or ``None`` if nothing matched.
        """
        matches = self.find_all_elements(target_text, min_confidence=min_confidence,
                                         region=region, element_type=element_type)
        return {"found": True, **matches[0]} if matches else None

    def find_all_elements(
        self,
        target_text: str,
        *,
        min_confidence: Optional[int] = None,
        region: Optional[Tuple[int, int, int, int]] = None,
        element_type: Optional[str] = None,
    ) -> List[Dict]:
        """Like ``find_element_by_text`` but returns every match."""
        if not isinstance(target_text, str) or not target_text.strip():
            return []
        result = self.extract_all_text(
            min_confidence=min_confidence, region=region
        )
        def normalized(text):
            return unicodedata.normalize("NFC", " ".join(text.split()).casefold())

        target_lower = normalized(target_text)
        length = len(target_lower.split())
        elements = result["elements"]
        matches = []
        for index, el in enumerate(elements):
            if target_lower not in normalized(el["text"]):
                if length == 1:
                    continue
                words = elements[index:index + length]
                if len(words) != length or not all(self._neighbors(a, b) for a, b in zip(words, words[1:])):
                    continue
                label = " ".join(word["text"] for word in words)
                if target_lower not in normalized(label):
                    continue
                left = min(w["x"] for w in words)
                top = min(w["y"] for w in words)
                width = max(w["x"] + w["width"] for w in words) - left
                height = max(w["y"] + w["height"] for w in words) - top
                el = dict(text=label, x=left, y=top, width=width, height=height,
                          confidence=min(w["confidence"] for w in words),
                          type=self.classify_element(label, width, height))
            if element_type and el.get("type") != element_type:
                continue
            x_center = el["x"] + el["width"] // 2
            y_center = el["y"] + el["height"] // 2
            matches.append({
                "text": el["text"],
                "x": x_center,
                "y": y_center,
                "confidence": el["confidence"],
                "type": el["type"],
            })
        return matches

    @staticmethod
    def _neighbors(a, b):
        """Keep phrase matches on one line and never span a discarded OCR row."""
        if a.get("ocr_line") != b.get("ocr_line"):
            return False
        if "ocr_row" in a and b.get("ocr_row") != a["ocr_row"] + 1:
            return False
        overlap = min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"])
        gap = max(a["x"] - b["x"] - b["width"], b["x"] - a["x"] - a["width"])
        return (2 * overlap >= min(a["height"], b["height"])
                and gap <= 2 * max(a["height"], b["height"]))

    def wait_for_text(
        self,
        target_text: str,
        *,
        timeout: float = 10.0,
        poll_interval: float = 0.5,
        min_confidence: Optional[int] = None,
        region: Optional[Tuple[int, int, int, int]] = None,
        element_type: Optional[str] = None,
    ) -> Optional[Dict]:
        """Poll until ``target_text`` appears or ``timeout`` elapses."""
        if not math.isfinite(timeout) or not math.isfinite(poll_interval) or poll_interval <= 0:
            raise ValueError("invalid wait duration or polling interval")
        deadline = time.monotonic() + float(timeout)
        if not isinstance(target_text, str) or not target_text.strip():
            return None
        while True:
            hit = self.find_element_by_text(
                target_text,
                min_confidence=min_confidence,
                region=region,
                element_type=element_type,
            )
            if hit:
                return hit
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            time.sleep(min(remaining, poll_interval))

    # ---- Phase 2B.2: visual diff ----

    @staticmethod
    def compute_pixel_diff(img1: Image.Image, img2: Image.Image) -> float:
        """Mean absolute difference across RGB channels, normalized to 0–1."""
        from PIL import ImageChops, ImageStat
        if img1.size != img2.size:
            return 1.0
        if not all(img1.size):
            return 0.0
        diff = ImageChops.difference(img1.convert("RGB"), img2.convert("RGB"))
        return sum(ImageStat.Stat(diff).mean) / (255 * 3)

    def has_screen_changed(
        self,
        *,
        baseline: Optional[Image.Image] = None,
        threshold: float = 0.02,
    ) -> bool:
        """Compare current screen against a baseline.

        If ``baseline`` is omitted, the most recent cached screenshot is used;
        if the cache is empty, the current capture becomes the new baseline
        and ``False`` is returned. The current screenshot is always appended
        to the cache so callers can poll repeatedly.
        """
        if baseline is None and self._screenshot_cache:
            baseline = self._screenshot_cache[-1][1]
        current = self.capture_screenshot()
        return baseline is not None and self.compute_pixel_diff(baseline, current) > threshold

    def wait_for_change(
        self,
        *,
        baseline: Optional[Image.Image] = None,
        timeout: float = 5.0,
        poll_interval: float = 0.3,
        threshold: float = 0.02,
    ) -> bool:
        """Return ``True`` once the screen has visibly changed, or ``False``
        if the timeout elapses without a diff above ``threshold``."""
        if baseline is None and self._screenshot_cache:
            baseline = self._screenshot_cache[-1][1]
        if baseline is None:
            baseline = self.capture_screenshot()

        if not math.isfinite(timeout) or not math.isfinite(poll_interval) or poll_interval <= 0:
            raise ValueError("invalid wait duration or polling interval")
        deadline = time.monotonic() + float(timeout)
        while True:
            if self.has_screen_changed(baseline=baseline, threshold=threshold):
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            time.sleep(min(remaining, poll_interval))

    def describe_screen(self):
        image = self.capture_screenshot()
        return {"success": True, "description": self.api_client.read_text(image)}
