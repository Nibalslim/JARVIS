from concurrent.futures import ThreadPoolExecutor
import os
import sqlite3
from pathlib import Path
from threading import Event
from unittest.mock import patch
import subprocess
import sys
import tempfile
import unittest

from modules.phase4.memory_consolidator import Episode, MemoryConsolidator
from modules.phase5.memory_sync import MemorySynchronizer, episode_to_dict, pattern_to_dict
from modules.phase5.node_mesh import MeshNode
from modules.phase5.security import seal, unseal
from cryptography.exceptions import InvalidTag


class Sync(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = os.urandom(32)
        self.folder = self.root / "exchange"
        self.a, self.left = self.peer("a", "b")
        self.b, self.right = self.peer("b", "a")

    def peer(self, name, other):
        store = MemoryConsolidator(self.root / (name + ".db"))
        self.addCleanup(store.close)
        node = MeshNode(name, self.folder, {other: self.key})
        sync = MemorySynchronizer(node, store)
        self.addCleanup(sync.close)
        self.addCleanup(node.close)
        return node, sync

    def test_two_way_exchange_and_retry(self):
        self.left.record_episode(Episode(intent="note", verb="remember", params={"text": "linen"}), broadcast=False)
        self.right.record_episode(Episode(intent="note", verb="remember", params={"text": "paper"}), broadcast=False)
        self.a.start()
        self.b.start()
        self.assertTrue(self.left.sync_with_peer("b", timeout=15).success)
        self.assertTrue(self.left.sync_with_peer("b", timeout=15).success)
        for sync in (self.left, self.right):
            self.assertEqual({ep.params["text"] for ep in sync.consolidator.list_episodes()}, {"linen", "paper"})
            self.assertEqual(len(sync.consolidator.list_episodes()), 2)

    def test_multilingual_search(self):
        for word in ("book", "المكتبة", "التاريخ", "图书馆", "Café", "🔖"):
            self.right.record_episode(Episode(intent="note", verb="remember", params={"text": word}), False)
        self.a.start()
        self.b.start()
        for query, expected in [("التاريخ", "التاريخ"), ("图书馆", "图书馆"), ("CAFE\u0301", "Café"), ("🔖", "🔖")]:
            with self.subTest(query=query):
                hits = self.left.query_peer_memory("b", query, top_k=1, timeout=15)
                self.assertEqual([x.episode.params["text"] for x in hits], [expected])

    def test_no_match_never_returns_unrelated_notes(self):
        self.left.record_episode(Episode(intent="note", params={"text": "reading"}), False)
        for query in ("unrelated", "未找到", '{"intent":"unknown"}'):
            with self.subTest(query=query):
                self.assertEqual(self.left.retrieve_mesh_memory(query, include_peers=False), [])

    def test_different_metadata_same_ranking(self):
        event = Episode(intent="note", verb="remember", params={"text": "favourite book"})
        self.left.record_episode(event)
        self.b.poll()
        results = [sync.retrieve_mesh_memory(intent="note", query_params=event.params,
                                             query_verb=event.verb, include_peers=False)
                   for sync in (self.left, self.right)]
        self.assertEqual(results[0][0].score, results[1][0].score)

    def test_standalone_filters_do_not_match_by_shared_field_name(self):
        for word in ("book", "apple", "tree"):
            self.left.record_episode(Episode(intent="note", verb="remember", params={"text": word}), False)
        search = self.left.retrieve_mesh_memory
        self.assertEqual(len(search(intent="note", include_peers=False)), 3)
        self.assertEqual(search(intent="note", query_params={"text": "orange"}, include_peers=False), [])
        self.assertEqual(search(intent="note", query_verb="classify", include_peers=False), [])
        for query in ('{"text":"apple"}', '{"params":{"text":"apple"}}'):
            hits = search(query, include_peers=False)
            self.assertEqual([h.episode.params["text"] for h in hits], ["apple"])
        self.assertEqual(search("   ", include_peers=False), [])

    def test_remote_filter_without_keyword(self):
        for word in ("red", "blue"):
            self.right.record_episode(Episode(intent="color", verb="remember", params={"text": word}), False)
        self.a.start()
        self.b.start()
        hits = self.left.retrieve_mesh_memory(intent="color", query_params={"text": "blue"})
        self.assertEqual([h.episode.params["text"] for h in hits], ["blue"])

    def test_duplicate_notes_do_not_crowd_out_other_matches(self):
        for i, word in enumerate(["book one", "book two", "book two", "book two"]):
            self.right.record_episode(Episode(intent="note", ts=i, params={"text": word}), False)
        self.a.start()
        self.b.start()
        for kwargs in ({"query_str": "book"}, {"intent": "note"}):
            with self.subTest(kwargs=kwargs):
                hits = self.left.retrieve_mesh_memory(top_k=2, **kwargs)
                self.assertEqual([h.episode.params["text"] for h in hits], ["book two", "book one"])

    def test_alias_cannot_be_reused_to_point_to_different_content(self):
        self.left.record_episode(Episode(ep_id="home", intent="note", params={"text": "milk"}), False)
        def delta(text):
            return episode_to_dict(Episode(ep_id="away", intent="note", params={"text": text}))
        self.left.on_receive_sync_delta("b", {"episodes": [delta("milk")]})
        with self.assertRaisesRegex(ValueError, "conflict"):
            self.left.on_receive_sync_delta("b", {"episodes": [delta("apple")]})
        self.assertEqual(self.left.on_receive_sync_delta("b", {"episodes": [delta("milk")]}).episodes_skipped, 1)
        self.assertEqual([e.ep_id for e in self.left.consolidator.list_episodes()], ["home"])

    def test_bad_peer_wait_keeps_local_matches(self):
        self.left.record_episode(Episode(intent="note", params={"text": "book"}), False)
        for wait in (None, float("nan"), float("inf"), -1, "later"):
            with self.subTest(wait=wait):
                hits = self.left.retrieve_mesh_memory("book", peer_timeout=wait)
                self.assertEqual([h.episode.params["text"] for h in hits], ["book"])
                self.assertFalse(self.left._pending_requests)
                self.assertFalse(list(self.folder.iterdir()))

    def test_invalid_limits_are_not_sent(self):
        for limit in (True, None, 1.5, "2"):
            with self.subTest(limit=limit):
                self.assertEqual(self.left.retrieve_mesh_memory("book", top_k=limit, include_peers=False), [])
                self.assertEqual(self.left.query_peer_memory("b", "book", top_k=limit, timeout=0.01), [])
                self.assertFalse(list(self.folder.iterdir()))

    def test_unreadable_database_cli(self):
        key = self.root / "pair.key"
        key.write_bytes(self.key)
        db = self.root / "wrong.db"
        db.write_bytes(b"This is not a memory database.")
        result = subprocess.run([sys.executable, "-m", "modules.phase5", "sync",
                                 "--device", "a", "--peer", "b", "--db", str(db),
                                 "--key", str(key), "--folder", str(self.folder)],
                                capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("database", result.stderr.lower())
        self.assertEqual(db.read_bytes(), b"This is not a memory database.")

    def test_sync_interruption_is_not_success(self):
        from modules.phase5.__main__ import main
        key = self.root / "local.key"
        key.write_bytes(self.key)
        with patch.object(MemorySynchronizer, "sync_with_peer", side_effect=KeyboardInterrupt), patch("sys.stderr"):
            code = main(["sync", "--device", "home", "--peer", "away",
                         "--db", str(self.root / "standalone.db"),
                         "--key", str(key), "--folder", str(self.folder)])
        self.assertEqual(code, 130)

    def test_cli_timeout_rejected_before_creating_files(self):
        key = self.root / "local.key"
        key.write_bytes(self.key)
        path = self.root / "standalone.db"
        folder = self.root / "new"
        result = subprocess.run([sys.executable, "-m", "modules.phase5", "sync",
                                 "--device", "home", "--peer", "away", "--db", str(path),
                                 "--key", str(key), "--folder", str(folder), "--timeout", "0"],
                                capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("timeout", result.stderr.lower())
        self.assertFalse(path.exists())
        self.assertFalse(folder.exists())

    def test_reconsolidation_keeps_new_members_and_stable_identity(self):
        db = self.left.consolidator
        for _ in range(3):
            db.record_episode(Episode(intent="note", params={"text": "practice"}))
        db.consolidate()
        before = db.list_patterns()[0]
        extra = db.record_episode(Episode(intent="note", params={"text": "practice"}))
        stats = db.consolidate()
        self.assertEqual(stats["clusters_added"], 0)
        after, = db.list_patterns()
        self.assertEqual(after.pattern_id, before.pattern_id)
        self.assertEqual(after.count, 4)
        self.assertIn(extra, after.member_ep_ids)
        self.assertEqual(db.consolidate()["patterns_added"], 0)
        self.assertEqual(db.list_patterns()[0], after)

    def test_external_write_after_receiver_starts(self):
        ep = Episode(intent="note", params={"text": "local update"})
        with MemoryConsolidator(self.root / "b.db") as writer:
            writer.record_episode(ep)
        self.left.record_episode(ep)
        self.b.poll()
        self.assertEqual(len(self.right.consolidator.list_episodes()), 1)

    def test_reject_bad_shapes_before_commit(self):
        for field, value in (("params", [1]), ("metadata", 1), ("ts", "soon"), ("ep_id", 2)):
            with self.subTest(field=field):
                data = {"intent": "note", field: value}
                with self.assertRaises(ValueError):
                    self.right.on_receive_sync_delta("a", {"episodes": [data]})
                self.assertFalse(self.right.consolidator.list_episodes())

    def test_invalid_timeout_leaves_no_request_or_envelope(self):
        for timeout in (-1, float("nan"), float("inf")):
            with self.subTest(timeout=timeout):
                self.assertFalse(self.left.sync_with_peer("b", timeout=timeout).success)
                self.assertEqual(self.left.query_peer_memory("b", "work", timeout=timeout), [])
                self.assertFalse(self.left._pending_requests)
                self.assertFalse(list(self.folder.iterdir()))

    def test_stop_pending_request(self):
        sent = Event()
        with ThreadPoolExecutor(max_workers=1) as workers, patch.object(self.a, "send", side_effect=lambda *_: sent.set() or True):
            future = workers.submit(self.left.sync_with_peer, "b", timeout=15)
            self.assertTrue(sent.wait(10))
            self.left.close()
            self.assertFalse(future.result(timeout=15).success)
        self.assertFalse(self.left._pending_requests)

    def test_closed_synchronizer_cannot_write(self):
        self.left.close()
        with self.assertRaises(RuntimeError):
            self.left.record_episode(Episode(intent="closed"))
        self.assertEqual(self.left.consolidator.list_episodes(), [])
        self.assertFalse(list(self.folder.iterdir()))

    def test_failed_send_cleanup(self):
        with patch.object(self.a, "send", side_effect=TypeError("cannot encode")):
            self.assertFalse(self.left.sync_with_peer("b").success)
            self.assertEqual(self.left.query_peer_memory("b", "hello"), [])
        self.assertFalse(self.left._pending_requests)

    def test_peer_sync_rejects_conflicting_ids_without_timeout(self):
        for sync, text in [(self.left, "local"), (self.right, "peer")]:
            sync.record_episode(Episode(ep_id="shared-id", intent="note", params={"text": text}), False)
        self.a.start()
        self.b.start()
        report = self.left.sync_with_peer("b", timeout=15)
        self.assertFalse(report.success)
        self.assertIn("conflict", report.error.lower())
        self.assertEqual(self.right.consolidator.list_episodes()[0].params["text"], "peer")

    def test_zero_results_limit(self):
        self.left.record_episode(Episode(intent="note"), False)
        self.assertEqual(self.left.retrieve_mesh_memory(intent="note", top_k=-1, include_peers=False), [])
        self.assertEqual(self.left.query_peer_memory("b", "nothing", top_k=0, timeout=0.01), [])
        self.assertFalse(list(self.folder.iterdir()))

    def test_reused_id_does_not_hide_a_later_copy_of_old_text(self):
        for value in ("before", "after"):
            self.right.record_episode(Episode(ep_id="today", intent="note", params={"text": value}), False)
        self.left.record_episode(Episode(ep_id="yesterday", intent="note", params={"text": "before"}))
        self.b.poll()
        self.assertEqual({ep.params["text"] for ep in self.right.consolidator.list_episodes()}, {"before", "after"})

    def test_missing_peer_database_recovers_from_paired_copy(self):
        self.left.record_episode(Episode(intent="note", params={"text": "restored"}))
        self.b.poll()
        self.left.close()
        db = MemoryConsolidator(self.root / "fresh.db")
        self.addCleanup(db.close)
        rebuilt = MemorySynchronizer(self.a, db)
        self.addCleanup(rebuilt.close)
        self.a.start()
        self.b.start()
        report = rebuilt.sync_with_peer("b", timeout=15)
        self.assertTrue(report.success)
        self.assertEqual([ep.params["text"] for ep in db.list_episodes()], ["restored"])

    def test_combined_filters_across_devices(self):
        for sync in (self.left, self.right):
            for intent, word in [("note", "book"), ("task", "book"), ("note", "lesson")]:
                sync.record_episode(Episode(intent=intent, verb="remember", params={"text": word}), False)
        self.a.start()
        self.b.start()
        results = self.left.retrieve_mesh_memory("book", intent="note", query_verb="remember")
        self.assertEqual([(hit.episode.intent, hit.episode.params["text"]) for hit in results], [("note", "book")])
        self.assertFalse(self.left.retrieve_mesh_memory("book quiz", min_similarity=0.99))

    def test_back_to_back_sync_does_not_echo_records(self):
        self.left.record_episode(Episode(intent="note", params={"text": "unique"}), False)
        self.a.start()
        self.b.start()
        report = self.left.sync_with_peer("b", timeout=15)
        self.assertTrue(report.success)
        self.assertEqual(report.episodes_received, 0)
        self.assertEqual(len(self.right.consolidator.list_episodes()), 1)

    def test_invalid_write_does_not_poison_next_transaction(self):
        db = self.left.consolidator
        with self.assertRaises((sqlite3.IntegrityError, ValueError)):
            db.record_episode(Episode(ts=float("nan")))
        self.assertFalse(db._conn.in_transaction)
        self.left.record_episode(Episode(intent="note", params={"text": "valid"}), False)
        self.assertEqual(len(db.list_episodes()), 1)

    def test_abort_rollback_releases_other_writer(self):
        db = self.left.consolidator
        db._conn.execute("CREATE TRIGGER fail_write BEFORE INSERT ON episodes "
                         "WHEN NEW.intent='skip' BEGIN SELECT RAISE(ABORT, 'stop'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            db.record_episode(Episode(intent="skip"))
        self.assertFalse(db._conn.in_transaction)
        with MemoryConsolidator(db.db_path) as other:
            other.record_episode(Episode(intent="save"))
        self.assertEqual(db.list_episodes()[0].intent, "save")

    def test_out_of_order_patterns_are_repaired_on_episode_arrival(self):
        db = self.left.consolidator
        for _ in range(3):
            db.record_episode(Episode(intent="note", params={"text": "schedule"}))
        db.consolidate()
        pattern = pattern_to_dict(db.list_patterns()[0])
        self.right.on_receive_sync_delta("a", {"patterns": [pattern]})
        self.right.on_receive_sync_delta("a", {"episodes": [episode_to_dict(ep) for ep in db.list_episodes()]})
        remote = self.right.consolidator
        stored, = remote.list_episodes()
        updated, = remote.list_patterns()
        self.assertEqual(updated.member_ep_ids, (stored.ep_id,))
        self.assertEqual(updated.count, 3)

    def test_conflict_detected_even_when_content_exists_elsewhere(self):
        for key, text in [("first", "A"), ("second", "B")]:
            self.right.record_episode(Episode(ep_id=key, intent="note", params={"text": text}), False)
        changed = episode_to_dict(Episode(ep_id="first", intent="note", params={"text": "B"}))
        with self.assertRaises(ValueError):
            self.right.on_receive_sync_delta("a", {"episodes": [changed]})

    def test_queries(self):
        self.right.record_episode(Episode(intent="note", verb="remember", params={"text": "astronomy"}), False)
        self.a.start()
        self.b.start()
        results = self.left.query_peer_memory("b", "astronomy", timeout=15)
        self.assertEqual(results[0].episode.params["text"], "astronomy")

    def test_pattern_exchange(self):
        for i in range(3):
            self.left.record_episode(Episode(intent="note", verb="remember", params={"text": "lecture"}, ts=i+1), False)
        self.left.consolidator.consolidate(min_cluster_size=2)
        self.assertEqual(len(self.left.consolidator.list_patterns()), 1)
        self.a.start()
        self.b.start()
        self.assertTrue(self.left.sync_with_peer("b", timeout=15).success)
        pattern = self.right.consolidator.list_patterns()[0]
        self.assertEqual(pattern.count, 3)
        self.assertEqual(set(pattern.member_ep_ids), {ep.ep_id for ep in self.right.consolidator.list_episodes()})

    def test_rejects_modified_or_misdirected_envelope(self):
        message = {"type": "MEMORY_QUERY_REQ", "query_str": "example"}
        data = seal(self.key, message, "a.b.one.jmsg")
        with self.assertRaises(InvalidTag):
            unseal(self.key, data, "b.a.one.jmsg")
        with self.assertRaises(InvalidTag):
            unseal(os.urandom(32), data, "a.b.one.jmsg")
        self.assertNotIn(b"example", data)

    def test_bad_file_does_not_block_valid_item(self):
        self.left.record_episode(Episode(intent="note", params={"text": "one"}))
        bad = self.folder / ("b.a." + "0"*32 + ".jmsg")
        bad.write_bytes(b"invalid")
        with patch("modules.phase5.node_mesh.time.monotonic", return_value=10) as clock:
            self.b.poll()
            self.assertEqual(len(self.right.consolidator.list_episodes()), 1)
            clock.return_value += 10
            self.b.poll()
            self.assertTrue(bad.with_suffix(".rejected").is_file())
            self.assertEqual(len(self.right.consolidator.list_episodes()), 1)

    def test_message_arriving_in_pieces_is_delivered_once(self):
        self.left.record_episode(Episode(intent="note", params={"text": "course notes"}))
        path, = self.folder.glob("b.a.*.jmsg")
        payload = path.read_bytes()
        with path.open("wb") as copying:
            copying.write(payload[:12])
            copying.flush()
            self.b.poll()
            self.assertTrue(path.exists())
            self.assertEqual(self.right.consolidator.list_episodes(), [])
            copying.write(payload[12:90])
            copying.flush()
            self.b.poll()
            self.assertTrue(path.exists())
            copying.write(payload[90:])
        self.b.poll()
        self.b.poll()
        self.assertEqual([e.params["text"] for e in self.right.consolidator.list_episodes()], ["course notes"])
        self.assertFalse(list(self.folder.iterdir()))

    def test_partial_batch_rolls_back(self):
        good = episode_to_dict(Episode(intent="note", params={"text": "new"}))
        bad = dict(good, content_hash="wrong")
        with self.assertRaises(ValueError):
            self.right.on_receive_sync_delta("a", {"episodes": [good, bad]})
        self.assertEqual(self.right.consolidator.list_episodes(), [])

    def test_duplicate_episode_id_preserves_original(self):
        ep_id = self.right.record_episode(Episode(intent="note", params={"text": "existing"}), False)
        altered = episode_to_dict(Episode(ep_id=ep_id, intent="note", params={"text": "changed"}))
        with self.assertRaises(ValueError):
            self.right.on_receive_sync_delta("a", {"episodes": [altered]})
        self.assertEqual(self.right.consolidator.list_episodes()[0].params["text"], "existing")

    def test_shared_store_is_thread_safe(self):
        db = self.left.consolidator
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda i: db.record_episode(Episode(intent="note", params={"i": i})), range(24)))
        self.assertEqual(len(db.list_episodes()), 24)

    def test_no_action_dispatch(self):
        self.assertFalse(self.a.send("b", {"type": "COMMAND"}))
        with self.assertRaises(ValueError):
            self.a.on_message("COMMAND", lambda *_: None)
        self.assertFalse(self.a.send("other", {"type": "MEMORY_SYNC_REQ"}))

    def test_separate_receiver_process(self):
        key = self.root / "pair.key"
        key.write_bytes(self.key)
        args = [sys.executable, "-m", "modules.phase5"]
        common = ["--key", str(key), "--folder", str(self.folder)]
        receiver = subprocess.Popen(args + ["receive", "--device", "b", "--peer", "a",
                                    "--db", str(self.root / "b.db"), *common], stdout=subprocess.PIPE, text=True)
        try:
            self.left.record_episode(Episode(intent="note", params={"text": "from another process"}), False)
            result = subprocess.run(args + ["sync", "--device", "a", "--peer", "b", "--db", str(self.root / "a.db"),
                                           "--timeout", "30", *common], capture_output=True, text=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertEqual(self.right.consolidator.list_episodes()[0].params["text"], "from another process")
        finally:
            receiver.terminate()
            receiver.communicate(timeout=15)
