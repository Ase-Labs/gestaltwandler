from __future__ import annotations

from collections.abc import Mapping

from .runtime_executor import FallbackSignal


def robot_sensor_snapshot(_: object, context: dict) -> dict:
    """Create the deterministic GW-013 robot sensor snapshot from external context."""
    return {
        "battery_percent": float(context["battery_percent"]),
        "lidar_available": bool(context["lidar_available"]),
        "low_light": bool(context["low_light"]),
        "communication_available": bool(context["communication_available"]),
        "target_distance_m": float(context.get("target_distance_m", 12.0)),
        "obstacle_distance_m": float(context.get("obstacle_distance_m", 4.0)),
    }


def perceive_lidar(payload: object, _: dict) -> dict:
    """Primary perception: precise LiDAR, with a capability-local hardware-loss signal."""
    if not isinstance(payload, Mapping):
        raise TypeError("LiDAR perception requires a mapping sensor snapshot")
    if not bool(payload["lidar_available"]):
        raise FallbackSignal("hardware_loss", "LiDAR unavailable in current sensor snapshot")
    return {
        "sensor": "lidar",
        "confidence": 0.98,
        "obstacle_distance_m": float(payload["obstacle_distance_m"]),
        "battery_percent": float(payload["battery_percent"]),
        "low_light": bool(payload["low_light"]),
        "communication_available": bool(payload["communication_available"]),
        "target_distance_m": float(payload["target_distance_m"]),
    }


def perceive_stereo(payload: object, _: dict) -> dict:
    """Declared perception replacement used when LiDAR is unavailable."""
    if not isinstance(payload, Mapping):
        raise TypeError("Stereo perception requires a mapping sensor snapshot")
    confidence = 0.64 if bool(payload["low_light"]) else 0.86
    return {
        "sensor": "stereo",
        "confidence": confidence,
        "obstacle_distance_m": float(payload["obstacle_distance_m"]),
        "battery_percent": float(payload["battery_percent"]),
        "low_light": bool(payload["low_light"]),
        "communication_available": bool(payload["communication_available"]),
        "target_distance_m": float(payload["target_distance_m"]),
    }


class NavigateFull:
    """Stateful nominal navigation mode used while energy is plentiful."""

    def __init__(self) -> None:
        self.cycles_completed = 0
        self.distance_total = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, Mapping):
            raise TypeError("NavigateFull requires perception mapping")
        confidence = float(payload["confidence"])
        speed = 1.00 if confidence >= 0.75 else 0.45
        if float(payload["obstacle_distance_m"]) < 0.75:
            speed = min(speed, 0.20)
        self.cycles_completed += 1
        self.distance_total += speed
        return {
            "action": "drive",
            "speed_mps": speed,
            "mode": "full",
            "sensor": str(payload["sensor"]),
            "cycle": self.cycles_completed,
            "distance_total": round(self.distance_total, 6),
            "communication_mode": "connected" if payload["communication_available"] else "local_autonomy",
        }

    def export_state(self) -> dict:
        return {
            "cycles_completed": int(self.cycles_completed),
            "distance_total": float(self.distance_total),
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.distance_total = float(state["distance_total"])


class NavigateLowPowerFull:
    """FULL level of the low-energy navigation ladder."""

    def __init__(self) -> None:
        self.cycles_completed = 0
        self.distance_total = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, Mapping):
            raise TypeError("NavigateLowPowerFull requires perception mapping")
        confidence = float(payload["confidence"])
        speed = 0.55 if confidence >= 0.75 else 0.32
        if float(payload["obstacle_distance_m"]) < 0.75:
            speed = min(speed, 0.15)
        self.cycles_completed += 1
        self.distance_total += speed
        return {
            "action": "drive",
            "speed_mps": speed,
            "mode": "low_power_full",
            "sensor": str(payload["sensor"]),
            "cycle": self.cycles_completed,
            "distance_total": round(self.distance_total, 6),
            "communication_mode": "connected" if payload["communication_available"] else "local_autonomy",
        }

    def export_state(self) -> dict:
        return {
            "cycles_completed": int(self.cycles_completed),
            "distance_total": float(self.distance_total),
        }

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.distance_total = float(state["distance_total"])


