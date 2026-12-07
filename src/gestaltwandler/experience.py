from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import statistics
from typing import Iterable, Mapping

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .capability_gap import registry_sha256
from .capability_package import CapabilityPackage
from .capability_registry import CapabilityRegistry
from .goal_model import GoalModel
from .runtime_executor import ExecutionResult
from .simple_composer import Gestalt
from .situation_model import SituationModel
from .typed_composition import FallbackStage


EXPERIENCE_SCHEMA = "gestaltwandler.experience.v1"
PROFILE_SCHEMA = "gestaltwandler.observed_profile.v1"
CALIBRATION_SCHEMA = "gestaltwandler.meta_calibration.v1"
CACHE_SCHEMA = "gestaltwandler.gestalt_cache.v1"
DECISION_POLICY_ID = "gw010.experience_aware_cost.v2"
SCOPE_SCHEMA = "gestaltwandler.experience_scope.v1"


def _canonical_json(payload: object) -> bytes:
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def canonical_sha256(payload: object) -> str:
    return hashlib.sha256(_canonical_json(payload)).hexdigest()


def full_meta_sha256(capability: CapabilityPackage) -> str:
    return canonical_sha256(capability.meta.model_dump(mode="json"))


def goal_sha256(goal: GoalModel) -> str:
    return canonical_sha256(goal.model_dump(mode="json"))


def situation_sha256(situation: SituationModel) -> str:
    return canonical_sha256(situation.model_dump(mode="json"))


