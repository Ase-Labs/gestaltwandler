"""GW-009 generated candidate bound to Genesis Specification 083a03c228474137d588ccbc671f371f8ef2ba57d99eb6e2e04e38804bc52733."""

from __future__ import annotations

def terrain_classification(payload: object, _: dict) -> dict:
    if not isinstance(payload, (bytes, bytearray)):
        raise TypeError("terrain_classification requires RGB PPM bytes")
    raw = bytes(payload)
    if not raw.startswith(b"P6\n"):
        raise ValueError("data.image.rgb.v1 demonstrator expects binary PPM/P6")
    header_end = raw.find(b"\n255\n")
    if header_end < 0:
        raise ValueError("invalid PPM header")
    dims = raw[3:header_end].strip().split()
    if len(dims) != 2:
        raise ValueError("invalid PPM dimensions")
    width, height = int(dims[0]), int(dims[1])
    pixels = raw[header_end + 5:]
    if width <= 0 or height <= 0 or len(pixels) != width * height * 3:
        raise ValueError("PPM payload length does not match dimensions")
    count = width * height
    r = sum(pixels[0::3]) / count
    g = sum(pixels[1::3]) / count
    b = sum(pixels[2::3]) / count
    if g > r * 1.15 and g > b * 1.15:
        label, confidence = "vegetation", min(0.99, 0.70 + (g - max(r, b)) / 255.0)
    elif b > r * 1.10 and b > g * 1.10:
        label, confidence = "water", min(0.99, 0.70 + (b - max(r, g)) / 255.0)
    elif r > 175 and g > 145 and b < 145:
        label, confidence = "sand", min(0.99, 0.72 + (r + g - 2 * b) / 1020.0)
    elif max(r, g, b) - min(r, g, b) < 28 and (r + g + b) / 3 < 180:
        label, confidence = "rock", 0.86
    else:
        label, confidence = "mixed", 0.80
    return {
        "label": label,
        "confidence": round(float(confidence), 4),
        "mean_rgb": [round(r, 2), round(g, 2), round(b, 2)],
    }
