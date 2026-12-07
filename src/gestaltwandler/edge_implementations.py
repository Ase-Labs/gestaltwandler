from __future__ import annotations

from collections.abc import Mapping
import hashlib
import math


def edge_payload_source(_: object, context: dict) -> bytes:
    payload = context.get("input_bytes")
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("edge payload source requires bytes in context['input_bytes']")
    return bytes(payload)


def _base_analysis(payload: object) -> tuple[bytes, str, float]:
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("edge analysis requires bytes payload")
    data = bytes(payload)
    if not data:
        raise ValueError("edge analysis payload must not be empty")
    digest = hashlib.sha256(data).hexdigest()
    unique_ratio = len(set(data)) / 256.0
    return data, digest, unique_ratio


def edge_analysis_rich_gpu(payload: object, context: dict) -> dict:
    """Closed-world rich analysis used only when the Edge profile permits the GPU tier.

    GW-014 does not claim this pure-Python reference implementation physically executes
    on a GPU. The GPU requirement is an eligibility contract of the Edge demonstrator.
    """
    if not bool(context.get("gpu_available", False)):
        raise RuntimeError("edge.analysis.rich_gpu requires an available GPU profile")
    data, digest, unique_ratio = _base_analysis(payload)
    histogram = [0] * 16
    for value in data:
        histogram[value >> 4] += 1
    entropy_proxy = 0.0
    total = len(data)
    for count in histogram:
        if count:
            p = count / total
            entropy_proxy -= p * math.log2(p)
    return {
        "mode": "rich_gpu",
        "byte_count": len(data),
        "sha256": digest,
        "unique_ratio": round(unique_ratio, 8),
        "entropy_proxy": round(entropy_proxy, 8),
        "quality": 0.97,
    }


def edge_analysis_balanced_cpu(payload: object, _: dict) -> dict:
    data, digest, unique_ratio = _base_analysis(payload)
    sample = data[:: max(1, len(data) // 512)]
    sample_mean = sum(sample) / len(sample)
    return {
        "mode": "balanced_cpu",
        "byte_count": len(data),
        "sha256": digest,
        "unique_ratio": round(unique_ratio, 8),
        "sample_mean": round(sample_mean, 8),
        "quality": 0.90,
    }


def edge_analysis_minimal_cpu(payload: object, _: dict) -> dict:
    data, digest, _unique_ratio = _base_analysis(payload)
    return {
        "mode": "minimal_cpu",
        "byte_count": len(data),
        "sha256": digest,
        "quality": 0.82,
    }


def edge_analysis_cloud(payload: object, context: dict) -> dict:
    """Reference network candidate; blocked by the offline GW-014 profiles."""
    if not bool(context.get("network_available", False)):
        raise RuntimeError("edge.analysis.cloud requires network availability")
    data, digest, unique_ratio = _base_analysis(payload)
    return {
        "mode": "cloud",
        "byte_count": len(data),
        "sha256": digest,
        "unique_ratio": round(unique_ratio, 8),
        "quality": 0.99,
    }


def edge_result_sink(payload: object, _: dict) -> dict:
    if not isinstance(payload, Mapping):
        raise TypeError("edge result sink requires analysis mapping")
    required = {"mode", "byte_count", "sha256", "quality"}
    missing = required - set(payload)
    if missing:
        raise ValueError(f"edge analysis result missing fields: {sorted(missing)}")
    return {
        "accepted": True,
        "mode": str(payload["mode"]),
        "byte_count": int(payload["byte_count"]),
        "sha256": str(payload["sha256"]),
        "quality": float(payload["quality"]),
    }
