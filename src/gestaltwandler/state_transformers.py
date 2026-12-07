from __future__ import annotations


def compression_progress_v1_to_v2(payload: object, _: dict) -> dict:
    if not isinstance(payload, dict):
        raise TypeError("compression progress v1 must be a mapping")
    return {
        "cycles_completed": int(payload["cycles"]),
        "total_input_bytes": int(payload["input_bytes_total"]),
    }


def compression_progress_v2_to_v1(payload: object, _: dict) -> dict:
    if not isinstance(payload, dict):
        raise TypeError("compression progress v2 must be a mapping")
    return {
        "cycles": int(payload["cycles_completed"]),
        "input_bytes_total": int(payload["total_input_bytes"]),
    }
