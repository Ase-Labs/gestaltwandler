from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import warnings
from typing import Literal, Protocol

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .capability_gap import CapabilityGapAnalysis, CapabilityGapDetector, RequirementCatalogSpec
from .capability_package import CapabilityPackage
from .capability_registry import CapabilityRegistry
from .goal_model import GoalModel
from .genesis import GenesisCandidate, GenesisQualifier, GenesisSpecification, GenesisWorkOrder
from .situation_model import SituationModel

# Pydantic v2 retains a deprecated BaseModel.schema() method; our wire contracts
# intentionally use the literal JSON/YAML field name "schema" for lineage consistency.
warnings.filterwarnings(
    "ignore",
    message=r'Field name "schema" in .* shadows an attribute in parent "BaseModel"',
    category=UserWarning,
)


class QualificationAuthorityError(RuntimeError):
    """Base error for GW-011 qualification-authority contract violations."""


class QualificationTrustError(QualificationAuthorityError):
    """Evidence/grant/policy cannot be trusted under the current authority root."""


class QualificationExpiredError(QualificationAuthorityError):
    """The authoritative qualification grant is outside its validity window."""


class QualificationRevokedError(QualificationAuthorityError):
    """The authoritative qualification grant has been revoked."""


TrustLevel = Literal["resolver_authoritative"]


def _canonical_sha256(payload: object) -> str:
    raw = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _meta_sha256(package: CapabilityPackage) -> str:
    return _canonical_sha256(package.meta.model_dump(mode="json"))


def _parse_dt(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    else:
        normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
        parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        raise QualificationAuthorityError("qualification authority timestamps must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class AuthorityClock(Protocol):
    """Trusted time source used by authority decisions and qualification issuance."""

    def now(self) -> datetime:
        ...


class SystemAuthorityClock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class FixedAuthorityClock:
    """Deterministic trusted clock for reproducible tests/build evidence only."""

    def __init__(self, value: str | datetime):
        self._value = _parse_dt(value)

    def now(self) -> datetime:
        return self._value


class QualificationScope(BaseModel):
    """Explicit scope in which qualification claims may be consumed."""

    model_config = ConfigDict(extra="forbid")

    workload_class: str = Field(min_length=1)
    environment_class: str = Field(min_length=1)

    @property
    def sha256(self) -> str:
        return _canonical_sha256(self.model_dump(mode="json"))


class TrustedQualificationBinding(BaseModel):
    """One exact suite+policy+profile trust binding with an explicit claim scope.

    Separate allow-lists would create an unintended Cartesian product. GW-011.1
    therefore trusts only exact tuples.
    """

    model_config = ConfigDict(extra="forbid")

    qualification_suite_sha256: str
    qualification_policy_sha256: str
    execution_profile: str = Field(min_length=1)
    scope: QualificationScope

    @field_validator("qualification_suite_sha256", "qualification_policy_sha256")
    @classmethod
    def valid_hash(cls, value: str) -> str:
        value = value.lower()
        if len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
            raise ValueError("trusted qualification hashes must be SHA-256 hex")
        return value

    @property
    def fingerprint(self) -> str:
        return _canonical_sha256(self.model_dump(mode="json"))


class QualificationAuthorityPolicy(BaseModel):
    """Trusted local policy root for GW-011 resolver authority.

    The policy does not claim public-key trust. It is an explicitly trusted local
    configuration artifact. A grant is authoritative only if it is bound to the
    exact canonical policy hash and satisfies every rule below.
    """

    model_config = ConfigDict(extra="forbid")

    schema: Literal["gestaltwandler.qualification_authority_policy.v2"]
    authority_id: str = Field(min_length=1)
    trust_level: TrustLevel = "resolver_authoritative"
    accepted_evidence_schema: Literal["gestaltwandler.genesis_qualification.v2"]
    trusted_evidence_bindings: list[TrustedQualificationBinding] = Field(min_length=1)
    allowed_claims: list[Literal["offline", "cpu_only", "quality_min"]] = Field(min_length=1)
    min_samples: int = Field(ge=1)
    require_process_isolation: bool = True
    require_output_contract: bool = True
    max_validity_days: int = Field(ge=1, le=3650)
    requalification_required_after_expiry: bool = True

    @field_validator("allowed_claims")
    @classmethod
    def unique_strings(cls, values: list[str]) -> list[str]:
        if len(values) != len(set(values)):
            raise ValueError("qualification authority list entries must be unique")
        return values

    @model_validator(mode="after")
    def unique_bindings(self) -> "QualificationAuthorityPolicy":
        fingerprints = [binding.fingerprint for binding in self.trusted_evidence_bindings]
        if len(fingerprints) != len(set(fingerprints)):
            raise ValueError("trusted qualification bindings must be unique")
        return self

    def binding_for(
        self,
        *,
        qualification_suite_sha256: str,
        qualification_policy_sha256: str,
        execution_profile: str,
    ) -> TrustedQualificationBinding | None:
        matches = [
            binding
            for binding in self.trusted_evidence_bindings
            if binding.qualification_suite_sha256 == qualification_suite_sha256
            and binding.qualification_policy_sha256 == qualification_policy_sha256
            and binding.execution_profile == execution_profile
        ]
        if not matches:
            return None
        return matches[0]

    @property
    def sha256(self) -> str:
        return _canonical_sha256(self.model_dump(mode="json"))

    @classmethod
    def from_yaml(cls, path: str | Path) -> "QualificationAuthorityPolicy":
        with Path(path).open("r", encoding="utf-8") as handle:
            return cls.model_validate(yaml.safe_load(handle))


class QualificationEvidenceEnvelope(BaseModel):
    """Validated on-disk representation of frozen GW-009 Evidence v2."""

    model_config = ConfigDict(extra="forbid")

    schema: Literal["gestaltwandler.genesis_qualification.v2"]
    candidate_capability_id: str
    specification_fingerprint: str
    source_sha256: str
    callable_sha256: str
    manifest_sha256: str
    qualification_suite_sha256: str
    qualification_policy_sha256: str
    execution_profile: str
    process_isolation: bool
    offline_constraint_verified: bool
    cpu_only_constraint_verified: bool
    samples: int
    correct: int
    measured_quality: float
    required_quality: float | None
    output_contract_passed: bool
    fingerprint: str

    @model_validator(mode="after")
    def verify_fingerprint(self) -> "QualificationEvidenceEnvelope":
        payload = self.model_dump(mode="json")
        claimed = payload.pop("fingerprint")
        if _canonical_sha256(payload) != claimed:
            raise ValueError("Qualification Evidence fingerprint mismatch")
        return self

    @classmethod
    def from_json(cls, path: str | Path) -> "QualificationEvidenceEnvelope":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))