class ExperienceScope(BaseModel):
    """Explicit scope within which observed behavior may influence decisions.

    GW-010.1 forbids silent generalization of data-dependent experience.
    A calibration derived for one workload/environment class may only be
    consumed under the same canonical scope.
    """

    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=SCOPE_SCHEMA, alias="schema")
    workload_class: str = Field(min_length=1)
    environment_class: str | None = None

    @field_validator("workload_class", "environment_class")
    @classmethod
    def clean_scope_value(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value != value.strip() or not value:
            raise ValueError("Experience scope values must be non-empty and trimmed")
        return value

    @property
    def fingerprint(self) -> str:
        return canonical_sha256(self.model_dump(mode="json"))


class CapabilityExperienceObservation(BaseModel):
    """Observed behavior of one actually executed Capability stage.

    GW-010 deliberately keeps observed values separate from declared MetaLayer
    values. An observation never rewrites a Capability manifest.
    """

    model_config = ConfigDict(extra="forbid")

    capability_id: str
    capability_version: str
    code_sha256: str
    meta_sha256: str
    stage_index: int = Field(ge=0)
    duration_ns: int = Field(ge=0)
    input_bytes: int | None = Field(default=None, ge=0)
    output_bytes: int | None = Field(default=None, ge=0)
    storage_factor: float | None = Field(default=None, gt=0.0)
    quality: float | None = Field(default=None, ge=0.0, le=1.0)


class ExperienceRecord(BaseModel):
    """Append-only evidence for one real Gestalt execution."""

    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=EXPERIENCE_SCHEMA, alias="schema")
    run_id: str = Field(min_length=1)
    goal_sha256: str
    situation_sha256: str
    registry_sha256: str
    scope: ExperienceScope
    gestalt: list[str] = Field(min_length=1)
    observations: list[CapabilityExperienceObservation] = Field(min_length=1)
    success: bool
    outcome: dict = Field(default_factory=dict)
    fingerprint: str = ""

    @field_validator("run_id")
    @classmethod
    def clean_run_id(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("run_id must not contain surrounding whitespace")
        return value

    def payload_without_fingerprint(self) -> dict:
        payload = self.model_dump(mode="json")
        payload.pop("fingerprint", None)
        return payload

    def with_fingerprint(self) -> "ExperienceRecord":
        return self.model_copy(
            update={"fingerprint": canonical_sha256(self.payload_without_fingerprint())}
        )

    def verify(self) -> None:
        expected = canonical_sha256(self.payload_without_fingerprint())
        if self.fingerprint != expected:
            raise ValueError(
                f"Experience fingerprint mismatch: declared={self.fingerprint} actual={expected}"
            )


class ExperienceStore:
    """Historical append-only experience store.

    This is intentionally *not* the Gestalt cache. Cache deletion must never
    delete or rewrite historical experience evidence.
    """

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.records_dir = self.root / "records"
        self.records_dir.mkdir(parents=True, exist_ok=True)

    def append(self, record: ExperienceRecord) -> Path:
        record.verify()
        path = self.records_dir / f"{record.fingerprint}.json"
        encoded = json.dumps(record.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
        if path.exists():
            existing = path.read_text(encoding="utf-8")
            if existing != encoded:
                raise RuntimeError("Experience Store collision with different record bytes")
            return path
        path.write_text(encoded, encoding="utf-8")
        return path

    def records(self) -> tuple[ExperienceRecord, ...]:
        loaded: list[ExperienceRecord] = []
        for path in sorted(self.records_dir.glob("*.json")):
            record = ExperienceRecord.model_validate_json(path.read_text(encoding="utf-8"))
            record.verify()
            loaded.append(record)
        return tuple(loaded)


@dataclass(frozen=True, slots=True)
class ExperienceRecorder:
    """Converts RuntimeExecutor observations into persistent GW-010 evidence."""

    def record(
        self,
        *,
        run_id: str,
        goal: GoalModel,
        situation: SituationModel,
        registry: CapabilityRegistry,
        scope: ExperienceScope,
        gestalt: Gestalt,
        execution: ExecutionResult,
        quality_by_capability: Mapping[str, float] | None = None,
        success: bool = True,
        outcome: Mapping[str, object] | None = None,
    ) -> ExperienceRecord:
        quality_by_capability = quality_by_capability or {}
        packages = _pipeline_packages(gestalt)
        observations: list[CapabilityExperienceObservation] = []
        for stage in execution.stage_observations:
            package = packages.get(stage.executed_capability_id)
            if package is None:
                raise ValueError(
                    f"Runtime observation references unknown executed Capability: "
                    f"{stage.executed_capability_id}"
                )
            storage_factor: float | None = None
            if (
                stage.input_bytes is not None
                and stage.input_bytes > 0
                and stage.output_bytes is not None
                and package.meta.kind == "transform"
            ):
                storage_factor = stage.output_bytes / stage.input_bytes
            observations.append(
                CapabilityExperienceObservation(
                    capability_id=package.meta.id,
                    capability_version=package.meta.version,
                    code_sha256=package.meta.code_sha256,
                    meta_sha256=full_meta_sha256(package),
                    stage_index=stage.stage_index,
                    duration_ns=stage.duration_ns,
                    input_bytes=stage.input_bytes,
                    output_bytes=stage.output_bytes,
                    storage_factor=storage_factor,
                    quality=quality_by_capability.get(package.meta.id),
                )
            )

        record = ExperienceRecord(
            run_id=run_id,
            goal_sha256=goal_sha256(goal),
            situation_sha256=situation_sha256(situation),
            registry_sha256=registry_sha256(registry),
            scope=scope,
            gestalt=list(gestalt.capability_ids),
            observations=observations,
            success=success,
            outcome=dict(outcome or {}),
        )
        return record.with_fingerprint()


def _pipeline_packages(gestalt: Gestalt) -> dict[str, CapabilityPackage]:
    packages: dict[str, CapabilityPackage] = {}
    for stage in gestalt.pipeline.capabilities:
        if isinstance(stage, FallbackStage):
            packages[stage.primary.meta.id] = stage.primary
            packages[stage.fallback.meta.id] = stage.fallback
        else:
            packages[stage.meta.id] = stage
    return packages


class ObservedCapabilityProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=PROFILE_SCHEMA, alias="schema")
    capability_id: str
    capability_version: str
    code_sha256: str
    meta_sha256: str
    scope: ExperienceScope
    scope_sha256: str
    experience_count: int = Field(ge=1)
    duration_samples: int = Field(ge=1)
    duration_ns_mean: float = Field(ge=0.0)
    duration_ns_p95: int = Field(ge=0)
    duration_ns_peak: int = Field(ge=0)
    storage_samples: int = Field(ge=0)
    storage_factor_mean: float | None = Field(default=None, gt=0.0)
    storage_factor_p95: float | None = Field(default=None, gt=0.0)
    storage_factor_peak: float | None = Field(default=None, gt=0.0)
    quality_samples: int = Field(ge=0)
    quality_mean: float | None = Field(default=None, ge=0.0, le=1.0)
    quality_min: float | None = Field(default=None, ge=0.0, le=1.0)
    source_experience_fingerprints: list[str]
    fingerprint: str = ""

    def payload_without_fingerprint(self) -> dict:
        payload = self.model_dump(mode="json")
        payload.pop("fingerprint", None)
        return payload

    def with_fingerprint(self) -> "ObservedCapabilityProfile":
        return self.model_copy(
            update={"fingerprint": canonical_sha256(self.payload_without_fingerprint())}
        )


class ObservedProfileBuilder:
    """Aggregate real observations without modifying their source records."""

    def build(self, records: Iterable[ExperienceRecord]) -> tuple[ObservedCapabilityProfile, ...]:
        grouped: dict[tuple[str, str, str, str, str], list[tuple[str, ExperienceScope, CapabilityExperienceObservation]]] = {}
        for record in records:
            record.verify()
            if not record.success:
                continue
            for obs in record.observations:
                key = (
                    obs.capability_id,
                    obs.capability_version,
                    obs.code_sha256,
                    obs.meta_sha256,
                    record.scope.fingerprint,
                )
                grouped.setdefault(key, []).append((record.fingerprint, record.scope, obs))

        profiles: list[ObservedCapabilityProfile] = []
        for key, values in sorted(grouped.items()):
            capability_id, capability_version, code_sha, meta_sha, scope_sha = key
            scope = values[0][1]
            durations = [obs.duration_ns for _, _, obs in values]
            storage = [obs.storage_factor for _, _, obs in values if obs.storage_factor is not None]
            qualities = [obs.quality for _, _, obs in values if obs.quality is not None]
            fingerprints = sorted({fingerprint for fingerprint, _, _ in values})
            profile = ObservedCapabilityProfile(
                capability_id=capability_id,
                capability_version=capability_version,
                code_sha256=code_sha,
                meta_sha256=meta_sha,
                scope=scope,
                scope_sha256=scope_sha,
                experience_count=len(fingerprints),
                duration_samples=len(durations),
                duration_ns_mean=round(statistics.fmean(durations), 3),
                duration_ns_p95=_nearest_rank(durations, 0.95),
                duration_ns_peak=max(durations),
                storage_samples=len(storage),
                storage_factor_mean=(round(statistics.fmean(storage), 12) if storage else None),
                storage_factor_p95=(_nearest_rank_float(storage, 0.95) if storage else None),
                storage_factor_peak=(max(storage) if storage else None),
                quality_samples=len(qualities),
                quality_mean=(round(statistics.fmean(qualities), 12) if qualities else None),
                quality_min=(min(qualities) if qualities else None),
                source_experience_fingerprints=fingerprints,
            ).with_fingerprint()
            profiles.append(profile)
        return tuple(profiles)


def _nearest_rank(values: list[int], percentile: float) -> int:
    ordered = sorted(values)
    rank = max(1, int((len(ordered) * percentile) + 0.999999999))
    return ordered[min(rank, len(ordered)) - 1]


def _nearest_rank_float(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    rank = max(1, int((len(ordered) * percentile) + 0.999999999))
    return ordered[min(rank, len(ordered)) - 1]


class CapabilityCalibration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    capability_id: str
    capability_version: str
    code_sha256: str
    meta_sha256: str
    scope_sha256: str
    source_profile_fingerprint: str
    source_experience_count: int = Field(ge=1)
    calibrated_storage_factor: float | None = Field(default=None, gt=0.0)
    observed_duration_ns_p95: int = Field(ge=0)
    observed_quality_mean: float | None = Field(default=None, ge=0.0, le=1.0)


class CalibrationCatalog(BaseModel):
    """Sidecar calibration evidence; CapabilityMeta remains immutable."""

    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=CALIBRATION_SCHEMA, alias="schema")
    minimum_samples: int = Field(ge=1)
    scope: ExperienceScope
    scope_sha256: str
    entries: list[CapabilityCalibration]
    decision_fingerprint: str = ""
    fingerprint: str = ""

    def payload_without_fingerprint(self) -> dict:
        payload = self.model_dump(mode="json")
        payload.pop("fingerprint", None)
        return payload

    def with_fingerprint(self) -> "CalibrationCatalog":
        decision_payload = {
            "schema": self.schema_id,
            "minimum_samples": self.minimum_samples,
            "scope": self.scope.model_dump(mode="json"),
            "scope_sha256": self.scope_sha256,
            "entries": [
                {
                    "capability_id": entry.capability_id,
                    "capability_version": entry.capability_version,
                    "code_sha256": entry.code_sha256,
                    "meta_sha256": entry.meta_sha256,
                    "scope_sha256": entry.scope_sha256,
                    "calibrated_storage_factor": entry.calibrated_storage_factor,
                }
                for entry in self.entries
            ],
        }
        staged = self.model_copy(
            update={"decision_fingerprint": canonical_sha256(decision_payload)}
        )
        return staged.model_copy(
            update={"fingerprint": canonical_sha256(staged.payload_without_fingerprint())}
        )

    def verify(self) -> None:
        if self.scope_sha256 != self.scope.fingerprint:
            raise ValueError("Calibration scope fingerprint mismatch")
        expected = canonical_sha256(self.payload_without_fingerprint())
        if self.fingerprint != expected:
            raise ValueError("Calibration catalog fingerprint mismatch")

    def for_capability(
        self, capability: CapabilityPackage, scope: ExperienceScope
    ) -> CapabilityCalibration | None:
        self.verify()
        if scope.fingerprint != self.scope_sha256:
            return None
        meta_hash = full_meta_sha256(capability)
        for entry in self.entries:
            if entry.capability_id != capability.meta.id:
                continue
            # Exact artifact identity prevents stale experience from silently
            # calibrating a newer code or MetaLayer revision.
            if (
                entry.capability_version == capability.meta.version
                and entry.code_sha256 == capability.meta.code_sha256
                and entry.meta_sha256 == meta_hash
                and entry.scope_sha256 == scope.fingerprint
            ):
                return entry
        return None


class MetaCalibrationBuilder:
    """Derive conservative runtime-cost calibration from observed profiles.

    GW-010 only calibrates the already-existing storage_factor cost dimension.
    Wall-clock duration and observed quality remain evidence, not replacements
    for cpu_cost or resolver eligibility. This intentionally preserves the
    GW-009 qualification-authority boundary.
    """

    def build(
        self,
        profiles: Iterable[ObservedCapabilityProfile],
        *,
        scope: ExperienceScope,
        minimum_samples: int = 3,
    ) -> CalibrationCatalog:
        entries: list[CapabilityCalibration] = []
        scoped_profiles = [p for p in profiles if p.scope_sha256 == scope.fingerprint]
        for profile in sorted(scoped_profiles, key=lambda item: item.capability_id):
            calibrated_storage: float | None = None
            if (
                profile.storage_samples >= minimum_samples
                and profile.storage_factor_p95 is not None
            ):
                calibrated_storage = profile.storage_factor_p95
            entries.append(
                CapabilityCalibration(
                    capability_id=profile.capability_id,
                    capability_version=profile.capability_version,
                    code_sha256=profile.code_sha256,
                    meta_sha256=profile.meta_sha256,
                    scope_sha256=profile.scope_sha256,
                    source_profile_fingerprint=profile.fingerprint,
                    source_experience_count=profile.experience_count,
                    calibrated_storage_factor=calibrated_storage,
                    observed_duration_ns_p95=profile.duration_ns_p95,
                    observed_quality_mean=profile.quality_mean,
                )
            )
        return CalibrationCatalog(
            minimum_samples=minimum_samples,
            scope=scope,
            scope_sha256=scope.fingerprint,
            entries=entries,
        ).with_fingerprint()


class GestaltCacheEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", serialize_by_alias=True)

    schema_id: str = Field(default=CACHE_SCHEMA, alias="schema")
    key: str
    selected_transform: str
    decision_policy_sha256: str
    calibration_fingerprint: str | None = None


class GestaltCache:
    """Disposable decision cache, deliberately separate from ExperienceStore."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def get(self, key: str) -> GestaltCacheEntry | None:
        path = self.root / f"{key}.json"
        if not path.exists():
            return None
        try:
            entry = GestaltCacheEntry.model_validate_json(path.read_text(encoding="utf-8"))
        except Exception:
            return None
        if entry.key != key:
            return None
        return entry

    def put(self, entry: GestaltCacheEntry) -> Path:
        path = self.root / f"{entry.key}.json"
        path.write_text(
            json.dumps(entry.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return path

    def clear(self) -> None:
        for path in self.root.glob("*.json"):
            path.unlink()


def decision_policy_sha256(calibration: CalibrationCatalog | None) -> str:
    return canonical_sha256(
        {
            "policy": DECISION_POLICY_ID,
            "calibration_decision_fingerprint": (
                None if calibration is None else calibration.decision_fingerprint
            ),
        }
    )


def gestalt_cache_key(
    *,
    goal: GoalModel,
    situation: SituationModel,
    registry: CapabilityRegistry,
    calibration: CalibrationCatalog | None,
    scope: ExperienceScope | None = None,
) -> str:
    return canonical_sha256(
        {
            "goal_sha256": goal_sha256(goal),
            "situation_sha256": situation_sha256(situation),
            "registry_sha256": registry_sha256(registry),
            "decision_policy_sha256": decision_policy_sha256(calibration),
            "experience_scope_sha256": (None if scope is None else scope.fingerprint),
        }
    )

class ExperienceAwareCostModel:
    """Use exact-artifact calibrated storage observations for candidate ranking.

    Only the already-frozen `storage_factor` dimension is calibrated. Declared
    `cpu_cost` remains authoritative because wall-clock duration is not a
    dimensionally compatible replacement for that relative cost value.
    """

    def __init__(self, calibration: CalibrationCatalog, scope: ExperienceScope) -> None:
        calibration.verify()
        if scope.fingerprint != calibration.scope_sha256:
            raise ValueError("Experience scope does not match calibration scope")
        self.calibration = calibration
        self.scope = scope

    def score(self, capability: CapabilityPackage, situation: SituationModel):
        from .resource_model import ResourceModel
        from .simple_cost_model import CandidateScore

        resources = situation.resources
        cpu_pressure = ResourceModel.availability_pressure(resources.cpu_available)
        storage_pressure = ResourceModel.availability_pressure(resources.storage_available)
        entry = self.calibration.for_capability(capability, self.scope)
        storage_factor = capability.meta.resources.storage_factor
        source = "declared"
        calibration_fingerprint: str | None = None
        if entry is not None and entry.calibrated_storage_factor is not None:
            storage_factor = entry.calibrated_storage_factor
            source = "experience_calibrated"
            calibration_fingerprint = entry.source_profile_fingerprint

        cpu_component = capability.meta.resources.cpu_cost * cpu_pressure
        storage_component = storage_factor * storage_pressure
        total = cpu_component + storage_component
        dominant = "CPU" if cpu_pressure > storage_pressure else "Storage"
        reason = f"{dominant} pressure is dominant."
        if source == "experience_calibrated":
            reason += " Storage factor uses GW-010 observed p95 calibration."
        return CandidateScore(
            capability_id=capability.meta.id,
            total_cost=round(total, 6),
            cpu_component=round(cpu_component, 6),
            storage_component=round(storage_component, 6),
            reason=reason,
            profile_source=source,
            effective_storage_factor=round(storage_factor, 12),
            calibration_fingerprint=calibration_fingerprint,
        )


@dataclass(frozen=True, slots=True)
class AdaptiveCompositionResult:
    gestalt: Gestalt
    cache_hit: bool
    cache_key: str


class ExperienceAdaptiveComposer:
    """GW-010 composition with optional disposable Gestalt-cache acceleration."""

    def __init__(
        self,
        *,
        cost_model: ExperienceAwareCostModel,
        cache: GestaltCache | None = None,
    ) -> None:
        self.cost_model = cost_model
        self.cache = cache

    def compose(
        self,
        *,
        resolved,
        situation: SituationModel,
        goal: GoalModel,
        registry: CapabilityRegistry,
    ) -> AdaptiveCompositionResult:
        from .simple_composer import Gestalt

        key = gestalt_cache_key(
            goal=goal,
            situation=situation,
            registry=registry,
            calibration=self.cost_model.calibration,
            scope=self.cost_model.scope,
        )
        policy_hash = decision_policy_sha256(self.cost_model.calibration)
        cached = self.cache.get(key) if self.cache is not None else None
        if cached is not None and cached.decision_policy_sha256 != policy_hash:
            cached = None

        # The cache is a non-authoritative hint. The deterministic ranking is
        # always recomputed; a stale or tampered cache can never change G*.
        scored = [(self.cost_model.score(cap, situation), cap) for cap in resolved.transforms]
        score, selected = min(scored, key=lambda pair: (pair[0].total_cost, pair[0].capability_id))
        cache_verified = cached is not None and cached.selected_transform == selected.meta.id
        pipeline = resolved.source >> selected >> resolved.sink
        gestalt = Gestalt(resolved.source, selected, resolved.sink, score, pipeline)
        if self.cache is not None:
            self.cache.put(
                GestaltCacheEntry(
                    key=key,
                    selected_transform=selected.meta.id,
                    decision_policy_sha256=policy_hash,
                    calibration_fingerprint=self.cost_model.calibration.fingerprint,
                )
            )
        return AdaptiveCompositionResult(gestalt=gestalt, cache_hit=cache_verified, cache_key=key)
