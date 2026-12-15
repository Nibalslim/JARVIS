"""Phase 4B — Memory Consolidator.

Turns ``jarvis_phase4.db`` (a fresh sqlite file that does NOT touch the
live ``jarvis_memory.db``) into an episodic store with semantic
retrieval and a nightly consolidation step that promotes
frequently-recurring episode clusters into reusable ``learned_patterns``.

Design notes
------------
- **Pure stdlib.** ``sqlite3`` + ``json`` + ``dataclasses``. No LLM/embedding
  retrieval; similarity is Jaccard over token-shingles of ``params`` and
  ``metadata``. Good enough for the planner's "have I done this before?"
  pre-check; cheap to upgrade later with vector search (ADR-152) once
  the schema is settled.
- **Fresh DB file.** The default path is ``jarvis_phase4.db`` so this
  module can be imported and exercised without colliding with the live
  Phase 1/2 JSON memory. Pass ``":memory:"`` for unit tests.
- **Forward-extensible schema.** ``params_json`` + ``metadata_json``
  keep the table rows narrow; we lean on JSON for richness.
- **Deterministic consolidation.** Greedy agglomerative clustering over
  Jaccard similarity. ``consolidate()`` is idempotent: running it twice
  on the same DB does not create duplicate patterns (UNIQUE on the
  centroid key).

Public surface
--------------
- ``Episode``              frozen dataclass for a recorded step
- ``Pattern``              frozen dataclass for a learned cluster
- ``ScoredEpisode``        Episode + similarity score
- ``MemoryConsolidator``   the SQLite-backed consolidator

Run the smoke: ``python smoke_phase4_memory.py`` (at repo root).
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
import threading
import unicodedata
from contextlib import contextmanager
from functools import wraps
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple


# ---------------------------------------------------------------------------
# Schema constants — single source of truth
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS episodes (
    ep_id TEXT PRIMARY KEY,
    ts REAL NOT NULL,
    intent TEXT NOT NULL,
    verb TEXT NOT NULL,
    outcome TEXT NOT NULL,
    screenshot_hash TEXT,
    params_json TEXT NOT NULL,
    metadata_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_episodes_intent ON episodes(intent);
CREATE INDEX IF NOT EXISTS idx_episodes_verb ON episodes(verb);
CREATE INDEX IF NOT EXISTS idx_episodes_ts ON episodes(ts);

CREATE TABLE IF NOT EXISTS learned_patterns (
    pattern_id TEXT PRIMARY KEY,
    intent TEXT NOT NULL,
    sample_verb TEXT NOT NULL,
    centroid_key TEXT NOT NULL UNIQUE,
    count INTEGER NOT NULL,
    member_ep_ids_json TEXT NOT NULL,
    params_template_json TEXT NOT NULL,
    promoted_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_patterns_intent ON learned_patterns(intent);
"""


# ---------------------------------------------------------------------------
# Value types
# ---------------------------------------------------------------------------

_OUTCOMES = {"ok", "fail", "skipped"}


def _check_outcome(outcome: str) -> str:
    if outcome not in _OUTCOMES:
        raise ValueError(
            f"outcome must be one of {sorted(_OUTCOMES)}, got {outcome!r}")
    return outcome


@dataclass(frozen=True)
class Episode:
    """Single recorded (intent, verb, outcome) step.

    Attributes
    ----------
    ep_id : str
        Auto-generated UUID by ``MemoryConsolidator.record_episode()``.
        Optional on construction — overwritten on persist.
    ts : float
        Wall-clock unix timestamp of record. Auto-set on persist if not
        provided.
    intent : str
        The classifier's intent label (``"memory.remember"`` etc.).
    verb : str
        The Phase-3 verb that ran (``"memory_save"`` etc.).
    params : dict
        Free-form params dict passed to the verb.
    outcome : str
        One of 'ok' / 'fail' / 'skipped'.
    screenshot_hash : Optional[str]
        Optional content hash of the screen at the moment of the action.
    metadata : dict
        Catch-all for planner context, plan_id, step_id, jurisdiction, …
    """
    ep_id: Optional[str] = None
    ts: Optional[float] = None
    intent: str = ""
    verb: str = ""
    params: Dict[str, Any] = field(default_factory=dict)
    outcome: str = "ok"
    screenshot_hash: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if self.intent:
            object.__setattr__(self, "intent", str(self.intent))
        if self.verb:
            object.__setattr__(self, "verb", str(self.verb))
        _check_outcome(self.outcome)