class NavigateLowPowerDegraded:
    """DEGRADED low-energy navigation: lower planning effort and speed."""

    def __init__(self) -> None:
        self.cycles_completed = 0
        self.distance_total = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, Mapping):
            raise TypeError("NavigateLowPowerDegraded requires perception mapping")
        speed = 0.38 if float(payload["confidence"]) >= 0.60 else 0.24
        if float(payload["obstacle_distance_m"]) < 0.75:
            speed = min(speed, 0.12)
        self.cycles_completed += 1
        self.distance_total += speed
        return {
            "action": "drive",
            "speed_mps": speed,
            "mode": "low_power_degraded",
            "sensor": str(payload["sensor"]),
            "cycle": self.cycles_completed,
            "distance_total": round(self.distance_total, 6),
            "communication_mode": "connected" if payload["communication_available"] else "local_autonomy",
        }

    def export_state(self) -> dict:
        return {"cycles_completed": int(self.cycles_completed), "distance_total": float(self.distance_total)}

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.distance_total = float(state["distance_total"])


class NavigateLowPowerFallbackTier:
    """FALLBACK ladder level; unrelated to the GW-003 ?? operator."""

    def __init__(self) -> None:
        self.cycles_completed = 0
        self.distance_total = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, Mapping):
            raise TypeError("NavigateLowPowerFallbackTier requires perception mapping")
        speed = 0.26
        if float(payload["obstacle_distance_m"]) < 0.75:
            speed = min(speed, 0.08)
        self.cycles_completed += 1
        self.distance_total += speed
        return {
            "action": "drive",
            "speed_mps": speed,
            "mode": "low_power_fallback_tier",
            "sensor": str(payload["sensor"]),
            "cycle": self.cycles_completed,
            "distance_total": round(self.distance_total, 6),
            "communication_mode": "connected" if payload["communication_available"] else "local_autonomy",
        }

    def export_state(self) -> dict:
        return {"cycles_completed": int(self.cycles_completed), "distance_total": float(self.distance_total)}

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.distance_total = float(state["distance_total"])


class NavigateLowPowerMinimal:
    """MINIMAL ladder level retaining slow obstacle-aware movement."""

    def __init__(self) -> None:
        self.cycles_completed = 0
        self.distance_total = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, Mapping):
            raise TypeError("NavigateLowPowerMinimal requires perception mapping")
        speed = 0.12
        if float(payload["obstacle_distance_m"]) < 0.75:
            speed = min(speed, 0.05)
        self.cycles_completed += 1
        self.distance_total += speed
        return {
            "action": "crawl",
            "speed_mps": speed,
            "mode": "low_power_minimal",
            "sensor": str(payload["sensor"]),
            "cycle": self.cycles_completed,
            "distance_total": round(self.distance_total, 6),
            "communication_mode": "connected" if payload["communication_available"] else "local_autonomy",
        }

    def export_state(self) -> dict:
        return {"cycles_completed": int(self.cycles_completed), "distance_total": float(self.distance_total)}

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.distance_total = float(state["distance_total"])


class NavigateSafeState:
    """Robot-domain SAFE_STATE: command a stop while preserving navigation state."""

    def __init__(self) -> None:
        self.cycles_completed = 0
        self.distance_total = 0.0

    def __call__(self, payload: object, _: dict) -> dict:
        if not isinstance(payload, Mapping):
            raise TypeError("NavigateSafeState requires perception mapping")
        self.cycles_completed += 1
        return {
            "action": "stop",
            "speed_mps": 0.0,
            "mode": "safe_state",
            "sensor": str(payload["sensor"]),
            "cycle": self.cycles_completed,
            "distance_total": round(self.distance_total, 6),
            "communication_mode": "connected" if payload["communication_available"] else "local_autonomy",
        }

    def export_state(self) -> dict:
        return {"cycles_completed": int(self.cycles_completed), "distance_total": float(self.distance_total)}

    def import_state(self, state: dict) -> None:
        self.cycles_completed = int(state["cycles_completed"])
        self.distance_total = float(state["distance_total"])


def robot_motor_apply(payload: object, _: dict) -> dict:
    """Deterministic motor actuator sink for the closed-world GW-013 simulation."""
    if not isinstance(payload, Mapping):
        raise TypeError("robot motor requires command mapping")
    return {
        "accepted": True,
        "action": str(payload["action"]),
        "speed_mps": float(payload["speed_mps"]),
        "mode": str(payload["mode"]),
        "sensor": str(payload["sensor"]),
        "navigation_cycle": int(payload["cycle"]),
        "distance_total": float(payload["distance_total"]),
        "communication_mode": str(payload["communication_mode"]),
    }
