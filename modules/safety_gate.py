"""Action safety / approval gate for JARVIS.

Classifies each step in a plan into low / medium / high risk and decides
whether the UI should pause for human approval before executing.

High-risk plans are blocked by default. The UI displays a manual handoff.
"""

from __future__ import annotations

import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Iterable, List, Mapping


# ---- verb vocabularies ----------------------------------------------------

HIGH_RISK_VERBS = {
    "run_shell", "launch_installer", "process_control", "invalid_step",
    "launch_app", "shutdown", "restart", "delete_file", "delete_folder",
    "format_drive", "rm_rf", "send_payment", "transfer_funds",
    "kill_process", "uninstall", "register_service", "reg_write",
    "powershell", "cmd", "shell", "sudo", "wget", "curl_pipe",
    "open_url_with_attachments", "clear_clipboard", "common_installer_flow",
    "install_app", "place_call", "send_email", "make_call", "schedule_task",
    "download_file", "open_file", "extract_archive", "system_setting",
}

MEDIUM_RISK_VERBS = {
    "type", "press_key", "click", "scroll", "drag",
    "open_url", "launch_url",
    "set_clipboard", "set_wifi", "set_bluetooth", "open_settings",
    "update_software", "file_op", "move_mouse", "right_click", "double_click",
}

LOW_RISK_VERBS = {
    "wait", "read", "scan", "ask", "query", "screenshot",
    "save_memory", "load_memory", "search_memory", "describe_screen",
}

# Strings that raise the risk of a step we cannot classify purely by verb.
_DANGEROUS_KEYWORDS = (
    "shutdown", "format", "delete", "uninstall", "kill", "powershell",
    "regedit", "taskkill", "remove-item", "del /f", "bcdedit", "diskpart",
    "net user", "net localgroup", "sudo", "rm -rf", "reg add",
    "reg delete", "schtasks", "sc delete", "cipher /w",
)


# These paths are considered safe to write inside. Anything outside is bumped
# up by one risk level (low -> medium, medium -> high).
def safe_directories() -> tuple[str, ...]:
    parts: list[str] = []
    if os.name == "nt":
        drive = os.environ.get("USERPROFILE") or os.path.expanduser("~")
        parts.extend([
            os.path.join(drive, "Documents"),
            os.path.join(drive, "Downloads"),
            os.path.join(drive, "Desktop"),
        ])
    else:
        home = os.path.expanduser("~")
        parts.extend([
            os.path.join(home, "Documents"),
            os.path.join(home, "Downloads"),
            os.path.join(home, "Desktop"),
        ])
    parts.append(os.path.abspath(os.getcwd()))
    return tuple(p for p in parts if p)


SAFE_DIRS = safe_directories()


# ---- public API -----------------------------------------------------------

@dataclass
class GateResult:
    risk_levels: List[str] = field(default_factory=list)
    highest_risk: str = "low"
    needs_approval_for_step: List[bool] = field(default_factory=list)
    approval_message: str = ""


def _is_under_safe_dir(path: str) -> bool:
    if not path:
        return True
    try:
        candidate = Path(path).expanduser().resolve()
        return any(candidate.is_relative_to(Path(root).resolve()) for root in SAFE_DIRS)
    except (OSError, ValueError, TypeError, RuntimeError):
        return False



def classify_action(action: str, target: str = "", details: dict | None = None) -> str:
    """Return ``"low"``, ``"medium"`` or ``"high"`` for the given step."""
    verb = (action or "").strip().lower()
    details = details or {}

    if verb == "file_op" and details.get("operation") not in ("list", "exists", "read_text"):
        return "high"
    if verb in HIGH_RISK_VERBS:
        return "high"
    if verb in MEDIUM_RISK_VERBS:
        base = "medium"
    elif verb in LOW_RISK_VERBS:
        base = "low"
    else:
        # Unknown verb - default to medium, then bump below if needed.
        base = "medium"

    haystack_parts = [verb, target or "", str(details)]
    haystack = " ".join(haystack_parts).lower()
    if any(k in haystack for k in _DANGEROUS_KEYWORDS):
        # Anything touching a sensitive keyword is treated as high.
        return "high"

    if target and not _is_under_safe_dir(target):
        if base == "low":
            return "medium"
        if base == "medium":
            return "high"
    return base