@dataclass(frozen=True)
class Pattern:
    """A promoted cluster of recurring episodes."""
    pattern_id: str
    intent: str
    sample_verb: str
    centroid_key: str
    count: int
    member_ep_ids: Tuple[str, ...]
    params_template: Dict[str, Any]
    promoted_at: float


@dataclass(frozen=True)
class ScoredEpisode:
    """Episode with retrieval similarity score."""
    episode: Episode
    score: float


# ---------------------------------------------------------------------------
# Token shingling + Jaccard similarity (pure stdlib, deterministic)
# ---------------------------------------------------------------------------

_TOKEN_RX = re.compile(r"\w+")
SYNC_METADATA = frozenset({"origin_node_id", "content_hash", "synced_at"})


def normalize_text(value: str) -> str:
    return unicodedata.normalize("NFC", value.casefold())


def _tokenize(text: str) -> List[str]:
    """Lowercase alphanumeric tokens. Drops punctuation."""
    return _TOKEN_RX.findall(normalize_text(text))


def _shingles(text: str, k: int = 2) -> frozenset:
    tokens = _tokenize(text)
    if len(tokens) < k:
        return frozenset(tokens)
    return frozenset(
        " ".join(tokens[i:i + k]) for i in range(len(tokens) - k + 1))


def _episode_signature(ep: Episode) -> str:
    """Stringify an episode's signal surface for shingling."""
    parts = [ep.intent, ep.verb, ep.outcome]
    for k, v in sorted(ep.params.items()):
        parts.append(str(k))
        parts.append(str(v))
    for k, v in sorted(ep.metadata.items()):
        if k in SYNC_METADATA:
            continue
        parts.append(str(k))
        parts.append(str(v))
    return " ".join(p for p in parts if p)


def _shingles_for_episode(ep: Episode, k: int = 2) -> frozenset:
    return _shingles(_episode_signature(ep), k=k)


def jaccard(a: frozenset, b: frozenset) -> float:
    """Jaccard over two frozensets — 0.0 on empty inputs."""
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


# ---------------------------------------------------------------------------
# MemoryConsolidator — the SQLite-backed consolidator
# ---------------------------------------------------------------------------

