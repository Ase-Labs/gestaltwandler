from __future__ import annotations

import base64
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
import yaml

from .capability_package import CapabilityPackage
from .compact_dna import CompactCapabilityRegistry, load_compact_registry, meta_sha256
from .experience import canonical_sha256
from .meta_schema import CapabilityMeta
from .residency import ReclamationReceipt, ResidencyState
from .state_types import CanonicalState, StateContractError, validate_state_payload

PROTOCOL = "gestaltwandler.gw023_worker_protocol.v1"
POLICY_SCHEMA = "gestaltwandler.gw023_physical_eviction_policy.v1"
CHECKPOINT_SCHEMA = "gestaltwandler.gw023_eviction_checkpoint.v1"
EVICTION_SCHEMA = "gestaltwandler.gw023_physical_eviction_receipt.v1"
RELOAD_SCHEMA = "gestaltwandler.gw023_physical_reload_receipt.v1"
REFERENCE_SCHEMA = "gestaltwandler.gw023_physical_eviction_reference.v1"


def _encode(value: object) -> object:
    if isinstance(value, bytes):
        return {"__gw023_type__": "bytes", "base64": base64.b64encode(value).decode("ascii")}
    if isinstance(value, bytearray):
        return {"__gw023_type__": "bytes", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    if isinstance(value, dict):
        return {"__gw023_type__": "mapping", "items": [[str(k), _encode(v)] for k, v in value.items()]}
    if isinstance(value, tuple):
        return {"__gw023_type__": "tuple", "items": [_encode(v) for v in value]}
    if isinstance(value, list):
        return {"__gw023_type__": "list", "items": [_encode(v) for v in value]}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    raise TypeError(f"GW-023 cannot encode {type(value).__name__}")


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
    raise ValueError(f"GW-023 unknown codec type {kind}")


def _artifact_identity(meta: CapabilityMeta) -> dict:
    return {
        "capability_id": meta.id,
        "version": meta.version,
        "code_sha256": meta.code_sha256,
        "meta_sha256": meta_sha256(meta),
    }


def _assert_reclamation_receipt_integrity(receipt: ReclamationReceipt) -> None:
    payload = receipt.to_dict()
    claimed = payload.pop("fingerprint")
    if canonical_sha256(payload) != claimed:
        raise RuntimeError("GW-023 logical reclamation receipt integrity mismatch")


def _assert_physical_eviction_receipt_integrity(receipt: "PhysicalEvictionReceipt") -> None:
    payload = receipt.to_dict()
    claimed = payload.pop("fingerprint")
    if canonical_sha256(payload) != claimed:
        raise RuntimeError("GW-023 physical eviction receipt integrity mismatch")


class PhysicalEvictionPolicy(BaseModel):
    """Process-isolated execution-body lifecycle layered after GW-022 logical reclamation."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)

    schema_id: Literal[POLICY_SCHEMA] = Field(alias="schema")
    policy_id: Literal["gw023.reference_worker_eviction_policy_v1"]
    authority: Literal["execution_body_lifecycle"]
    parent_residency_policy_fingerprint: str
    execution_boundary: Literal["isolated_python_worker_process_v1"]
    physical_eviction_definition: Literal["worker_process_terminated_v1"]
    logical_reclamation_required: Literal[True]
    stateful_checkpoint_required: Literal[True]
    exact_artifact_reload_required: Literal[True]
    graceful_shutdown_timeout_ms: int = Field(ge=100, le=30000)
    worker_request_timeout_ms: int = Field(ge=100, le=30000)
    may_claim_memory_reclaimed_bytes: Literal[False]
    physical_memory_reclamation_verified: Literal[False]
    may_change_hard_feasibility: Literal[False]
    may_change_safety: Literal[False]
    may_change_qualification_authority: Literal[False]
    may_mutate_capability_meta: Literal[False]

    @field_validator("parent_residency_policy_fingerprint")
    @classmethod
    def sha256_hex(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("GW-023 parent policy identity must be SHA-256 hex")
        return value

    @classmethod
    def from_yaml(cls, path: str | Path) -> "PhysicalEvictionPolicy":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json", by_alias=True))


@dataclass(frozen=True, slots=True)
class WorkerIdentity:
    capability_id: str
    version: str
    code_sha256: str
    meta_sha256: str
    pid: int
    worker_nonce: str
    generation: int

    def artifact_dict(self) -> dict:
        return {
            "capability_id": self.capability_id,
            "version": self.version,
            "code_sha256": self.code_sha256,
            "meta_sha256": self.meta_sha256,
        }

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class EvictionCheckpoint:
    capability_id: str
    version: str
    code_sha256: str
    meta_sha256: str
    state_type: str
    state_payload: dict
    state_digest: str
    source_worker_generation: int
    source_worker_nonce: str
    fingerprint: str

    def to_dict(self) -> dict:
        return {"schema": CHECKPOINT_SCHEMA, **asdict(self)}


@dataclass(frozen=True, slots=True)
class PhysicalEvictionReceipt:
    capability_id: str
    policy_fingerprint: str
    logical_reclamation_receipt_fingerprint: str
    registry_sha256: str
    residency_state_before_fingerprint: str
    residency_state_after_fingerprint: str
    worker_before: dict
    checkpoint_fingerprint: str | None
    graceful_shutdown_ack: bool
    forced_termination: bool
    exit_code: int | None
    process_terminated: bool
    execution_body_evicted: bool
    memory_reclaimed_bytes: int | None
    physical_memory_reclamation_verified: bool
    active_worker_after: bool
    underlying_compact_registry_materialized_after: bool
    fingerprint: str

    def to_dict(self) -> dict:
        return {"schema": EVICTION_SCHEMA, **asdict(self)}


@dataclass(frozen=True, slots=True)
class PhysicalReloadReceipt:
    capability_id: str
    policy_fingerprint: str
    prior_eviction_fingerprint: str
    registry_sha256: str
    old_worker: dict
    new_worker: dict
    checkpoint_fingerprint: str | None
    state_restored: bool
    exact_artifact_identity_preserved: bool
    fingerprint: str

    def to_dict(self) -> dict:
        return {"schema": RELOAD_SCHEMA, **asdict(self)}


class _WorkerProcess:
    def __init__(
        self,
        *,
        meta: CapabilityMeta,
        generation: int,
        request_timeout_s: float,
        env: dict[str, str] | None = None,
    ) -> None:
        self.meta = meta
        self.generation = generation
        self.request_timeout_s = request_timeout_s
        # One worker exposes one ordered stdin/stdout RPC stream. Serialize the full
        # request/response exchange so concurrent callers cannot interleave writes or
        # consume each other's responses. This is an execution-lifecycle invariant,
        # not a claim of parallel execution inside one Capability worker.
        self._rpc_lock = threading.RLock()
        self._responses: queue.Queue[str | None] = queue.Queue()
        self._stderr: list[str] = []
        child_env = os.environ.copy()
        if env:
            child_env.update(env)
        self.process = subprocess.Popen(
            [sys.executable, "-u", "-m", "gestaltwandler.eviction_worker"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=child_env,
        )
        threading.Thread(target=self._stdout_reader, daemon=True).start()
        threading.Thread(target=self._stderr_reader, daemon=True).start()
        response = self._rpc(
            "bootstrap",
            meta=meta.model_dump(mode="json"),
            meta_sha256=meta_sha256(meta),
            generation=generation,
        )
        if response.get("event") != "ready":
            self._terminate_now()
            raise RuntimeError("GW-023 worker did not become ready")
        artifact = response.get("artifact")
        expected = _artifact_identity(meta)
        if artifact != expected:
            self._terminate_now()
            raise RuntimeError("GW-023 worker artifact identity mismatch")
        if int(response.get("generation")) != generation:
            self._terminate_now()
            raise RuntimeError("GW-023 worker generation mismatch")
        self.identity = WorkerIdentity(
            **expected,
            pid=int(response["pid"]),
            worker_nonce=str(response["worker_nonce"]),
            generation=generation,
        )
        if self.identity.pid != self.process.pid:
            self._terminate_now()
            raise RuntimeError("GW-023 worker PID identity mismatch")

    def _stdout_reader(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self._responses.put(line)
        self._responses.put(None)

    def _stderr_reader(self) -> None:
        assert self.process.stderr is not None
        for line in self.process.stderr:
            self._stderr.append(line.rstrip())

    def _rpc(self, command: str, **payload: object) -> dict:
        with self._rpc_lock:
            if self.process.poll() is not None:
                raise RuntimeError(f"GW-023 worker already exited with code {self.process.returncode}")
            request_id = f"{time.monotonic_ns():x}-{threading.get_ident():x}"
            message = {"protocol": PROTOCOL, "request_id": request_id, "command": command, **payload}
            assert self.process.stdin is not None
            self.process.stdin.write(json.dumps(message, sort_keys=True, separators=(",", ":")) + "\n")
            self.process.stdin.flush()
            try:
                line = self._responses.get(timeout=self.request_timeout_s)
            except queue.Empty as exc:
                raise TimeoutError(f"GW-023 worker request timed out: {command}") from exc
            if line is None:
                detail = " | ".join(self._stderr[-5:])
                raise RuntimeError(f"GW-023 worker pipe closed during {command}; stderr={detail}")
            response = json.loads(line)
            if response.get("protocol") != PROTOCOL or response.get("request_id") != request_id:
                raise RuntimeError("GW-023 worker response provenance mismatch")
            if not response.get("ok"):
                raise RuntimeError(f"GW-023 worker {response.get('error_type')}: {response.get('error')}")
            return response

    @property
    def alive(self) -> bool:
        return self.process.poll() is None

    def execute(self, payload: object, context: dict) -> object:
        return _decode(self._rpc("execute", payload=_encode(payload), context=_encode(context))["result"])

    def export_raw_state(self) -> dict:
        state = _decode(self._rpc("export_state")["state"])
        if not isinstance(state, dict):
            raise StateContractError("GW-023 worker export_state() must return mapping")
        return state

    def import_raw_state(self, state: dict) -> None:
        self._rpc("import_state", state=_encode(state))

    def ping(self) -> bool:
        return self._rpc("ping").get("event") == "pong"

    def graceful_shutdown(self, timeout_s: float) -> tuple[bool, bool, int | None]:
        ack = False
        forced = False
        try:
            response = self._rpc("shutdown")
            ack = response.get("event") == "shutdown_ack"
        except Exception:
            ack = False
        try:
            self.process.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            forced = True
            self.process.terminate()
            try:
                self.process.wait(timeout=timeout_s)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=timeout_s)
        return ack, forced, self.process.returncode

    def _terminate_now(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=2)


class IsolatedExecutionManager:
    """Owns one isolated execution body per materialized Capability.

    The main process keeps Compact DNA/MetaLayer only. Executable implementation
    imports occur inside workers. Terminating a worker therefore removes that
    execution body without pretending that Python module deletion in the main
    process is a reliable unload primitive.
    """

    def __init__(self, compact: CompactCapabilityRegistry, policy: PhysicalEvictionPolicy) -> None:
        self.compact = compact
        self.policy = PhysicalEvictionPolicy.model_validate(policy.model_dump(mode="json", by_alias=True))
        self._policy_fingerprint = self.policy.fingerprint
        self._workers: dict[str, _WorkerProcess] = {}
        self._generations: dict[str, int] = {}
        self._checkpoints: dict[str, EvictionCheckpoint] = {}
        self._evictions: dict[str, PhysicalEvictionReceipt] = {}

    def _assert_policy_integrity(self) -> None:
        validated = PhysicalEvictionPolicy.model_validate(self.policy.model_dump(mode="json", by_alias=True))
        if validated.fingerprint != self._policy_fingerprint:
            raise RuntimeError("GW-023 physical eviction policy drift")

    @property
    def active_capability_ids(self) -> tuple[str, ...]:
        self._reap_dead()
        return tuple(sorted(self._workers))

    @property
    def active_worker_count(self) -> int:
        return len(self.active_capability_ids)

    def worker_identity(self, capability_id: str) -> WorkerIdentity | None:
        self._reap_dead()
        worker = self._workers.get(capability_id)
        return None if worker is None else worker.identity

    def _reap_dead(self) -> None:
        dead = [cid for cid, worker in self._workers.items() if not worker.alive]
        for cid in dead:
            self._workers.pop(cid, None)

    def _new_worker(self, capability_id: str) -> _WorkerProcess:
        self._assert_policy_integrity()
        meta = self.compact.meta_for(capability_id)
        generation = self._generations.get(capability_id, 0) + 1
        worker = _WorkerProcess(
            meta=meta,
            generation=generation,
            request_timeout_s=self.policy.worker_request_timeout_ms / 1000.0,
        )
        self._generations[capability_id] = generation
        self._workers[capability_id] = worker
        return worker

    def ensure_worker(self, capability_id: str) -> _WorkerProcess:
        self._reap_dead()
        worker = self._workers.get(capability_id)
        if worker is not None:
            return worker
        return self._new_worker(capability_id)

    def execute(self, capability_id: str, payload: object, context: dict) -> object:
        return self.ensure_worker(capability_id).execute(payload, context)

    def execute_active(self, capability_id: str, payload: object, context: dict) -> object:
        """Execute only on an already-active worker. Never auto-create a new body."""
        self._reap_dead()
        worker = self._workers.get(capability_id)
        if worker is None or not worker.alive:
            raise RuntimeError("GW-024 active execution body missing; implicit worker rebirth is forbidden")
        return worker.execute(payload, context)

    def export_active_state(self, capability_id: str) -> CanonicalState:
        """Export state from an already-active worker without auto-materialization."""
        self._reap_dead()
        worker = self._workers.get(capability_id)
        if worker is None or not worker.alive:
            raise RuntimeError("GW-024 cannot export state from a missing execution body")
        meta = self.compact.meta_for(capability_id)
        contract = meta.state
        if contract is None or not contract.exports:
            raise StateContractError(f"GW-024 {capability_id} declares no state export contract")
        if len(contract.exports) != 1:
            raise StateContractError(f"GW-024 ambiguous state export contract for {capability_id}")
        state_type = contract.exports[0]
        payload = worker.export_raw_state()
        validate_state_payload(
            state_type=state_type,
            payload=payload,
            schema=contract.schemas[state_type],
            capability_id=capability_id,
        )
        return CanonicalState(type=state_type, payload=dict(payload), source_capability=capability_id)

    def import_active_state(self, capability_id: str, state: CanonicalState) -> None:
        """Import state into an already-active worker without auto-materialization."""
        self._reap_dead()
        worker = self._workers.get(capability_id)
        if worker is None or not worker.alive:
            raise RuntimeError("GW-024 cannot import state into a missing execution body")
        meta = self.compact.meta_for(capability_id)
        contract = meta.state
        if contract is None or state.type not in contract.imports:
            raise StateContractError(f"GW-024 state type {state.type} not accepted by {capability_id}")
        validate_state_payload(
            state_type=state.type,
            payload=state.payload,
            schema=contract.schemas[state.type],
            capability_id=capability_id,
        )
        worker.import_raw_state(dict(state.payload))

    def export_checkpoint(self, capability_id: str) -> EvictionCheckpoint | None:
        meta = self.compact.meta_for(capability_id)
        contract = meta.state
        if contract is None or not contract.exports:
            return None
        if len(contract.exports) != 1:
            raise StateContractError(f"GW-023 ambiguous state export contract for {capability_id}")
        worker = self._workers.get(capability_id)
        if worker is None or not worker.alive:
            raise RuntimeError("GW-023 cannot checkpoint a non-resident worker")
        state_type = contract.exports[0]
        payload = worker.export_raw_state()
        validate_state_payload(
            state_type=state_type,
            payload=payload,
            schema=contract.schemas[state_type],
            capability_id=capability_id,
        )
        canonical = CanonicalState(type=state_type, payload=dict(payload), source_capability=capability_id)
        artifact = _artifact_identity(meta)
        body = {
            **artifact,
            "state_type": state_type,
            "state_payload": dict(payload),
            "state_digest": canonical.digest(),
            "source_worker_generation": worker.identity.generation,
            "source_worker_nonce": worker.identity.worker_nonce,
        }
        checkpoint = EvictionCheckpoint(**body, fingerprint=canonical_sha256({"schema": CHECKPOINT_SCHEMA, **body}))
        self._checkpoints[capability_id] = checkpoint
        return checkpoint

    def _validate_checkpoint(self, checkpoint: EvictionCheckpoint, meta: CapabilityMeta) -> None:
        payload = checkpoint.to_dict()
        claimed = payload.pop("fingerprint")
        if canonical_sha256(payload) != claimed:
            raise RuntimeError("GW-023 checkpoint integrity mismatch")
        artifact = _artifact_identity(meta)
        if checkpoint.capability_id != artifact["capability_id"] or checkpoint.version != artifact["version"] or checkpoint.code_sha256 != artifact["code_sha256"] or checkpoint.meta_sha256 != artifact["meta_sha256"]:
            raise RuntimeError("GW-023 checkpoint artifact identity mismatch")
        contract = meta.state
        if contract is None or checkpoint.state_type not in contract.imports:
            raise StateContractError("GW-023 checkpoint state type not accepted by current artifact")
        validate_state_payload(
            state_type=checkpoint.state_type,
            payload=checkpoint.state_payload,
            schema=contract.schemas[checkpoint.state_type],
            capability_id=meta.id,
        )
        canonical = CanonicalState(type=checkpoint.state_type, payload=checkpoint.state_payload, source_capability=meta.id)
        if canonical.digest() != checkpoint.state_digest:
            raise RuntimeError("GW-023 checkpoint state digest mismatch")

    def evict_after_logical_reclamation(
        self,
        *,
        capability_id: str,
        logical_receipt: ReclamationReceipt,
        residency: ResidencyState,
        registry_view: "ProcessIsolatedCompactRegistry",
    ) -> PhysicalEvictionReceipt:
        self._assert_policy_integrity()
        _assert_reclamation_receipt_integrity(logical_receipt)
        if logical_receipt.policy_fingerprint != self.policy.parent_residency_policy_fingerprint:
            raise RuntimeError("GW-023 logical reclamation parent policy mismatch")
        if logical_receipt.physical_unload_performed or logical_receipt.memory_reclaimed_bytes is not None:
            raise RuntimeError("GW-023 parent logical reclamation receipt exceeds frozen GW-022 authority")
        if not logical_receipt.logical_reclamation_performed:
            raise RuntimeError("GW-023 physical eviction requires successful logical reclamation")
        if logical_receipt.capability_id != capability_id:
            raise RuntimeError("GW-023 logical reclamation capability mismatch")
        if logical_receipt.registry_sha256 != self.compact.source_registry_sha256:
            raise RuntimeError("GW-023 logical reclamation registry mismatch")
        if capability_id in residency.logical_resident_ids:
            raise RuntimeError("GW-023 cannot physically evict a logically resident capability")
        worker = self._workers.get(capability_id)
        if worker is None or not worker.alive:
            raise RuntimeError("GW-023 no active execution body to evict")
        before = residency.snapshot(registry_view)["fingerprint"]
        if before != logical_receipt.residency_state_after_fingerprint:
            raise RuntimeError("GW-023 residency state drift after logical reclamation")

        checkpoint = self.export_checkpoint(capability_id)
        meta = self.compact.meta_for(capability_id)
        if self.policy.stateful_checkpoint_required and meta.state is not None and meta.state.exports and checkpoint is None:
            raise RuntimeError("GW-023 stateful eviction requires checkpoint")
        worker_before = worker.identity.to_dict()
        ack, forced, exit_code = worker.graceful_shutdown(self.policy.graceful_shutdown_timeout_ms / 1000.0)
        process_terminated = not worker.alive
        if not process_terminated:
            raise RuntimeError("GW-023 worker process survived eviction")
        self._workers.pop(capability_id, None)
        after = residency.snapshot(registry_view)["fingerprint"]
        body = {
            "capability_id": capability_id,
            "policy_fingerprint": self.policy.fingerprint,
            "logical_reclamation_receipt_fingerprint": logical_receipt.fingerprint,
            "registry_sha256": self.compact.source_registry_sha256,
            "residency_state_before_fingerprint": before,
            "residency_state_after_fingerprint": after,
            "worker_before": worker_before,
            "checkpoint_fingerprint": None if checkpoint is None else checkpoint.fingerprint,
            "graceful_shutdown_ack": ack,
            "forced_termination": forced,
            "exit_code": exit_code,
            "process_terminated": process_terminated,
            "execution_body_evicted": process_terminated,
            "memory_reclaimed_bytes": None,
            "physical_memory_reclamation_verified": False,
            "active_worker_after": capability_id in self.active_capability_ids,
            "underlying_compact_registry_materialized_after": capability_id in self.compact.materialized_ids,
        }
        receipt = PhysicalEvictionReceipt(**body, fingerprint=canonical_sha256({"schema": EVICTION_SCHEMA, **body}))
        self._evictions[capability_id] = receipt
        return receipt

    def reload(self, capability_id: str) -> PhysicalReloadReceipt:
        self._assert_policy_integrity()
        if capability_id in self.active_capability_ids:
            raise RuntimeError("GW-023 cannot reload an already active worker")
        prior = self._evictions.get(capability_id)
        if prior is None:
            raise RuntimeError("GW-023 reload requires prior physical eviction receipt")
        _assert_physical_eviction_receipt_integrity(prior)
        if prior.capability_id != capability_id:
            raise RuntimeError("GW-023 prior eviction capability mismatch")
        if prior.policy_fingerprint != self.policy.fingerprint:
            raise RuntimeError("GW-023 prior eviction policy mismatch")
        if prior.registry_sha256 != self.compact.source_registry_sha256:
            raise RuntimeError("GW-023 prior eviction registry mismatch")
        if not prior.process_terminated or not prior.execution_body_evicted or prior.active_worker_after:
            raise RuntimeError("GW-023 prior eviction did not prove an inactive terminated execution body")
        checkpoint = self._checkpoints.get(capability_id)
        meta = self.compact.meta_for(capability_id)
        if checkpoint is not None:
            self._validate_checkpoint(checkpoint, meta)
            if prior.checkpoint_fingerprint != checkpoint.fingerprint:
                raise RuntimeError("GW-023 prior eviction/checkpoint binding mismatch")
        elif prior.checkpoint_fingerprint is not None:
            raise RuntimeError("GW-023 prior eviction references a missing checkpoint")
        elif self.policy.stateful_checkpoint_required and meta.state is not None and meta.state.imports:
            raise RuntimeError("GW-023 stateful reload requires exact checkpoint")
        worker = self._new_worker(capability_id)
        restored = False
        if checkpoint is not None:
            worker.import_raw_state(checkpoint.state_payload)
            restored = True
        old_worker = prior.worker_before
        new_worker = worker.identity.to_dict()
        exact_artifact = all(old_worker[key] == new_worker[key] for key in ("capability_id", "version", "code_sha256", "meta_sha256"))
        if not exact_artifact:
            worker._terminate_now()
            self._workers.pop(capability_id, None)
            raise RuntimeError("GW-023 reload artifact identity drift")
        if old_worker["worker_nonce"] == new_worker["worker_nonce"] or old_worker["pid"] == new_worker["pid"]:
            # PID reuse is theoretically possible after enough churn, but immediate reload in the
            # reference path must produce a genuinely distinct body. Treat equality fail-closed.
            worker._terminate_now()
            self._workers.pop(capability_id, None)
            raise RuntimeError("GW-023 reload did not create a distinct execution body")
        body = {
            "capability_id": capability_id,
            "policy_fingerprint": self.policy.fingerprint,
            "prior_eviction_fingerprint": prior.fingerprint,
            "registry_sha256": self.compact.source_registry_sha256,
            "old_worker": old_worker,
            "new_worker": new_worker,
            "checkpoint_fingerprint": None if checkpoint is None else checkpoint.fingerprint,
            "state_restored": restored,
            "exact_artifact_identity_preserved": exact_artifact,
        }
        return PhysicalReloadReceipt(**body, fingerprint=canonical_sha256({"schema": RELOAD_SCHEMA, **body}))

    def shutdown_all(self) -> None:
        for capability_id, worker in list(self._workers.items()):
            try:
                worker.graceful_shutdown(self.policy.graceful_shutdown_timeout_ms / 1000.0)
            finally:
                self._workers.pop(capability_id, None)


class _IsolatedImplementationProxy:
    __slots__ = ("_manager", "_capability_id")

    def __init__(self, manager: IsolatedExecutionManager, capability_id: str) -> None:
        self._manager = manager
        self._capability_id = capability_id

    def __call__(self, payload: object, context: dict) -> object:
        return self._manager.execute(self._capability_id, payload, context)

    def export_state(self) -> dict:
        worker = self._manager.ensure_worker(self._capability_id)
        return worker.export_raw_state()

    def import_state(self, state: dict) -> None:
        worker = self._manager.ensure_worker(self._capability_id)
        worker.import_raw_state(state)


class ProcessIsolatedCompactRegistry:
    """Compact Registry view whose materialized body is the active worker set.

    Resolver/Composer/CapabilityPackage contracts stay unchanged. Metadata lookup is
    delegated to the frozen Compact DNA. Executable code is never imported through
    the underlying CompactCapabilityRegistry in the main process.
    """

    def __init__(self, compact: CompactCapabilityRegistry, manager: IsolatedExecutionManager) -> None:
        if manager.compact is not compact:
            raise ValueError("GW-023 registry/manager Compact DNA instance mismatch")
        self.compact = compact
        self.manager = manager
        self._packages: dict[str, CapabilityPackage] = {}

    @classmethod
    def from_file(cls, path: str | Path, policy: PhysicalEvictionPolicy) -> "ProcessIsolatedCompactRegistry":
        compact = load_compact_registry(path)
        manager = IsolatedExecutionManager(compact, policy)
        return cls(compact, manager)

    @property
    def source_registry_sha256(self) -> str:
        return self.compact.source_registry_sha256

    @property
    def fingerprint(self) -> str:
        return self.compact.fingerprint

    @property
    def capability_count(self) -> int:
        return self.compact.capability_count

    @property
    def materialized_ids(self) -> tuple[str, ...]:
        return self.manager.active_capability_ids

    @property
    def materialized_count(self) -> int:
        return len(self.materialized_ids)

    def meta_for(self, capability_id: str) -> CapabilityMeta:
        return self.compact.meta_for(capability_id)

    def get(self, capability_id: str) -> CapabilityPackage:
        if capability_id not in self._packages:
            meta = self.compact.meta_for(capability_id)
            self._packages[capability_id] = CapabilityPackage(meta=meta, execute=_IsolatedImplementationProxy(self.manager, capability_id))
        return self._packages[capability_id]

    def providers_for(self, requirement: str) -> list[CapabilityPackage]:
        # Use the frozen compact registry's provider index through its deferred packages,
        # but rebuild packages with the isolated execution proxy. This remains metadata-only.
        ids = [pkg.meta.id for pkg in self.compact.providers_for(requirement)]
        return [self.get(cid) for cid in ids]

    def all(self) -> list[CapabilityPackage]:
        return [self.get(pkg.meta.id) for pkg in self.compact.all()]

def observe_process_working_set_bytes(pid: int) -> int | None:
    """Best-effort process Working Set/RSS observation for evidence only.

    Windows opens the exact PID and uses K32GetProcessMemoryInfo with a psapi
    fallback and explicit Win64 signatures. POSIX/Linux uses /proc statm.
    A missing process returns None. The value is never interpreted as reclaimed bytes.
    """
    if pid <= 0:
        raise ValueError("PID must be positive")
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            PROCESS_QUERY_INFORMATION = 0x0400
            PROCESS_VM_READ = 0x0010

            class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                    ("PrivateUsage", ctypes.c_size_t),
                ]

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
            kernel32.CloseHandle.restype = wintypes.BOOL
            handle = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
            if not handle:
                return None
            try:
                probes = []
                try:
                    probes.append(kernel32.K32GetProcessMemoryInfo)
                except AttributeError:
                    pass
                try:
                    psapi = ctypes.WinDLL("psapi", use_last_error=True)
                    probes.append(psapi.GetProcessMemoryInfo)
                except (AttributeError, OSError):
                    pass
                for get_memory_info in probes:
                    get_memory_info.argtypes = [
                        wintypes.HANDLE,
                        ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX),
                        wintypes.DWORD,
                    ]
                    get_memory_info.restype = wintypes.BOOL
                    counters = PROCESS_MEMORY_COUNTERS_EX()
                    counters.cb = ctypes.sizeof(counters)
                    if get_memory_info(handle, ctypes.byref(counters), counters.cb):
                        return int(counters.WorkingSetSize)
                return None
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return None

    statm = Path(f"/proc/{pid}/statm")
    if not statm.exists():
        return None
    try:
        resident_pages = int(statm.read_text(encoding="ascii").split()[1])
        return resident_pages * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, IndexError):
        return None


def structural_reference_projection(result: dict) -> dict:
    """Remove run-specific PID/nonce/timing evidence while preserving architecture semantics."""
    eviction = result["physical_eviction"]
    reload = result["reload"]
    before_worker = eviction["worker_before"]
    new_worker = reload["new_worker"]
    return {
        "schema": "gestaltwandler.gw023_structural_reference.v1",
        "policy_fingerprint": result["policy_fingerprint"],
        "registry_sha256": result["registry_sha256"],
        "selected_capability": result["selected_capability"],
        "main_target_module_loaded_before": result["main_process"]["target_module_loaded_before"],
        "main_target_module_loaded_after": result["main_process"]["target_module_loaded_after"],
        "underlying_compact_materialized_ids_after": result["main_process"]["underlying_compact_materialized_ids_after"],
        "artifact_before": {k: before_worker[k] for k in ("capability_id", "version", "code_sha256", "meta_sha256")},
        "artifact_after": {k: new_worker[k] for k in ("capability_id", "version", "code_sha256", "meta_sha256")},
        "worker_generation_before": before_worker["generation"],
        "worker_generation_after": new_worker["generation"],
        "logical_reclamation_performed": result["logical_reclamation"]["logical_reclamation_performed"],
        "gw022_physical_unload_performed": result["logical_reclamation"]["physical_unload_performed"],
        "execution_body_evicted": eviction["execution_body_evicted"],
        "process_terminated": eviction["process_terminated"],
        "memory_reclaimed_bytes": eviction["memory_reclaimed_bytes"],
        "physical_memory_reclamation_verified": eviction["physical_memory_reclamation_verified"],
        "checkpoint_state_type": result["checkpoint"]["state_type"],
        "checkpoint_state_digest": result["checkpoint"]["state_digest"],
        "reload_state_restored": reload["state_restored"],
        "reload_exact_artifact_identity_preserved": reload["exact_artifact_identity_preserved"],
        "first_execution_cycles_completed": result["first_execution"]["cycles_completed"],
        "second_execution_cycles_completed": result["second_execution"]["cycles_completed"],
        "first_execution_bytes_processed": result["first_execution"]["bytes_processed"],
        "second_execution_bytes_processed": result["second_execution"]["bytes_processed"],
        "state_continued_after_reload": result["state_continued_after_reload"],
    }
