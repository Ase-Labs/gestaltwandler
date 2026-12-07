# Gestaltwandler – GW-030 v0.30.0 (Kandidat)

## Überblick (Deutsch)

- **Was:** Gestaltwandler ist eine Python-Referenzarchitektur für situationsbedingte Problemlösung durch Flexibilität der Software: Statt für jede Situation ein vollständiges Programm vorzuhalten, bildet sie aus einer semantisch beschriebenen Capability-Basis (YAML-Manifeste, kompakte `.gwdna`-Registries) abhängig von Ziel, Situation und Ressourcen die passende Softwaregestalt – mit Fallback, Degradationsstufen, Zustandsmigration, Residenz-/Eviction-Planung und signierten Beobachtungsquellen (siehe `MASTER_PROJECT.md` und `docs/`).
- **Stand:** Dieses Paket ist **GW-030 v0.30.0 – Windows CNG / OS-Protected Signer Provider**, ein Kandidat: Laut `BUILD_INFO.md` ist der Software-Vertrag vollständig, das Windows-CNG-Hardware-Gate steht noch aus und der Stand ist nicht eingefroren. Zuletzt eingefroren ist GW-029 v0.29.1. GW-030 ergänzt jede GW-029-Ed25519-Signatur um eine zusätzliche ECDSA-P-256-Autorisierung über Windows CNG; lokal läuft nur ein Referenz-Emulator, der ausdrücklich kein CNG-Nachweis ist. Das Paket-Gate (`data/windows_cng/test_gate_v0300.json`) meldet 522/522 Tests für Quelle und Wheel, ausgeführt modulweise in frischen Prozessen.
- **Voraussetzungen:** Python ≥ 3.11 mit `pydantic` 2, `PyYAML` 6 und `cryptography` ≥ 45, < 47 (`pyproject.toml`). Für den Referenzmodus und die Tests ist keine besondere Hardware nötig. Die PowerShell-Gates in `tools/` (GW-019, GW-020, GW-023, GW-030) brauchen Windows und prüfen die Hardware-Identität der eingefrorenen Workstation (u. a. NVIDIA-GPUs über `nvidia-smi`); GW-030 legt zusätzlich einen nicht exportierbaren ECDSA-Schlüssel im Microsoft Software Key Storage Provider (`Cert:\CurrentUser\My`) an.
- **Schnellstart:** `python -m pip install -e .`, dann die Tests modulweise ausführen, z. B. `python -m pytest -q tests/test_windows_cng_provider.py`. Referenzlauf von GW-030: `gestaltwandler-windows-cng --output <ziel>.json` (ohne `--output` wird die mitgelieferte Referenz unter `data/windows_cng/` überschrieben).
- **Aufbau:** `src/gestaltwandler/` Code, `config/` Capability-Manifeste und Policies, `data/` Test-Fixtures und eingefrorene Gate-Nachweise (von den Tests nachgeprüft), `docs/` Missions- und Entscheidungsdokumente, `docs/development/` interne Übergabenotizen, `tools/` Windows-Hardware-Gates.
- **Testschlüssel:** Die Ed25519-Schlüssel in `config/source_attestation/reference_signers.yaml` sind öffentlich bekannte Referenz-Testschlüssel (`reference_test_fixture_only`). Sie dienen nur den Tests und dürfen nie für echte Signaturen verwendet werden.
- **Lizenz:** MIT – siehe [`LICENSE`](LICENSE). Nutzung, Änderung und Weitergabe sind frei, auch kommerziell; der Urhebervermerk „Copyright (c) 2026 Ahmet Ase“ muss erhalten bleiben.

---

> Die folgenden Abschnitte sind die unveränderten Release-Notizen aus dem Paket. Sie beschreiben zuerst den eingefrorenen Vorgänger GW-029 v0.29.1; der GW-030-Kandidat steht im letzten Abschnitt.

# GESTALTWANDLER – GW-029 Trust Root Provisioning / External Signer Authority v0.29.1

Status: **FROZEN – CHEF-PLANER**  
Parent: **GW-028 Chef-Planer v0.28.1**

