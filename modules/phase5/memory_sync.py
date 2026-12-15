"""Phase 5 Milestone 3: Episodic & Semantic Memory Synchronization (R3).

Enables distributed synchronization of long-term episodic events and learned
semantic patterns across connected nodes in the JARVIS mesh.

Features:
- MemorySynchronizer: Bridges MeshNode communication with Phase 4 MemoryConsolidator.
- Canonical Content Hashing: Deterministic SHA-256 signatures for episodes and patterns.
- Idempotent Deduplication: Prevents duplicate records across broadcast and sync passes.
- Pattern CRDT Consolidation: Merges member episodes, counts, and promotion timestamps.
- Provenance Tracking: Tracks origin_node_id, content_hash, and synced_at metadata.
- Thread-Safe Ingestion: Thread-synchronized SQLite access avoiding check_same_thread crashes.
- Federated Memory Query: Peer-to-peer retrieval delegating to remote consolidators.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import queue
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Optional

from modules.phase4.memory_consolidator import (
    Episode,
    MemoryConsolidator,
    Pattern,
    ScoredEpisode,
    _episode_signature,
    _row_to_episode,
    _row_to_pattern,
    normalize_text,
    SYNC_METADATA,
    _tokenize,
)
from modules.phase5.node_mesh import MeshNode
from modules.phase5.security import canonical_json

logger = logging.getLogger("jarvis.memory_sync")

# Auxiliary SQLite schema for sync provenance and deduplication
SYNC_PROVENANCE_SCHEMA = """
CREATE TABLE IF NOT EXISTS sync_provenance (
    content_hash TEXT PRIMARY KEY,
    item_type TEXT NOT NULL,
    item_id TEXT NOT NULL,
    origin_node_id TEXT NOT NULL,
    synced_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sync_provenance_id ON sync_provenance(item_id);
CREATE INDEX IF NOT EXISTS idx_sync_provenance_node ON sync_provenance(origin_node_id);
CREATE TABLE IF NOT EXISTS sync_episode_alias (
    source TEXT NOT NULL, original_id TEXT NOT NULL, local_id TEXT NOT NULL,
    PRIMARY KEY(source, original_id)
);
-- The CLI and desktop can also write this database independently.
CREATE TRIGGER IF NOT EXISTS reset_episode_index AFTER INSERT ON episodes
BEGIN
    DELETE FROM sync_provenance WHERE item_type='episode' AND item_id=NEW.ep_id;
    DELETE FROM sync_episode_alias WHERE local_id=NEW.ep_id;
END;
CREATE TRIGGER IF NOT EXISTS clear_episode_index AFTER DELETE ON episodes
BEGIN
    DELETE FROM sync_provenance WHERE item_type='episode' AND item_id=OLD.ep_id;
    DELETE FROM sync_episode_alias WHERE local_id=OLD.ep_id;
END;
"""


# ---------------------------------------------------------------------------
# Data Models & Transfer Objects
# ---------------------------------------------------------------------------


@dataclass
class SyncSummary:
    """Detailed summary of a peer-to-peer synchronization session."""
    peer_id: str
    episodes_sent: int = 0
    episodes_received: int = 0
    episodes_inserted: int = 0
    episodes_skipped: int = 0
    patterns_sent: int = 0
    patterns_received: int = 0
    patterns_inserted: int = 0
    patterns_skipped: int = 0
    success: bool = True
    error: Optional[str] = None


@dataclass
class SyncDeltaAck:
    """Acknowledgment returned upon ingesting incoming memory deltas."""
    success: bool = True
    episodes_inserted: int = 0
    episodes_skipped: int = 0
    patterns_inserted: int = 0
    patterns_skipped: int = 0
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Canonical Content Hashing & Serialization
# ---------------------------------------------------------------------------


def compute_episode_hash(episode: Episode) -> str:
    """Canonical SHA-256 over intent, verb, outcome, params_json, metadata_json.

    Strips ephemeral sync tracking fields (origin_node_id, synced_at, content_hash)
    from metadata so the content hash remains identical across distributed nodes.
    """
    clean_params = episode.params if episode.params is not None else {}
    clean_meta = {
        k: v for k, v in (episode.metadata or {}).items()
        if k not in SYNC_METADATA
    }
    payload = {
        "intent": str(episode.intent or ""),
        "verb": str(episode.verb or ""),
        "outcome": str(episode.outcome or "ok"),
        "params": clean_params,
        "metadata": clean_meta,
    }
    sig = canonical_json(payload)
    return hashlib.sha256(sig.encode("utf-8")).hexdigest()


def compute_pattern_hash(pattern: Pattern) -> str:
    """Canonical SHA-256 over intent, centroid_key, sample_verb."""
    payload = {
        "centroid_key": str(pattern.centroid_key or ""),
        "intent": str(pattern.intent or ""),
        "sample_verb": str(pattern.sample_verb or ""),
    }
    sig = canonical_json(payload)
    return hashlib.sha256(sig.encode("utf-8")).hexdigest()


def episode_to_dict(
    ep: Episode,
    origin_node_id: Optional[str] = None,
    content_hash: Optional[str] = None,
    synced_at: Optional[float] = None,
) -> Dict[str, Any]:
    """Serialize Episode to wire dictionary with provenance metadata."""
    c_hash = content_hash or compute_episode_hash(ep)
    meta = dict(ep.metadata or {})
    if origin_node_id and "origin_node_id" not in meta:
        meta["origin_node_id"] = origin_node_id
    if c_hash and "content_hash" not in meta:
        meta["content_hash"] = c_hash
    if synced_at and "synced_at" not in meta:
        meta["synced_at"] = synced_at

    return {
        "ep_id": ep.ep_id,
        "ts": ep.ts,
        "intent": ep.intent,
        "verb": ep.verb,
        "params": ep.params,
        "outcome": ep.outcome,
        "screenshot_hash": ep.screenshot_hash,
        "metadata": meta,
        "content_hash": c_hash,
        "origin_node_id": meta.get("origin_node_id", origin_node_id or ""),
        "synced_at": meta.get("synced_at", synced_at or time.time()),
    }


def dict_to_episode(d: Dict[str, Any]) -> Episode:
    """Validate the record before it can enter the local notes database."""
    if not isinstance(d, dict):
        raise ValueError("invalid episode")
    for key in ("params", "metadata"):
        if d.get(key) is not None and not isinstance(d[key], dict):
            raise ValueError(f"invalid {key}")
    for key in ("ep_id", "intent", "verb", "screenshot_hash", "origin_node_id"):
        if d.get(key) is not None and not isinstance(d[key], str):
            raise ValueError(f"invalid {key}")
    ts = d.get("ts")
    if ts is not None and (type(ts) not in (int, float) or not math.isfinite(ts)):
        raise ValueError("invalid timestamp")
    return Episode(
        ep_id=d.get("ep_id"),
        ts=d.get("ts"),
        intent=d.get("intent", ""),
        verb=d.get("verb", ""),
        params=d.get("params") or {},
        outcome=d.get("outcome", "ok"),
        screenshot_hash=d.get("screenshot_hash"),
        metadata=d.get("metadata") or {},
    )


def pattern_to_dict(
    pat: Pattern,
    origin_node_id: Optional[str] = None,
    content_hash: Optional[str] = None,
    synced_at: Optional[float] = None,
) -> Dict[str, Any]:
    """Serialize Pattern to wire dictionary with provenance metadata."""
    c_hash = content_hash or compute_pattern_hash(pat)
    return {
        "pattern_id": pat.pattern_id,
        "intent": pat.intent,
        "sample_verb": pat.sample_verb,
        "centroid_key": pat.centroid_key,
        "count": pat.count,
        "member_ep_ids": list(pat.member_ep_ids),
        "params_template": pat.params_template,
        "promoted_at": pat.promoted_at,
        "content_hash": c_hash,
        "origin_node_id": origin_node_id or "",
        "synced_at": synced_at or time.time(),
    }


def dict_to_pattern(d: Dict[str, Any]) -> Pattern:
    """Validate pattern identity, statistics and references as a unit."""
    for key in ("pattern_id", "intent", "sample_verb", "centroid_key"):
        if not isinstance(d[key], str):
            raise ValueError(f"invalid {key}")
    if not d["pattern_id"] or not d["centroid_key"]:
        raise ValueError("missing pattern identity")
    if not isinstance(d.get("member_ep_ids", []), (list, tuple)) or any(
        not isinstance(member, str) or not member for member in d.get("member_ep_ids", [])
    ):
        raise ValueError("invalid members")
    if not isinstance(d.get("params_template", {}), dict):
        raise ValueError("invalid pattern parameters")
    if int(d.get("count", 1)) < 1 or not math.isfinite(float(d.get("promoted_at", 0.0))):
        raise ValueError("invalid pattern statistics")
    return Pattern(
        pattern_id=d["pattern_id"],
        intent=d["intent"],
        sample_verb=d["sample_verb"],
        centroid_key=d["centroid_key"],
        count=int(d.get("count", 1)),
        member_ep_ids=tuple(d.get("member_ep_ids") or []),
        params_template=d.get("params_template") or {},
        promoted_at=float(d.get("promoted_at", 0.0)),
    )


# ---------------------------------------------------------------------------
# Search Strategy Helper
# ---------------------------------------------------------------------------


def _valid_timeout(seconds):
    return type(seconds) in (int, float) and 0 < seconds <= threading.TIMEOUT_MAX


def _unique_hits(scored, top_k):
    """Apply the result limit to distinct memories in score order."""
    seen = set()
    results = []
    for hit in sorted(scored, key=lambda item: item.score, reverse=True):
        content = compute_episode_hash(hit.episode)
        if content in seen:
            continue
        seen.add(content)
        results.append(hit)
        if len(results) == top_k:
            break
    return results


def _search_consolidator(
    consolidator: MemoryConsolidator,
    query_str: str,
    top_k: int = 5,
) -> List[ScoredEpisode]:
    """Flexible search querying MemoryConsolidator by JSON, intent, or keyword text."""
    if not isinstance(query_str, str) or type(top_k) is not int or top_k <= 0:
        return []
    query = query_str.strip()
    filters = {}
    if query.startswith("{"):
        try:
            data = json.loads(query)
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict) and data.keys() & {"text", "intent", "query_params", "params", "query_verb", "verb"}:
            filters = data
            query = data.get("text")
            if query is None:
                query = ""

    intent = filters.get("intent")
    verb = filters.get("query_verb", filters.get("verb"))
    params = filters.get("query_params", filters.get("params"))
    if not isinstance(query, str) or (intent is not None and not isinstance(intent, str)):
        return []
    if verb is not None and not isinstance(verb, str):
        return []
    if params is not None and not isinstance(params, dict):
        return []
    try:
        minimum = float(filters.get("min_similarity", 0.0))
    except (ValueError, TypeError, OverflowError):
        return []
    query = query.strip()
    if not 0 <= minimum <= 1 or not (query or intent or verb or params):
        return []
    episodes = consolidator.list_episodes(intent=intent)

    # Search the actual content. Synthetic query fields can overlap with a
    # record even when none of the requested words occur in it.
    text = normalize_text(query)
    terms = set(_tokenize(query))
    scored = []
    for ep in reversed(episodes):
        if verb and ep.verb != verb:
            continue
        if params and any(k not in ep.params or ep.params[k] != v for k, v in params.items()):
            continue
        # A filter-only query has already matched every requested field.
        if not query:
            scored.append(ScoredEpisode(ep, 1.0))
            continue
        signature = normalize_text(_episode_signature(ep))
        if text == normalize_text(ep.intent) or text == normalize_text(str(ep.params.get("text", ""))):
            score = 1.0
        elif text in signature:
            score = 0.9
        elif terms:
            score = 0.8 * len(terms.intersection(_tokenize(signature))) / len(terms)
        else:
            continue
        if score > 0 and score >= minimum:
            scored.append(ScoredEpisode(episode=ep, score=score))
    return _unique_hits(scored, top_k)


# ---------------------------------------------------------------------------
# MemorySynchronizer
# ---------------------------------------------------------------------------


class EpisodeConflict(ValueError):
    """An existing ID and a received ID refer to different records."""


class MemorySynchronizer:
    """Synchronizes episodic and semantic memory across distributed mesh nodes."""

    def __init__(
        self,
        mesh_node: MeshNode,
        consolidator: MemoryConsolidator,
    ) -> None:
        self.mesh_node = mesh_node
        self.consolidator = consolidator
        self._lock = consolidator.lock
        self._pending_requests: Dict[tuple, queue.Queue] = {}
        self._closed = False


        # Initialize sync provenance schema
        with self._lock:
            self.consolidator._conn.executescript(SYNC_PROVENANCE_SCHEMA)
            with self.consolidator.batch():
                self._backfill_provenance()

        # Register MeshNode custom message handlers
        self.mesh_node.on_message("MEMORY_SYNC_DELTA", self._handle_sync_delta)
        self.mesh_node.on_message("MEMORY_SYNC_REQ", self._handle_sync_req)
        self.mesh_node.on_message("MEMORY_SYNC_RESP", self._deliver_response)
        self.mesh_node.on_message("MEMORY_QUERY_REQ", self._handle_query_req)
        self.mesh_node.on_message("MEMORY_QUERY_RESP", self._deliver_response)

    @property
    def node_id(self) -> str:
        """Local node identifier."""
        return self.mesh_node.node_id

    # -----------------------------------------------------------------------
    # SQLite Thread Safety & Provenance Backfill
    # -----------------------------------------------------------------------

    def _backfill_provenance(self) -> None:
        """Index local writes made by the desktop app or a separate CLI."""
        conn = self.consolidator._conn
        rows = conn.execute(
            "SELECT e.* FROM episodes e WHERE NOT EXISTS "
            "(SELECT 1 FROM sync_provenance p WHERE p.item_type='episode' AND p.item_id=e.ep_id)"
        )
        for row in rows:
            ep = _row_to_episode(row)
            self._record_provenance(
                compute_episode_hash(ep), "episode", ep.ep_id,
                ep.metadata.get("origin_node_id") or self.node_id,
                ep.metadata.get("synced_at") or ep.ts or time.time(),
            )
        patterns = conn.execute(
            "SELECT lp.* FROM learned_patterns lp WHERE NOT EXISTS "
            "(SELECT 1 FROM sync_provenance p WHERE p.item_type='pattern' AND p.item_id=lp.pattern_id)"
        )
        for row in patterns:
            pattern = _row_to_pattern(row)
            self._record_provenance(
                compute_pattern_hash(pattern), "pattern", pattern.pattern_id, self.node_id, pattern.promoted_at,
            )

    def _record_provenance(
        self,
        content_hash: str,
        item_type: str,
        item_id: str,
        origin_node_id: str,
        synced_at: float,
    ) -> None:
        """Persist provenance entry inside active lock."""
        self.consolidator._conn.execute(
            "INSERT OR IGNORE INTO sync_provenance (content_hash, item_type, item_id, origin_node_id, synced_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (content_hash, item_type, item_id, origin_node_id, synced_at),
        )
        self.consolidator.commit()

    def get_episode_provenance(self, ep_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve provenance information for an episode."""
        with self._lock:
            row = self.consolidator._conn.execute(
                "SELECT * FROM sync_provenance WHERE item_id = ? AND item_type = 'episode' LIMIT 1",
                (ep_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "content_hash": row["content_hash"],
                "item_id": row["item_id"],
                "origin_node_id": row["origin_node_id"],
                "synced_at": row["synced_at"],
            }

    def get_pattern_provenance(self, pattern_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve provenance information for a pattern."""
        with self._lock:
            row = self.consolidator._conn.execute(
                "SELECT * FROM sync_provenance WHERE item_id = ? AND item_type = 'pattern' LIMIT 1",
                (pattern_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "content_hash": row["content_hash"],
                "item_id": row["item_id"],
                "origin_node_id": row["origin_node_id"],
                "synced_at": row["synced_at"],
            }

    # -----------------------------------------------------------------------
    # Local Operations with Provenance & Broadcast
    # -----------------------------------------------------------------------

    def record_episode(self, episode: Episode, broadcast: bool = True) -> str:
        """Persist an episode locally, record its provenance, and optionally broadcast."""
        with self.consolidator.batch():
            if self._closed:
                raise RuntimeError("Synchronizer closed")
            timestamp = episode.ts if episode.ts is not None else time.time()
            updated_ep = replace(episode, ep_id=episode.ep_id or f"ep-{uuid.uuid4().hex}", ts=timestamp)
            ep_id = self.consolidator.record_episode(updated_ep)
            c_hash = compute_episode_hash(updated_ep)
            self._record_provenance(c_hash, "episode", ep_id, self.node_id, time.time())

        if broadcast:
            self.broadcast_episode(updated_ep)
        return ep_id

    # -----------------------------------------------------------------------
    # Broadcast API
    # -----------------------------------------------------------------------

    def broadcast_episode(self, episode: Episode) -> int:
        """Broadcast new episode delta to all connected peers."""
        with self._lock:
            if self._closed:
                raise RuntimeError("Synchronizer closed")
            if not episode.ep_id:
                episode = replace(episode, ts=episode.ts if episode.ts is not None else time.time())
                ep_id = self.record_episode(episode, broadcast=False)
                episode = replace(episode, ep_id=ep_id)
            c_hash = compute_episode_hash(episode)

        payload = episode_to_dict(episode, origin_node_id=self.node_id, content_hash=c_hash)
        msg = {
            "type": "MEMORY_SYNC_DELTA",
            "msg_id": f"delta-ep-{uuid.uuid4().hex[:8]}",
            "origin_node_id": self.node_id,
            "episodes": [payload],
            "patterns": [],
        }
        return self.mesh_node.broadcast(msg)

    def broadcast_pattern(self, pattern: Pattern) -> int:
        """Broadcast learned pattern delta to all connected peers."""
        with self._lock:
            if self._closed:
                raise RuntimeError("Synchronizer closed")
            c_hash = compute_pattern_hash(pattern)
            self._record_provenance(c_hash, "pattern", pattern.pattern_id, self.node_id, time.time())

        payload = pattern_to_dict(pattern, origin_node_id=self.node_id, content_hash=c_hash)
        msg = {
            "type": "MEMORY_SYNC_DELTA",
            "msg_id": f"delta-pat-{uuid.uuid4().hex[:8]}",
            "origin_node_id": self.node_id,
            "episodes": [],
            "patterns": [payload],
        }
        return self.mesh_node.broadcast(msg)

    # -----------------------------------------------------------------------
    # Ingestion & Idempotent Deduplication
    # -----------------------------------------------------------------------

    def on_receive_sync_delta(self, peer_id: str, delta_data: Dict[str, Any]) -> SyncDeltaAck:
        """Ingest episodic and pattern deltas idempotently with provenance tracking."""
        incoming_eps = delta_data.get("episodes", [])
        incoming_pats = delta_data.get("patterns", [])

        if not isinstance(incoming_eps, list) or not isinstance(incoming_pats, list):
            raise ValueError("memory deltas require lists")

        episodes_inserted = 0
        episodes_skipped = 0
        patterns_inserted = 0
        patterns_skipped = 0

        with self.consolidator.batch():
            if self._closed:
                raise RuntimeError("Synchronizer closed")
            if incoming_eps or incoming_pats:
                self._backfill_provenance()
            aliases = {}
            # 1. Ingest Episodes
            for ep_dict in incoming_eps:
                try:
                    ep = dict_to_episode(ep_dict)
                    c_hash = compute_episode_hash(ep)
                    if ep_dict.get("content_hash", c_hash) != c_hash:
                        raise ValueError("episode checksum mismatch")
                    origin_node = ep_dict.get("origin_node_id") or peer_id

                    # An ID collision must be checked even if an unrelated
                    # row happens to have the same content.
                    if ep.ep_id:
                        # A previous identical note may have been folded into
                        # a different local ID. Its remote ID is still in use.
                        current = self.consolidator._conn.execute(
                            "SELECT * FROM episodes WHERE ep_id = ? OR ep_id IN "
                            "(SELECT local_id FROM sync_episode_alias WHERE source = ? AND original_id = ?)",
                            (ep.ep_id, peer_id, ep.ep_id),
                        ).fetchall()
                        if current:
                            if any(compute_episode_hash(_row_to_episode(row)) != c_hash for row in current):
                                raise EpisodeConflict("episode ID conflicts with existing content")
                            episodes_skipped += 1
                            continue

                    match = self.consolidator._conn.execute(
                        "SELECT item_id FROM sync_provenance WHERE content_hash = ?", (c_hash,),
                    ).fetchone()
                    if match:
                        if ep.ep_id:
                            cursor = self.consolidator._conn.execute(
                                "INSERT OR IGNORE INTO sync_episode_alias VALUES (?, ?, ?)",
                                (peer_id, ep.ep_id, match["item_id"]),
                            )
                            if cursor.rowcount:
                                aliases[ep.ep_id] = match["item_id"]
                        episodes_skipped += 1
                        continue

                    # Insert episode into consolidator
                    meta = dict(ep.metadata or {})
                    meta["origin_node_id"] = origin_node
                    meta["content_hash"] = c_hash
                    meta["synced_at"] = time.time()

                    ep_to_store = Episode(
                        ep_id=ep.ep_id,
                        ts=ep.ts,
                        intent=ep.intent,
                        verb=ep.verb,
                        params=ep.params,
                        outcome=ep.outcome,
                        screenshot_hash=ep.screenshot_hash,
                        metadata=meta,
                    )
                    stored_id = self.consolidator.record_episode(ep_to_store)
                    self._record_provenance(c_hash, "episode", stored_id, origin_node, time.time())
                    episodes_inserted += 1
                except EpisodeConflict:
                    raise
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError, sqlite3.IntegrityError, sqlite3.ProgrammingError) as e:
                    raise ValueError("invalid episode delta") from e

            # A pattern message can arrive before its episodes. Resolve its
            # references when a duplicate is first mapped to a local ID.
            if aliases:
                for pattern in self.consolidator.list_patterns():
                    members = {aliases.get(item, item) for item in pattern.member_ep_ids}
                    if members != set(pattern.member_ep_ids):
                        self.consolidator._conn.execute(
                            "UPDATE learned_patterns SET member_ep_ids_json=? WHERE pattern_id=?",
                            (json.dumps(sorted(members)), pattern.pattern_id),
                        )

            # 2. Ingest Patterns
            for pat_dict in incoming_pats:
                try:
                    pat = dict_to_pattern(pat_dict)
                    c_hash = compute_pattern_hash(pat)
                    if pat_dict.get("content_hash", c_hash) != c_hash:
                        raise ValueError("pattern checksum mismatch")
                    origin_node = pat_dict.get("origin_node_id") or peer_id

                    member_ids = set()
                    for member_id in pat.member_ep_ids:
                        alias = self.consolidator._conn.execute(
                            "SELECT local_id FROM sync_episode_alias WHERE source=? AND original_id=?",
                            (peer_id, member_id),
                        ).fetchone()
                        member_ids.add(alias["local_id"] if alias else member_id)

                    # Pattern CRDT consolidation check by centroid_key
                    existing_row = self.consolidator._conn.execute(
                        "SELECT * FROM learned_patterns WHERE centroid_key = ? LIMIT 1",
                        (pat.centroid_key,),
                    ).fetchone()

                    if existing_row:
                        existing_members = set(json.loads(existing_row["member_ep_ids_json"] or "[]"))
                        incoming_members = member_ids
                        merged_members = sorted(existing_members | incoming_members)
                        merged_count = max(int(existing_row["count"]), pat.count, len(merged_members))
                        latest_promoted_at = max(float(existing_row["promoted_at"]), pat.promoted_at)

                        # If no change in members or count, skip
                        if merged_members == sorted(existing_members) and merged_count == int(existing_row["count"]) and latest_promoted_at == existing_row["promoted_at"]:
                            patterns_skipped += 1
                            continue

                        # Update existing pattern with merged state
                        self.consolidator._conn.execute(
                            "UPDATE learned_patterns SET count = ?, member_ep_ids_json = ?, promoted_at = ? "
                            "WHERE centroid_key = ?",
                            (
                                merged_count,
                                json.dumps(merged_members),
                                latest_promoted_at,
                                pat.centroid_key,
                            ),
                        )
                        self.consolidator.commit()
                        self._record_provenance(c_hash, "pattern", existing_row["pattern_id"], origin_node, time.time())
                        patterns_inserted += 1
                    else:
                        # Insert brand new pattern
                        self.consolidator._conn.execute(
                            "INSERT INTO learned_patterns "
                            "(pattern_id, intent, sample_verb, centroid_key, count, "
                            "member_ep_ids_json, params_template_json, promoted_at) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (
                                pat.pattern_id,
                                pat.intent,
                                pat.sample_verb,
                                pat.centroid_key,
                                pat.count,
                                json.dumps(sorted(member_ids)),
                                json.dumps(pat.params_template, sort_keys=True, default=str),
                                pat.promoted_at,
                            ),
                        )
                        self.consolidator.commit()
                        self._record_provenance(c_hash, "pattern", pat.pattern_id, origin_node, time.time())
                        patterns_inserted += 1
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError, sqlite3.IntegrityError, sqlite3.ProgrammingError) as e:
                    raise ValueError("invalid pattern delta") from e

        return SyncDeltaAck(
            success=True,
            episodes_inserted=episodes_inserted,
            episodes_skipped=episodes_skipped,
            patterns_inserted=patterns_inserted,
            patterns_skipped=patterns_skipped,
        )

    # -----------------------------------------------------------------------
    # Bidirectional Pull/Push Sync API
    # -----------------------------------------------------------------------

    def _outgoing(self, since_ts, excluded=()):
        with self._lock:
            if self._closed:
                raise RuntimeError("Synchronizer closed")
            episodes = [
                episode_to_dict(ep, origin_node_id=self.node_id)
                for ep in self.consolidator.list_episodes()
                if ep.ts >= since_ts and ep.ep_id not in excluded
            ]
            # Membership of a pattern can grow on either device. Returning
            # merged membership lets the original device see remote additions.
            patterns = [
                pattern_to_dict(pattern, origin_node_id=self.node_id)
                for pattern in self.consolidator.list_patterns()
                if pattern.promoted_at >= since_ts
            ]
        return episodes, patterns

    def _exchange(self, peer_id, message, response_type, timeout):
        """Register once and retire the request on every exit path.

        The wait is split into two attempts with fresh request IDs. Both
        sync and query requests are idempotent on the peer, so retrying
        is safe, and it recovers from a single lost/locked message file
        (routine on Windows with antivirus or a cloud-synced folder)
        instead of failing the whole exchange.
        """
        if not _valid_timeout(timeout):
            raise ValueError("Invalid response timeout")
        deadline = time.monotonic() + timeout
        attempt = 0
        while True:
            attempt += 1
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Timeout waiting for peer response")
            wait = remaining if attempt >= 2 else remaining / 2
            outgoing = dict(message)
            if attempt > 1:
                outgoing["request_id"] = f"{message['request_id']}-retry{attempt}"
            key = (peer_id, response_type, outgoing["request_id"])
            replies = queue.Queue(maxsize=1)
            with self._lock:
                if self._closed:
                    raise RuntimeError("Synchronizer closed")
                self._pending_requests[key] = replies
            try:
                if not self.mesh_node.send(peer_id, outgoing):
                    raise ConnectionError("Could not send request to paired device")
                try:
                    response = replies.get(timeout=wait)
                except queue.Empty:
                    if attempt >= 2:
                        raise TimeoutError("Timeout waiting for peer response")
                    continue
                if response.get("type") == "SHUTDOWN":
                    raise RuntimeError("Synchronizer closed")
                if response.get("error"):
                    raise ValueError(str(response["error"]))
                return response
            finally:
                with self._lock:
                    self._pending_requests.pop(key, None)

    def sync_with_peer(
        self,
        peer_id: str,
        since_ts: float = 0.0,
        timeout: float = 10.0,
    ) -> SyncSummary:
        """Pull and push records. Report failures without losing the local batch."""
        report = SyncSummary(peer_id=peer_id)
        try:
            if not math.isfinite(since_ts):
                raise ValueError("Invalid synchronization timestamp")
            episodes, patterns = self._outgoing(since_ts)
            request = {
                "type": "MEMORY_SYNC_REQ",
                "request_id": f"sync-req-{uuid.uuid4().hex}",
                "origin_node_id": self.node_id,
                "since_ts": since_ts,
                "episodes": episodes,
                "patterns": patterns,
            }
            try:
                response = self._exchange(peer_id, request, "MEMORY_SYNC_RESP", timeout)
            except TimeoutError:
                report.episodes_sent = len(episodes)
                report.patterns_sent = len(patterns)
                raise
            report.episodes_sent = len(episodes)
            report.patterns_sent = len(patterns)
            ack = self.on_receive_sync_delta(peer_id, response)
            report.episodes_received = len(response.get("episodes", []))
            report.patterns_received = len(response.get("patterns", []))
            report.episodes_inserted = ack.episodes_inserted
            report.episodes_skipped = ack.episodes_skipped
            report.patterns_inserted = ack.patterns_inserted
            report.patterns_skipped = ack.patterns_skipped
        except (OSError, RuntimeError, ValueError, TypeError, OverflowError, sqlite3.Error) as exc:
            report.success = False
            report.error = str(exc)
        return report

    def query_peer_memory(
        self,
        peer_id: str,
        query_str: str,
        top_k: int = 5,
        timeout: float = 5.0,
    ) -> List[ScoredEpisode]:
        """Query one peer using a bounded wait and a correlated response."""
        if type(top_k) is not int or top_k <= 0 or not isinstance(query_str, str) or not query_str.strip():
            return []
        request = {
            "type": "MEMORY_QUERY_REQ",
            "request_id": f"query-req-{uuid.uuid4().hex}",
            "origin_node_id": self.node_id,
            "query_str": query_str,
            "top_k": top_k,
        }
        try:
            resp_msg = self._exchange(peer_id, request, "MEMORY_QUERY_RESP", timeout)
        except (OSError, RuntimeError, TypeError, ValueError) as exc:
            logger.debug("Query failed for %s: %s", peer_id, exc)
            return []

        results_data = resp_msg.get("results") or []
        scored_episodes: List[ScoredEpisode] = []

        for item in results_data:
            try:
                ep = dict_to_episode(item.get("episode") or {})
                score = float(item.get("score", 0.0))
                scored_episodes.append(ScoredEpisode(episode=ep, score=score))
            except Exception as e:
                logger.warning("Error deserializing scored episode from peer %s: %s", peer_id, e)

        return scored_episodes

    def retrieve_mesh_memory(
        self,
        query_str: Optional[str] = None,
        intent: Optional[str] = None,
        query_params: Optional[Dict[str, Any]] = None,
        query_verb: Optional[str] = None,
        top_k: int = 5,
        min_similarity: float = 0.1,
        include_peers: bool = True,
        peer_timeout: float = 5.0,
    ) -> List[ScoredEpisode]:
        """Federated memory retrieval merging local and connected peer search results."""
        if type(top_k) is not int or top_k <= 0:
            return []
        if query_str is not None and not isinstance(query_str, str):
            return []
        # Use one query for the local store and every peer. Preserve explicit
        # structured requests from callers that supply their own JSON.
        effective_query = query_str
        if intent or query_params or query_verb or not query_str or not query_str.lstrip().startswith("{"):
            effective_query = json.dumps({
                "intent": intent,
                "params": query_params,
                "verb": query_verb,
                "text": query_str,
                "min_similarity": min_similarity,
            })
        local_results = _search_consolidator(self.consolidator, effective_query, top_k=top_k)
        if not include_peers or not _valid_timeout(peer_timeout):
            return local_results

        peers = self.mesh_node.get_peers()
        peer_results: List[ScoredEpisode] = []

        if peers:
            threads = []

            def _query_worker(pid: str) -> None:
                try:
                    res = self.query_peer_memory(pid, effective_query, top_k=top_k, timeout=peer_timeout)
                    with self._lock:
                        peer_results.extend(res)
                except Exception as e:
                    logger.debug("Error querying peer %s: %s", pid, e)

            for p in peers:
                t = threading.Thread(target=_query_worker, args=(p.peer_id,), daemon=True)
                threads.append(t)
                t.start()

            for t in threads:
                t.join(timeout=min(peer_timeout + 0.5, threading.TIMEOUT_MAX))

        return _unique_hits(local_results + peer_results, top_k)

    # -----------------------------------------------------------------------
    # Message Dispatch Handlers
    # -----------------------------------------------------------------------

    def _handle_sync_delta(self, sender_id: str, msg: Dict[str, Any]) -> None:
        """Route incoming MEMORY_SYNC_DELTA message."""
        self.on_receive_sync_delta(sender_id, msg)

    def _handle_sync_req(self, sender_id: str, msg: Dict[str, Any]) -> None:
        """Handle incoming MEMORY_SYNC_REQ by ingesting deltas and responding with local records."""
        response = {
            "type": "MEMORY_SYNC_RESP",
            "request_id": msg.get("request_id"),
            "origin_node_id": self.node_id,
        }
        try:
            since_ts = float(msg.get("since_ts", 0.0))
            if not math.isfinite(since_ts):
                raise ValueError("Invalid synchronization timestamp")
            ack = self.on_receive_sync_delta(sender_id, msg)
            # Origin alone does not establish what a restored peer still has.
            supplied = {ep.get("ep_id") for ep in msg.get("episodes", [])}
            episodes, patterns = self._outgoing(since_ts, supplied)
            response.update(episodes=episodes, patterns=patterns, ack=vars(ack))
            self.mesh_node.send(sender_id, response)
        except Exception as exc:
            # Tell the requester that a batch failed instead of leaving it
            # waiting for a timeout. Keep error packets small. This covers
            # sqlite/OS errors too, not just validation failures.
            try:
                self.mesh_node.send(sender_id, {
                    "type": response["type"], "request_id": response["request_id"],
                    "error": str(exc)[:180],
                })
            except Exception:
                logger.warning("Could not send sync error response to %s", sender_id)

    def _deliver_response(self, sender_id, msg):
        key = (sender_id, msg.get("type"), msg.get("request_id"))
        with self._lock:
            replies = self._pending_requests.pop(key, None)
            if replies is not None:
                replies.put_nowait(msg)

    def _handle_query_req(self, sender_id: str, msg: Dict[str, Any]) -> None:
        """Handle remote MEMORY_QUERY_REQ by searching local MemoryConsolidator."""
        req_id = msg.get("request_id")
        query_str = msg.get("query_str", "")
        try:
            top_k = int(msg.get("top_k", 5))
        except (TypeError, ValueError):
            top_k = 5
        top_k = max(1, min(top_k, 100))

        try:
            hits = _search_consolidator(self.consolidator, query_str, top_k=top_k)
            results = [
                {
                    "episode": episode_to_dict(h.episode, origin_node_id=self.node_id),
                    "score": h.score,
                }
                for h in hits
            ]
            resp_msg = {
                "type": "MEMORY_QUERY_RESP",
                "request_id": req_id,
                "origin_node_id": self.node_id,
                "results": results,
            }
        except Exception as exc:
            # Always answer: a silent handler failure otherwise looks like
            # an empty result after the requester's full timeout.
            resp_msg = {
                "type": "MEMORY_QUERY_RESP",
                "request_id": req_id,
                "origin_node_id": self.node_id,
                "error": str(exc)[:180],
            }
        self.mesh_node.send(sender_id, resp_msg)

    def close(self) -> None:
        """Clean up memory synchronizer and clear pending requests."""
        with self._lock:
            self._closed = True
            for q in self._pending_requests.values():
                try:
                    q.put_nowait({"type": "SHUTDOWN"})
                except Exception:
                    pass
            self._pending_requests.clear()

        for kind, handler in (
            ("MEMORY_SYNC_DELTA", self._handle_sync_delta), ("MEMORY_SYNC_REQ", self._handle_sync_req),
            ("MEMORY_SYNC_RESP", self._deliver_response), ("MEMORY_QUERY_REQ", self._handle_query_req),
            ("MEMORY_QUERY_RESP", self._deliver_response),
        ):
            self.mesh_node.off_message(kind, handler)

    def __enter__(self) -> "MemorySynchronizer":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()


__all__ = [
    "MemorySynchronizer",
    "SyncSummary",
    "SyncDeltaAck",
    "compute_episode_hash",
    "compute_pattern_hash",
    "episode_to_dict",
    "dict_to_episode",
    "pattern_to_dict",
    "dict_to_pattern",
]
