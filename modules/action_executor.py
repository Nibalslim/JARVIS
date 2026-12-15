"""Desktop extension interface used by Muse for local reads and drafts."""
from .phase3 import Dispatcher


class ActionExecutor:
    def __init__(self, config, audit_log=None, kill_switch=None, vision_engine=None):
        self.vision = vision_engine
        self.switch = kill_switch
        self.audit = audit_log
        self.drafts = Dispatcher(config, audit_log)

    def _execute_step(self, step):
        action = step.get("action", "")
        params = step.get("details", {})
        if self.switch and (self.switch.should_stop() or self.switch.should_pause()):
            result = {"success": False, "message": "Execution stopped or paused"}
        elif action in ("read_screen", "describe_screen"):
            try:
                result = {"success": True, "message": self.vision.describe_screen()["description"]}
            except Exception as exc:
                result = {"success": False, "message": str(exc)}
        else:
            draft = self.drafts.handle_intent(action, params)
            result = {"success": draft["ok"], "phase3_result": draft.get("result"),
                      "message": draft.get("error", "Draft prepared")}
        if self.audit is not None:
            self.audit.record(action=action, result={"success": result["success"]})
        return {"step": step.get("step", 1), **result}
