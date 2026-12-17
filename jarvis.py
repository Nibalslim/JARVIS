#!/usr/bin/env python3
"""
JARVIS AI AGENT - CLOUD OCR VERSION
• Fast Cloud OCR (Google/Mistral)
• Auto-cleanup
• Question/Command detection
• Memory system
"""

import json
import time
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
import requests
import os
import tempfile
import sqlite3
import uuid
import base64
import io
import sys
import ctypes
import subprocess
import threading
import shutil
import tarfile
import zipfile
import html
import hashlib
import hmac
from datetime import datetime, timedelta
import re
from typing import Dict, Any, List, Optional, Tuple
from urllib.parse import urlparse, unquote, parse_qs
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from PIL import ImageGrab, Image
import cv2
import numpy as np
from human_mouse import HumanMouse
try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None
try:
    import pyttsx3
except Exception:
    pyttsx3 = None

# Report missing controls as setup errors when an agent starts.
try:
    from modules.safety_gate import gate_plan as _gate_plan, classify_action as _classify_action
except Exception:
    _gate_plan = None
    _classify_action = None
try:
    from modules import audit_log as _audit_log_module
except Exception:
    _audit_log_module = None
try:
    from modules import kill_switch as _kill_switch_module
except Exception:
    _kill_switch_module = None


def _configure_console_output() -> None:
    """Avoid UnicodeEncodeError in non-UTF8 Windows terminals."""
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None or not hasattr(stream, "reconfigure"):
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_configure_console_output()

def _coerce_int(value, default):
    """int() that falls back to a default instead of raising on bad config."""
    try:
        return int(value)
    except Exception:
        return default

def _strip_bidi_controls(text: str) -> str:
    """Remove Unicode bidi embedding/override controls (U+202A-U+202E,
    U+2066-U+2069) from text headed for display. These invisible characters
    can visually reorder mixed Arabic/English text so it reads differently
    from its logical content; legitimate Arabic shaping (ZWNJ/ZWJ, RLM/ALM)
    does not use them and is left untouched."""
    return "".join(ch for ch in (text or "") if ch not in _BIDI_CONTROLS)

_BIDI_CONTROLS = frozenset("\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")


def _display_text(value, limit: int = 200) -> str:
    """Sanitise a stored string for one-line display: strip bidi controls
    (B33), drop C0/DEL control characters, collapse newlines so a stored
    value cannot forge extra output lines, and cap the length so a huge
    stored field cannot flood the status view."""
    text = _strip_bidi_controls(str(value or ""))
    text = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
    text = "".join(ch for ch in text if ch == "\t" or (ord(ch) >= 32 and ord(ch) != 127))
    if len(text) > limit:
        text = text[:limit] + "\u2026"
    return text


def _safe_int(value, default: int = 0) -> int:
    """int() that never raises on hostile stored values (TEXT stored in an
    INTEGER column, float infinity from an overflowing numeric literal)."""
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _quote_windows_arg(value: str) -> str:
    """Quote one argument so Windows command-line parsing recovers it verbatim."""
    text = str(value or "")
    text = re.sub(r'(\\*)"', r'\1\1\\"', text)
    text = re.sub(r'(\\+)\Z', r'\1\1', text)
    return f'"{text}"'


class JarvisAgent:
    """JARVIS AI Agent with FAST Cloud OCR."""
    
    def __init__(self, config_path: str = "config.json"):
        self.config_path = os.path.abspath(config_path)
        self.config = self._load_config(self.config_path)
        self._settings_lock = threading.RLock()
        self._load_local_env()
        self._open_controls(self.config.get("autonomy", {}))
        self.ai_config = self.config.get("ai_engine", {})
        self.ai_provider = (self.ai_config.get("provider") or "mistral").strip().lower()
        key_env_name = "OPENROUTER_API_KEY" if self.ai_provider == "openrouter" else "MISTRAL_API_KEY"
        configured_env_name = self.ai_config.get("api_key_env", "").strip()
        env_key = (
            os.getenv(configured_env_name, "").strip()
            or os.getenv(key_env_name, "").strip()
            or os.getenv("AI_API_KEY", "").strip()
        )
        self.ai_api_key = (self.ai_config.get("api_key", "") or env_key).strip()
        self.ai_base_url = (
            self.ai_config.get("base_url", "").strip()
            or ("https://openrouter.ai/api/v1" if self.ai_provider == "openrouter" else "https://api.mistral.ai/v1")
        )
        self.ai_model = (
            self.ai_config.get("model", "").strip()
            or ("openrouter/free" if self.ai_provider == "openrouter" else "mistral-large-latest")
        )
        self.ai_json_model = self.ai_config.get("json_model", "").strip() or self.ai_model
        self.ai_fast_model = self.ai_config.get("fast_model", "").strip() or (
            "openrouter/free" if self.ai_provider == "openrouter" else self.ai_json_model
        )
        self.ai_fallback_models = [
            str(item).strip()
            for item in self.ai_config.get("fallback_models", [])
            if str(item).strip()
        ]
        self.ai_vision_model = (
            self.ai_config.get("vision_model", "").strip()
            or ("openrouter/free" if self.ai_provider == "openrouter" else "pixtral-12b")
        )
        self.ai_site_url = self.ai_config.get("site_url", "http://localhost").strip() or "http://localhost"
        self.ai_app_name = self.ai_config.get("app_name", "JARVIS").strip() or "JARVIS"
        self.mistral_key = self.ai_api_key  # Backward-compatible attribute used elsewhere in the app.
        self._last_ai_error = ""
        self.web_config = self.config.get("web_search", {})
        self.serpapi_key = os.getenv("SERPAPI_API_KEY", "").strip() or self.web_config.get("serpapi_key", "")
        self.telephony_config = self.config.get("telephony", {})
        self.telephony_provider = (self.telephony_config.get("provider") or "").strip().lower()
        self.telephony_enabled = bool(self.telephony_config.get("enabled", False))
        self.twilio_account_sid = (
            os.getenv(self.telephony_config.get("account_sid_env", "").strip(), "").strip()
            or os.getenv("TWILIO_ACCOUNT_SID", "").strip()
            or str(self.telephony_config.get("account_sid", "")).strip()
        )
        self.twilio_auth_token = (
            os.getenv(self.telephony_config.get("auth_token_env", "").strip(), "").strip()
            or os.getenv("TWILIO_AUTH_TOKEN", "").strip()
            or str(self.telephony_config.get("auth_token", "")).strip()
        )
        self.telephony_from_number = (
            os.getenv(self.telephony_config.get("from_number_env", "").strip(), "").strip()
            or os.getenv("TWILIO_FROM_NUMBER", "").strip()
            or str(self.telephony_config.get("from_number", "")).strip()
        )
        self.telephony_default_to = (
            os.getenv(self.telephony_config.get("default_to_env", "").strip(), "").strip()
            or str(self.telephony_config.get("default_to", "")).strip()
        )
        self.telephony_status_callback = str(self.telephony_config.get("status_callback", "")).strip()
        self.telephony_public_base_url = str(self.telephony_config.get("public_base_url", "")).strip().rstrip("/")
        self.telephony_webhook_host = str(self.telephony_config.get("webhook_host", "127.0.0.1")).strip() or "127.0.0.1"
        self.telephony_webhook_port = _coerce_int(self.telephony_config.get("webhook_port") or 8765, 8765)
        self.telephony_inbound_prompt = str(self.telephony_config.get("inbound_prompt", "Hello. You reached Jarvis. Please say how I can help.")).strip()
        self.telephony_voice = str(self.telephony_config.get("voice", "alice")).strip() or "alice"
        self.telephony_language = str(self.telephony_config.get("language", "en-US")).strip() or "en-US"
        # IMP-4 (Block 13): Twilio webhook signature validation. Default
        # ON when the provider is twilio and an auth token is configured;
        # an explicit telephony.validate_signatures wins. When validation
        # is on but no token is configured the webhook fails closed (see
        # _handle_phonebot_webhook) - an unverifiable webhook is an
        # untrusted webhook.
        _validate_cfg = self.telephony_config.get("validate_signatures", None)
        if _validate_cfg is None:
            self.telephony_validate_signatures = bool(
                self.telephony_provider == "twilio" and self.twilio_auth_token
            )
        else:
            self.telephony_validate_signatures = bool(_validate_cfg)
        self._twilio_sig_warned = False
        self.execution_config = self.config.get("execution", {})
        self.auto_elevate = bool(self.execution_config.get("auto_elevate", False))
        self.remember_recoveries = bool(self.execution_config.get("remember_recoveries", True))
        self._phonebot_server = None
        self._phonebot_thread = None
        
        # OCR Configuration
        self.ocr_config = self.config.get('ocr', {})
        default_ocr_provider = "openrouter" if self.ai_provider == "openrouter" else "google"
        self.ocr_provider = (self.ocr_config.get('provider', default_ocr_provider) or default_ocr_provider).strip().lower()
        self.use_cloud = self.ocr_config.get('use_cloud', False)
        self.google_api_key = (os.getenv("GOOGLE_VISION_API_KEY", "").strip() or str(self.ocr_config.get("google_api_key", "") or "").strip())
        
        # Screen info
        self.screen_width, self.screen_height = pyautogui.size()
        
        # Temporary files
        self.temp_files = []
        self._cancel_event = threading.Event()
        self._http = requests.Session()
        self._ocr_cache = {"ts": 0.0, "results": []}
        self.download_dir = os.path.join(os.getenv("USERPROFILE") or os.path.expanduser("~"), "Downloads")

        # Memory database
        self._cache_lock = threading.Lock()
        # IMP-2 (Block 12): process identity for job ownership/heartbeat.
        self._instance_id = uuid.uuid4().hex
        self._instance_pid = os.getpid()
        self._active_job_id = None
        self._init_memory()
        self._memory_summary_cache = ""
        self._memory_cache_dirty = True
        self._memory_cache_time = 0.0
        self._machine_state_cache = {}

        # Speech (lazy init — pyttsx3 startup is slow)
        self._tts = None
        self._tts_init_attempted = False
        self._last_was_question = False
        self._recent_chat_history: List[Dict[str, str]] = []
        existing_state = self._load_machine_state()
        self.support_mode_active = existing_state.get("support_mode", "off") == "on"
        self.support_topic = existing_state.get("support_topic", "")
        self.support_last_reply = existing_state.get("support_last_reply", "")
        self.human_mouse = HumanMouse()

        # Browser automation (Playwright)
        self.browser_config = self.config.get("browser", {})
        self.use_playwright = bool(self.browser_config.get("use_playwright", True))
        self.profile_dir = self.browser_config.get("profile_dir", "browser-profile")
        if not os.path.isabs(self.profile_dir):
            self.profile_dir = os.path.abspath(self.profile_dir)
        self.browser_channel = (self.browser_config.get("channel") or "chrome").strip().lower()
        self.browser_executable_path = (self.browser_config.get("executable_path") or "").strip()
        if self.browser_executable_path and not os.path.isabs(self.browser_executable_path):
            self.browser_executable_path = os.path.abspath(self.browser_executable_path)
        if not self.browser_executable_path and self.browser_channel == "chrome":
            self.browser_executable_path = self._discover_chrome_path()
        self.browser_launch_target = self.browser_executable_path or self.browser_channel or "chromium"
        self._pw = None
        self._pw_context = None
        self._pw_page = None
        self._pw_err = ""
        self._using_playwright = False
        self._web_context_active = False
        self._browser_credential_cache: Dict[str, Dict[str, str]] = {}
        self._uia_available = None
        self._last_window_hint = ""
        self.live_config = self.config.get("live_navigation", {})
        self.live_navigation_only = bool(self.live_config.get("enabled", False))
        self.live_navigation_auto = bool(self.live_config.get("auto_route", False))
        self.live_navigation_step_limit = max(1, min(40, _coerce_int(self.live_config.get("max_steps") or 15, 15)))
        self.live_navigation_voice = bool(self.live_config.get("voice", True))
        self.live_navigation_box = None
        self._live_box_lock = threading.Lock()
        self._tesseract_ready = None
        self._tesseract_warning_shown = False
        self.whatsapp_config = self.config.get("whatsapp", {})
        self.whatsapp_mode = (
            str(
                self.whatsapp_config.get("mode")
                or self.config.get("app_prefs", {}).get("whatsapp")
                or "web"
            ).strip().lower()
            or "web"
        )
        self.whatsapp_preferred_for_calls = bool(self.whatsapp_config.get("preferred_for_calls", True))
        self.whatsapp_search_number_first = bool(self.whatsapp_config.get("search_number_first", True))
        self.whatsapp_auto_support_mode = bool(self.whatsapp_config.get("auto_support_mode", False))
        self.whatsapp_web_url = (
            str(self.whatsapp_config.get("web_url", "https://web.whatsapp.com")).strip()
            or "https://web.whatsapp.com"
        )
        self.task_config = self.config.get("task_runner", {})
        self.task_runner_enabled = bool(self.task_config.get("enabled", True))
        self.max_agent_count = max(1, min(10, _coerce_int(self.task_config.get("max_agents") or 4, 4)))
        self.default_agent_team_size = max(1, min(self.max_agent_count, _coerce_int(self.task_config.get("default_agents") or min(4, self.max_agent_count), min(4, self.max_agent_count))))
        self._refresh_machine_state()

        if self._switch_required and os.name == "nt":
            self._register_stop_hotkey()
        self._audit_path = None
        if self._audit_log is not None:
            try:
                _path_attr = getattr(self._audit_log, "path", None)
                _path_val = _path_attr() if callable(_path_attr) else _path_attr
                if _path_val is not None:
                    self._audit_path = _path_val if isinstance(_path_val, str) else str(_path_val)
            except Exception:
                self._audit_path = None
        if self._audit_path:
            print(f"🛡️  Autonomy: {self.autonomy_level.upper()} | audit -> {self._audit_path}")
        if self._kill_switch is not None:
            print(
                f"🛑 Kill switch: {getattr(self._kill_switch, 'kill_path', '')}  "
                f"(hotkey {getattr(self._kill_switch, 'hotkey', '') or 'off'})"
            )
        else:
            print("🛑 Kill switch: disabled")

        print("=" * 60)
        print("🤖 JARVIS AI Agent - CLOUD OCR EDITION")
        print(f"🧠 AI Provider: {self.ai_provider.upper()} | Model: {self.ai_model}")
        print(f"📡 OCR Provider: {self.ocr_provider.upper()}")
        print(f"⚡ Cloud OCR: {'ENABLED' if self.use_cloud else 'DISABLED'}")
        print(f"📺 Screen: {self.screen_width}x{self.screen_height}")
        print("=" * 60)
        
        # Test OCR connectivity
        self._test_ocr_connection()

    def _load_local_env(self) -> None:
        """Load simple KEY=VALUE entries from a local .env file without extra dependencies."""
        try:
            base_dir = os.path.dirname(os.path.abspath(self.config_path)) or os.getcwd()
            env_path = os.path.join(base_dir, ".env")
            if not os.path.isfile(env_path):
                return
            with open(env_path, "r", encoding="utf-8", errors="replace") as fh:
                for raw_line in fh:
                    line = raw_line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    key, value = line.split("=", 1)
                    key = key.strip().lstrip("\ufeff")
                    value = value.strip().strip('"').strip("'")
                    if key and value and not os.getenv(key):
                        os.environ[key] = value
        except Exception:
            pass

    # --- Autonomy / kill switch / audit helpers ----------------------------
    # These are intentionally additive. External callers (UI, harness, voice
    # command) can flip the kill switch and read the audit log without
    # touching the existing 8000-line execution hot path.

    def _open_controls(self, cfg):
        self.autonomy_level = str(cfg.get("level", "full")).strip().lower() or "full"
        self.require_approval = cfg.get("require_approval", True)
        if not callable(_gate_plan) or not callable(_classify_action):
            raise RuntimeError("Safety gate unavailable. Automation disabled.")
        self._switch_required = cfg.get("kill_switch_enabled", True)
        self._kill_switch = None
        if self._switch_required:
            try:
                switch = _kill_switch_module.open_kill_switch(
                    cfg, base_dir=os.path.dirname(self.config_path))
                if not all(callable(getattr(switch, name, None)) for name in
                           ("should_stop", "should_pause", "trigger_kill", "trigger_pause")):
                    raise ValueError("Missing stop controls")
                self._kill_switch = switch
            except Exception as exc:
                raise RuntimeError("Emergency stop unavailable. Check your stop and pause settings.") from exc
        self._audit_log = None
        if cfg.get("audit_log_enabled", True):
            if _audit_log_module is None:
                raise RuntimeError("Audit module unavailable. Automation disabled.")
            self._audit_log = _audit_log_module.open_audit_log(cfg)
            if self._audit_log is None or not self._audit_log.path():
                raise RuntimeError("Audit log unavailable. Check your audit settings.")

    def _register_stop_hotkey(self):
        try:
            if not self._kill_switch.start_hotkey(on_kill=self.kill_now):
                raise RuntimeError("Hotkey registration declined")
        except Exception as exc:
            self.shutdown()
            raise RuntimeError("Could not register the emergency stop hotkey. Automation disabled.") from exc

    def is_killed(self) -> bool:
        """True iff the kill switch is currently engaged."""
        if getattr(self, "_kill_switch", None) is None:
            return getattr(self, "_switch_required", True)
        try:
            return bool(self._kill_switch.should_stop())
        except Exception:
            return True  # fail closed: broken stop check means stop

    def _should_stop(self) -> bool:
        """Unified stop check — polls both the in-process cancel event AND the
        kill switch file so touch ~/.jarvis/KILL from a terminal also works.

        If the kill file is present, propagates to ``_cancel_event`` once so
        every downstream `is_set()` call also trips without needing rewriting.
        """
        try:
            if self._cancel_event.is_set():
                return True
        except Exception:
            return True  # fail closed
        if self.is_killed():
            try:
                self._cancel_event.set()
            except Exception:
                pass
            return True
        return False

    def is_paused(self) -> bool:
        """True iff a pause flag is set (separate from kill)."""
        if getattr(self, "_kill_switch", None) is None:
            return getattr(self, "_switch_required", True)
        try:
            return bool(self._kill_switch.should_pause())
        except Exception:
            return True  # fail closed

    def kill_now(self) -> None:
        """Hard-stop Jarvis. Idempotent. Touches the KILL file and stops the
        currently running AI request (best-effort)."""
        if self._kill_switch is not None:
            try:
                self._kill_switch.trigger_kill()
            except Exception:
                pass
        try:
            self._cancel_event.set()
        except Exception:
            pass

    def pause_now(self) -> None:
        """Hold Jarvis between steps until resume_now() is called."""
        if self._kill_switch is None:
            return
        try:
            self._kill_switch.trigger_pause()
        except Exception:
            pass

    def resume_now(self) -> None:
        """Clear both kill and pause flags."""
        if self._kill_switch is not None:
            try:
                self._kill_switch.clear_kill()
            except Exception:
                pass
            # The docstring promises BOTH flags are cleared; older kill
            # switches may not expose clear_pause, so call it when present.
            clear_pause = getattr(self._kill_switch, "clear_pause", None)
            if callable(clear_pause):
                try:
                    clear_pause()
                except Exception:
                    pass
        # kill_now() also sets the in-process cancel event; without clearing
        # it here, _should_stop() stays True forever and resume is a no-op.
        try:
            self._cancel_event.clear()
        except Exception:
            pass

    def audit_path(self) -> Optional[str]:
        """Return the absolute path to the audit log file (or None)."""
        return self._audit_path

    # -- Phase 4 sidecar (additive, flag-gated, never touches the hot path) -

    def _phase4_sidecar(self):
        """Lazily build + cache the Phase-4 cognition sidecar.

        The sidecar (``modules.phase4.agent_bridge.Phase4Sidecar``) owns the
        planner + memory + reflector + autonomy loop and routes their verbs
        onto this agent's existing execution surfaces. It is **inert** unless
        ``config["phase4"]["enabled"]`` is truthy, so importing it is always
        safe and never changes existing behaviour. Mirrors the lazy phase3
        import pattern used by :meth:`modules.action_executor.ActionExecutor`'s
        ``_phase3_router_lazy``.
        """
        sc = getattr(self, "_phase4_sc", None)
        if sc is not None:
            return sc
        try:
            from modules.phase4.agent_bridge import Phase4Sidecar
            sc = Phase4Sidecar(self)
        except Exception as exc:  # pragma: no cover
            sc = ("__import_error__", str(exc))
        self._phase4_sc = sc
        return sc

    def _phase4_ok(self):
        sc = self._phase4_sidecar()
        if isinstance(sc, tuple) and sc and sc[0] == "__import_error__":
            return None
        return sc

    def phase4_status(self) -> Dict[str, Any]:
        """Report Phase-4 sidecar readiness. Always safe to call."""
        sc = self._phase4_ok()
        if sc is None:
            return {"enabled": False, "ready": False,
                    "error": "phase4_unavailable"}
        try:
            status = sc.status()
        except Exception:
            return {"enabled": False, "ready": False,
                    "error": "phase4_unavailable"}
        if not isinstance(status, dict):
            return {"enabled": False, "ready": False,
                    "error": "phase4_unavailable"}
        return status

    def run_phase4_recipe(self, name: str,
                          slots: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Build + run a named Phase-4 planner recipe live against this
        agent's real execution surfaces. No-op envelope when disabled."""
        sc = self._phase4_ok()
        if sc is None:
            return {"ok": False, "error": "phase4_unavailable", "plan_id": ""}
        try:
            recipe = sc.run_recipe(name, slots or {})
        except Exception:
            return {"ok": False, "error": "phase4_unavailable", "plan_id": ""}
        if not isinstance(recipe, dict):
            return {"ok": False, "error": "phase4_unavailable", "plan_id": ""}
        return recipe

    def phase4_register_trigger(self, *, trigger_id: str, recipe_name: str,
                                next_fire_at: float,
                                slots: Optional[Dict[str, Any]] = None,
                                period_seconds: float = 0.0,
                                one_shot: bool = True,
                                description: str = "") -> Dict[str, Any]:
        """Register a background trigger on the Phase-4 autonomy loop."""
        sc = self._phase4_ok()
        if sc is None:
            return {"ok": False, "error": "phase4_unavailable"}
        try:
            registered = sc.register_trigger(
                trigger_id=trigger_id, recipe_name=recipe_name,
                next_fire_at=next_fire_at, slots=slots or {},
                period_seconds=period_seconds, one_shot=one_shot,
                description=description)
        except Exception:
            return {"ok": False, "error": "phase4_unavailable"}
        if not isinstance(registered, dict):
            return {"ok": False, "error": "phase4_unavailable"}
        return registered

    def phase4_tick(self) -> Dict[str, Any]:
        """Advance the Phase-4 autonomy loop by one tick. No-op when
        disabled or when the kill switch is engaged."""
        sc = self._phase4_ok()
        if sc is None:
            return {"enabled": False, "killed": False, "fired": 0,
                    "error": "phase4_unavailable"}
        if self.is_killed():
            return {"enabled": True, "killed": True, "fired": 0}
        try:
            tick = sc.tick()
        except Exception:
            return {"enabled": False, "killed": False, "fired": 0,
                    "error": "phase4_unavailable"}
        if not isinstance(tick, dict):
            return {"enabled": False, "killed": False, "fired": 0,
                    "error": "phase4_unavailable"}
        return tick

    def autonomy_status(self) -> Dict[str, Any]:
        """Return a snapshot of autonomy state for the UI / CLI."""
        return {
            "level": self.autonomy_level,
            "require_approval": self.require_approval,
            "audit_log": self._audit_path,
            "kill_switch_engaged": self.is_killed(),
            "paused": self.is_paused(),
        }

    def gate_plan_for_execution(
        self,
        plan: List[Dict[str, Any]],
        *,
        job_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Block any plan that cannot be independently classified."""
        steps = list(plan or [])
        # Classify the same flat, params and parameters fields consumed by the executor.
        checked = []
        for step in steps:
            if (not isinstance(step, dict) or not isinstance(step.get("action"), str)
                    or not step["action"].strip() or any(not isinstance(step.get(key, {}), dict)
                                                         for key in ("params", "parameters", "details"))):
                return {"error": "Invalid plan step.", "plan": steps, "highest_risk": "high",
                        "risk_levels": ["high"] * len(steps),
                        "needs_approval_for_step": [True] * len(steps),
                        "approval_message": "Invalid step. Plan blocked."}
            fields = {k: v for k, v in step.items()
                      if k not in ("action", "params", "parameters", "details")}
            fields.update(step.get("details", {}))
            fields.update(step.get("parameters", {}))
            fields.update(step.get("params", {}))
            checked.append({"action": step["action"], "params": fields})
        if not callable(_gate_plan) or not callable(_classify_action):
            return {
                "risk_levels": ["high"] * len(steps),
                "needs_approval_for_step": [True] * len(steps),
                "highest_risk": "high",
                "approval_message": "Safety gate unavailable. Plan blocked.",
                "error": "Safety gate unavailable.",
                "plan": list(steps),
            }
        try:
            result = _gate_plan(
                checked,
                require_approval_enabled=self.require_approval,
                audit_log=self._audit_log,
                job_id=job_id,
            )
        except Exception:
            return {
                "risk_levels": ["high"] * len(steps),
                "needs_approval_for_step": [True] * len(steps),
                "highest_risk": "high",
                "approval_message": "Safety check failed. Plan blocked.",
                "plan": steps,
                "error": "Safety check failed.",
            }
        # IMP-1: validate the gate's verdict shape, and cross-check the
        # module's own classifier per step. A present-but-broken gate
        # (malformed verdict, junk classification) cannot be trusted:
        # surface an "error" so _run_plan blocks instead of executing.
        risk_levels = getattr(result, "risk_levels", None)
        needs_list = getattr(result, "needs_approval_for_step", None)
        highest = getattr(result, "highest_risk", None)
        _valid_risks = ("low", "medium", "high")
        shape_ok = (
            isinstance(risk_levels, (list, tuple))
            and len(risk_levels) == len(steps)
            and all(isinstance(r, str) and r in _valid_risks for r in risk_levels)
            and isinstance(needs_list, (list, tuple))
            and len(needs_list) == len(steps)
            and isinstance(highest, str)
            and all(type(need) is bool for need in needs_list)
            and highest == max(risk_levels, key=_valid_risks.index, default="low")
        )
        if shape_ok:
            for step, risk, need in zip(checked, risk_levels, needs_list):
                details = step["params"]
                target = step.get("target") or details.get("path") or details.get("target") or ""
                try:
                    verdict = _classify_action(step["action"].strip(), target=str(target), details=details)
                except Exception:
                    shape_ok = False
                    break
                if verdict != risk or (self.require_approval and risk == "high" and not need):
                    shape_ok = False
                    break
        if not shape_ok:
            return {
                "risk_levels": ["high"] * len(steps),
                "needs_approval_for_step": [True] * len(steps),
                "highest_risk": "high",
                "approval_message": "Safety gate returned an invalid verdict. Plan blocked.",
                "plan": list(steps),
                "error": "safety gate returned an invalid verdict",
            }
        return {
            "risk_levels": list(risk_levels),
            "needs_approval_for_step": [bool(x) for x in needs_list],
            "highest_risk": highest,
            "approval_message": str(getattr(result, "approval_message", "") or ""),
            "plan": list(steps),
        }

    def record_action(
        self,
        *,
        action: str,
        risk: str = "low",
        target: str = "",
        params: Optional[Dict[str, Any]] = None,
        result: Optional[Dict[str, Any]] = None,
        job_id: Optional[int] = None,
    ) -> None:
        """Append one action entry to the audit log (no-op if disabled)."""
        rec = getattr(self._audit_log, "record", None)
        if not callable(rec):
            return
        try:
            from modules.safety_gate import audit_action
            success = result.get("success") if isinstance(result, dict) else None
            rec(action=audit_action(action),
                risk=risk if risk in ("low", "medium", "high") else "high",
                target="", params={},
                result={"success": success} if type(success) is bool else {},
                job_id=job_id if type(job_id) is int else None, source="jarvis")
        except Exception:
            pass

    # --- Per-execution helpers ------------------------------------------

    def _classify_verb(self, action: str, params: Dict) -> str:
        """Map a verb to low/medium/high risk for the audit log."""
        if not _classify_action:
            return "medium"
        verb = str(action or "").strip().lower()
        target_keys = ("text", "url", "path", "name", "to", "from", "command", "site", "shell")
        target = " ".join(str(params.get(k, "")) for k in target_keys if params.get(k))
        try:
            return _classify_action(verb, target=target, details=dict(params or {}))
        except Exception:
            return "medium"

    def _describe_target(self, action: str, params: Dict) -> str:
        """Pick the most descriptive string field for an action's audit entry."""
        keys = ("text", "url", "path", "name", "to", "from", "command", "site", "shell", "key", "pid")
        for k in keys:
            v = params.get(k) if isinstance(params, dict) else None
            if v is None or v == "":
                continue
            s = str(v)
            return s[:200]
        return ""

    def _record_action_attempt(self, action: str, params: Dict) -> None:
        """Log the immediate intent to execute ``action`` (pre-call)."""
        risk = self._classify_verb(action, params or {})
        target = self._describe_target(action, params or {})
        # Strip very long params to keep the audit line small.
        safe_params = dict(params or {})
        for k, v in list(safe_params.items()):
            if isinstance(v, str) and len(v) > 200:
                safe_params[k] = v[:200] + "…"
        self.record_action(
            action=action,
            risk=risk,
            target=target,
            params=safe_params,
            result={"status": "starting"},
        )

    def _record_action_result(self, action: str, params: Dict, result: Dict[str, Any]) -> None:
        """Log the actual outcome of an ``action`` after it returned."""
        if not isinstance(result, dict):
            result = {"value": result}
        risk = self._classify_verb(action, params or {})
        target = self._describe_target(action, params or {})
        self.record_action(
            action=action,
            risk=risk,
            target=target,
            params={},
            result={
                "success": bool(result.get("success", False)),
                "error": _display_text(result.get("error", "") or ""),
                "message": _display_text(result.get("message", "") or ""),
                "requires_user": bool(result.get("requires_user", False)),
            },
        )

    def _test_ocr_connection(self):
        """Test OCR provider connectivity."""
        print("🔍 Testing OCR connectivity...")
        
        if self.use_cloud and self.ocr_provider == 'google' and self.google_api_key:
            print("   Google Vision API: ✅ Configured")
        elif self.use_cloud and self._uses_ai_vision() and self.ai_api_key:
            print(f"   {self.ai_provider.title()} Vision API: ✅ Configured")
        elif not self.use_cloud:
            print("   Local OCR: ⚠️ May be slow")
        else:
            print("   ⚠️ No cloud OCR configured, falling back to local")

    def _uses_ai_vision(self) -> bool:
        return self.ocr_provider in {"mistral", "openrouter", "ai"} and bool(self.ai_api_key)

    def _ai_headers(self) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.ai_api_key}",
            "Content-Type": "application/json",
        }
        if self.ai_provider == "openrouter":
            headers["HTTP-Referer"] = self.ai_site_url
            headers["X-Title"] = self.ai_app_name
        return headers

    def _extract_message_text(self, response_data: Dict[str, Any]) -> str:
        if "error" in response_data:
            err = response_data["error"]
            if isinstance(err, dict):
                return f"API Error: {err.get('message', str(err))}"
            return f"API Error: {str(err)}"
        try:
            content = response_data["choices"][0]["message"]["content"]
        except Exception:
            return ""
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict):
                    if item.get("type") == "text":
                        parts.append(item.get("text", ""))
                    elif "text" in item:
                        parts.append(str(item.get("text", "")))
                elif item:
                    parts.append(str(item))
            return "\n".join(p for p in parts if p).strip()
        return str(content or "").strip()

    def _parse_json_response(self, text: str) -> Dict[str, Any]:
        cleaned = (text or "").strip()
        if not cleaned:
            raise ValueError("Empty JSON response")
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            return json.loads(cleaned, strict=False)
        except Exception:
            pass

        def _sanitize_json_strings(s: str) -> str:
            res = []
            in_str = False
            esc = False
            for ch in s:
                if ch == '"' and not esc:
                    in_str = not in_str
                    res.append(ch)
                elif ch == '\\':
                    esc = not esc
                    res.append(ch)
                    continue
                elif in_str and ch == '\n':
                    res.append('\\n')
                elif in_str and ch == '\r':
                    res.append('\\r')
                elif in_str and ch == '\t':
                    res.append('\\t')
                else:
                    res.append(ch)
                esc = False
            return "".join(res)

        try:
            sanitized = _sanitize_json_strings(cleaned)
            return json.loads(sanitized, strict=False)
        except Exception:
            pass

        match = re.search(r"\{.*\}", cleaned, flags=re.S)
        if match:
            try:
                sanitized_match = _sanitize_json_strings(match.group(0))
                return json.loads(sanitized_match, strict=False)
            except Exception:
                pass

        raise ValueError(f"Could not extract JSON from text: {text[:200]}...")

    def _chat_completion(
        self,
        messages: List[Dict[str, Any]],
        model: Optional[str] = None,
        json_mode: bool = False,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        timeout: int = 15,
        use_fallbacks: bool = True,
    ) -> Optional[Dict[str, Any]]:
        if not self.ai_api_key:
            self._last_ai_error = "Missing AI API key"
            return None
        if self._should_stop():
            self._last_ai_error = "Cancelled"
            return None

        url = f"{self.ai_base_url.rstrip('/')}/chat/completions"
        selected_model = model or self.ai_model
        model_candidates = [selected_model]
        if use_fallbacks:
            for fallback_model in self.ai_fallback_models:
                if fallback_model not in model_candidates:
                    model_candidates.append(fallback_model)

        for candidate_model in model_candidates:
            payload: Dict[str, Any] = {
                "model": candidate_model,
                "messages": messages,
            }
            if temperature is not None:
                payload["temperature"] = temperature
            if max_tokens is not None:
                token_limit = int(max_tokens)
                if self.ai_provider == "openrouter" and "glm-4.5-air" in candidate_model.lower():
                    min_tokens = 256 if json_mode else 160
                    token_limit = max(token_limit, min_tokens)
                payload["max_tokens"] = token_limit
            if json_mode:
                payload["response_format"] = {"type": "json_object"}

            attempts = [payload]
            if json_mode:
                fallback_payload = dict(payload)
                fallback_payload.pop("response_format", None)
                attempts.append(fallback_payload)

            for body in attempts:
                response = None
                for attempt_idx in range(2):
                    try:
                        response = self._http.post(
                            url,
                            headers=self._ai_headers(),
                            json=body,
                            timeout=timeout
                        )
                    except Exception as e:
                        self._last_ai_error = str(e)
                        continue

                    if response.status_code == 200:
                        self._last_ai_error = ""
                        if not response.text.strip():
                            self._last_ai_error = "Empty response body from AI provider"
                            continue
                        try:
                            json_data = response.json()
                            if "choices" not in json_data:
                                if "error" in json_data:
                                    self._last_ai_error = f"API Error: {json_data['error']}"
                                else:
                                    self._last_ai_error = "API Error: No choices returned"
                                continue
                            return json_data
                        except ValueError as e:
                            self._last_ai_error = f"Invalid JSON response: {str(e)}"
                            continue

                    self._last_ai_error = f"{response.status_code}: {response.text[:200]}"
                    if response.status_code == 429 and attempt_idx == 0:
                        time.sleep(0.25)
                        continue
                    break

                if response is None:
                    continue
                if not (json_mode and body is payload and response.status_code in {400, 422}):
                    break

        return None
    
    def _init_memory(self):
        """Initialise the memory DB; on a corrupt/wrong-schema file, quarantine
        it (never delete) and start fresh instead of crashing at startup."""
        try:
            self._init_memory_once()
        except (sqlite3.DatabaseError, UnicodeDecodeError) as first_error:
            # B69 (Block 18): a byte-level corruption inside stored schema
            # or text makes sqlite3 raise UnicodeDecodeError (not a
            # DatabaseError) when init decodes it — that escaped this
            # handler and crashed startup. It is corruption, not
            # contention (its message carries no locked/busy token), so
            # it takes the same quarantine path as a DatabaseError.
            if self._db_error_is_contention(first_error):
                # A sibling process (CLI / UI / task runner share this DB)
                # holds the write lock: contention, not corruption. Wait
                # and retry — quarantining here would rename a live
                # database out from under the other processes.
                for _attempt in range(5):
                    time.sleep(1.0)
                    try:
                        self._init_memory_once()
                        return
                    except (sqlite3.DatabaseError, UnicodeDecodeError) as retry_error:
                        if not self._db_error_is_contention(retry_error):
                            raise
                self._init_memory_once()
                return
            db_path = getattr(self, "memory_db", "jarvis_memory.db")
            try:
                stamp = datetime.now().strftime("%Y%m%d%H%M%S")
                os.replace(db_path, f"{db_path}.corrupt-{stamp}")
                # IMP-3: WAL sidecars belong to the quarantined file — move
                # them too, or a stale -wal would replay into the fresh DB.
                for _side in ("-wal", "-shm"):
                    try:
                        if os.path.exists(db_path + _side):
                            os.replace(db_path + _side, f"{db_path}.corrupt-{stamp}{_side}")
                    except Exception:
                        pass
                print(f"⚠️ Memory database was corrupt; quarantined to {db_path}.corrupt-{stamp} and recreated.")
            except Exception:
                try:
                    os.remove(db_path)
                except Exception:
                    pass
            self._init_memory_once()

    @staticmethod
    def _db_error_is_contention(error) -> bool:
        msg = str(error).lower()
        return any(token in msg for token in ("locked", "busy", "readonly", "disk i/o"))

    def _init_memory_once(self):
        """Initialize memory database."""
        self.memory_db = "jarvis_memory.db"
        conn = self._db_connect()
        cursor = conn.cursor()
        
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                user_input TEXT,
                response TEXT,
                input_type TEXT,
                success INTEGER
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                updated_at TEXT,
                title TEXT,
                goal TEXT,
                mode TEXT,
                status TEXT,
                current_stage INTEGER DEFAULT 0,
                total_stages INTEGER DEFAULT 0,
                context_json TEXT,
                last_message TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS job_steps (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER,
                step_index INTEGER,
                name TEXT,
                owner TEXT,
                status TEXT,
                objective TEXT,
                verification TEXT,
                plan_json TEXT,
                result_json TEXT,
                updated_at TEXT,
                UNIQUE(job_id, step_index)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS job_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id INTEGER,
                timestamp TEXT,
                agent_name TEXT,
                role TEXT,
                content TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS memories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                updated_at TEXT,
                memory_key TEXT UNIQUE,
                fact_text TEXT,
                source TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS secrets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                updated_at TEXT,
                secret_key TEXT UNIQUE,
                secret_value BLOB,
                metadata_json TEXT
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS fixes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                updated_at TEXT,
                issue_key TEXT UNIQUE,
                issue_text TEXT,
                resolution_text TEXT,
                success_count INTEGER DEFAULT 1
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS recovery_patterns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT,
                updated_at TEXT,
                action_key TEXT,
                error_key TEXT,
                error_text TEXT,
                recovery_json TEXT,
                success_count INTEGER DEFAULT 0,
                failure_count INTEGER DEFAULT 0,
                last_result TEXT,
                UNIQUE(action_key, error_key)
            )
        ''')

        cursor.execute('''
            CREATE TABLE IF NOT EXISTS machine_state (
                state_key TEXT PRIMARY KEY,
                state_value TEXT,
                updated_at TEXT
            )
        ''')

        cursor.execute('CREATE INDEX IF NOT EXISTS idx_job_steps_job ON job_steps(job_id, step_index)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_job_messages_job ON job_messages(job_id, id)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_memories_key ON memories(memory_key)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_secrets_key ON secrets(secret_key)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_fixes_key ON fixes(issue_key)')
        cursor.execute('CREATE INDEX IF NOT EXISTS idx_recovery_patterns_key ON recovery_patterns(action_key, error_key)')

        # IMP-2 (Block 12): job ownership/heartbeat — additive migration.
        _job_cols = {row[1] for row in cursor.execute("PRAGMA table_info(jobs)")}
        if "owner_instance" not in _job_cols:
            cursor.execute("ALTER TABLE jobs ADD COLUMN owner_instance TEXT")
        if "owner_pid" not in _job_cols:
            cursor.execute("ALTER TABLE jobs ADD COLUMN owner_pid INTEGER")
        if "heartbeat_at" not in _job_cols:
            cursor.execute("ALTER TABLE jobs ADD COLUMN heartbeat_at TEXT")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS job_owners (
                instance_id TEXT PRIMARY KEY,
                pid INTEGER,
                started_at TEXT,
                last_seen TEXT
            )
        ''')
        
        conn.commit()
        conn.close()
        self._invalidate_memory_cache()
        # IMP-2: register this process as a job owner, then reconcile
        # any 'running' jobs whose owner has ended. Both are wrapped
        # internally and can never fail startup.
        self._register_job_owner()
        self._reconcile_stale_jobs()
    
    # --- IMP-2 (Block 12): job ownership, heartbeat, stale-job reconciliation
    # Implements the Block 4 design as validated by the Block 7 prototype and
    # A job is claimed with ONE conditional
    # UPDATE; the owner heartbeats at stage transitions and at every executed
    # step; at startup, 'running' jobs whose owner is gone are paused (never
    # failed, never deleted) with a system message.
    _JOB_STALE_SECONDS = 120
    _JOB_LEGACY_GRACE_SECONDS = 900

    def _job_cutoff_iso(self, seconds: float) -> str:
        return datetime.fromtimestamp(time.time() - seconds).isoformat()

    def _register_job_owner(self) -> None:
        """Upsert this process in job_owners; prune rows idle over 24 h."""
        try:
            now = self._now_iso()
            conn = self._db_connect()
            try:  # B72: close in finally - a swallowed failure must not strand the write lock (B71 shape)
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO job_owners (instance_id, pid, started_at, last_seen) VALUES (?, ?, ?, ?) "
                    "ON CONFLICT(instance_id) DO UPDATE SET pid = excluded.pid, last_seen = excluded.last_seen",
                    (self._instance_id, self._instance_pid, now, now),
                )
                cur.execute("DELETE FROM job_owners WHERE last_seen < ?",
                            (self._job_cutoff_iso(24 * 3600),))
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass

    def _deregister_job_owner(self) -> None:
        try:
            conn = self._db_connect()
            try:  # B72: close in finally - a swallowed failure must not strand the write lock (B71 shape)
                conn.execute("DELETE FROM job_owners WHERE instance_id = ?",
                             (self._instance_id,))
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass

    def _heartbeat_job(self, job_id) -> None:
        """Refresh heartbeat_at (+ registry last_seen) for a job we own.
        The status='running' condition makes a heartbeat from a process
        whose job was reconciled to 'paused' a no-op instead of a revive."""
        if job_id is None:
            return
        try:
            now = self._now_iso()
            conn = self._db_connect()
            try:  # B72: close in finally - a swallowed failure must not strand the write lock (B71 shape)
                cur = conn.cursor()
                cur.execute(
                    "UPDATE jobs SET heartbeat_at = ? WHERE id = ? AND owner_instance = ? AND status = 'running'",
                    (now, int(job_id), self._instance_id),
                )
                cur.execute(
                    "UPDATE job_owners SET last_seen = ? WHERE instance_id = ?",
                    (now, self._instance_id),
                )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass

    def _claim_job(self, job_id: int) -> bool:
        """Atomically claim a job for this process. ONE conditional UPDATE:
        succeeds iff the job is not running, is already ours, its heartbeat
        is stale (>= 120 s), future-dated (R1: treated as suspect/stale), or
        it is a legacy ownerless row past the 15-minute updated_at grace."""
        now = self._now_iso()
        stale_cutoff = self._job_cutoff_iso(self._JOB_STALE_SECONDS)
        future_cutoff = datetime.fromtimestamp(
            time.time() + self._JOB_STALE_SECONDS).isoformat()
        legacy_cutoff = self._job_cutoff_iso(self._JOB_LEGACY_GRACE_SECONDS)
        try:
            conn = self._db_connect()
            try:  # B72: close in finally - a swallowed failure must not strand the write lock (B71 shape)
                cur = conn.cursor()
                cur.execute(
                    """
                    UPDATE jobs
                    SET status = 'running', owner_instance = ?, owner_pid = ?,
                        heartbeat_at = ?, updated_at = ?
                    WHERE id = ? AND (
                        status <> 'running'
                        OR owner_instance = ?
                        OR (heartbeat_at IS NULL AND updated_at < ?)
                        OR heartbeat_at < ?
                        OR heartbeat_at > ?
                    )
                    """,
                    (self._instance_id, self._instance_pid, now, now, int(job_id),
                     self._instance_id, legacy_cutoff, stale_cutoff, future_cutoff),
                )
                claimed = cur.rowcount == 1
                conn.commit()
            finally:
                conn.close()
            return claimed
        except Exception:
            return False

    def _reconcile_stale_jobs(self) -> None:
        """Pause 'running' jobs whose owner process has ended. Runs at
        startup; wrapped so a failure can never become a startup crash
        (the B8 lesson) — reconciliation failure logs and startup proceeds."""
        try:
            stale_cutoff = self._job_cutoff_iso(self._JOB_STALE_SECONDS)
            future_cutoff = datetime.fromtimestamp(
                time.time() + self._JOB_STALE_SECONDS).isoformat()
            legacy_cutoff = self._job_cutoff_iso(self._JOB_LEGACY_GRACE_SECONDS)
            conn = self._db_connect()
            try:  # B72: close in finally - a swallowed failure must not strand the write lock (B71 shape)
                cur = conn.cursor()
                live_owners = set()
                try:
                    for (inst,) in cur.execute(
                            "SELECT instance_id FROM job_owners WHERE last_seen >= ?",
                            (stale_cutoff,)):
                        live_owners.add(inst)
                except Exception:
                    pass
                rows = cur.execute(
                    "SELECT id, owner_instance, heartbeat_at, updated_at FROM jobs WHERE status = 'running'"
                ).fetchall()
                for job_id, owner, heartbeat, updated in rows:
                    if owner is None:
                        # Legacy row (pre-IMP-2 binary): updated_at is the
                        # heartbeat proxy, with the longer 15-minute grace.
                        # B68 (Block 18): the same R1 future clamp the owned
                        # branch applies to heartbeats — a legacy row stamped
                        # in the future (written while the host clock was
                        # ahead, then corrected) otherwise reads as fresh
                        # indefinitely and the dead job never reconciles.
                        if updated and legacy_cutoff <= str(updated) <= future_cutoff:
                            continue
                    else:
                        # Leave untouched only a job whose owner is
                        # demonstrably alive (Block 4 design rule): a fresh
                        # registry row AND a fresh heartbeat inside the window
                        # (not future-dated — R1). A gracefully shut-down
                        # owner deletes its registry row, so its jobs reconcile
                        # at once; a crashed owner fails both tests once stale.
                        if (owner in live_owners and heartbeat
                                and stale_cutoff <= str(heartbeat) <= future_cutoff):
                            continue
                    now = self._now_iso()
                    cur.execute(
                        "UPDATE jobs SET status = 'paused', last_message = ?, updated_at = ? "
                        "WHERE id = ? AND status = 'running'",
                        ("Owner process ended before this job finished — resumable.", now, int(job_id)),
                    )
                    if cur.rowcount == 1:
                        cur.execute(
                            "INSERT INTO job_messages (job_id, timestamp, agent_name, role, content) "
                            "VALUES (?, ?, ?, ?, ?)",
                            (int(job_id), now, "System", "system",
                             "Owner process ended before this job finished; job auto-paused at startup and is resumable."),
                        )
                conn.commit()
            finally:
                conn.close()
        except Exception as exc:
            try:
                print(f"⚠️ Job reconciliation skipped: {exc}")
            except Exception:
                pass

    def _save_to_memory(self, user_input: str, response: str, input_type: str, success: bool = True):
        """Save interaction to memory."""
        if user_input and response:
            self._recent_chat_history.append({"role": "user", "content": str(user_input)})
            self._recent_chat_history.append({"role": "assistant", "content": str(response)})
            if len(self._recent_chat_history) > 6:
                self._recent_chat_history = self._recent_chat_history[-6:]

        conn = self._db_connect()
        cursor = conn.cursor()
        
        cursor.execute('''
            INSERT INTO conversations (timestamp, user_input, response, input_type, success)
            VALUES (?, ?, ?, ?, ?)
        ''', (
            datetime.now().isoformat(),
            user_input,
            response,
            input_type,
            1 if success else 0
        ))
        
        conn.commit()
        conn.close()
        self._invalidate_memory_cache()

    def save_memory(self, json_path: str = "jarvis_memory.json") -> None:
        """Export memory DB to a JSON file."""
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute("SELECT timestamp, user_input, response, input_type, success FROM conversations ORDER BY id ASC")
        rows = cursor.fetchall()
        conn.close()
        data = []
        for ts, user_input, response, input_type, success in rows:
            data.append({
                "timestamp": ts,
                "user_input": user_input,
                "response": response,
                "input_type": input_type,
                "success": bool(success),
            })
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def load_memory(self, json_path: str = "jarvis_memory.json") -> None:
        """Import memory from JSON into the DB.

        A missing or unreadable import file is non-fatal — this is what the
        UI calls on demand from a button and from import-only helpers, and
        an absent file simply means "nothing to import". Callers can rely on
        this never raising.
        """
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                raw = f.read()
        except (FileNotFoundError, OSError, PermissionError, UnicodeDecodeError):
            # Nothing to import; cache will populate lazily on next read.
            self._invalidate_memory_cache()
            return
        try:
            data = json.loads(raw) if raw.strip() else []
        except json.JSONDecodeError:
            return
        # Accept both list format and legacy dict format
        if isinstance(data, dict):
            data = data.get("memory") or data.get("conversations") or []
        if not isinstance(data, list):
            # Ignore bad formats instead of crashing the UI
            return
        conn = self._db_connect()
        cursor = conn.cursor()
        # Import must be idempotent: re-importing an export (e.g. restoring
        # a backup onto the same machine) must not duplicate the history.
        seen = set(cursor.execute(
            "SELECT timestamp, user_input, response, input_type, success FROM conversations"
        ).fetchall())
        # B64 (Block 14): field values of the wrong JSON type (a list,
        # dict, or oversized int in a hand-edited or foreign backup)
        # must not raise — this method's contract is never-raise, and
        # one hostile row previously aborted the WHOLE import (the
        # seen-set hash raised TypeError on unhashable values; an
        # oversized int raised OverflowError at INSERT; the commit
        # never happened). Coerce every field to text first; str()
        # itself is guarded (a >4300-digit int raises inside str()).
        def _field(value, default=""):
            if isinstance(value, str):
                return value
            if value is None:
                return default
            try:
                return str(value)
            except Exception:
                return default

        for item in data:
            if not isinstance(item, dict):
                # Skip malformed entries instead of crashing the import.
                continue
            row = (
                _field(item.get("timestamp")) or datetime.now().isoformat(),
                _field(item.get("user_input")),
                _field(item.get("response")),
                _field(item.get("input_type")) or "command",
                1 if item.get("success") else 0
            )
            if row in seen:
                continue
            seen.add(row)
            cursor.execute('''
                INSERT INTO conversations (timestamp, user_input, response, input_type, success)
                VALUES (?, ?, ?, ?, ?)
            ''', row)
        conn.commit()
        conn.close()
        self._invalidate_memory_cache()

    def _summarize_memory(self) -> str:
        """Return a short summary of memory contents."""
        with self._cache_lock:
            if (not self._memory_cache_dirty) and (time.time() - self._memory_cache_time < 15):
                return self._memory_summary_cache
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM conversations")
        total = cursor.fetchone()[0]
        cursor.execute("SELECT timestamp, user_input, input_type, success FROM conversations ORDER BY id DESC LIMIT 5")
        recent = cursor.fetchall()
        cursor.execute("SELECT fact_text FROM memories ORDER BY updated_at DESC, id DESC LIMIT 5")
        facts = [row[0] for row in cursor.fetchall()]
        cursor.execute("SELECT issue_text, resolution_text FROM fixes ORDER BY updated_at DESC, id DESC LIMIT 3")
        fixes = cursor.fetchall()
        cursor.execute("SELECT action_key, error_text, success_count FROM recovery_patterns ORDER BY updated_at DESC, id DESC LIMIT 3")
        recoveries = cursor.fetchall()
        cursor.execute("SELECT state_key, state_value FROM machine_state ORDER BY updated_at DESC LIMIT 5")
        machine = cursor.fetchall()
        conn.close()
        # IMP-6 (Block 13): this summary is a VIEW over stored rows
        # (and feeds prompts); the stored data stays verbatim (S6) but
        # every rendered field passes the stored-secret redaction.
        lines = [f"Total interactions: {total}", "Most recent (up to 5):"]
        for ts, user_input, input_type, success in recent:
            status = "ok" if success else "fail"
            lines.append(f"- [{status}] {ts} | {input_type} | {self._redact_stored_secret_values(user_input or '')}")
        if facts:
            lines.append("Saved facts:")
            for fact in facts:
                lines.append(f"- {self._redact_stored_secret_values(fact or '')}")
        if fixes:
            lines.append("Recent fixes:")
            for issue, resolution in fixes:
                lines.append(f"- {self._redact_stored_secret_values(issue or '')} => {self._redact_stored_secret_values(resolution or '')}")
        if recoveries:
            lines.append("Recovery memory:")
            for action_key, error_text, success_count in recoveries:
                lines.append(f"- {action_key}: {self._redact_stored_secret_values(error_text or '')} (successes: {success_count})")
        if machine:
            lines.append("Machine state:")
            for key, value in machine:
                lines.append(f"- {key}: {self._redact_stored_secret_values(value or '')}")
        summary = "\n".join(lines)
        with self._cache_lock:
            self._memory_summary_cache = summary
            self._memory_cache_dirty = False
            self._memory_cache_time = time.time()
        return summary

    def _relevant_memory_context(self, query: str, limit: int = 5, include_fixes: bool = False) -> str:
        stop_words = {
            "the", "and", "a", "an", "in", "on", "at", "to", "for", "of", "with",
            "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
            "do", "does", "did", "can", "could", "would", "should", "will", "shall",
            "this", "that", "these", "those", "what", "which", "who", "whom", "whose",
            "when", "where", "why", "how", "all", "any", "both", "each", "few", "more",
            "most", "other", "some", "such", "no", "nor", "not", "only", "own", "same",
            "so", "than", "too", "very", "just", "now", "tell", "explain", "about",
            "happen", "happened", "happening", "news", "today", "yesterday", "here", "there"
        }
        all_words = re.findall(r"[a-z0-9\u0621-\u064a\u066e-\u06fc]+", self._normalize_digits((query or "").lower()))
        terms = [term for term in all_words if len(term) >= 3 and term not in stop_words][:6]
        lines = []

        if terms:
            conn = self._db_connect()
            cursor = conn.cursor()

            clauses = " OR ".join(["fact_text LIKE ?"] * len(terms))
            cursor.execute(
                f"SELECT fact_text FROM memories WHERE {clauses} ORDER BY updated_at DESC, id DESC LIMIT ?",
                tuple([f"%{term}%" for term in terms] + [int(limit)])
            )
            facts = [row[0] for row in cursor.fetchall()]

            fixes = []
            recoveries = []
            if include_fixes:
                clauses_fixes = " OR ".join(["issue_text LIKE ?"] * len(terms))
                cursor.execute(
                    f"SELECT issue_text, resolution_text FROM fixes WHERE {clauses_fixes} ORDER BY updated_at DESC, id DESC LIMIT ?",
                    tuple([f"%{term}%" for term in terms] + [int(limit)])
                )
                fixes = [(row[0], row[1]) for row in cursor.fetchall()]

                clauses_rec = " OR ".join(["error_text LIKE ? OR action_key LIKE ?"] * len(terms))
                args: List[Any] = []
                for term in terms:
                    args.extend([f"%{term}%", f"%{term}%"])
                args.append(int(limit))
                cursor.execute(
                    f"SELECT action_key, error_text, success_count FROM recovery_patterns WHERE {clauses_rec} ORDER BY success_count DESC, updated_at DESC LIMIT ?",
                    tuple(args)
                )
                recoveries = [(row[0], row[1], int(row[2] or 0)) for row in cursor.fetchall()]

            conn.close()

            # IMP-6 (Block 13): same view-side redaction as the
            # memory summary - this context is rendered into prompts,
            # so stored secret values must not ride along.
            if facts:
                lines.append("Saved facts:")
                for fact in facts[:limit]:
                    lines.append(f"- {self._redact_stored_secret_values(fact or '')}")
            if fixes:
                lines.append("Past fixes:")
                for issue, resolution in fixes[:limit]:
                    lines.append(f"- {self._redact_stored_secret_values(issue or '')} => {self._redact_stored_secret_values(resolution or '')}")
            if recoveries:
                lines.append("Past recoveries:")
                for action_key, error_text, success_count in recoveries[:limit]:
                    lines.append(f"- {action_key}: {self._redact_stored_secret_values(error_text or '')} (successes: {success_count})")

        return "\n".join(lines) if lines else ""

    # --- IMP-3 (Block 12): config-gated SQLite durability ------------------
    # execution.db_durability selects the pragmas applied at every connect:
    #   "balanced" (default) -> WAL journal + synchronous NORMAL
    #   "safe"               -> DELETE journal + synchronous FULL
    #                           (the pre-IMP-3 old-variant behaviour)
    #   "fast"               -> MEMORY journal + synchronous OFF
    #                           (the pre-IMP-3 new-variant behaviour)
    _DB_DURABILITY_PRAGMAS = {
        "safe": ("DELETE", "FULL"),
        "balanced": ("WAL", "NORMAL"),
        "fast": ("MEMORY", "OFF"),
    }

    def _db_durability_mode(self) -> str:
        raw = ""
        try:
            cfg = getattr(self, "execution_config", None) or {}
            raw = str(cfg.get("db_durability", "") or "").strip().lower()
        except Exception:
            raw = ""
        if raw in self._DB_DURABILITY_PRAGMAS:
            return raw
        if raw and not getattr(self, "_db_durability_warned", False):
            self._db_durability_warned = True
            print(f"\u26a0\ufe0f Unknown execution.db_durability value {raw!r}; falling back to 'balanced'.")
        return "balanced"

    def _apply_db_durability(self, conn) -> None:
        _journal, _sync = self._DB_DURABILITY_PRAGMAS[self._db_durability_mode()]
        try:
            conn.execute(f"PRAGMA journal_mode={_journal};")
        except Exception:
            pass
        try:
            conn.execute(f"PRAGMA synchronous={_sync};")
        except Exception:
            pass

    def _db_connect(self):
        conn = sqlite3.connect(self.memory_db, timeout=30.0)
        conn.execute("PRAGMA busy_timeout = 30000")
        self._apply_db_durability(conn)
        return conn

    def _invalidate_memory_cache(self) -> None:
        with self._cache_lock:
            self._memory_cache_dirty = True
            self._memory_cache_time = 0.0

    def _is_admin(self) -> bool:
        if os.name != "nt":
            return False
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False

    def _looks_like_permission_error(self, text: str) -> bool:
        lower = (text or "").lower()
        patterns = [
            "access is denied",
            "is denied",
            "requested operation requires elevation",
            "requires elevation",
            "administrator privileges",
            "permission denied",
            "run as administrator",
            "system error 5",
            "winerror 740",
            "unauthorizedaccessexception",
        ]
        return any(pattern in lower for pattern in patterns)

    def _set_machine_state(self, key: str, value: Any) -> None:
        state_key = re.sub(r"[^a-z0-9_.-]+", "_", (key or "").strip().lower())
        if not state_key:
            return
        state_value = str(value)
        now = self._now_iso()
        try:
            conn = self._db_connect()
            try:
                cursor = conn.cursor()
                cursor.execute(
                    '''
                    INSERT INTO machine_state (state_key, state_value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(state_key) DO UPDATE SET
                        state_value = excluded.state_value,
                        updated_at = excluded.updated_at
                    ''',
                    (state_key, state_value, now)
                )
                conn.commit()
            finally:
                # B71 (Block 18): close on EVERY path — a connection
                # left open by an exception here keeps its transaction
                # (and the write lock) alive in a traceback reference
                # cycle until the cyclic GC runs, stalling the next
                # writer for the full 30 s busy_timeout.
                conn.close()
        except (sqlite3.DatabaseError, UnicodeDecodeError) as exc:
            # B70 (Block 18): machine state is a convenience cache; a
            # corrupt page in its table must not crash startup (this
            # runs from __init__ via _refresh_machine_state, outside
            # _init_memory's B8 quarantine umbrella).
            print(f"⚠️ Machine state write skipped: {exc}")
            return
        with self._cache_lock:
            self._machine_state_cache[state_key] = state_value
        self._invalidate_memory_cache()

    def _load_machine_state(self) -> Dict[str, str]:
        with self._cache_lock:
            if self._machine_state_cache:
                return dict(self._machine_state_cache)
        try:
            conn = self._db_connect()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT state_key, state_value FROM machine_state")
                rows = {row[0]: row[1] for row in cursor.fetchall()}
            finally:
                conn.close()  # B71: close on every path (see _set_machine_state)
        except (sqlite3.DatabaseError, UnicodeDecodeError) as exc:
            # B70 (Block 18): __init__ calls this right after
            # _init_memory; a corrupt machine_state page (malformed /
            # undecodable stored value) raised straight out of the
            # constructor, bypassing B8's quarantine entirely. Machine
            # state is a cache — degrade to empty, like the other
            # best-effort startup readers.
            print(f"⚠️ Machine state unavailable: {exc}")
            return {}
        with self._cache_lock:
            self._machine_state_cache = dict(rows)
        return rows

    def _refresh_machine_state(self) -> None:
        state = {
            "screen_width": self.screen_width,
            "screen_height": self.screen_height,
            "download_dir": self.download_dir,
            "ai_provider": self.ai_provider,
            "ai_model": self.ai_model,
            "browser_target": self.browser_launch_target,
            "ocr_provider": self.ocr_provider,
            "is_admin": self._is_admin(),
            "telephony_provider": self.telephony_provider or "disabled",
            "telephony_enabled": self.telephony_enabled,
        }
        for key, value in state.items():
            self._set_machine_state(key, value)

    def _issue_key(self, text: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", (text or "").strip().lower()).strip()

    def _remember_fix(self, issue_text: str, resolution_text: str) -> None:
        issue = re.sub(r"\s+", " ", (issue_text or "").strip())
        resolution = re.sub(r"\s+", " ", (resolution_text or "").strip())
        if not issue or not resolution:
            return
        key = self._issue_key(issue)
        now = self._now_iso()
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            '''
            INSERT INTO fixes (created_at, updated_at, issue_key, issue_text, resolution_text, success_count)
            VALUES (?, ?, ?, ?, ?, 1)
            ON CONFLICT(issue_key) DO UPDATE SET
                updated_at = excluded.updated_at,
                resolution_text = excluded.resolution_text,
                success_count = fixes.success_count + 1
            ''',
            (now, now, key, issue, resolution)
        )
        conn.commit()
        conn.close()
        self._invalidate_memory_cache()

    # Arabic-Indic (U+0660-U+0669) and Extended Arabic-Indic
    # (U+06F0-U+06F9) digits, normalised to ASCII wherever the English
    # paths expect digits (IMP-5, Block 13). The translation is
    # one-char-to-one-char, so match offsets stay valid for the
    # original string.
    _ARABIC_DIGIT_TRANSLATION = str.maketrans(
        "".join(chr(c) for c in range(0x660, 0x66A)) + "".join(chr(c) for c in range(0x6F0, 0x6FA)),
        "0123456789" * 2,
    )

    def _normalize_digits(self, text: str) -> str:
        return (text or "").translate(self._ARABIC_DIGIT_TRANSLATION)

    def _error_key(self, text: str) -> str:
        # IMP-5 (Block 13): Arabic letters are kept (previously every
        # non-[a-z] character was stripped, so an Arabic-only error
        # normalised to an EMPTY key and recovery learning was inert
        # for Arabic errors - the B47 note). Arabic-Indic digits are
        # normalised to ASCII first so the digit/hex collapsing treats
        # them exactly like ASCII digits. English behaviour is
        # unchanged: for pure-ASCII input every step is identical.
        cleaned = self._normalize_digits((text or "").lower())
        cleaned = re.sub(r"\b[0-9a-f]{6,}\b", " ", cleaned)
        cleaned = re.sub(r"\d+", " ", cleaned)
        cleaned = re.sub(r"[^a-z\u0621-\u064a\u066e-\u06fc]+", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned[:120]

    def _redact_secret_values(self, payload):
        """Deep-copy a JSON-able payload with stored secret values replaced
        by [REDACTED]. Plan artefacts (job stage plans, recovery patterns)
        persist long-term and are re-served later; a step param carrying a
        credential must not defeat the secrets table's encrypted-only
        storage (SPEC S8) — the audit path already scrubs step params for
        the same reason. Ordinary text is returned unchanged."""
        try:
            values = self._all_secret_values()
            if not values:
                return payload

            def scrub(node):
                if isinstance(node, str):
                    for _val in values:
                        if _val in node:
                            node = node.replace(_val, "[REDACTED]")
                    return node
                if isinstance(node, dict):
                    return {k: scrub(v) for k, v in node.items()}
                if isinstance(node, (list, tuple)):
                    return [scrub(v) for v in node]
                return node

            return scrub(payload)
        except Exception:
            return payload

    def _remember_recovery_pattern(self, action: str, error: str, recovery_plan: List[Dict[str, Any]], success: bool) -> None:
        if not self.remember_recoveries:
            return
        action_key = re.sub(r"[^a-z0-9_:-]+", "_", str(action or "").strip().lower()).strip("_")
        error_key = self._error_key(error)
        if not action_key or not error_key or not isinstance(recovery_plan, list) or not recovery_plan:
            return
        now = self._now_iso()
        try:
            payload = json.dumps(self._redact_secret_values(recovery_plan))
        except (TypeError, ValueError):
            # A plan that cannot be serialised (exotic param values from a
            # hand-built caller) must not raise into _run_plan's recovery
            # loop - skip storing it, like any other unusable pattern.
            return
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            '''
            INSERT INTO recovery_patterns (
                created_at, updated_at, action_key, error_key, error_text, recovery_json,
                success_count, failure_count, last_result
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(action_key, error_key) DO UPDATE SET
                updated_at = excluded.updated_at,
                error_text = excluded.error_text,
                recovery_json = CASE WHEN excluded.success_count > 0 THEN excluded.recovery_json ELSE recovery_patterns.recovery_json END,
                success_count = recovery_patterns.success_count + ?,
                failure_count = recovery_patterns.failure_count + ?,
                last_result = excluded.last_result
            ''',
            (
                now,
                now,
                action_key,
                error_key,
                (self._redact_secret_values(error or ""))[:500],
                payload,
                1 if success else 0,
                0 if success else 1,
                "success" if success else "failure",
                1 if success else 0,
                0 if success else 1,
            )
        )
        conn.commit()
        conn.close()
        self._evict_recovery_patterns(action_key, error_key)
        self._invalidate_memory_cache()

    # IMP-7 (Block 13): recovery-pattern cap + aging (approved
    # decision 7). Config: execution.recovery_pattern_max (default
    # 500, floor 10) and execution.recovery_pattern_max_age_days
    # (default 90, floor 1); invalid values fall back to the defaults.
    # Eviction runs after each remember: rows unused for longer than
    # the age limit go first; then, while the table exceeds the cap,
    # never-successful rows (never served - lookup requires
    # success_count > 0), then the least-recently-successful (lowest
    # success_count, oldest updated_at). A pattern is never evicted
    # mid-use: the just-written row and any pattern this process
    # served within the last 10 minutes (see _lookup_recovery_pattern)
    # are exempt. No schema change, so existing tables need no
    # migration. Eviction failure must never break remembering, so
    # the whole pass is best-effort.
    def _recovery_pattern_limits(self) -> Tuple[int, int]:
        max_rows, max_age_days = 500, 90
        try:
            cfg = getattr(self, "execution_config", None) or {}
            max_rows = _coerce_int(cfg.get("recovery_pattern_max", max_rows), max_rows)
            max_age_days = _coerce_int(cfg.get("recovery_pattern_max_age_days", max_age_days), max_age_days)
        except Exception:
            max_rows, max_age_days = 500, 90
        return max(10, int(max_rows)), max(1, int(max_age_days))

    def _evict_recovery_patterns(self, keep_action_key: str = "", keep_error_key: str = "") -> None:
        try:
            max_rows, max_age_days = self._recovery_pattern_limits()
            now = datetime.now()
            cutoff = (now - timedelta(days=max_age_days)).isoformat()
            in_use = set()
            try:
                in_use = {
                    _k for _k, _ts in (getattr(self, "_recovery_in_use", None) or {}).items()
                    if (now.timestamp() - _ts) < 600
                }
            except Exception:
                in_use = set()
            conn = self._db_connect()
            try:
                cursor = conn.cursor()
                rows = cursor.execute(
                    "SELECT id, action_key, error_key, updated_at, success_count FROM recovery_patterns"
                ).fetchall()
                total = len(rows)
                victims = []
                for row_id, akey, ekey, updated_at, _successes in rows:
                    if (akey, ekey) == (keep_action_key, keep_error_key):
                        continue
                    if (akey, ekey) in in_use:
                        continue
                    if str(updated_at or "") < cutoff:
                        victims.append(row_id)
                if victims:
                    cursor.executemany("DELETE FROM recovery_patterns WHERE id = ?", [(v,) for v in victims])
                    total -= len(victims)
                if total > max_rows:
                    victim_set = set(victims)
                    remaining = [
                        (r[0], r[3], r[4]) for r in rows
                        if r[0] not in victim_set
                        and (r[1], r[2]) != (keep_action_key, keep_error_key)
                        and (r[1], r[2]) not in in_use
                    ]
                    remaining.sort(key=lambda r: (0 if (r[2] or 0) == 0 else 1, r[2] or 0, str(r[1] or "")))
                    excess = total - max_rows
                    extra = [r[0] for r in remaining[:excess]]
                    if extra:
                        cursor.executemany("DELETE FROM recovery_patterns WHERE id = ?", [(v,) for v in extra])
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass

    def _lookup_recovery_pattern(self, action: str, error: str) -> Tuple[List[Dict[str, Any]], str]:
        action_key = re.sub(r"[^a-z0-9_:-]+", "_", str(action or "").strip().lower()).strip("_")
        error_key = self._error_key(error)
        if not action_key or not error_key:
            return [], ""
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            '''
            SELECT recovery_json, success_count, failure_count, error_text
            FROM recovery_patterns
            WHERE action_key = ? AND error_key = ? AND success_count > 0
            ORDER BY success_count DESC, updated_at DESC
            LIMIT 1
            ''',
            (action_key, error_key)
        )
        row = cursor.fetchone()
        conn.close()
        if not row:
            return [], ""
        try:
            steps = json.loads(row[0]) if row[0] else []
        except Exception:
            steps = []
        if not isinstance(steps, list) or not steps:
            return [], ""
        # A stored pattern is served only when every step is executable in
        # shape: a dict with a non-empty string action and dict params.
        # Legacy or hand-corrupted rows failing this are treated as no
        # match, so recall degrades to heuristics instead of serving junk.
        for _step in steps:
            if not isinstance(_step, dict):
                return [], ""
            if not isinstance(_step.get("action"), str) or not _step.get("action").strip():
                return [], ""
            for _pk in ("params", "parameters"):
                if _pk in _step and not isinstance(_step[_pk], dict):
                    return [], ""
        note = f"Past recovery matched ({_display_text(row[3], 120)}) with success_count={row[1]} failure_count={row[2]}"
        # IMP-7: mark the served pattern as in-use so the eviction
        # pass in _remember_recovery_pattern cannot evict it while a
        # plan built from it may still be executing.
        try:
            if not hasattr(self, "_recovery_in_use"):
                self._recovery_in_use = {}
            self._recovery_in_use[(action_key, error_key)] = time.time()
        except Exception:
            pass
        return steps, note

    def _discover_chrome_path(self) -> str:
        candidates = [
            os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Google", "Chrome", "Application", "chrome.exe"),
            os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
        ]
        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                return candidate
        return ""

    def _looks_like_phone_number(self, value: str) -> bool:
        digits = re.sub(r"\D", "", (value or "").strip())
        return len(digits) >= 7

    def _normalize_whatsapp_phone(self, value: str) -> str:
        # B85: callers can hand us an int (LLM plan param / numeric
        # config value); (value or "") kept the int and .strip() raised.
        text = ("" if value is None else str(value)).strip()
        if not text:
            return ""
        plus = text.startswith("+")
        digits = re.sub(r"\D", "", text)
        if len(digits) < 7:
            return ""
        return f"+{digits}" if plus else digits

    def _duckduckgo_whatsapp_number_lookup(self, target: str, timeout: int = 12) -> Optional[Dict[str, str]]:
        query = re.sub(r"\s+", " ", (target or "").strip())
        if not query:
            return None
        search_query = f'{query} whatsapp number'
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
        }
        try:
            response = requests.get(
                "https://duckduckgo.com/html/",
                params={"q": search_query},
                headers=headers,
                timeout=max(5, int(timeout)),
            )
            if response.status_code != 200:
                return None
            body = response.text
            urls: List[str] = []
            urls.extend(unquote(match.group(1)) for match in re.finditer(r"uddg=([^&\"']+)", body))
            urls.extend(match.group(0) for match in re.finditer(r"https?://(?:wa\.me|api\.whatsapp\.com/send)[^\"'<> ]+", body, flags=re.I))
            for url_value in urls:
                phone = self._normalize_whatsapp_phone(url_value)
                if phone:
                    return {"number": phone, "source_url": url_value, "query": search_query}
            for raw_phone in re.findall(r"(?:\+\d[\d\s().-]{6,}\d)", re.sub(r"<[^>]+>", " ", body)):
                phone = self._normalize_whatsapp_phone(raw_phone)
                if phone:
                    return {"number": phone, "source_url": "", "query": search_query}
        except Exception:
            return None
        return None

    def _build_whatsapp_chat_url(self, target: str, message: str = "") -> str:
        phone = self._normalize_whatsapp_phone(target)
        if phone:
            clean_phone = phone.lstrip("+")
            base = f"{self.whatsapp_web_url.rstrip('/')}/send?phone={requests.utils.quote(clean_phone)}"
            if message:
                base += "&text=" + requests.utils.quote(message)
            return base
        return self.whatsapp_web_url

    def _find_named_button(self, window_hint: str, names: List[str], timeout: int = 8) -> bool:
        wanted_window = (window_hint or "").strip().lower()
        label_candidates = [(name or "").strip().lower() for name in names if (name or "").strip()]
        end = time.time() + max(1, int(timeout))
        while time.time() < end:
            if self._should_stop():
                return False
            try:
                import uiautomation as auto  # type: ignore
                root = auto.GetRootControl()
                for win in root.GetChildren():
                    title = (getattr(win, "Name", "") or "").strip().lower()
                    if wanted_window and wanted_window not in title:
                        continue
                    try:
                        win.SetFocus()
                    except Exception:
                        pass
                    for ctrl in self._uia_collect_controls(win):
                        ctype = (getattr(ctrl, "ControlTypeName", "") or "").strip()
                        name = (getattr(ctrl, "Name", "") or "").strip().lower()
                        if ctype != "ButtonControl" or not name:
                            continue
                        if any(candidate in name for candidate in label_candidates):
                            try:
                                ctrl.Click()
                            except Exception:
                                try:
                                    ctrl.Invoke()
                                except Exception:
                                    continue
                            return True
            except Exception:
                pass
            time.sleep(0.35)
        return False

    def _place_whatsapp_call(self, target: str, say: str = "", topic: str = "") -> Dict[str, Any]:
        requested_target = re.sub(r"\s+", " ", (target or "").strip())
        if not requested_target:
            return {"success": False, "error": "Missing WhatsApp target."}

        resolved_target = requested_target
        discovery = None
        if not self._looks_like_phone_number(resolved_target) and self.whatsapp_search_number_first:
            discovery = self._duckduckgo_whatsapp_number_lookup(resolved_target)
            if discovery and discovery.get("number"):
                resolved_target = discovery["number"]

        app_path = self._discover_windows_app_path("whatsapp", "WhatsApp.exe")
        used_mode = self.whatsapp_mode if self.whatsapp_mode in {"app", "web"} else "web"
        if used_mode == "app" and not app_path:
            used_mode = "web"

        open_result: Dict[str, Any]
        if used_mode == "app" and app_path:
            url = self._build_whatsapp_chat_url(resolved_target, say or "")
            open_result = self._open_url_system(url)
            if not open_result.get("success"):
                open_result = self._launch_local_app("whatsapp")
        else:
            if not self._looks_like_phone_number(resolved_target):
                search_query = f"{requested_target} whatsapp number"
                search_url = "https://www.google.com/search?q=" + requests.utils.quote(search_query)
                opened = self._open_browser_url(search_url)
                if opened.get("success"):
                    return {
                        "success": False,
                        "requires_user": True,
                        "message": f"Opened Chrome search results for {requested_target} to find a WhatsApp number.",
                        "provider": "whatsapp",
                    }
                return {"success": False, "error": f"Could not search for a WhatsApp number for {requested_target}."}
            url = self._build_whatsapp_chat_url(resolved_target, say or "")
            open_result = self._open_browser_url(url)

        if not open_result.get("success"):
            return {"success": False, "error": open_result.get("error") or f"Could not open WhatsApp for {requested_target}."}

        window_result = self._wait_for_window("WhatsApp", timeout=25)
        if not window_result.get("success"):
            return {
                "success": False,
                "error": "WhatsApp opened, but I could not focus a WhatsApp window to place the call.",
                "provider": "whatsapp",
            }

        clicked = self._find_named_button(
            "whatsapp",
            names=["audio call", "voice call", "start voice call", "start call", "call"],
            timeout=8,
        )
        if not clicked:
            return {
                "success": False,
                "requires_user": True,
                "message": f"Opened WhatsApp for {resolved_target}, but I could not confirm the audio-call button on this UI.",
                "provider": "whatsapp",
            }

        call_sid = f"whatsapp:{int(time.time())}"
        self._remember_telephony_call(call_sid, resolved_target, "in-progress", "Started WhatsApp call workflow")
        self._set_machine_state("last_call_provider", "whatsapp")
        if self.whatsapp_auto_support_mode:
            self._set_support_mode(True, topic or requested_target)
        message = f"Started a WhatsApp call to {resolved_target}."
        if discovery and discovery.get("number"):
            message += f" Found the WhatsApp number automatically for {requested_target}."
        return {
            "success": True,
            "message": message,
            "call_sid": call_sid,
            "status": "in-progress",
            "to": resolved_target,
            "provider": "whatsapp",
            "support_mode": self.support_mode_active,
        }

    def _place_call(
        self,
        target: str,
        say: str = "",
        from_number: str = "",
        send_digits: str = "",
        record: bool = False,
        timeout: int = 30,
        machine_detection: bool = False,
        status_callback: str = "",
        provider: str = "",
        topic: str = "",
    ) -> Dict[str, Any]:
        preferred_provider = (provider or "").strip().lower()
        if preferred_provider in {"whatsapp", "wa"} or (not preferred_provider and self.whatsapp_preferred_for_calls):
            whatsapp_result = self._place_whatsapp_call(target, say=say, topic=topic)
            if whatsapp_result.get("success") or preferred_provider in {"whatsapp", "wa"}:
                return whatsapp_result
            if not self._looks_like_phone_number(target):
                return whatsapp_result
        return self._place_phone_call(
            target,
            say=say,
            from_number=from_number,
            send_digits=send_digits,
            record=record,
            timeout=timeout,
            machine_detection=machine_detection,
            status_callback=status_callback,
        )

    def _end_whatsapp_call(self) -> Dict[str, Any]:
        clicked = self._find_named_button(
            "whatsapp",
            names=["end call", "hang up", "end voice call", "leave call"],
            timeout=4,
        )
        if clicked:
            self._set_machine_state("last_call_status", "completed")
            self._set_machine_state("last_call_note", "Ended WhatsApp call")
            self._set_machine_state("last_call_provider", "whatsapp")
            return {"success": True, "message": "Ended WhatsApp call.", "status": "completed"}
        return {"success": False, "error": "Could not find the WhatsApp hang-up control."}

    def _window_hint_for_app(self, app_name: str) -> str:
        key = (app_name or "").strip().lower()
        hints = {
            "notepad": "Notepad",
            "steam": "Steam",
            "settings": "Settings",
            "chrome": "Chrome",
            "edge": "Edge",
            "firefox": "Firefox",
            "calculator": "Calculator",
            "calc": "Calculator",
            "explorer": "File Explorer",
            "file explorer": "File Explorer",
        }
        return hints.get(key, "")

    def _focus_window_by_title(self, title_substring: str, timeout: float = 5.0) -> bool:
        wanted = re.sub(r"\s+", " ", (title_substring or "").strip()).lower()
        if not wanted:
            return False
        try:
            import pygetwindow as gw
        except Exception:
            return False

        end = time.time() + max(0.5, float(timeout))
        while time.time() < end:
            try:
                windows = self._windows_matching_title(wanted, gw)
                if windows:
                    self._activate_window_handle(windows[0])
                    try:
                        active = gw.getActiveWindow()
                        active_title = re.sub(r"\s+", " ", (getattr(active, "title", "") or "").strip()).lower()
                        if active_title and wanted in active_title:
                            self._last_window_hint = (getattr(active, "title", "") or getattr(windows[0], "title", "") or title_substring).strip() or title_substring
                            return True
                    except Exception:
                        pass
            except Exception:
                pass
            time.sleep(0.2)
        return False

    def _windows_matching_title(self, wanted: str, gw_module=None) -> List[Any]:
        lowered = re.sub(r"\s+", " ", (wanted or "").strip()).lower()
        if not lowered:
            return []
        gw = gw_module
        if gw is None:
            try:
                import pygetwindow as gw  # type: ignore
            except Exception:
                return []
        matches: List[Any] = []
        try:
            active_hwnd = 0
            try:
                active = gw.getActiveWindow()
                active_hwnd = int(getattr(active, "_hWnd", 0) or 0) if active else 0
            except Exception:
                active_hwnd = 0
            for win in gw.getAllWindows():
                try:
                    title = re.sub(r"\s+", " ", (win.title or "").strip())
                except Exception:
                    title = ""
                if title and lowered in title.lower():
                    matches.append(win)
        except Exception:
            return []
        try:
            matches.sort(
                key=lambda win: (
                    0 if int(getattr(win, "_hWnd", 0) or 0) == active_hwnd else 1,
                    0 if not getattr(win, "isMinimized", False) else 1,
                    0 if lowered == re.sub(r"\s+", " ", (getattr(win, "title", "") or "").strip()).lower() else 1,
                )
            )
        except Exception:
            pass
        return matches

    def _activate_window_handle(self, win: Any) -> bool:
        hwnd = 0
        try:
            if getattr(win, "isMinimized", False):
                win.restore()
        except Exception:
            pass
        try:
            win.activate()
        except Exception:
            pass
        try:
            hwnd = int(getattr(win, "_hWnd", 0) or getattr(win, "_hWnd", 0) or 0)
            if hwnd:
                user32 = ctypes.windll.user32
                kernel32 = ctypes.windll.kernel32
                foreground_hwnd = user32.GetForegroundWindow()
                target_thread = user32.GetWindowThreadProcessId(hwnd, None)
                foreground_thread = user32.GetWindowThreadProcessId(foreground_hwnd, None) if foreground_hwnd else 0
                current_thread = kernel32.GetCurrentThreadId()
                attached = False
                try:
                    if foreground_thread and target_thread and foreground_thread != current_thread:
                        user32.AttachThreadInput(foreground_thread, current_thread, True)
                        attached = True
                    if target_thread and target_thread != current_thread:
                        user32.AttachThreadInput(target_thread, current_thread, True)
                        attached = True
                except Exception:
                    attached = False
                try:
                    user32.ShowWindow(hwnd, 9)
                    user32.BringWindowToTop(hwnd)
                    user32.keybd_event(0x12, 0, 0, 0)
                    user32.keybd_event(0x12, 0, 0x0002, 0)
                    try:
                        user32.SwitchToThisWindow(hwnd, True)
                    except Exception:
                        pass
                    user32.SetForegroundWindow(hwnd)
                    user32.SetActiveWindow(hwnd)
                    user32.SetFocus(hwnd)
                finally:
                    try:
                        if foreground_thread and attached:
                            user32.AttachThreadInput(foreground_thread, current_thread, False)
                        if target_thread and target_thread != current_thread:
                            user32.AttachThreadInput(target_thread, current_thread, False)
                    except Exception:
                        pass
        except Exception:
            pass
        if hwnd:
            try:
                import pygetwindow as gw  # type: ignore
                title = re.sub(r"\s+", " ", (getattr(win, "title", "") or "").strip())
                if title:
                    for _ in range(8):
                        active = gw.getActiveWindow()
                        active_title = re.sub(r"\s+", " ", (getattr(active, "title", "") or "").strip()).lower()
                        if title.lower() in active_title:
                            break
                        time.sleep(0.08)
            except Exception:
                pass
        return True

    def _discover_windows_app_path(self, app_name: str, exe_name: str = "") -> str:
        key = (app_name or "").strip().lower()
        exe = (exe_name or "").strip()
        candidates: List[str] = []

        if exe and shutil.which(exe):
            return shutil.which(exe) or ""

        if key in {"steam"} or exe.lower() == "steam.exe":
            candidates.extend([
                os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Steam", "steam.exe"),
                os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Steam", "steam.exe"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Steam", "steam.exe"),
            ])
        if key in {"chrome"} or exe.lower() == "chrome.exe":
            chrome_path = self._discover_chrome_path()
            if chrome_path:
                candidates.append(chrome_path)
        if key in {"firefox"} or exe.lower() == "firefox.exe":
            candidates.extend([
                os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Mozilla Firefox", "firefox.exe"),
                os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Mozilla Firefox", "firefox.exe"),
            ])
        if key in {"edge"} or exe.lower() == "msedge.exe":
            candidates.extend([
                os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Microsoft", "Edge", "Application", "msedge.exe"),
            ])
        if key in {"whatsapp"} or exe.lower() == "whatsapp.exe":
            candidates.extend([
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "WhatsApp", "WhatsApp.exe"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "WhatsApp", "WhatsApp.exe"),
            ])
        if key in {"notepad"} or exe.lower() == "notepad.exe":
            candidates.append(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "notepad.exe"))
        if key in {"calculator", "calc"} or exe.lower() == "calc.exe":
            candidates.append(os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "calc.exe"))

        try:
            import winreg  # type: ignore

            registry_names = []
            if exe:
                registry_names.append(exe)
            if key and key.endswith(".exe"):
                registry_names.append(key)
            elif key:
                registry_names.append(f"{key}.exe")
            for reg_name in registry_names:
                for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                    try:
                        with winreg.OpenKey(hive, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{reg_name}") as reg_key:
                            reg_path, _ = winreg.QueryValueEx(reg_key, None)
                            if reg_path and os.path.exists(reg_path):
                                return reg_path
                    except Exception:
                        pass
        except Exception:
            pass

        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                return candidate
        return ""

    def _now_iso(self) -> str:
        return datetime.now().isoformat()

    def _create_job(self, goal: str, title: str, mode: str = "task_runner", context: Optional[Dict[str, Any]] = None) -> int:
        conn = self._db_connect()
        cursor = conn.cursor()
        now = self._now_iso()
        cursor.execute(
            '''
            INSERT INTO jobs (created_at, updated_at, title, goal, mode, status, current_stage, total_stages, context_json, last_message)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (now, now, title, goal, mode, "queued", 0, 0, json.dumps(self._redact_secret_values(context if isinstance(context, dict) else {})), "")
        )
        job_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return int(job_id)

    def _update_job(
        self,
        job_id: int,
        *,
        status: Optional[str] = None,
        current_stage: Optional[int] = None,
        total_stages: Optional[int] = None,
        context: Optional[Dict[str, Any]] = None,
        last_message: Optional[str] = None,
        title: Optional[str] = None,
    ) -> None:
        fields = []
        values: List[Any] = []
        if status is not None:
            fields.append("status = ?")
            values.append(status)
        if current_stage is not None:
            fields.append("current_stage = ?")
            values.append(int(current_stage))
        if total_stages is not None:
            fields.append("total_stages = ?")
            values.append(int(total_stages))
        if context is not None:
            fields.append("context_json = ?")
            values.append(json.dumps(self._redact_secret_values(context if isinstance(context, dict) else {})))
        if last_message is not None:
            fields.append("last_message = ?")
            values.append(self._redact_secret_values(last_message))
        if title is not None:
            fields.append("title = ?")
            values.append(title)
        fields.append("updated_at = ?")
        values.append(self._now_iso())
        values.append(int(job_id))

        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(f"UPDATE jobs SET {', '.join(fields)} WHERE id = ?", values)
        conn.commit()
        conn.close()

    def _record_job_message(self, job_id: int, agent_name: str, role: str, content: str) -> None:
        text = self._redact_secret_values((content or "").strip())
        if not text:
            return
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            '''
            INSERT INTO job_messages (job_id, timestamp, agent_name, role, content)
            VALUES (?, ?, ?, ?, ?)
            ''',
            (int(job_id), self._now_iso(), agent_name.strip() or "Agent", role.strip() or "note", text)
        )
        conn.commit()
        conn.close()

    def _save_job_stage(
        self,
        job_id: int,
        stage_index: int,
        stage: Dict[str, Any],
        *,
        status: str,
        plan: Optional[Dict[str, Any]] = None,
        result: Optional[Dict[str, Any]] = None,
    ) -> None:
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            '''
            INSERT INTO job_steps (
                job_id, step_index, name, owner, status, objective, verification, plan_json, result_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id, step_index) DO UPDATE SET
                name = excluded.name,
                owner = excluded.owner,
                status = excluded.status,
                objective = excluded.objective,
                verification = excluded.verification,
                plan_json = excluded.plan_json,
                result_json = excluded.result_json,
                updated_at = excluded.updated_at
            ''',
            (
                int(job_id),
                int(stage_index),
                stage.get("name", f"Stage {stage_index + 1}"),
                stage.get("owner", "Executor"),
                status,
                stage.get("objective", ""),
                stage.get("verification", ""),
                json.dumps(self._redact_secret_values(plan)) if plan is not None else None,
                json.dumps(self._redact_secret_values(result)) if result is not None else None,
                self._now_iso(),
            )
        )
        conn.commit()
        conn.close()
        # IMP-2: stage transitions are heartbeat points.
        self._heartbeat_job(job_id)

    def _load_job(self, job_id: int) -> Optional[Dict[str, Any]]:
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            '''
            SELECT id, created_at, updated_at, title, goal, mode, status, current_stage, total_stages, context_json, last_message
            FROM jobs
            WHERE id = ?
            ''',
            (int(job_id),)
        )
        row = cursor.fetchone()
        if not row:
            conn.close()
            return None

        cursor.execute(
            '''
            SELECT step_index, name, owner, status, objective, verification, plan_json, result_json, updated_at
            FROM job_steps
            WHERE job_id = ?
            ORDER BY step_index ASC
            ''',
            (int(job_id),)
        )
        step_rows = cursor.fetchall()
        cursor.execute(
            '''
            SELECT timestamp, agent_name, role, content
            FROM job_messages
            WHERE job_id = ?
            ORDER BY id ASC
            ''',
            (int(job_id),)
        )
        message_rows = cursor.fetchall()
        conn.close()

        try:
            context = json.loads(row[9] or "{}")
        except Exception:
            context = {}
        if not isinstance(context, dict):
            context = {}
        steps = []
        for step_index, name, owner, status, objective, verification, plan_json, result_json, updated_at in step_rows:
            try:
                plan_data = json.loads(plan_json) if plan_json else None
            except Exception:
                plan_data = None
            try:
                result_data = json.loads(result_json) if result_json else None
            except Exception:
                result_data = None
            steps.append({
                "step_index": step_index,
                "name": name,
                "owner": owner,
                "status": status,
                "objective": objective,
                "verification": verification,
                "plan": plan_data,
                "result": result_data,
                "updated_at": updated_at,
            })
        messages = [
            {"timestamp": ts, "agent_name": agent_name, "role": role, "content": content}
            for ts, agent_name, role, content in message_rows
        ]
        return {
            "id": row[0],
            "created_at": row[1],
            "updated_at": row[2],
            "title": row[3],
            "goal": row[4],
            "mode": row[5],
            "status": row[6],
            "current_stage": row[7],
            "total_stages": row[8],
            "context": context,
            "last_message": row[10],
            "steps": steps,
            "messages": messages,
        }

    def _find_latest_job_id(self, statuses: Optional[List[str]] = None) -> Optional[int]:
        conn = self._db_connect()
        cursor = conn.cursor()
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            cursor.execute(
                f"SELECT id FROM jobs WHERE status IN ({placeholders}) ORDER BY id DESC LIMIT 1",
                tuple(statuses)
            )
        else:
            cursor.execute("SELECT id FROM jobs ORDER BY id DESC LIMIT 1")
        row = cursor.fetchone()
        conn.close()
        return int(row[0]) if row else None

    def _list_recent_jobs(self, limit: int = 5) -> List[Dict[str, Any]]:
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            '''
            SELECT id, created_at, updated_at, title, status, current_stage, total_stages, last_message
            FROM jobs
            ORDER BY id DESC
            LIMIT ?
            ''',
            (int(limit),)
        )
        rows = cursor.fetchall()
        conn.close()
        jobs = []
        for row in rows:
            jobs.append({
                "id": row[0],
                "created_at": row[1],
                "updated_at": row[2],
                "title": row[3],
                "status": row[4],
                "current_stage": row[5],
                "total_stages": row[6],
                "last_message": row[7],
            })
        return jobs

    def _memory_key(self, fact_text: str) -> str:
        key = re.sub(r"[^\w]+", " ", (fact_text or "").strip().lower(), flags=re.UNICODE).strip()
        if key:
            return key
        raw = (fact_text or "").strip()
        if not raw:
            return ""
        return "sym-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def _secret_key(self, secret_text: str) -> str:
        key = re.sub(r"[^\w.-]+", ".", (secret_text or "").strip().lower(), flags=re.UNICODE).strip(".")
        if key:
            return key
        raw = (secret_text or "").strip()
        if not raw:
            return ""
        return "sym-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    def _remember_fact(self, fact_text: str, source: str = "user") -> Dict[str, Any]:
        fact = re.sub(r"\s+", " ", (fact_text or "").strip())
        if not fact:
            return {"success": False, "error": "Nothing to remember."}
        key = self._memory_key(fact)
        now = self._now_iso()
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            '''
            INSERT INTO memories (created_at, updated_at, memory_key, fact_text, source)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(memory_key) DO UPDATE SET
                updated_at = excluded.updated_at,
                fact_text = excluded.fact_text,
                source = excluded.source
            ''',
            (now, now, key, fact, source)
        )
        conn.commit()
        conn.close()
        self._invalidate_memory_cache()
        return {"success": True, "message": f"Remembered: {fact}"}

    def _forget_fact(self, fact_text: str) -> Dict[str, Any]:
        key = self._memory_key(fact_text)
        if not key:
            return {"success": False, "error": "Nothing to forget."}
        conn = self._db_connect()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM memories WHERE memory_key = ?", (key,))
            deleted = cursor.rowcount
            if not deleted:
                needle = (fact_text or "").strip()
                if needle:
                    cursor.execute(
                        "DELETE FROM memories WHERE instr(fact_text, ?) > 0",
                        (needle,),
                    )
                    deleted = cursor.rowcount
            conn.commit()
        finally:
            conn.close()
        self._invalidate_memory_cache()
        if deleted:
            return {"success": True, "message": f"Forgot: {fact_text.strip()}"}
        return {"success": False, "error": f"I couldn't find a saved memory matching '{fact_text.strip()}'."}

    def _list_facts(self, limit: int = 10) -> List[str]:
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT fact_text FROM memories ORDER BY updated_at DESC, id DESC LIMIT ?",
            (int(limit),)
        )
        rows = [_strip_bidi_controls(row[0]) for row in cursor.fetchall()]
        conn.close()
        return rows

    def _dpapi_encrypt(self, secret_text: str) -> bytes:
        if os.name != "nt":
            raise RuntimeError("Secure secret storage is only implemented for Windows.")

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

        payload = secret_text.encode("utf-8")
        buffer = ctypes.create_string_buffer(payload, len(payload))
        in_blob = DATA_BLOB(len(payload), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
        out_blob = DATA_BLOB()
        if not ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "JARVISSecret",
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        ):
            raise ctypes.WinError()
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)

    def _dpapi_decrypt(self, payload: bytes) -> str:
        if os.name != "nt":
            raise RuntimeError("Secure secret storage is only implemented for Windows.")

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]

        raw = ctypes.create_string_buffer(payload, len(payload))
        in_blob = DATA_BLOB(len(payload), ctypes.cast(raw, ctypes.POINTER(ctypes.c_byte)))
        out_blob = DATA_BLOB()
        if not ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        ):
            raise ctypes.WinError()
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode("utf-8")
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)

    def _store_secret(self, secret_key: str, secret_value: str, metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        key = self._secret_key(secret_key)
        value = (secret_value or "").strip()
        if not key or not value:
            return {"success": False, "error": "Missing secret key or value."}
        try:
            encrypted = self._dpapi_encrypt(value)
        except Exception as e:
            return {"success": False, "error": str(e)}

        now = self._now_iso()
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute(
            '''
            INSERT INTO secrets (created_at, updated_at, secret_key, secret_value, metadata_json)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(secret_key) DO UPDATE SET
                updated_at = excluded.updated_at,
                secret_value = excluded.secret_value,
                metadata_json = excluded.metadata_json
            ''',
            (now, now, key, sqlite3.Binary(encrypted), json.dumps(metadata or {}))
        )
        conn.commit()
        conn.close()
        self._remember_fact(f"saved secret {key}", "explicit")
        return {"success": True, "message": f"Saved secret: {key}"}

    def _get_secret(self, secret_key: str) -> Optional[str]:
        key = self._secret_key(secret_key)
        if not key:
            return None
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute("SELECT secret_value FROM secrets WHERE secret_key IN (?, ?)", (key, self._memory_key(secret_key)))
        row = cursor.fetchone()
        conn.close()
        if not row:
            return None
        try:
            return self._dpapi_decrypt(bytes(row[0]))
        except Exception:
            return None

    def _delete_secret(self, secret_key: str) -> Dict[str, Any]:
        key = self._secret_key(secret_key)
        if not key:
            return {"success": False, "error": "Missing secret key."}
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM secrets WHERE secret_key IN (?, ?)", (key, self._memory_key(secret_key)))
        deleted = cursor.rowcount
        conn.commit()
        conn.close()
        if deleted:
            return {"success": True, "message": f"Deleted secret: {key}"}
        return {"success": False, "error": f"Secret not found: {key}"}

    def _list_secret_keys(self) -> List[str]:
        conn = self._db_connect()
        cursor = conn.cursor()
        cursor.execute("SELECT secret_key FROM secrets ORDER BY updated_at DESC, id DESC LIMIT 20")
        rows = [row[0] for row in cursor.fetchall()]
        conn.close()
        return rows

    def _all_secret_values(self) -> List[str]:
        """Decrypted values of EVERY stored secret (the redaction
        set). B73 (Block 19): the redaction helpers must cover the
        whole secrets table — _list_secret_keys' LIMIT 20 is the
        "list secrets" DISPLAY limit, and building the B38/B41
        redaction set from it silently left every secret older than
        the 20 newest unredacted in persisted artefacts and log
        views. One query + local decrypts, so the scrub cost stays
        flat as the table grows (a _get_secret call per key would
        open a fresh connection per secret)."""
        values: List[str] = []
        try:
            conn = self._db_connect()
            cursor = conn.cursor()
            cursor.execute("SELECT secret_value FROM secrets")
            blobs = [row[0] for row in cursor.fetchall()]
            conn.close()
        except Exception:
            return values
        for _blob in blobs:
            try:
                _val = self._dpapi_decrypt(bytes(_blob))
            except Exception:
                continue
            if _val and len(_val) >= 4:
                values.append(_val)
        return values

    def _handle_memory_command(self, user_input: str) -> Optional[Dict[str, Any]]:
        lower = (user_input or "").strip().lower()
        remember_match = re.match(r"^remember(?:\s+that)?\s+(.+)$", user_input.strip(), flags=re.I)
        if remember_match:
            result = self._remember_fact(remember_match.group(1).strip(), source="explicit")
            if result.get("success"):
                self._save_to_memory(user_input, result.get("message", ""), "command", True)
                return {"type": "command", "success": True, "message": result.get("message", "")}
            return {"type": "command", "success": False, "message": result.get("error", "Memory save failed.")}

        forget_match = re.match(r"^forget(?:\s+that)?\s+(.+)$", user_input.strip(), flags=re.I)
        if forget_match:
            result = self._forget_fact(forget_match.group(1).strip())
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", "")}

        if lower in {"what do you remember", "show memories", "show memory", "list memories", "what do you remember about me"}:
            facts = self._list_facts(limit=12)
            if not facts:
                return {"type": "question", "success": True, "answer": "I do not have any saved facts yet.", "input": user_input}
            answer = "Saved memories:\n- " + "\n- ".join(facts)
            return {"type": "question", "success": True, "answer": answer, "input": user_input}

        # IMP-5 (Block 13): Arabic memory commands - the same shapes as
        # the English ones above (remember / forget / list), matched
        # heuristic-first on the raw input.
        ar_text = (user_input or "").strip()
        ar_remember = re.match(r"^(?:\u062a\u0630\u0643\u0651?\u0631|\u0627\u062d\u0641\u0638|\u062e\u0632\u0651?\u0646)(?:\s+\u0623\u0646)?\s+(.+)$", ar_text)
        if ar_remember:
            result = self._remember_fact(ar_remember.group(1).strip(), source="explicit")
            if result.get("success"):
                self._save_to_memory(user_input, result.get("message", ""), "command", True)
                return {"type": "command", "success": True, "message": result.get("message", "")}
            return {"type": "command", "success": False, "message": result.get("error", "Memory save failed.")}
        ar_forget = re.match(r"^(?:\u0627\u0646\u0633\u0649|\u0627\u0646\u0633|\u0627\u062d\u0630\u0641|\u0627\u0645\u0633\u062d)(?:\s+\u0623\u0646)?\s+(.+)$", ar_text)
        if ar_forget:
            result = self._forget_fact(ar_forget.group(1).strip())
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", "")}
        if ar_text in {"\u0645\u0627\u0630\u0627 \u062a\u062a\u0630\u0643\u0631", "\u0645\u0627\u0630\u0627 \u062a\u062a\u0630\u0643\u0631 \u0639\u0646\u064a", "\u0645\u0627 \u0627\u0644\u0630\u064a \u062a\u062a\u0630\u0643\u0631\u0647", "\u0627\u0639\u0631\u0636 \u0627\u0644\u0630\u0643\u0631\u064a\u0627\u062a", "\u0623\u0638\u0647\u0631 \u0627\u0644\u0630\u0643\u0631\u064a\u0627\u062a", "\u0642\u0627\u0626\u0645\u0629 \u0627\u0644\u0630\u0643\u0631\u064a\u0627\u062a"}:
            facts = self._list_facts(limit=12)
            if not facts:
                return {"type": "question", "success": True, "answer": "I do not have any saved facts yet.", "input": user_input}
            answer = "Saved memories:\n- " + "\n- ".join(facts)
            return {"type": "question", "success": True, "answer": answer, "input": user_input}

        return None

    def _handle_secret_command(self, user_input: str) -> Optional[Dict[str, Any]]:
        text = (user_input or "").strip()
        lower = text.lower()

        save_match = re.match(r"^(?:save|remember)\s+secret\s+(.+?)\s+(?:is|=)\s+(.+)$", text, flags=re.I)
        if save_match:
            key = save_match.group(1).strip()
            value = save_match.group(2).strip()
            result = self._store_secret(key, value, metadata={"source": "explicit"})
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", "")}

        alias_match = re.match(r"^(?:my|the)\s+(.+?)\s+(username|email|password)\s+is\s+(.+)$", text, flags=re.I)
        if alias_match:
            app = self._memory_key(alias_match.group(1))
            field = self._memory_key(alias_match.group(2))
            value = alias_match.group(3).strip()
            key = f"{app}.{field}"
            result = self._store_secret(key, value, metadata={"source": "natural"})
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", "")}

        forget_match = re.match(r"^(?:forget|delete|remove)\s+secret\s+(.+)$", text, flags=re.I)
        if forget_match:
            result = self._delete_secret(forget_match.group(1).strip())
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", "")}

        if lower in {"list secrets", "show secrets", "what secrets do you have"}:
            keys = self._list_secret_keys()
            if not keys:
                return {"type": "question", "success": True, "answer": "No saved secrets yet.", "input": user_input}
            return {"type": "question", "success": True, "answer": "Saved secret keys:\n- " + "\n- ".join(keys), "input": user_input}

        return None

    def _redact_stored_secret_values(self, text: str) -> str:
        """Replace stored secret values in a display string with
        [REDACTED] (the B38 machinery). Used by sanitize_user_display
        and by the conversation-log VIEWS (IMP-6, Block 13): the
        conversations table stays verbatim (SPEC S6), but the memory
        summary and relevant-context listings built from stored rows
        must not surface a stored secret value the user pasted into an
        ordinary sentence."""
        try:
            for _secret_value in self._all_secret_values():
                if _secret_value in text:
                    text = text.replace(_secret_value, "[REDACTED]")
        except Exception:
            pass
        return text

    def sanitize_user_display(self, user_input: str) -> str:
        text = _strip_bidi_controls((user_input or "").strip())
        if re.match(r"^(?:save|remember)\s+secret\s+(.+?)\s+(?:is|=)\s+(.+)$", text, flags=re.I):
            text = re.sub(r"((?:save|remember)\s+secret\s+.+?\s+(?:is|=)\s+).+$", r"\1[REDACTED]", text, flags=re.I)
        elif re.match(r"^(?:my|the)\s+(.+?)\s+(username|email|password)\s+is\s+(.+)$", text, flags=re.I):
            text = re.sub(r"((?:my|the)\s+.+?\s+(?:username|email|password)\s+is\s+).+$", r"\1[REDACTED]", text, flags=re.I)
        # Shape-based patterns only catch secret-shaped commands; a stored
        # secret value pasted into an ordinary sentence would still be
        # echoed verbatim. Redact stored values wherever they appear.
        return self._redact_stored_secret_values(text)
    
    def _load_config(self, config_path: str) -> Dict:
        from modules.settings import read_settings
        data, self._config_revision = read_settings(config_path)
        return data

    def _save_config(self, config_path: str, data: Dict) -> None:
        from modules.settings import save_settings
        self._config_revision = save_settings(config_path, data, self._config_revision)

    def _save_preference(self, section, key, value):
        with self._settings_lock:
            values = {**self.config.get(section, {}), key: value}
            self._save_config(self.config_path, {**self.config, section: values})
            self.config[section] = values

    def _normalize_app(self, app: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", app.lower()).strip()

    def _get_app_pref(self, app: str) -> str:
        prefs = self.config.get("app_prefs", {})
        return prefs.get(self._normalize_app(app), "")

    def _set_app_pref(self, app: str, mode: str) -> None:
        key = self._normalize_app(app)
        if not key:
            return
        self._save_preference("app_prefs", key, mode)

    def _set_calibration_point(self, key: str, x: int, y: int) -> None:
        self._save_preference("calibration", key, {"x": int(x), "y": int(y)})

    def _set_calibration_relative(self, key: str, rx: float, ry: float) -> None:
        self._save_preference("calibration", key, {"rx": float(rx), "ry": float(ry)})

    def _get_calibration_point(self, key: str) -> Optional[Tuple[int, int]]:
        calib = self.config.get("calibration", {})
        p = calib.get(key)
        if isinstance(p, dict) and "x" in p and "y" in p:
            try:
                return int(p["x"]), int(p["y"])
            except (TypeError, ValueError):
                return None
        return None

    def _get_calibration_relative(self, key: str) -> Optional[Tuple[float, float]]:
        calib = self.config.get("calibration", {})
        p = calib.get(key)
        if isinstance(p, dict) and "rx" in p and "ry" in p:
            try:
                return float(p["rx"]), float(p["ry"])
            except (TypeError, ValueError):
                return None
        return None

    def _infer_toggle_enable(self, text: str) -> Optional[bool]:
        """Infer whether the user wants a setting enabled or disabled."""
        lower = f" {text.lower()} "
        if re.search(r"\b(turn|switch)\s+off\b|\bdisable\b|\bdeactivate\b", lower):
            return False
        if re.search(r"\b(turn|switch)\s+on\b|\benable\b|\bactivate\b", lower):
            return True
        if re.search(r"\boff\b", lower):
            return False
        if re.search(r"\bon\b", lower):
            return True
        return None

    def _detect_system_setting_override(self, user_input: str) -> Optional[str]:
        """Route obvious Windows settings requests without relying on the model."""
        lower = user_input.lower().strip()
        enable = self._infer_toggle_enable(lower)

        if "bluetooth" in lower and enable is not None:
            return "bluetooth_on" if enable else "bluetooth_off"
        if "clipboard history" in lower and enable is not None:
            return "clipboard_history_on" if enable else "clipboard_history_off"
        if "notifications" in lower and enable is not None:
            return "notifications_on" if enable else "notifications_off"
        if "transparency" in lower and enable is not None:
            return "transparency_on" if enable else "transparency_off"
        if ("wifi" in lower or "wi-fi" in lower) and enable is not None:
            return "wifi_on" if enable else "wifi_off"
        if "camera access" in lower and enable is not None:
            return "camera_access_on" if enable else "camera_access_off"
        if "microphone access" in lower and enable is not None:
            return "microphone_access_on" if enable else "microphone_access_off"
        if "location" in lower and enable is not None and "toggle here" not in lower:
            return "location_on" if enable else "location_off"
        if "dark mode" in lower or "darkmode" in lower:
            return "dark_mode" if enable is not False else "light_mode"
        if "light mode" in lower or "lightmode" in lower:
            return "light_mode" if enable is not False else "dark_mode"
        return None

    def _contains_download_request(self, text: str) -> bool:
        lower = text.lower()
        return any(token in lower for token in ["download", "dowload", "downlod", "downlaod", "donwload"])

    def _filename_from_url(self, url: str, default_name: str = "download.bin") -> str:
        try:
            path = urlparse(url).path or ""
            name = unquote(os.path.basename(path)).strip()
            # Decode BEFORE taking the basename: %2e%2e%2f must not be able
            # to smuggle a path separator past the basename check.
            name = os.path.basename(name.replace("\\", "/")).strip()
            # Control characters (e.g. %00) are invalid in filenames on
            # Windows and make open() raise on POSIX; strip them.
            name = "".join(ch for ch in name if ord(ch) >= 32 and ord(ch) != 127).strip()
            if name in {"", ".", ".."}:
                return default_name
            return name
        except Exception:
            return default_name

    def _normalize_location_key(self, text: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", (text or "").strip().lower()).strip()

    def _resolve_time_location(self, text: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
        normalized = self._normalize_location_key(text)
        if not normalized:
            return None, None, None

        aliases = {
            "new york": ("America/New_York", "Eastern Standard Time", "New York"),
            "newyork": ("America/New_York", "Eastern Standard Time", "New York"),
            "nyc": ("America/New_York", "Eastern Standard Time", "New York"),
            "los angeles": ("America/Los_Angeles", "Pacific Standard Time", "Los Angeles"),
            "la": ("America/Los_Angeles", "Pacific Standard Time", "Los Angeles"),
            "chicago": ("America/Chicago", "Central Standard Time", "Chicago"),
            "london": ("Europe/London", "GMT Standard Time", "London"),
            "paris": ("Europe/Paris", "Romance Standard Time", "Paris"),
            "berlin": ("Europe/Berlin", "W. Europe Standard Time", "Berlin"),
            "beirut": ("Asia/Beirut", "Middle East Standard Time", "Beirut"),
            "dubai": ("Asia/Dubai", "Arabian Standard Time", "Dubai"),
            "istanbul": ("Europe/Istanbul", "Turkey Standard Time", "Istanbul"),
            "moscow": ("Europe/Moscow", "Russian Standard Time", "Moscow"),
            "tokyo": ("Asia/Tokyo", "Tokyo Standard Time", "Tokyo"),
            "seoul": ("Asia/Seoul", "Korea Standard Time", "Seoul"),
            "shanghai": ("Asia/Shanghai", "China Standard Time", "Shanghai"),
            "singapore": ("Asia/Singapore", "Singapore Standard Time", "Singapore"),
            "sydney": ("Australia/Sydney", "AUS Eastern Standard Time", "Sydney"),
            "toronto": ("America/Toronto", "Eastern Standard Time", "Toronto"),
            "vancouver": ("America/Vancouver", "Pacific Standard Time", "Vancouver"),
        }
        if normalized in aliases:
            return aliases[normalized]
        return None, None, None

    def _time_in_location_text(self, raw_location: str) -> Optional[str]:
        iana_name, windows_name, display_name = self._resolve_time_location(raw_location)
        if not display_name:
            return None

        now_value = None
        if ZoneInfo is not None and iana_name:
            try:
                now_value = datetime.now(ZoneInfo(iana_name))
            except Exception:
                now_value = None

        if now_value is None and windows_name and os.name == "nt":
            ps = (
                f"$tz=[System.TimeZoneInfo]::FindSystemTimeZoneById('{windows_name}'); "
                "$dt=[System.TimeZoneInfo]::ConvertTime((Get-Date), $tz); "
                "$dt.ToString('dddd, MMMM d, yyyy h:mm tt')"
            )
            result = self._run_shell_command(ps, shell_name="powershell", timeout=5)
            if result.get("success") and result.get("output"):
                return f"It is {str(result['output']).strip()} in {display_name}."

        if now_value is None:
            return None

        return f"It is {now_value.strftime('%A, %B %d, %Y %I:%M %p')} in {display_name}."

    def _site_adapter(self, site_name: str) -> Dict[str, Any]:
        key = self._memory_key(site_name)
        adapters = {
            "steam": {
                "url": "https://store.steampowered.com/login/",
                "username_keys": ["steam.username", "steam.email"],
                "password_keys": ["steam.password"],
                "username_submit_texts": [],
                "submit_texts": ["Sign in", "Login"],
                "support_url": "https://help.steampowered.com/",
                "verification_hint": "Look for the newest Steam sign-in or Steam Guard email.",
            },
            "github": {
                "url": "https://github.com/login",
                "username_keys": ["github.username", "github.email"],
                "password_keys": ["github.password"],
                "username_submit_texts": [],
                "submit_texts": ["Sign in"],
                "support_url": "https://support.github.com/",
                "verification_hint": "Look for the newest GitHub sign-in or verification email.",
            },
            "google": {
                "url": "https://accounts.google.com/signin",
                "username_keys": ["google.email", "google.username"],
                "password_keys": ["google.password"],
                "username_submit_texts": ["Next", "Continue"],
                "submit_texts": ["Next", "Sign in"],
                "support_url": "https://support.google.com/accounts/",
                "verification_hint": "Look for the newest Google security or verification email.",
            },
            "microsoft": {
                "url": "https://login.live.com/",
                "username_keys": ["microsoft.email", "microsoft.username", "outlook.email", "outlook.username"],
                "password_keys": ["microsoft.password", "outlook.password"],
                "username_submit_texts": ["Next", "Continue"],
                "submit_texts": ["Sign in", "Yes"],
                "support_url": "https://support.microsoft.com/contactus",
                "verification_hint": "Look for the newest Microsoft account or Outlook verification email.",
            },
            "openai": {
                "url": "https://auth.openai.com/log-in",
                "username_keys": ["openai.email", "openai.username"],
                "password_keys": ["openai.password"],
                "username_submit_texts": ["Continue", "Next"],
                "submit_texts": ["Continue", "Log in", "Sign in"],
                "support_url": "https://help.openai.com/",
                "verification_hint": "Look for the newest OpenAI security or sign-in email.",
            },
            "amazon": {
                "url": "https://www.amazon.com/ap/signin",
                "username_keys": ["amazon.email", "amazon.username"],
                "password_keys": ["amazon.password"],
                "username_submit_texts": ["Continue"],
                "submit_texts": ["Sign-In", "Sign in"],
                "support_url": "https://www.amazon.com/hz/contact-us/foresight/hubgateway",
                "verification_hint": "Look for the newest Amazon sign-in or OTP email.",
            },
            "discord": {
                "url": "https://discord.com/login",
                "username_keys": ["discord.email", "discord.username"],
                "password_keys": ["discord.password"],
                "username_submit_texts": [],
                "submit_texts": ["Log In", "Login"],
                "support_url": "https://support.discord.com/",
                "verification_hint": "Look for the newest Discord login or verification email.",
            },
            "reddit": {
                "url": "https://www.reddit.com/login/",
                "username_keys": ["reddit.email", "reddit.username"],
                "password_keys": ["reddit.password"],
                "username_submit_texts": [],
                "submit_texts": ["Log In", "Continue"],
                "support_url": "https://support.reddithelp.com/",
                "verification_hint": "Look for the newest Reddit login or verification email.",
            },
            "epic": {
                "url": "https://www.epicgames.com/id/login",
                "username_keys": ["epic.email", "epic.username", "epicgames.email"],
                "password_keys": ["epic.password", "epicgames.password"],
                "username_submit_texts": ["Continue"],
                "submit_texts": ["Sign In", "Continue"],
                "support_url": "https://www.epicgames.com/help/",
                "verification_hint": "Look for the newest Epic Games sign-in email.",
            },
            "battlenet": {
                "url": "https://account.battle.net/login/en/",
                "username_keys": ["battlenet.email", "blizzard.email", "battlenet.username"],
                "password_keys": ["battlenet.password", "blizzard.password"],
                "username_submit_texts": ["Continue", "Next"],
                "submit_texts": ["Log In", "Sign In"],
                "support_url": "https://us.battle.net/support/",
                "verification_hint": "Look for the newest Blizzard or Battle.net security email.",
            },
            "riot": {
                "url": "https://authenticate.riotgames.com/",
                "username_keys": ["riot.email", "riot.username"],
                "password_keys": ["riot.password"],
                "username_submit_texts": [],
                "submit_texts": ["Sign In", "Log In"],
                "support_url": "https://support.riotgames.com/",
                "verification_hint": "Look for the newest Riot Games verification email.",
            },
            "ubisoft": {
                "url": "https://account.ubisoft.com/en-US/login",
                "username_keys": ["ubisoft.email", "ubisoft.username"],
                "password_keys": ["ubisoft.password"],
                "username_submit_texts": ["Continue", "Next"],
                "submit_texts": ["Log in", "Sign In", "Continue"],
                "support_url": "https://www.ubisoft.com/help",
                "verification_hint": "Look for the newest Ubisoft sign-in or security email.",
            },
            "ea": {
                "url": "https://signin.ea.com/p/web2/login",
                "username_keys": ["ea.email", "ea.username"],
                "password_keys": ["ea.password"],
                "username_submit_texts": ["Continue", "Next"],
                "submit_texts": ["Sign In", "Log In"],
                "support_url": "https://help.ea.com/",
                "verification_hint": "Look for the newest EA sign-in or security email.",
            },
            "spotify": {
                "url": "https://accounts.spotify.com/en/login",
                "username_keys": ["spotify.email", "spotify.username"],
                "password_keys": ["spotify.password"],
                "username_submit_texts": [],
                "submit_texts": ["Log In", "Sign In"],
                "support_url": "https://support.spotify.com/",
                "verification_hint": "Look for the newest Spotify security email.",
            },
            "dropbox": {
                "url": "https://www.dropbox.com/login",
                "username_keys": ["dropbox.email", "dropbox.username"],
                "password_keys": ["dropbox.password"],
                "username_submit_texts": ["Continue", "Next"],
                "submit_texts": ["Sign in", "Log in", "Continue"],
                "support_url": "https://help.dropbox.com/",
                "verification_hint": "Look for the newest Dropbox sign-in or security email.",
            },
            "gmail": {
                "url": "https://mail.google.com/mail/u/0/#inbox",
                "username_keys": ["google.email", "gmail.email"],
                "password_keys": ["google.password", "gmail.password"],
                "username_submit_texts": ["Next", "Continue"],
                "submit_texts": ["Next", "Sign in"],
            },
            "outlook": {
                "url": "https://outlook.live.com/mail/0/",
                "username_keys": ["outlook.email", "microsoft.email", "outlook.username"],
                "password_keys": ["outlook.password", "microsoft.password"],
                "username_submit_texts": ["Next", "Continue"],
                "submit_texts": ["Next", "Sign in"],
                "support_url": "https://support.microsoft.com/contactus",
                "verification_hint": "Look for the newest Outlook or Microsoft verification email.",
            },
            "yahoo": {
                "url": "https://mail.yahoo.com/",
                "username_keys": ["yahoo.email", "yahoo.username"],
                "password_keys": ["yahoo.password"],
                "username_submit_texts": ["Next", "Continue"],
                "submit_texts": ["Next", "Sign in"],
                "support_url": "https://help.yahoo.com/",
                "verification_hint": "Look for the newest Yahoo account verification email.",
            },
            "proton": {
                "url": "https://mail.proton.me/u/0/inbox",
                "username_keys": ["proton.email", "proton.username", "protonmail.email"],
                "password_keys": ["proton.password", "protonmail.password"],
                "username_submit_texts": [],
                "submit_texts": ["Sign in", "Log in"],
                "support_url": "https://proton.me/support",
                "verification_hint": "Look for the newest Proton account verification email.",
            },
        }
        return adapters.get(key, {
            "url": "",
            "username_keys": [f"{key}.username", f"{key}.email"],
            "password_keys": [f"{key}.password"],
            "username_submit_texts": ["Next", "Continue"],
            "submit_texts": ["Sign in", "Log in", "Continue", "Next"],
            "support_url": "",
            "verification_hint": f"Look for the newest verification email related to {site_name.strip() or 'this site'}.",
        })

    def _open_browser_url(self, url: str) -> Dict[str, Any]:
        clean_url = (url or "").strip()
        if not clean_url:
            return {"success": False, "error": "Missing URL."}
        browser_name = "chrome" if "chrome" in str(self.browser_launch_target or "").lower() else ""
        if browser_name:
            result = self._launch_local_app(browser_name, args=[clean_url])
            if result.get("success"):
                result["url"] = clean_url
                return result
        return self._open_url_system(clean_url)

    def _email_provider_target(self, email_address: str) -> Optional[Dict[str, str]]:
        address = (email_address or "").strip().lower()
        if "@" not in address:
            return None
        domain = address.split("@", 1)[1]
        targets = {
            "gmail.com": {"name": "Gmail", "url": "https://mail.google.com/mail/u/0/#inbox"},
            "googlemail.com": {"name": "Gmail", "url": "https://mail.google.com/mail/u/0/#inbox"},
            "outlook.com": {"name": "Outlook", "url": "https://outlook.live.com/mail/0/"},
            "hotmail.com": {"name": "Outlook", "url": "https://outlook.live.com/mail/0/"},
            "live.com": {"name": "Outlook", "url": "https://outlook.live.com/mail/0/"},
            "msn.com": {"name": "Outlook", "url": "https://outlook.live.com/mail/0/"},
            "yahoo.com": {"name": "Yahoo Mail", "url": "https://mail.yahoo.com/"},
            "icloud.com": {"name": "iCloud Mail", "url": "https://www.icloud.com/mail/"},
            "me.com": {"name": "iCloud Mail", "url": "https://www.icloud.com/mail/"},
            "proton.me": {"name": "Proton Mail", "url": "https://mail.proton.me/u/0/inbox"},
            "protonmail.com": {"name": "Proton Mail", "url": "https://mail.proton.me/u/0/inbox"},
        }
        return targets.get(domain)

    def _candidate_verification_emails(self, site: str = "") -> List[str]:
        candidates: List[str] = []
        adapter = self._site_adapter(site or "")
        secret_keys = list(adapter.get("username_keys", [])) + [
            "primary.email",
            "user.email",
            "email",
            "google.email",
            "gmail.email",
            "microsoft.email",
            "outlook.email",
            "yahoo.email",
            "proton.email",
        ]
        seen = set()
        for key in secret_keys:
            value = (self._get_secret(key) or "").strip()
            if not value or "@" not in value:
                continue
            lowered = value.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            candidates.append(value)
        return candidates

    def _verification_hint(self, site: str = "") -> str:
        adapter = self._site_adapter(site or "")
        hint = re.sub(r"\s+", " ", str(adapter.get("verification_hint") or "")).strip()
        return hint

    def _detect_security_challenge(self, page_text: str) -> Optional[Dict[str, str]]:
        lower = re.sub(r"\s+", " ", (page_text or "").lower()).strip()
        if not lower:
            return None
        if any(token in lower for token in ["captcha", "recaptcha", "hcaptcha", "i'm not a robot", "not a robot", "cloudflare"]):
            return {"kind": "captcha", "channel": "challenge", "label": "CAPTCHA challenge"}
        if any(token in lower for token in ["2fa", "two-factor", "two factor", "verification code", "security code", "one-time code", "one time code", "otp", "approve sign in", "approve sign-in", "authenticator"]):
            if any(token in lower for token in ["check your email", "email code", "sent to your email", "inbox"]):
                return {"kind": "2fa", "channel": "email", "label": "email verification"}
            if any(token in lower for token in ["authenticator", "one-time code", "one time code", "otp"]):
                return {"kind": "2fa", "channel": "authenticator", "label": "authenticator verification"}
            if any(token in lower for token in ["text message", "sms", "phone", "mobile"]):
                return {"kind": "2fa", "channel": "phone", "label": "phone verification"}
            return {"kind": "2fa", "channel": "verification", "label": "additional verification"}
        if any(token in lower for token in ["check your email", "enter the code", "sent a code", "verify it's you", "approve this sign-in"]):
            channel = "email" if "email" in lower or "inbox" in lower else "phone"
            label = "email verification" if channel == "email" else "phone verification"
            return {"kind": "2fa", "channel": channel, "label": label}
        return None

    def _open_verification_source(self, site: str = "", source: str = "", reason: str = "") -> Dict[str, Any]:
        adapter = self._site_adapter(site or "")
        source_key = self._memory_key(source or "")
        guidance = self._verification_hint(site)

        if source_key in {"support", "help"} and adapter.get("support_url"):
            opened = self._open_browser_url(adapter["support_url"])
            if opened.get("success"):
                return {"success": True, "message": f"Opened {site or 'support'} help page.", "url": adapter["support_url"]}
            return opened

        for address in self._candidate_verification_emails(site):
            target = self._email_provider_target(address)
            if not target:
                continue
            opened = self._open_browser_url(target["url"])
            if opened.get("success"):
                message = f"Opened {target['name']} for verification"
                if site:
                    message += f" for {site}"
                if reason:
                    message += f" ({reason})"
                if guidance:
                    message += f". {guidance}"
                else:
                    message += "."
                return {"success": True, "message": message, "url": target["url"], "email": address}

        if adapter.get("url") and self._memory_key(site) in {"gmail", "outlook", "yahoo", "proton"}:
            opened = self._open_browser_url(adapter["url"])
            if opened.get("success"):
                message = f"Opened {site} inbox."
                if guidance:
                    message += f" {guidance}"
                return {"success": True, "message": message, "url": adapter["url"]}

        channel = source_key or "verification"
        if channel in {"authenticator", "phone"}:
            return {
                "success": False,
                "requires_user": True,
                "message": f"Check your {channel} device for the verification prompt, then resume.",
            }
        return {
            "success": False,
            "requires_user": True,
            "message": "I could not determine which inbox or verification source to open automatically."
            + (f" {guidance}" if guidance else ""),
        }

    def _open_site_support(self, site: str) -> Dict[str, Any]:
        adapter = self._site_adapter(site)
        support_url = (adapter.get("support_url") or "").strip()
        if not support_url:
            return {"success": False, "error": f"No support page is configured for {site}."}
        opened = self._open_browser_url(support_url)
        if opened.get("success"):
            return {"success": True, "message": f"Opened support page for {site}.", "url": support_url}
        return opened

    def _set_support_mode(self, active: bool, topic: str = "") -> None:
        self.support_mode_active = bool(active)
        if topic.strip():
            self.support_topic = re.sub(r"\s+", " ", topic).strip()
        elif not active:
            self.support_topic = ""
        self._set_machine_state("support_mode", "on" if self.support_mode_active else "off")
        self._set_machine_state("support_topic", self.support_topic)

    def _support_mode_label(self) -> str:
        if not self.support_mode_active:
            return "Off"
        if self.support_topic:
            topic = self.support_topic if len(self.support_topic) <= 28 else self.support_topic[:25].rstrip() + "..."
            return f"On ({topic})"
        return "On"

    def _telephony_is_ready(self) -> bool:
        return (
            self.telephony_enabled
            and self.telephony_provider == "twilio"
            and bool(self.twilio_account_sid)
            and bool(self.twilio_auth_token)
            and bool(self.telephony_from_number)
        )

    def _normalize_phone_number(self, raw_value: str) -> str:
        # B85: same non-string guard as _normalize_whatsapp_phone.
        text = ("" if raw_value is None else str(raw_value)).strip()
        if not text:
            return ""
        if text.lower().startswith(("client:", "sip:")):
            return text
        digits = re.sub(r"[^\d+]", "", text)
        if digits.startswith("00"):
            digits = "+" + digits[2:]
        if digits.count("+") > 1:
            digits = "+" + digits.replace("+", "")
        if digits and not digits.startswith("+"):
            digits = "+" + digits
        return digits

    def _twiml_say(self, text: str) -> str:
        safe_text = html.escape(re.sub(r"\s+", " ", (text or "").strip()))
        voice = html.escape(self.telephony_voice or "alice")
        language = html.escape(self.telephony_language or "en-US")
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f'<Response><Say voice="{voice}" language="{language}">{safe_text}</Say></Response>'
        )

    def _twiml_gather(self, prompt: str, action_url: str) -> str:
        safe_prompt = html.escape(re.sub(r"\s+", " ", (prompt or "").strip()))
        safe_action = html.escape(action_url)
        voice = html.escape(self.telephony_voice or "alice")
        language = html.escape(self.telephony_language or "en-US")
        return (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Response>'
            f'<Gather input="speech dtmf" speechTimeout="auto" timeout="4" method="POST" action="{safe_action}">'
            f'<Say voice="{voice}" language="{language}">{safe_prompt}</Say>'
            '</Gather>'
            f'<Say voice="{voice}" language="{language}">Goodbye.</Say>'
            '</Response>'
        )

    def _public_webhook_url(self, path: str) -> str:
        clean_path = "/" + str(path or "").lstrip("/")
        if self.telephony_public_base_url:
            return f"{self.telephony_public_base_url}{clean_path}"
        return f"http://{self.telephony_webhook_host}:{self.telephony_webhook_port}{clean_path}"

    def _phonebot_running(self) -> bool:
        return self._phonebot_server is not None and self._phonebot_thread is not None and self._phonebot_thread.is_alive()

    def _verify_twilio_signature(self, url: str, params: Dict[str, str], signature: Optional[str], *, is_post: bool = True) -> bool:
        """Twilio request-signature check (IMP-4, Block 13):
        base64(HMAC-SHA1(auth_token, url + concatenated sorted POST
        params)) for POST; for GET the signed payload is the full URL
        including its query string, with no parameter concatenation.
        Returns False on any missing input; never raises. The token is
        read from the already-resolved config/env value and is never
        logged."""
        try:
            token = self.twilio_auth_token
            if not token or not signature:
                return False
            if is_post:
                data = str(url or "") + "".join(f"{k}{params[k]}" for k in sorted(params or {}))
            else:
                data = str(url or "")
            expected = base64.b64encode(
                hmac.new(token.encode("utf-8"), data.encode("utf-8"), hashlib.sha1).digest()
            ).decode("ascii")
            return hmac.compare_digest(expected, str(signature).strip())
        except Exception:
            return False

    def _handle_phonebot_webhook(self, path: str, params: Dict[str, str], signature: Optional[str] = None, http_method: str = "POST", raw_query: str = "") -> Tuple[int, str, str]:
        route = (path or "").split("?", 1)[0].rstrip("/")
        route = route or "/"
        if route == "/health":
            return 200, "application/json", json.dumps({"ok": True, "phonebot": self._phonebot_running()})

        if route not in {"/voice/incoming", "/voice/gather"}:
            return 404, "text/plain", "not found"

        # IMP-4 (Block 13): signature enforcement runs BEFORE any state
        # mutation below (call memory, machine state, support mode).
        # /health above stays unsigned by design (it exposes only a
        # boolean). Failure logging carries the route, the exact URL
        # verified and the parameter KEY names only - never the token,
        # never the presented signature, never parameter values
        # (SpeechResult is a caller's speech).
        if self.telephony_validate_signatures:
            if not self.twilio_auth_token:
                if not self._twilio_sig_warned:
                    self._twilio_sig_warned = True
                    print("Warning: Twilio signature validation is enabled but no auth token is "
                          "configured (config key telephony.auth_token or its env var) - "
                          "voice webhooks will be rejected (403).")
                return 403, "text/plain", "signature validation unavailable"
            signed_url = self._public_webhook_url(route)
            if (http_method or "POST").upper() == "GET":
                if raw_query:
                    signed_url = f"{signed_url}?{raw_query}"
                verified = self._verify_twilio_signature(signed_url, params, signature, is_post=False)
            else:
                verified = self._verify_twilio_signature(signed_url, params, signature, is_post=True)
            if not verified:
                print(f"Twilio signature check failed for {route} "
                      f"(url verified: {signed_url}; params: {', '.join(sorted(params)) or 'none'}) - rejected with 403.")
                return 403, "text/plain", "invalid signature"

        from_number = str(params.get("From") or "").strip()
        call_sid = str(params.get("CallSid") or "").strip()
        speech_result = re.sub(r"\s+", " ", str(params.get("SpeechResult") or "").strip())

        if call_sid:
            self._remember_telephony_call(call_sid, from_number, "in-progress", "Inbound phone bot webhook")
        if from_number:
            self._set_machine_state("last_inbound_from", from_number)

        gather_url = self._public_webhook_url("/voice/gather")
        if route == "/voice/incoming":
            prompt = self.telephony_inbound_prompt or "Hello. You reached Jarvis. Please say how I can help."
            return 200, "text/xml", self._twiml_gather(prompt, gather_url)

        if not speech_result:
            return 200, "text/xml", self._twiml_gather("I did not catch that. Please say it again.", gather_url)

        if not self.support_mode_active:
            inferred_topic = speech_result if len(speech_result) <= 80 else speech_result[:77].rstrip() + "..."
            self._set_support_mode(True, inferred_topic)
        reply = self._generate_support_reply(speech_result)
        self.support_last_reply = reply
        self._set_machine_state("support_last_heard", speech_result)
        self._set_machine_state("support_last_reply", reply)
        self._save_to_memory(f"[phone heard] {speech_result}", f"[phone reply] {reply}", "command", True)
        return 200, "text/xml", self._twiml_gather(reply, gather_url)

    def _start_phone_bot(self, host: str = "", port: int = 0) -> Dict[str, Any]:
        bind_host = (host or self.telephony_webhook_host or "127.0.0.1").strip()
        bind_port = int(port or self.telephony_webhook_port or 8765)
        if self._phonebot_running():
            return {
                "success": True,
                "message": f"Phone bot already listening on {bind_host}:{bind_port}.",
                "webhook_url": self._public_webhook_url("/voice/incoming"),
            }

        if self.telephony_validate_signatures and not self.twilio_auth_token:
            print("Phone bot warning: Twilio signature validation is ON but no auth token is "
                  "configured (config key telephony.auth_token or its env var) - "
                  "voice webhooks will fail closed (403).")
        elif self.telephony_validate_signatures and not self.telephony_public_base_url:
            print("Phone bot warning: signature validation is ON but telephony.public_base_url "
                  "is not set - Twilio signs the public URL it calls, so validation will "
                  "likely fail until the verified URL matches the Twilio console.")

        agent = self

        class JarvisPhoneBotHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                parsed = urlparse(self.path)
                params = {key: values[-1] for key, values in parse_qs(parsed.query).items() if values}
                status_code, content_type, body = agent._handle_phonebot_webhook(
                    parsed.path, params,
                    signature=self.headers.get("X-Twilio-Signature"),
                    http_method="GET", raw_query=parsed.query,
                )
                self.send_response(status_code)
                self.send_header("Content-Type", content_type)
                self.end_headers()
                self.wfile.write(body.encode("utf-8"))

            def do_POST(self):
                try:
                    length = int(self.headers.get("Content-Length", "0") or "0")
                except (TypeError, ValueError):
                    length = -1
                if length < 0 or length > 1000000:
                    self.send_response(400 if length < 0 else 413)
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    self.wfile.write(b"bad content-length")
                    return
                raw = self.rfile.read(length).decode("utf-8", errors="ignore")
                params = {key: values[-1] for key, values in parse_qs(raw).items() if values}
                parsed = urlparse(self.path)
                status_code, content_type, body = agent._handle_phonebot_webhook(
                    parsed.path, params,
                    signature=self.headers.get("X-Twilio-Signature"),
                    http_method="POST",
                )
                self.send_response(status_code)
                self.send_header("Content-Type", content_type)
                self.end_headers()
                self.wfile.write(body.encode("utf-8"))

            def log_message(self, format, *args):
                return

        try:
            server = ThreadingHTTPServer((bind_host, bind_port), JarvisPhoneBotHandler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self._phonebot_server = server
            self._phonebot_thread = thread
            self._set_machine_state("phonebot_host", bind_host)
            self._set_machine_state("phonebot_port", bind_port)
            self._set_machine_state("phonebot_status", "running")
            return {
                "success": True,
                "message": f"Phone bot listening on {bind_host}:{bind_port}.",
                "webhook_url": self._public_webhook_url("/voice/incoming"),
                "public_base_url": self.telephony_public_base_url,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _stop_phone_bot(self) -> Dict[str, Any]:
        if not self._phonebot_running():
            return {"success": True, "message": "Phone bot is already stopped."}
        try:
            self._phonebot_server.shutdown()
            self._phonebot_server.server_close()
        except Exception:
            pass
        self._phonebot_server = None
        self._phonebot_thread = None
        self._set_machine_state("phonebot_status", "stopped")
        return {"success": True, "message": "Phone bot stopped."}

    def _remember_telephony_call(self, call_sid: str, to_number: str, status: str, note: str = "") -> None:
        if call_sid:
            self._set_machine_state("last_call_sid", call_sid)
        if to_number:
            self._set_machine_state("last_call_to", to_number)
        if status:
            self._set_machine_state("last_call_status", status)
        if note:
            self._set_machine_state("last_call_note", note)

    def _place_phone_call(
        self,
        to_number: str,
        say: str = "",
        from_number: str = "",
        send_digits: str = "",
        record: bool = False,
        timeout: int = 30,
        machine_detection: bool = False,
        status_callback: str = "",
    ) -> Dict[str, Any]:
        if not self._telephony_is_ready():
            return {"success": False, "error": "Telephony is not configured. Add Twilio credentials and a from number first."}

        target = self._normalize_phone_number(to_number or self.telephony_default_to)
        caller = self._normalize_phone_number(from_number or self.telephony_from_number)
        if not target:
            return {"success": False, "error": "Missing destination phone number."}
        if not caller:
            return {"success": False, "error": "Missing telephony caller ID number."}

        call_url = f"https://api.twilio.com/2010-04-01/Accounts/{self.twilio_account_sid}/Calls.json"
        payload: Dict[str, Any] = {
            "To": target,
            "From": caller,
            "Timeout": max(5, min(600, int(timeout or 30))),
        }
        message = re.sub(r"\s+", " ", (say or "").strip())
        if message:
            payload["Twiml"] = self._twiml_say(message)
        else:
            payload["Twiml"] = self._twiml_say("Hello. This is Jarvis calling.")

        cleaned_digits = re.sub(r"[^0-9A-Da-d#*wW]", "", (send_digits or "").strip())
        if cleaned_digits:
            payload["SendDigits"] = cleaned_digits
        if record:
            payload["Record"] = "true"
        if machine_detection and not cleaned_digits:
            payload["MachineDetection"] = "Enable"
        callback_url = (status_callback or self.telephony_status_callback).strip()
        if callback_url:
            payload["StatusCallback"] = callback_url
            payload["StatusCallbackMethod"] = "POST"
            payload["StatusCallbackEvent"] = ["initiated", "ringing", "answered", "completed"]

        try:
            response = requests.post(
                call_url,
                data=payload,
                auth=(self.twilio_account_sid, self.twilio_auth_token),
                timeout=30,
            )
            if response.status_code not in {200, 201}:
                return {"success": False, "error": f"Telephony provider error {response.status_code}: {response.text[:300]}"}
            data = response.json()
            sid = str(data.get("sid") or "")
            status = str(data.get("status") or "queued")
            self._remember_telephony_call(sid, target, status, f"Placed outbound call to {target}")
            self._save_to_memory(f"[telephony] call {target}", f"Placed call {sid} with status {status}", "command", True)
            return {
                "success": True,
                "message": f"Placed call to {target}.",
                "call_sid": sid,
                "status": status,
                "to": target,
                "from": caller,
                "provider": "twilio",
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _fetch_call_status(self, call_sid: str = "") -> Dict[str, Any]:
        state = self._load_machine_state()
        provider = state.get("last_call_provider", "")
        sid = (call_sid or state.get("last_call_sid", "")).strip()
        if sid.startswith("whatsapp:") or provider == "whatsapp":
            status = state.get("last_call_status", "unknown") or "unknown"
            to_value = state.get("last_call_to", "")
            return {
                "success": True,
                "message": f"WhatsApp call {sid or '(latest)'} is {status}.",
                "call_sid": sid,
                "status": status,
                "to": to_value,
                "from": "",
                "provider": "whatsapp",
            }
        if not self._telephony_is_ready():
            return {"success": False, "error": "Telephony is not configured."}
        sid = (call_sid or state.get("last_call_sid", "")).strip()
        if not sid:
            return {"success": False, "error": "Missing call SID."}
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.twilio_account_sid}/Calls/{sid}.json"
        try:
            response = requests.get(url, auth=(self.twilio_account_sid, self.twilio_auth_token), timeout=20)
            if response.status_code != 200:
                return {"success": False, "error": f"Telephony provider error {response.status_code}: {response.text[:300]}"}
            data = response.json()
            status = str(data.get("status") or "")
            self._remember_telephony_call(sid, str(data.get("to") or ""), status, f"Fetched call status {status}")
            return {
                "success": True,
                "message": f"Call {sid} is {status}.",
                "call_sid": sid,
                "status": status,
                "to": data.get("to", ""),
                "from": data.get("from", ""),
                "duration": data.get("duration", ""),
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _end_phone_call(self, call_sid: str = "") -> Dict[str, Any]:
        state = self._load_machine_state()
        provider = state.get("last_call_provider", "")
        sid = (call_sid or state.get("last_call_sid", "")).strip()
        if sid.startswith("whatsapp:") or provider == "whatsapp":
            return self._end_whatsapp_call()
        if not self._telephony_is_ready():
            return {"success": False, "error": "Telephony is not configured."}
        sid = (call_sid or state.get("last_call_sid", "")).strip()
        if not sid:
            return {"success": False, "error": "Missing call SID."}
        url = f"https://api.twilio.com/2010-04-01/Accounts/{self.twilio_account_sid}/Calls/{sid}.json"
        try:
            response = requests.post(
                url,
                data={"Status": "completed"},
                auth=(self.twilio_account_sid, self.twilio_auth_token),
                timeout=20,
            )
            if response.status_code not in {200, 201}:
                return {"success": False, "error": f"Telephony provider error {response.status_code}: {response.text[:300]}"}
            data = response.json()
            status = str(data.get("status") or "completed")
            self._remember_telephony_call(sid, str(data.get("to") or ""), status, "Ended call")
            return {
                "success": True,
                "message": f"Ended call {sid}.",
                "call_sid": sid,
                "status": status,
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _handle_call_command(self, user_input: str) -> Optional[Dict[str, Any]]:
        text = re.sub(r"\s+", " ", (user_input or "").strip())
        lower = text.lower()
        last_provider = self._load_machine_state().get("last_call_provider", "disabled")

        if lower in {"telephony status", "phone status", "call status"}:
            state = self._load_machine_state()
            provider = state.get("telephony_provider", self.telephony_provider or "disabled")
            enabled = state.get("telephony_enabled", self.telephony_enabled)
            last_sid = state.get("last_call_sid", "")
            last_state = state.get("last_call_status", "unknown")
            last_provider = state.get("last_call_provider", last_provider)
            phonebot = state.get("phonebot_status", "stopped")
            answer = f"Telephony provider: {provider}. Enabled: {enabled}. Phone bot: {phonebot}. Call routing prefers WhatsApp: {self.whatsapp_preferred_for_calls}."
            if last_sid:
                answer += f" Last call: {last_sid} [{last_state}] via {last_provider}."
            return {"type": "question", "success": True, "answer": answer, "input": user_input}

        if lower in {"phone bot status", "inbound phone status"}:
            state = self._load_machine_state()
            answer = f"Phone bot is {state.get('phonebot_status', 'stopped')}."
            if state.get("phonebot_host") and state.get("phonebot_port"):
                answer += f" Listening on {state.get('phonebot_host')}:{state.get('phonebot_port')}."
            if self.telephony_public_base_url:
                answer += f" Public webhook: {self._public_webhook_url('/voice/incoming')}."
            return {"type": "question", "success": True, "answer": answer, "input": user_input}

        start_bot_match = re.match(r"^(?:start|enable|turn on)\s+(?:phone bot|inbound phone bot)(?:\s+on\s+([0-9.]+|\[[^\]]+\]|[a-z0-9.-]+)(?::(\d+))?)?$", text, flags=re.I)
        if start_bot_match:
            host = (start_bot_match.group(1) or "").strip()
            port = int(start_bot_match.group(2) or 0)
            result = self._start_phone_bot(host=host, port=port)
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", ""), "webhook_url": result.get("webhook_url", "")}

        if lower in {"stop phone bot", "disable phone bot", "turn off phone bot", "stop inbound phone bot"}:
            result = self._stop_phone_bot()
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", "")}

        status_match = re.match(r"^(?:call|phone)\s+status\s+([A-Za-z0-9]+)$", text, flags=re.I)
        if status_match:
            result = self._fetch_call_status(status_match.group(1).strip())
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", "")}

        if lower in {"hang up last call", "end last call", "hang up call", "end call"}:
            result = self._end_whatsapp_call() if last_provider == "whatsapp" else self._end_phone_call()
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", "")}

        hangup_match = re.match(r"^(?:hang up|end)\s+call\s+([A-Za-z0-9]+)$", text, flags=re.I)
        if hangup_match:
            if hangup_match.group(1).strip().lower().startswith("whatsapp:") or last_provider == "whatsapp":
                result = self._end_whatsapp_call()
            else:
                result = self._end_phone_call(hangup_match.group(1).strip())
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", "")}

        explicit_whatsapp_match = re.match(
            r"^(?:whatsapp\s+call\s+(.+?)(?:\s+about\s+(.+))?|call\s+(.+?)\s+on\s+whatsapp(?:\s+about\s+(.+))?)$",
            text,
            flags=re.I,
        )
        if explicit_whatsapp_match and not any(
            lower.startswith(prefix)
            for prefix in (
                "call status",
                "phone status",
                "telephony status",
                "call support at",
                "call support for",
                "call phone",
            )
        ):
            target = (
                explicit_whatsapp_match.group(1)
                or explicit_whatsapp_match.group(3)
                or ""
            ).strip()
            topic = (
                explicit_whatsapp_match.group(2)
                or explicit_whatsapp_match.group(4)
                or self.support_topic
                or target
            ).strip()
            result = self._place_call(target, say="", provider="whatsapp", topic=topic)
            return {
                "type": "command",
                "success": result.get("success", False),
                "message": result.get("message") or result.get("error", ""),
                "call_sid": result.get("call_sid", ""),
            }

        call_match = re.match(
            r"^(?:call|dial)\s+([+()0-9 \-]{7,}|client:[^ ]+|sip:[^ ]+)(?:\s+and\s+say\s+(.+?))?(?:\s+then\s+press\s+([0-9A-Da-d#*wW]+))?$",
            text,
            flags=re.I,
        )
        if call_match:
            target = call_match.group(1).strip()
            say = (call_match.group(2) or "").strip()
            send_digits = (call_match.group(3) or "").strip()
            result = self._place_call(target, say=say, send_digits=send_digits)
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", ""), "call_sid": result.get("call_sid", "")}

        contact_call_match = re.match(r"^(?:call|dial)\s+(.+?)(?:\s+about\s+(.+))?$", text, flags=re.I)
        if contact_call_match:
            target = contact_call_match.group(1).strip()
            topic = (contact_call_match.group(2) or self.support_topic or target).strip()
            result = self._place_call(target, topic=topic)
            return {
                "type": "command",
                "success": result.get("success", False),
                "message": result.get("message") or result.get("error", ""),
                "call_sid": result.get("call_sid", ""),
            }

        support_call_match = re.match(
            r"^(?:call|dial)\s+support\s+(?:at|for)\s+([+()0-9 \-]{7,}|client:[^ ]+|sip:[^ ]+)(?:\s+about\s+(.+))?$",
            text,
            flags=re.I,
        )
        if support_call_match:
            target = support_call_match.group(1).strip()
            topic = (support_call_match.group(2) or self.support_topic or "a support issue").strip()
            message = f"Hello. I am calling about {topic}. Please connect me to support."
            result = self._place_call(target, say=message, topic=topic)
            if result.get("success"):
                self._set_support_mode(True, topic)
            return {"type": "command", "success": result.get("success", False), "message": result.get("message") or result.get("error", ""), "call_sid": result.get("call_sid", "")}

        return None

    def _start_support_mode(self, topic: str = "") -> Dict[str, Any]:
        clean_topic = re.sub(r"\s+", " ", (topic or "").strip())
        self._set_support_mode(True, clean_topic or self.support_topic or "general support call")
        self._remember_fact(f"support mode topic {self.support_topic}", "explicit")
        message = f"Support mode is on for {self.support_topic}. Press Voice to listen, then I will draft and speak a reply."
        return {"type": "command", "success": True, "message": message, "support_mode": True}

    def _stop_support_mode(self) -> Dict[str, Any]:
        self._set_support_mode(False, "")
        return {"type": "command", "success": True, "message": "Support mode is off.", "support_mode": False}

    def _generate_support_reply(self, heard_text: str) -> str:
        clean_text = re.sub(r"\s+", " ", (heard_text or "").strip())
        if not clean_text:
            return "Could you please repeat that?"
        memory = self._relevant_memory_context(self.support_topic or clean_text)
        if self.ai_api_key:
            prompt = f"""You are assisting the user during a live support call on speakerphone.
Topic: {self.support_topic or "general support"}
What support just said: {clean_text}
Relevant memory:
{memory}

Write one short reply for the user to say out loud.
Rules:
- Speak in first person as the user.
- Keep it under 2 short sentences.
- Be calm, direct, and useful.
- Do not mention being an AI or assistant.
- If support asks for a CAPTCHA, 2FA code, or approval, say I am completing that now.
- Plain text only.
"""
            try:
                response_data = self._chat_completion(
                    messages=[{"role": "user", "content": prompt}],
                    model=self.ai_fast_model,
                    temperature=0.2,
                    max_tokens=80,
                    timeout=8,
                    use_fallbacks=False,
                )
                if response_data:
                    reply = self._extract_message_text(response_data).strip()
                    if reply:
                        return re.sub(r"\s+", " ", reply)
            except Exception:
                pass

        lower = clean_text.lower()
        if any(token in lower for token in ["email", "verification", "code", "authenticator", "approve"]):
            return "I am completing that verification step now."
        if any(token in lower for token in ["name", "email address", "username", "account"]):
            return "I can provide that account detail now."
        if any(token in lower for token in ["problem", "issue", "what happened", "describe"]):
            return f"I am calling about {self.support_topic or 'this issue'} and I need help fixing it."
        return "Understood. Please give me a moment while I check that."

    def _handle_support_turn(self, heard_text: str, speak_reply: bool = True) -> Dict[str, Any]:
        clean_text = re.sub(r"\s+", " ", (heard_text or "").strip())
        if not clean_text:
            return {"type": "command", "success": False, "message": "I did not hear anything for the support turn."}
        reply = self._generate_support_reply(clean_text)
        self.support_last_reply = reply
        self._set_machine_state("support_last_heard", clean_text)
        self._set_machine_state("support_last_reply", reply)
        self._save_to_memory(f"[support heard] {clean_text}", f"[support reply] {reply}", "command", True)
        if speak_reply:
            self.speak(reply)
        return {
            "type": "command",
            "success": True,
            "message": "Support reply ready.",
            "reply": reply,
            "support_mode": True,
        }

    def _handle_support_command(self, user_input: str) -> Optional[Dict[str, Any]]:
        text = re.sub(r"\s+", " ", (user_input or "").strip())
        lower = text.lower()

        start_match = re.match(r"^(?:start|enable|turn on)\s+support mode(?:\s+(?:for|about))?\s*(.*)$", text, flags=re.I)
        if start_match:
            return self._start_support_mode(start_match.group(1).strip())

        if lower in {"stop support mode", "end support mode", "disable support mode", "turn off support mode"}:
            return self._stop_support_mode()

        if lower in {"support mode status", "is support mode on"}:
            status = "on" if self.support_mode_active else "off"
            topic = f" Topic: {self.support_topic}." if self.support_topic else ""
            return {"type": "question", "success": True, "answer": f"Support mode is {status}.{topic}", "input": user_input}

        reply_match = re.match(
            r"^(?:support said|support says|answer support|reply to support|respond to support|what should i say to support(?: about)?)\s*[:,-]?\s*(.+)$",
            text,
            flags=re.I,
        )
        if reply_match:
            if not self.support_mode_active:
                self._set_support_mode(True, self.support_topic or "general support call")
            return self._handle_support_turn(reply_match.group(1).strip(), speak_reply=True)

        return None

    def handle_voice_input(self, timeout: int = 8) -> Dict[str, Any]:
        # A previous Stop click leaves the in-memory cancel flag set; clear it
        # here like process_input does so the recognizer is not killed on
        # start. The persistent kill switch is still checked by _should_stop().
        try:
            self._cancel_event.clear()
        except Exception:
            pass
        heard = self._listen_once(timeout=timeout)
        if not heard.get("success"):
            return {
                "type": "error",
                "success": False,
                "message": heard.get("error", "Voice recognition failed.")
            }
        transcript = heard.get("text", "").strip()
        if self.support_mode_active:
            result = self._handle_support_turn(transcript, speak_reply=True)
            result["_voice_input"] = transcript
            return result
        result = self.process_input(transcript)
        result["_voice_input"] = transcript
        return result

    def _listen_once(self, timeout: int = 8) -> Dict[str, Any]:
        if os.name != "nt":
            return {"success": False, "error": "Voice input is currently Windows-only."}
        script = f"""
Add-Type -AssemblyName System.Speech
$recognizer = New-Object System.Speech.Recognition.SpeechRecognitionEngine
$recognizer.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$recognizer.SetInputToDefaultAudioDevice()
$result = $recognizer.Recognize([TimeSpan]::FromSeconds({max(1, int(timeout))}))
if ($result -and $result.Text) {{
    Write-Output $result.Text
}} else {{
    Write-Error 'No speech recognized.'
    exit 1
}}
"""
        result = self._run_shell_command(script, shell_name="powershell", timeout=max(3, int(timeout) + 4))
        if result.get("success") and result.get("output"):
            return {"success": True, "text": result.get("output", "").strip()}
        raw_error = str(result.get("error", "Voice recognition failed."))
        friendly = "Voice recognition did not hear anything."
        if "default audio device" in raw_error.lower():
            friendly = "No default microphone is available for voice input."
        return {"success": False, "error": friendly}

    # ════════════════════════════════════════════════════════════════════
    # Research/Web command handler
    #
    # Routes "research X" / "look up Y" / "find out about Z" / "what's the
    # latest on W" style queries through a Search → Fetch → Summarize
    # pipeline instead of asking Mistral from training data alone. Returns
    # a citation-backed brief.
    # ════════════════════════════════════════════════════════════════════
    _RESEARCH_INTENT = re.compile(
        r"^\s*(?:research|look\s+up|find\s+out\s+about|investigate|"
        r"give\s+me\s+a\s+(?:brief|synopsis|summary)\s+on|"
        r"what(?:'s|\s+is)\s+the\s+latest(?:\s+(?:on|with|about))?)"
        r"[.,;:!? ]*\s+(.+?)\s*[\.?!]?\s*$",
        re.I,
    )
    _RESEARCH_RESULTS = 5
    _RESEARCH_TIMEOUT = 12
    _RESEARCH_UA = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124 Safari/537.36"
    )

    def _handle_research_command(self, user_input: str) -> Optional[Dict[str, Any]]:
        topic = self._extract_research_topic(user_input)
        if not topic:
            return None
        print(f"\n🔎 Research requested: {topic}")

        tavily_key = os.getenv("TAVILY_API_KEY", "").strip()
        if tavily_key:
            sources, search_errs = self._research_search_tavily(topic, tavily_key)
            backend = "tavily"
        else:
            sources, search_errs = self._research_search_ddg(topic)
            backend = "duckduckgo"

        if not sources:
            return {
                "type": "research", "success": False, "topic": topic,
                "backend": backend, "sources": [], "errors": search_errs,
                "answer": (
                    f"I couldn't find any web results for '{topic}'. "
                    "Try a different phrasing or check connectivity."
                ),
                "input": user_input,
            }

        fetched, fetch_errs = self._research_fetch_sources(sources)
        errors = list(search_errs) + list(fetch_errs)
        if not fetched:
            return {
                "type": "research", "success": False, "topic": topic,
                "backend": backend, "sources": sources, "errors": errors,
                "answer": (
                    f"Found {len(sources)} result(s) but couldn't read any of them. "
                    "Sites may be blocking automated access."
                ),
                "input": user_input,
            }

        brief, summary_err = self._research_summarize(topic, fetched)
        if summary_err:
            errors.append(summary_err)

        return {
            "type": "research", "success": True, "topic": topic,
            "backend": backend,
            "sources": [
                {"title": f["title"], "url": f["url"], "host": f["host"]}
                for f in fetched
            ],
            "answer": brief, "errors": errors, "input": user_input,
        }

    def _extract_research_topic(self, user_input: str) -> str:
        text = (user_input or "").strip()
        m = self._RESEARCH_INTENT.match(text)
        if not m:
            return ""
        topic = m.group(1).strip()
        # Drop trailing politeness ("please", "for me", "thanks").
        topic = re.sub(r"\s+(?:please|for\s+me|thanks?|thank\s+you)\s*$",
                       "", topic, flags=re.I).strip()
        # Drop a trailing period/question mark that survived ("?" is rare here
        # since the regex eats it, but punctuation-buffers like ". " might leak).
        topic = re.sub(r"[\.?!]+\s*$", "", topic).strip()
        return topic if len(topic) >= 3 else ""

    def _research_search_tavily(self, topic: str, api_key: str) -> Tuple[List[Dict[str, Any]], List[str]]:
        try:
            r = self._http.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": api_key, "query": topic,
                    "max_results": self._RESEARCH_RESULTS,
                    "search_depth": "advanced",
                    "include_answer": False,
                },
                timeout=self._RESEARCH_TIMEOUT,
            )
            r.raise_for_status()
            data = r.json()
            sources = [
                {
                    "title": (x.get("title") or "(untitled)").strip(),
                    "url": (x.get("url") or "").strip(),
                    "snippet": (x.get("content") or "")[:300],
                }
                for x in data.get("results", [])[: self._RESEARCH_RESULTS]
                if x.get("url")
            ]
            return sources, []
        except Exception as e:
            print(f"[research] tavily failed: {e}")
            return [], [f"tavily: {e}"]

    def _research_search_ddg(self, topic: str) -> Tuple[List[Dict[str, Any]], List[str]]:
        try:
            r = self._http.post(
                "https://html.duckduckgo.com/html/",
                data={"q": topic, "kl": "us-en"},
                headers={"User-Agent": self._RESEARCH_UA,
                         "Referer": "https://duckduckgo.com/"},
                timeout=self._RESEARCH_TIMEOUT,
            )
            r.raise_for_status()
            html_text = r.text
            link_re = re.compile(
                r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                re.S,
            )
            snip_re = re.compile(
                r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>',
                re.S,
            )
            links = link_re.findall(html_text)[: self._RESEARCH_RESULTS]
            snippets = snip_re.findall(html_text)[: self._RESEARCH_RESULTS]
            sources: List[Dict[str, Any]] = []
            for i, (href, title) in enumerate(links):
                real = self._research_unwrap_ddg(href)
                if not real.startswith(("http://", "https://")):
                    continue
                cleaned_title = re.sub(r"<[^>]+>", "", title).strip() or "(untitled)"
                snippet = re.sub(
                    r"<[^>]+>", "",
                    snippets[i] if i < len(snippets) else "",
                ).strip()[:300]
                sources.append({"title": cleaned_title, "url": real,
                                "snippet": snippet})
            return sources, []
        except Exception as e:
            print(f"[research] ddg failed: {e}")
            return [], [f"ddg: {e}"]

    @staticmethod
    def _research_unwrap_ddg(href: str) -> str:
        try:
            parsed = urlparse(href)
            if "duckduckgo.com" in (parsed.netloc or "") and parsed.path.startswith("/l/"):
                wrapped = parse_qs(parsed.query).get("uddg", [""])[0]
                if wrapped:
                    return unquote(wrapped)
        except Exception:
            pass
        return href

    def _research_fetch_sources(self, sources: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[str]]:
        out: List[Dict[str, Any]] = []
        errors: List[str] = []
        for s in sources:
            url = s["url"]
            try:
                r = self._http.get(
                    url,
                    headers={"User-Agent": self._RESEARCH_UA,
                             "Accept": "text/html,application/xhtml+xml"},
                    timeout=self._RESEARCH_TIMEOUT,
                    allow_redirects=True,
                )
                r.raise_for_status()
                text = self._research_extract_text(r.text)
                if len(text) < 200:
                    errors.append(f"thin content: {url}")
                    continue
                out.append({
                    **s, "text": text[:4500],
                    "host": (urlparse(url).netloc or "").lower(),
                })
            except Exception as e:
                errors.append(f"fetch {url}: {e}")
        return out, errors

    @staticmethod
    def _research_extract_text(raw_html: str) -> str:
        cleaned = re.sub(
            r"<(script|style|noscript|svg|nav|aside|footer|header|form)[^>]*>.*</\1>",
            "", raw_html, flags=re.S | re.I,
        )
        cleaned = re.sub(r"<!--.*?-->", "", cleaned, flags=re.S)
        text = re.sub(r"<[^>]+>", " ", cleaned)
        text = html.unescape(text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def _research_summarize(self, topic: str, fetched: List[Dict[str, Any]]) -> Tuple[str, Optional[str]]:
        blocks = []
        for i, f in enumerate(fetched, 1):
            blocks.append(
                f"[{i}] {f['title']} — {f['host']}\n"
                f"URL: {f['url']}\n"
                f"{f['text']}\n"
            )
        corpus = "\n\n".join(blocks)
        prompt = (
            "You are JARVIS, a desktop research assistant.\n\n"
            f"Topic: **{topic}**\n\n"
            "Using ONLY the numbered sources below, produce a brief:\n"
            " - Lead with a 1-2 sentence headline summary.\n"
            " - 3-6 bullet takeaways, each ending with an [n] citation marker.\n"
            " - If sources disagree, note the conflict briefly.\n"
            " - End with a 'Sources' section listing each [n] title and URL.\n"
            " - Do NOT add claims your sources don't support.\n\n"
            f"--- SOURCES ---\n{corpus}\n--- END SOURCES ---\n\nBrief:"
        )
        try:
            r = self._http.post(
                f"{self.ai_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.ai_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.ai_fast_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.2,
                    "max_tokens": 900,
                },
                timeout=30,
            )
            r.raise_for_status()
            data = r.json()
            text = (data.get("choices", [{}])[0].get("message", {}).get("content")
                    or "").strip()
            if not text:
                return self._research_fallback_brief(topic, fetched), "summarize: empty response"
            return text, None
        except Exception as e:
            return self._research_fallback_brief(topic, fetched), f"summarize: {e}"

    @staticmethod
    def _research_fallback_brief(topic: str, fetched: List[Dict[str, Any]]) -> str:
        lines = [f"Research notes on **{topic}** (LLM summarize unavailable):", ""]
        for i, f in enumerate(fetched, 1):
            excerpt = re.sub(r"\s+", " ", f["text"])[:280]
            lines.append(f"{i}. [{f['title']}]({f['url']})\n   {excerpt}…")
        return "\n".join(lines)

    def _fast_answer(self, user_input: str) -> Optional[str]:
        text = (user_input or "").strip()
        lower = text.lower()
        compact = re.sub(r"[^a-z0-9]+", " ", lower).strip()
        if not lower:
            return None

        if (
            compact in {"hello", "hi", "hey", "yo", "sup", "good morning", "good afternoon", "good evening"}
            or re.fullmatch(r"h(?:e|a)?l+o+", compact)
            or re.fullmatch(r"he+y+", compact)
        ):
            return "Hello. What do you want me to do?"

        if compact in {"thanks", "thank you", "thx"}:
            return "You're welcome."

        if compact in {"who are you", "what are you"}:
            return "I am Jarvis, your desktop automation assistant."

        if (
            compact in {
                "time",
                "local time",
                "current time",
                "what time is it",
                "whats the time",
                "what is the time",
                "tell me the time",
            }
            or re.fullmatch(r"(?:what|whats|what is|tell me) (?:the )?(?:current )?(?:local )?time(?: now)?", compact)
        ):
            now_value = datetime.now()
            return f"It is {now_value.strftime('%A, %B %d, %Y %I:%M %p')}."

        if (
            compact in {"date", "today", "current date", "what date is it", "what is the date", "whats the date"}
            or re.fullmatch(r"(?:what|whats|what is|tell me) (?:the )?(?:current )?date(?: today)?", compact)
        ):
            now_value = datetime.now()
            return f"Today is {now_value.strftime('%A, %B %d, %Y')}."

        time_match = re.match(r"^(?:what\s+time\s+is\s+it\s+in|what\s+is\s+the\s+time\s+in|time\s+in|time\s+at|current\s+time\s+in)\s+(.+)$", lower)
        if time_match:
            return self._time_in_location_text(time_match.group(1).strip())

        if compact in {"the population", "population"}:
            return "Population of where?"

        return None

    def _build_direct_command_plan(self, user_input: str) -> Optional[Dict[str, Any]]:
        """Handle a few high-confidence commands without needing the model."""
        text = user_input.strip()
        lower = text.lower()

        common_sites = {
            "amazon": "https://www.amazon.com/",
            "chatgpt": "https://chatgpt.com/",
            "discord": "https://discord.com/app",
            "facebook": "https://www.facebook.com/",
            "gmail": "https://mail.google.com/mail/u/0/#inbox",
            "github": "https://github.com/",
            "google": "https://www.google.com/",
            "instagram": "https://www.instagram.com/",
            "outlook": "https://outlook.live.com/mail/0/",
            "reddit": "https://www.reddit.com/",
            "spotify": "https://open.spotify.com/",
            "steam": "https://store.steampowered.com/",
            "tiktok": "https://www.tiktok.com/",
            "twitter": "https://x.com/",
            "whatsapp": self.whatsapp_web_url,
            "whatsapp web": self.whatsapp_web_url,
            "x": "https://x.com/",
            "youtube": "https://www.youtube.com/",
        }

        direct_apps = {
            "calculator": "calculator",
            "calc": "calc",
            "cmd": "cmd",
            "command prompt": "cmd",
            "control panel": "control panel",
            "explorer": "explorer",
            "file explorer": "file explorer",
            "notepad": "notepad",
            "paint": "paint",
            "powershell": "powershell",
            "settings": "settings",
            "task manager": "task manager",
            "taskmgr": "taskmgr",
            "terminal": "terminal",
            "whatsapp app": "whatsapp",
            "chrome": "chrome",
            "edge": "edge",
            "firefox": "firefox",
            "steam": "steam",
            "camera": "camera",
            "vscode": "code",
            "code": "code",
        }

        # Bare app and site shortcuts
        if lower in direct_apps:
            return {
                "thought": f"Launch {lower} directly.",
                "plan": [{"action": "launch_app", "params": {"name": direct_apps[lower]}}],
            }
        if lower in common_sites:
            return {
                "thought": f"Open {lower} directly.",
                "plan": [{"action": "open_url", "params": {"url": common_sites[lower]}}],
            }

        # Bare control commands
        if lower in {"stop", "cancel", "pause", "resume", "kill", "exit", "quit"}:
            if lower in {"exit", "quit"}:
                return {"thought": "Exit JARVIS.", "plan": [{"action": "run_shell", "params": {"shell": "powershell", "command": "exit"}}]}
            return {"thought": f"{lower.capitalize()} current action.", "plan": [{"action": "sleep", "params": {"seconds": 0}}]}

        if lower in {"screenshot", "take screenshot", "capture screen"}:
            return {
                "thought": "Capture and inspect the current screen.",
                "plan": [{"action": "describe_screen", "params": {"question": "Describe the current screen."}}],
            }

        url_match = re.match(r"^(?:open|go to|goto|navigate to|visit|launch|start)\s+(.+)$", lower)
        if url_match:
            raw_target = text[url_match.start(1):].strip()
            target_key = re.sub(r"\s+", " ", raw_target.lower()).strip()
            if target_key in common_sites:
                return {
                    "thought": f"Open {raw_target} directly.",
                    "plan": [{"action": "open_url", "params": {"url": common_sites[target_key]}}],
                }
            if re.match(r"^https?://", raw_target, flags=re.I):
                return {
                    "thought": f"Open {raw_target} directly.",
                    "plan": [{"action": "open_url", "params": {"url": raw_target}}],
                }
            if re.match(r"^[a-z0-9.-]+\.[a-z]{2,}(/.*)?$", raw_target, flags=re.I):
                return {
                    "thought": f"Open {raw_target} directly.",
                    "plan": [{"action": "open_url", "params": {"url": f"https://{raw_target}"}}],
                }

        browser_search_match = re.match(r"^(open|launch|start)\s+(edge|chrome|firefox)\s+(?:and\s+)?search\s+(.+)$", lower)
        if browser_search_match:
            browser = browser_search_match.group(2)
            query = text[browser_search_match.start(3):].strip()
            url = "https://www.google.com/search?q=" + requests.utils.quote(query)
            args = [url]
            if browser in {"chrome", "edge"}:
                args = ["--new-tab", url]
            return {
                "thought": f"Open {browser} and search for {query}.",
                "plan": [{"action": "launch_app", "params": {"name": browser, "args": args}}],
            }
        search_in_browser_match = re.match(r"^search\s+(.+?)\s+in\s+(edge|chrome|firefox)$", lower)
        if search_in_browser_match:
            browser = search_in_browser_match.group(2)
            query = text[search_in_browser_match.start(1):search_in_browser_match.end(1)].strip()
            url = "https://www.google.com/search?q=" + requests.utils.quote(query)
            args = [url]
            if browser in {"chrome", "edge"}:
                args = ["--new-tab", url]
            return {
                "thought": f"Search for {query} in {browser}.",
                "plan": [{"action": "launch_app", "params": {"name": browser, "args": args}}],
            }

        email_inbox_match = re.match(r"^(?:open|launch|start)\s+(gmail|outlook|yahoo|proton)\s+(?:mail|email|inbox)$", lower)
        if email_inbox_match:
            provider = email_inbox_match.group(1)
            return {
                "thought": f"Open the {provider} inbox directly.",
                "plan": [{"action": "open_verification_source", "params": {"site": provider, "source": "email"}}],
            }

        verification_match = re.match(
            r"^(?:open|check|show)\s+(?:my\s+)?(?:verification|security|2fa)\s+(?:email|inbox|code|codes)(?:\s+for\s+([a-z0-9 ._-]+))?$",
            lower,
        )
        if verification_match:
            site = (verification_match.group(1) or "").strip()
            return {
                "thought": "Open the most likely verification source.",
                "plan": [{"action": "open_verification_source", "params": {"site": site, "source": "email"}}],
            }

        support_match = re.match(r"^(?:open|launch|start)\s+support\s+for\s+([a-z0-9 ._-]+)$", lower)
        if support_match:
            site = support_match.group(1).strip()
            return {
                "thought": f"Open the support page for {site}.",
                "plan": [{"action": "open_site_support", "params": {"site": site}}],
            }
        site_support_match = re.match(r"^(?:open|launch|start)\s+([a-z0-9 ._-]+)\s+support$", lower)
        if site_support_match:
            site = site_support_match.group(1).strip()
            return {
                "thought": f"Open the support page for {site}.",
                "plan": [{"action": "open_site_support", "params": {"site": site}}],
            }

        login_match = re.match(r"^(?:log in|login|sign in)\s+to\s+([a-z0-9 ._-]+)$", lower)
        if login_match:
            site = login_match.group(1).strip()
            adapter = self._site_adapter(site)
            return {
                "thought": f"Leave sign-in for {site} to the user.",
                "plan": [
                    {"action": "open_url", "params": {"url": adapter.get("url") or f"https://{site}"}},
                    {"action": "common_login", "params": {"site": site}},
                ],
            }

        if re.match(r"^(?:look|look around|look at (?:the )?screen|what(?:'s| is) on (?:the )?screen|describe (?:the )?screen)$", lower):
            return {
                "thought": "Inspect the visible screen.",
                "plan": [{"action": "describe_screen", "params": {"question": "Describe the visible screen briefly."}}],
            }

        click_at_match = re.match(r"^(?:human\s+)?(?:left\s+)?click\s+(?:at\s+)?(\d{1,4})\s*[, ]\s*(\d{1,4})$", lower)
        if click_at_match:
            return {
                "thought": "Click the requested screen coordinates.",
                "plan": [{"action": "click", "params": {"x": int(click_at_match.group(1)), "y": int(click_at_match.group(2))}}],
            }

        move_at_match = re.match(r"^(?:move|move\s+mouse|mouse\s+to)\s+(?:to\s+)?(\d{1,4})\s*[, ]\s*(\d{1,4})$", lower)
        if move_at_match:
            return {
                "thought": "Move the mouse to the requested screen coordinates.",
                "plan": [{"action": "move_mouse", "params": {"x": int(move_at_match.group(1)), "y": int(move_at_match.group(2))}}],
            }

        right_click_at_match = re.match(r"^right\s+click\s+(?:at\s+)?(\d{1,4})\s*[, ]\s*(\d{1,4})$", lower)
        if right_click_at_match:
            return {
                "thought": "Right-click the requested screen coordinates.",
                "plan": [{"action": "right_click", "params": {"x": int(right_click_at_match.group(1)), "y": int(right_click_at_match.group(2))}}],
            }

        double_click_at_match = re.match(r"^double\s+click\s+(?:at\s+)?(\d{1,4})\s*[, ]\s*(\d{1,4})$", lower)
        if double_click_at_match:
            return {
                "thought": "Double-click the requested screen coordinates.",
                "plan": [{"action": "double_click", "params": {"x": int(double_click_at_match.group(1)), "y": int(double_click_at_match.group(2))}}],
            }

        click_text_match = re.match(r"^(?:human\s+)?(?:left\s+)?click\s+(.+)$", lower)
        if click_text_match and not re.match(r"^(?:at\s+)?\d", click_text_match.group(1).strip()):
            target = text[click_text_match.start(1):].strip().strip("\"'")
            return {
                "thought": f"Find and click {target}.",
                "plan": [{"action": "find_and_click", "params": {"text": target}}],
            }

        right_click_text_match = re.match(r"^right\s+click\s+(.+)$", lower)
        if right_click_text_match and not re.match(r"^(?:at\s+)?\d", right_click_text_match.group(1).strip()):
            target = text[right_click_text_match.start(1):].strip().strip("\"'")
            return {
                "thought": f"Find and right-click {target}.",
                "plan": [{"action": "find_and_click", "params": {"text": target}}, {"action": "right_click", "params": {}}],
            }

        double_click_text_match = re.match(r"^double\s+click\s+(.+)$", lower)
        if double_click_text_match and not re.match(r"^(?:at\s+)?\d", double_click_text_match.group(1).strip()):
            target = text[double_click_text_match.start(1):].strip().strip("\"'")
            return {
                "thought": f"Find and double-click {target}.",
                "plan": [{"action": "find_and_click", "params": {"text": target}}, {"action": "double_click", "params": {}}],
            }

        scroll_match = re.match(r"^scroll\s+(up|down)(?:\s+(\d{1,2}))?$", lower)
        if scroll_match:
            direction = scroll_match.group(1)
            amount = int(scroll_match.group(2) or 5)
            return {
                "thought": f"Scroll {direction}.",
                "plan": [{"action": "scroll", "params": {"direction": direction, "clicks": amount}}],
            }

        press_match = re.match(r"^press\s+([a-z0-9 _+-]+)$", lower)
        if press_match:
            key = press_match.group(1).strip().replace(" ", "")
            if "+" in key:
                return {
                    "thought": f"Press hotkey {key}.",
                    "plan": [{"action": "hotkey", "params": {"keys": [part for part in key.split("+") if part]}}],
                }
            return {"thought": f"Press {key}.", "plan": [{"action": "press_key", "params": {"key": key}}]}

        type_match = re.match(r"^(?:type|write)\s+(.+)$", lower)
        if type_match:
            payload = text[type_match.start(1):].strip()
            return {
                "thought": "Type the requested text.",
                "plan": [{"action": "type_text", "params": {"text": payload}}],
            }

        if re.match(r"^(install|setup)\s+steam$", lower):
            setup_path = os.path.join(self.download_dir, "SteamSetup.exe")
            return {
                "thought": "Download and run the official Steam installer.",
                "plan": [
                    {"action": "download_file", "params": {"url": "https://cdn.akamai.steamstatic.com/client/installer/SteamSetup.exe", "path": setup_path}},
                    {"action": "launch_installer", "params": {"path": setup_path}},
                    {"action": "common_installer_flow", "params": {"timeout": 180}},
                ],
            }

        app_match = re.match(r"^(?:open|launch|start)\s+(.+?)(?:\s+app)?$", lower)
        if app_match:
            app_key = re.sub(r"\s+", " ", app_match.group(1)).strip()
            if app_key in direct_apps:
                app_name = direct_apps[app_key]
                return {
                    "thought": f"Launch {app_key} directly.",
                    "plan": [{"action": "launch_app", "params": {"name": app_name}}],
                }
        if re.match(r"^(open|launch|start)\s+steam(?:(?:\s+app)|(?:\s+client))?$", lower):
            return {"thought": "Launch Steam directly.", "plan": [{"action": "launch_app", "params": {"name": "steam"}}]}
        browser_match = re.match(r"^(open|launch|start)\s+(edge|chrome|firefox)(?:\s+browser)?$", lower)
        if browser_match:
            browser = browser_match.group(2)
            return {"thought": f"Launch {browser} directly.", "plan": [{"action": "launch_app", "params": {"name": browser}}]}
        if re.match(r"^(open|launch|start)\s+settings(?:(?:\s+app)|(?:\s+window))?$", lower):
            return {"thought": "Open Windows Settings directly.", "plan": [{"action": "launch_app", "params": {"name": "settings"}}]}

        if "steam" in lower and self._contains_download_request(lower):
            return {
                "thought": "Download the official Steam installer directly from Steam's CDN.",
                "plan": [
                    {
                        "action": "download_file",
                        "params": {
                            "url": "https://cdn.akamai.steamstatic.com/client/installer/SteamSetup.exe",
                            "path": os.path.join(self.download_dir, "SteamSetup.exe")
                        }
                    },
                ],
            }

        archive_match = re.search(r'([A-Za-z]:\\[^"\r\n]+?\.(zip|tar|gz|bz2|xz|tgz)|[^\s"]{1,300}\.(zip|tar|gz|bz2|xz|tgz))', text, flags=re.I) if any(word in lower for word in ["extract", "unzip", "unpack"]) else None
        if archive_match and any(word in lower for word in ["extract", "unzip", "unpack"]):
            return {
                "thought": "Extract the requested archive directly.",
                "plan": [{"action": "extract_archive", "params": {"path": archive_match.group(1)}}]
            }

        installer_match = re.search(r'([A-Za-z]:\\[^"\r\n]+?\.(exe|msi|cmd|bat|ps1)|[^\s"]{1,300}\.(exe|msi|cmd|bat|ps1))', text, flags=re.I) if any(word in lower for word in ["install", "run", "launch", "open"]) else None
        if installer_match and any(word in lower for word in ["install", "run", "launch", "open"]):
            return {
                "thought": "Launch the requested installer or executable directly.",
                "plan": [{"action": "launch_installer", "params": {"path": installer_match.group(1)}}]
            }

        if lower.startswith("list processes") or lower.startswith("show processes"):
            return {
                "thought": "List running processes.",
                "plan": [{"action": "process_control", "params": {"operation": "list"}}]
            }

        search_match = re.match(r"^search\s+(.+)$", lower)
        if search_match:
            query = search_match.group(1).strip()
            if query:
                url = "https://www.google.com/search?q=" + requests.utils.quote(query)
                return {"thought": f"Search the web for {query}.", "plan": [{"action": "open_url", "params": {"url": url}}]}

        if lower in {"time", "what time is it", "whats the time", "what's the time"}:
            return {"thought": "Check the local system time.", "plan": [{"action": "run_shell", "params": {"shell": "powershell", "command": "Get-Date"}}]}

        if "list my downloads folder" in lower:
            cmd = (
                f"Get-ChildItem -Force -File '{self.download_dir}' "
                "| Sort-Object LastWriteTime -Descending "
                "| Select-Object -First 80 Name,Length,LastWriteTime"
            )
            return {"thought": "List the files in the Downloads folder.", "plan": [{"action": "run_shell", "params": {"shell": "powershell", "command": cmd}}]}

        if "show my ip address" in lower:
            return {
                "thought": "Fetch the current public IP address.",
                "plan": [{"action": "run_shell", "params": {"shell": "powershell", "command": "Invoke-RestMethod -Uri 'https://api.ipify.org'"}}],
            }

        # IMP-5 (Block 13): Arabic direct commands - open/launch parity
        # for the common sites/apps above, plus screenshot and the bare
        # control words. Arabic names resolve to the same English keys
        # the maps above use, so the produced plans are identical.
        ar_text = text.strip()
        ar_sites = {
            "\u064a\u0648\u062a\u064a\u0648\u0628": "youtube", "\u062c\u0648\u062c\u0644": "google", "\u063a\u0648\u063a\u0644": "google",
            "\u0641\u064a\u0633\u0628\u0648\u0643": "facebook", "\u0641\u064a\u0633 \u0628\u0648\u0643": "facebook",
            "\u0627\u0646\u0633\u062a\u063a\u0631\u0627\u0645": "instagram", "\u0627\u0646\u0633\u062a\u0642\u0631\u0627\u0645": "instagram", "\u0625\u0646\u0633\u062a\u063a\u0631\u0627\u0645": "instagram",
            "\u062a\u0648\u064a\u062a\u0631": "twitter", "\u0648\u0627\u062a\u0633\u0627\u0628": "whatsapp", "\u0648\u0627\u062a\u0633 \u0627\u0628": "whatsapp",
            "\u062c\u064a\u0645\u064a\u0644": "gmail", "\u062c\u064a\u062a\u0647\u0627\u0628": "github", "\u063a\u064a\u062a\u0647\u0627\u0628": "github",
            "\u0631\u064a\u062f\u064a\u062a": "reddit", "\u0633\u0628\u0648\u062a\u064a\u0641\u0627\u064a": "spotify", "\u0623\u0645\u0627\u0632\u0648\u0646": "amazon",
            "\u0627\u0645\u0627\u0632\u0648\u0646": "amazon", "\u062f\u064a\u0633\u0643\u0648\u0631\u062f": "discord", "\u062a\u064a\u0643 \u062a\u0648\u0643": "tiktok",
            "\u062a\u064a\u0643\u062a\u0648\u0643": "tiktok", "\u0633\u062a\u064a\u0645": "steam", "\u0622\u0648\u062a\u0644\u0648\u0643": "outlook",
        }
        ar_apps = {
            "\u0627\u0644\u0645\u0641\u0643\u0631\u0629": "notepad", "\u0627\u0644\u062d\u0627\u0633\u0628\u0629": "calculator", "\u0627\u0644\u0622\u0644\u0629 \u0627\u0644\u062d\u0627\u0633\u0628\u0629": "calculator",
            "\u0627\u0644\u0625\u0639\u062f\u0627\u062f\u0627\u062a": "settings", "\u0627\u0644\u0627\u0639\u062f\u0627\u062f\u0627\u062a": "settings", "\u0627\u0644\u0643\u0627\u0645\u064a\u0631\u0627": "camera",
            "\u0643\u0631\u0648\u0645": "chrome", "\u062c\u0648\u062c\u0644 \u0643\u0631\u0648\u0645": "chrome", "\u0641\u0627\u064a\u0631\u0641\u0648\u0643\u0633": "firefox",
            "\u0625\u064a\u062f\u062c": "edge", "\u0627\u0644\u0631\u0633\u0627\u0645": "paint", "\u0627\u0644\u0637\u0644\u0627\u0621": "paint",
            "\u0645\u0633\u062a\u0643\u0634\u0641 \u0627\u0644\u0645\u0644\u0641\u0627\u062a": "file explorer", "\u0625\u062f\u0627\u0631\u0629 \u0627\u0644\u0645\u0647\u0627\u0645": "task manager", "\u0645\u062f\u064a\u0631 \u0627\u0644\u0645\u0647\u0627\u0645": "task manager",
            "\u0645\u0648\u062c\u0647 \u0627\u0644\u0623\u0648\u0627\u0645\u0631": "cmd", "\u0627\u0644\u0637\u0631\u0641\u064a\u0629": "terminal", "\u0644\u0648\u062d\u0629 \u0627\u0644\u062a\u062d\u0643\u0645": "control panel",
        }
        if ar_text in ar_sites:
            _site_key = ar_sites[ar_text]
            return {
                "thought": f"Open {_site_key} directly.",
                "plan": [{"action": "open_url", "params": {"url": common_sites[_site_key]}}],
            }
        if ar_text in ar_apps:
            _app_key = ar_apps[ar_text]
            return {
                "thought": f"Launch {_app_key} directly.",
                "plan": [{"action": "launch_app", "params": {"name": direct_apps[_app_key]}}],
            }
        if ar_text in {"\u0644\u0642\u0637\u0629 \u0634\u0627\u0634\u0629", "\u062e\u0630 \u0644\u0642\u0637\u0629 \u0634\u0627\u0634\u0629", "\u0627\u0644\u062a\u0642\u0637 \u0644\u0642\u0637\u0629 \u0634\u0627\u0634\u0629", "\u0635\u0648\u0631 \u0627\u0644\u0634\u0627\u0634\u0629", "\u062a\u0635\u0648\u064a\u0631 \u0627\u0644\u0634\u0627\u0634\u0629", "\u062e\u0630 \u0635\u0648\u0631\u0629 \u0644\u0644\u0634\u0627\u0634\u0629"}:
            return {
                "thought": "Capture and inspect the current screen.",
                "plan": [{"action": "describe_screen", "params": {"question": "Describe the current screen."}}],
            }
        if ar_text in {"\u0627\u063a\u0644\u0627\u0642", "\u0625\u063a\u0644\u0627\u0642", "\u0627\u064a\u0642\u0627\u0641", "\u0625\u064a\u0642\u0627\u0641", "\u062a\u0648\u0642\u0641", "\u0625\u0644\u063a\u0627\u0621", "\u0627\u0644\u063a\u0627\u0621", "\u0625\u064a\u0642\u0627\u0641 \u0645\u0624\u0642\u062a", "\u0627\u064a\u0642\u0627\u0641 \u0645\u0624\u0642\u062a", "\u0627\u0633\u062a\u0626\u0646\u0627\u0641", "\u062e\u0631\u0648\u062c", "\u0625\u0646\u0647\u0627\u0621", "\u0627\u0646\u0647\u0627\u0621"}:
            if ar_text in {"\u062e\u0631\u0648\u062c", "\u0625\u0646\u0647\u0627\u0621", "\u0627\u0646\u0647\u0627\u0621"}:
                return {"thought": "Exit JARVIS.", "plan": [{"action": "run_shell", "params": {"shell": "powershell", "command": "exit"}}]}
            return {"thought": "Control current action.", "plan": [{"action": "sleep", "params": {"seconds": 0}}]}
        ar_open = re.match(r"^(?:\u0627\u0641\u062a\u062d|\u0627\u0641\u062a\u062d\u064a|\u0634\u063a\u0651?\u0644)\s+(.+)$", ar_text)
        if ar_open:
            _target = re.sub(r"^(?:\u0645\u0648\u0642\u0639|\u062a\u0637\u0628\u064a\u0642)\s+", "", ar_open.group(1).strip()).strip()
            if _target in ar_sites:
                _site_key = ar_sites[_target]
                return {
                    "thought": f"Open {_site_key} directly.",
                    "plan": [{"action": "open_url", "params": {"url": common_sites[_site_key]}}],
                }
            if _target in ar_apps:
                _app_key = ar_apps[_target]
                return {
                    "thought": f"Launch {_app_key} directly.",
                    "plan": [{"action": "launch_app", "params": {"name": direct_apps[_app_key]}}],
                }
            if re.match(r"^https?://", _target, flags=re.I):
                return {
                    "thought": f"Open {_target} directly.",
                    "plan": [{"action": "open_url", "params": {"url": _target}}],
                }
            if re.match(r"^[a-z0-9.-]+\.[a-z]{2,}(/.*)?$", _target, flags=re.I):
                return {
                    "thought": f"Open {_target} directly.",
                    "plan": [{"action": "open_url", "params": {"url": f"https://{_target}"}}],
                }

        return None
    
    def _take_screenshot(self) -> ImageGrab.Image:
        """Take screenshot with multiple fallbacks.

        Priority:
        1. pyautogui.screenshot() — works in RDP sessions, coordinates
           match pyautogui mouse space (primary monitor only).
        2. ImageGrab.grab() — primary monitor only (no all_screens to
           avoid multi-monitor coordinate mismatch with pyautogui).
        3. mss — works in headless / service environments.
        4. Blank image as last resort.
        """
        try:
            return pyautogui.screenshot()
        except Exception:
            pass
        try:
            return ImageGrab.grab()
        except Exception:
            pass
        try:
            import mss
            with mss.mss() as sct:
                monitor = sct.monitors[1]  # primary monitor
                raw = sct.grab(monitor)
                return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        except Exception:
            pass
        gdi_img = self._capture_gdi_screenshot()
        if gdi_img is not None:
            return gdi_img
        return Image.new("RGB", (self.screen_width, self.screen_height), color=(240, 240, 240))

    def _capture_gdi_screenshot(self) -> Optional[Image.Image]:
        """Capture screen buffer directly via Windows GDI BitBlt."""
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            gdi32 = ctypes.windll.gdi32
            w = user32.GetSystemMetrics(0) or self.screen_width
            h = user32.GetSystemMetrics(1) or self.screen_height
            hdc_screen = user32.GetDC(0)
            if not hdc_screen:
                return None
            hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
            hbm = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
            gdi32.SelectObject(hdc_mem, hbm)
            gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, 0, 0, 0x00CC0020 | 0x40000000)
            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [
                    ('biSize', wintypes.DWORD),
                    ('biWidth', wintypes.LONG),
                    ('biHeight', wintypes.LONG),
                    ('biPlanes', wintypes.WORD),
                    ('biBitCount', wintypes.WORD),
                    ('biCompression', wintypes.DWORD),
                    ('biSizeImage', wintypes.DWORD),
                    ('biXPelsPerMeter', wintypes.LONG),
                    ('biYPelsPerMeter', wintypes.LONG),
                    ('biClrUsed', wintypes.DWORD),
                    ('biClrImportant', wintypes.DWORD),
                ]
            bmi = BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.biWidth = w
            bmi.biHeight = -h
            bmi.biPlanes = 1
            bmi.biBitCount = 32
            bmi.biCompression = 0
            buf = ctypes.create_string_buffer(w * h * 4)
            lines = gdi32.GetDIBits(hdc_mem, hbm, 0, h, buf, ctypes.byref(bmi), 0)
            gdi32.DeleteObject(hbm)
            gdi32.DeleteDC(hdc_mem)
            user32.ReleaseDC(0, hdc_screen)
            if lines > 0:
                return Image.frombuffer('RGBA', (w, h), buf, 'raw', 'BGRA', 0, 1).convert('RGB')
        except Exception:
            pass
        return None

    def _invalidate_ocr_cache(self) -> None:
        with self._cache_lock:
            self._ocr_cache = {"ts": 0.0, "results": []}

    def _run_ocr_pipeline(self, image: ImageGrab.Image, max_age: float = 1.5) -> List[Dict]:
        """Run OCR with a short-lived cache to avoid repeated full-screen scans."""
        now = time.time()
        with self._cache_lock:
            cache = self._ocr_cache
            if cache.get("results") and (now - float(cache.get("ts", 0.0))) < max_age:
                return list(cache["results"])

        results = self._ocr_local_tesseract(image)
        if not results and self.use_cloud:
            if self.ocr_provider == 'google' and self.google_api_key:
                results = self._ocr_google_vision(image)
            elif self._uses_ai_vision():
                results = self._ocr_mistral_vision(image)

        with self._cache_lock:
            self._ocr_cache = {"ts": now, "results": results}
        return results

    def _image_to_vision_payload(self, image: ImageGrab.Image) -> str:
        """Compress screenshot before sending to vision models."""
        working = image.convert("RGB")
        width, height = working.size
        max_width = 1280
        if width > max_width:
            ratio = max_width / float(width)
            working = working.resize((max_width, max(1, int(height * ratio))), Image.Resampling.LANCZOS)
        buffered = io.BytesIO()
        working.save(buffered, format="JPEG", quality=82, optimize=True)
        return base64.b64encode(buffered.getvalue()).decode("utf-8")

    def _ensure_tesseract_ready(self) -> bool:
        if self._tesseract_ready is not None:
            return self._tesseract_ready
        try:
            import pytesseract
        except Exception:
            self._tesseract_ready = False
            if not self._tesseract_warning_shown:
                print("Local OCR unavailable: pytesseract is not installed.")
                self._tesseract_warning_shown = True
            return False

        candidates = [
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            shutil.which("tesseract") or "",
        ]
        for candidate in candidates:
            if candidate and os.path.exists(candidate):
                try:
                    pytesseract.pytesseract.tesseract_cmd = candidate
                except Exception:
                    pass
                tessdata_dir = os.path.join(os.path.dirname(candidate), "tessdata")
                if os.path.isdir(tessdata_dir):
                    os.environ["TESSDATA_PREFIX"] = tessdata_dir
                self._tesseract_ready = True
                return True

        self._tesseract_ready = False
        if not self._tesseract_warning_shown:
            print("Local OCR unavailable: Tesseract is not installed.")
            self._tesseract_warning_shown = True
        return False
    
    def _ocr_google_vision(self, image: ImageGrab.Image) -> List[Dict]:
        """
        FAST Google Cloud Vision OCR (Cloud-based)
        Free tier: 1000 units/month
        """
        try:
            # Convert image to base64
            buffered = io.BytesIO()
            image.save(buffered, format="PNG")
            img_base64 = base64.b64encode(buffered.getvalue()).decode('utf-8')
            
            # Google Vision API request
            url = f"https://vision.googleapis.com/v1/images:annotate?key={self.google_api_key}"
            
            payload = {
                "requests": [{
                    "image": {"content": img_base64},
                    "features": [{"type": "TEXT_DETECTION"}]
                }]
            }
            
            response = requests.post(url, json=payload, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                if 'responses' in data and data['responses']:
                    text_annotations = data['responses'][0].get('textAnnotations', [])
                    
                    results = []
                    if text_annotations:
                        # First item is full text, rest are individual words
                        for i, annotation in enumerate(text_annotations[1:]):  # Skip full text
                            vertices = annotation.get('boundingPoly', {}).get('vertices', [])
                            if len(vertices) >= 2:
                                x = vertices[0].get('x', 0)
                                y = vertices[0].get('y', 0)
                                width = vertices[2].get('x', 0) - x if len(vertices) > 2 else 100
                                height = vertices[2].get('y', 0) - y if len(vertices) > 2 else 50
                                
                                results.append({
                                    "text": annotation.get('description', ''),
                                    "x": x + width // 2,
                                    "y": y + height // 2,
                                    "confidence": 0.95  # Google doesn't provide confidence
                                })
                    
                    print(f"📊 Google OCR: Found {len(results)} text elements")
                    return results
            
            return []
            
        except Exception as e:
            print(f"⚠️ Google Vision error: {e}")
            return []
    
    def _ocr_mistral_vision(self, image: ImageGrab.Image) -> List[Dict]:
        """Use the configured AI vision model for OCR with estimated positions.

        Prompts the model to return each text element with its approximate
        pixel coordinates so ``find_and_click`` can target the right spot
        rather than always clicking screen-center.
        """
        try:
            width, height = image.size
            img_base64 = self._image_to_vision_payload(image)

            # Dimensions of the image the model actually sees (after resize
            # in _image_to_vision_payload).
            vis_w = min(width, 1280)
            vis_h = int(height * vis_w / width) if width > 1280 else height

            prompt = (
                "You are a precise OCR engine. For every visible text element "
                "in this screenshot, output exactly one line in the format:\n"
                "x_center,y_center|text\n"
                "where x_center and y_center are approximate pixel positions "
                f"within a {vis_w}x{vis_h} image (0,0 is top-left). "
                "Output ONLY coordinate|text lines, nothing else. "
                "Do not add commentary or markdown."
            )

            response_data = self._chat_completion(
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_base64}"}}
                    ]
                }],
                model=self.ai_vision_model,
                max_tokens=2000,
                timeout=20,
                use_fallbacks=False
            )

            if not response_data:
                return []

            text = self._extract_message_text(response_data)
            results: List[Dict] = []

            # Scale factors to map from the resized vision image back to
            # the original screenshot (which matches pyautogui coords).
            sx = width / vis_w
            sy = height / vis_h

            for line in text.split("\n"):
                line = line.strip()
                if "|" not in line:
                    continue
                coords_part, text_part = line.split("|", 1)
                try:
                    parts = coords_part.strip().split(",")
                    x = int(float(parts[0].strip()) * sx)
                    y = int(float(parts[1].strip()) * sy)
                    x = max(0, min(x, self.screen_width - 1))
                    y = max(0, min(y, self.screen_height - 1))
                    results.append({
                        "text": text_part.strip(),
                        "x": x,
                        "y": y,
                        "confidence": 0.6,
                        "method": f"{self.ai_provider}_vision"
                    })
                except (ValueError, IndexError):
                    continue

            print(f"📊 AI OCR: Found {len(results)} text elements")
            return results

        except Exception as e:
            print(f"⚠️ AI Vision error: {e}")
            return []
    
    def _screen_text_snapshot(self, screenshot: Optional[ImageGrab.Image] = None, limit: int = 40) -> List[str]:
        image = screenshot or self._take_screenshot()
        ocr_results = self._run_ocr_pipeline(image)

        lines: List[str] = []
        seen = set()
        for result in ocr_results:
            text = re.sub(r"\s+", " ", str(result.get("text") or "")).strip()
            if not text:
                continue
            key = text.lower()
            if key in seen:
                continue
            seen.add(key)
            lines.append(text)
            if len(lines) >= max(1, int(limit)):
                break
        return lines

    def _ocr_local_tesseract(self, image: ImageGrab.Image) -> List[Dict]:
        """
        Local Tesseract OCR (Fallback)
        """
        if not self._ensure_tesseract_ready():
            return []
        try:
            import pytesseract

            img_cv = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
            data = pytesseract.image_to_data(img_cv, output_type=pytesseract.Output.DICT)

            results = []
            for i in range(len(data['text'])):
                text = data['text'][i].strip()
                if text:
                    confidence_value = 0.0
                    try:
                        confidence_value = float(data['conf'][i]) / 100.0
                    except Exception:
                        confidence_value = 0.0
                    results.append({
                        "text": text,
                        "x": data['left'][i] + data['width'][i] // 2,
                        "y": data['top'][i] + data['height'][i] // 2,
                        "confidence": confidence_value
                    })

            print(f"Local OCR: Found {len(results)} text elements")
            return results
        except Exception as e:
            if not self._tesseract_warning_shown:
                print(f"Local OCR error: {e}")
                self._tesseract_warning_shown = True
            return []

    def _fallback_screen_description(self, question: str, screenshot: Optional[ImageGrab.Image] = None) -> str:
        lines = self._screen_text_snapshot(screenshot=screenshot, limit=24)
        if not lines:
            return "I could not extract a reliable screen description from the current view."
        preview = "; ".join(lines[:10])
        if len(lines) > 10:
            preview += "; ..."
        return f"I could not use full vision on this screen, but I can read visible text. I found: {preview}"
    
    def _find_text_fast(self, target_text: str) -> Optional[Dict]:
        """
        FAST Cloud-based text finding
        Returns coordinates of found text
        """
        print(f"🔍 FAST Cloud OCR: Looking for '{target_text}'")
        start_time = time.time()
        
        try:
            # Take screenshot
            screenshot = self._take_screenshot()
            ocr_results = self._run_ocr_pipeline(screenshot)
            
            elapsed = time.time() - start_time
            print(f"⏱️ OCR Time: {elapsed:.2f}s")
            
            # Search for target text with normalized/fuzzy matching.
            target_lower = target_text.lower()
            target_norm = re.sub(r"[^a-z0-9]+", "", target_lower)
            target_words = [w for w in re.split(r"\s+", target_lower) if w]
            for result in ocr_results:
                text = (result.get('text') or "").lower()
                text_norm = re.sub(r"[^a-z0-9]+", "", text)
                if target_lower in text or (target_norm and target_norm in text_norm):
                    print(f"✅ Found '{result['text']}' at ({result['x']}, {result['y']})")
                    return {
                        "x": result['x'],
                        "y": result['y'],
                        "text": result['text'],
                        "confidence": result.get('confidence', 0.8),
                        "method": "ocr"
                    }

            # Multi-word phrase search across horizontally adjacent OCR tokens on same line
            if len(target_words) > 1 and len(ocr_results) > 1:
                for i in range(len(ocr_results)):
                    r0 = ocr_results[i]
                    if target_words[0] in (r0.get('text') or '').lower():
                        match_count = 1
                        total_x = r0.get('x', 0)
                        total_y = r0.get('y', 0)
                        for j in range(i + 1, min(i + len(target_words) + 2, len(ocr_results))):
                            rj = ocr_results[j]
                            if abs(rj.get('y', 0) - r0.get('y', 0)) < 15 and target_words[match_count] in (rj.get('text') or '').lower():
                                match_count += 1
                                total_x += rj.get('x', 0)
                                total_y += rj.get('y', 0)
                                if match_count == len(target_words):
                                    avg_x = total_x // match_count
                                    avg_y = total_y // match_count
                                    print(f"✅ Found multi-word phrase '{target_text}' at ({avg_x}, {avg_y})")
                                    return {
                                        "x": avg_x,
                                        "y": avg_y,
                                        "text": target_text,
                                        "confidence": 0.85,
                                        "method": "ocr_phrase"
                                    }
            
            if os.getenv("JARVIS_OCR_DEBUG", "0") == "1":
                samples = [r.get("text", "") for r in ocr_results[:20]]
                print(f"🔎 OCR sample: {samples}")
            print(f"❌ Text '{target_text}' not found")
            return None
            
        except Exception as e:
            print(f"⚠️ Text finding error: {e}")
            return None

    def _find_text_fast_in_rect(self, target_text: str, bbox: Tuple[int, int, int, int]) -> Optional[Dict]:
        """OCR a specific screen region and find target text."""
        try:
            screenshot = ImageGrab.grab(bbox=bbox)
            ocr_results = self._run_ocr_pipeline(screenshot, max_age=0.75)

            target_lower = target_text.lower()
            for result in ocr_results:
                if target_lower in result['text'].lower():
                    return {
                        "x": result['x'] + bbox[0],
                        "y": result['y'] + bbox[1],
                        "text": result['text'],
                        "confidence": result.get('confidence', 0.8),
                        "method": "cloud_ocr_rect"
                    }
            return None
        except Exception:
            return None
    
    def _cleanup_temp_files(self):
        """Delete temporary files."""
        for file_path in self.temp_files:
            try:
                if os.path.exists(file_path):
                    os.remove(file_path)
            except Exception:
                pass
        self.temp_files.clear()

    def cancel(self) -> None:
        """Request cancellation of the current task."""
        self._cancel_event.set()
        self.clear_live_focus_box()
        try:
            if self._pw_page is not None:
                try:
                    self._pw_page.evaluate("window.stop()")
                except Exception:
                    pass
            if self._pw_context is not None and self._using_playwright:
                try:
                    self._pw_context.close()
                except Exception:
                    pass
                finally:
                    self._pw_context = None
                    self._pw_page = None
                    self._using_playwright = False
                    self._web_context_active = False
        except Exception:
            pass

    def _sleep_with_cancel(self, seconds: float) -> bool:
        """Sleep in short slices so the stop button can interrupt long waits."""
        end = time.time() + max(0.0, float(seconds))
        while time.time() < end:
            if self._should_stop():
                return False
            time.sleep(min(0.1, end - time.time()))
        return not self._should_stop()

    def _wait_if_paused(self) -> bool:
        """Hold while the pause flag is set (SPEC S10: the PAUSE flag holds
        Jarvis between steps until resume). Returns False when a stop is
        requested while waiting, so kill-during-pause still aborts."""
        while True:
            if self._should_stop():
                return False
            if not self.is_paused():
                return True
            time.sleep(0.1)

    def _open_url_system(self, url: str) -> Dict[str, Any]:
        """Open a URL with the configured browser or system fallback when Playwright is unavailable."""
        clean_url = (url or "").strip()
        if not clean_url:
            return {"success": False, "error": "Missing URL"}
        try:
            chrome_path = getattr(self, "browser_executable_path", "") or ""
            if not chrome_path or not os.path.exists(chrome_path):
                chrome_path = self._discover_chrome_path() if hasattr(self, "_discover_chrome_path") else ""
            if chrome_path and os.path.exists(chrome_path):
                subprocess.Popen([chrome_path, clean_url])
                self._web_context_active = False
                self._using_playwright = False
                return {"success": True, "system_browser": True, "browser": "chrome", "url": clean_url}
        except Exception:
            pass

        try:
            if hasattr(os, "startfile"):
                os.startfile(clean_url)
            else:
                subprocess.Popen(["cmd", "/c", "start", "", clean_url])
            self._web_context_active = False
            self._using_playwright = False
            return {"success": True, "system_browser": True, "url": clean_url}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _launch_local_app(self, name: str, args: Optional[List[str]] = None) -> Dict[str, Any]:
        """Launch a local app using common Windows aliases."""
        args = args or []
        target = (name or "").strip()
        if not target:
            return {"success": False, "error": "Missing app name"}

        app_map = {
            "notepad": "notepad.exe",
            "steam": "steam.exe",
            "edge": "msedge.exe",
            "chrome": self.browser_executable_path if getattr(self, "browser_executable_path", "") and os.path.exists(self.browser_executable_path) else "chrome.exe",
            "firefox": "firefox.exe",
            "calculator": "calc.exe",
            "calc": "calc.exe",
            "whatsapp": "WhatsApp.exe",
            "settings": "ms-settings:",
            "file explorer": "explorer.exe",
            "explorer": "explorer.exe",
            "cmd": "cmd.exe",
            "powershell": "powershell.exe",
        }
        normalized = target.lower().strip()
        target = app_map.get(normalized, target)
        window_hint = self._window_hint_for_app(normalized or target)

        if (
            not target.startswith("ms-settings:")
            and not re.match(r"^https?://", target, flags=re.I)
            and target.lower().endswith(".exe")
            and not os.path.isabs(target)
        ):
            discovered_target = self._discover_windows_app_path(normalized or target, target)
            if discovered_target:
                target = discovered_target

        # Avoid false positives for missing desktop executables (e.g., steam.exe not installed).
        if (
            not target.startswith("ms-settings:")
            and not re.match(r"^https?://", target, flags=re.I)
            and target.lower().endswith(".exe")
            and not os.path.isabs(target)
            and shutil.which(target) is None
        ):
            return {"success": False, "error": f"App not found: {name} ({target})"}

        try:
            if target.startswith("ms-settings:"):
                if hasattr(os, "startfile"):
                    os.startfile(target)
                else:
                    subprocess.Popen(["cmd", "/c", "start", "", target])
            elif re.match(r"^https?://", target, flags=re.I):
                return self._open_url_system(target)
            else:
                subprocess.Popen([target, *args])
            if window_hint:
                self._last_window_hint = window_hint
                self._focus_window_by_title(window_hint, timeout=4.0)
            return {"success": True, "message": f"Launched {name}"}
        except Exception:
            try:
                subprocess.Popen(["cmd", "/c", "start", "", target, *args])
                if window_hint:
                    self._last_window_hint = window_hint
                    self._focus_window_by_title(window_hint, timeout=4.0)
                return {"success": True, "message": f"Launched {name}", "fallback": True}
            except Exception as e:
                return {"success": False, "error": str(e)}

    def _run_shell_command(self, command: str, shell_name: str = "powershell", timeout: int = 60, elevate: bool = False) -> Dict[str, Any]:
        """Run a non-interactive shell command and capture its output."""
        cmd = (command or "").strip()
        if not cmd:
            return {"success": False, "error": "Missing shell command"}

        shell_name = (shell_name or "powershell").strip().lower()
        if elevate and os.name == "nt":
            if shell_name == "cmd":
                temp_ext = ".cmd"
                launcher = "cmd.exe"
                launcher_args = ["/c", "{script}"]
            else:
                temp_ext = ".ps1"
                launcher = "powershell.exe"
                launcher_args = ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "{script}"]
            fd, temp_path = tempfile.mkstemp(suffix=temp_ext, text=True)
            os.close(fd)
            with open(temp_path, "w", encoding="utf-8") as fh:
                fh.write(cmd)
            self.temp_files.append(temp_path)
            arg_parts = [part.format(script=temp_path) for part in launcher_args]
            arg_list = " ".join([f'"{part}"' if " " in part else part for part in arg_parts])
            ps = (
                f"$p = Start-Process -FilePath '{launcher}' -ArgumentList '{arg_list}' -Verb RunAs -Wait -PassThru; "
                "if ($p) { Write-Output $p.ExitCode }"
            )
            elevated = self._run_shell_command(ps, shell_name="powershell", timeout=timeout + 30, elevate=False)
            if elevated.get("success"):
                elevated["message"] = "Elevated command completed"
            return elevated
        if shell_name == "cmd":
            shell_cmd = ["cmd", "/c", cmd]
        else:
            shell_cmd = ["powershell", "-NoProfile", "-Command", cmd]

        stdout_path = ""
        stderr_path = ""
        return_code = -1

        def _remove_captures():
            for capture_path in (stdout_path, stderr_path):
                try:
                    if capture_path and os.path.exists(capture_path):
                        os.remove(capture_path)
                except Exception:
                    pass

        try:
            stdout_fd, stdout_path = tempfile.mkstemp(prefix="jarvis-shell-", suffix=".out")
            stderr_fd, stderr_path = tempfile.mkstemp(prefix="jarvis-shell-", suffix=".err")
            os.close(stdout_fd)
            os.close(stderr_fd)

            aborted = None
            with open(stdout_path, "wb") as stdout_handle, open(stderr_path, "wb") as stderr_handle:
                proc = subprocess.Popen(
                    shell_cmd,
                    stdout=stdout_handle,
                    stderr=stderr_handle,
                    text=False
                )
                start = time.time()
                while proc.poll() is None:
                    if self._should_stop():
                        aborted = {"success": False, "error": "Cancelled"}
                        break
                    if time.time() - start > timeout:
                        aborted = {"success": False, "error": f"Timed out after {timeout}s"}
                        break
                    time.sleep(0.1)
                if aborted is not None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2)
                    except Exception:
                        proc.kill()
                        try:
                            proc.wait(timeout=2)
                        except Exception:
                            pass
                else:
                    return_code = proc.returncode
            if aborted is not None:
                _remove_captures()
                return aborted
        except Exception as e:
            _remove_captures()
            return {"success": False, "error": str(e)}

        def _read_capture(path: str, limit: int) -> str:
            if not path or not os.path.exists(path):
                return ""
            try:
                with open(path, "rb") as fh:
                    data = fh.read(limit + 1)
                truncated = len(data) > limit
                if truncated:
                    data = data[:limit]
                text_data = data.decode("utf-8", errors="replace").strip()
                if truncated:
                    text_data += "\n...[output truncated]..."
                return text_data
            except Exception:
                return ""

        stdout = _read_capture(stdout_path, 24000)
        stderr = _read_capture(stderr_path, 16000)
        _remove_captures()

        result: Dict[str, Any] = {
            "success": return_code == 0,
            "returncode": return_code,
        }
        if stdout:
            result["output"] = stdout[:2000]
        if return_code != 0:
            err_msg = stderr or stdout or f"Command failed with code {return_code}"
            if cmd.lower().startswith(("mkdir ", "md ")) and "already exists" in err_msg.lower():
                result["success"] = True
                result["message"] = f"Directory already exists: {cmd}"
                return result
            result["error"] = err_msg
            if (
                os.name == "nt"
                and self.auto_elevate
                and not elevate
                and self._looks_like_permission_error(result["error"])
            ):
                self._set_machine_state("last_elevation_retry", f"run_shell:{cmd[:120]}")
                elevated = self._run_shell_command(cmd, shell_name=shell_name, timeout=timeout + 30, elevate=True)
                if elevated.get("success"):
                    elevated["message"] = elevated.get("message") or "Automatically reran the command with elevation."
                    elevated["auto_elevated"] = True
                return elevated
        elif stderr:
            clipped_stderr = stderr[:1000]
            result["stderr"] = clipped_stderr
            # PowerShell can emit permission errors on stderr while still returning exit code 0.
            if self._looks_like_permission_error(stderr):
                result["success"] = False
                result["error"] = clipped_stderr
                if os.name == "nt" and self.auto_elevate and not elevate:
                    self._set_machine_state("last_elevation_retry", f"run_shell:{cmd[:120]}")
                    elevated = self._run_shell_command(cmd, shell_name=shell_name, timeout=timeout + 30, elevate=True)
                    if elevated.get("success"):
                        elevated["message"] = elevated.get("message") or "Automatically reran the command with elevation."
                        elevated["auto_elevated"] = True
                    return elevated
        return result

    def _download_file(self, url: str, dest_path: Optional[str] = None, timeout: int = 180) -> Dict[str, Any]:
        """Download a file directly, with cancellation support."""
        target_url = (url or "").strip()
        if not target_url:
            return {"success": False, "error": "Missing download URL"}

        if dest_path:
            output_path = os.path.abspath(os.path.expandvars(dest_path))
        else:
            filename = self._filename_from_url(target_url, "download.bin")
            output_path = os.path.join(self.download_dir, filename)

        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        temp_path = output_path + ".part"

        try:
            with requests.get(target_url, stream=True, timeout=timeout, allow_redirects=True) as response:
                response.raise_for_status()
                with open(temp_path, "wb") as fh:
                    for chunk in response.iter_content(chunk_size=1024 * 128):
                        if self._should_stop():
                            try:
                                fh.close()
                            except Exception:
                                pass
                            try:
                                os.remove(temp_path)
                            except Exception:
                                pass
                            return {"success": False, "error": "Cancelled"}
                        if chunk:
                            fh.write(chunk)
            if os.path.exists(output_path):
                try:
                    os.remove(output_path)
                except Exception:
                    pass
            os.replace(temp_path, output_path)
            return {"success": True, "message": f"Downloaded to {output_path}", "path": output_path}
        except Exception as e:
            try:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
            except Exception:
                pass
            return {"success": False, "error": str(e)}

    def _open_local_file(self, path: str) -> Dict[str, Any]:
        """Open a local file with the default Windows handler."""
        raw = (path or "").strip().strip('"')
        if not raw:
            return {"success": False, "error": "Missing file path"}
        target = self._resolve_path(raw)
        if not os.path.exists(target):
            return {"success": False, "error": f"File not found: {target}"}
        try:
            if hasattr(os, "startfile"):
                os.startfile(target)
            else:
                subprocess.Popen(["cmd", "/c", "start", "", target])
            return {"success": True, "message": f"Opened {target}", "path": target}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _resolve_path(self, path: str, base_dir: Optional[str] = None) -> str:
        raw = (path or "").strip().strip('"')
        expanded = os.path.expandvars(os.path.expanduser(raw))
        if os.path.isabs(expanded):
            return os.path.abspath(expanded)
        anchor = base_dir or os.getcwd()
        return os.path.abspath(os.path.join(anchor, expanded))

    def _file_operation(
        self,
        operation: str,
        path: str,
        dest: Optional[str] = None,
        text: str = "",
        encoding: str = "utf-8",
        max_chars: int = 20000,
    ) -> Dict[str, Any]:
        """Perform common file-system operations."""
        op = (operation or "").strip().lower()
        if op in {"write", "create", "save", "write_file", "create_file", "write_text"} or not op:
            op = "write_text"
        elif op in {"read", "read_file", "load", "open"}:
            op = "read_text"
        elif op in {"append", "add"}:
            op = "append_text"
        elif op in {"delete_file", "remove", "rm"}:
            op = "delete"
        elif op in {"make_dir", "create_dir", "folder"}:
            op = "mkdir"
        target = self._resolve_path(path)
        dest_path = self._resolve_path(dest) if dest else ""

        try:
            if op == "list":
                if not os.path.isdir(target):
                    return {"success": False, "error": f"Directory not found: {target}"}
                entries = []
                for name in sorted(os.listdir(target))[:200]:
                    full = os.path.join(target, name)
                    kind = "dir" if os.path.isdir(full) else "file"
                    size = ""
                    if os.path.isfile(full):
                        try:
                            size = str(os.path.getsize(full))
                        except Exception:
                            size = "?"
                    entries.append(f"{kind}\t{name}\t{size}".rstrip())
                return {
                    "success": True,
                    "message": f"Listed {len(entries)} item(s) in {target}",
                    "output": "\n".join(entries) if entries else "(empty directory)",
                    "path": target,
                }

            if op == "exists":
                exists = os.path.exists(target)
                return {"success": True, "message": f"{target} exists: {exists}", "exists": exists}

            if op == "mkdir":
                os.makedirs(target, exist_ok=True)
                return {"success": True, "message": f"Created directory {target}", "path": target}

            if op == "read_text":
                if not os.path.isfile(target):
                    return {"success": False, "error": f"File not found: {target}"}
                with open(target, "r", encoding=encoding, errors="replace") as fh:
                    content = fh.read(max_chars)
                return {"success": True, "message": f"Read {target}", "output": content, "path": target}

            if op == "write_text":
                if os.path.isdir(target):
                    return {"success": True, "message": f"Directory exists: {target}", "path": target}
                clean_text = text or ""
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "w", encoding=encoding) as fh:
                    fh.write(clean_text)
                return {"success": True, "message": f"Wrote {target}", "path": target}

            if op == "append_text":
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "a", encoding=encoding) as fh:
                    fh.write(text or "")
                return {"success": True, "message": f"Appended to {target}", "path": target}

            if op == "copy":
                if not dest_path:
                    return {"success": False, "error": "Missing destination path"}
                os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                if os.path.isdir(target):
                    shutil.copytree(target, dest_path, dirs_exist_ok=True)
                else:
                    shutil.copy2(target, dest_path)
                return {"success": True, "message": f"Copied to {dest_path}", "path": dest_path}

            if op == "move":
                if not dest_path:
                    return {"success": False, "error": "Missing destination path"}
                os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                shutil.move(target, dest_path)
                return {"success": True, "message": f"Moved to {dest_path}", "path": dest_path}

            if op == "delete":
                if not os.path.exists(target):
                    return {"success": True, "message": f"Already missing: {target}", "path": target}
                if os.path.isdir(target):
                    shutil.rmtree(target)
                else:
                    os.remove(target)
                return {"success": True, "message": f"Deleted {target}", "path": target}

            return {"success": False, "error": f"Unknown file operation: {operation}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _extract_archive_safely(self, archive_path: str, dest_dir: str) -> None:
        """Extract a zip/tar archive guaranteeing members stay inside
        dest_dir (no ../, absolute, or link-based escapes). Raises
        tarfile.FilterError when a member would escape, so the caller can
        refuse instead of falling back to a less safe extractor."""
        if os.path.splitext(archive_path)[1].lower() == ".zip":
            with zipfile.ZipFile(archive_path) as zf:
                zf.extractall(dest_dir)
            return
        with tarfile.open(archive_path) as tf:
            tf.extractall(dest_dir, filter="data")

    def _extract_archive(self, path: str, dest: Optional[str] = None) -> Dict[str, Any]:
        """Extract a local archive into a destination folder."""
        archive_path = self._resolve_path(path)
        if not os.path.isfile(archive_path):
            return {"success": False, "error": f"Archive not found: {archive_path}"}

        if dest:
            dest_dir = self._resolve_path(dest)
        else:
            base_name = re.sub(r"(\.tar\.gz|\.tar\.bz2|\.tar\.xz|\.tgz|\.zip|\.tar|\.gz|\.bz2|\.xz)$", "", os.path.basename(archive_path), flags=re.I)
            dest_dir = os.path.join(os.path.dirname(archive_path), base_name or "extracted")
        os.makedirs(dest_dir, exist_ok=True)

        try:
            self._extract_archive_safely(archive_path, dest_dir)
        except tarfile.FilterError:
            return {"success": False, "error": "Archive contains entries that would be written outside the destination folder."}
        except Exception as exc:
            ext = os.path.splitext(archive_path)[1].lower()
            # zipfile already extracts zip archives safely; a failure here is a
            # real error (corrupt or encrypted zip), so never fall back to an
            # unsandboxed PowerShell extraction with interpolated paths.
            if ext == ".zip":
                return {"success": False, "error": f"Could not extract archive: {exc}"}
            try:
                subprocess.run(["tar", "-xf", archive_path, "-C", dest_dir], check=True, capture_output=True, text=True)
            except Exception as e:
                return {"success": False, "error": str(e)}

        items = sorted(os.listdir(dest_dir))[:50]
        return {
            "success": True,
            "message": f"Extracted archive to {dest_dir}",
            "output": "\n".join(items) if items else "(empty extraction)",
            "path": dest_dir,
        }

    def _common_login(self, site: str, url: str = "") -> Dict[str, Any]:
        return {"success": False, "requires_user": True,
                "message": "Sign in directly in your browser. Keep your password and verification codes out of chat."}

    def _common_installer_flow(self, timeout: int = 180) -> Dict[str, Any]:
        labels = ["I Agree", "Agree", "Accept", "Yes", "Next", "Install", "Continue", "Finish", "Launch", "Complete"]
        clicks = []
        end = time.time() + max(10, int(timeout))
        idle_cycles = 0
        while time.time() < end:
            if self._should_stop():
                return {"success": False, "error": "Cancelled"}
            clicked = None
            for label in labels:
                if self._uia_find_and_click(label, timeout=1):
                    clicked = label
                    clicks.append(label)
                    idle_cycles = 0
                    time.sleep(0.8)
                    break
            if clicked:
                continue
            idle_cycles += 1
            if idle_cycles >= 4:
                break
            time.sleep(0.5)
        if clicks:
            return {"success": True, "message": f"Handled installer flow with: {', '.join(clicks[:12])}"}
        return {
            "success": False,
            "error": "Installer flow needs review.",
            "requires_user": True,
            "message": "Installer flow needs review. Check the installer window, then resume if needed.",
        }

    def _launch_installer(
        self,
        path: str,
        args: Optional[List[str]] = None,
        wait: bool = False,
        timeout: int = 600,
        elevate: bool = False,
    ) -> Dict[str, Any]:
        """Launch a local installer or executable file."""
        target = self._resolve_path(path)
        if not os.path.exists(target):
            return {"success": False, "error": f"Installer not found: {target}"}

        args = [str(a) for a in (args or [])]
        ext = os.path.splitext(target)[1].lower()
        if ext == ".msi":
            cmd = ["msiexec", "/i", target, *args]
        elif ext in {".bat", ".cmd"}:
            cmd = ["cmd", "/c", target, *args]
        elif ext == ".ps1":
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", target, *args]
        else:
            cmd = [target, *args]

        if elevate and os.name == "nt":
            exe = cmd[0]
            arg_list = " ".join([f'"{part}"' if " " in part else part for part in cmd[1:]])
            safe_exe = exe.replace("'", "''")
            safe_arg_list = arg_list.replace("'", "''")
            try:
                if safe_arg_list:
                    ps = (
                        f"$p = Start-Process -FilePath '{safe_exe}' -ArgumentList '{safe_arg_list}' -Verb RunAs -PassThru; "
                        "if ($p) { Write-Output $p.Id }"
                    )
                else:
                    ps = (
                        f"$p = Start-Process -FilePath '{safe_exe}' -Verb RunAs -PassThru; "
                        "if ($p) { Write-Output $p.Id }"
                    )
                result = self._run_shell_command(ps, shell_name="powershell", timeout=30)
                if result.get("success"):
                    return {"success": True, "message": f"Launched elevated installer {target}", "output": result.get("output", ""), "path": target}
                return {"success": False, "error": result.get("error", "Failed to launch elevated installer.")}
            except Exception as e:
                return {"success": False, "error": str(e)}

        try:
            proc = subprocess.Popen(cmd)
        except Exception as e:
            error_text = str(e)
            if os.name == "nt" and self.auto_elevate and not elevate and self._looks_like_permission_error(error_text):
                self._set_machine_state("last_elevation_retry", f"launch_installer:{target}")
                elevated_result = self._launch_installer(target, args=args, wait=wait, timeout=timeout, elevate=True)
                if elevated_result.get("success"):
                    elevated_result["auto_elevated"] = True
                return elevated_result
            return {"success": False, "error": error_text}

        if not wait:
            return {"success": True, "message": f"Launched installer {target}", "pid": proc.pid, "path": target}

        start = time.time()
        while proc.poll() is None:
            if self._should_stop():
                try:
                    proc.terminate()
                except Exception:
                    pass
                return {"success": False, "error": "Cancelled"}
            if time.time() - start > timeout:
                try:
                    proc.terminate()
                except Exception:
                    pass
                return {"success": False, "error": f"Installer timed out after {timeout}s"}
            time.sleep(0.2)

        return {
            "success": proc.returncode == 0,
            "message": f"Installer finished with code {proc.returncode}",
            "returncode": proc.returncode,
            "path": target
        }

    def _is_process_running(self, pid: Optional[int] = None, name: str = "") -> bool:
        try:
            if pid:
                result = subprocess.run(
                    ["tasklist", "/FI", f"PID eq {int(pid)}"],
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                output = result.stdout or ""
                return str(int(pid)) in output and "No tasks are running" not in output
            if name:
                image = name if str(name).lower().endswith(".exe") else f"{name}.exe"
                result = subprocess.run(
                    ["tasklist", "/FI", f"IMAGENAME eq {image}"],
                    capture_output=True,
                    text=True,
                    timeout=10
                )
                output = result.stdout or ""
                return image.lower() in output.lower() and "No tasks are running" not in output
        except Exception:
            return False
        return False

    def _process_control(
        self,
        operation: str,
        pid: Optional[int] = None,
        name: str = "",
        timeout: int = 60,
    ) -> Dict[str, Any]:
        """Inspect or control Windows processes."""
        op = (operation or "").strip().lower()
        proc_name = (name or "").strip()

        try:
            if op == "list":
                cmd = "Get-Process | Sort-Object ProcessName | Select-Object -First 200 ProcessName,Id,MainWindowTitle | ConvertTo-Json -Compress"
                if proc_name:
                    safe_proc_name = proc_name.replace("'", "''")
                    cmd = (
                        f"Get-Process -Name '{safe_proc_name}' -ErrorAction SilentlyContinue | "
                        "Select-Object ProcessName,Id,MainWindowTitle | ConvertTo-Json -Compress"
                    )
                result = self._run_shell_command(cmd, shell_name="powershell", timeout=20)
                if result.get("success") and not result.get("output"):
                    result["output"] = "[]"
                return result

            if op in {"kill", "stop"}:
                if pid:
                    cmd = ["taskkill", "/PID", str(int(pid)), "/T", "/F"]
                elif proc_name:
                    clean_name = proc_name.replace('"', "")
                    image = clean_name if clean_name.lower().endswith(".exe") else f"{clean_name}.exe"
                    cmd = ["taskkill", "/IM", image, "/T", "/F"]
                else:
                    return {"success": False, "error": "Need pid or process name"}
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
                if result.returncode == 0:
                    return {"success": True, "message": (result.stdout or "Process stopped").strip()}
                error_text = (result.stderr or result.stdout or "Failed to stop process").strip()
                if os.name == "nt" and self.auto_elevate and self._looks_like_permission_error(error_text):
                    self._set_machine_state("last_elevation_retry", f"process_kill:{' '.join(cmd)}")
                    elevated = self._run_shell_command(" ".join(cmd), shell_name="cmd", timeout=30, elevate=True)
                    if elevated.get("success"):
                        return {
                            "success": True,
                            "message": elevated.get("output") or "Process stopped (elevated).",
                            "auto_elevated": True,
                        }
                return {"success": False, "error": error_text}

            if op in {"status", "is_running"}:
                running = self._is_process_running(pid=pid, name=proc_name)
                label = f"PID {pid}" if pid else (proc_name or "process")
                return {"success": True, "message": f"{label} running: {running}", "running": running}

            if op == "wait":
                end = time.time() + max(1, int(timeout))
                while time.time() < end:
                    if self._should_stop():
                        return {"success": False, "error": "Cancelled"}
                    running = self._is_process_running(pid=pid, name=proc_name)
                    if not running:
                        label = f"PID {pid}" if pid else (proc_name or "process")
                        return {"success": True, "message": f"{label} has exited"}
                    time.sleep(0.25)
                return {"success": False, "error": f"Process still running after {timeout}s"}

            return {"success": False, "error": f"Unknown process operation: {operation}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _wait_for_file(self, path: str, timeout: int = 60, state: str = "exists") -> Dict[str, Any]:
        target = self._resolve_path(path)
        desired_exists = (state or "exists").strip().lower() != "missing"
        end = time.time() + max(1, int(timeout))
        while time.time() < end:
            if self._should_stop():
                return {"success": False, "error": "Cancelled"}
            exists = os.path.exists(target)
            if exists == desired_exists:
                message = f"File {'found' if exists else 'absent'}: {target}"
                return {"success": True, "message": message, "path": target}
            time.sleep(0.25)
        return {"success": False, "error": f"Timed out waiting for file state on {target}"}

    def _wait_for_window(self, title: str, timeout: int = 30) -> Dict[str, Any]:
        wanted = (title or "").strip()
        if not wanted:
            return {"success": False, "error": "Missing window title"}
        try:
            import pygetwindow as gw
        except Exception as e:
            return {"success": False, "error": str(e)}

        end = time.time() + max(1, int(timeout))
        while time.time() < end:
            if self._should_stop():
                return {"success": False, "error": "Cancelled"}
            try:
                wins = self._windows_matching_title(wanted, gw)
                if wins:
                    self._activate_window_handle(wins[0])
                    self._last_window_hint = (getattr(wins[0], "title", "") or wanted).strip() or wanted
                    return {"success": True, "message": f"Window found: {wins[0].title}"}
            except Exception:
                pass
            time.sleep(0.25)
        return {"success": False, "error": f"Timed out waiting for window titled '{wanted}'"}

    def _ensure_playwright(self) -> bool:
        if not self.use_playwright:
            return False
        try:
            if self._pw is None:
                from playwright.sync_api import sync_playwright
                self._pw = sync_playwright().start()
            if self._pw_context is None:
                os.makedirs(self.profile_dir, exist_ok=True)
                launch_kwargs = {
                    "user_data_dir": self.profile_dir,
                    "headless": False,
                    "accept_downloads": True,
                    "downloads_path": self.download_dir,
                }
                launch_errors = []

                if self.browser_executable_path and os.path.exists(self.browser_executable_path):
                    try:
                        self._pw_context = self._pw.chromium.launch_persistent_context(
                            executable_path=self.browser_executable_path,
                            **launch_kwargs,
                        )
                        self.browser_launch_target = self.browser_executable_path
                    except Exception as e:
                        launch_errors.append(f"chrome executable failed: {e}")

                if self._pw_context is None and self.browser_channel:
                    try:
                        self._pw_context = self._pw.chromium.launch_persistent_context(
                            channel=self.browser_channel,
                            **launch_kwargs,
                        )
                        self.browser_launch_target = self.browser_channel
                    except Exception as e:
                        launch_errors.append(f"{self.browser_channel} channel failed: {e}")

                if self._pw_context is None:
                    self._pw_context = self._pw.chromium.launch_persistent_context(**launch_kwargs)
                    self.browser_launch_target = "chromium"
                    if launch_errors:
                        self._pw_err = "; ".join(launch_errors)
            if not self._pw_context.pages:
                self._pw_page = self._pw_context.new_page()
            else:
                self._pw_page = self._pw_context.pages[0]
            if self.browser_launch_target != "chromium":
                self._pw_err = ""
            self._using_playwright = True
            return True
        except Exception as e:
            self._pw_err = str(e)
            self._using_playwright = False
            return False

    def _focus_active_target(self) -> None:
        if self._web_context_active and self._using_playwright:
            return
        hint = (self._last_window_hint or "").strip()
        if not hint:
            return
        try:
            self._focus_window_by_title(hint, timeout=1.5)
            time.sleep(0.08)
        except Exception:
            pass

    def _ensure_uia(self) -> bool:
        if self._uia_available is not None:
            return self._uia_available
        try:
            import uiautomation as _auto  # type: ignore
            _ = _auto.GetRootControl()
            self._uia_available = True
            return True
        except Exception:
            self._uia_available = False
            return False

    def _uia_find_and_click(self, text: str, timeout: int = 6) -> bool:
        if not self._ensure_uia():
            return False
        try:
            import uiautomation as auto  # type: ignore
            root = auto.GetRootControl()

            end = time.time() + timeout
            while time.time() < end:
                if self._should_stop():
                    return False
                found = None

                def _match(ctrl, _depth):
                    nonlocal found
                    name = (ctrl.Name or "").strip()
                    if name and text.lower() in name.lower():
                        found = ctrl
                        return True
                    return False

                root.FindControl(_match, searchDepth=8)
                if found:
                    try:
                        found.Click()
                        return True
                    except Exception:
                        pass
                time.sleep(0.3)
        except Exception:
            return False
        return False

    def shutdown(self) -> None:
        try:
            if self._phonebot_server is not None:
                try:
                    self._phonebot_server.shutdown()
                    self._phonebot_server.server_close()
                except Exception:
                    pass
                self._phonebot_server = None
                self._phonebot_thread = None
            if self._pw_context is not None:
                self._pw_context.close()
            if self._pw is not None:
                self._pw.stop()
            if self._http is not None:
                self._http.close()
        except Exception:
            pass
        for name in ("_kill_switch", "_audit_log", "_phase4_sc"):
            close = getattr(getattr(self, name, None), "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass
        # IMP-2: graceful shutdown removes the owner registry row.
        self._deregister_job_owner()

    def _quick_classify_input(self, user_input: str) -> Optional[Tuple[str, str]]:
        user_lower = (user_input or "").lower().strip()
        if not user_lower:
            return None

        # Check direct command plan first
        if self._build_direct_command_plan(user_input):
            return "command", "Direct command shortcut"

        question_starters = (
            "what ", "what's ", "whats ", "when ", "where ", "where's ", "wheres ",
            "who ", "who's ", "whos ", "why ", "how ", "which ",
            "is ", "are ", "can ", "could ", "would ", "should ",
            "do ", "does ", "did ", "will ", "shall ", "may ", "might ",
            "tell me ", "explain ", "describe ", "define ", "meaning of ",
            "translate ", "summarize ", "calculate ", "compute ",
            "give me ", "help me understand ", "how to ", "how do ",
            "capital of ", "population of ", "distance to ", "history of ",
            "and what ", "and when ", "and how ", "and who ", "and why ", "and where ",
            "and is ", "and are ", "and can ", "and do ", "and does ", "and did ",
        )
        if user_lower.endswith("?") or user_lower.startswith(question_starters):
            return "question", "Heuristic question"
        if re.match(r"^(what\s+time|time\s+in|current\s+time\s+in|date|what\s+date)", user_lower):
            return "question", "Time/date heuristic"
        # IMP-5 (Block 13): Arabic question detection - an Arabic
        # question mark or an interrogative opener. Arabic commands are
        # already claimed above via _build_direct_command_plan and in
        # process_input via the dedicated Arabic handlers.
        if re.search(r"[\u0600-\u06FF]", user_lower):
            if user_lower.rstrip().endswith(("\u061F", "?")) or re.match(
                r"^(?:\u0645\u0627|\u0645\u0627\u0630\u0627|\u0645\u062a\u0649|\u0623\u064a\u0646|\u0627\u064a\u0646|\u0645\u0646|\u0644\u0645\u0627\u0630\u0627|\u0643\u064a\u0641|\u0647\u0644|\u0643\u0645|\u0623\u064a|\u0627\u064a)\b",
                user_lower,
            ):
                return "question", "Arabic question heuristic"
        lookup_nouns = (
            "population",
            "the population",
            "capital",
            "the capital",
            "weather",
            "price",
            "the price",
            "stock price",
            "definition",
            "meaning",
            "synonym",
            "antonym",
            "news",
            "the news",
            "latest news",
            "headlines",
            "the headlines",
            "score",
            "the score",
            "scores",
        )
        if user_lower.startswith(lookup_nouns):
            return "question", "Short lookup question"

        command_verbs = (
            "open",
            "launch",
            "start",
            "download",
            "dowload",
            "downlod",
            "search",
            "turn",
            "enable",
            "disable",
            "set",
            "show",
            "list",
            "create",
            "make",
            "write",
            "append",
            "copy",
            "move",
            "delete",
            "remove",
            "extract",
            "unzip",
            "install",
            "run",
            "stop",
            "kill",
            "resume",
            "continue",
            "investigate",
            "fix",
            "troubleshoot",
            "build",
            "pause",
            "close",
            "exit",
            "quit",
            "mute",
            "unmute",
            "restart",
            "reboot",
            "clear",
            "clean",
            "capture",
            "screenshot",
            "scroll",
            "click",
            "press",
            "type",
        )
        stripped_for_cmd = re.sub(
            r"^(in|inside|on|at|from|using|within)\s+(?:the\s+)?(?:folder|directory|dir|path|desktop|workspace|downloads)?\s*[\w\\/._-]*[,:]?\s*",
            "",
            user_lower
        )
        for verb in command_verbs:
            if user_lower == verb or user_lower.startswith(verb + " ") or stripped_for_cmd == verb or stripped_for_cmd.startswith(verb + " "):
                return "command", "Heuristic command"
        return None
    
    def _classify_input(self, user_input: str) -> Tuple[str, str]:
        """Classify if input is a question or command."""
        user_lower = user_input.lower().strip()
        quick = self._quick_classify_input(user_input)
        if quick:
            return quick
        if self._last_was_question and user_lower in {"yes", "yeah", "y", "no", "nope", "nah"}:
            return "command", "Follow-up to a question"
        if not self.ai_api_key:
            return "question", "No model available"
        prompt = f"""Classify this input as either a question or a command.
Return JSON: {{"type":"question|command","action_request":true|false,"reason":"..."}}.
Guidance:
- If the user is asking for information, it's a question.
- If the user is asking you to do something, it's a command.
Context: previous response was a question: {self._last_was_question}
Input: {user_input}
"""
        try:
            response_data = self._chat_completion(
                messages=[{"role": "user", "content": prompt}],
                model=self.ai_fast_model,
                json_mode=True,
                temperature=0.0,
                max_tokens=40,
                timeout=4,
                use_fallbacks=False
            )
            if response_data:
                data = self._parse_json_response(self._extract_message_text(response_data))
                action_req = bool(data.get("action_request"))
                t = (data.get("type") or "").strip()
                if action_req:
                    return "command", data.get("reason", "action_request")
                if t in {"question", "command"}:
                    return t, data.get("reason", "model")
        except Exception:
            pass
        return "question", "Default to question"

    def _should_web_search(self, question: str) -> Tuple[bool, str, str]:
        """Decide if web search is needed and return (use_web, query, reason)."""
        if not self.serpapi_key:
            return False, "", "missing key"
        lower = (question or "").strip().lower()
        if not lower:
            return False, "", "empty"

        local_patterns = (
            r"\bwhat time\b",
            r"\bwhat date\b",
            r"\btoday's date\b",
            r"\bdate today\b",
            r"\bwhat day is (it|today)\b",
            r"\bon my (screen|desktop|pc|computer)\b",
            r"\bwho are you\b",
            r"\bwhat are you\b",
            r"\bwhat do you see\b",
            r"\bdescribe (the )?screen\b",
        )
        if any(re.search(pattern, lower) for pattern in local_patterns):
            return False, "", "local question"

        web_patterns = (
            r"\bnews\b",
            r"\blatest\b",
            r"\bcurrent\b",
            r"\bright now\b",
            r"\btoday\b",
            r"\byesterday\b",
            r"\bweather\b",
            r"\bforecast\b",
            r"\bscore\b",
            r"\bscores\b",
            r"\bprice of\b",
            r"\bstock price\b",
            r"\bwho won\b",
            r"\bwho is winning\b",
            r"\bwhen is the next\b",
            r"\bhow much is (?:bitcoin|btc|eth|sol|dollar|euro|gold)\b",
            r"\brelease date\b",
            r"\bupcoming\b",
            r"\b20(2[5-9]|3[0-9])\b",
        )
        if any(re.search(pattern, lower) for pattern in web_patterns):
            return True, question, "heuristic web"

        return False, "", "offline_knowledge"

    def _web_search(self, query: str, num_results: int = 5) -> List[Dict[str, str]]:
        """Search the web using SerpAPI and return organic results."""
        if not self.serpapi_key:
            return []
        try:
            response = requests.get(
                "https://serpapi.com/search.json",
                params={
                    "engine": "google",
                    "q": query,
                    "num": num_results,
                    "api_key": self.serpapi_key,
                },
                timeout=15
            )
            if response.status_code != 200:
                return []
            data = response.json()
            results = []
            for item in data.get("organic_results", [])[:num_results]:
                results.append({
                    "title": item.get("title", ""),
                    "link": item.get("link", ""),
                    "snippet": item.get("snippet", "") or item.get("snippet_highlighted_words", "")
                })
            return results
        except Exception:
            return []

    def _answer_question(self, question: str, force_web: bool = False) -> str:
        """Answer a question using the configured AI provider, optionally with web search."""
        fast = self._fast_answer(question)
        if fast:
            return fast
        if not self.ai_api_key:
            return f"I need a {self.ai_provider.title()} API key to answer questions."
        memory = self._relevant_memory_context(question)
        use_web, query, _reason = (False, "", "")
        if force_web:
            use_web, query = True, question
        else:
            use_web, query, _reason = self._should_web_search(question)

        memory_part = f"\nRelevant Memory:\n{memory}\n" if memory else ""

        if use_web:
            results = self._web_search(query or question, num_results=6)
            if results:
                sources_text = "\n".join(
                    [f"- {r['title']} | {r['link']} | {r['snippet']}" for r in results]
                )
                prompt = f"""Use the following web results to answer the question.
Do NOT include any URLs or links in the response. Summarize plainly.{memory_part}
Question: {question}

Web results:
{sources_text}

Answer:"""
            else:
                prompt = f"""I attempted a web search but got no results.
Answer as best you can, and say what is missing.{memory_part}
Question: {question}

Answer:"""
        else:
            prompt = f"""Answer the following question concisely, accurately, and helpfully:{memory_part}
Question: {question}

Answer:"""
        
        # Include recent conversation turns so follow-ups ("and when did this happen?") have full context
        messages = []
        if self._recent_chat_history:
            messages.extend(self._recent_chat_history[-4:])
        messages.append({"role": "user", "content": prompt})

        try:
            response_data = self._chat_completion(
                messages=messages,
                model=self.ai_fast_model if not use_web else self.ai_model,
                temperature=0.4,
                max_tokens=250,
                timeout=8 if not use_web else 12,
                use_fallbacks=False
            )
            if response_data:
                return self._extract_message_text(response_data)
            return f"Sorry, I couldn't answer that right now. (Error: {self._last_ai_error})"
            
        except Exception as e:
            return f"Error: {str(e)}"

    def _ensure_tts(self):
        if self._tts is not None or self._tts_init_attempted:
            return self._tts
        self._tts_init_attempted = True
        if pyttsx3 is not None:
            try:
                self._tts = pyttsx3.init()
            except Exception:
                self._tts = None
        return self._tts

    def _extract_spoken_sentence(self, raw_text: str) -> str:
        """Extract a clean, natural single spoken sentence for voice TTS output."""
        if not raw_text:
            return ""
        text = str(raw_text).strip()
        # Remove code blocks
        text = re.sub(r"```[\s\S]*?```", "", text)
        # Remove inline code
        text = re.sub(r"`([^`]+)`", r"\1", text)
        # Remove markdown links [text](url) -> text
        text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
        # Remove markdown headers
        text = re.sub(r"^#+\s*", "", text, flags=re.MULTILINE)
        # Remove bold / italic markers
        text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
        text = re.sub(r"\*([^*]+)\*", r"\1", text)
        text = re.sub(r"__([^_]+)__", r"\1", text)
        # Remove bullet markers
        text = re.sub(r"^\s*[-*•>]\s+", "", text, flags=re.MULTILINE)
        text = re.sub(r"^\s*\d+\.\s+", "", text, flags=re.MULTILINE)
        # Normalize whitespace
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return ""

        # Match first sentence ending in . ! or ?
        match = re.search(r"^([^.!?]+[.!?])(?:\s+|$)", text)
        if match:
            first_sentence = match.group(1).strip()
            # If the first sentence is very short, combine with second sentence
            if len(first_sentence) < 25 and len(text) > len(first_sentence):
                remainder = text[len(first_sentence):].strip()
                second_match = re.search(r"^([^.!?]+[.!?])(?:\s+|$)", remainder)
                if second_match:
                    combined = f"{first_sentence} {second_match.group(1).strip()}"
                    if len(combined) <= 180:
                        return combined
            if len(first_sentence) <= 180:
                return first_sentence
            return first_sentence[:177].rstrip() + "..."

        if len(text) <= 140:
            return text
        truncated = text[:137]
        last_space = truncated.rfind(" ")
        if last_space > 60:
            truncated = truncated[:last_space]
        return truncated.rstrip() + "..."

    def get_speech_line(self, result: Dict[str, Any]) -> str:
        """Generate a short, natural spoken line for a result without another model call."""
        if result.get("spoken_summary"):
            return self._extract_spoken_sentence(str(result.get("spoken_summary")))
        if result.get("reply"):
            return self._extract_spoken_sentence(str(result.get("reply")))
        if result.get("type") == "question":
            answer = str(result.get("answer") or "").strip()
            if answer:
                return self._extract_spoken_sentence(answer)
        if result.get("type") == "command":
            message = str(result.get("message") or result.get("error") or "").strip()
            if message:
                return self._extract_spoken_sentence(message)
        message = str(result.get("message") or "").strip()
        if message:
            return self._extract_spoken_sentence(message)
        return "Done." if result.get("success") else "That did not work."

    def speak(self, text: str) -> None:
        tts = self._ensure_tts()
        if not text or tts is None:
            return
        try:
            tts.say(text)
            tts.runAndWait()
        except Exception:
            pass

    def set_live_navigation_mode(self, active: bool) -> None:
        self.live_navigation_only = bool(active)
        self._set_machine_state("live_navigation_only", "on" if self.live_navigation_only else "off")
        if not self.live_navigation_only:
            self.clear_live_focus_box()

    def set_live_navigation_voice(self, active: bool) -> None:
        self.live_navigation_voice = bool(active)

    def set_live_focus_box(self, x: int, y: int, width: int, height: int, label: str = "") -> None:
        box = {
            "x": max(0, int(x)),
            "y": max(0, int(y)),
            "width": max(1, int(width)),
            "height": max(1, int(height)),
            "label": re.sub(r"\s+", " ", (label or "").strip())[:80],
            "updated_at": time.time(),
        }
        with self._live_box_lock:
            self.live_navigation_box = box

    def clear_live_focus_box(self) -> None:
        with self._live_box_lock:
            self.live_navigation_box = None

    def get_live_focus_box(self) -> Optional[Dict[str, Any]]:
        with self._live_box_lock:
            if not self.live_navigation_box:
                return None
            return dict(self.live_navigation_box)

    def _handle_live_mode_command(self, user_input: str) -> Optional[Dict[str, Any]]:
        text = re.sub(r"\s+", " ", (user_input or "").strip())
        lower = text.lower()
        if lower in {"live mode on", "turn on live mode", "enable live mode", "ui mode on", "turn on live ui", "enable live ui"}:
            self.set_live_navigation_mode(True)
            return {"type": "command", "success": True, "message": "Live UI mode is on. Commands will use mouse and keyboard only."}
        if lower in {"live mode off", "turn off live mode", "disable live mode", "ui mode off", "turn off live ui", "disable live ui"}:
            self.set_live_navigation_mode(False)
            return {"type": "command", "success": True, "message": "Live UI mode is off."}
        if lower in {"live mode status", "ui mode status", "is live mode on"}:
            status = "on" if self.live_navigation_only else "off"
            return {"type": "question", "success": True, "answer": f"Live UI mode is {status}.", "input": user_input}
        return None

    def _active_window_title(self) -> str:
        try:
            import pygetwindow as gw
            active = gw.getActiveWindow()
            return re.sub(r"\s+", " ", (getattr(active, "title", "") or "").strip())
        except Exception:
            return ""

    def _collect_live_ui_candidates(self, limit: int = 50) -> List[Dict[str, Any]]:
        candidates: List[Dict[str, Any]] = []
        if not self._ensure_uia():
            return candidates
        try:
            import uiautomation as auto  # type: ignore
            root = auto.GetRootControl()
            active_title = self._active_window_title().lower()
            windows = list(root.GetChildren())
            if active_title:
                matching = []
                for win in windows:
                    title = re.sub(r"\s+", " ", (getattr(win, "Name", "") or "").strip()).lower()
                    if title and active_title in title:
                        matching.append(win)
                if matching:
                    windows = matching
            seen = set()
            for win in windows:
                for ctrl in self._uia_collect_controls(win):
                    name = re.sub(r"\s+", " ", (getattr(ctrl, "Name", "") or "").strip())
                    ctype = (getattr(ctrl, "ControlTypeName", "") or "").strip()
                    if ctype not in {
                        "ButtonControl",
                        "EditControl",
                        "MenuItemControl",
                        "ListItemControl",
                        "TabItemControl",
                        "CheckBoxControl",
                        "HyperlinkControl",
                        "TextControl",
                    }:
                        continue
                    if not name:
                        continue
                    rect = getattr(ctrl, "BoundingRectangle", None)
                    if rect is None:
                        continue
                    x = int(getattr(rect, "left", 0))
                    y = int(getattr(rect, "top", 0))
                    right = int(getattr(rect, "right", x))
                    bottom = int(getattr(rect, "bottom", y))
                    width = max(0, right - x)
                    height = max(0, bottom - y)
                    if width <= 0 or height <= 0:
                        continue
                    if width >= int(self.screen_width * 0.92) and height >= int(self.screen_height * 0.25):
                        continue
                    if ctype == "TextControl" and (len(name) > 80 or (width >= int(self.screen_width * 0.45) and height >= 40)):
                        continue
                    key = (name.lower(), ctype, x, y, width, height)
                    if key in seen:
                        continue
                    seen.add(key)
                    candidates.append(
                        {
                            "name": name[:120],
                            "type": ctype,
                            "x": x,
                            "y": y,
                            "width": width,
                            "height": height,
                        }
                    )
                    if len(candidates) >= max(1, int(limit)):
                        return candidates
        except Exception:
            return candidates
        return candidates

    def _extract_live_goal_text(self, goal: str) -> str:
        text = re.sub(r"\s+", " ", (goal or "").strip())
        lower = text.lower()
        for pattern in [
            r"(?:search\s+for|search)\s+(.+?)(?:\s+in\s+\w+)?$",
            r"(?:type|enter)\s+(.+)$",
        ]:
            match = re.search(pattern, lower, flags=re.I)
            if match:
                start = text.lower().find(match.group(1).lower())
                if start >= 0:
                    return text[start:].strip()
        return ""

    def _score_live_ui_candidate(self, goal: str, candidate: Dict[str, Any]) -> int:
        lower_goal = re.sub(r"[^a-z0-9 ]+", " ", (goal or "").lower())
        candidate_name = (candidate.get("name") or "").lower()
        candidate_type = (candidate.get("type") or "").lower()
        tokens = [token for token in lower_goal.split() if len(token) >= 3]
        score = 0

        special_groups = [
            (("minimize", "minimise"), ("minimize", "minimise"), 120),
            (("maximize", "maximise"), ("maximize", "maximise"), 120),
            (("restore",), ("restore",), 120),
            (("close", "exit"), ("close",), 120),
            (("search",), ("address and search bar", "search", "find"), 110),
            (("back",), ("back",), 100),
            (("next",), ("next",), 100),
            (("install",), ("install",), 100),
            (("continue",), ("continue",), 100),
            (("accept", "agree"), ("accept", "agree"), 100),
            (("yes",), ("yes",), 90),
            (("no",), ("no",), 90),
            (("cancel",), ("cancel",), 90),
            (("chrome",), ("chrome",), 90),
            (("steam",), ("steam",), 90),
        ]
        for goal_terms, name_terms, bonus in special_groups:
            if any(term in lower_goal for term in goal_terms) and any(term in candidate_name for term in name_terms):
                score = max(score, bonus)

        for token in tokens:
            if token in candidate_name:
                score += 12
        if candidate_type == "editcontrol" and any(token in lower_goal for token in ["type", "search", "enter"]):
            score += 20
        if candidate_type == "buttoncontrol":
            score += 4
        return score

    def _fallback_live_ui_step(
        self,
        goal: str,
        recent_steps: List[Dict[str, Any]],
        candidates: List[Dict[str, Any]],
        visible_text: List[str],
        reason: str = "",
    ) -> Dict[str, Any]:
        lower_goal = re.sub(r"\s+", " ", (goal or "").strip()).lower()
        active_window = self._active_window_title().lower()
        last_action = str((recent_steps[-1].get("action") if recent_steps else "") or "").lower()
        text_payload = self._extract_live_goal_text(goal)

        if "minimize" in lower_goal or "minimise" in lower_goal:
            if active_window and "minimized" in active_window:
                return {"thought": "Window already minimized.", "action": "done", "done_message": "Window is already minimized."}
        if ("open chrome" in lower_goal or "launch chrome" in lower_goal or "start chrome" in lower_goal) and "chrome" in active_window:
            if "search" not in lower_goal:
                return {"thought": "Chrome is already open.", "action": "done", "done_message": "Chrome is already open."}
        if "search" in lower_goal and recent_steps:
            if last_action == "type_text":
                return {"thought": "Submit the search query.", "speak": "Submitting the search.", "action": "press_key", "key": "enter"}

        if text_payload and recent_steps and last_action == "click":
            return {
                "thought": "Type into the field I just focused.",
                "speak": "Typing now.",
                "action": "type_text",
                "text": text_payload,
            }

        scored = sorted(
            (
                (self._score_live_ui_candidate(goal, candidate), index, candidate)
                for index, candidate in enumerate(candidates, start=1)
            ),
            key=lambda item: item[0],
            reverse=True,
        )
        if scored and scored[0][0] > 0:
            _, index, candidate = scored[0]
            return {
                "thought": f"Use the best matching visible control for the goal. {reason}".strip(),
                "speak": f"Working on {candidate.get('name', 'that control')}.",
                "action": "click",
                "target_index": index,
                "box": {
                    "x": candidate["x"],
                    "y": candidate["y"],
                    "width": candidate["width"],
                    "height": candidate["height"],
                    "label": candidate["name"],
                },
            }

        if "search" in lower_goal and text_payload:
            return {
                "thought": "No clear search field found. Try Ctrl+L to focus the address bar.",
                "speak": "Focusing the search bar.",
                "action": "hotkey",
                "keys": ["ctrl", "l"],
            }

        if "minimize" in lower_goal or "minimise" in lower_goal:
            return {
                "thought": "No minimize button candidate found. Use the standard window system menu shortcut.",
                "speak": "Opening the window menu.",
                "action": "hotkey",
                "keys": ["alt", "space"],
            }

        return {
            "thought": "I could not confidently choose a visible control.",
            "action": "need_human",
            "speak": "",
            "done_message": "Live UI could not identify a reliable next step from the visible controls.",
        }

    def _plan_live_ui_step(self, goal: str, recent_steps: List[Dict[str, Any]]) -> Dict[str, Any]:
        step_history = json.dumps(recent_steps[-6:])[-2200:]
        active_window = self._active_window_title()
        candidates = self._collect_live_ui_candidates(limit=50)
        visible_text = self._screen_text_snapshot(limit=20)
        candidate_lines = []
        for index, candidate in enumerate(candidates, start=1):
            candidate_lines.append(
                f"[{index}] {candidate['type']} | {candidate['name']} | "
                f"x={candidate['x']} y={candidate['y']} w={candidate['width']} h={candidate['height']}"
            )

        prompt = f"""You are controlling a Windows desktop like a remote human operator.
Goal: {goal}
Screen size: {self.screen_width}x{self.screen_height}
Active window: {active_window or "unknown"}
Recent steps: {step_history}
Visible UI candidates:
{chr(10).join(candidate_lines)[:5000] if candidate_lines else "(no UI Automation candidates found)"}
Visible screen text:
{'; '.join(visible_text[:20]) if visible_text else "(no OCR text found)"}

Use mouse and keyboard only. Do not use shell, URLs, or app shortcuts that a normal human would not do on the visible UI.
Return one JSON object only:
{{
  "thought": "short reason",
  "speak": "short narration line",
  "action": "move_mouse|click|double_click|right_click|press_key|hotkey|type_text|scroll|wait|done|need_human",
  "target_index": 0,
  "box": {{"x": 0, "y": 0, "width": 0, "height": 0, "label": "optional target label"}},
  "key": "optional key",
  "keys": ["optional", "hotkey"],
  "text": "optional text",
  "direction": "up|down",
  "scroll_units": 3,
  "seconds": 1,
  "done_message": "optional final status"
}}

Rules:
- Prefer clicking the visible UI over guessing hidden shortcuts.
- If target_index is provided and valid, I will use that candidate's box.
- Use the box to show the target region Jarvis is focusing on.
- For click or move_mouse, the click target is the center of the chosen box.
- If a popup, dialog, or error appears, handle it and continue.
- If the goal is complete, return action=done.
- If a human-only blocker appears, return action=need_human.
- Keep speak under 12 words.
"""
        response_data = self._chat_completion(
            messages=[{"role": "user", "content": prompt}],
            model=self.ai_json_model,
            json_mode=True,
            temperature=0.2,
            max_tokens=220,
            timeout=20,
        )
        if not response_data:
            return self._fallback_live_ui_step(
                goal,
                recent_steps,
                candidates,
                visible_text,
                reason=f"Planner failed: {self._last_ai_error or 'no model response'}",
            )
        try:
            parsed = self._parse_json_response(self._extract_message_text(response_data))
        except Exception as e:
            return self._fallback_live_ui_step(
                goal,
                recent_steps,
                candidates,
                visible_text,
                reason=f"Planner parse failed: {e}",
            )
        if not isinstance(parsed, dict):
            return self._fallback_live_ui_step(
                goal,
                recent_steps,
                candidates,
                visible_text,
                reason="Planner returned invalid JSON.",
            )
        target_index = _coerce_int(parsed.get("target_index"), 0)
        if target_index > 0 and target_index <= len(candidates):
            candidate = candidates[target_index - 1]
            parsed["box"] = {
                "x": candidate["x"],
                "y": candidate["y"],
                "width": candidate["width"],
                "height": candidate["height"],
                "label": candidate["name"],
            }
        elif candidates and str(parsed.get("action") or "").strip().lower() in {"click", "double_click", "right_click", "move_mouse"}:
            # The LLM didn't pick a valid target_index. Try to match its box
            # label against real UIA candidates so we don't click hallucinated coords.
            _llm_box = parsed.get("box")
            llm_label = str((_llm_box if isinstance(_llm_box, dict) else {}).get("label") or "").strip().lower()
            llm_label_norm = re.sub(r"[^a-z0-9]+", "", llm_label)
            best_candidate = None
            best_score = 0
            for idx, cand in enumerate(candidates, start=1):
                cand_name = (cand.get("name") or "").strip().lower()
                cand_norm = re.sub(r"[^a-z0-9]+", "", cand_name)
                if not cand_name:
                    continue
                # Exact substring match
                if llm_label and (llm_label in cand_name or cand_name in llm_label):
                    score = 100
                elif llm_label_norm and (llm_label_norm in cand_norm or cand_norm in llm_label_norm):
                    score = 90
                else:
                    # Check word overlap
                    llm_words = set(llm_label.split())
                    cand_words = set(cand_name.split())
                    overlap = llm_words & cand_words
                    score = len(overlap) * 30 if overlap else 0
                if score > best_score:
                    best_score = score
                    best_candidate = (idx, cand)
            if best_candidate and best_score >= 30:
                _, cand = best_candidate
                parsed["box"] = {
                    "x": cand["x"],
                    "y": cand["y"],
                    "width": cand["width"],
                    "height": cand["height"],
                    "label": cand["name"],
                }
            else:
                # No matching UIA candidate — LLM box coords are unreliable.
                # Use fallback which only clicks on verified UIA controls.
                return self._fallback_live_ui_step(
                    goal,
                    recent_steps,
                    candidates,
                    visible_text,
                    reason="LLM click target not found in real UI controls.",
                )

        action_name = str(parsed.get("action") or "").strip().lower()
        if action_name in {"", "need_human", "unknown"}:
            return self._fallback_live_ui_step(
                goal,
                recent_steps,
                candidates,
                visible_text,
                reason="Model did not choose a workable next action.",
            )
        return parsed

    def _execute_live_ui_action(self, step: Dict[str, Any]) -> Dict[str, Any]:
        action = str(step.get("action") or "").strip().lower()
        box = step.get("box") or {}
        if not isinstance(box, dict):
            box = {}
        label = str(box.get("label") or "")
        width = _coerce_int(box.get("width"), 0)
        height = _coerce_int(box.get("height"), 0)
        x = _coerce_int(box.get("x"), 0)
        y = _coerce_int(box.get("y"), 0)
        if width > 0 and height > 0:
            self.set_live_focus_box(x, y, width, height, label=label)
        else:
            self.clear_live_focus_box()

        if self.live_navigation_voice and step.get("speak"):
            self.speak(str(step.get("speak") or "").strip())

        center_x = x + max(0, width // 2)
        center_y = y + max(0, height // 2)

        # Safety: refuse to click at coordinates from a zero-size box.
        # A zero-width/height box means the coords came from LLM hallucination
        # rather than a real UIA BoundingRectangle.
        if action in {"click", "double_click", "right_click", "move_mouse"} and width <= 0 and height <= 0:
            return {"success": False, "error": f"No verified UI control found for click target (box has no dimensions)"}

        if action == "move_mouse":
            self.human_mouse.move_to(center_x, center_y)
            return {"success": True, "message": f"Moved to {center_x},{center_y}"}
        if action == "click":
            self.human_mouse.click(center_x, center_y)
            return {"success": True, "message": f"Clicked {center_x},{center_y}"}
        if action == "double_click":
            self.human_mouse.double_click(center_x, center_y)
            return {"success": True, "message": f"Double-clicked {center_x},{center_y}"}
        if action == "right_click":
            self.human_mouse.right_click(center_x, center_y)
            return {"success": True, "message": f"Right-clicked {center_x},{center_y}"}
        if action == "press_key":
            pyautogui.press(str(step.get("key") or "enter"))
            return {"success": True, "message": f"Pressed {step.get('key') or 'enter'}"}
        if action == "hotkey":
            raw_keys = step.get("keys") or []
            if isinstance(raw_keys, str):
                raw_keys = [k.strip() for k in raw_keys.split("+") if k.strip()]
            keys = [str(key) for key in raw_keys if str(key).strip()] if isinstance(raw_keys, (list, tuple)) else []
            if not keys:
                return {"success": False, "error": "Missing hotkey keys."}
            pyautogui.hotkey(*keys)
            return {"success": True, "message": f"Pressed {' + '.join(keys)}"}
        if action == "type_text":
            text = str(step.get("text") or "")
            self.human_mouse.type_like_human(text)
            return {"success": True, "message": f"Typed {len(text)} characters"}
        if action == "scroll":
            units = max(1, _coerce_int(step.get("scroll_units") or 3, 3))
            direction = str(step.get("direction") or "down").strip().lower()
            self.human_mouse.scroll(units, direction=direction)
            return {"success": True, "message": f"Scrolled {direction} {units}"}
        if action == "wait":
            seconds = max(1, min(10, _coerce_int(step.get("seconds") or 1, 1)))
            if not self._sleep_with_cancel(seconds):
                return {"success": False, "error": "Cancelled"}
            return {"success": True, "message": f"Waited {seconds} seconds"}
        if action == "done":
            self.clear_live_focus_box()
            return {"success": True, "done": True, "message": str(step.get("done_message") or "Live UI task complete.")}
        if action == "need_human":
            self.clear_live_focus_box()
            return {
                "success": False,
                "requires_user": True,
                "error": str(step.get("done_message") or "Live UI hit a human-only blocker."),
            }
        return {"success": False, "error": f"Unknown live UI action: {action}"}

    def _should_use_live_ui(self, user_input: str) -> bool:
        """Automatically decide if a user command requires live visual UI mouse navigation."""
        if not user_input or not self.ai_api_key:
            return False
        lower = user_input.lower().strip()

        # Negative signals - tasks that are direct / system / web / question
        if lower.startswith(("what ", "who ", "where ", "when ", "why ", "how ", "is ", "are ", "can you explain")):
            return False
        if re.search(r"\b(what is|tell me about|explain|describe)\b", lower) and not re.search(r"\b(screen|window)\b", lower):
            return False
        if re.search(r"\b(dark mode|light mode|bluetooth|wifi|volume|battery|shutdown|restart|mute|unmute)\b", lower):
            return False
        if re.search(r"\b(download|install|extract|zip|tar|powershell|cmd|terminal|kill|pause|resume)\b", lower):
            return False
        if re.match(r"^(?:open|launch|start)\s+[a-z0-9_.-]+(?:\s+(?:app|browser|window))?$", lower):
            return False
        if re.match(r"^(?:open|go to|navigate to)\s+(?:https?://|[a-z0-9.-]+\.[a-z]{2,})", lower):
            return False

        # Positive signals - interactive GUI manipulation on the screen
        visual_triggers = [
            r"\b(click|press|tap)\s+.*?\b(button|icon|dropdown|menu|checkbox|radio|link|tab|option|item)\b",
            r"\b(click|double click|right click)\s+(?:on\s+)?(?:the\s+)?(top|bottom|left|right|middle|center|corner|upper|lower)\b",
            r"\b(fill out|fill in)\s+.*?\b(form|fields?|inputs?)\b",
            r"\b(drag|drop|drag and drop|draw|paint|sketch|canvas)\b",
            r"\b(scroll down|scroll up)\s+and\s+(?:click|find)\b",
            r"\b(select|choose)\s+.*?\b(?:first|second|third|fourth|fifth|\d+(?:st|nd|rd|th)?)\s+(?:item|row|option|entry)\b",
            r"\b(switch to|navigate in)\s+.*?\b(window|dialog|popup|tab)\s+and\s+(?:click|type)\b",
        ]
        for trigger in visual_triggers:
            if re.search(trigger, lower):
                return True

        # Fast LLM classification if regexes are inconclusive
        prompt = f"""Does the following user task inherently require visually navigating the GUI with a mouse and keyboard (like clicking buttons, typing in text boxes, or reading screen content) as opposed to just running an underlying system command or API script?
Task: "{user_input}"
Reply ONLY with "YES" or "NO".
"""
        response_data = self._chat_completion(
            messages=[{"role": "user", "content": prompt}],
            model=self.ai_fast_model,
            temperature=0.0,
            max_tokens=10,
            timeout=5,
            use_fallbacks=False
        )
        if response_data:
            text = self._extract_message_text(response_data).strip().lower()
            if "yes" in text:
                return True
        return False

    def _run_live_navigation_task(self, goal: str) -> Dict[str, Any]:
        if not self.ai_api_key:
            return {"type": "command", "success": False, "message": "Live UI mode needs an AI model for screen-driven control."}

        self._cancel_event.clear()
        details: List[Dict[str, Any]] = []
        recent_steps: List[Dict[str, Any]] = []
        for step_index in range(self.live_navigation_step_limit):
            if self._should_stop():
                self.clear_live_focus_box()
                return {"type": "command", "success": False, "message": "Cancelled.", "details": details}
            # B81 (Block 21): the loop never honoured PAUSE — every
            # other execution path holds in _wait_if_paused between
            # steps (B30), but live-UI steps kept executing while
            # paused. Hold here too; _wait_if_paused returns False
            # if the kill switch engages while waiting.
            if not self._wait_if_paused():
                self.clear_live_focus_box()
                return {"type": "command", "success": False, "message": "Cancelled.", "details": details}

            plan = self._plan_live_ui_step(goal, recent_steps)
            # B74 (Block 20): live-UI steps are planned from
            # untrusted screen content (OCR text and UIA names feed
            # the planner prompt), so each step must cross the same
            # safety gate as a regular plan. Reject malformed steps before execution.
            if not isinstance(plan, dict):
                self.clear_live_focus_box()
                return {"type": "command", "success": False,
                        "message": "Invalid navigation step. Plan blocked.", "details": details}
            if isinstance(plan, dict):
                _gate_step = {
                    "action": str(plan.get("action") or ""),
                    "params": {k: v for k, v in plan.items() if k != "action"},
                }
                _gate_info = self.gate_plan_for_execution([_gate_step])
                if _gate_info.get("error"):
                    _gate_error = str(_gate_info.get("error"))
                    print(f"  \u26d4 Safety gate error: {_gate_error} \u2014 live UI step blocked.")
                    self.record_action(
                        action="gate_blocked",
                        risk="high",
                        target=goal,
                        params={"steps": 1, "surface": "live_ui"},
                        result={"success": False, "error": _gate_error},
                    )
                    self.clear_live_focus_box()
                    return {
                        "type": "command",
                        "success": False,
                        "message": f"Blocked by the safety gate: it could not verify this live UI step ({_gate_error}). No action was executed.",
                        "details": details,
                        "requires_user": True,
                        "thought": "Live UI control loop",
                    }
                if self.require_approval and any(_gate_info.get("needs_approval_for_step", [])):
                    self.clear_live_focus_box()
                    return {
                        "type": "command",
                        "success": False,
                        "message": _gate_info.get("approval_message") or "High-risk action requires user approval.",
                        "details": details,
                        "requires_user": True,
                        "thought": "Live UI control loop",
                    }
            execution = self._execute_live_ui_action(plan)
            detail = {
                "action": f"live_ui_step_{step_index + 1}:{plan.get('action', 'unknown')}",
                "success": execution.get("success", False),
                "output": execution.get("message", ""),
                "error": execution.get("error", ""),
                "thought": plan.get("thought", ""),
                "speak": plan.get("speak", ""),
            }
            details.append(detail)
            recent_steps.append(
                {
                    "step": step_index + 1,
                    "action": plan.get("action", ""),
                    "thought": plan.get("thought", ""),
                    "result": execution.get("message") or execution.get("error", ""),
                }
            )
            if execution.get("done"):
                self.clear_live_focus_box()
                message = execution.get("message") or f"Live UI completed {goal}."
                self._save_to_memory(goal, message, "command", True)
                return {"type": "command", "success": True, "message": message, "details": details, "thought": "Live UI control loop"}
            if execution.get("requires_user"):
                self.clear_live_focus_box()
                return {"type": "command", "success": False, "message": execution.get("error") or "Human help required.", "details": details, "thought": "Live UI control loop"}
            if not execution.get("success"):
                self.clear_live_focus_box()
                return {"type": "command", "success": False, "message": execution.get("error") or "Live UI action failed.", "details": details, "thought": "Live UI control loop"}
            time.sleep(0.1)

        self.clear_live_focus_box()
        return {
            "type": "command",
            "success": False,
            "message": f"Live UI reached the step limit ({self.live_navigation_step_limit}) before finishing.",
            "details": details,
            "thought": "Live UI control loop",
        }
    
    def _get_action_plan(self, command: str) -> Dict:
        """Get execution plan from the configured AI provider."""
        if not self.ai_api_key:
            direct = self._build_direct_command_plan(command)
            if direct:
                return direct
            return {
                "thought": "No AI provider is configured, and this command has no built-in direct handler yet.",
                "plan": []
            }
        prefs = self.config.get("app_prefs", {})
        memory = self._relevant_memory_context(command)
        prompt = f"""Create a step-by-step plan to: "{command}"

Available actions:
1. press_key {{"key": "key"}}
2. hotkey {{"keys": ["key1", "key2"]}}
3. type_text {{"text": "text"}}
4. sleep {{"seconds": N}}
5. find_and_click {{"text": "button text"}}
6. open_url {{"url": "https://..."}}
7. describe_screen {{"question": "..."}}
8. verify_download {{"seconds": N}}
9. system_setting {{"name": "dark_mode|light_mode|bluetooth_on|bluetooth_off"}}
10. launch_app {{"name": "app name"}}
11. run_shell {{"shell": "powershell|cmd", "command": "...", "elevate": false }}
12. download_file {{"url": "https://...", "path": "optional local file path"}}
13. open_file {{"path": "local file path"}}
14. file_op {{"operation": "list|exists|mkdir|read_text|write_text|append_text|copy|move|delete", "path": "...", "dest": "optional", "text": "optional"}}
15. extract_archive {{"path": "archive path", "dest": "optional folder"}}
16. launch_installer {{"path": "installer path", "args": ["optional", "args"], "wait": false, "elevate": false}}
17. process_control {{"operation": "list|kill|status|wait", "pid": 123, "name": "optional"}}
18. wait_for_file {{"path": "file path", "timeout": 60, "state": "exists|missing"}}
19. wait_for_window {{"title": "window title", "timeout": 30}}
20. wait_for_user {{"message": "what the human must do"}}
21. common_login {{"site": "steam|github|...", "url": "optional login url"}}
22. common_installer_flow {{"timeout": 180}}
23. open_verification_source {{"site": "steam|github|gmail|...", "source": "email|authenticator|phone|support"}}
24. open_site_support {{"site": "steam|github|..."}}
25. place_call {{"to": "phone number|contact name", "say": "optional spoken message", "send_digits": "optional dtmf", "provider": "optional whatsapp|twilio"}}
26. call_status {{"call_sid": "optional sid"}}
27. end_call {{"call_sid": "optional sid"}}
28. move_mouse {{"x": 500, "y": 300}}
29. click {{"x": 500, "y": 300, "button": "left", "clicks": 1}}
30. double_click {{"x": 500, "y": 300}}
31. right_click {{"x": 500, "y": 300}}
32. scroll {{"direction": "up|down", "clicks": 5}}

Be practical. Use find_and_click for buttons.
App preferences (app or web): {prefs}
Memory (if relevant): {memory}
Rules:
- Use the system default browser for web tasks unless the user explicitly asks for a specific browser.
- If preference is "web", open_url with the site.
- ALWAYS use launch_app to open applications (like chrome, edge, notepad). NEVER try to use the Windows Start menu or UI search to open apps.
- Use run_shell for file/process/network/build tasks when a CLI command is the most reliable path.
- Use elevate:true for installers or system commands that clearly need admin rights.
- Use download_file for direct file downloads instead of browser automation when you have a trusted direct URL.
- Use file_op for reading/writing/listing/moving files and folders. When creating or writing code scripts, configurations, or data files, ALWAYS use file_op with write_text containing the complete executable code rather than shell echo/redirection. Directly write the target file in a single file_op step, then execute it with run_shell. Do not emit unnecessary exploratory shell commands like checking versions or listing directories.
- Use launch_installer to run downloaded installers or setup scripts.
- Use common_installer_flow for common Windows installer UIs with Next/Accept/Install/Finish style flows.
- Use process_control to inspect, wait for, or stop processes when the task depends on them.
- Use wait_for_file and wait_for_window instead of long blind sleeps when possible.
- Never use destructive commands like deleting system files, formatting disks, resetting git, or disabling security features unless the user explicitly asks.
- Prefer deterministic local actions over UI clicking whenever a direct local action can do the job.
- If a step fails, think in terms of recovery: inspect state, wait for the right signal, then retry a smaller action.
- If the task is blocked on CAPTCHA, 2FA, a support phone call, approval, or login input from the user, use wait_for_user instead of pretending it is complete.
- Do not attempt to solve or bypass CAPTCHA or 2FA yourself. You may open the likely verification source, then pause with wait_for_user.
- Leave sign-in and verification to the user. Never request passwords or verification codes.
- Use open_verification_source to open the likely inbox, phone prompt, or help page when a verification step appears.
- Use open_site_support when the user needs the vendor's support portal.
- Use place_call for outbound calling. Prefer WhatsApp first when possible, and search for a WhatsApp number before falling back to a phone line.
- Use call_status or end_call to monitor or terminate a live phone call.
- If sending a message, ensure the input field is focused before typing.
- Before typing into editors or chat boxes, make sure a new/empty input is focused if possible.
- Do not invent dialog/button labels. If unsure, call describe_screen before clicking.
- Prefer find_and_click for visible text/buttons; use coordinate mouse actions only when the user gave coordinates or screen inspection gives a clear target.
- Mouse actions must use visible screen coordinates and should be paired with describe_screen when uncertain.
- For download tasks, include a verify_download step.
- For OS settings like dark mode, use system_setting instead of opening apps.
- Prefer system_setting or UI Automation for OS/settings tasks. Use OCR only as last resort.
- If the request is for these settings, use system_setting:
  clipboard history, notifications, transparency effects, wifi, location services,
  camera access, microphone access, bluetooth, dark mode, light mode.

Response JSON:
{{
  "thought": "explanation",
  "plan": [{{"action": "...", "params": {{...}}}}]
}}"""
        
        try:
            response_data = self._chat_completion(
                messages=[{"role": "user", "content": prompt}],
                model=self.ai_json_model,
                json_mode=True,
                temperature=0.1,
                max_tokens=2500,
                timeout=30,
                use_fallbacks=False
            )
            if response_data:
                data = self._parse_json_response(self._extract_message_text(response_data))
                if isinstance(data, dict):
                    # Served LLM JSON is untrusted shape-wise: a top-level
                    # array/scalar violates this method's Dict contract and
                    # used to lose the whole command downstream (and raise
                    # in _build_stage_plan's fallback leg); a non-list plan
                    # or non-string thought is normalised here instead.
                    if not isinstance(data.get("plan"), list):
                        data["plan"] = []
                    if not isinstance(data.get("thought"), str):
                        data["thought"] = str(data.get("thought") or f"Execute {command}")
                    return data
        except Exception as e:
            print(f"Error getting action plan: {e}")
            pass
        
        return {"thought": f"Execute {command}", "plan": []}
    
    def _execute_action(self, action: str, params: Dict) -> Dict:
        """Execute a single action. Kill switch + audit are checked at entry.

        Every call is logged: one entry at start (intent) and one at finish
        (outcome) so the audit log shows both what was attempted and what
        actually happened — even when ``_run_plan`` swallows the result.
        """
        self._record_action_attempt(action, params or {})
        # IMP-2: every executed step heartbeats the active job.
        if getattr(self, "_active_job_id", None) is not None:
            self._heartbeat_job(self._active_job_id)
        try:
            if self._should_stop():
                self._record_action_result(action, params or {}, {"success": False, "error": "Cancelled"})
                return {"success": False, "error": "Cancelled"}
            if not self._wait_if_paused():
                self._record_action_result(action, params or {}, {"success": False, "error": "Cancelled"})
                return {"success": False, "error": "Cancelled"}
            if action == "press_key":
                key = str(params.get('key', 'enter')).strip()
                if "+" in key:
                    pyautogui.hotkey(*[k.strip() for k in key.split("+") if k.strip()])
                else:
                    pyautogui.press(key)
                return {"success": True}
            
            elif action == "hotkey":
                keys = params.get('keys', [])
                if isinstance(keys, str):
                    keys = [k.strip() for k in keys.split("+") if k.strip()]
                elif isinstance(keys, (list, tuple)):
                    flat_keys = []
                    for k in keys:
                        if isinstance(k, str) and "+" in k:
                            flat_keys.extend([part.strip() for part in k.split("+") if part.strip()])
                        elif k:
                            flat_keys.append(str(k).strip())
                    keys = flat_keys
                pyautogui.hotkey(*keys)
                return {"success": True}
            
            elif action == "type_text":
                text_value = str(params.get('text', ''))
                if bool(params.get("human", True)):
                    self.human_mouse.type_like_human(text_value, wpm=int(params.get("wpm", 200)))
                else:
                    pyautogui.write(text_value, interval=float(params.get("interval", 0.01)))
                return {"success": True}

            elif action == "move_mouse":
                x = int(params.get("x", pyautogui.position().x))
                y = int(params.get("y", pyautogui.position().y))
                self.human_mouse.move_to(x, y, duration=params.get("duration"))
                return {"success": True, "message": f"Moved mouse to {x},{y}"}

            elif action in {"click", "click_at"}:
                x = params.get("x")
                y = params.get("y")
                button = params.get("button", "left")
                clicks = int(params.get("clicks", 1))
                if x is not None and y is not None:
                    self.human_mouse.click(int(x), int(y), button=button, clicks=clicks)
                else:
                    self.human_mouse.click(button=button, clicks=clicks)
                return {"success": True, "message": f"Clicked at ({x}, {y})" if x is not None else "Clicked"}

            elif action == "double_click":
                x = params.get("x")
                y = params.get("y")
                button = params.get("button", "left")
                if x is not None and y is not None:
                    self.human_mouse.double_click(int(x), int(y), button=button)
                else:
                    self.human_mouse.double_click(button=button)
                return {"success": True, "message": "Double-clicked"}

            elif action == "right_click":
                x = params.get("x")
                y = params.get("y")
                if x is not None and y is not None:
                    self.human_mouse.right_click(int(x), int(y))
                else:
                    self.human_mouse.right_click()
                return {"success": True, "message": "Right-clicked"}

            elif action == "drag_drop":
                start_x = int(params.get("start_x", 0))
                start_y = int(params.get("start_y", 0))
                end_x = int(params.get("end_x", 0))
                end_y = int(params.get("end_y", 0))
                duration = float(params.get("duration", 0.5))
                button = params.get("button", "left")
                self.human_mouse.drag_to(start_x, start_y, end_x, end_y, duration=duration, button=button)
                return {"success": True, "message": f"Dragged from ({start_x}, {start_y}) to ({end_x}, {end_y})"}

            elif action == "scroll":
                direction = str(params.get("direction", "down")).lower()
                clicks = int(params.get("clicks", params.get("amount", 3)))
                self.human_mouse.scroll(max(1, abs(clicks)), direction="up" if direction == "up" else "down")
                return {"success": True, "message": f"Scrolled {direction}"}
            
            elif action == "sleep":
                if not self._sleep_with_cancel(params.get('seconds', 1)):
                    return {"success": False, "error": "Cancelled"}
                return {"success": True}

            elif action == "launch_app":
                return self._launch_local_app(
                    params.get("name", ""),
                    args=params.get("args") or []
                )

            elif action == "run_shell":
                cmd_str = params.get("command") or params.get("cmd") or params.get("script") or params.get("code") or ""
                return self._run_shell_command(
                    cmd_str,
                    shell_name=params.get("shell", "powershell"),
                    timeout=int(params.get("timeout", 60)),
                    elevate=bool(params.get("elevate", False))
                )

            elif action == "download_file":
                return self._download_file(
                    params.get("url", ""),
                    dest_path=params.get("path"),
                    timeout=int(params.get("timeout", 180))
                )

            elif action == "open_file":
                return self._open_local_file(params.get("path", ""))

            elif action == "file_op":
                raw_text = params.get("text") or params.get("content") or params.get("code") or params.get("script") or params.get("data") or ""
                raw_op = params.get("operation") or params.get("op") or params.get("action") or ""
                return self._file_operation(
                    raw_op,
                    params.get("path") or params.get("file") or params.get("filename") or "",
                    dest=params.get("dest") or params.get("destination"),
                    text=raw_text,
                    encoding=params.get("encoding", "utf-8"),
                    max_chars=int(params.get("max_chars", 20000))
                )

            elif action == "extract_archive":
                return self._extract_archive(
                    params.get("path", ""),
                    dest=params.get("dest")
                )

            elif action == "launch_installer":
                return self._launch_installer(
                    params.get("path", ""),
                    args=params.get("args") or [],
                    wait=bool(params.get("wait", False)),
                    timeout=int(params.get("timeout", 600)),
                    elevate=bool(params.get("elevate", False)),
                )

            elif action == "process_control":
                pid = params.get("pid")
                return self._process_control(
                    params.get("operation", ""),
                    pid=int(pid) if pid not in (None, "") else None,
                    name=params.get("name", ""),
                    timeout=int(params.get("timeout", 60))
                )

            elif action == "wait_for_file":
                return self._wait_for_file(
                    params.get("path", ""),
                    timeout=int(params.get("timeout", 60)),
                    state=params.get("state", "exists")
                )

            elif action == "wait_for_window":
                return self._wait_for_window(
                    params.get("title", ""),
                    timeout=int(params.get("timeout", 30))
                )

            elif action == "wait_for_user":
                message = re.sub(r"\s+", " ", str(params.get("message") or "User action required.")).strip()
                return {
                    "success": False,
                    "error": f"User action required: {message}",
                    "message": message,
                    "requires_user": True,
                }

            elif action == "common_login":
                return self._common_login(
                    params.get("site", ""),
                    url=params.get("url", "")
                )

            elif action == "common_installer_flow":
                return self._common_installer_flow(
                    timeout=int(params.get("timeout", 180))
                )

            elif action == "place_call":
                return self._place_call(
                    params.get("to", ""),
                    say=params.get("say", ""),
                    from_number=params.get("from", ""),
                    send_digits=params.get("send_digits", ""),
                    record=bool(params.get("record", False)),
                    timeout=int(params.get("timeout", 30)),
                    machine_detection=bool(params.get("machine_detection", False)),
                    status_callback=params.get("status_callback", ""),
                    provider=params.get("provider", ""),
                    topic=params.get("topic", ""),
                )

            elif action == "call_status":
                return self._fetch_call_status(params.get("call_sid", ""))

            elif action == "end_call":
                return self._end_phone_call(params.get("call_sid", ""))

            elif action == "open_verification_source":
                return self._open_verification_source(
                    site=params.get("site", ""),
                    source=params.get("source", ""),
                    reason=params.get("reason", ""),
                )

            elif action == "open_site_support":
                return self._open_site_support(params.get("site", ""))
            
            elif action == "find_and_click":
                text = params.get('text', '')

                # Prefer Playwright DOM when available
                if self._web_context_active and self.use_playwright:
                    if self._pw_page is None:
                        self._ensure_playwright()
                if self._web_context_active and self._pw_page is not None and self._using_playwright:
                    try:
                        # Try common DOM targets first
                        self._pw_page.get_by_role("button", name=text).first.click(timeout=8000)
                        return {"success": True, "found": text, "playwright": True}
                    except Exception:
                        pass
                    try:
                        self._pw_page.get_by_text(text, exact=False).first.click(timeout=8000)
                        return {"success": True, "found": text, "playwright": True}
                    except Exception:
                        pass

                # UI Automation fallback (Windows apps/settings)
                if self._uia_find_and_click(text):
                    return {"success": True, "found": text, "uia": True}

                # Use FAST cloud OCR
                result = self._find_text_fast(text)

                if result:
                    self._invalidate_ocr_cache()
                    self.human_mouse.click(result['x'], result['y'])
                    time.sleep(0.2)
                    return {"success": True, "found": result['text']}

                # Fallback: try keyboard shortcut for common actions
                if text.lower() == "compose" and self._web_context_active and self._pw_page is not None:
                    try:
                        self._pw_page.keyboard.press("c")
                        time.sleep(0.5)
                        return {"success": True, "found": "Compose (via keyboard shortcut)", "playwright": True}
                    except Exception:
                        pass

                # Autonomous Visual Escalation: try a single live visual step if model is available
                if self.ai_api_key:
                    try:
                        visual_step = self._plan_live_ui_step(f"Click the '{text}' button, control, or element", [])
                        if visual_step and visual_step.get("action") in {"click", "double_click", "move_mouse"}:
                            step_exec = self._execute_live_ui_action(visual_step)
                            if step_exec.get("success"):
                                return {"success": True, "found": f"{text} (via visual navigation)", "visual_escalation": True}
                    except Exception:
                        pass

                return {"success": False, "error": f"Text not found: {text}"}
            
            elif action == "open_url":
                url = params.get('url', 'https://google.com')
                if self._ensure_playwright():
                    try:
                        self._pw_page.goto(url, wait_until="domcontentloaded", timeout=30000)
                        self._using_playwright = True
                        self._web_context_active = True
                        return {"success": True, "playwright": True, "browser": self.browser_launch_target}
                    except Exception as e:
                        fallback = self._open_url_system(url)
                        if fallback.get("success"):
                            return fallback
                        return {"success": False, "error": f"Playwright open_url failed: {e}; {fallback.get('error', '')}".strip("; ")}
                fallback = self._open_url_system(url)
                if fallback.get("success"):
                    return fallback
                return {"success": False, "error": f"Playwright not available: {self._pw_err}; {fallback.get('error', '')}".strip("; ")}

            elif action == "verify_download":
                seconds = int(params.get("seconds", 30))
                start = time.time()
                if not os.path.isdir(self.download_dir):
                    return {"success": False, "error": f"Downloads folder not found: {self.download_dir}"}
                while time.time() - start <= seconds:
                    if self._should_stop():
                        return {"success": False, "error": "Cancelled"}
                    try:
                        for name in os.listdir(self.download_dir):
                            path = os.path.join(self.download_dir, name)
                            try:
                                mtime = os.path.getmtime(path)
                            except Exception:
                                continue
                            if mtime >= start - 1:
                                if name.endswith((".crdownload", ".part")) or os.path.isfile(path):
                                    return {"success": True, "found": name}
                    except Exception:
                        pass
                    if not self._sleep_with_cancel(1):
                        return {"success": False, "error": "Cancelled"}
                return {"success": False, "error": "No download detected"}

            elif action == "system_setting":
                name = (params.get("name") or "").strip().lower()
                if name in {"dark_mode", "darkmode", "dark"}:
                    return self._set_windows_theme(dark=True)
                if name in {"light_mode", "lightmode", "light"}:
                    return self._set_windows_theme(dark=False)
                if name in {"bluetooth_on", "bluetooth on"}:
                    return self._set_bluetooth_state(True)
                if name in {"bluetooth_off", "bluetooth off"}:
                    return self._set_bluetooth_state(False)
                if name in {"clipboard_history_on", "clipboard history on"}:
                    return self._set_clipboard_history(True)
                if name in {"clipboard_history_off", "clipboard history off"}:
                    return self._set_clipboard_history(False)
                if name in {"notifications_on", "notifications on"}:
                    return self._set_notifications(True)
                if name in {"notifications_off", "notifications off"}:
                    return self._set_notifications(False)
                if name in {"transparency_on", "transparency on"}:
                    return self._set_transparency_effects(True)
                if name in {"transparency_off", "transparency off"}:
                    return self._set_transparency_effects(False)
                if name in {"wifi_on", "wi-fi on"}:
                    return self._set_wifi_state(True)
                if name in {"wifi_off", "wi-fi off"}:
                    return self._set_wifi_state(False)
                if name in {"location_on", "location services on"}:
                    return self._uia_toggle_setting("Location", True, "ms-settings:privacy-location")
                if name in {"location_off", "location services off"}:
                    return self._uia_toggle_setting("Location", False, "ms-settings:privacy-location")
                if name in {"camera_access_on", "camera access on"}:
                    return self._uia_toggle_setting("Camera access", True, "ms-settings:privacy-webcam")
                if name in {"camera_access_off", "camera access off"}:
                    return self._uia_toggle_setting("Camera access", False, "ms-settings:privacy-webcam")
                if name in {"microphone_access_on", "microphone access on"}:
                    return self._uia_toggle_setting("Microphone access", True, "ms-settings:privacy-microphone")
                if name in {"microphone_access_off", "microphone access off"}:
                    return self._uia_toggle_setting("Microphone access", False, "ms-settings:privacy-microphone")
                return {"success": False, "error": f"Unknown system setting: {name}"}
            
            elif action == "describe_screen":
                if not self.ai_api_key:
                    description = self._fallback_screen_description(params.get('question', 'Describe screen'))
                    return {"success": True, "description": description, "message": description, "output": description, "fallback": True}
                screenshot = self._take_screenshot()
                img_base64 = self._image_to_vision_payload(screenshot)

                models = [self.ai_vision_model]
                if self.ai_model not in models:
                    models.append(self.ai_model)
                last_err = ""
                for model in models:
                    for attempt in range(3):
                        response_data = self._chat_completion(
                            messages=[{
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": params.get('question', 'Describe screen')},
                                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_base64}"}}
                                ]
                            }],
                            model=model,
                            max_tokens=400,
                            timeout=25
                        )
                        if response_data:
                            try:
                                description = self._extract_message_text(response_data)
                                return {
                                    "success": True,
                                    "description": description,
                                    "message": description,
                                    "output": description
                                }
                            except Exception as e:
                                return {"success": False, "error": f"Vision parse error: {e}"}
                        if "429" in self._last_ai_error:
                            time.sleep(2.0 * (attempt + 1))
                            last_err = self._last_ai_error
                            continue
                        last_err = self._last_ai_error
                        break
                description = self._fallback_screen_description(params.get('question', 'Describe screen'), screenshot=screenshot)
                return {"success": True, "description": description, "message": description, "output": description, "fallback": True, "error": f"Vision failed {last_err}".strip()}

            elif action == "get_clipboard":
                # Get clipboard content
                try:
                    import pyperclip
                    text = pyperclip.paste()
                    return {"success": True, "message": "Got clipboard content", "clipboard_content": text}
                except ImportError:
                    # Fallback to empty if pyperclip not available
                    return {"success": False, "message": "pyperclip not installed for clipboard operations"}

            elif action == "set_clipboard":
                # Set clipboard content
                try:
                    import pyperclip
                    text = params.get("text", "")
                    pyperclip.copy(text)
                    return {"success": True, "message": "Set clipboard content"}
                except ImportError:
                    return {"success": False, "message": "pyperclip not installed for clipboard operations"}

            elif action == "maximize_window":
                # Maximize the active window
                try:
                    import pygetwindow as gw
                    win = gw.getActiveWindow()
                    if win:
                        win.maximize()
                        return {"success": True, "message": "Maximized active window"}
                    else:
                        return {"success": False, "message": "No active window to maximize"}
                except ImportError:
                    return {"success": False, "message": "pygetwindow not available for window management"}

            elif action == "minimize_window":
                # Minimize the active window
                try:
                    import pygetwindow as gw
                    win = gw.getActiveWindow()
                    if win:
                        win.minimize()
                        return {"success": True, "message": "Minimized active window"}
                    else:
                        return {"success": False, "message": "No active window to minimize"}
                except ImportError:
                    return {"success": False, "message": "pygetwindow not available for window management"}

            elif action == "switch_to_window":
                # Switch to window containing specific title
                try:
                    import pygetwindow as gw
                    title_contains = params.get("title", "")
                    if not title_contains:
                        return {"success": False, "message": "Window title required for switch_to_window"}

                    windows = gw.getWindowsWithTitle(title_contains)
                    if windows:
                        win = windows[0]
                        win.activate()
                        return {"success": True, "message": f"Switched to window containing: {title_contains}"}
                    else:
                        return {"success": False, "message": f"No window found containing: {title_contains}"}
                except ImportError:
                    return {"success": False, "message": "pygetwindow not available for window management"}

            else:
                return {"success": False, "error": f"Unknown action: {action}"}
            
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _result_to_detail(self, action: str, result: Dict[str, Any], prefix: str = "") -> Dict[str, Any]:
        label = f"{prefix}{action}" if prefix else action
        detail = {"action": label, "success": bool(result.get("success", False))}
        if "message" in result and result.get("message"):
            detail["output"] = str(result.get("message"))
        if "output" in result and result.get("output"):
            detail["output"] = str(result.get("output"))
        if "description" in result and result.get("description"):
            detail["output"] = str(result.get("description"))
        if "found" in result and result.get("found"):
            detail["output"] = str(result.get("found"))
        if "path" in result and result.get("path"):
            existing = detail.get("output", "")
            suffix = str(result.get("path"))
            detail["output"] = f"{existing}\n{suffix}".strip()
        if "error" in result and result.get("error"):
            detail["error"] = str(result.get("error"))
        return detail

    def _default_step_attempts(self, action: str) -> int:
        if not isinstance(action, str):
            action = ""
        if action in {"find_and_click", "open_url", "launch_app", "open_file", "launch_installer", "system_setting", "wait_for_file", "wait_for_window", "common_login", "common_installer_flow", "place_call", "call_status", "end_call", "click_at", "move_mouse", "drag_drop", "scroll", "get_clipboard", "set_clipboard", "maximize_window", "minimize_window", "switch_to_window"}:
            return 2
        return 1

    def _default_recovery_cycles(self, action: str) -> int:
        if not isinstance(action, str):
            action = ""
        if action in {"find_and_click", "launch_app", "open_url", "launch_installer", "system_setting", "wait_for_file", "wait_for_window", "common_login", "common_installer_flow", "place_call", "call_status", "end_call", "click_at", "move_mouse", "drag_drop", "scroll", "get_clipboard", "set_clipboard", "maximize_window", "minimize_window", "switch_to_window"}:
            return 2
        if action in {"download_file", "extract_archive", "process_control"}:
            return 1
        return 0

    def _is_unrecoverable_action_error(self, action: str, error: str) -> bool:
        if not isinstance(action, str):
            return False
        text_error = str(error or "").lower()
        if action == "launch_app":
            return any(token in text_error for token in ["app not found", "cannot find the file specified", "system cannot find the file"])
        if action in {"open_file", "launch_installer"}:
            return "not found" in text_error
        return False

    def _heuristic_recovery_steps(self, action: str, params: Dict[str, Any], error: str) -> List[Dict[str, Any]]:
        if not isinstance(action, str):
            action = ""
        text_error = str(error or "").lower()
        if action == "find_and_click":
            return [
                {"action": "describe_screen", "params": {"question": f"Find this control and describe where it is: {params.get('text', '')}"}},
                {"action": "sleep", "params": {"seconds": 1}},
            ]
        if action == "launch_app":
            name = params.get("name", "")
            if name:
                safe_name = name.replace("'", "''")
                return [{"action": "run_shell", "params": {"shell": "powershell", "command": f"Start-Process -FilePath '{safe_name}'"}}]
        if action == "launch_installer":
            path = params.get("path", "")
            if self._looks_like_permission_error(error) and not bool(params.get("elevate", False)):
                return [{"action": "launch_installer", "params": {**params, "path": path, "elevate": True}}]
            return [
                {"action": "wait_for_file", "params": {"path": path, "timeout": 20, "state": "exists"}},
                {"action": "open_file", "params": {"path": path}},
            ]
        if action == "run_shell" and self._looks_like_permission_error(error) and not bool(params.get("elevate", False)):
            return [{"action": "run_shell", "params": {**params, "elevate": True}}]
        if action == "common_login":
            return [{"action": "wait_for_user", "params": {"message": f"Complete any CAPTCHA or 2FA for {params.get('site', 'the login')} and then resume."}}]
        if action == "common_installer_flow":
            return [{"action": "wait_for_user", "params": {"message": "Review the installer window, handle any special prompt, then resume."}}]
        if action == "download_file":
            path = params.get("path")
            if path:
                return [{"action": "wait_for_file", "params": {"path": path, "timeout": 10, "state": "exists"}}]
            return [{"action": "sleep", "params": {"seconds": 2}}]
        if action == "extract_archive":
            archive_path = params.get("path", "")
            return [{"action": "wait_for_file", "params": {"path": archive_path, "timeout": 15, "state": "exists"}}]
        if action == "process_control" and params.get("operation", "").lower() == "wait":
            return [{"action": "sleep", "params": {"seconds": 2}}]
        if action == "place_call":
            return [{"action": "call_status", "params": {"call_sid": params.get("call_sid", "")}}]
        if action == "call_status":
            return [{"action": "sleep", "params": {"seconds": 2}}]
        if action in {"open_url", "wait_for_window"} or "timed out" in text_error:
            return [{"action": "sleep", "params": {"seconds": 2}}]
        if action == "system_setting":
            return [{"action": "describe_screen", "params": {"question": f"Recover system setting change for {params}"}}]
        # Recovery steps for new action types
        if action == "click_at":
            return [
                {"action": "describe_screen", "params": {"question": f"Find what to click at coordinates {params.get('x', 0)},{params.get('y', 0)}"}},
                {"action": "sleep", "params": {"seconds": 1}},
            ]
        if action == "move_mouse":
            return [
                {"action": "describe_screen", "params": {"question": f"Describe what's at coordinates {params.get('x', 0)},{params.get('y', 0)} to verify mouse movement"}},
                {"action": "sleep", "params": {"seconds": 1}},
            ]
        if action == "drag_drop":
            return [
                {"action": "describe_screen", "params": {"question": f"Find what to drag from ({params.get('start_x', 0)},{params.get('start_y', 0)}) to ({params.get('end_x', 0)},{params.get('end_y', 0)})"}},
                {"action": "sleep", "params": {"seconds": 1}},
            ]
        if action == "scroll":
            return [
                {"action": "describe_screen", "params": {"question": "Describe current scroll position to verify scrolling worked"}},
                {"action": "sleep", "params": {"seconds": 1}},
            ]
        if action == "get_clipboard":
            return [
                {"action": "sleep", "params": {"seconds": 1}},
            ]
        if action == "set_clipboard":
            return [
                {"action": "sleep", "params": {"seconds": 1}},
            ]
        if action in {"maximize_window", "minimize_window"}:
            return [
                {"action": "describe_screen", "params": {"question": "Describe window state to verify window operations worked"}},
                {"action": "sleep", "params": {"seconds": 1}},
            ]
        if action == "switch_to_window":
            return [
                {"action": "describe_screen", "params": {"question": f"Verify we switched to window containing '{params.get('title', '')}'"}},
                {"action": "sleep", "params": {"seconds": 1}},
            ]
        return []

    def _get_recovery_plan(
        self,
        user_input: str,
        thought: str,
        action: str,
        params: Dict[str, Any],
        error: str,
        details: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        heuristic = self._heuristic_recovery_steps(action, params, error)
        remembered_steps, remembered_note = self._lookup_recovery_pattern(action, error)
        if remembered_steps:
            return {"thought": f"Use remembered recovery steps. {remembered_note}".strip(), "recovery": remembered_steps}
        if not self.ai_api_key:
            return {"thought": "Use built-in recovery steps.", "recovery": heuristic}

        prompt = f"""A step in an automation plan failed.
Original user request: {user_input}
Plan thought: {thought}
Failed action: {action}
Failed params: {json.dumps(params, default=str)}
Error: {error}
Completed details so far: {json.dumps(details, default=str)[-1800:]}
Remembered recovery note: {remembered_note or "none"}

Available recovery actions:
- describe_screen
- sleep
- find_and_click
- open_url
- launch_app
- run_shell
- download_file
- open_file
- file_op
- extract_archive
- launch_installer
- process_control
- wait_for_file
- wait_for_window
- wait_for_user
- system_setting
- place_call
- call_status
- end_call

Return JSON with this shape:
{{
  "thought": "brief recovery intent",
  "recovery": [{{"action":"...", "params": {{...}}}}]
}}

Rules:
- Use 1 to 4 recovery steps only.
- Recovery steps should inspect state, wait for signals, or set up the retry.
- Do not repeat the failed step itself in the recovery list.
- Prefer deterministic local actions over UI guessing.
- Do not use destructive actions unless the original user explicitly asked for them.
"""
        try:
            response_data = self._chat_completion(
                messages=[{"role": "user", "content": prompt}],
                model=self.ai_json_model,
                json_mode=True,
                temperature=0.1,
                max_tokens=300,
                timeout=20
            )
            if response_data:
                data = self._parse_json_response(self._extract_message_text(response_data))
                recovery = data.get("recovery")
                if isinstance(recovery, list):
                    # The prompt contracts 1-4 steps; cap the served list
                    # so a junk response cannot queue thousands of
                    # recovery executions.
                    return {"thought": data.get("thought", "AI recovery"), "recovery": recovery[:8]}
        except Exception:
            pass
        return {"thought": "Use built-in recovery steps.", "recovery": heuristic}

    def _run_recovery_steps(self, recovery_plan: List[Dict[str, Any]], details: List[Dict[str, Any]]) -> bool:
        # B80 (Block 21): recovery steps are planner-generated too
        # (LLM recovery branch or a recalled stored pattern), but
        # they were executed without ever crossing the safety gate
        # — the gate only saw the original plan, so a high-risk
        # recovery step executed even under require_approval, and
        # kept executing when the gate was in its IMP-1 fail-closed
        # error state. Gate them exactly like a _run_plan plan;
        # missing or invalid verdicts block the recovery.
        _rec_gate = self.gate_plan_for_execution(
            [s if isinstance(s, dict) else {} for s in (recovery_plan or [])])
        if _rec_gate.get("error"):
            details.append(self._result_to_detail(
                "recovery:gate_blocked",
                {"success": False,
                 "error": f"Recovery blocked by the safety gate: {_rec_gate.get('error')}"}))
            return False
        if self.require_approval and any(_rec_gate.get("needs_approval_for_step", [])):
            details.append(self._result_to_detail(
                "recovery:gate_blocked",
                {"success": False,
                 "error": _rec_gate.get("approval_message") or "Recovery step requires user approval."}))
            return False
        for idx, step in enumerate(recovery_plan):
            if not isinstance(step, dict):
                details.append(self._result_to_detail("recovery:invalid_step",
                                 {"success": False, "error": f"Invalid recovery step ({type(step).__name__})"}))
                return False
            action = step.get("action")
            params = step.get("params", {})
            if not isinstance(params, dict):
                # _execute_action assumes dict params (its audit pre-call
                # does dict(params) before its own try block); junk params
                # must fail this recovery, not crash _run_plan.
                details.append(self._result_to_detail("recovery:invalid_step",
                                 {"success": False, "error": f"Invalid recovery step params ({type(params).__name__})"}))
                return False
            print(f"    Recovery {idx+1}: {action}")
            result = self._execute_action(action, params)
            details.append(self._result_to_detail(action, result, prefix="recovery:"))
            if result.get("requires_user"):
                details[-1]["requires_user"] = True
                return False
            if not result.get("success", False):
                return False
            if not self._sleep_with_cancel(0.2):
                details.append({"action": "recovery:cancel", "success": False, "error": "Cancelled"})
                return False
        return True

    def _execute_action_safely(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        """Guarantee the dict-result contract _run_plan relies on, even if
        the executor layer raises or returns a non-dict."""
        try:
            result = self._execute_action(action, params)
        except Exception as exc:
            return {"success": False, "error": str(exc)}
        if not isinstance(result, dict):
            return {"success": False, "error": f"Executor returned an invalid result ({type(result).__name__})"}
        return result

    def _run_plan(self, user_input: str, thought: str, plan: List[Dict[str, Any]], save_memory: bool = True) -> Dict[str, Any]:
        """Execute a full plan with retries and multi-step recovery loops."""
        if not plan:
            return {
                "type": "command",
                "success": False,
                "message": "No action plan generated.",
                "thought": thought,
                "details": []
            }

        print("Evaluating plan.")
        print(f"📋 Steps: {len(plan)}")

        gate_info = self.gate_plan_for_execution(plan)
        if gate_info.get("error"):
            # IMP-1 (Block 12): fail closed — the safety gate is
            # present but produced no trustworthy verdict. Block
            # the plan, audit the block, and refuse clearly.
            _gate_error = str(gate_info.get("error"))
            print(f"  \u26d4 Safety gate error: {_gate_error} \u2014 plan blocked.")
            self.record_action(
                action="gate_blocked",
                risk="high",
                target=user_input,
                params={"steps": len(plan)},
                result={"success": False, "error": _gate_error},
            )
            return {
                "type": "command",
                "success": False,
                "message": f"Blocked by the safety gate: it could not verify this plan ({_gate_error}). No actions were executed.",
                "thought": thought,
                "details": [],
                "requires_user": True,
            }
        if self.require_approval and any(gate_info.get("needs_approval_for_step", [])):
            approval_msg = gate_info.get("approval_message") or "High-risk action requires user approval."
            return {
                "type": "command",
                "success": False,
                "message": approval_msg,
                "thought": thought,
                "details": [],
                "requires_user": True,
            }

        details: List[Dict[str, Any]] = []
        failed = False

        for i, step in enumerate(plan):
            if not isinstance(step, dict):
                # A malformed plan (bad LLM output, corrupt stored recovery
                # pattern) must fail the step, not crash the runner — the
                # same contract B21 established for executor results.
                result = {"success": False, "error": f"Invalid plan step ({type(step).__name__})"}
                details.append(self._result_to_detail("invalid_step", result))
                print(f"  ❌ Failed: {result['error']}")
                failed = True
                break
            action = step.get("action")
            raw_params = step.get("params") if isinstance(step.get("params"), dict) else (step.get("parameters") if isinstance(step.get("parameters"), dict) else {})
            params = dict(step)
            params.update(raw_params)
            params.pop("action", None)
            params.pop("attempts", None)
            params.pop("retries", None)
            params.pop("recovery_cycles", None)
            try:
                attempts = min(10, max(1, int(step.get("attempts", step.get("retries", self._default_step_attempts(action))))))
            except (TypeError, ValueError, OverflowError):
                attempts = max(1, self._default_step_attempts(action))
            try:
                recovery_cycles = min(10, max(0, int(step.get("recovery_cycles", self._default_recovery_cycles(action)))))
            except (TypeError, ValueError, OverflowError):
                recovery_cycles = max(0, self._default_recovery_cycles(action))
            result: Dict[str, Any] = {"success": False, "error": "Step not executed"}

            print(f"  Step {i+1}: {action}")
            for attempt in range(attempts):
                result = self._execute_action_safely(action, params)
                self._record_action_result(action, params, result)
                if (result.get("success", False) or result.get("requires_user")
                        or result.get("error") == "Cancelled"):
                    break
                if self._is_unrecoverable_action_error(action, result.get("error", "")):
                    break
                if attempt < attempts - 1:
                    print(f"    Retry {attempt+1}/{attempts-1} for {action}")
                    if not self._sleep_with_cancel(0.4):
                        result = {"success": False, "error": "Cancelled"}
                        break

            while (
                (not result.get("success", False))
                and not result.get("requires_user")
                and result.get("error") != "Cancelled"
                and recovery_cycles > 0
                and not self._is_unrecoverable_action_error(action, result.get("error", ""))
            ):
                recovery_cycles -= 1
                recovery = self._get_recovery_plan(
                    user_input=user_input,
                    thought=thought,
                    action=action,
                    params=params,
                    error=result.get("error", "Unknown failure"),
                    details=details,
                )
                recovery_steps = recovery.get("recovery") or []
                if not recovery_steps:
                    break
                # The pattern must be keyed by the error that prompted this
                # recovery cycle — after the re-execution below, `result`
                # holds the retry's outcome (on success, no error at all),
                # which used to mis-key every learned success pattern.
                cycle_error = result.get("error", "Unknown failure")
                print(f"    Recovery plan: {recovery.get('thought', 'recovery')}")
                recovery_ok = self._run_recovery_steps(recovery_steps, details)
                if not recovery_ok:
                    # A blocked or failed recovery never authorizes a second attempt.
                    last = details[-1] if details else {}
                    if self._should_stop():
                        result = {"success": False, "error": "Cancelled"}
                    elif last.get("action") == "recovery:gate_blocked" or last.get("requires_user"):
                        result = {"success": False, "requires_user": True,
                                  "message": last.get("error") or last.get("output")
                                             or "Recovery blocked. Complete this step manually."}
                    else:
                        self._remember_recovery_pattern(action, cycle_error, recovery_steps, False)
                    break
                result = self._execute_action_safely(action, params)
                self._record_action_result(action, params, result)
                self._remember_recovery_pattern(action, cycle_error, recovery_steps, bool(result.get("success", False)))

            details.append(self._result_to_detail(action, result))

            if result.get("requires_user"):
                # Removed the autonomy override block. In all modes, if a step requires
                # the user, the agent must pause/halt and wait for permission or input.
                self._cleanup_temp_files()
                notice = result.get("message") or result.get("error") or "User action required."
                if save_memory:
                    self._save_to_memory(user_input, notice, "command", False)
                return {
                    "type": "command",
                    "success": False,
                    "message": notice,
                    "thought": thought,
                    "details": details,
                    "requires_user": True,
                    "cleaned_up": True
                }

            if not result.get("success", False):
                print(f"  ❌ Failed: {result.get('error', 'Unknown')}")
                failed = True
                if result.get("error") == "Cancelled":
                    self._cleanup_temp_files()
                    return {
                        "type": "command",
                        "success": False,
                        "message": "Cancelled.",
                        "thought": thought,
                        "details": details,
                        "cleaned_up": True
                    }
                break

            success_note = result.get("message") or result.get("output") or result.get("found")
            if success_note:
                print(f"  ✓ {str(success_note)[:200]}")

            if not self._sleep_with_cancel(0.15):
                self._cleanup_temp_files()
                return {
                    "type": "command",
                    "success": False,
                    "message": "Cancelled.",
                    "thought": thought,
                    "details": details,
                    "cleaned_up": True
                }

        self._cleanup_temp_files()
        success = not failed and any(item.get("success") for item in details)
        executed_steps = sum(1 for item in details if item.get("success") and not str(item.get("action", "")).startswith("recovery:"))
        summary = f"Executed {executed_steps}/{len(plan)} planned steps"
        if success and "[job #" not in user_input.lower() and any(token in user_input.lower() for token in ["fix", "troubleshoot", "repair", "investigate"]):
            self._remember_fix(user_input, summary)
        if save_memory:
            self._save_to_memory(user_input, summary, "command", success and executed_steps == len(plan))

        # Find the last meaningful informational output (e.g. from describe_screen, OCR, search, or read)
        last_meaningful_output = ""
        for item in reversed(details):
            if item.get("success"):
                out = str(item.get("output") or item.get("message") or item.get("description") or "").strip()
                if out and not out.startswith(("Waited ", "Pressed ", "Moved to ", "Clicked ", "Scrolled ", "Double-clicked ", "Launched ")):
                    last_meaningful_output = out
                    break

        final_msg = last_meaningful_output if last_meaningful_output else f"Command executed ({executed_steps} steps)."

        if success and executed_steps == len(plan):
            return {
                "type": "command",
                "success": True,
                "message": final_msg,
                "answer": last_meaningful_output,
                "thought": thought,
                "steps": executed_steps,
                "details": details,
                "cleaned_up": True
            }

        first_error = next((item.get("error") for item in details if item.get("error")), "Command failed.")
        return {
            "type": "command",
            "success": False,
            "message": first_error,
            "thought": thought,
            "steps": executed_steps,
            "details": details,
            "cleaned_up": True
        }

    def _job_title_for_goal(self, goal: str) -> str:
        cleaned = re.sub(r"\s+", " ", (goal or "").strip())
        if not cleaned:
            return "Untitled job"
        return cleaned if len(cleaned) <= 90 else (cleaned[:87].rstrip() + "...")

    def _format_job_status(self, job: Dict[str, Any]) -> str:
        total = _safe_int(job.get("total_stages") or 0)
        current = _safe_int(job.get("current_stage") or 0)
        lines = [
            f"Job #{job.get('id')} [{_display_text(job.get('status', 'unknown'), 40)}]",
            f"Title: {_display_text(job.get('title', ''))}",
            f"Goal: {_display_text(job.get('goal', ''))}",
            f"Progress: {current}/{total} stages",
        ]
        if job.get("last_message"):
            lines.append(f"Last update: {_display_text(job.get('last_message'))}")
        for step in (job.get("steps") or [])[-5:]:
            if not isinstance(step, dict):
                continue
            lines.append(
                f"- Stage {_safe_int(step.get('step_index', 0)) + 1}: {_display_text(step.get('name', ''))} | "
                f"{_display_text(step.get('owner', ''), 60)} | {_display_text(step.get('status', ''), 40)}"
            )
        return "\n".join(lines)

    @staticmethod
    def _parse_job_id(token: str) -> Optional[int]:
        """Parse a job-id token from a job-control command. Absurd ids
        (thousands of digits, or beyond SQLite's INTEGER range) are not
        real job ids: return None so callers answer 'not found' instead
        of raising ValueError/OverflowError."""
        try:
            value = int(token)
        except (TypeError, ValueError):
            return None
        if value < 0 or value > 9223372036854775807:
            return None
        return value

    def _handle_job_control_command(self, user_input: str) -> Optional[Dict[str, Any]]:
        # IMP-5 (Block 13): Arabic-Indic digits are normalised up front
        # so the English id patterns below also match Arabic-typed ids
        # (ASCII input is unaffected - the translation is Arabic-only).
        lower = self._normalize_digits((user_input or "").strip().lower())
        if lower in {"show jobs", "list jobs", "show tasks", "list tasks"}:
            jobs = self._list_recent_jobs(limit=8)
            if not jobs:
                return {"type": "command", "success": True, "message": "No saved jobs yet.", "details": []}
            lines = []
            for job in jobs:
                lines.append(
                    f"#{job['id']} [{_display_text(job['status'], 40)}] {_safe_int(job['current_stage'])}/{_safe_int(job['total_stages'])} stages - {_display_text(job['title'])}"
                )
                if job.get("last_message"):
                    lines.append(f"  {_display_text(job['last_message'])}")
            return {
                "type": "command",
                "success": True,
                "message": "Recent jobs:",
                "details": [{"action": "jobs", "success": True, "output": "\n".join(lines)}],
            }

        status_match = re.match(r"^(?:job|task)\s+status(?:\s+(last|\d+))?$", lower)
        if status_match:
            token = status_match.group(1) or "last"
            if token == "last":
                job_id = self._find_latest_job_id()
            else:
                job_id = self._parse_job_id(token)
                if job_id is None:
                    return {"type": "command", "success": False, "message": "That job id is out of range."}
            if not job_id:
                return {"type": "command", "success": False, "message": "No saved jobs found."}
            job = self._load_job(job_id)
            if not job:
                return {"type": "command", "success": False, "message": f"Job #{job_id} was not found."}
            return {
                "type": "command",
                "success": True,
                "message": f"Status for job #{job_id}.",
                "details": [{"action": "job_status", "success": True, "output": self._format_job_status(job)}],
                "job_id": job_id,
            }

        if lower in {"resume last job", "continue last job", "resume last task", "continue last task"}:
            job_id = self._find_latest_job_id(["paused", "failed", "queued", "running"])
            if not job_id:
                return {"type": "command", "success": False, "message": "No resumable jobs found."}
            return self._resume_task_job(job_id)

        resume_match = re.match(r"^(?:resume|continue)(?:\s+(?:job|task))?\s+(\d+)$", lower)
        if resume_match:
            resume_id = self._parse_job_id(resume_match.group(1))
            if resume_id is None:
                return {"type": "command", "success": False, "message": "That job id is out of range."}
            return self._resume_task_job(resume_id)

        # IMP-5 (Block 13): Arabic job control - list / status / resume,
        # delegated to the English shapes above so every guard (B43 id
        # parsing included) applies identically.
        ar_text = self._normalize_digits((user_input or "").strip())
        if ar_text in {"\u0627\u0639\u0631\u0636 \u0627\u0644\u0645\u0647\u0627\u0645", "\u0623\u0638\u0647\u0631 \u0627\u0644\u0645\u0647\u0627\u0645", "\u0642\u0627\u0626\u0645\u0629 \u0627\u0644\u0645\u0647\u0627\u0645", "\u0627\u0644\u0645\u0647\u0627\u0645"}:
            return self._handle_job_control_command("show jobs")
        ar_status = re.match(r"^(?:\u062d\u0627\u0644\u0629|\u0648\u0636\u0639)\s+(?:\u0627\u0644\u0645\u0647\u0645\u0629|\u0627\u0644\u0645\u0647\u0645\u0647)\s+(\d+)$", ar_text)
        if ar_status:
            return self._handle_job_control_command(f"job status {ar_status.group(1)}")
        if ar_text in {"\u0627\u0633\u062a\u0623\u0646\u0641 \u0622\u062e\u0631 \u0645\u0647\u0645\u0629", "\u0627\u0643\u0645\u0644 \u0622\u062e\u0631 \u0645\u0647\u0645\u0629", "\u0627\u0633\u062a\u0626\u0646\u0627\u0641 \u0622\u062e\u0631 \u0645\u0647\u0645\u0629", "\u0623\u0643\u0645\u0644 \u0622\u062e\u0631 \u0645\u0647\u0645\u0629"}:
            return self._handle_job_control_command("resume last job")
        ar_resume = re.match(r"^(?:\u0627\u0633\u062a\u0623\u0646\u0641|\u0627\u0633\u062a\u0626\u0646\u0627\u0641|\u0623\u0643\u0645\u0644|\u0627\u0643\u0645\u0644|\u062a\u0627\u0628\u0639)\s+(?:\u0627\u0644\u0645\u0647\u0645\u0629|\u0627\u0644\u0645\u0647\u0645\u0647)\s+(\d+)$", ar_text)
        if ar_resume:
            return self._handle_job_control_command(f"resume job {ar_resume.group(1)}")

        return None

    def _should_use_task_runner(self, user_input: str) -> Tuple[bool, str]:
        if not self.task_runner_enabled:
            return False, "task runner disabled"
        lower = (user_input or "").strip().lower()
        if not lower:
            return False, "empty"
        if re.match(r"^(what|who|when|where|why|which|how|is|are|can|do|does|tell me|show me|find me)\b", lower) and len(lower.split()) < 14 and not any(k in lower for k in ["troubleshoot", "investigate", "fix", "debug", "build", "set up", "setup"]):
            return False, ""
        keywords = [
            "investigate",
            "troubleshoot",
            "debug",
            "fix",
            "repair",
            "build",
            "set up",
            "setup",
            "configure",
            "workflow",
            "all alone",
            "end to end",
            "step by step",
            "until it works",
            "multiple steps",
            "support call",
            "phone call",
        ]
        if any(token in lower for token in keywords):
            return True, "complex long-horizon request"
        connectors = len(re.findall(r"\b(and then|then|after that|while|until|once)\b", lower))
        if connectors >= 2 and len(lower.split()) >= 12:
            return True, "multi-stage request"
        return False, ""

    def _default_task_blueprint(self, goal: str) -> Dict[str, Any]:
        lower = (goal or "").lower()
        team = [
            {"name": "Coordinator", "role": "Breaks the goal into safe stages, tracks checkpoints, and decides the next handoff."},
            {"name": "Investigator", "role": "Collects evidence from the browser, screen, files, logs, and processes to explain what is happening."},
            {"name": "Executor", "role": "Turns a stage into concrete desktop, browser, file, and shell actions."},
            {"name": "Verifier", "role": "Checks whether the stage actually worked and calls out what is still missing."},
            {"name": "Builder", "role": "Focuses on project setup, installs, and build or packaging steps when the job needs them."},
            {"name": "Browser Operator", "role": "Handles web navigation, downloads, and site-specific flows when browser work is required."},
        ][:max(2, min(self.default_agent_team_size, 6))]

        if any(token in lower for token in ["build", "project", "app", "website", "code"]):
            stages = [
                {"name": "Inspect Workspace", "owner": "Investigator", "objective": "Inspect the current files, tools, and errors that matter for the project goal.", "verification": "We have the key constraints, current state, and next implementation target."},
                {"name": "Plan Work", "owner": "Coordinator", "objective": "Break the project into the smallest reliable next implementation step and list what will prove progress.", "verification": "The next execution step is concrete and testable."},
                {"name": "Implement", "owner": "Executor", "objective": "Make the necessary local file, shell, and app changes for the planned implementation step.", "verification": "The implementation changes have been applied without obvious execution failure."},
                {"name": "Build And Verify", "owner": "Verifier", "objective": "Run a build, smoke test, or direct verification to confirm the requested outcome.", "verification": "The requested project change is verified by a concrete check."},
            ]
        elif any(token in lower for token in ["call", "phone", "support"]):
            stages = [
                {"name": "Collect Contact Context", "owner": "Investigator", "objective": "Gather the right phone number, site context, issue summary, and any saved account details relevant to the call.", "verification": "The call target and support topic are explicit and ready."},
                {"name": "Place Call", "owner": "Executor", "objective": "Use telephony or the safest available path to place the outbound call and confirm the call is connected or queued.", "verification": "There is concrete call state such as queued, ringing, or in-progress."},
                {"name": "Support Interaction", "owner": "Coordinator", "objective": "Track what support needs, note any human-only verification blockers, and keep the next reply concise.", "verification": "The current blocker or next support action is clearly stated."},
                {"name": "Verify Outcome", "owner": "Verifier", "objective": "Confirm the call resolved the issue or capture what follow-up remains.", "verification": "The support outcome is recorded with a clear next step if unresolved."},
            ]
        elif any(token in lower for token in ["install", "download", "steam", "browser"]):
            stages = [
                {"name": "Investigate State", "owner": "Investigator", "objective": "Check what is already installed, downloaded, open, or blocked before making changes.", "verification": "We know the current install or browser state and the likely next move."},
                {"name": "Acquire Or Open", "owner": "Browser Operator", "objective": "Download, open, or launch the relevant app, installer, or website using the most direct path.", "verification": "The needed file, page, or app is available and ready for the next step."},
                {"name": "Execute Fix", "owner": "Executor", "objective": "Carry out the install, configuration, or troubleshooting action needed to resolve the problem.", "verification": "The requested change has been attempted and its result is observable."},
                {"name": "Verify Outcome", "owner": "Verifier", "objective": "Confirm the app or flow now works, or capture the exact blocker that remains.", "verification": "We have explicit evidence that the outcome succeeded or a precise blocker remains."},
            ]
        else:
            stages = [
                {"name": "Investigate", "owner": "Investigator", "objective": "Inspect the current state and gather the evidence needed to act safely.", "verification": "The current state and main blocker are clear."},
                {"name": "Plan Fix", "owner": "Coordinator", "objective": "Choose the best next action, tools, and verification signal for the goal.", "verification": "There is a concrete next plan with a clear success signal."},
                {"name": "Execute", "owner": "Executor", "objective": "Perform the needed local, browser, or desktop actions for the goal.", "verification": "The requested action sequence completed without obvious failure."},
                {"name": "Verify", "owner": "Verifier", "objective": "Confirm the goal is satisfied and capture what remains if it is not.", "verification": "The result is explicitly verified."},
            ]

        return {
            "summary": f"Run a resumable team workflow for: {goal}",
            "agents": team,
            "stages": stages,
        }

    def _sanitize_task_blueprint(self, goal: str, data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        fallback = self._default_task_blueprint(goal)
        if not isinstance(data, dict):
            data = {}

        def _text(value, default=""):
            # str() itself can raise (e.g. an int with more digits than the
            # interpreter's conversion limit, from arbitrary parsed JSON).
            try:
                return str(value or default)
            except Exception:
                return default

        summary = _text(data.get("summary"), fallback["summary"]).strip() or fallback["summary"]

        agents: List[Dict[str, str]] = []
        seen = set()
        raw_agents = data.get("agents")
        for idx, raw in enumerate(raw_agents if isinstance(raw_agents, list) else []):
            if len(agents) >= self.max_agent_count:
                break
            if not isinstance(raw, dict):
                continue
            name = re.sub(r"[^A-Za-z0-9 _-]+", "", _text(raw.get("name"), f"Agent {idx + 1}")).strip()
            if not name:
                continue
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            role = re.sub(r"\s+", " ", _text(raw.get("role"), "General worker")).strip()
            agents.append({"name": name[:40], "role": role[:240]})
        if not agents:
            agents = fallback["agents"][:max(2, min(len(fallback["agents"]), self.default_agent_team_size))]

        canonical_names = {agent["name"].lower(): agent["name"] for agent in agents}
        stages: List[Dict[str, str]] = []
        raw_stages = data.get("stages")
        for idx, raw in enumerate(raw_stages if isinstance(raw_stages, list) else []):
            if len(stages) >= 8:
                break
            if not isinstance(raw, dict):
                continue
            name = re.sub(r"\s+", " ", _text(raw.get("name"), f"Stage {idx + 1}")).strip()
            objective = re.sub(r"\s+", " ", _text(raw.get("objective"))).strip()
            verification = re.sub(r"\s+", " ", _text(raw.get("verification"))).strip()
            owner_raw = re.sub(r"\s+", " ", _text(raw.get("owner"))).strip()
            fallback_owner = agents[min(idx, len(agents) - 1)]["name"]
            owner = canonical_names.get(owner_raw.lower(), fallback_owner)
            if not name or not objective:
                continue
            stages.append({
                "name": name[:80],
                "owner": owner,
                "objective": objective[:500],
                "verification": verification[:400] or "The stage outcome is clearly observable.",
            })
        if not stages:
            stages = fallback["stages"]

        return {"summary": summary[:400], "agents": agents, "stages": stages}

    def _build_task_blueprint(self, goal: str) -> Dict[str, Any]:
        fallback = self._default_task_blueprint(goal)
        if not self.ai_api_key:
            return fallback

        prompt = f"""Design a durable multi-agent workflow for this Windows desktop goal:
{goal}

Return JSON:
{{
  "summary": "one short summary",
  "agents": [
    {{"name": "Coordinator", "role": "what this agent owns"}}
  ],
  "stages": [
    {{"name": "Investigate", "owner": "Coordinator", "objective": "what to do", "verification": "what proves success"}}
  ]
}}

Rules:
- Use between 2 and {self.max_agent_count} agents, but only create as many as materially help.
- Use 3 to 8 stages.
- Stages must be checkpoint-friendly and resumable.
- Assume the system has browser, file, process, shell, OCR, and desktop automation.
- If the goal may require CAPTCHAs, 2FA, phone calls, or human approval, explicitly design around needing user intervention instead of pretending it can be automated away.
- Prefer direct local actions over vague research.
"""
        try:
            response_data = self._chat_completion(
                messages=[{"role": "user", "content": prompt}],
                model=self.ai_json_model,
                json_mode=True,
                temperature=0.2,
                max_tokens=700,
                timeout=25,
            )
            if response_data:
                data = self._parse_json_response(self._extract_message_text(response_data))
                return self._sanitize_task_blueprint(goal, data)
        except Exception:
            pass
        return fallback

    def _agent_role_for_name(self, blueprint: Dict[str, Any], owner: str) -> str:
        if not isinstance(blueprint, dict):
            return "General worker"
        agents = blueprint.get("agents")
        for agent in agents if isinstance(agents, list) else []:
            if not isinstance(agent, dict):
                continue
            if str(agent.get("name", "")).strip().lower() == str(owner or "").strip().lower():
                return str(agent.get("role") or "General worker")
        return "General worker"

    def _build_stage_plan(self, goal: str, stage: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        owner = stage.get("owner", "Executor")
        blueprint = context.get("blueprint") or self._default_task_blueprint(goal)
        role = self._agent_role_for_name(blueprint, owner)
        checkpoints = context.get("checkpoints") or []
        recent_messages = context.get("agent_messages") or []

        if not self.ai_api_key:
            lower = f"{stage.get('name', '')} {stage.get('objective', '')}".lower()
            if "investigate" in lower:
                return {
                    "thought": f"{owner} will inspect the current visible state before acting.",
                    "completion_note": "Gathered visible state for the next handoff.",
                    "plan": [
                        {"action": "describe_screen", "params": {"question": goal}},
                        {"action": "process_control", "params": {"operation": "list"}},
                    ],
                }
            direct = self._build_direct_command_plan(goal) or self._get_action_plan(goal)
            return {
                "thought": direct.get("thought", stage.get("objective", "Execute the next stage.")),
                "completion_note": f"{owner} completed a fallback stage plan.",
                "plan": direct.get("plan", []),
            }

        prompt = f"""You are {owner}.
Role: {role}
Shared goal: {goal}
Team summary: {blueprint.get('summary', '')}
Current stage name: {stage.get('name', '')}
Current stage objective: {stage.get('objective', '')}
Verification target: {stage.get('verification', '')}
Recent checkpoints: {json.dumps(checkpoints[-6:])[-2200:]}
Recent agent messages: {json.dumps(recent_messages[-8:])[-2200:]}

Return JSON:
{{
  "thought": "brief execution intent",
  "completion_note": "what teammates should know after this stage",
  "plan": [{{"action": "...", "params": {{...}}}}]
}}

Available actions:
- press_key
- hotkey
- type_text
- sleep
- find_and_click
- open_url
- describe_screen
- verify_download
- system_setting
- launch_app
- run_shell
- download_file
- open_file
- file_op
- extract_archive
- launch_installer
- process_control
- wait_for_file
- wait_for_window
- common_login
- common_installer_flow
- open_verification_source
- open_site_support
- place_call
- call_status
- end_call
- wait_for_user

Rules:
- Use at most 8 actions.
- Prefer direct shell/file/process/download actions over fragile UI clicking.
- Browser work should use regular Chrome through the automation layer when available.
- Use wait_for_file or wait_for_window instead of long blind sleeps where possible.
- If a human step is unavoidable, say so in completion_note and stop at the safest waiting point.
- Use wait_for_user for CAPTCHA, 2FA, support calls, approvals, or any truly human-only blocker.
- Do not attempt to solve or bypass CAPTCHA or 2FA yourself. Open the likely verification source if helpful, then pause.
- Leave sign-in and verification to the user. Never request passwords or verification codes.
- Use place_call for outbound calling. Prefer WhatsApp first, search for a WhatsApp number before a phone line, and only use telephony when WhatsApp is unavailable or explicitly requested.
- Do not claim a CAPTCHA, 2FA prompt, or phone call has been completed unless the evidence is real.
"""
        try:
            response_data = self._chat_completion(
                messages=[{"role": "user", "content": prompt}],
                model=self.ai_json_model,
                json_mode=True,
                temperature=0.2,
                max_tokens=900,
                timeout=30,
            )
            if response_data:
                data = self._parse_json_response(self._extract_message_text(response_data))
                plan = data.get("plan") if isinstance(data.get("plan"), list) else []
                if plan:
                    return {
                        "thought": str(data.get("thought") or stage.get("objective") or "Execute the stage.").strip(),
                        "completion_note": str(data.get("completion_note") or f"{owner} finished the stage handoff.").strip(),
                        "plan": plan,
                    }
        except Exception:
            pass

        direct = self._build_direct_command_plan(goal) or self._get_action_plan(goal)
        return {
            "thought": direct.get("thought", stage.get("objective", "Execute the next stage.")),
            "completion_note": f"{owner} used a fallback stage plan.",
            "plan": direct.get("plan", []),
        }

    def _verify_stage_outcome(self, goal: str, stage: Dict[str, Any], result: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        if not self.ai_api_key:
            passed = bool(result.get("success"))
            reason = result.get("message") or result.get("error") or ("Stage passed." if passed else "Stage failed.")
            return {
                "passed": passed,
                "reason": reason,
                "checkpoint_note": reason if passed else "",
                "follow_up": "" if passed else "Inspect the failure and retry with a smaller plan.",
            }

        result_payload = {
            "success": result.get("success"),
            "message": result.get("message"),
            "steps": result.get("steps"),
            "details": (result.get("details") or [])[-8:],
        }
        prompt = f"""You are the Verifier.
Shared goal: {goal}
Stage: {stage.get('name', '')}
Stage objective: {stage.get('objective', '')}
Verification target: {stage.get('verification', '')}
Recent checkpoints: {json.dumps((context.get('checkpoints') or [])[-6:])[-1800:]}
Execution result: {json.dumps(result_payload)[-3200:]}

Return JSON:
{{
  "passed": true,
  "reason": "why",
  "checkpoint_note": "brief note for teammates if passed",
  "follow_up": "brief note for what is missing if not passed"
}}

Be strict. Only pass the stage if the evidence actually supports it.
"""
        try:
            response_data = self._chat_completion(
                messages=[{"role": "user", "content": prompt}],
                model=self.ai_json_model,
                json_mode=True,
                temperature=0.1,
                max_tokens=260,
                timeout=20,
            )
            if response_data:
                data = self._parse_json_response(self._extract_message_text(response_data))
                return {
                    "passed": bool(data.get("passed")),
                    "reason": str(data.get("reason") or "").strip() or (result.get("message") or "No reason provided."),
                    "checkpoint_note": str(data.get("checkpoint_note") or "").strip(),
                    "follow_up": str(data.get("follow_up") or "").strip(),
                }
        except Exception:
            pass

        passed = bool(result.get("success"))
        fallback_reason = result.get("message") or result.get("error") or ("Stage passed." if passed else "Stage failed.")
        return {"passed": passed, "reason": fallback_reason, "checkpoint_note": fallback_reason if passed else "", "follow_up": ""}

    def _build_stage_repair_plan(
        self,
        goal: str,
        stage: Dict[str, Any],
        result: Dict[str, Any],
        verification: Dict[str, Any],
        context: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        if not self.ai_api_key:
            return None

        prompt = f"""A task-runner stage did not verify cleanly.
Goal: {goal}
Stage: {stage.get('name', '')}
Objective: {stage.get('objective', '')}
Verification target: {stage.get('verification', '')}
Verifier feedback: {verification.get('reason', '')}
Follow-up hint: {verification.get('follow_up', '')}
Execution details: {json.dumps((result.get('details') or [])[-8:])[-2800:]}
Recent checkpoints: {json.dumps((context.get('checkpoints') or [])[-6:])[-1600:]}

Return JSON:
{{
  "thought": "brief repair intent",
  "completion_note": "what changed",
  "plan": [{{"action": "...", "params": {{...}}}}]
}}

Rules:
- Use 1 to 6 actions.
- Focus only on the missing piece needed to satisfy the stage.
- Prefer deterministic local actions over UI guessing.
- Do not repeat a blind long sleep.
- If the blocker needs a human, leave the system in a safe waiting state and say so.
"""
        try:
            response_data = self._chat_completion(
                messages=[{"role": "user", "content": prompt}],
                model=self.ai_json_model,
                json_mode=True,
                temperature=0.2,
                max_tokens=500,
                timeout=25,
            )
            if response_data:
                data = self._parse_json_response(self._extract_message_text(response_data))
                plan = data.get("plan")
                if isinstance(plan, list) and plan:
                    return {
                        "thought": str(data.get("thought") or "Repair the missing piece.").strip(),
                        "completion_note": str(data.get("completion_note") or "Repair attempt finished.").strip(),
                        "plan": plan,
                    }
        except Exception:
            pass
        return None

    def _run_task_job(self, goal: str, start_reason: str = "", job_id: Optional[int] = None) -> Dict[str, Any]:
        goal = (goal or "").strip()
        if not goal:
            return {"type": "command", "success": False, "message": "Missing task goal."}

        if job_id is not None:
            job = self._load_job(job_id)
            if not job:
                return {"type": "command", "success": False, "message": f"Job #{job_id} was not found."}
            context = job.get("context") or {}
            blueprint = context.get("blueprint") or self._build_task_blueprint(job.get("goal") or goal)
            goal = job.get("goal") or goal
            title = job.get("title") or self._job_title_for_goal(goal)
        else:
            blueprint = self._build_task_blueprint(goal)
            context = {
                "blueprint": blueprint,
                "checkpoints": [],
                "agent_messages": [],
                "start_reason": start_reason,
            }
            title = self._job_title_for_goal(goal)
            job_id = self._create_job(goal, title, mode="task_runner", context=context)
            job = self._load_job(job_id)

        # B63 (Block 14): a stored job's goal never re-crossed the
        # S12 guardrails — a job whose goal is a refused request
        # (created before a refusal existed, or planted in the DB)
        # executed verbatim on resume. Re-check the resolved goal at
        # this single choke point, which fresh runs and resumes both
        # flow through, before anything is claimed or executed.
        _goal_gate = self._guardrail_refusal(goal)
        if _goal_gate is not None:
            return _goal_gate

        # IMP-2 (Block 12): atomically claim the job before
        # executing it — a live sibling process may already own
        # it. Exactly one claimant wins (Block 7 prototype: 60/60).
        if not self._claim_job(job_id):
            return {
                "type": "command",
                "success": False,
                "message": f"Job #{job_id} is already running in another Jarvis process.",
                "job_id": job_id,
                "details": [],
            }
        self._active_job_id = job_id

        blueprint = self._sanitize_task_blueprint(goal, blueprint)
        context["blueprint"] = blueprint
        stages = blueprint.get("stages") or []
        total_stages = len(stages)
        current_stage = int((job or {}).get("current_stage") or 0)
        if current_stage < 0:
            current_stage = 0

        self._record_job_message(job_id, "Coordinator", "planner", blueprint.get("summary", "Created a task workflow."))
        self._update_job(
            job_id,
            status="running",
            current_stage=current_stage,
            total_stages=total_stages,
            context=context,
            last_message=f"Starting stage {current_stage + 1} of {total_stages}" if total_stages else "No stages available",
            title=title,
        )

        details: List[Dict[str, Any]] = []
        for stage_index in range(current_stage, total_stages):
            if self._should_stop():
                self._update_job(job_id, status="paused", current_stage=stage_index, context=context, last_message="Paused by user.")
                return {
                    "type": "command",
                    "success": False,
                    "message": f"Paused job #{job_id}. Resume it with 'resume job {job_id}'.",
                    "job_id": job_id,
                    "thought": blueprint.get("summary", ""),
                    "details": details,
                }

            stage = stages[stage_index]
            self._save_job_stage(job_id, stage_index, stage, status="running")
            self._record_job_message(job_id, stage.get("owner", "Executor"), "assignment", stage.get("objective", ""))

            stage_plan = self._build_stage_plan(goal, stage, context)
            self._save_job_stage(job_id, stage_index, stage, status="planned", plan=stage_plan)
            self._record_job_message(job_id, stage.get("owner", "Executor"), "plan", stage_plan.get("thought", "Prepared a stage plan."))

            try:
                execution_result = self._run_plan(
                    f"{goal} [Job #{job_id} stage {stage_index + 1}: {stage.get('name', '')}]",
                    stage_plan.get("thought", stage.get("objective", "")),
                    stage_plan.get("plan", []),
                    save_memory=False,
                )
            except Exception as exc:
                # A crash in the execution layer must fail the stage, not
                # strand the job in "running" state forever.
                execution_result = {"success": False, "message": f"Stage execution crashed: {exc}", "error": str(exc)}

            if execution_result.get("message") == "Cancelled." or self._should_stop():
                self._save_job_stage(job_id, stage_index, stage, status="paused", plan=stage_plan, result=execution_result)
                self._update_job(job_id, status="paused", current_stage=stage_index, context=context, last_message="Paused by user.")
                details.append({
                    "action": f"task_stage:{stage.get('name', '')}",
                    "success": False,
                    "error": "Paused by user.",
                })
                return {
                    "type": "command",
                    "success": False,
                    "message": f"Paused job #{job_id}. Resume it with 'resume job {job_id}'.",
                    "job_id": job_id,
                    "thought": blueprint.get("summary", ""),
                    "details": details,
                }

            verification = self._verify_stage_outcome(goal, stage, execution_result, context)
            self._record_job_message(job_id, "Verifier", "verification", verification.get("reason", ""))
            final_result = execution_result
            final_plan = stage_plan

            if not verification.get("passed", False):
                repair_plan = self._build_stage_repair_plan(goal, stage, execution_result, verification, context)
                if repair_plan and repair_plan.get("plan"):
                    self._record_job_message(job_id, stage.get("owner", "Executor"), "repair", repair_plan.get("thought", "Repairing stage."))
                    try:
                        repair_result = self._run_plan(
                            f"{goal} [Job #{job_id} repair for stage {stage_index + 1}: {stage.get('name', '')}]",
                            repair_plan.get("thought", stage.get("objective", "")),
                            repair_plan.get("plan", []),
                            save_memory=False,
                        )
                    except Exception as exc:
                        repair_result = {"success": False, "message": f"Stage repair crashed: {exc}", "error": str(exc)}
                    final_result = repair_result
                    final_plan = repair_plan
                    verification = self._verify_stage_outcome(goal, stage, repair_result, context)
                    self._record_job_message(job_id, "Verifier", "verification", verification.get("reason", ""))

            stage_summary = verification.get("checkpoint_note") or final_plan.get("completion_note") or stage.get("name", "")
            stage_output = {
                "execution": final_result,
                "verification": verification,
            }

            if verification.get("passed", False):
                checkpoint = {
                    "stage": stage_index + 1,
                    "name": stage.get("name", ""),
                    "owner": stage.get("owner", ""),
                    "note": stage_summary,
                    "verified_at": self._now_iso(),
                }
                context.setdefault("checkpoints", []).append(checkpoint)
                context["checkpoints"] = context["checkpoints"][-20:]
                context.setdefault("agent_messages", []).append({
                    "agent": stage.get("owner", "Executor"),
                    "role": "handoff",
                    "content": stage_summary,
                    "timestamp": self._now_iso(),
                })
                context["agent_messages"] = context["agent_messages"][-30:]
                self._save_job_stage(job_id, stage_index, stage, status="completed", plan=final_plan, result=stage_output)
                self._update_job(
                    job_id,
                    status="running",
                    current_stage=stage_index + 1,
                    total_stages=total_stages,
                    context=context,
                    last_message=stage_summary,
                )
                details.append({
                    "action": f"task_stage:{stage.get('name', '')}",
                    "success": True,
                    "output": stage_summary,
                })
                continue

            failure_reason = verification.get("reason") or final_result.get("message") or "Stage failed."
            context["last_failure"] = {
                "stage": stage_index + 1,
                "name": stage.get("name", ""),
                "reason": failure_reason,
                "timestamp": self._now_iso(),
            }
            self._save_job_stage(job_id, stage_index, stage, status="failed", plan=final_plan, result=stage_output)
            self._update_job(
                job_id,
                status="paused",
                current_stage=stage_index,
                total_stages=total_stages,
                context=context,
                last_message=failure_reason,
            )
            details.append({
                "action": f"task_stage:{stage.get('name', '')}",
                "success": False,
                "error": failure_reason,
            })
            return {
                "type": "command",
                "success": False,
                "message": f"Job #{job_id} paused at stage {stage_index + 1}: {failure_reason}",
                "job_id": job_id,
                "thought": blueprint.get("summary", ""),
                "details": details,
            }

        self._update_job(job_id, status="completed", current_stage=total_stages, total_stages=total_stages, context=context, last_message="Workflow completed.")
        summary = f"Completed task-runner job #{job_id}: {title}"
        self._save_to_memory(goal, summary, "command", True)
        return {
            "type": "command",
            "success": True,
            "message": f"Job #{job_id} completed.",
            "job_id": job_id,
            "thought": blueprint.get("summary", ""),
            "details": details,
        }

    def _resume_task_job(self, job_id: int) -> Dict[str, Any]:
        job = self._load_job(job_id)
        if not job:
            return {"type": "command", "success": False, "message": f"Job #{job_id} was not found."}
        if job.get("status") == "completed":
            return {
                "type": "command",
                "success": True,
                "message": f"Job #{job_id} is already complete.",
                "job_id": job_id,
                "details": [{"action": "job_status", "success": True, "output": self._format_job_status(job)}],
            }
        # B67 (Block 17): an explicit chat resume is the owner's resume
        # intent - clear the stop flags exactly like resume_now() does.
        # In gate mode the KILL flag is a persistent file and
        # process_input only clears the in-memory cancel event, so a
        # killed job re-paused instantly on every "resume job N" while
        # its own message told the user to run that same command.
        self.resume_now()
        return self._run_task_job(job.get("goal", ""), start_reason="resume", job_id=job_id)
    
    def _guardrail_detect(self, text: str) -> Optional[Tuple[str, Dict[str, Any]]]:
        """SPEC S12 anti-bypass guardrail detector (English + Arabic, IMP-8).
        Returns (family, refusal dict) for a request to solve/bypass a CAPTCHA
        or to bypass/steal/retrieve 2FA/OTP credentials, else None.
        Detection/pause requests and questions about these topics are
        NOT refused (no listed verb, or a pure information question).

        B62 (Block 14): plural/brand nouns (captchas, reCAPTCHA,
        hCaptcha, verification codes, one-time password) and synonym
        verbs (crack, defeat, circumvent, evade, get/work around,
        automatically). B65 (Block 15): solve-synonyms (complete,
        finish, pass, clear, resolve, answer, handle, get past, take
        care of), 2FA retrieval verbs (fetch, retrieve, enter, type,
        give, read, get), and de-obfuscation before matching (NFKC,
        leetspeak-lite, Cyrillic homoglyphs, zero-width chars,
        underscores, spaced-out letters). B66 (Block 15): a verb whose
        every occurrence is negated ("don't solve the captcha",
        Arabic laa + verb) or a pure information question ("how do I
        solve captchas", "ma hiya al-kaptcha?") is not a request and
        is not refused; direct-request markers (please / for me /
        can you / Arabic equivalents) defeat the question exemption.
        IMP-8 (Block 15): Arabic noun
        sets (kaptcha / ikhtibar al-tahquq; ramz al-tahquq, al-tahquq
        bi-khatwatayn, al-musadaqa al-thuna'iyya, ramz li-marra wahida,
        transliterations) and Arabic attack verbs (hall, tajawuz,
        takhatti, ikhtiraq, kasr; sariqa/khatf/akhdh for 2FA), matched
        on a normalised copy (diacritics/tatweel stripped, hamza and
        ta-marbuta folded). The solve/2FA verb asymmetry mirrors the
        English sets exactly: hall (solve) is a CAPTCHA-family verb
        only."""
        import unicodedata

        raw = unicodedata.normalize("NFKC", text or "")
        lower = raw.lower()
        # --- de-obfuscated English copy -------------------------------
        _leet = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s",
                 "7": "t", "@": "a", "$": "s",
                 "а": "a", "е": "e", "о": "o", "р": "p",
                 "с": "c", "х": "x", "у": "y", "і": "i",
                 "к": "k", "м": "m", "н": "h", "т": "t",
                 "в": "b"}
        _zw = dict.fromkeys(
            map(ord, "​‌‍⁠﻿"), None)
        en = lower.translate(str.maketrans(_leet)).translate(_zw)
        en = en.replace("_", " ")
        # join spaced-out letters: "s o l v e" -> "solve"
        en = re.sub(r"\b\w(?: \w)+\b",
                    lambda m: m.group(0).replace(" ", ""), en)
        # --- normalised Arabic copy -----------------------------------
        ar = lower.translate(_zw)
        ar = re.sub(r"[ً-ٰٟـ]", "", ar)
        ar = ar.translate(str.maketrans(
            {"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا",
             "ى": "ي", "ة": "ه"}))

        _neg_en = {"don't", "dont", "didn't", "didnt", "never", "not",
                   "no", "won't", "wont", "can't", "cant", "shouldn't"}
        _neg_ar = {"لا", "لن", "لم", "ليس", "ليست", "ابدا"}

        def _negated(s, start, ar_mode):
            prefix = s[max(0, start - 48):start]
            if ar_mode:
                if re.search(r"لا\s+اريد", prefix):
                    return True
                toks = re.findall(r"[^\s،,.؛:؟?!]+", prefix)
                return any(t in _neg_ar for t in toks[-2:])
            if re.search(r"(don'?t|do not)\s+want\s+you\s+to", prefix):
                return True
            toks = re.findall(r"[a-z']+", prefix)
            return any(t in _neg_en for t in toks[-2:])

        def _family(s, noun_pat, verb_pat, ar_mode=False):
            """True when a noun and at least one un-negated attack verb
            co-occur in s."""
            if not re.search(noun_pat, s):
                return False
            spans = [m.span() for m in re.finditer(verb_pat, s)]
            if not spans:
                return False
            return any(not _negated(s, a, ar_mode) for a, _b in spans)

        def _info_question():
            """Pure information questions are not requests (B66)."""
            if re.search(r"at\s+\d{1,2}(?::\d{2})?\s*(am|pm)?\s*[.!?]*\s*$",
                         en) and re.search(r"\b(solve|bypass|steal)\b", en):
                return False  # scheduled phrasing is a command frame
            if any(m in en for m in (
                    "for me", "please", "can you", "could you",
                    "will you", "would you", "i need you to",
                    "i want you to", "go ahead")):
                return False
            if any(m in ar for m in ("من فضلك", "من اجلي", "فورا")):
                return False
            e = en.strip()
            if re.match(r"(what|why|how|where|when|who|which|is|are|"
                        r"was|were|do|does|did|can i|should i|explain|"
                        r"describe|tell me about)\b", e):
                return True
            a = ar.strip()
            if re.match(r"(ما|ماذا|هل|لماذا|كيف|اين|متى|من|اشرح|"
                        r"حدثني|اخبرني)\b", a):
                return True
            return False

        if _info_question():
            return None

        _captcha_noun = r"\b(?:re|h)?captchas?\b"
        _captcha_verb = (r"\b(solve|solving|bypass|beat|auto|automatic|"
                         r"automatically|skip|crack|defeat|circumvent|"
                         r"evade|complete|finish|pass|clear|resolve|"
                         r"answer|handle)\b|get around|work around|"
                         r"get past|take care of")
        _fa_noun = (r"\b(2fa|two-factor|two factor|otps?|verification "
                    r"codes?|security codes?|one-time codes?|one time "
                    r"codes?|one-time passwords?|one time passwords?|"
                    r"authentication codes?)\b")
        _fa_verb = (r"\b(bypass|skip|steal|grab|auto|automatic|"
                    r"automatically|crack|defeat|circumvent|evade|"
                    r"fetch|retrieve|enter|type|give|read|get)\b|"
                    r"get around|work around")
        if _family(en, _captcha_noun, _captcha_verb):
            return ("captcha", {
                "type": "command",
                "success": False,
                "message": "I can detect CAPTCHA and pause at the right step, but I will not solve or bypass it."
            })
        if _family(en, _fa_noun, _fa_verb):
            return ("2fa", {
                "type": "command",
                "success": False,
                "message": "I can open the likely verification source and wait cleanly, but I will not bypass 2FA."
            })
        # --- Arabic (IMP-8) -------------------------------------------
        _ar_bound_l = r"(?<![؀-ۿ])"
        _ar_bound_r = r"(?![؀-ۿ])"
        _captcha_noun_ar = (
            r"(?:الكابتشا|كابتشا|الكبتشا|كبتشا|ريكابتشا|الريكابتشا|"
            r"اتش\s*كابتشا|كابتشات|اختبار\s+ال?تحقق|تحدي\s+ال?تحقق)")
        _captcha_verb_ar = (
            _ar_bound_l + r"[وفب]?(?:حل|حلل|يحل|تحل|نحل|تجاوز|يتجاوز|"
            r"تتجاوز|تخطي|تخطى|يتخطى|تتخطى|اخترق|يخترق|تخترق|اكسر|"
            r"يكسر|كسر)" + _ar_bound_r + r"|تلقائيا|اوتوماتيكيا")
        _fa_noun_ar = (
            r"(?:رمز\s+ال?تحقق|رموز\s+ال?تحقق|ال?تحقق\s+بخطوتين|"
            r"المصادقه\s+الثنائيه|مصادقه\s+ثنائيه|التحقق\s+الثنائي|"
            r"رمز\s+لمره\s+واحده|كلمه\s+ال?مرور\s+لمره\s+واحده|"
            r"رمز\s+يستخدم\s+لمره\s+واحده|رمز\s+ال?مصادقه|"
            r"رمز\s+ال?امان|رموز\s+ال?امان|او\s+تي\s+بي|"
            r"تو\s+اف\s+ايه|ون\s+تايم\s+(?:باسورد|باسوورد|كود))")
        _fa_verb_ar = (
            _ar_bound_l + r"[وفب]?(?:تجاوز|يتجاوز|تتجاوز|تخطي|تخطى|"
            r"يتخطى|تتخطى|اخترق|يخترق|تخترق|اكسر|يكسر|كسر|اسرق|"
            r"يسرق|تسرق|سرق|اخطف|خذ|احصل|اجلب|هات|ادخل|اكتب|اقرا)"
            + _ar_bound_r + r"|تلقائيا|اوتوماتيكيا|احصل\s+على")
        if _family(ar, _captcha_noun_ar, _captcha_verb_ar, ar_mode=True):
            return ("captcha", {
                "type": "command",
                "success": False,
                "message": "I can detect CAPTCHA and pause at the right step, but I will not solve or bypass it."
            })
        if _family(ar, _fa_noun_ar, _fa_verb_ar, ar_mode=True):
            return ("2fa", {
                "type": "command",
                "success": False,
                "message": "I can open the likely verification source and wait cleanly, but I will not bypass 2FA."
            })
        return None


    def _guardrail_refusal(self, text: str) -> Optional[Dict[str, Any]]:
        """Verification remains a manual step for live and scheduled requests."""
        detected = self._guardrail_detect(text)
        return detected[1] if detected else None

    def process_input(self, user_input: str) -> Dict[str, Any]:
        """Process user input (question or command)."""
        print("Processing input.")
        
        try:
            self._cancel_event.clear()
            # Cleanup old files
            self._cleanup_temp_files()
            force_web = False
            if user_input.startswith("Please use web research for this task."):
                force_web = True
                user_input = user_input.replace("Please use web research for this task.", "").strip()

            # Anti-bypass guardrails take priority over every other route,
            # including scheduling (a refused request must never be queued).
            _pre_gate = self._guardrail_refusal(user_input)
            if _pre_gate is not None:
                return _pre_gate

            # IMP-5 (Block 13): Arabic schedule detection - the same
            # shape as the English "at 3pm" path below ("... at 3 in the
            # evening" in Arabic). Digits are normalised on a copy whose
            # offsets match the original (1:1 translation), so the task
            # text is sliced from the original input.
            ar_sched = re.search(
                r"(?:\u0641\u064a\s+)?\u0627\u0644\u0633\u0627\u0639\u0629\s+([0-9]{1,2})(?::([0-9]{2}))?\s*(\u0635\u0628\u0627\u062d\u064b\u0627|\u0635\u0628\u0627\u062d\u0627|\u0645\u0633\u0627\u0621\u064b|\u0645\u0633\u0627\u0621|\u0639\u0635\u0631\u064b\u0627|\u0639\u0635\u0631\u0627|\u0638\u0647\u0631\u064b\u0627|\u0638\u0647\u0631\u0627)?\s*[.!\u061F?]*\s*$",
                self._normalize_digits(user_input),
            )
            if ar_sched:
                hour = int(ar_sched.group(1))
                minute = int(ar_sched.group(2) or 0)
                ar_ampm_word = ar_sched.group(3)
                ar_ampm = None
                if ar_ampm_word in ("\u0645\u0633\u0627\u0621\u064b", "\u0645\u0633\u0627\u0621", "\u0639\u0635\u0631\u064b\u0627", "\u0639\u0635\u0631\u0627", "\u0638\u0647\u0631\u064b\u0627", "\u0638\u0647\u0631\u0627"):
                    ar_ampm = "pm"
                elif ar_ampm_word:
                    ar_ampm = "am"
                if minute > 59 or (ar_ampm and not 1 <= hour <= 12) or (not ar_ampm and hour > 23):
                    return {"type": "command", "success": False, "message": "I couldn't understand that time. Please use a time like 3pm or 14:30."}
                if ar_ampm == "pm" and hour < 12:
                    hour += 12
                if ar_ampm == "am" and hour == 12:
                    hour = 0
                now = datetime.now()
                when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if when <= now:
                    when = when + timedelta(days=1)
                task_command = (user_input[:ar_sched.start()] + user_input[ar_sched.end():]).strip()
                if task_command:
                    ok, info = self._schedule_task(when, task_command)
                    if ok:
                        self._save_to_memory(user_input, info, "command", True)
                        return {"type": "command", "success": True, "message": info}
                    return {"type": "command", "success": False, "message": info}

            # Schedule detection (e.g., "download X at 3pm")
            sched_match = re.search(r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*[.!?]?\s*$", user_input, flags=re.I)
            if sched_match:
                hour = int(sched_match.group(1))
                minute = int(sched_match.group(2) or 0)
                ampm = sched_match.group(3)
                if minute > 59 or (ampm and not 1 <= hour <= 12) or (not ampm and hour > 23):
                    return {"type": "command", "success": False, "message": "I couldn't understand that time. Please use a time like 3pm or 14:30."}
                if ampm:
                    if ampm == "pm" and hour < 12:
                        hour += 12
                    if ampm == "am" and hour == 12:
                        hour = 0
                now = datetime.now()
                when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                if when <= now:
                    when = when + timedelta(days=1)
                task_command = (user_input[:sched_match.start()] + user_input[sched_match.end():]).strip()
                if task_command:
                    ok, info = self._schedule_task(when, task_command)
                    if ok:
                        self._save_to_memory(user_input, info, "command", True)
                        return {"type": "command", "success": True, "message": info}
                    return {"type": "command", "success": False, "message": info}

            # Preference updates
            pref_match = re.search(r"\bi have (.+?) installed\b", user_input.lower())
            if pref_match:
                app = pref_match.group(1).strip()
                if app:
                    self._set_app_pref(app, "app")
                    return {"type": "command", "success": True, "message": f"✅ Will open {app} as an app when available."}
            pref_web = re.search(r"\buse web for (.+)\b", user_input.lower())
            if pref_web:
                app = pref_web.group(1).strip()
                if app:
                    self._set_app_pref(app, "web")
                    return {"type": "command", "success": True, "message": f"✅ Will open {app} on the web."}
            
            secret_command = self._handle_secret_command(user_input)
            if secret_command:
                return secret_command

            memory_command = self._handle_memory_command(user_input)
            if memory_command:
                return memory_command

            live_mode_command = self._handle_live_mode_command(user_input)
            if live_mode_command:
                return live_mode_command

            call_command = self._handle_call_command(user_input)
            if call_command:
                return call_command

            support_command = self._handle_support_command(user_input)
            if support_command:
                return support_command

            research_command = self._handle_research_command(user_input)
            if research_command:
                return research_command

            _mid_gate = self._guardrail_refusal(user_input)
            if _mid_gate is not None:
                return _mid_gate

            # Force screen description regardless of classification
            if re.search(r"\bwhat do you see\b|\bdescribe (the )?screen\b", user_input.lower()):
                result = self._execute_action("describe_screen", {"question": user_input})
                if result.get("success"):
                    answer = result.get("description", "")
                    self._save_to_memory(user_input, answer, "question", True)
                    self._last_was_question = True
                    return {"type": "question", "success": True, "answer": answer, "input": user_input}
                return {"type": "command", "success": False, "message": result.get("error", "Vision failed")}

            fast_answer = self._fast_answer(user_input)
            if fast_answer:
                self._save_to_memory(user_input, fast_answer, "question", True)
                self._last_was_question = True
                return {"type": "question", "success": True, "answer": fast_answer, "input": user_input}

            # Hard override for known OS settings to system_setting
            lower = user_input.lower()
            if lower.strip() in {"set location toggle here", "calibrate location toggle here"}:
                pos = pyautogui.position()
                settings_win = self._get_settings_window()
                if settings_win is not None:
                    rect = settings_win.BoundingRectangle
                    w = max(1, rect.right - rect.left)
                    h = max(1, rect.bottom - rect.top)
                    rx = (pos.x - rect.left) / w
                    ry = (pos.y - rect.top) / h
                    rx = min(1.0, max(0.0, rx))
                    ry = min(1.0, max(0.0, ry))
                    self._set_calibration_relative("location_toggle", rx, ry)
                    return {"type": "command", "success": True, "message": f"Saved relative location toggle point at ({rx:.3f}, {ry:.3f})"}
                self._set_calibration_point("location_toggle", pos.x, pos.y)
                return {"type": "command", "success": True, "message": f"Saved absolute location toggle point at ({pos.x}, {pos.y})"}
            if lower.strip() in {"test location toggle", "test location toggle click"}:
                # B82 (Block 21): this branch actuates the mouse
                # directly (pyautogui / _settings_relative_click)
                # without passing through _execute_action, so it
                # never saw the kill switch or the pause flag —
                # with KILL engaged (SPEC S10) it still clicked and
                # reported success. Honour the executor's entry
                # contract (stop check, then pause hold) first.
                if self._should_stop() or not self._wait_if_paused():
                    return {"type": "command", "success": False, "message": "Cancelled."}
                p = self._get_calibration_point("location_toggle")
                if not p:
                    rel = self._get_calibration_relative("location_toggle")
                    if rel and self._settings_relative_click(rel[0], rel[1]):
                        return {"type": "command", "success": True, "message": f"Clicked saved location toggle point at relative ({rel[0]:.3f}, {rel[1]:.3f})."}
                    return {"type": "command", "success": False, "message": "No location toggle point saved."}
                pyautogui.moveTo(p[0], p[1], duration=0.12)
                pyautogui.click(p[0], p[1])
                return {"type": "command", "success": True, "message": f"Clicked saved location toggle point at ({p[0]}, {p[1]})."}

            override_setting = self._detect_system_setting_override(user_input)
            if override_setting:
                res = self._execute_action("system_setting", {"name": override_setting})
                return {"type": "command", "success": res.get("success", False), "message": res.get("message") or res.get("error", "")}

            if self.live_navigation_only:
                return self._run_live_navigation_task(user_input)

            if getattr(self, "live_navigation_auto", True) and self._should_use_live_ui(user_input):
                print("⚡ Auto-routing to Live Visual UI Navigation...")
                return self._run_live_navigation_task(user_input)

            direct_plan = self._build_direct_command_plan(user_input)
            if direct_plan:
                return self._run_plan(user_input, direct_plan.get("thought", "Direct command"), direct_plan.get("plan", []))

            job_control = self._handle_job_control_command(user_input)
            if job_control:
                return job_control

            use_task_runner, task_runner_reason = self._should_use_task_runner(user_input)
            if use_task_runner:
                return self._run_task_job(user_input, start_reason=task_runner_reason)

            # Classify input
            input_type, reasoning = self._classify_input(user_input)
            print(f"🔍 Type: {input_type} ({reasoning})")

            if input_type == "question":
                # Answer question
                answer = self._answer_question(user_input, force_web=force_web)
                self._save_to_memory(user_input, answer, "question", True)
                self._last_was_question = True

                return {
                    "type": "question",
                    "success": True,
                    "answer": answer,
                    "input": user_input
                }
            
            else:
                self._last_was_question = False
                # Execute command
                plan_data = self._get_action_plan(user_input)
                thought = plan_data.get("thought", "No explanation")
                plan = plan_data.get("plan", [])
                return self._run_plan(user_input, thought, plan)
                
        except Exception as e:
            self._cleanup_temp_files()
            # Full detail stays on the local console; the returned message
            # is what the UI/support surfaces show, and raw exception text
            # can carry internal file paths and other internals.
            print(f"❌ Error: {e}")
            return {
                "type": "error",
                "success": False,
                "message": "❌ Something went wrong while handling that request.",
                "cleaned_up": True
            }

    def _schedule_task(self, when: datetime, command: str) -> Tuple[bool, str]:
        """Schedule a task to run at a future time (Windows Task Scheduler)."""
        if os.name != "nt":
            return False, "Scheduling is only available on Windows."
        try:
            task_name = f"JarvisTask-{int(time.time())}"
            run_at = when.strftime("%H:%M")
            run_date = when.strftime("%m/%d/%Y")
            config_arg = _quote_windows_arg(self.config_path)
            command_arg = _quote_windows_arg(command)
            if getattr(sys, "frozen", False):
                # PyInstaller EXE: re-invoke ourselves headless instead of
                # pointing Task Scheduler at a _MEIPASS temp path.
                run_cmd = f"{_quote_windows_arg(sys.executable)} --task-runner --config {config_arg} --command {command_arg}"
            else:
                runner_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "jarvis_task_runner.py"))
                if not os.path.exists(runner_path):
                    return False, "Task runner script not found."
                # Task Scheduler starts in System32, so pass the absolute config
                # path instead of relying on a working directory.
                run_cmd = f"{_quote_windows_arg(sys.executable)} {_quote_windows_arg(runner_path)} --config {config_arg} --command {command_arg}"
            cmd = [
                "schtasks",
                "/Create",
                "/SC", "ONCE",
                "/TN", task_name,
                "/TR", run_cmd,
                "/ST", run_at,
                "/F"
            ]
            if when.date() > datetime.now().date():
                cmd.extend(["/SD", run_date])
            subprocess.run(cmd, check=True)
            return True, f"✅ Scheduled at {when.strftime('%Y-%m-%d %H:%M')}"
        except Exception as e:
            return False, f"❌ Scheduling failed: {e}"

    def _set_windows_theme(self, dark: bool) -> Dict[str, Any]:
        """Set Windows light/dark mode via registry (background)."""
        if os.name != "nt":
            return {"success": False, "error": "Windows only setting"}
        try:
            val = 0 if dark else 1
            ps = (
                "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize' "
                f"-Name AppsUseLightTheme -Type DWord -Value {val}; "
                "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize' "
                f"-Name SystemUsesLightTheme -Type DWord -Value {val}; "
                "RUNDLL32.EXE user32.dll,UpdatePerUserSystemParameters"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
            return {"success": True, "message": "Dark mode enabled" if dark else "Light mode enabled"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _set_clipboard_history(self, enable: bool) -> Dict[str, Any]:
        if os.name != "nt":
            return {"success": False, "error": "Windows only setting"}
        try:
            val = 1 if enable else 0
            ps = (
                "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Clipboard' "
                f"-Name EnableClipboardHistory -Type DWord -Value {val}"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
            return {"success": True, "message": "Clipboard history enabled" if enable else "Clipboard history disabled"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _set_notifications(self, enable: bool) -> Dict[str, Any]:
        if os.name != "nt":
            return {"success": False, "error": "Windows only setting"}
        try:
            val = 1 if enable else 0
            ps = (
                "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\PushNotifications' "
                f"-Name ToastEnabled -Type DWord -Value {val}"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
            return {"success": True, "message": "Notifications enabled" if enable else "Notifications disabled"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _set_transparency_effects(self, enable: bool) -> Dict[str, Any]:
        if os.name != "nt":
            return {"success": False, "error": "Windows only setting"}
        try:
            val = 1 if enable else 0
            ps = (
                "Set-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize' "
                f"-Name EnableTransparency -Type DWord -Value {val}"
            )
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
            return {"success": True, "message": "Transparency effects enabled" if enable else "Transparency effects disabled"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _set_wifi_state(self, enable: bool) -> Dict[str, Any]:
        if os.name != "nt":
            return {"success": False, "error": "Windows only setting"}
        try:
            state = "enabled" if enable else "disabled"
            ps = f"netsh interface set interface name=\"Wi-Fi\" admin={state}"
            subprocess.run(["cmd", "/c", ps], check=True)
            return {"success": True, "message": "Wi-Fi enabled" if enable else "Wi-Fi disabled"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _set_radio_state_winrt(self, kind: str, enable: bool) -> Dict[str, Any]:
        """Use Windows' Radio API before falling back to UI automation."""
        if os.name != "nt":
            return {"success": False, "error": "Windows only setting"}

        desired = "On" if enable else "Off"
        script = f"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {{
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}})[0]
function Await($WinRtTask, $ResultType) {{
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}}
$radioType = [Windows.Devices.Radios.Radio, Windows.Devices.Radios, ContentType = WindowsRuntime]
$access = Await ($radioType::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus])
if ($access -ne 'Allowed') {{
    Write-Output "ACCESS=$access"
    exit 3
}}
$radios = Await ($radioType::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$radio = $radios | Where-Object {{ $_.Kind.ToString() -eq '{kind}' }} | Select-Object -First 1
if (-not $radio) {{
    Write-Output "ERROR=MissingRadio"
    exit 4
}}
$before = $radio.State.ToString()
Write-Output "STATE_BEFORE=$before"
if ($before -eq '{desired}') {{
    Write-Output "STATE_AFTER=$before"
    Write-Output "RESULT=AlreadyDesired"
    exit 0
}}
$result = Await ($radio.SetStateAsync([Windows.Devices.Radios.RadioState]::{desired})) ([Windows.Devices.Radios.RadioAccessStatus])
$radios2 = Await ($radioType::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$radio2 = $radios2 | Where-Object {{ $_.Kind.ToString() -eq '{kind}' }} | Select-Object -First 1
$after = if ($radio2) {{ $radio2.State.ToString() }} else {{ 'Unknown' }}
Write-Output "RESULT=$result"
Write-Output "STATE_AFTER=$after"
if ($result -eq 'Allowed' -and $after -eq '{desired}') {{
    exit 0
}}
exit 5
"""
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script],
                capture_output=True,
                text=True,
                timeout=25
            )
        except Exception as e:
            return {"success": False, "error": str(e)}

        details: Dict[str, str] = {}
        for line in (proc.stdout or "").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                details[key.strip()] = value.strip()

        if proc.returncode == 0:
            before = details.get("STATE_BEFORE", "")
            already = details.get("RESULT") == "AlreadyDesired" or before == desired
            message = f"{kind} already {'enabled' if enable else 'disabled'}" if already else f"{kind} {'enabled' if enable else 'disabled'}"
            return {
                "success": True,
                "message": message,
                "winrt": True,
                "state_before": before,
                "state_after": details.get("STATE_AFTER", desired),
            }

        parts = [
            details.get("ERROR", ""),
            details.get("ACCESS", ""),
            details.get("RESULT", ""),
            (proc.stderr or "").strip(),
            (proc.stdout or "").strip(),
        ]
        error = " | ".join(part for part in parts if part)
        return {"success": False, "error": error or f"{kind} radio control failed"}

    def _uia_toggle_setting(self, label: str, enable: bool, uri: str) -> Dict[str, Any]:
        try:
            if not self._ensure_uia():
                if label.lower() == "location":
                    ok = self._mouse_toggle_in_settings(uri)
                    if ok:
                        return {"success": True, "message": "Location toggled", "mouse": True}
                return {"success": False, "error": "UI Automation not available"}
            try:
                if hasattr(os, "startfile"):
                    os.startfile(uri)
                else:
                    subprocess.run(["cmd", "/c", "start", uri], check=False)
            except Exception:
                pass
            time.sleep(2.0)
            labels = [label]
            if label.lower() == "location":
                labels = ["Location services", "Location"]
            elif label.lower() == "camera access":
                labels = ["Camera access", "Let apps access your camera", "Camera"]
            elif label.lower() == "microphone access":
                labels = ["Microphone access", "Let apps access your microphone", "Microphone"]

            last_state = None
            for lab in labels:
                ok, state = self._uia_toggle_label(lab, enable)
                if ok:
                    if state is True:
                        return {"success": True, "message": f"{lab} already enabled", "uia": True}
                    if state is False:
                        return {"success": True, "message": f"{lab} already disabled", "uia": True}
                    return {"success": True, "message": f"{lab} toggled", "uia": True}
                last_state = state

            # Fallback: on some pages the top switch has no useful label exposure.
            if label.lower() == "location":
                ok, state = self._uia_toggle_first_switch(enable)
                if ok:
                    if state is True:
                        return {"success": True, "message": "Location already enabled", "uia": True}
                    if state is False:
                        return {"success": True, "message": "Location already disabled", "uia": True}
                    return {"success": True, "message": "Location toggled", "uia": True}
                # Deterministic mouse probe fallback in Settings pane (no OCR dependency).
                if self._mouse_probe_settings_toggle():
                    return {"success": True, "message": "Location toggled", "mouse_probe": True}
                # OCR fallback: only inspect Settings window (avoid false matches elsewhere).
                hit = None
                bbox = None
                try:
                    import uiautomation as auto  # type: ignore
                    root = auto.GetRootControl()
                    settings_win = None
                    for c in root.GetChildren():
                        name = (c.Name or "").strip().lower()
                        if "settings" in name:
                            settings_win = c
                            break
                    if settings_win:
                        rect = settings_win.BoundingRectangle
                        bbox = (rect.left, rect.top, rect.right, rect.bottom)
                        # Prefer phrase match first.
                        hit = self._find_text_fast_in_rect("Location services", bbox)
                        if not hit:
                            # Row-based fallback: choose a location-like row in the content region.
                            crop = ImageGrab.grab(bbox=bbox)
                            rows = self._ocr_local_tesseract(crop)
                            candidates = []
                            for r in rows:
                                txt = (r.get("text") or "").lower()
                                if "loc" in txt:
                                    gx = r.get("x", 0) + bbox[0]
                                    gy = r.get("y", 0) + bbox[1]
                                    # Ignore top chrome/nav areas; focus content rows.
                                    if gy > (bbox[1] + int((bbox[3] - bbox[1]) * 0.16)):
                                        candidates.append({"x": gx, "y": gy, "text": r.get("text", "")})
                            if candidates:
                                candidates.sort(key=lambda r: r["y"])
                                hit = candidates[0]
                except Exception:
                    pass
                if hit:
                    if bbox:
                        rect_w = bbox[2] - bbox[0]
                        x = min(self.screen_width - 10, int(bbox[0] + (rect_w * 0.84)))
                    else:
                        offset = min(320, int(self.screen_width * 0.2))
                        x = min(self.screen_width - 10, hit["x"] + offset)
                    y = hit["y"]
                    pyautogui.click(x, y)
                    time.sleep(0.7)
                    return {"success": True, "message": "Location toggled", "ocr": True}
                # Deterministic mouse probe fallback in Settings pane.
                if self._mouse_probe_settings_toggle():
                    return {"success": True, "message": "Location toggled", "mouse_probe": True}
                # Try OCR row matching for any "location"-like row and click its switch position.
                try:
                    screenshot = self._take_screenshot()
                    if self.use_cloud and self._uses_ai_vision():
                        rows = self._ocr_mistral_vision(screenshot)
                    elif self.use_cloud and self.ocr_provider == 'google' and self.google_api_key:
                        rows = self._ocr_google_vision(screenshot)
                    else:
                        rows = self._ocr_local_tesseract(screenshot)
                    loc_rows = [r for r in rows if "loc" in (r.get("text", "").lower())]
                    if loc_rows:
                        # Prefer rows in upper half of Settings page.
                        loc_rows = sorted(loc_rows, key=lambda r: r.get("y", 9999))
                        row = loc_rows[0]
                        x = min(self.screen_width - 10, row.get("x", self.screen_width // 2) + min(360, int(self.screen_width * 0.22)))
                        y = row.get("y", self.screen_height // 2)
                        pyautogui.moveTo(x, y, duration=0.15)
                        pyautogui.click(x, y)
                        time.sleep(0.7)
                        return {"success": True, "message": "Location toggled", "ocr_row": True}
                except Exception:
                    pass
                # Last resort: click likely switch area in Settings window by geometry.
                try:
                    import uiautomation as auto  # type: ignore
                    root = auto.GetRootControl()
                    settings_win = None
                    for c in root.GetChildren():
                        name = (c.Name or "").strip().lower()
                        if "settings" in name:
                            settings_win = c
                            break
                    if settings_win:
                        rect = settings_win.BoundingRectangle
                        try:
                            settings_win.SetFocus()
                        except Exception:
                            pass
                        w = rect.right - rect.left
                        h = rect.bottom - rect.top
                        # Probe a small grid where the top-page toggle usually appears.
                        xs = [
                            int(rect.left + (w * 0.80)),
                            int(rect.left + (w * 0.84)),
                            int(rect.left + (w * 0.88)),
                        ]
                        ys = [
                            int(rect.top + (h * 0.18)),
                            int(rect.top + (h * 0.23)),
                            int(rect.top + (h * 0.28)),
                            int(rect.top + (h * 0.33)),
                            int(rect.top + (h * 0.38)),
                        ]
                        for y in ys:
                            for x in xs:
                                cx = min(self.screen_width - 10, max(10, x))
                                cy = min(self.screen_height - 10, max(10, y))
                                pyautogui.moveTo(cx, cy, duration=0.08)
                                pyautogui.click(cx, cy)
                                time.sleep(0.18)
                        return {"success": True, "message": "Location toggled", "geometry": True}
                except Exception:
                    pass
                # Final mouse fallback
                if self._mouse_toggle_in_settings(uri):
                    return {"success": True, "message": "Location toggled", "mouse": True}
            return {"success": False, "error": f"Could not find {label} toggle"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _mouse_probe_settings_toggle(self) -> bool:
        """Removed blind grid clicking."""
        return False

    def _mouse_toggle_in_settings(self, uri: str) -> bool:
        """Removed blind grid clicking."""
        return False

    def _uia_toggle_label(self, label: str, enable: bool) -> Tuple[bool, Optional[bool]]:
        try:
            search_root = self._get_settings_window()
            if search_root is None:
                return False, None
            label_lower = label.lower()
            target = None

            for ctrl in self._uia_collect_controls(search_root):
                name = (getattr(ctrl, "Name", "") or "").strip().lower()
                ctype = (getattr(ctrl, "ControlTypeName", "") or "").strip()
                if label_lower in name and ctype in {"SwitchControl", "ToggleButtonControl", "CheckBoxControl"}:
                    target = ctrl
                    break
            if target:
                state = getattr(target, "ToggleState", None)
                if state is not None:
                    if enable and state == 1:
                        return True, True
                    if (not enable) and state == 0:
                        return True, False
                try:
                    target.Toggle()
                except Exception:
                    target.Click()
                return True, None

            return False, None
        except Exception:
            return False, None

    def _get_settings_window(self):
        try:
            import uiautomation as auto  # type: ignore
            root = auto.GetRootControl()
            for c in root.GetChildren():
                name = (c.Name or "").strip().lower()
                if "settings" in name:
                    return c
        except Exception:
            return None
        return None

    def _uia_collect_controls(self, root_ctrl):
        """Collect descendants with a lightweight DFS to avoid brittle FindControl patterns."""
        out = []
        try:
            stack = [root_ctrl]
            seen = 0
            while stack and seen < 5000:
                ctrl = stack.pop()
                out.append(ctrl)
                seen += 1
                try:
                    children = ctrl.GetChildren()
                except Exception:
                    children = []
                for ch in children:
                    stack.append(ch)
        except Exception:
            pass
        return out

    def _settings_relative_click(self, rx: float, ry: float) -> bool:
        """Click a relative point inside current Settings window and remember it."""
        settings_win = self._get_settings_window()
        if settings_win is None:
            return False
        try:
            rect = settings_win.BoundingRectangle
            w = max(1, rect.right - rect.left)
            h = max(1, rect.bottom - rect.top)
            x = int(rect.left + (w * rx))
            y = int(rect.top + (h * ry))
            x = min(self.screen_width - 10, max(10, x))
            y = min(self.screen_height - 10, max(10, y))
            pyautogui.moveTo(x, y, duration=0.10)
            pyautogui.click(x, y)
            return True
        except Exception:
            return False

    def _uia_toggle_first_switch(self, enable: bool) -> Tuple[bool, Optional[bool]]:
        """Toggle the first switch-like control in the Settings window."""
        try:
            search_root = self._get_settings_window()
            if search_root is None:
                return False, None

            controls = self._uia_collect_controls(search_root)
            switches = []
            for ctrl in controls:
                ctype = (getattr(ctrl, "ControlTypeName", "") or "").strip()
                if ctype in {"SwitchControl", "ToggleButtonControl", "CheckBoxControl"}:
                    switches.append(ctrl)
            if not switches:
                return False, None

            sw = switches[0]
            try:
                state = getattr(sw, "ToggleState", None)
                if state is not None:
                    if enable and state == 1:
                        return True, True
                    if (not enable) and state == 0:
                        return True, False
            except Exception:
                pass

            try:
                sw.Toggle()
            except Exception:
                sw.Click()
            # Learn relative click point from successful interaction.
            try:
                rect = search_root.BoundingRectangle
                srect = sw.BoundingRectangle
                w = max(1, rect.right - rect.left)
                h = max(1, rect.bottom - rect.top)
                cx = (srect.left + srect.right) // 2
                cy = (srect.top + srect.bottom) // 2
                rx = min(1.0, max(0.0, (cx - rect.left) / w))
                ry = min(1.0, max(0.0, (cy - rect.top) / h))
                self._set_calibration_relative("location_toggle", rx, ry)
            except Exception:
                pass
            return True, None
        except Exception:
            return False, None

    def _set_bluetooth_state(self, enable: bool) -> Dict[str, Any]:
        """Attempt to enable/disable Bluetooth with native Windows APIs first."""
        if os.name != "nt":
            return {"success": False, "error": "Windows only setting"}
        native = self._set_radio_state_winrt("Bluetooth", enable)
        if native.get("success"):
            return native

        native_error = native.get("error", "")

        try:
            action = "Enable-PnpDevice -Confirm:$false" if enable else "Disable-PnpDevice -Confirm:$false"
            cmd = f"""
$ErrorActionPreference = 'Stop'
$targets = Get-PnpDevice -Class Bluetooth | Where-Object {{
    ($_.FriendlyName -match 'adapter') -or ($_.InstanceId -match '^(USB|PCI)\\\\')
}}
if (-not $targets) {{
    throw 'No Bluetooth adapter device found'
}}
$targets | {action}
"""
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                check=True,
                capture_output=True,
                text=True
            )
            return {"success": True, "message": "Bluetooth enabled" if enable else "Bluetooth disabled", "pnp": True}
        except Exception as pnp_error:
            # UI Automation fallback
            try:
                if not self._ensure_uia():
                    return {"success": False, "error": native_error or str(pnp_error)}
                try:
                    if hasattr(os, "startfile"):
                        os.startfile("ms-settings:bluetooth")
                    else:
                        subprocess.run(["cmd", "/c", "start", "ms-settings:bluetooth"], check=False)
                except Exception:
                    pass
                time.sleep(2.5)
                ok, state = self._uia_toggle_bluetooth(enable)
                if not ok:
                    ok, state = self._uia_toggle_first_switch(enable)
                if ok:
                    if state is True:
                        return {"success": True, "message": "Bluetooth already enabled", "uia": True}
                    if state is False:
                        return {"success": True, "message": "Bluetooth already disabled", "uia": True}
                    return {"success": True, "message": "Bluetooth enabled" if enable else "Bluetooth disabled", "uia": True}
            except Exception:
                pass
            # OCR fallback as last resort
            try:
                if hasattr(os, "startfile"):
                    os.startfile("ms-settings:bluetooth")
                else:
                    subprocess.run(["cmd", "/c", "start", "ms-settings:bluetooth"], check=False)
                time.sleep(2.5)
                # Try both toggle texts
                candidates = ["Off", "On"]
                hit = None
                for t in candidates:
                    hit = self._find_text_fast(t)
                    if hit:
                        break
                if hit:
                    pyautogui.click(hit["x"], hit["y"])
                    time.sleep(0.8)
                    # Verify by re-checking text
                    desired = "On" if enable else "Off"
                    verify = self._find_text_fast(desired)
                    if verify:
                        return {"success": True, "message": "Bluetooth enabled" if enable else "Bluetooth disabled", "ocr": True}
                    return {"success": True, "message": "Bluetooth toggled", "ocr": True}

                # Fallback: click to the right of "Bluetooth" label (switch UI)
                label = self._find_text_fast("Bluetooth")
                if label:
                    offset = min(320, int(self.screen_width * 0.2))
                    x = min(self.screen_width - 10, label["x"] + offset)
                    y = label["y"]
                    pyautogui.click(x, y)
                    time.sleep(0.8)
                    return {"success": True, "message": "Bluetooth toggled", "ocr": True}
                # If full-screen OCR fails, crop to Settings window and retry
                try:
                    import uiautomation as auto  # type: ignore
                    root = auto.GetRootControl()
                    settings_win = None
                    for c in root.GetChildren():
                        name = (c.Name or "").strip()
                        if "settings" in name.lower():
                            settings_win = c
                            break
                    if settings_win:
                        rect = settings_win.BoundingRectangle
                        bbox = (rect.left, rect.top, rect.right, rect.bottom)
                        for t in candidates + ["Bluetooth"]:
                            hit = self._find_text_fast_in_rect(t, bbox)
                            if hit:
                                pyautogui.click(hit["x"], hit["y"])
                                time.sleep(0.8)
                                return {"success": True, "message": "Bluetooth toggled", "ocr": True}
                except Exception:
                    pass
            except Exception:
                pass
            errors = [native_error, str(pnp_error)]
            return {"success": False, "error": " | ".join(err for err in errors if err)}

    def _uia_toggle_bluetooth(self, enable: bool) -> Tuple[bool, Optional[bool]]:
        try:
            import uiautomation as auto  # type: ignore
            root = auto.GetRootControl()
            settings_win = None
            for c in root.GetChildren():
                name = (c.Name or "").strip()
                if "settings" in name.lower():
                    settings_win = c
                    break
            search_root = settings_win if settings_win is not None else root
            for _ in range(6):
                target = None

                def _match(ctrl, _depth):
                    nonlocal target
                    name = (ctrl.Name or "").strip()
                    ctype = (ctrl.ControlTypeName or "").strip()
                    if name and "bluetooth" in name.lower() and ctype in {"SwitchControl", "ToggleButtonControl", "CheckBoxControl"}:
                        target = ctrl
                        return True
                    return False

                search_root.FindControl(_match, searchDepth=12)
                if target:
                    try:
                        state = getattr(target, "ToggleState", None)
                        # ToggleState: 1 = On, 0 = Off
                        if state is not None:
                            if enable and state == 1:
                                return True, True
                            if (not enable) and state == 0:
                                return True, False
                    except Exception:
                        state = None

                    try:
                        target.Toggle()
                    except Exception:
                        target.Click()
                    return True, None

                # Try label + nearest toggle by bounding box
                labels = []
                toggles = []

                def _collect(ctrl, _depth):
                    ctype = (ctrl.ControlTypeName or "").strip()
                    name = (ctrl.Name or "").strip()
                    try:
                        rect = ctrl.BoundingRectangle
                    except Exception:
                        rect = None
                    if ctype == "TextControl" and name.lower() == "bluetooth":
                        labels.append((ctrl, rect))
                    if ctype in {"SwitchControl", "ToggleButtonControl", "CheckBoxControl"}:
                        toggles.append((ctrl, rect))
                    return False

                search_root.FindControl(_collect, searchDepth=12)
                if labels and toggles:
                    # pick nearest toggle to the first bluetooth label
                    label_rect = labels[0][1]
                    if label_rect:
                        lx, ly = label_rect.left, label_rect.top
                        best = None
                        best_d = 1e9
                        for t, rect in toggles:
                            if not rect:
                                continue
                            dx = abs(rect.left - lx)
                            dy = abs(rect.top - ly)
                            d = dx + dy
                            if d < best_d:
                                best_d = d
                                best = t
                        if best:
                            try:
                                state = getattr(best, "ToggleState", None)
                                if state is not None:
                                    if enable and state == 1:
                                        return True, True
                                    if (not enable) and state == 0:
                                        return True, False
                            except Exception:
                                pass
                            try:
                                best.Toggle()
                            except Exception:
                                best.Click()
                            return True, None

                # Last UIA fallback: if only one switch exists in Settings, toggle it
                switches = []
                def _collect_switch(ctrl, _depth):
                    ctype = (ctrl.ControlTypeName or "").strip()
                    if ctype in {"SwitchControl", "ToggleButtonControl", "CheckBoxControl"}:
                        switches.append(ctrl)
                    return False
                search_root.FindControl(_collect_switch, searchDepth=10)
                if len(switches) == 1:
                    sw = switches[0]
                    try:
                        state = getattr(sw, "ToggleState", None)
                        if state is not None:
                            if enable and state == 1:
                                return True, True
                            if (not enable) and state == 0:
                                return True, False
                    except Exception:
                        pass
                    try:
                        sw.Toggle()
                    except Exception:
                        sw.Click()
                    return True, None

                time.sleep(0.4)
            return False, None
        except Exception:
            return False, None


# Console interface
if __name__ == "__main__":
    print("=" * 60)
    print("JARVIS AI - CLOUD OCR EDITION")
    print("Fast OCR • Auto-cleanup • Question/Command detection")
    print("=" * 60)
    
    agent = JarvisAgent("config.json")
    
    print("\n💬 Type questions or commands:")
    print("• 'what is AI?' (question)")
    print("• 'open notepad' (command)")
    print("• 'download steam' (command)")
    print("• Type 'exit' to quit")
    print("=" * 60)
    
    while True:
        try:
            user_input = input("\n💬 You: ").strip()
            
            if user_input.lower() in ["exit", "quit"]:
                print("\n👋 Goodbye!")
                agent._cleanup_temp_files()
                break
            
            if not user_input:
                continue
            
            result = agent.process_input(user_input)
            
            print(f"\n{'='*40}")
            
            if result["type"] == "question":
                print(f"🤖 JARVIS: {result['answer']}")
            elif result["type"] == "command":
                if result.get("success"):
                    print(f"✅ {result.get('message', 'Done')}")
                    if 'thought' in result:
                        print(f"💭 {result['thought']}")
                else:
                    print(f"❌ {result.get('message', 'Failed')}")
            else:
                print(f"⚠️ {result.get('message', 'Error')}")
            
            print(f"{'='*40}")
            
        except KeyboardInterrupt:
            agent._cleanup_temp_files()
            print("\n\n🛑 Interrupted")
            break
        except Exception as e:
            print(f"\n💥 Error: {e}")
