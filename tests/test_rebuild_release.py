"""Public-source regression tests. No desktop input, API keys or network needed."""
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from modules import safety_gate, settings
from modules.audit_log import FileAuditLog
from modules.kill_switch import open_kill_switch
import ui_app
import windows_release

ROOT = Path(__file__).resolve().parents[1]


class Release(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="Jarvis test ", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.config = self.root / "config.json"

    def test_first_launch_and_restart(self):
        expected = windows_release.check_templates(ROOT)
        self.assertEqual(settings.prepare_settings(self.root, ROOT), expected)
        self.config.write_bytes(b'\xef\xbb\xbf{"app_prefs":{"editor":"local"}}')
        previous = self.config.read_bytes()
        self.assertEqual(settings.prepare_settings(self.root, ROOT)["app_prefs"]["editor"], "local")
        self.assertEqual(self.config.read_bytes(), previous)

    def test_broken_settings_preserved(self):
        for raw in (b'{"broken":', b'\xff', b'[]', b'null', b'{"autonomy":null}',
                    b'{"autonomy":{"require_approval":"false"}}', b'{"ocr":{"use_cloud":1}}',
                    b'{"autonomy":{"kill_switch_enabled":0}}',
                    b'{"autonomy":{"kill_switch_file":""}}',
                    b'{"autonomy":{"require_approval":true,"require_approval":false}}'):
            with self.subTest(value=raw):
                self.config.write_bytes(raw)
                with self.assertRaises(settings.SettingsError):
                    settings.prepare_settings(self.root, ROOT)
                self.assertEqual(self.config.read_bytes(), raw)

    def test_missing_or_invalid_template(self):
        for content in (None, "{bad"):
            if content:
                (self.root / "config.example.json").write_text(content)
            with self.assertRaises(settings.SettingsError):
                settings.prepare_settings(self.root, self.root)
            self.assertFalse(self.config.exists())

    def test_failed_seed_leaves_no_partial_file(self):
        with patch("modules.settings.os.fsync", side_effect=OSError("full")):
            with self.assertRaises(settings.SettingsError):
                settings.prepare_settings(self.root, ROOT)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_exclusive_creation(self):
        self.config.write_text('{"value":1}')
        with self.assertRaises(settings.SettingsError):
            settings.save_settings(self.config, {}, create=True)
        self.assertEqual(json.loads(self.config.read_text()), {"value": 1})

    def test_failed_or_stale_save_preserves_original(self):
        settings.prepare_settings(self.root, ROOT)
        data, version = settings.read_settings(self.config)
        before = self.config.read_bytes()
        data["app_prefs"]["editor"] = "other"
        with patch("modules.settings.os.replace", side_effect=PermissionError()):
            with self.assertRaises(settings.SettingsError):
                settings.save_settings(self.config, data, version)
        self.assertEqual(self.config.read_bytes(), before)
        self.assertFalse(list(self.root.glob("*.part")))
        new_version = settings.save_settings(self.config, data, version)
        self.assertEqual(settings.read_settings(self.config), (data, new_version))
        for newer in (b'{"new":true}', b'{'):
            self.config.write_bytes(newer)
            with self.assertRaises(settings.SettingsError):
                settings.save_settings(self.config, data, new_version)
            self.assertEqual(self.config.read_bytes(), newer)

    def test_frozen_chdir_failure_stops_scheduled_run(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "argv", ["JARVIS.exe", "--task-runner"]), \
                patch("ui_app.os.chdir", side_effect=PermissionError()), \
                patch("ui_app.messagebox.showerror") as dialog, \
                patch("ui_app.JARVISUI") as gui, patch("sys.stderr"):
            with self.assertRaises(SystemExit) as exit_info:
                ui_app.main()
        self.assertNotEqual(exit_info.exception.code, 0)
        dialog.assert_not_called()
        gui.assert_not_called()

    def test_pause_path_is_relative_to_settings(self):
        cfg = {"kill_switch_file": "state/KILL", "pause_switch_file": "other/HOLD"}
        switch = open_kill_switch(cfg, base_dir=self.root)
        switch.trigger_pause()
        self.assertTrue((self.root / "other/HOLD").is_file())
        self.assertFalse(switch.should_stop())
        self.assertTrue(open_kill_switch(cfg, base_dir=self.root).should_pause())
        with self.assertRaises(ValueError):
            open_kill_switch(dict(cfg, pause_switch_file="state/KILL"), base_dir=self.root)

    def test_audit_metadata_and_backups_omit_private_text(self):
        marker = "private-synthetic-example"
        path = self.root / "audit.jsonl"
        log = FileAuditLog(str(path), max_bytes=1024, backups=4)
        for job_id in range(15):
            gate = safety_gate.gate_plan([{"action": "launch_app", "target": marker}],
                                         job_id=job_id, audit_log=log)
            self.assertNotIn(marker, gate.approval_message)
            log.record(action=marker, params={"text": marker}, target=marker, source=marker,
                       risk=marker, job_id=marker, result={"error": marker, "success": True})
            log.record_gate(action=marker, target=marker, needs_approval=True, verb_required=marker,
                            risk=marker, approved=marker, job_id=marker)
        log.close()
        self.assertTrue((self.root / "audit.jsonl.1").exists())
        for entry in self.root.iterdir():
            self.assertNotIn(marker.encode(), entry.read_bytes())

    def test_windows_package_exact_members_and_empty_secrets(self):
        for filename in ("config.example.json", ".env.example"):
            shutil.copyfile(ROOT / filename, self.root / filename)
        (self.root / "dist").mkdir()
        (self.root / "dist/JARVIS.exe").write_bytes(b"test fixture only")
        (self.root / ".env").write_text("EXAMPLE=private")
        (self.root / "dist/private.db").write_bytes(b"private")
        with ZipFile(windows_release.package(self.root)) as package:
            self.assertEqual(set(package.namelist()), {"JARVIS.exe", "config.example.json", ".env.example"})
        (self.root / ".env.example").write_text("EXAMPLE=private")
        with self.assertRaises(ValueError):
            windows_release.package(self.root)


class AgentControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Model the desktop and HTTP boundary, leaving real config/gate/log code in place.
        with patch.dict(sys.modules, {key: Mock() for key in
                                     ("requests", "cv2", "numpy", "human_mouse", "pyautogui", "pyttsx3")}):
            import jarvis
            cls.module = jarvis

    def setUp(self):
        temp = TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "config.json"
        self.path.write_text("{}")
        cls = self.module.JarvisAgent
        self.agent = cls.__new__(cls)
        self.agent.config_path = str(self.path)
        self.agent._cancel_event = threading.Event()
        self.agent._open_controls({"audit_log_enabled": False, "kill_switch_file": "KILL"})

    def test_invalid_or_missing_settings_abort_before_automation(self):
        self.path.unlink()
        with patch.object(self.module.JarvisAgent, "_init_memory") as memory:
            with self.assertRaises(settings.SettingsError):
                self.module.JarvisAgent(str(self.path))
            self.path.write_bytes(b'{"autonomy":')
            with self.assertRaises(settings.SettingsError):
                self.module.JarvisAgent(str(self.path))
            memory.assert_not_called()
        self.assertEqual(self.path.read_bytes(), b'{"autonomy":')

    def test_save_failure_keeps_runtime_settings(self):
        self.agent._settings_lock = threading.RLock()
        self.agent.config = self.agent._load_config(str(self.path))
        self.path.write_bytes(b"{")
        with self.assertRaises(settings.SettingsError):
            self.agent._set_app_pref("editor", "local")
        self.assertEqual(self.path.read_bytes(), b"{")
        self.assertEqual(self.agent.config, {})

    def test_required_controls_fail_at_startup(self):
        for missing in ("_kill_switch_module", "_gate_plan", "_classify_action", "_audit_log_module"):
            with self.subTest(missing=missing), patch.object(self.module, missing, None):
                with self.assertRaises(RuntimeError):
                    self.module.JarvisAgent(str(self.path))
        with patch.object(self.module._kill_switch_module, "open_kill_switch", return_value=None):
            with self.assertRaises(RuntimeError):
                self.module.JarvisAgent(str(self.path))

    def test_unavailable_windows_hotkey_aborts_startup(self):
        for failure in (Mock(return_value=False), Mock(side_effect=OSError())):
            with patch.object(self.agent, "shutdown") as close, \
                    patch.object(self.agent._kill_switch, "start_hotkey", failure):
                with self.assertRaisesRegex(RuntimeError, "hotkey"):
                    self.agent._register_stop_hotkey()
                close.assert_called_once()

    def test_stop_loss_at_runtime(self):
        self.agent._kill_switch = None
        self.assertTrue(self.agent.is_killed())
        self.assertTrue(self.agent.is_paused())
        self.assertTrue(self.agent._should_stop())
        self.assertTrue(self.agent._cancel_event.is_set())

    def test_approval_enabled_for_new_settings(self):
        self.assertIs(self.agent.require_approval, True)
        with patch.object(self.agent, "_execute_action") as execute:
            outcome = self.agent._run_plan("", "", [{"action": "launch_app"}])
            self.assertFalse(outcome["success"])
            self.assertTrue(outcome["requires_user"])
            self.assertIn("manually", outcome["message"])
            execute.assert_not_called()

    def test_missing_gate_blocks_execution_and_recovery(self):
        self.agent.require_approval = False
        with patch.object(self.module, "_gate_plan", None), patch.object(self.agent, "_execute_action") as run:
            plan = [{"action": "wait"}]
            self.assertFalse(self.agent._run_plan("", "", plan)["success"])
            self.assertFalse(self.agent._run_recovery_steps(plan, []))
            run.assert_not_called()

    def test_bad_verdict_or_invalid_step_blocks_execution(self):
        for needs in ("no", False, 0):
            verdict = safety_gate.GateResult(risk_levels=["high"], highest_risk="high",
                                             needs_approval_for_step=[needs])
            with patch.object(self.module, "_gate_plan", return_value=verdict):
                self.assertIn("error", self.agent.gate_plan_for_execution([{"action": "launch_app"}]))
        for step in (None, {}, {"action": " "}, {"action": "wait", "params": []}):
            self.assertIn("error", self.agent.gate_plan_for_execution([step]))

    def test_all_parameter_formats_checked(self):
        for step in ({"operation": "write_text"}, {"params": {"operation": "write_text"}},
                     {"parameters": {"operation": "write_text"}}):
            outcome = self.agent.gate_plan_for_execution([dict(step, action="file_op")])
            self.assertEqual(outcome["needs_approval_for_step"], [True])

    def test_callbacks_never_receive_free_text(self):
        marker = "private-synthetic-input"
        self.agent._audit_log = recorder = Mock()
        self.agent.record_action(action=marker, params={"key": marker}, result={"message": marker},
                                 target=marker, job_id=marker)
        self.agent.gate_plan_for_execution([{"action": marker, "target": marker}], job_id=marker)
        self.assertNotIn(marker, str(recorder.mock_calls))
        recorder.record.assert_called_once()
        recorder.record_gate.assert_called_once()

    def test_no_retries_after_manual_handoff(self):
        handoff = {"success": False, "requires_user": True, "message": "Sign in manually."}
        with patch.object(self.agent, "_execute_action_safely", return_value=handoff) as execute, \
                patch.object(self.agent, "_record_action_result"), \
                patch.object(self.agent, "_cleanup_temp_files"), \
                patch.object(self.agent, "_sleep_with_cancel", return_value=True), \
                patch.object(self.agent, "_get_recovery_plan", return_value={}) as recover:
            outcome = self.agent._run_plan("", "", [{"action": "common_login"}], save_memory=False)
        self.assertTrue(outcome["requires_user"])
        execute.assert_called_once()
        recover.assert_not_called()

    def test_blocked_recovery_does_not_retry_original_step(self):
        failure = {"success": False, "error": "not ready"}
        recovery = {"recovery": [{"action": "launch_app"}]}
        with patch.object(self.agent, "_execute_action_safely", return_value=failure) as execute, \
                patch.object(self.agent, "_record_action_result"), \
                patch.object(self.agent, "_cleanup_temp_files"), \
                patch.object(self.agent, "_remember_recovery_pattern"), \
                patch.object(self.agent, "_get_recovery_plan", return_value=recovery):
            outcome = self.agent._run_plan("", "", [{"action": "wait", "recovery_cycles": 1}],
                                           save_memory=False)
        self.assertFalse(outcome["success"])
        execute.assert_called_once()
        self.assertTrue(outcome.get("requires_user"))

    def test_manual_sign_in(self):
        outcome = self.agent._common_login("example")
        self.assertFalse(outcome["success"])
        self.assertTrue(outcome["requires_user"])
