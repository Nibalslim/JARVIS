"""Supported local recipes and their required inputs."""


def prepare(name, slots):
    if not isinstance(name, str) or not isinstance(slots, dict):
        raise ValueError("invalid_recipe")
    if name in ("remember", "recall", "classify"):
        text = slots.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 8192:
            raise ValueError("invalid_text")
        return {"text": text.strip()}
    if name in ("draft_email", "draft_event"):
        return dict(slots)
    if name == "memory_summary":
        return {}
    raise ValueError("unknown_recipe")