class QualificationRunObservation(BaseModel):
    """Fresh execution witness layered over reproducible GW-009 Evidence v2.

    Evidence v2 can intentionally reproduce the same fingerprint on a later run.
    This observation proves *when* an authority-side re-execution happened, so an
    expired grant cannot be renewed merely by changing dates around old evidence.
    """

    model_config = ConfigDict(extra="forbid")

    schema: Literal["gestaltwandler.qualification_run_observation.v2"]
    run_id: str = Field(min_length=1)
    performed_at: str
    candidate_capability_id: str
    code_sha256: str
    meta_sha256: str
    evidence_fingerprint: str
    qualification_suite_sha256: str
    qualification_policy_sha256: str
    execution_profile: str
    fingerprint: str = ""

    @model_validator(mode="after")
    def validate_observation(self) -> "QualificationRunObservation":
        _parse_dt(self.performed_at)
        if self.fingerprint:
            payload = self.model_dump(mode="json")
            claimed = payload.pop("fingerprint")
            if _canonical_sha256(payload) != claimed:
                raise ValueError("Qualification Run Observation fingerprint mismatch")
        return self

    def payload_without_fingerprint(self) -> dict:
        payload = self.model_dump(mode="json")
        payload.pop("fingerprint", None)
        return payload

    def verified(self) -> "QualificationRunObservation":
        if _canonical_sha256(self.payload_without_fingerprint()) != self.fingerprint:
            raise QualificationTrustError("Qualification Run Observation fingerprint mismatch")
        return self

    @classmethod
    def from_json(cls, path: str | Path) -> "QualificationRunObservation":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