def _locked(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return call


def _transactional(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with self.batch():
            return method(self, *args, **kwargs)
    return call


class MemoryConsolidator:
    """Episodic store + pattern promoter + similarity retrieval."""

    DEFAULT_DB_PATH = "jarvis_phase4.db"

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or self.DEFAULT_DB_PATH
        # ``:memory:`` is a sqlite alias for an in-memory DB.
        if self.db_path != ":memory:":
            self.db_path = str(self.db_path)
        self.lock = threading.RLock()
        self._in_batch = False
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False, timeout=30)
        self._conn.row_factory = sqlite3.Row
        try:
            # NORMAL still syncs at critical moments but avoids an fsync
            # storm on every commit; with FULL, Windows antivirus scanning
            # the db/journal made sync commits slow enough to blow peer
            # timeouts. This is a notes store, not a ledger.
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA_SQL)
        except sqlite3.Error:
            self._conn.close()
            raise

    # ------------------------------------------------------------------
    # Episode recording + listing
    # ------------------------------------------------------------------

    def commit(self):
        if not self._in_batch:
            self._conn.commit()

    @contextmanager
    def batch(self):
        """All writes in the batch commit or roll back together."""
        with self.lock:
            if self._in_batch:
                yield
                return
            self._in_batch = True
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                yield
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise
            finally:
                self._in_batch = False

    @_transactional
    def record_episode(self, episode: Episode) -> str:
        """Persist an episode; returns the assigned ep_id."""
        if not isinstance(episode.params, dict) or not isinstance(episode.metadata, dict):
            raise ValueError("episode parameters and metadata must be dictionaries")
        ep_id = episode.ep_id or f"ep-{uuid.uuid4().hex}"
        ts = episode.ts if episode.ts is not None else _now()
        if not isinstance(ts, (int, float)) or not math.isfinite(ts):
            raise ValueError("Invalid episode timestamp")
        self._conn.execute(
            "INSERT OR REPLACE INTO episodes "
            "(ep_id, ts, intent, verb, outcome, screenshot_hash, "
            "params_json, metadata_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ep_id, ts, episode.intent, episode.verb, episode.outcome,
             episode.screenshot_hash,
             json.dumps(episode.params, sort_keys=True, allow_nan=False, default=str),
             json.dumps(episode.metadata, sort_keys=True, allow_nan=False, default=str)),
        )
        return ep_id

    @_locked
    def list_episodes(self, *, intent: Optional[str] = None) -> List[Episode]:
        if intent is None:
            rows = self._conn.execute(
                "SELECT * FROM episodes ORDER BY ts ASC").fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM episodes WHERE intent = ? ORDER BY ts ASC",
                (intent,)
            ).fetchall()
        return [_row_to_episode(r) for r in rows]

    # ------------------------------------------------------------------
    # Retrieval — similarity search for the planner's pre-check
    # ------------------------------------------------------------------

    @_locked
    def retrieve_similar(self, *,
                         intent: Optional[str] = None,
                         query_params: Optional[Dict[str, Any]] = None,
                         query_verb: Optional[str] = None,
                         top_k: int = 5,
                         min_similarity: float = 0.1) -> List[ScoredEpisode]:
        """Rank past episodes by Jaccard similarity on shingled signatures.

        ``query_params`` and ``query_verb`` contribute to the query's
        signature — leave them blank to retrieve by intent alone.
        """
        if top_k <= 0:
            return []
        candidates = self.list_episodes(intent=intent)
        if not candidates:
            return []

        # Build a synthetic "query episode" so the same shingler works.
        synthetic = Episode(
            intent=intent or "",
            verb=query_verb or "",
            params=dict(query_params or {}),
            outcome="ok",
        )
        qsig = _shingles_for_episode(synthetic)

        scored: List[ScoredEpisode] = []
        for ep in candidates:
            esig = _shingles_for_episode(ep)
            score = jaccard(qsig, esig)
            if score >= min_similarity:
                scored.append(ScoredEpisode(episode=ep, score=score))
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:top_k]

    # ------------------------------------------------------------------
    # Consolidation — promote recurring clusters to learned_patterns
    # ------------------------------------------------------------------

    @_transactional
    def consolidate(self, *,
                    min_cluster_size: int = 3,
                    similarity_threshold: float = 0.4) -> Dict[str, int]:
        """Agglomerative clustering; promote clusters with >= size members.

        Returns a stats dict with ``clusters_added`` (newly created),
        ``patterns_added`` (= clusters_added), and ``episodes_scanned``.
        Idempotent: re-running on the same DB does not duplicate
        patterns (UNIQUE on ``centroid_key``).
        """
        episodes = self.list_episodes()
        if not episodes:
            return {"clusters_added": 0, "patterns_added": 0,
                    "episodes_scanned": 0}

        sigs = [_shingles_for_episode(e) for e in episodes]
        # Greedy agglomerative: assign each episode to first existing
        # cluster whose centroid is similar enough; else start a new one.
        centroids: List[frozenset] = []
        members: List[List[int]] = []  # list of indices into episodes
        for idx, sig in enumerate(sigs):
            placed = False
            for c_idx, centroid in enumerate(centroids):
                if jaccard(sig, centroid) >= similarity_threshold:
                    members[c_idx].append(idx)
                    placed = True
                    break
            if not placed:
                centroids.append(sig)
                members.append([idx])

        patterns_added = 0
        for c_idx, member_idxs in enumerate(members):
            if len(member_idxs) < min_cluster_size:
                continue
            sample_eps = [episodes[i] for i in member_idxs]
            member_ids = [ep.ep_id for ep in sample_eps if ep.ep_id]
            centroid_key = _centroid_key_for_cluster(sample_eps)

            existing = self._conn.execute(
                "SELECT count, member_ep_ids_json FROM learned_patterns WHERE centroid_key = ?",
                (centroid_key,),
            ).fetchone()
            if existing:
                previous = set(json.loads(existing["member_ep_ids_json"]))
                combined = previous.union(member_ids)
                if combined != previous:
                    self._conn.execute(
                        "UPDATE learned_patterns SET count = ?, member_ep_ids_json = ?, "
                        "promoted_at = ? WHERE centroid_key = ?",
                        (max(existing["count"], len(combined)), json.dumps(sorted(combined)),
                         _now(), centroid_key),
                    )
                continue

            params_template = _build_params_template(sample_eps)
            self._conn.execute(
                "INSERT INTO learned_patterns "
                "(pattern_id, intent, sample_verb, centroid_key, count, "
                "member_ep_ids_json, params_template_json, promoted_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    f"pat-{uuid.uuid4().hex}",
                    sample_eps[0].intent,
                    sample_eps[0].verb,
                    centroid_key,
                    len(sample_eps),
                    json.dumps(sorted(member_ids)),
                    json.dumps(params_template, sort_keys=True, default=str),
                    _now(),
                ),
            )
            patterns_added += 1
        return {
            "clusters_added": patterns_added,
            "patterns_added": patterns_added,
            "episodes_scanned": len(episodes),
        }

    @_locked
    def list_patterns(self, *,
                      intent: Optional[str] = None) -> List[Pattern]:
        if intent is None:
            rows = self._conn.execute(
                "SELECT * FROM learned_patterns ORDER BY count DESC"
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM learned_patterns WHERE intent = ? "
                "ORDER BY count DESC",
                (intent,)
            ).fetchall()
        return [_row_to_pattern(r) for r in rows]

    # ------------------------------------------------------------------
    # House-keeping
    # ------------------------------------------------------------------

    @_locked
    def close(self):
        try:
            self._conn.close()
        except sqlite3.ProgrammingError:
            # idempotent close
            pass

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def __repr__(self) -> str:
        return f"MemoryConsolidator(db_path={self.db_path!r})"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now() -> float:
    import time
    return time.time()


