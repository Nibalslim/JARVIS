"""Offline communication drafts. The caller can show the result for review."""
from datetime import datetime
from email.errors import InvalidHeaderDefect, MessageError
from email.message import EmailMessage


class Dispatcher:
    def __init__(self, config=None, audit_log=None):
        self.audit_log = audit_log

    def handle_intent(self, action, params):
        if not isinstance(params, dict):
            return {"ok": False, "error": "invalid_parameters"}
        if action == "draft_email":
            if any(not isinstance(params.get(name, ""), str) for name in ("to", "subject", "body")):
                return {"ok": False, "error": "invalid_draft"}
            try:
                draft = EmailMessage()
                draft["To"] = params.get("to", "")
                # A parser can silently replace an incomplete address with <>.
                if any(isinstance(issue, InvalidHeaderDefect) for issue in draft["To"].defects):
                    return {"ok": False, "error": "invalid_draft"}
                draft["Subject"] = params.get("subject", "")
                draft.set_content(params.get("body", ""))
                message = draft.as_string()
            except (TypeError, ValueError, LookupError, AttributeError, MessageError, RecursionError):
                return {"ok": False, "error": "invalid_draft"}
            return {"ok": True, "result": message}
        if action == "draft_event":
            try:
                start = datetime.fromisoformat(params["start"])
                end = datetime.fromisoformat(params["end"])
                title = params["title"].strip()
                if not title or end <= start:
                    raise ValueError()
            except (KeyError, TypeError, ValueError, AttributeError):
                return {"ok": False, "error": "invalid_event"}
            return {"ok": True, "result": {"title": title, "start": start.isoformat(),
                                          "end": end.isoformat()}}
        return {"ok": False, "error": "unknown_phase3_verb"}