class QualificationAuthorityRequalifier:
    """Re-run the frozen GW-009 qualifier under a trusted authority clock.

    ``performed_at`` is intentionally not caller-controlled. The timestamp is
    captured from the authority clock only after the qualifier has actually run.
    """

    SCHEMA = "gestaltwandler.qualification_run_observation.v2"

    def __init__(self, clock: AuthorityClock | None = None):
        self.clock = clock or SystemAuthorityClock()

    def observe(
        self,
        *,
        package: CapabilityPackage,
        specification_path: str | Path,
        work_order_path: str | Path,
        source_path: str | Path,
        manifest_path: str | Path,
        run_id: str,
    ) -> tuple[QualificationEvidenceEnvelope, QualificationRunObservation]:
        spec_raw = json.loads(Path(specification_path).read_text(encoding="utf-8"))
        order_raw = json.loads(Path(work_order_path).read_text(encoding="utf-8"))
        for key in ("provides", "requires", "input_ports", "output_ports"):
            spec_raw[key] = tuple(spec_raw.get(key, ()))
        order_raw["hard_invariants"] = tuple(order_raw.get("hard_invariants", ()))
        specification = GenesisSpecification(**spec_raw)
        work_order = GenesisWorkOrder(**order_raw)
        candidate = GenesisCandidate(
            specification=specification,
            work_order=work_order,
            source_path=Path(source_path).resolve(),
            manifest_path=Path(manifest_path).resolve(),
            source_sha256=_file_sha256(source_path),
            callable_sha256=package.meta.code_sha256,
            manifest_sha256=_file_sha256(manifest_path),
            package=package,
            qualification=None,
        )
        qualified = GenesisQualifier().qualify(candidate)
        evidence = QualificationEvidenceEnvelope.model_validate(qualified.qualification.to_dict())
        observation = QualificationRunObservation(
            schema=self.SCHEMA,
            run_id=run_id,
            performed_at=_iso_z(self.clock.now()),
            candidate_capability_id=package.meta.id,
            code_sha256=package.meta.code_sha256,
            meta_sha256=_meta_sha256(package),
            evidence_fingerprint=evidence.fingerprint,
            qualification_suite_sha256=evidence.qualification_suite_sha256,
            qualification_policy_sha256=evidence.qualification_policy_sha256,
            execution_profile=evidence.execution_profile,
        )
        observation = observation.model_copy(
            update={"fingerprint": _canonical_sha256(observation.payload_without_fingerprint())}
        )
        return evidence, observation


class AssimilationReceiptEnvelope(BaseModel):
    """Validated frozen GW-009 assimilation receipt used for provenance binding."""

    model_config = ConfigDict(extra="forbid")

    schema: Literal["gestaltwandler.assimilation_receipt.v1"]
    source_gap_fingerprint: str
    specification_fingerprint: str
    qualification_fingerprint: str
    capability_id: str
    capability_version: str
    code_sha256: str
    meta_sha256: str
    registry_before_sha256: str
    registry_after_sha256: str
    original_gap_closed: bool
    post_analysis_status: str
    post_analysis_gap_reason: str | None
    fingerprint: str

    @model_validator(mode="after")
    def verify_fingerprint(self) -> "AssimilationReceiptEnvelope":
        payload = self.model_dump(mode="json")
        claimed = payload.pop("fingerprint")
        if _canonical_sha256(payload) != claimed:
            raise ValueError("Assimilation Receipt fingerprint mismatch")
        return self

    @classmethod
    def from_json(cls, path: str | Path) -> "AssimilationReceiptEnvelope":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


class QualificationClaims(BaseModel):
    """Exact claims GW-011 permits a resolver to consume."""

    model_config = ConfigDict(extra="forbid")

    offline_verified: bool
    cpu_only_verified: bool
    measured_quality: float = Field(ge=0.0, le=1.0)
    required_quality_at_qualification: float | None = Field(default=None, ge=0.0, le=1.0)
    samples: int = Field(ge=1)
    output_contract_passed: bool


