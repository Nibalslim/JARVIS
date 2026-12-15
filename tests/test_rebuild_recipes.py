import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from modules.action_executor import ActionExecutor
from modules.phase4.agent_bridge import Phase4Sidecar


class Recipes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.agent = Mock(config={"phase4": {"enabled": True, "autonomy": {"enabled": True}}},
                          config_path=Path(tmp.name) / "config.json")
        self.agent.is_killed.return_value = self.agent.is_paused.return_value = False
        self.sc = Phase4Sidecar(self.agent)
        self.addCleanup(self.sc.close)

    def test_null_phase4_sections(self):
        from jarvis_local import LocalSession
        config = self.agent.config_path
        for value in ('{"phase4":null}', '{"phase4":{"autonomy":null}}'):
            with self.subTest(value=value):
                config.write_text(value)
                session = LocalSession(config)
                self.addCleanup(session.sidecar.close)
                self.assertEqual(session.sidecar.tick()["fired"], 0)
                result = session.sidecar.register_trigger(trigger_id="a", recipe_name="memory_summary", next_fire_at=0)
                self.assertFalse(result["ok"])

    def test_notes_persist_and_search(self):
        self.sc.run_recipe("remember", {"text": "Meet at the library"})
        self.sc.close()
        self.assertEqual(self.sc.run_recipe("recall", {"text": "LIBRARY"})["result"], ["Meet at the library"])
        self.assertEqual(self.sc.run_recipe("memory_summary", {})["result"]["episodes"], 1)

    def test_foreground_classifier(self):
        for text, expect in [("Remember my book", "command"), ("What time is it?", "question")]:
            self.assertEqual(self.sc.run_recipe("classify", {"text": text})["result"], expect)

    def test_stopped_state_blocks_writes(self):
        self.agent.is_paused.return_value = True
        self.assertFalse(self.sc.run_recipe("remember", {"text": "book"})["ok"])
        self.assertIsNone(self.sc.store)

    def test_concurrent_ticks_run_once(self):
        self.sc.register_trigger(trigger_id="t", recipe_name="remember", slots={"text": "one"}, next_fire_at=0)
        threads = [threading.Thread(target=self.sc.tick) for _ in range(6)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(self.sc.run_recipe("memory_summary", {})["result"]["episodes"], 1)

    def test_scheduler_honors_pause_and_config(self):
        self.sc.register_trigger(trigger_id="t", recipe_name="classify", slots={"text": "hello"}, next_fire_at=0)
        self.agent.is_killed.return_value = True
        self.assertEqual(self.sc.tick()["fired"], 0)
        self.agent.is_killed.return_value = False
        self.assertEqual(self.sc.tick()["fired"], 1)
        self.sc.config["autonomy"]["enabled"] = False
        self.assertFalse(self.sc.register_trigger(trigger_id="t", recipe_name="memory_summary", next_fire_at=0)["ok"])

    def test_pause_mid_tick_preserves_unstarted_triggers(self):
        for name in ("first", "second"):
            self.sc.register_trigger(trigger_id=name, recipe_name="remember", slots={"text": name}, next_fire_at=0)
        run = self.sc.run_recipe

        def pause_after_first(name, slots):
            result = run(name, slots)
            self.agent.is_paused.return_value = True
            return result

        self.sc.run_recipe = pause_after_first
        self.assertEqual(self.sc.tick()["fired"], 1)
        self.agent.is_paused.return_value = False
        self.sc.run_recipe = run
        self.assertEqual(self.sc.tick()["fired"], 1)
        self.assertEqual([e.params["text"] for e in self.sc.store.list_episodes()], ["first", "second"])

    def test_stop_while_waiting_for_store(self):
        from concurrent.futures import ThreadPoolExecutor
        ready = threading.Event()
        self.agent.is_paused.side_effect = lambda: ready.set() or False
        with ThreadPoolExecutor(max_workers=1) as executor:
            with self.sc._lock:
                pending = executor.submit(self.sc.run_recipe, "remember", {"text": "queued"})
                self.assertTrue(ready.wait(10))
                self.agent.is_killed.return_value = True
            self.assertFalse(pending.result(timeout=15)["ok"])
        self.assertIsNone(self.sc.store)

    def test_create_notes_under_new_folder(self):
        self.sc.config["memory_db"] = "notes/store.db"
        self.assertTrue(self.sc.run_recipe("remember", {"text": "library"})["ok"])
        self.assertTrue((self.agent.config_path.parent / "notes" / "store.db").exists())

    def test_stop_or_pause_while_waiting_on_another_database_writer(self):
        import sqlite3
        from concurrent.futures import ThreadPoolExecutor
        store = self.sc._memory()
        other = sqlite3.connect(store.db_path)
        self.addCleanup(other.close)
        waiting = threading.Event()
        store._conn.set_trace_callback(lambda sql: waiting.set() if sql == "BEGIN IMMEDIATE" else None)
        with ThreadPoolExecutor(max_workers=1) as executor:
            for flag in (self.agent.is_paused, self.agent.is_killed):
                waiting.clear()
                other.execute("BEGIN IMMEDIATE")
                try:
                    pending = executor.submit(self.sc.run_recipe, "remember", {"text": "waiting"})
                    self.assertTrue(waiting.wait(10))
                    flag.return_value = True
                finally:
                    other.rollback()
                result = pending.result(timeout=15)
                flag.return_value = False
                self.assertEqual(result.get("error"), "stopped_or_paused")
                self.assertEqual(store.list_episodes(), [])
        self.assertTrue(self.sc.run_recipe("remember", {"text": "new"})["ok"])

    def test_invalid_database_location(self):
        for value in (42, False, 0, [], {}, "   "):
            with self.subTest(value=value):
                self.sc.config["memory_db"] = value
                result = self.sc.run_recipe("remember", {"text": "book"})
                self.assertFalse(result["ok"])
                self.assertIsNone(self.sc.store)
                self.assertFalse((self.agent.config_path.parent / "jarvis_phase4.db").exists())

    def test_cli_explicit_missing_config_does_not_create_a_database(self):
        import subprocess
        import sys
        proc = subprocess.run([sys.executable, "jarvis_local.py", "--config", str(self.agent.config_path),
                               "remember", "book"], capture_output=True, text=True, timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("config", proc.stderr.lower())
        self.assertFalse((self.agent.config_path.parent / "jarvis_phase4.db").exists())

    def test_cli_multilingual_recall_on_legacy_output(self):
        import json
        import os
        import subprocess
        import sys
        path = self.agent.config_path
        path.write_text(json.dumps({"autonomy": {"kill_switch_file": str(path.parent / "KILL")}}))
        text = "دفتر 📚"
        self.assertTrue(self.sc.run_recipe("remember", {"text": text})["ok"])
        proc = subprocess.run([sys.executable, "jarvis_local.py", "--config", str(path), "recall", "دفتر"],
                              env=dict(os.environ, PYTHONIOENCODING="cp1252"), capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["result"], [text])

    def test_config_file_failure_returns_actionable_cli_error(self):
        import subprocess
        import sys
        for content in ("[", "null", '["invalid"]', '{"autonomy":"invalid"}', '{"autonomy":{"kill_switch_file":true}}'):
            with self.subTest(content=content):
                self.agent.config_path.write_text(content)
                proc = subprocess.run([sys.executable, "jarvis_local.py", "--config", str(self.agent.config_path), "status"],
                                      capture_output=True, text=True, timeout=30)
                self.assertNotEqual(proc.returncode, 0)
                self.assertNotIn("Traceback", proc.stderr)
                self.assertIn("config", proc.stderr.lower())

    def test_invalid_slots(self):
        for name, slots in [("recall", {}), ("unsupported", {}), ("remember", {"text": 3})]:
            self.assertFalse(self.sc.run_recipe(name, slots)["ok"])

    def test_invalid_fields_do_not_become_drafts(self):
        for field in ("to", "subject", "body"):
            for value in (None, 4, False, {}, []):
                with self.subTest(field=field, value=value):
                    result = self.sc.run_recipe("draft_email", {field: value})
                    self.assertFalse(result["ok"])

    def test_malformed_addresses_do_not_crash_drafting(self):
        for value in ("student@", "bad@@", "\t:", "a\ncc: test@example.org"):
            with self.subTest(value=value):
                response = self.sc.run_recipe("draft_email", {"to": value, "subject": "Library"})
                self.assertFalse(response["ok"])
                self.assertEqual(response["error"], "invalid_draft")

    def test_multilingual_draft_round_trip(self):
        from email import policy
        from email.parser import Parser
        payload = {"to": "قارئ <reader@example.org>", "subject": "كتب 学习", "body": "مكتبة café"}
        draft = self.sc.run_recipe("draft_email", payload)
        self.assertTrue(draft["ok"])
        parsed = Parser(policy=policy.default).parsestr(draft["result"])
        self.assertEqual(str(parsed["To"]), payload["to"])
        self.assertEqual(str(parsed["Subject"]), payload["subject"])
        self.assertEqual(parsed.get_content().rstrip("\n"), payload["body"])

    def test_drafts(self):
        draft = self.sc.run_recipe("draft_email", {"to": "reader@example.org", "subject": "Notes", "body": "hello"})
        self.assertIn("Subject: Notes", draft["result"])
        bad = self.sc.run_recipe("draft_email", {"subject": "a\nb"})
        self.assertFalse(bad["ok"])
        ex = ActionExecutor({})
        event = ex._execute_step({"action": "draft_event", "details": {"title": "Meet", "start": "2026-12-12T16:00", "end": "2026-12-12T17:00"}})
        self.assertEqual(event["phase3_result"]["title"], "Meet")
