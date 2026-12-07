from __future__ import annotations

from collections.abc import Mapping
import hashlib
import math


def mission_payload_source(_: object, context: dict) -> bytes:
    payload = context.get("input_bytes")
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("mission payload source requires bytes in context['input_bytes']")
    return bytes(payload)


class MissionRichGPUAnalysis:
    def __init__(self) -> None:
        self.cycles_completed = 0
        self.bytes_processed = 0
        self.last_mode = "none"
        self.last_quality = 0.0

    def __call__(self, payload: object, context: dict) -> dict:
        if not bool(context.get("gpu_available", False)):
            raise RuntimeError("mission.analysis.rich_gpu requires an available GPU profile")
        if not isinstance(payload, (bytes, bytearray)):
            raise TypeError("mission analysis requires bytes payload")
        data = bytes(payload)
        if not data:
            raise ValueError("mission analysis payload must not be empty")
        histogram = [0] * 16
        for value in data:
            histogram[value >> 4] += 1
        entropy_proxy = 0.0
        for count in histogram:
            if count:
                p = count / len(data)
                entropy_proxy -= p * math.log2(p)
        self.cycles_completed += 1
        self.bytes_processed += len(data)
        self.last_mode = "rich_gpu"
        self.last_quality = 0.97
        return {
            "mode": self.last_mode,
            "byte_count": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "quality": self.last_quality,
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "entropy_proxy": round(entropy_proxy, 8),
        }

    def export_state(self) -> dict:
        return {
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "last_mode": self.last_mode,
            "last_quality": self.last_quality,
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.bytes_processed = int(state["bytes_processed"])
        self.last_mode = str(state["last_mode"])
        self.last_quality = float(state["last_quality"])


class MissionBalancedCPUAnalysis:
    def __init__(self) -> None:
        self.cycles_completed = 0
        self.bytes_processed = 0
        self.last_mode = "none"
        self.last_quality = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, (bytes, bytearray)):
            raise TypeError("mission analysis requires bytes payload")
        data = bytes(payload)
        if not data:
            raise ValueError("mission analysis payload must not be empty")
        sample = data[:: max(1, len(data) // 512)]
        self.cycles_completed += 1
        self.bytes_processed += len(data)
        self.last_mode = "balanced_cpu"
        self.last_quality = 0.90
        return {
            "mode": self.last_mode,
            "byte_count": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "quality": self.last_quality,
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "sample_mean": round(sum(sample) / len(sample), 8),
        }

    def export_state(self) -> dict:
        return {
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "last_mode": self.last_mode,
            "last_quality": self.last_quality,
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.bytes_processed = int(state["bytes_processed"])
        self.last_mode = str(state["last_mode"])
        self.last_quality = float(state["last_quality"])


class MissionLowPowerFullAnalysis:
    def __init__(self) -> None:
        self.cycles_completed = 0
        self.bytes_processed = 0
        self.last_mode = "none"
        self.last_quality = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, (bytes, bytearray)):
            raise TypeError("mission analysis requires bytes payload")
        data = bytes(payload)
        if not data:
            raise ValueError("mission analysis payload must not be empty")
        self.cycles_completed += 1
        self.bytes_processed += len(data)
        self.last_mode = "low_power_full"
        self.last_quality = 0.86
        return {
            "mode": self.last_mode,
            "byte_count": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "quality": self.last_quality,
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
        }

    def export_state(self) -> dict:
        return {
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "last_mode": self.last_mode,
            "last_quality": self.last_quality,
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.bytes_processed = int(state["bytes_processed"])
        self.last_mode = str(state["last_mode"])
        self.last_quality = float(state["last_quality"])


class MissionLowPowerDegradedAnalysis:
    def __init__(self) -> None:
        self.cycles_completed = 0
        self.bytes_processed = 0
        self.last_mode = "none"
        self.last_quality = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, (bytes, bytearray)):
            raise TypeError("mission analysis requires bytes payload")
        data = bytes(payload)
        self.cycles_completed += 1
        self.bytes_processed += len(data)
        self.last_mode = "low_power_degraded"
        self.last_quality = 0.84
        return {
            "mode": self.last_mode,
            "byte_count": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "quality": self.last_quality,
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
        }

    def export_state(self) -> dict:
        return {
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "last_mode": self.last_mode,
            "last_quality": self.last_quality,
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.bytes_processed = int(state["bytes_processed"])
        self.last_mode = str(state["last_mode"])
        self.last_quality = float(state["last_quality"])


class MissionLowPowerFallbackAnalysis:
    def __init__(self) -> None:
        self.cycles_completed = 0
        self.bytes_processed = 0
        self.last_mode = "none"
        self.last_quality = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, (bytes, bytearray)):
            raise TypeError("mission analysis requires bytes payload")
        data = bytes(payload)
        self.cycles_completed += 1
        self.bytes_processed += len(data)
        self.last_mode = "low_power_fallback"
        self.last_quality = 0.83
        return {
            "mode": self.last_mode,
            "byte_count": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "quality": self.last_quality,
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
        }

    def export_state(self) -> dict:
        return {
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "last_mode": self.last_mode,
            "last_quality": self.last_quality,
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.bytes_processed = int(state["bytes_processed"])
        self.last_mode = str(state["last_mode"])
        self.last_quality = float(state["last_quality"])


class MissionLowPowerMinimalAnalysis:
    def __init__(self) -> None:
        self.cycles_completed = 0
        self.bytes_processed = 0
        self.last_mode = "none"
        self.last_quality = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, (bytes, bytearray)):
            raise TypeError("mission analysis requires bytes payload")
        data = bytes(payload)
        self.cycles_completed += 1
        self.bytes_processed += len(data)
        self.last_mode = "low_power_minimal"
        self.last_quality = 0.81
        return {
            "mode": self.last_mode,
            "byte_count": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "quality": self.last_quality,
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
        }

    def export_state(self) -> dict:
        return {
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "last_mode": self.last_mode,
            "last_quality": self.last_quality,
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.bytes_processed = int(state["bytes_processed"])
        self.last_mode = str(state["last_mode"])
        self.last_quality = float(state["last_quality"])


class MissionSafeStateAnalysis:
    def __init__(self) -> None:
        self.cycles_completed = 0
        self.bytes_processed = 0
        self.last_mode = "none"
        self.last_quality = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, (bytes, bytearray)):
            raise TypeError("mission analysis requires bytes payload")
        data = bytes(payload)
        self.cycles_completed += 1
        self.bytes_processed += len(data)
        self.last_mode = "safe_state"
        self.last_quality = 0.80
        return {
            "mode": self.last_mode,
            "byte_count": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "quality": self.last_quality,
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "safe_state": True,
        }

    def export_state(self) -> dict:
        return {
            "cycles_completed": self.cycles_completed,
            "bytes_processed": self.bytes_processed,
            "last_mode": self.last_mode,
            "last_quality": self.last_quality,
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.bytes_processed = int(state["bytes_processed"])
        self.last_mode = str(state["last_mode"])
        self.last_quality = float(state["last_quality"])


def mission_result_sink(payload: object, _: dict) -> dict:
    if not isinstance(payload, Mapping):
        raise TypeError("mission result sink requires analysis mapping")
    required = {"mode", "byte_count", "sha256", "quality", "cycles_completed", "bytes_processed"}
    missing = required - set(payload)
    if missing:
        raise ValueError(f"mission analysis result missing fields: {sorted(missing)}")
    return {
        "accepted": True,
        "mode": str(payload["mode"]),
        "byte_count": int(payload["byte_count"]),
        "sha256": str(payload["sha256"]),
        "quality": float(payload["quality"]),
        "cycles_completed": int(payload["cycles_completed"]),
        "bytes_processed": int(payload["bytes_processed"]),
        "safe_state": bool(payload.get("safe_state", False)),
    }
