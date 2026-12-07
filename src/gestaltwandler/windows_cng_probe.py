from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from .windows_cng_provider import BINDING_SCHEMA, CngProvisionedBinding

ERROR_SUCCESS = 0
NCRYPT_SILENT_FLAG = 0x00000040


def _status_hex(status: int) -> str:
    return f"0x{status & 0xffffffff:08x}"


class NCryptProbe:
    def __init__(self, provider_name: str, key_name: str) -> None:
        if os.name != "nt":
            raise RuntimeError("GW-030 CNG probe is Windows-only")
        self.lib = ctypes.WinDLL("ncrypt.dll")
        self.provider = ctypes.c_void_p()
        self.key = ctypes.c_void_p()
        self.lib.NCryptOpenStorageProvider.argtypes = [ctypes.POINTER(ctypes.c_void_p), wintypes.LPCWSTR, wintypes.DWORD]
        self.lib.NCryptOpenStorageProvider.restype = wintypes.LONG
        self.lib.NCryptOpenKey.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p), wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self.lib.NCryptOpenKey.restype = wintypes.LONG
        self.lib.NCryptGetProperty.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_ubyte), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
        self.lib.NCryptGetProperty.restype = wintypes.LONG
        self.lib.NCryptExportKey.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ctypes.c_ubyte), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.DWORD]
        self.lib.NCryptExportKey.restype = wintypes.LONG
        self.lib.NCryptFreeObject.argtypes = [ctypes.c_void_p]
        self.lib.NCryptFreeObject.restype = wintypes.LONG
        status = self.lib.NCryptOpenStorageProvider(ctypes.byref(self.provider), provider_name, 0)
        if status != ERROR_SUCCESS:
            raise RuntimeError(f"NCryptOpenStorageProvider failed: {_status_hex(status)}")
        status = self.lib.NCryptOpenKey(self.provider, ctypes.byref(self.key), key_name, 0, NCRYPT_SILENT_FLAG)
        if status != ERROR_SUCCESS:
            self.close()
            raise RuntimeError(f"NCryptOpenKey failed: {_status_hex(status)}")

    def get_bytes(self, handle: ctypes.c_void_p, name: str) -> bytes:
        needed = wintypes.DWORD()
        status = self.lib.NCryptGetProperty(handle, name, None, 0, ctypes.byref(needed), 0)
        if status != ERROR_SUCCESS:
            raise RuntimeError(f"NCryptGetProperty({name}) size failed: {_status_hex(status)}")
        buf = (ctypes.c_ubyte * needed.value)()
        status = self.lib.NCryptGetProperty(handle, name, buf, needed.value, ctypes.byref(needed), 0)
        if status != ERROR_SUCCESS:
            raise RuntimeError(f"NCryptGetProperty({name}) failed: {_status_hex(status)}")
        return bytes(buf[:needed.value])

    def get_wstr(self, handle: ctypes.c_void_p, name: str) -> str:
        raw = self.get_bytes(handle, name)
        return raw.decode("utf-16-le").rstrip("\x00")

    def get_dword(self, handle: ctypes.c_void_p, name: str) -> int:
        raw = self.get_bytes(handle, name)
        if len(raw) < 4:
            raise RuntimeError(f"NCryptGetProperty({name}) returned short DWORD")
        return int.from_bytes(raw[:4], "little")

    def export_blob(self, blob_type: str) -> tuple[int, bytes | None]:
        needed = wintypes.DWORD()
        status = self.lib.NCryptExportKey(self.key, None, blob_type, None, None, 0, ctypes.byref(needed), 0)
        if status != ERROR_SUCCESS:
            return status, None
        buf = (ctypes.c_ubyte * needed.value)()
        status = self.lib.NCryptExportKey(self.key, None, blob_type, None, buf, needed.value, ctypes.byref(needed), 0)
        if status != ERROR_SUCCESS:
            return status, None
        return status, bytes(buf[:needed.value])

    def close(self) -> None:
        if self.key:
            self.lib.NCryptFreeObject(self.key); self.key = ctypes.c_void_p()
        if self.provider:
            self.lib.NCryptFreeObject(self.provider); self.provider = ctypes.c_void_p()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    preflight = json.loads(Path(args.preflight).read_text(encoding="utf-8"))
    cert_der = base64.b64decode(preflight["certificate_der_b64"], validate=True)
    cert = x509.load_der_x509_certificate(cert_der)
    public = cert.public_key()
    if not isinstance(public, ec.EllipticCurvePublicKey) or not isinstance(public.curve, ec.SECP256R1):
        raise RuntimeError("GW-030 provisioned certificate is not ECDSA P-256")
    spki = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    probe = NCryptProbe(preflight["ksp_name"], preflight["key_name"])
    try:
        algorithm_group = probe.get_wstr(probe.key, "Algorithm Group")
        algorithm_name = probe.get_wstr(probe.key, "Algorithm Name")
        key_length = probe.get_dword(probe.key, "Length")
        export_policy = probe.get_dword(probe.key, "Export Policy")
        key_usage = probe.get_dword(probe.key, "Key Usage")
        key_type = probe.get_dword(probe.key, "Key Type")
        impl_type = probe.get_dword(probe.provider, "Impl Type")
        unique_name = probe.get_wstr(probe.key, "Unique Name")
        status_pub, pub_blob = probe.export_blob("ECCPUBLICBLOB")
        if status_pub != ERROR_SUCCESS or pub_blob is None or len(pub_blob) < 72:
            raise RuntimeError(f"GW-030 CNG public-key export failed: {_status_hex(status_pub)}")
        cb_key = int.from_bytes(pub_blob[4:8], "little")
        x = int.from_bytes(pub_blob[8:8+cb_key], "big")
        y = int.from_bytes(pub_blob[8+cb_key:8+2*cb_key], "big")
        cert_nums = public.public_numbers()
        if x != cert_nums.x or y != cert_nums.y:
            raise RuntimeError("GW-030 CNG key public point differs from certificate public key")
        status_priv, _ = probe.export_blob("ECCPRIVATEBLOB")
        private_export_succeeded = status_priv == ERROR_SUCCESS
    finally:
        probe.close()
    binding = CngProvisionedBinding.model_validate({
        "schema": BINDING_SCHEMA,
        "provider_kind": "windows_cng",
        "provider_id": "gw030.windows_cng_software_ksp_provider.v1",
        "platform": "Windows",
        "ksp_name": preflight["ksp_name"],
        "certificate_store": preflight["certificate_store"],
        "certificate_thumbprint": preflight["certificate_thumbprint"],
        "certificate_subject": preflight["certificate_subject"],
        "certificate_der_b64": preflight["certificate_der_b64"],
        "certificate_sha256": hashlib.sha256(cert_der).hexdigest(),
        "key_name": preflight["key_name"],
        "unique_key_name": unique_name,
        "algorithm_group": algorithm_group,
        "algorithm_name": algorithm_name,
        "key_length_bits": key_length,
        "export_policy_value": export_policy,
        "key_usage_value": key_usage,
        "key_type_value": key_type,
        "provider_impl_type_value": impl_type,
        "public_spki_b64": base64.b64encode(spki).decode("ascii"),
        "public_key_sha256": hashlib.sha256(spki).hexdigest(),
        "non_exportable_policy_observed": export_policy == 0,
        "private_export_attempt_succeeded": private_export_succeeded,
        "private_key_bytes_exported_to_python": False,
        "tpm_backed_claimed": False,
        "hardware_attestation_claimed": False,
    })
    Path(args.output).write_text(json.dumps(binding.model_dump(mode="json", by_alias=True), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "binding_fingerprint": binding.fingerprint,
        "ksp_name": binding.ksp_name,
        "algorithm_group": binding.algorithm_group,
        "algorithm_name": binding.algorithm_name,
        "export_policy_value": binding.export_policy_value,
        "private_export_attempt_succeeded": binding.private_export_attempt_succeeded,
        "public_key_sha256": binding.public_key_sha256,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