def _stored_mapping(raw: str) -> dict:
    # Older sync builds could store a list where a mapping was expected.
    data = json.loads(raw or "{}")
    return data if isinstance(data, dict) else {}


def _row_to_episode(row: sqlite3.Row) -> Episode:
    return Episode(
        ep_id=row["ep_id"],
        ts=row["ts"],
        intent=row["intent"],
        verb=row["verb"],
        outcome=row["outcome"],
        screenshot_hash=row["screenshot_hash"],
        params=_stored_mapping(row["params_json"]),
        metadata=_stored_mapping(row["metadata_json"]),
    )


def _row_to_pattern(row: sqlite3.Row) -> Pattern:
    return Pattern(
        pattern_id=row["pattern_id"],
        intent=row["intent"],
        sample_verb=row["sample_verb"],
        centroid_key=row["centroid_key"],
        count=row["count"],
        member_ep_ids=tuple(json.loads(row["member_ep_ids_json"])),
        params_template=json.loads(row["params_template_json"] or "{}"),
        promoted_at=row["promoted_at"],
    )


def _build_params_template(episodes: Iterable[Episode]) -> Dict[str, Any]:
    """Majority vote on keys' types per cluster — best-effort exemplar."""
    counts: Dict[str, Dict[str, int]] = {}
    for ep in episodes:
        for k, v in ep.params.items():
            counts.setdefault(k, {})
            try:
                v_str = json.dumps(v, sort_keys=True)
            except TypeError:
                v_str = json.dumps(str(v))
            counts[k][v_str] = counts[k].get(v_str, 0) + 1
    template: Dict[str, Any] = {}
    for k, by_repr in counts.items():
        most_common_str = max(by_repr.items(), key=lambda kv: kv[1])[0]
        template[k] = json.loads(most_common_str)
    return template


def _centroid_key_for_cluster(episodes: List[Episode]) -> str:
    """Stable, hashable identifier for the cluster — order-independent."""
    sig_tokens: Set[str] = set()
    intent = ""
    for ep in episodes:
        if not intent:
            intent = ep.intent
        for sh in _shingles_for_episode(ep):
            sig_tokens.add(sh)
    sig_tokens.add(f"intent:{intent}")
    return _stable_hash(sorted(sig_tokens))


def _stable_hash(items: Iterable[str]) -> str:
    import hashlib
    h = hashlib.sha256()
    for it in items:
        h.update(it.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()[:16]


__all__ = [
    "Episode", "Pattern", "ScoredEpisode",
    "MemoryConsolidator", "jaccard",
]
