"""Authenticated memory envelopes for a pair of explicitly configured devices."""
import json
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

LIMIT = 8 * 1024 * 1024


def canonical_json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def seal(key, message, route):
    data = canonical_json(message).encode("utf-8")
    if len(data) > LIMIT:
        raise ValueError("memory message exceeds 8 MiB")
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, route.encode("ascii"))


def unseal(key, data, route):
    if not 28 <= len(data) <= LIMIT + 28:
        raise ValueError("invalid memory envelope length")
    plain = AESGCM(key).decrypt(data[:12], data[12:], route.encode("ascii"))
    return json.loads(plain)
