from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from .signer_provisioning import SignerProviderRegistry
from .source_attestation import ReferenceSignerStore, SourceTrustAnchorRegistry


def _canonical_bytes(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _reply(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _fail(request_nonce: str | None, message: str) -> None:
    _reply({"ok": False, "request_nonce": request_nonce, "error": message})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--key-store", required=True)
    parser.add_argument("--provider-registry", required=True)
    parser.add_argument("--trust-anchors", required=True)
    parser.add_argument("--provider-id", required=True)
    args = parser.parse_args()

    registry = SignerProviderRegistry.from_yaml(args.provider_registry)
    trust = SourceTrustAnchorRegistry.from_yaml(args.trust_anchors)
    keys = ReferenceSignerStore.from_yaml(args.key_store)
    contract = registry.provider_map.get(args.provider_id)
    if contract is None or contract.provider_kind != "external_process_provider":
        raise SystemExit("GW-029 worker provider identity is not external_process_provider")
    bindings = {
        item.adapter_id: item for item in registry.adapter_bindings if item.provider_id == args.provider_id
    }
    if set(bindings) != set(keys.signer_map):
        raise SystemExit("GW-029 worker key coverage differs from provisioned adapters")
    if registry.trust_anchor_registry_fingerprint != trust.fingerprint:
        raise SystemExit("GW-029 worker trust-anchor registry mismatch")

    private_keys: dict[str, Ed25519PrivateKey] = {}
    public_ids: dict[str, str] = {}
    for adapter_id, binding in bindings.items():
        signer = keys.signer_map[adapter_id]
        private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(signer.private_key_b64))
        public = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        anchor = trust.adapter_anchor_map[adapter_id]
        if hashlib.sha256(public).hexdigest() != binding.public_key_sha256:
            raise SystemExit("GW-029 worker private key does not match provider binding")
        if base64.b64encode(public).decode("ascii") != anchor.public_key_b64:
            raise SystemExit("GW-029 worker private key does not match configured trust root")
        if anchor.trust_anchor_id != binding.trust_anchor_id:
            raise SystemExit("GW-029 worker binding trust anchor mismatch")
        private_keys[adapter_id] = private
        public_ids[adapter_id] = binding.public_key_sha256

    instance_nonce = secrets.token_hex(24)
    pid = os.getpid()

    for line in sys.stdin:
        try:
            request = json.loads(line)
        except Exception:
            _fail(None, "invalid json")
            continue
        nonce = request.get("request_nonce")
        op = request.get("op")
        if op == "hello":
            _reply(
                {
                    "ok": True,
                    "request_nonce": nonce,
                    "provider_id": args.provider_id,
                    "provider_kind": "external_process_provider",
                    "provider_contract_fingerprint": contract.fingerprint,
                    "provider_registry_fingerprint": registry.fingerprint,
                    "trust_anchor_registry_fingerprint": trust.fingerprint,
                    "worker_pid": pid,
                    "worker_instance_nonce": instance_nonce,
                    "adapter_public_key_identities": dict(sorted(public_ids.items())),
                }
            )
            continue
        if op == "shutdown":
            _reply({"ok": True, "request_nonce": nonce, "worker_pid": pid})
            return 0
        if op != "sign":
            _fail(nonce, "unsupported operation")
            continue
        adapter_id = request.get("adapter_id")
        binding = bindings.get(adapter_id)
        if binding is None:
            _fail(nonce, "adapter not provisioned to provider")
            continue
        if request.get("provider_id") != args.provider_id:
            _fail(nonce, "provider id mismatch")
            continue
        if request.get("trust_anchor_id") != binding.trust_anchor_id:
            _fail(nonce, "trust anchor mismatch")
            continue
        if request.get("public_key_sha256") != binding.public_key_sha256:
            _fail(nonce, "public key identity mismatch")
            continue
        body = request.get("signing_body")
        if not isinstance(body, dict) or body.get("adapter_id") != adapter_id:
            _fail(nonce, "signing body adapter mismatch")
            continue
        if body.get("trust_anchor_id") != binding.trust_anchor_id:
            _fail(nonce, "signing body trust anchor mismatch")
            continue
        if body.get("public_key_sha256") != binding.public_key_sha256:
            _fail(nonce, "signing body public key mismatch")
            continue
        if body.get("trust_anchor_registry_fingerprint") != trust.fingerprint:
            _fail(nonce, "signing body trust registry mismatch")
            continue
        body_sha = hashlib.sha256(_canonical_bytes(body)).hexdigest()
        if request.get("signing_body_sha256") != body_sha:
            _fail(nonce, "signing body digest mismatch")
            continue
        signature = private_keys[adapter_id].sign(_canonical_bytes(body))
        _reply(
            {
                "ok": True,
                "request_nonce": nonce,
                "provider_id": args.provider_id,
                "adapter_id": adapter_id,
                "trust_anchor_id": binding.trust_anchor_id,
                "public_key_sha256": binding.public_key_sha256,
                "signing_body_sha256": body_sha,
                "signature_b64": base64.b64encode(signature).decode("ascii"),
                "worker_pid": pid,
                "worker_instance_nonce": instance_nonce,
            }
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
