"""Intent classification for the local recipes provided by this rebuild."""
import re


def classify(text):
    normalized = " ".join(str(text or "").casefold().split())
    if not normalized:
        return "empty"
    if re.match(r"^(remember|recall|draft|remind|pause|resume|stop|open|show|type|click)\b", normalized):
        return "command"
    return "question"
