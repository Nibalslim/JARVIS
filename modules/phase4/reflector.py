"""Summarize recorded outcomes from the local memory store."""
from collections import Counter


def summarize(store):
    episodes = store.list_episodes()
    return {"episodes": len(episodes), "patterns": len(store.list_patterns()),
            "outcomes": dict(Counter(ep.outcome for ep in episodes))}
