from __future__ import annotations

from pathlib import Path
import zlib


def data_source(_: object, context: dict) -> bytes:
    path = Path(context["input_file"])
    return path.read_bytes()


def compress_fast(payload: object, _: dict) -> bytes:
    assert isinstance(payload, (bytes, bytearray))
    return zlib.compress(bytes(payload), level=1)


def compress_strong(payload: object, _: dict) -> bytes:
    assert isinstance(payload, (bytes, bytearray))
    return zlib.compress(bytes(payload), level=9)


def store_data(payload: object, context: dict) -> dict:
    assert isinstance(payload, (bytes, bytearray))
    output = Path(context["output_file"])
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(bytes(payload))
    return {
        "path": str(output),
        "bytes": len(payload),
    }


def compress_unstable_strong(payload: object, context: dict) -> bytes:
    """Strong compression that can expose real GW-003 failure paths on demand."""
    assert isinstance(payload, (bytes, bytearray))
    if context.get("simulate_primary_timeout", False):
        raise TimeoutError("simulated primary timeout for GW-003")
    if context.get("simulate_primary_failure", False):
        raise RuntimeError("simulated primary exception for GW-003")
    return zlib.compress(bytes(payload), level=9)
