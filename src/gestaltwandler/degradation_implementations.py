from __future__ import annotations

import zlib


def _compress(payload: object, level: int) -> bytes:
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("degradation compressor expects bytes")
    return zlib.compress(bytes(payload), level=level)


def compress_full(payload: object, context: dict) -> bytes:
    """FULL tier: strongest lossless compression in the GW-006 demonstrator."""
    return _compress(payload, 9)


def compress_degraded(payload: object, context: dict) -> bytes:
    """DEGRADED tier: reduced CPU effort while preserving losslessness."""
    return _compress(payload, 6)


def compress_fallback_tier(payload: object, context: dict) -> bytes:
    """FALLBACK ladder tier; deliberately unrelated to the GW-003 ?? operator."""
    return _compress(payload, 4)


def compress_minimal(payload: object, context: dict) -> bytes:
    """MINIMAL tier: low compression effort, same typed payload contract."""
    return _compress(payload, 1)


def compress_safe_state(payload: object, context: dict) -> bytes:
    """SAFE_STATE tier for this data demo: preserve bytes with minimal processing.

    This is a domain-local operational safe state, not the future global Safety
    Engine and not a claim that every safe state must continue execution.
    """
    return _compress(payload, 0)
