"""Direct access to the rebuilt JARVIS stop switch, local notes, and drafts."""
import argparse
import json
import sys
from pathlib import Path

from modules.settings import read_settings
from modules.kill_switch import open_kill_switch
from modules.phase4.agent_bridge import Phase4Sidecar


class LocalSession:
    def __init__(self, config_path):
        self.config_path = config_path
        self.config = read_settings(config_path)[0] if config_path.exists() else {}
        autonomy = self.config.get("autonomy")
        self.switch = open_kill_switch(autonomy, base_dir=config_path.resolve().parent)
        self.sidecar = Phase4Sidecar(self)
        # Invoking a local recipe explicitly opts in for this foreground session.
        self.sidecar.config = dict(self.sidecar.config, enabled=True)

    def is_paused(self):
        return bool(self.switch and self.switch.should_pause())

    def is_killed(self):
        return bool(self.switch and self.switch.should_stop())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, help="read settings from an existing JSON file")
    cmd = parser.add_subparsers(dest="action", required=True)
    for name in ("status", "stop", "pause", "resume", "memory_summary", "remember", "recall", "classify",
                 "draft_email", "draft_event"):
        sub = cmd.add_parser(name)
        fields = {"remember": ("text",), "recall": ("text",), "classify": ("text",),
                  "draft_email": ("to", "subject", "body"), "draft_event": ("title", "start", "end")}
        for field in fields.get(name, ()):
            sub.add_argument(field)
    opts = vars(parser.parse_args(argv))
    config_path = opts.pop("config")
    if config_path is None:
        config_path = Path(__file__).with_name("config.json")
    elif not config_path.is_file():
        parser.error(f"cannot find config file {config_path}")
    try:
        session = LocalSession(config_path)
    except (ValueError, TypeError, OSError, RuntimeError) as exc:
        parser.error(f"cannot load config {config_path}: {exc}")
    action = opts.pop("action")
    try:
        if action in ("stop", "pause", "resume", "status"):
            switch = session.switch
            if switch is None and action != "status":
                parser.error("the selected configuration disables the stop switch")
            if action == "stop":
                switch.trigger_kill()
            elif action == "pause":
                switch.trigger_pause()
            elif action == "resume":
                switch.clear_pause()
                switch.clear_kill()
            result = {"ok": True, "stop_enabled": switch is not None, "stopped": session.is_killed(),
                      "paused": session.is_paused()}
        else:
            result = session.sidecar.run_recipe(action, opts)
        # Legacy output encodings can lose non-Latin letters and emoji.
        # JSON escapes let readers reconstruct every character on those pipes.
        encoding = (getattr(sys.stdout, "encoding", None) or "").lower().replace("-", "")
        print(json.dumps(result, ensure_ascii=encoding != "utf8"))
        return 0 if result["ok"] else 1
    except OSError as exc:
        parser.error(f"cannot change the stop or pause flag: {exc}")
    finally:
        session.sidecar.close()


if __name__ == "__main__":
    sys.exit(main())
