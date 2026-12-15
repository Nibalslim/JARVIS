import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules import safety_gate
from modules.audit_log import open_audit_log
from modules.env_loader import load_env
from modules.kill_switch import open_kill_switch


class Controls(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = {"kill_switch_file": str(self.root / "state" / "KILL")}

    def test_external_stop_survives_restart(self):
        flag = open_kill_switch(self.config)
        script = "from modules.kill_switch import KillSwitch; import sys; KillSwitch({'kill_switch_file': sys.argv[1]}).trigger_kill()"
        subprocess.run([sys.executable, "-c", script, self.config["kill_switch_file"]], check=True)
        self.assertTrue(flag.should_stop())
        self.assertTrue(open_kill_switch(self.config).should_stop())
        flag.clear_kill()
        self.assertFalse(flag.should_stop())

    def test_pause_is_separate(self):
        flag = open_kill_switch(self.config)
        flag.trigger_pause()
        flag.trigger_kill()
        flag.clear_kill()
        self.assertTrue(flag.should_pause())
        flag.clear_pause()
        self.assertFalse(flag.should_pause())

    def test_cli_flags_follow_config_even_from_different_folders(self):
        script = Path(__file__).resolve().parents[1] / "jarvis_local.py"
        app = self.root / "app"
        app.mkdir()
        config = app / "settings.json"
        config.write_text(json.dumps({"autonomy": {"kill_switch_file": "state/KILL"}}))

        def cli(folder, *args, expected=0):
            result = subprocess.run([sys.executable, str(script), "--config", str(config), *args],
                                    cwd=folder, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, expected, result.stderr)
            return json.loads(result.stdout)

        for command, status in (("stop", "stopped"), ("pause", "paused")):
            with self.subTest(command=command):
                self.assertTrue(cli(self.root, command)[status])
                self.assertTrue(cli(app, "status")[status])
                self.assertFalse(cli(app, "remember", "blocked", expected=1)["ok"])
                self.assertFalse((app / "jarvis_phase4.db").exists())
                self.assertFalse(cli(app, "resume")[status])
                self.assertFalse(cli(self.root, "status")[status])
                self.assertFalse((self.root / "state").exists())

    def test_storage_failure_leaves_stop_active(self):
        flag = open_kill_switch(self.config)
        flag.kill_path.parent.write_text("file in place of directory")
        with self.assertRaises(OSError):
            flag.trigger_kill()
        self.assertTrue(flag.should_stop())

    def test_hotkey_lifecycle(self):
        flag = open_kill_switch(self.config)
        callbacks = {}
        class Keyboard:
            @staticmethod
            def add_hotkey(key, cb):
                callbacks[key] = cb
                return key
            @staticmethod
            def remove_hotkey(key):
                del callbacks[key]
        with patch("modules.kill_switch.os.name", "nt"), patch.dict(sys.modules, keyboard=Keyboard):
            self.assertTrue(flag.start_hotkey())
            self.assertTrue(flag.start_hotkey())
            callbacks["ctrl+alt+k"]()
            self.assertTrue(flag.should_stop())
            flag.close()
            self.assertFalse(callbacks)
            self.assertIsNone(flag.hotkey)

    def test_path_boundary(self):
        approved = self.root / "work"
        with patch.object(safety_gate, "SAFE_DIRS", (approved,)):
            self.assertTrue(safety_gate._is_under_safe_dir(approved / "notes"))
            self.assertFalse(safety_gate._is_under_safe_dir(self.root / "work-copy"))
            approved.mkdir()
            try:
                (approved / "outside").symlink_to(self.root, target_is_directory=True)
            except OSError:
                return
            self.assertFalse(safety_gate._is_under_safe_dir(approved / "outside" / "data"))

    def test_gate_and_log(self):
        path = self.root / "audit.jsonl"
        audit = open_audit_log({"audit_log_path": str(path)})
        self.addCleanup(audit.close)
        result = safety_gate.gate_plan([None, {"action": "run_shell"}, {"action": "read"}],
                                     require_approval_enabled=True, audit_log=audit)
        self.assertEqual(result.needs_approval_for_step, [True, True, False])
        self.assertEqual(len(path.read_text().splitlines()), 3)
        self.assertEqual(json.loads(path.read_text().splitlines()[0])["risk"], "high")

    def test_gate_only_log_obeys_retention_after_restart(self):
        path = self.root / "gate.jsonl"
        config = {"audit_log_path": str(path), "audit_log_max_bytes": 1024, "audit_log_backups": 1}
        for index in range(14):
            log = open_audit_log(config)
            try:
                log.record_gate(action="read", target=str(index), job_id=index, risk="low", needs_approval=False)
            finally:
                log.close()
        self.assertTrue((self.root / "gate.jsonl.1").exists())
        self.assertFalse((self.root / "gate.jsonl.2").exists())
        self.assertEqual(json.loads(path.read_text().splitlines()[-1])["job_id"], 13)

    def test_disable_backups(self):
        path = self.root / "current.jsonl"
        audit = open_audit_log({"audit_log_path": str(path), "audit_log_max_bytes": 1024, "audit_log_backups": 0})
        self.addCleanup(audit.close)
        for _ in range(12):
            audit.record(action="read")
        self.assertFalse((self.root / "current.jsonl.1").exists())
        self.assertLess(path.stat().st_size, 1500)

    def test_concurrent_processes_rotate_without_losing_records(self):
        path = self.root / "audit.jsonl"
        writer = """
from modules.audit_log import open_audit_log
import sys
log = open_audit_log({"audit_log_path": sys.argv[1], "audit_log_max_bytes": 1024,
                      "audit_log_backups": 64})
for i in range(24):
    log.record_gate(action='read', target="private", job_id=int(sys.argv[2])*24+i, risk='low', needs_approval=False)
log.close()
"""
        workers = [subprocess.Popen([sys.executable, "-c", writer, str(path), str(worker)])
                   for worker in range(4)]
        codes = [worker.wait(timeout=60) for worker in workers]
        self.assertEqual(codes, [0] * 4)
        logs = [path, *self.root.glob("audit.jsonl.[0-9]*")]
        rows = [json.loads(line) for log in logs for line in log.read_text().splitlines()]
        self.assertCountEqual([row["job_id"] for row in rows], range(96))
        self.assertTrue(all("target" not in row for row in rows))

    def test_failed_write_is_reported(self):
        path = self.root / "audit.jsonl"
        log = open_audit_log({"audit_log_path": str(path)})
        self.addCleanup(log.close)
        path.mkdir()
        self.assertIsNone(log.record(action="read"))
        self.assertTrue(path.is_dir())
        path.rmdir()
        self.assertEqual(log.record(action="read")["action"], "read")

    def test_partial_unicode_line_does_not_swallow_next_record(self):
        path = self.root / "audit.jsonl"
        audit = open_audit_log({"audit_log_path": str(path)})
        self.addCleanup(audit.close)
        self.assertTrue(audit.record(action="read"))
        fragment = b'{"unfinished":"' + b"x" * 9000 + "📗".encode()[:2]
        with path.open("ab") as out:
            out.write(fragment)
        self.assertTrue(audit.record(action="wait"))
        self.assertEqual([json.loads(line)["action"] for line in path.read_bytes().splitlines()], ["read", "wait"])
        self.assertEqual((self.root / "audit.jsonl.partial").read_bytes(), fragment)

    def test_preserve_complete_audit_entry_without_trailing_newline(self):
        path = self.root / "audit.jsonl"
        path.write_bytes(b'{"action":"read"}')
        audit = open_audit_log({"audit_log_path": str(path)})
        self.addCleanup(audit.close)
        self.assertTrue(audit.record(action="wait"))
        self.assertEqual([json.loads(line)["action"] for line in path.read_bytes().splitlines()], ["read", "wait"])
        self.assertFalse((self.root / "audit.jsonl.partial").exists())

    def test_dotenv_preserves_process_values(self):
        path = self.root / "config.env"
        path.write_text('A=replace\nB="two words"\nBAD KEY=x\n', encoding="utf-8-sig")
        with patch.dict(os.environ, {"A": "given"}, clear=True):
            self.assertEqual(load_env(path), 1)
            self.assertEqual((os.environ["A"], os.environ["B"]), ("given", "two words"))
