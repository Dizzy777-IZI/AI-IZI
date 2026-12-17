"""Order-independent, deterministic content digests for bounded sync verification."""
from __future__ import annotations

import hashlib
import json
from typing import Any

_MODULUS = 1 << 256


def canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


class RecordDigest:
    """Order-independent SHA-256 multiset digest with an explicit row count.

    Each canonical row is SHA-256 hashed. The digest combines the count, the
    modular sum, and the XOR of those row hashes, so remote keyset pagination
    order does not have to mirror the local database's source-key order.
    Per-batch read-back still compares every field independently.
    """

    def __init__(self):
        self.row_count = 0
        self._sum = 0
        self._xor = 0

    def update(self, record: dict) -> None:
        encoded = canonical_json(record).encode("utf-8")
        value = int.from_bytes(hashlib.sha256(encoded).digest(), "big")
        self.row_count += 1
        self._sum = (self._sum + value) % _MODULUS
        self._xor ^= value

    def hexdigest(self) -> str:
        material = (
            f"izi-record-multiset-v1:{self.row_count}:"
            f"{self._sum:064x}:{self._xor:064x}"
        )
        return hashlib.sha256(material.encode("ascii")).hexdigest()