class QualificationAuthorityGrant(BaseModel):
    """Resolver-authoritative attestation derived from exact GW-009 evidence.

    The grant is valid only when loaded from the explicitly trusted authority
    store, under the exact current policy, inside its validity interval, for the
    exact capability code+MetaLayer identity, and when not revoked.
    """

    model_config = ConfigDict(extra="forbid")

    schema: Literal["gestaltwandler.qualification_authority_grant.v2"]
    authority_id: str
    authority_policy_sha256: str
    trust_level: TrustLevel
    capability_id: str
    capability_version: str
    code_sha256: str
    meta_sha256: str
    qualification_fingerprint: str
    qualification_run_fingerprint: str
    qualification_observed_at: str
    assimilation_receipt_fingerprint: str
    qualification_suite_sha256: str
    qualification_policy_sha256: str
    execution_profile: str
    qualification_scope: QualificationScope
    claims: QualificationClaims
    issued_at: str
    not_before: str
    not_after: str
    revocation_id: str
    fingerprint: str = ""

    @model_validator(mode="after")
    def temporal_order(self) -> "QualificationAuthorityGrant":
        issued = _parse_dt(self.issued_at)
        start = _parse_dt(self.not_before)
        end = _parse_dt(self.not_after)
        if end <= start:
            raise ValueError("qualification grant not_after must be after not_before")
        if issued < start or issued >= end:
            raise ValueError("qualification grant issued_at must lie inside validity window")
        return self

    def payload_without_fingerprint(self) -> dict:
        payload = self.model_dump(mode="json")
        payload.pop("fingerprint", None)
        return payload

    def verified(self) -> "QualificationAuthorityGrant":
        if _canonical_sha256(self.payload_without_fingerprint()) != self.fingerprint:
            raise QualificationTrustError("Qualification Authority Grant fingerprint mismatch")
        return self


class QualificationAuthorityStore(BaseModel):
    """Trusted local store of explicitly admitted resolver-authority grants."""

    model_config = ConfigDict(extra="forbid")

    schema: Literal["gestaltwandler.qualification_authority_store.v1"]
    grants: list[QualificationAuthorityGrant] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_grants(self) -> "QualificationAuthorityStore":
        ids = [grant.fingerprint for grant in self.grants]
        if len(ids) != len(set(ids)):
            raise ValueError("qualification authority grants must be unique")
        for grant in self.grants:
            grant.verified()
        return self

    @property
    def sha256(self) -> str:
        return _canonical_sha256(self.model_dump(mode="json"))

    def grants_for(self, capability_id: str) -> tuple[QualificationAuthorityGrant, ...]:
        return tuple(grant for grant in self.grants if grant.capability_id == capability_id)

    @classmethod
    def from_json(cls, path: str | Path) -> "QualificationAuthorityStore":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


class QualificationRevocationRegistry(BaseModel):
    """Explicit revocation list. Revocation dominates validity and trust."""

    model_config = ConfigDict(extra="forbid")

    schema: Literal["gestaltwandler.qualification_revocations.v1"]
    revoked_grant_fingerprints: list[str] = Field(default_factory=list)
    revoked_revocation_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_entries(self) -> "QualificationRevocationRegistry":
        if len(self.revoked_grant_fingerprints) != len(set(self.revoked_grant_fingerprints)):
            raise ValueError("revoked grant fingerprints must be unique")
        if len(self.revoked_revocation_ids) != len(set(self.revoked_revocation_ids)):
            raise ValueError("revoked revocation ids must be unique")
        return self

    @property
    def sha256(self) -> str:
        return _canonical_sha256(self.model_dump(mode="json"))

    def is_revoked(self, grant: QualificationAuthorityGrant) -> bool:
        return (
            grant.fingerprint in self.revoked_grant_fingerprints
            or grant.revocation_id in self.revoked_revocation_ids
        )

    @classmethod
    def from_json(cls, path: str | Path) -> "QualificationRevocationRegistry":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))


class QualificationEvaluationContext(BaseModel):
    """Explicit non-temporal resolver context.

    Authority time is deliberately *not* caller-controlled; it comes from the
    resolver's trusted clock. Scope remains explicit so a qualification claim
    cannot silently generalize to another workload/environment class.
    """

    model_config = ConfigDict(extra="forbid")

    schema: Literal["gestaltwandler.qualification_evaluation_context.v2"] = (
        "gestaltwandler.qualification_evaluation_context.v2"
    )
    execution_profile: str
    qualification_scope: QualificationScope

    @property
    def sha256(self) -> str:
        return _canonical_sha256(self.model_dump(mode="json"))


