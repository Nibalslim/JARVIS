"""Read, validate and persist JARVIS settings without replacing damaged files."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading


class SettingsError(ValueError):
    """A setup error safe to display without printing the user's config."""


_LOCK = threading.RLock()
_SECTIONS = ("ai_engine web_search telephony execution ocr browser live_navigation "
             "whatsapp task_runner autonomy app_prefs calibration").split()
_FLAGS = {
    "autonomy": ("require_approval", "kill_switch_enabled", "audit_log_enabled"),
    "execution": ("auto_elevate", "remember_recoveries"),
    "ocr": ("use_cloud",),
    "browser": ("use_playwright",),
    "live_navigation": ("enabled", "auto_route", "voice"),
    "whatsapp": ("auto_support_mode", "preferred_for_calls", "search_number_first"),
    "task_runner": ("enabled",),
    "telephony": ("enabled",),
}


def validate(data):
    if not isinstance(data, dict):
        raise SettingsError("config.json must contain a JSON object.")
    for key in _SECTIONS:
        if not isinstance(data.get(key, {}), dict):
            raise SettingsError(f"Expected an object for {key} in config.json.")
    for section, keys in _FLAGS.items():
        for key in keys:
            if type(data.get(section, {}).get(key, True)) is not bool:
                raise SettingsError(f"Use true or false for {section}.{key} in config.json.")
    controls = data.get("autonomy", {})
    for key in ("kill_switch_file", "pause_switch_file", "audit_log_path", "kill_switch_hotkey"):
        if key in controls:
            value = controls[key]
            if not isinstance(value, str) or not value.strip() or "\0" in value:
                raise SettingsError(f"Invalid autonomy.{key} in config.json.")
    for key in ("audit_log_max_bytes", "audit_log_backups"):
        if key in controls:
            value = controls[key]
            if type(value) is not int or value < (1 if key == "audit_log_max_bytes" else 0):
                raise SettingsError(f"Invalid autonomy.{key} in config.json.")
    return data


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SettingsError("Duplicate JSON property. Check your settings.")
        result[key] = value
    return result


def _invalid_number(_):
    raise SettingsError("Invalid number in the settings file.")


def read_settings(path):
    try:
        raw = Path(path).read_bytes()
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique,
                          parse_constant=_invalid_number)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise SettingsError(
            f"Cannot read {Path(path).name}. Check the file and permissions. "
            "Use config.example.json for a fresh setup.") from exc
    return validate(data), hashlib.sha256(raw).digest()


def save_settings(path, data, revision=None, *, create=False):
    """Stage on the same volume. A concurrent first launch cannot overwrite a config."""
    path = Path(path)
    raw = (json.dumps(validate(data), indent=2, ensure_ascii=False, allow_nan=False)
           + "\n").encode("utf-8")
    with _LOCK:
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".config-",
                                             suffix=".part", delete=False) as stream:
                temp = Path(stream.name)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            if create:
                # Hard link is exclusive, including when a dangling symlink already exists.
                if os.name == "nt":
                    os.rename(temp, path)  # Windows refuses an existing destination
                else:
                    os.link(temp, path)
            else:
                if read_settings(path)[1] != revision:
                    raise SettingsError("config.json changed outside JARVIS. Restart to reload it.")
                os.replace(temp, path)
            return hashlib.sha256(raw).digest()
        except OSError as exc:
            raise SettingsError("Cannot save config.json. Check folder permissions and free space.") from exc
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)


def prepare_settings(directory, bundle):
    path = Path(directory) / "config.json"
    if not os.path.lexists(path):
        template, _ = read_settings(Path(bundle) / "config.example.json")
        save_settings(path, template, create=True)
    return read_settings(path)[0]
