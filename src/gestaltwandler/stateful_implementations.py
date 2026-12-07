from __future__ import annotations

import zlib


class StatefulFastCompressor:
    """GW-005 stateful fast compressor using canonical state v1."""

    def __init__(self) -> None:
        self.cycles = 0
        self.input_bytes_total = 0

    def __call__(self, payload: object, _: dict) -> bytes:
        assert isinstance(payload, (bytes, bytearray))
        self.cycles += 1
        self.input_bytes_total += len(payload)
        return zlib.compress(bytes(payload), level=1)

    def export_state(self) -> dict:
        return {
            "cycles": self.cycles,
            "input_bytes_total": self.input_bytes_total,
        }

    def import_state(self, state: dict) -> None:
        self.cycles = int(state["cycles"])
        self.input_bytes_total = int(state["input_bytes_total"])


class StatefulStrongCompressor:
    """GW-005 stateful strong compressor using canonical state v2."""

    def __init__(self) -> None:
        self.cycles_completed = 0
        self.total_input_bytes = 0

    def __call__(self, payload: object, _: dict) -> bytes:
        assert isinstance(payload, (bytes, bytearray))
        self.cycles_completed += 1
        self.total_input_bytes += len(payload)
        return zlib.compress(bytes(payload), level=9)

    def export_state(self) -> dict:
        return {
            "cycles_completed": self.cycles_completed,
            "total_input_bytes": self.total_input_bytes,
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.total_input_bytes = int(state["total_input_bytes"])