GW-029 moves the GW-028 reference signing operation behind an explicit external signer-provider process while preserving the frozen GW-028 configured trust root and source-verification semantics.

## Frozen reference path

```text
GESTALTWANDLER MAIN PROCESS
  ├─ GW-028 public Trust Root / Policy / Source Plan
  ├─ GW-029 Provider Registry / Provisioning Policy
  └─ no ReferenceSignerStore / no private-key bytes in normal runtime objects
             │
             ▼
EXTERNAL SIGNER PROCESS
  ├─ distinct parent-observed PID
  ├─ distinct instance nonce
  ├─ opens reference private-key fixture itself
  └─ signs exact GW-028 attestation body
             │
             ▼
MAIN verifies Ed25519 against GW-028 SourceTrustAnchorRegistry
             │
             ▼
GW-028 verifies source path + challenge nonce + issuance ledger
             │
             ▼
GW-027 → GW-026 → GW-025 runtime
```

## Chef-Planer v0.29.1 hardening

The candidate v0.29.0 proved the happy-path process boundary. v0.29.1 freezes four additional provenance/lifecycle rules:

1. **Exact process identity binding** — the PID reported by the signer session must equal the PID observed by the parent from `subprocess.Popen`, and both must differ from the main PID.
2. **Serialized and correlated RPC** — the single stdin/stdout transport is protected by a per-provider lock and every response must echo the exact request nonce.
3. **Transactional startup** — spawn + hello + session validation are one transaction; any failure terminates the spawned signer before construction fails.
4. **Semantic receipt replay** — provider sessions bind the exact GW-029 provisioning policy/context; signing-operation receipts can be revalidated against session, provider registry, GW-028 trust root, exact signing body and Ed25519 signature. A self-consistent hash alone is not authority.

Reference policy semantics:

- `external_process_pid_binding = session_reported_pid_equals_parent_observed_spawned_pid_v1`
- `rpc_exchange_semantics = serialized_nonce_correlated_single_stream_v1`
- `startup_failure_semantics = terminate_spawned_signer_fail_closed_v1`
- `signing_receipt_revalidation = session_registry_trust_body_signature_bound_v1`

## Deliberate non-claims

This remains a **process-memory/reference-provider boundary**, not a security boundary. The signer runs under the same OS identity and the fixture key remains readable by same-user code. No privilege separation, security sandbox, Windows CNG isolation, TPM/non-exportable-key semantics, production key protection, hardware attestation, new hard-budget authority, Safety authority, Qualification authority, or numerical RAM-reclamation claim is introduced.

## Frozen identities

- GW-028 Trust Root Registry: `8e2d01b176a1aabcc0db4849d1d58b15de659038ee0ee6637957c350ff16bc64`
- GW-029 Signer Provisioning Policy: `5b333e7030da62b85aeba1d36a105d71373cf1c50736402e5d52ada9582e0698`
- GW-029 Provisioning Authority Context: `4bf36f6679b078ba434bbd79fe5ddb9851ceaac27d679dea2962deb42527f828`
- GW-029 Provider Registry: `9f73edbe528c29619c1bdf388a9edf0cdc1625b14dd6f27889d18eb193ed2d8f`
- Structural Reference: `73ac95bf56c7f0344c0f26236dcb317a90bd101439649c1011c7990ffc6823ce`

## Test gate

```text
482 frozen GW-028 lineage
 20 original GW-029 candidate tests
  5 Chef-Planer process/provenance tests
  1 frozen-reference replay test
──────────────────────────────────────
508 / 508 Source PASSED
```

The final separately installed Wheel gate is recorded in `data/signer_provisioning/test_gate_v0291.json`.

## GW-030 candidate

GW-030 adds an additional Windows CNG ECDSA authorization over every frozen GW-029 Ed25519 signing operation. The local reference emulator is contract-only; real OS-protected/non-exportable claims require the provided Windows hardware gate. See `docs/GW030_WINDOWS_CNG_OS_PROTECTED_SIGNER_PROVIDER.md`.