class QualificationAuthorityIssuer:
    """Issue authority only from a requalification executed inside this authority path.

    The caller cannot provide ``performed_at`` or ``issued_at`` and cannot pass a
    pre-fabricated Observation. The issuer reruns GW-009 qualification itself under
    the same trusted clock used for issuance, then binds the resulting Evidence and
    Observation into the grant.
    """

    SCHEMA = "gestaltwandler.qualification_authority_grant.v2"

    def __init__(self, clock: AuthorityClock | None = None):
        self.clock = clock or SystemAuthorityClock()

    def issue(
        self,
        *,
        policy: QualificationAuthorityPolicy,
        receipt: AssimilationReceiptEnvelope,
        package: CapabilityPackage,
        specification_path: str | Path,
        work_order_path: str | Path,
        source_path: str | Path,
        manifest_path: str | Path,
        validity_days: int,
        revocation_id: str,
        run_id: str,
    ) -> QualificationAuthorityGrant:
        if validity_days < 1 or validity_days > policy.max_validity_days:
            raise QualificationTrustError("Grant validity exceeds authority policy maximum")
        if not revocation_id.strip():
            raise QualificationTrustError("Grant requires non-empty revocation_id")

        requalifier = QualificationAuthorityRequalifier(clock=self.clock)
        evidence, observation = requalifier.observe(
            package=package,
            specification_path=specification_path,
            work_order_path=work_order_path,
            source_path=source_path,
            manifest_path=manifest_path,
            run_id=run_id,
        )
        observation.verified()

        binding = policy.binding_for(
            qualification_suite_sha256=evidence.qualification_suite_sha256,
            qualification_policy_sha256=evidence.qualification_policy_sha256,
            execution_profile=evidence.execution_profile,
        )
        if binding is None:
            raise QualificationTrustError(
                "Evidence suite/policy/profile tuple is not trusted by authority policy"
            )
        if evidence.schema != policy.accepted_evidence_schema:
            raise QualificationTrustError("Evidence schema is not trusted by authority policy")
        if evidence.samples < policy.min_samples:
            raise QualificationTrustError("Qualification sample count is below authority policy minimum")
        if policy.require_process_isolation and not evidence.process_isolation:
            raise QualificationTrustError("Qualification process isolation is required")
        if policy.require_output_contract and not evidence.output_contract_passed:
            raise QualificationTrustError("Qualification output contract proof is required")

        if observation.evidence_fingerprint != evidence.fingerprint:
            raise QualificationTrustError("Qualification Run Observation points to different Evidence v2")
        if observation.candidate_capability_id != package.meta.id:
            raise QualificationTrustError("Qualification Run Observation belongs to another capability")
        if observation.code_sha256 != package.meta.code_sha256 or observation.meta_sha256 != _meta_sha256(package):
            raise QualificationTrustError("Qualification Run Observation artifact identity is stale")

        # The assimilation receipt is provenance, not decorative history. Authority
        # may only close the exact post-Genesis qualification gap that remained.
        if not receipt.original_gap_closed:
            raise QualificationTrustError("Assimilation receipt did not close the original no_provider gap")
        if receipt.post_analysis_status != "gap" or receipt.post_analysis_gap_reason != "constraints_unverified":
            raise QualificationTrustError(
                "Authority issuance requires the assimilated capability to end specifically at constraints_unverified"
            )
        if receipt.qualification_fingerprint != evidence.fingerprint:
            raise QualificationTrustError("Assimilation receipt points to different qualification evidence")
        if receipt.capability_id != package.meta.id or evidence.candidate_capability_id != package.meta.id:
            raise QualificationTrustError("Capability identity differs across evidence/receipt/Registry")
        if receipt.capability_version != package.meta.version:
            raise QualificationTrustError("Capability version differs from assimilation receipt")
        if receipt.code_sha256 != package.meta.code_sha256:
            raise QualificationTrustError("Capability code identity differs from assimilation receipt")
        if receipt.meta_sha256 != _meta_sha256(package):
            raise QualificationTrustError("Capability MetaLayer identity differs from assimilation receipt")
        if evidence.callable_sha256 != package.meta.code_sha256:
            raise QualificationTrustError("Qualification callable hash differs from registered Capability code")
        if _file_sha256(source_path) != evidence.source_sha256:
            raise QualificationTrustError("Qualification source artifact no longer matches Evidence v2")
        if _file_sha256(manifest_path) != evidence.manifest_sha256:
            raise QualificationTrustError("Qualification manifest artifact no longer matches Evidence v2")

        issued = self.clock.now()
        start = issued
        end = issued + timedelta(days=validity_days)

        claims = QualificationClaims(
            offline_verified=evidence.offline_constraint_verified,
            cpu_only_verified=evidence.cpu_only_constraint_verified,
            measured_quality=evidence.measured_quality,
            required_quality_at_qualification=evidence.required_quality,
            samples=evidence.samples,
            output_contract_passed=evidence.output_contract_passed,
        )
        grant = QualificationAuthorityGrant(
            schema=self.SCHEMA,
            authority_id=policy.authority_id,
            authority_policy_sha256=policy.sha256,
            trust_level=policy.trust_level,
            capability_id=package.meta.id,
            capability_version=package.meta.version,
            code_sha256=package.meta.code_sha256,
            meta_sha256=_meta_sha256(package),
            qualification_fingerprint=evidence.fingerprint,
            qualification_run_fingerprint=observation.fingerprint,
            qualification_observed_at=observation.performed_at,
            assimilation_receipt_fingerprint=receipt.fingerprint,
            qualification_suite_sha256=evidence.qualification_suite_sha256,
            qualification_policy_sha256=evidence.qualification_policy_sha256,
            execution_profile=evidence.execution_profile,
            qualification_scope=binding.scope,
            claims=claims,
            issued_at=_iso_z(issued),
            not_before=_iso_z(start),
            not_after=_iso_z(end),
            revocation_id=revocation_id,
        )
        return grant.model_copy(
            update={"fingerprint": _canonical_sha256(grant.payload_without_fingerprint())}
        )


