from __future__ import annotations

import base64
import json
import os
import secrets
import sys
from collections.abc import Mapping

from .bootstrap import _callable_sha256, _load_implementation
from .compact_dna import meta_sha256
from .meta_schema import CapabilityMeta

PROTOCOL = "gestaltwandler.gw023_worker_protocol.v1"


def _encode(value: object) -> object:
    if isinstance(value, bytes):
        return {"__gw023_type__": "bytes", "base64": base64.b64encode(value).decode("ascii")}
    if isinstance(value, bytearray):
        return {"__gw023_type__": "bytes", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, Mapping):
        return {
            "__gw023_type__": "mapping",
            "items": [[str(k), _encode(v)] for k, v in value.items()],
        }
    if isinstance(value, tuple):
        return {"__gw023_type__": "tuple", "items": [_encode(v) for v in value]}
    if isinstance(value, list):
        return {"__gw023_type__": "list", "items": [_encode(v) for v in value]}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"GW-023 worker cannot encode {type(value).__name__}")


def _decode(value: object) -> object:
    if not isinstance(value, dict) or "__gw023_type__" not in value:
        return value
    kind = value["__gw023_type__"]
    if kind == "bytes":
        return base64.b64decode(value["base64"])
    if kind == "mapping":
        return {str(k): _decode(v) for k, v in value["items"]}
    if kind == "tuple":
        return tuple(_decode(v) for v in value["items"])
    if kind == "list":
        return [_decode(v) for v in value["items"]]
    raise ValueError(f"GW-023 worker unknown codec type {kind}")


def _write(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _error(request_id: str | None, worker_nonce: str, exc: BaseException) -> dict:
    return {
        "protocol": PROTOCOL,
        "ok": False,
        "request_id": request_id,
        "worker_nonce": worker_nonce,
        "pid": os.getpid(),
        "error_type": type(exc).__name__,
        "error": str(exc),
    }


def main() -> None:
    worker_nonce = secrets.token_hex(16)
    implementation = None
    meta: CapabilityMeta | None = None
    artifact: dict | None = None
    generation: int | None = None

    for raw in sys.stdin:
        request_id: str | None = None
        try:
            message = json.loads(raw)
            request_id = message.get("request_id")
            if message.get("protocol") != PROTOCOL:
                raise RuntimeError("GW-023 worker protocol mismatch")
            command = message.get("command")
            if command == "bootstrap":
                if implementation is not None:
                    raise RuntimeError("GW-023 worker already bootstrapped")
                meta = CapabilityMeta.model_validate(message["meta"])
                expected_meta = str(message["meta_sha256"]).lower()
                if meta_sha256(meta) != expected_meta:
                    raise RuntimeError("GW-023 worker MetaLayer identity mismatch")
                implementation = _load_implementation(meta.implementation)
                if _callable_sha256(implementation) != meta.code_sha256:
                    raise RuntimeError("GW-023 worker code identity mismatch")
                generation = int(message["generation"])
                artifact = {
                    "capability_id": meta.id,
                    "version": meta.version,
                    "code_sha256": meta.code_sha256,
                    "meta_sha256": expected_meta,
                }
                _write({
                    "protocol": PROTOCOL,
                    "ok": True,
                    "request_id": request_id,
                    "event": "ready",
                    "worker_nonce": worker_nonce,
                    "pid": os.getpid(),
                    "generation": generation,
                    "artifact": artifact,
                })
                continue

            if implementation is None or meta is None or artifact is None or generation is None:
                raise RuntimeError("GW-023 worker not bootstrapped")

            if command == "execute":
                payload = _decode(message.get("payload"))
                context = _decode(message.get("context"))
                if not isinstance(context, dict):
                    raise TypeError("GW-023 execution context must decode to mapping")
                result = implementation(payload, context)
                response = {"event": "executed", "result": _encode(result)}
            elif command == "export_state":
                exporter = getattr(implementation, "export_state", None)
                if exporter is None or not callable(exporter):
                    raise RuntimeError(f"{meta.id} has no export_state()")
                response = {"event": "state_exported", "state": _encode(exporter())}
            elif command == "import_state":
                importer = getattr(implementation, "import_state", None)
                if importer is None or not callable(importer):
                    raise RuntimeError(f"{meta.id} has no import_state()")
                state = _decode(message.get("state"))
                if not isinstance(state, dict):
                    raise TypeError("GW-023 imported state must decode to mapping")
                importer(state)
                response = {"event": "state_imported"}
            elif command == "ping":
                response = {"event": "pong"}
            elif command == "shutdown":
                _write({
                    "protocol": PROTOCOL,
                    "ok": True,
                    "request_id": request_id,
                    "event": "shutdown_ack",
                    "worker_nonce": worker_nonce,
                    "pid": os.getpid(),
                    "generation": generation,
                    "artifact": artifact,
                })
                return
            else:
                raise RuntimeError(f"GW-023 unknown worker command: {command}")

            _write({
                "protocol": PROTOCOL,
                "ok": True,
                "request_id": request_id,
                "worker_nonce": worker_nonce,
                "pid": os.getpid(),
                "generation": generation,
                "artifact": artifact,
                **response,
            })
        except BaseException as exc:
            _write(_error(request_id, worker_nonce, exc))


if __name__ == "__main__":
    main()
