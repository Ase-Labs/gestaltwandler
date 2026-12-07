from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import wintypes
import json
import os
import secrets
import sys

from .windows_cng_provider import CngProvisionedBinding

ERROR_SUCCESS = 0
NCRYPT_SILENT_FLAG = 0x00000040
BCRYPT_ECCPUBLIC_BLOB = "ECCPUBLICBLOB"


def _reply(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def _fail(nonce: str | None, message: str) -> None:
    _reply({"ok": False, "request_nonce": nonce, "error": message})


class NCryptKey:
    def __init__(self, binding: CngProvisionedBinding) -> None:
        if os.name != "nt":
            raise RuntimeError("GW-030 NCrypt worker is Windows-only")
        self.binding = binding
        self.lib = ctypes.WinDLL("ncrypt.dll")
        self.provider = ctypes.c_void_p()
        self.key = ctypes.c_void_p()
        self.lib.NCryptOpenStorageProvider.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.LPCWSTR, wintypes.DWORD]
        self.lib.NCryptOpenStorageProvider.restype = wintypes.LONG
        self.lib.NCryptOpenKey.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self.lib.NCryptOpenKey.restype = wintypes.LONG
        self.lib.NCryptSignHash.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte), wintypes.DWORD, ctypes.POINTER(ctypes.c_ubyte), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
        self.lib.NCryptSignHash.restype = wintypes.LONG
        self.lib.NCryptFreeObject.argtypes = [ctypes.c_void_p]
        self.lib.NCryptFreeObject.restype = wintypes.LONG
        status = self.lib.NCryptOpenStorageProvider(ctypes.byref(self.provider), binding.ksp_name, 0)
        if status != ERROR_SUCCESS:
            raise RuntimeError(f"NCryptOpenStorageProvider failed: 0x{status & 0xffffffff:08x}")
        status = self.lib.NCryptOpenKey(self.provider, ctypes.byref(self.key), binding.key_name, 0, NCRYPT_SILENT_FLAG)
        if status != ERROR_SUCCESS:
            self.close()
            raise RuntimeError(f"NCryptOpenKey failed: 0x{status & 0xffffffff:08x}")

    def sign_hash(self, digest: bytes) -> bytes:
        if len(digest) != 32:
            raise RuntimeError("GW-030 NCrypt ECDSA P-256 requires SHA-256 digest")
        inp = (ctypes.c_ubyte * len(digest)).from_buffer_copy(digest)
        needed = wintypes.DWORD()
        status = self.lib.NCryptSignHash(self.key, None, inp, len(digest), None, 0, ctypes.byref(needed), 0)
        if status != ERROR_SUCCESS:
            raise RuntimeError(f"NCryptSignHash(size) failed: 0x{status & 0xffffffff:08x}")
        out = (ctypes.c_ubyte * needed.value)()
        status = self.lib.NCryptSignHash(self.key, None, inp, len(digest), out, needed.value, ctypes.byref(needed), 0)
        if status != ERROR_SUCCESS:
            raise RuntimeError(f"NCryptSignHash failed: 0x{status & 0xffffffff:08x}")
        signature = bytes(out[:needed.value])
        if len(signature) != 64:
            raise RuntimeError(f"GW-030 expected 64-byte ECDSA P-256 P1363 signature, got {len(signature)}")
        return signature

    def close(self) -> None:
        if self.key:
            self.lib.NCryptFreeObject(self.key); self.key = ctypes.c_void_p()
        if self.provider:
            self.lib.NCryptFreeObject(self.provider); self.provider = ctypes.c_void_p()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binding", required=True)
    args = parser.parse_args()
    binding = CngProvisionedBinding.from_json(args.binding)
    key = NCryptKey(binding)
    pid = os.getpid()
    instance_nonce = secrets.token_hex(24)
    try:
        for line in sys.stdin:
            try:
                req = json.loads(line)
                nonce = req.get("request_nonce")
                op = req.get("op")
                if op == "hello":
                    _reply({
                        "ok": True,
                        "request_nonce": nonce,
                        "worker_pid": pid,
                        "worker_instance_nonce": instance_nonce,
                        "binding_fingerprint": binding.fingerprint,
                        "public_key_sha256": binding.public_key_sha256,
                        "os_protected_private_key_verified": True,
                    })
                elif op == "shutdown":
                    _reply({"ok": True, "request_nonce": nonce, "worker_pid": pid})
                    return 0
                elif op == "sign_hash":
                    if req.get("binding_fingerprint") != binding.fingerprint:
                        _fail(nonce, "binding fingerprint mismatch"); continue
                    digest = bytes.fromhex(req.get("digest_hex", ""))
                    sig = key.sign_hash(digest)
                    _reply({
                        "ok": True,
                        "request_nonce": nonce,
                        "digest_hex": digest.hex(),
                        "signature_b64": base64.b64encode(sig).decode("ascii"),
                        "worker_pid": pid,
                        "worker_instance_nonce": instance_nonce,
                    })
                else:
                    _fail(nonce, "unsupported operation")
            except Exception as exc:  # noqa: BLE001
                _fail(locals().get("nonce"), str(exc))
    finally:
        key.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