@dataclass(frozen=True, slots=True)
class AuthorityCandidateDecision:
    capability_id: str
    authorized: bool
    grant_fingerprint: str | None
    reasons: tuple[str, ...] = ()
    requalification_required: bool = False


@dataclass(frozen=True, slots=True)
class AuthoritySatisfiedRequirement:
    requirement_id: str
    compatible_capabilities: tuple[str, ...]
    grant_fingerprints: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AuthorityUnresolvedGap:
    requirement_id: str
    base_reason: str
    candidate_decisions: tuple[AuthorityCandidateDecision, ...]


@dataclass(frozen=True, slots=True)
class QualificationAuthorityAnalysis:
    """GW-011 overlay: frozen GW-008 proof + trusted qualification authority."""

    schema: str
    base_gap_fingerprint: str
    goal_sha256: str
    registry_sha256: str
    requirement_catalog_sha256: str
    authority_policy_sha256: str
    authority_store_sha256: str
    revocation_registry_sha256: str
    evaluation_context: dict
    satisfied: tuple[AuthoritySatisfiedRequirement, ...]
    unresolved_gaps: tuple[AuthorityUnresolvedGap, ...]
    fingerprint: str = field(default="")

    @property
    def status(self) -> Literal["satisfied", "gap"]:
        return "gap" if self.unresolved_gaps else "satisfied"

    def payload_without_fingerprint(self) -> dict:
        payload = asdict(self)
        payload.pop("fingerprint", None)
        payload["status"] = self.status
        return payload

    def to_dict(self) -> dict:
        payload = asdict(self)
        payload["status"] = self.status
        return payload