_LEVEL_ORDER = {"low": 0, "medium": 1, "high": 2}
_LEVEL_DOWN = {0: "low", 1: "medium", 2: "high"}


def _higher(a: str, b: str) -> str:
    """Return the higher risk level of a and b."""
    return _LEVEL_DOWN[max(_LEVEL_ORDER[a], _LEVEL_ORDER[b])]


def needs_approval(
    risk_level: str,
    *,
    require_approval_enabled: bool = True,
    allow_session_cache: Mapping[str, bool] | None = None,
    verb: str = "",
) -> bool:
    """Return ``True`` iff the UI should pause for human approval."""
    if risk_level != "high":
        return False
    if not require_approval_enabled:
        return False
    if allow_session_cache and verb and allow_session_cache.get(verb):
        return False
    return True


_AUDIT_VERBS = frozenset(HIGH_RISK_VERBS | MEDIUM_RISK_VERBS | LOW_RISK_VERBS)


def audit_action(action):
    """Use a bounded vocabulary so free text cannot enter logs as an action."""
    return action if type(action) is str and action in _AUDIT_VERBS else "other"


def build_approval_prompt(step: dict | None, risk_level: str) -> str:
    return "High-risk plan blocked. Complete this step manually. No approval is pending."


def gate_plan(
    plan: Iterable[dict],
    *,
    require_approval_enabled: bool = True,
    session_cache: Mapping[str, bool] | None = None,
    audit_log: object | None = None,
    job_id: int | None = None,
) -> GateResult:
    """Walk a plan and produce a per-step risk / approval classification.

    ``session_cache`` is a per-verb allow list (``{verb: True}``); whenever a
    verb is approved for the session we skip prompting for the same verb in
    later steps in the same plan / session.

    If ``audit_log`` is supplied it must expose ``record_gate(...)`` (see
    ``modules.audit_log``). Every step writes one audit entry regardless of
    whether approval is required — that is how the user keeps the receipt
    when JARVIS is running in full autonomy.
    """
    result = GateResult()
    pending_highs: list = []
    record_gate = getattr(audit_log, "record_gate", None)
    for step in plan:
        if not isinstance(step, dict) or not isinstance(step.get("action"), str):
            step = {"action": "invalid_step"}
        action = step["action"].strip() or "invalid_step"
        details = step.get("params") or step.get("details") or {}
        target = step.get("target", "")
        if isinstance(details, dict):
            target = target or details.get("path") or details.get("target") or ""
        risk = classify_action(action, target=str(target), details=details)
        result.risk_levels.append(risk)
        needs = needs_approval(
            risk,
            require_approval_enabled=require_approval_enabled,
            allow_session_cache=session_cache,
            verb=action,
        )
        result.needs_approval_for_step.append(needs)
        result.highest_risk = _higher(result.highest_risk, risk)
        if needs:
            pending_highs.append(step)
        if callable(record_gate):
            try:
                record_gate(
                    action=audit_action(action),
                    target="",
                    risk=risk,
                    needs_approval=needs,
                    approved=None,
                    job_id=job_id if type(job_id) is int else None,
                    verb_required=audit_action(action),
                )
            except Exception:
                pass

    if pending_highs:
        result.approval_message = build_approval_prompt(pending_highs[0], "high")
    return result


def update_session_cache(cache: dict, verb: str, approved: bool) -> None:
    if not isinstance(cache, dict) or not verb:
        return
    if approved:
        cache[verb] = True
    else:
        cache.pop(verb, None)


__all__ = [
    "GateResult",
    "classify_action",
    "needs_approval",
    "build_approval_prompt",
    "gate_plan",
    "update_session_cache",
    "HIGH_RISK_VERBS",
    "MEDIUM_RISK_VERBS",
    "LOW_RISK_VERBS",
    "SAFE_DIRS",
]