class QualificationAuthorityResolver:
    """Resolve only frozen GW-008 qualification gaps using explicit trusted grants.

    This is intentionally an overlay. The frozen GW-008 detector still reports
    ``constraints_unverified`` on its own; GW-011 supplies the missing bounded
    authority contract rather than rewriting historical MetaLayer semantics.
    """

    SCHEMA = "gestaltwandler.qualification_authority_analysis.v2"

    def __init__(self, clock: AuthorityClock | None = None):
        self.clock = clock or SystemAuthorityClock()

    def _evaluate_grant(
        self,
        *,
        package: CapabilityPackage,
        constraints: dict,
        grant: QualificationAuthorityGrant,
        policy: QualificationAuthorityPolicy,
        revocations: QualificationRevocationRegistry,
        context: QualificationEvaluationContext,
        now: datetime,
    ) -> AuthorityCandidateDecision:
        reasons: list[str] = []
        requalification_required = False
        try:
            grant.verified()
        except QualificationTrustError as exc:
            return AuthorityCandidateDecision(package.meta.id, False, grant.fingerprint or None, (str(exc),))

        if grant.authority_id != policy.authority_id:
            reasons.append("grant authority_id does not match trusted authority policy")
        if grant.authority_policy_sha256 != policy.sha256:
            reasons.append("grant was issued under a different authority policy")
        if grant.trust_level != "resolver_authoritative" or grant.trust_level != policy.trust_level:
            reasons.append("grant trust level is not resolver_authoritative")
        if grant.capability_id != package.meta.id or grant.capability_version != package.meta.version:
            reasons.append("grant belongs to a different capability identity")
        if grant.code_sha256 != package.meta.code_sha256:
            reasons.append("grant code_sha256 does not match current capability")
        if grant.meta_sha256 != _meta_sha256(package):
            reasons.append("grant meta_sha256 does not match current capability MetaLayer")
        binding = policy.binding_for(
            qualification_suite_sha256=grant.qualification_suite_sha256,
            qualification_policy_sha256=grant.qualification_policy_sha256,
            execution_profile=grant.execution_profile,
        )
        if binding is None:
            reasons.append("grant suite/policy/profile tuple is no longer trusted")
        elif grant.qualification_scope != binding.scope:
            reasons.append("grant qualification scope differs from trusted policy binding")
        if context.execution_profile != grant.execution_profile:
            reasons.append("current execution profile differs from qualified scope")
        if context.qualification_scope != grant.qualification_scope:
            reasons.append("current qualification scope differs from authorized scope")
        if revocations.is_revoked(grant):
            reasons.append("grant is revoked")

        start = _parse_dt(grant.not_before)
        end = _parse_dt(grant.not_after)
        if now < start:
            reasons.append("grant is not valid yet")
        if now >= end:
            reasons.append("grant expired")
            requalification_required = policy.requalification_required_after_expiry

        unknown = sorted(set(constraints) - {"offline", "cpu_only", "quality_min"})
        if unknown:
            reasons.append(f"unsupported hard constraints for GW-011 authority: {unknown}")

        if constraints.get("offline") is True:
            if "offline" not in policy.allowed_claims:
                reasons.append("authority policy does not permit offline claim")
            elif not grant.claims.offline_verified:
                reasons.append("offline constraint is not verified")
        if constraints.get("cpu_only") is True:
            if "cpu_only" not in policy.allowed_claims:
                reasons.append("authority policy does not permit cpu_only claim")
            elif not grant.claims.cpu_only_verified:
                reasons.append("cpu_only constraint is not verified")
        quality_min = constraints.get("quality_min")
        if quality_min is not None:
            if "quality_min" not in policy.allowed_claims:
                reasons.append("authority policy does not permit quality claim")
            elif not grant.claims.output_contract_passed:
                reasons.append("quality evidence lacks output-contract proof")
            elif grant.claims.samples < policy.min_samples:
                reasons.append("quality evidence sample count is below authority minimum")
            elif grant.claims.measured_quality < float(quality_min):
                reasons.append(
                    f"measured quality {grant.claims.measured_quality:.3f} below required {float(quality_min):.3f}"
                )

        return AuthorityCandidateDecision(
            capability_id=package.meta.id,
            authorized=not reasons,
            grant_fingerprint=grant.fingerprint,
            reasons=tuple(reasons),
            requalification_required=requalification_required,
        )

    def resolve(
        self,
        *,
        goal: GoalModel,
        situation: SituationModel,
        registry: CapabilityRegistry,
        catalog: RequirementCatalogSpec,
        policy: QualificationAuthorityPolicy,
        store: QualificationAuthorityStore,
        revocations: QualificationRevocationRegistry,
        context: QualificationEvaluationContext,
    ) -> QualificationAuthorityAnalysis:
        base: CapabilityGapAnalysis = CapabilityGapDetector().analyze(
            goal=goal,
            situation=situation,
            registry=registry,
            catalog=catalog,
        )
        now = self.clock.now()
        satisfied: list[AuthoritySatisfiedRequirement] = []
        unresolved: list[AuthorityUnresolvedGap] = []

        # Requirements already satisfied without qualification authority remain satisfied.
        for item in base.satisfied:
            satisfied.append(
                AuthoritySatisfiedRequirement(
                    requirement_id=item.requirement_id,
                    compatible_capabilities=item.compatible_capabilities,
                    grant_fingerprints=(),
                )
            )

        for gap in base.gaps:
            if gap.reason != "constraints_unverified":
                unresolved.append(
                    AuthorityUnresolvedGap(
                        requirement_id=gap.requirement_id,
                        base_reason=gap.reason,
                        candidate_decisions=tuple(
                            AuthorityCandidateDecision(
                                capability_id=rejection.capability_id,
                                authorized=False,
                                grant_fingerprint=None,
                                reasons=("GW-011 cannot override structural/no-provider gaps",),
                            )
                            for rejection in gap.candidate_rejections
                        ),
                    )
                )
                continue

            decisions: list[AuthorityCandidateDecision] = []
            authorized_ids: list[str] = []
            grant_ids: list[str] = []
            for rejection in gap.candidate_rejections:
                capability_id = rejection.capability_id
                package = registry.get(capability_id)
                grants = store.grants_for(capability_id)
                if not grants:
                    decisions.append(
                        AuthorityCandidateDecision(
                            capability_id=capability_id,
                            authorized=False,
                            grant_fingerprint=None,
                            reasons=("no trusted Qualification Authority Grant for capability",),
                        )
                    )
                    continue
                candidate_results = [
                    self._evaluate_grant(
                        package=package,
                        constraints=gap.constraints,
                        grant=grant,
                        policy=policy,
                        revocations=revocations,
                        context=context,
                        now=now,
                    )
                    for grant in grants
                ]
                valid = [result for result in candidate_results if result.authorized]
                if valid:
                    chosen = sorted(valid, key=lambda result: result.grant_fingerprint or "")[0]
                    decisions.append(chosen)
                    authorized_ids.append(capability_id)
                    grant_ids.append(chosen.grant_fingerprint or "")
                else:
                    # Preserve all reasons from all considered grants; trust failures are auditable.
                    merged = tuple(
                        reason
                        for result in candidate_results
                        for reason in result.reasons
                    )
                    decisions.append(
                        AuthorityCandidateDecision(
                            capability_id=capability_id,
                            authorized=False,
                            grant_fingerprint=None,
                            reasons=merged,
                            requalification_required=any(
                                result.requalification_required for result in candidate_results
                            ),
                        )
                    )

            if authorized_ids:
                satisfied.append(
                    AuthoritySatisfiedRequirement(
                        requirement_id=gap.requirement_id,
                        compatible_capabilities=tuple(sorted(authorized_ids)),
                        grant_fingerprints=tuple(sorted(grant_ids)),
                    )
                )
            else:
                unresolved.append(
                    AuthorityUnresolvedGap(
                        requirement_id=gap.requirement_id,
                        base_reason=gap.reason,
                        candidate_decisions=tuple(decisions),
                    )
                )

        analysis = QualificationAuthorityAnalysis(
            schema=self.SCHEMA,
            base_gap_fingerprint=base.fingerprint,
            goal_sha256=base.goal_sha256,
            registry_sha256=base.registry_sha256,
            requirement_catalog_sha256=base.requirement_catalog_sha256,
            authority_policy_sha256=policy.sha256,
            authority_store_sha256=store.sha256,
            revocation_registry_sha256=revocations.sha256,
            evaluation_context={**context.model_dump(mode="json"), "evaluated_at": _iso_z(now)},
            satisfied=tuple(sorted(satisfied, key=lambda item: item.requirement_id)),
            unresolved_gaps=tuple(sorted(unresolved, key=lambda item: item.requirement_id)),
        )
        return replace(
            analysis,
            fingerprint=_canonical_sha256(analysis.payload_without_fingerprint()),
        )


def write_json(payload: object, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(payload, "to_dict"):
        data = payload.to_dict()
    elif isinstance(payload, BaseModel):
        data = payload.model_dump(mode="json")
    elif hasattr(payload, "__dataclass_fields__"):
        data = asdict(payload)
    else:
        data = payload
    target.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return target
