from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


PressureLevel = Literal["low", "medium", "high", "critical"]
CapabilityKind = Literal["source", "transform", "sink", "state_transformer"]
RuntimeShape = Literal["bytes", "mapping", "text", "number", "integer", "boolean", "any"]
DegradationLevel = Literal["full", "degraded", "fallback", "minimal", "safe_state"]
ResourceDimension = Literal["cpu", "storage"]

FallbackTrigger = Literal[
    "exception",
    "timeout",
    "quality_below",
    "hardware_loss",
    "resource_limit",
    "confidence_below",
    "environment_change",
    "dependency_failure",
]


class ResourceProfile(BaseModel):
    """Declared relative resource behavior used by GW-001/GW-002/GW-003."""

    cpu_cost: float = Field(ge=0.0)
    storage_factor: float = Field(gt=0.0, description="Expected output/input size ratio")


class PortSpec(BaseModel):
    """Machine-readable typed data port."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    type: str = Field(min_length=1)
    runtime: RuntimeShape = "any"
    required: bool = True

    @field_validator("name", "type")
    @classmethod
    def no_surrounding_whitespace(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("port name/type must not contain surrounding whitespace")
        return value


class ContextSpec(BaseModel):
    """Declared non-payload runtime input supplied by the execution context."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    runtime: RuntimeShape = "any"
    required: bool = True

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("context name must not contain surrounding whitespace")
        return value


class FallbackSpec(BaseModel):
    """Machine-readable GW-003 fallback relationship.

    The target names an already registered replacement Capability. ``when`` is
    deliberately limited to the trigger vocabulary frozen in the Master Project.
    """

    model_config = ConfigDict(extra="forbid")

    capability: str = Field(min_length=1)
    when: list[FallbackTrigger] = Field(min_length=1)

    @field_validator("capability")
    @classmethod
    def clean_capability(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("fallback capability id must not contain surrounding whitespace")
        return value

    @field_validator("when")
    @classmethod
    def unique_triggers(cls, value: list[FallbackTrigger]) -> list[FallbackTrigger]:
        if len(value) != len(set(value)):
            raise ValueError("fallback triggers must be unique")
        return value



DegradationTrigger = FallbackTrigger


class DegradationSpec(BaseModel):
    """Machine-readable GW-006 degradation relationship.

    Each capability declares its own ladder level and, except SAFE_STATE, the
    single next capability plus the triggers that permit descending one step.
    The runtime may not invent targets, skip levels, or add triggers.
    """

    model_config = ConfigDict(extra="forbid")

    level: DegradationLevel
    next_capability: str | None = None
    when: list[DegradationTrigger] = Field(default_factory=list)
    # Resource-limit degradation must name the resource pressure it is designed
    # to relieve. GW-006 currently models CPU and storage explicitly.
    resource_relief: list[ResourceDimension] = Field(default_factory=list)

    @field_validator("next_capability")
    @classmethod
    def clean_next_capability(cls, value: str | None) -> str | None:
        if value is not None and (not value or value != value.strip()):
            raise ValueError("degradation next_capability must be non-empty and trimmed")
        return value

    @field_validator("when")
    @classmethod
    def unique_triggers(cls, value: list[DegradationTrigger]) -> list[DegradationTrigger]:
        if len(value) != len(set(value)):
            raise ValueError("degradation triggers must be unique")
        return value

    @field_validator("resource_relief")
    @classmethod
    def unique_resource_relief(cls, value: list[ResourceDimension]) -> list[ResourceDimension]:
        if len(value) != len(set(value)):
            raise ValueError("degradation resource_relief entries must be unique")
        return value

    @model_validator(mode="after")
    def terminal_rules(self) -> "DegradationSpec":
        if self.level == "safe_state":
            if self.next_capability is not None or self.when or self.resource_relief:
                raise ValueError("SAFE_STATE degradation level must be terminal")
        else:
            if self.next_capability is None:
                raise ValueError(f"{self.level} degradation level requires next_capability")
            if not self.when:
                raise ValueError(f"{self.level} degradation level requires at least one trigger")
            if "resource_limit" in self.when and not self.resource_relief:
                raise ValueError(
                    f"{self.level} degradation using resource_limit must declare resource_relief"
                )
            if "resource_limit" not in self.when and self.resource_relief:
                raise ValueError(
                    f"{self.level} degradation resource_relief requires resource_limit trigger"
                )
        return self



class StateFieldSpec(BaseModel):
    """Machine-readable field contract inside a canonical state payload."""

    model_config = ConfigDict(extra="forbid")

    runtime: RuntimeShape
    required: bool = True


class StatePayloadSchema(BaseModel):
    """Structural contract for one canonical state type."""

    model_config = ConfigDict(extra="forbid")

    fields: dict[str, StateFieldSpec] = Field(default_factory=dict)
    allow_extra: bool = False

    @field_validator("fields")
    @classmethod
    def clean_field_names(cls, fields: dict[str, StateFieldSpec]) -> dict[str, StateFieldSpec]:
        if any(not name or name != name.strip() for name in fields):
            raise ValueError("state field names must be non-empty and trimmed")
        return fields


class StateContractSpec(BaseModel):
    """Machine-readable GW-005 canonical state contract.

    A stateful Capability may export exactly one canonical state type in GW-005
    and may import one or more canonical state types. Every referenced canonical
    state type must carry an explicit payload schema in the same MetaLayer
    contract, so a state type is not merely an opaque label on an arbitrary map.
    """

    model_config = ConfigDict(extra="forbid")

    exports: list[str] = Field(default_factory=list)
    imports: list[str] = Field(default_factory=list)
    schemas: dict[str, StatePayloadSchema] = Field(default_factory=dict)

    @field_validator("exports", "imports")
    @classmethod
    def clean_state_types(cls, values: list[str]) -> list[str]:
        if any(not value or value != value.strip() for value in values):
            raise ValueError("state type ids must be non-empty and trimmed")
        if len(values) != len(set(values)):
            raise ValueError("state type ids must be unique")
        return values

    @field_validator("schemas")
    @classmethod
    def clean_schema_ids(cls, schemas: dict[str, StatePayloadSchema]) -> dict[str, StatePayloadSchema]:
        if any(not key or key != key.strip() for key in schemas):
            raise ValueError("state schema ids must be non-empty and trimmed")
        return schemas

    @model_validator(mode="after")
    def gw005_contract_rules(self) -> "StateContractSpec":
        if len(self.exports) > 1:
            raise ValueError("GW-005 supports at most one canonical export type per Capability")
        referenced = set(self.exports) | set(self.imports)
        missing = sorted(referenced - set(self.schemas))
        if missing:
            raise ValueError(f"missing canonical state schema(s): {missing}")
        unused = sorted(set(self.schemas) - referenced)
        if unused:
            raise ValueError(f"unused canonical state schema(s): {unused}")
        return self


class WorkDNAContextSpec(BaseModel):
    """GW-007 development-context selection bound to a Capability.

    Entries are semantic context keys resolved by a separate development-only
    context catalog. Runtime planners/resolvers never consume this structure.
    """

    model_config = ConfigDict(extra="forbid")

    required: list[str] = Field(default_factory=list)
    irrelevant: list[str] = Field(default_factory=list)

    @field_validator("required", "irrelevant")
    @classmethod
    def clean_context_keys(cls, values: list[str]) -> list[str]:
        if any(not value or value != value.strip() for value in values):
            raise ValueError("WorkDNA context keys must be non-empty and trimmed")
        if len(values) != len(set(values)):
            raise ValueError("WorkDNA context keys must be unique")
        return values

    @model_validator(mode="after")
    def no_context_contradiction(self) -> "WorkDNAContextSpec":
        overlap = sorted(set(self.required) & set(self.irrelevant))
        if overlap:
            raise ValueError(f"WorkDNA context cannot be required and irrelevant: {overlap}")
        return self


class WorkDNAHandoffSpec(BaseModel):
    """MetaLayer-authoritative assignment for the next development agent."""

    model_config = ConfigDict(extra="forbid")

    next_role: str = Field(min_length=1)
    task: str = Field(min_length=1)

    @field_validator("next_role", "task")
    @classmethod
    def clean_handoff_text(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("WorkDNA handoff values must not contain surrounding whitespace")
        return value


class CapabilityMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    version: str
    kind: CapabilityKind
    provides: list[str]
    requires: list[str] = Field(default_factory=list)

    # GW-002: concrete dataflow contract, distinct from semantic capability
    # provides/requires used by the resolver.
    input_ports: list[PortSpec] = Field(default_factory=list)
    output_ports: list[PortSpec] = Field(default_factory=list)

    # Inputs supplied by the runtime environment rather than graph edges.
    context_inputs: list[ContextSpec] = Field(default_factory=list)

    # GW-003: declared replacement and the events allowed to activate it.
    fallback: FallbackSpec | None = None

    # GW-005: canonical state contract. Stateless Capabilities leave this unset.
    state: StateContractSpec | None = None

    # GW-006: MetaLayer-authoritative one-step degradation relationship.
    degradation: DegradationSpec | None = None

    implementation: str
    code_sha256: str
    resources: ResourceProfile
    purpose: str

    # WorkDNA v0 remains bound to the capability artifact. GW-007 keeps these
    # frozen fields and adds development-only handoff/context metadata rather
    # than creating a second competing WorkDNA representation.
    owner: str
    status: Literal["experimental", "stable"] = "experimental"
    architecture_reference: str
    current_work: str
    invariants: list[str] = Field(default_factory=list)
    handoff: WorkDNAHandoffSpec | None = None
    context: WorkDNAContextSpec | None = None

    @field_validator("code_sha256")
    @classmethod
    def valid_sha256(cls, value: str) -> str:
        normalized = value.lower()
        if len(normalized) != 64 or any(ch not in "0123456789abcdef" for ch in normalized):
            raise ValueError("code_sha256 must be a 64-character hexadecimal SHA-256")
        return normalized

    @model_validator(mode="after")
    def unique_contract_names(self) -> "CapabilityMeta":
        for direction, ports in (("input", self.input_ports), ("output", self.output_ports)):
            names = [port.name for port in ports]
            if len(names) != len(set(names)):
                raise ValueError(f"duplicate {direction} port name in {self.id}")
        context_names = [item.name for item in self.context_inputs]
        if len(context_names) != len(set(context_names)):
            raise ValueError(f"duplicate context input name in {self.id}")
        # Handoff and development context form one GW-007 contract. A Capability
        # may remain on legacy WorkDNA v0, but it cannot declare only half of a
        # machine-actionable handoff.
        if (self.handoff is None) != (self.context is None):
            raise ValueError("GW-007 handoff and context must be declared together")
        if self.handoff is not None:
            if not self.invariants:
                raise ValueError("GW-007 handoff requires at least one hard invariant")
            if not self.context.required:
                raise ValueError("GW-007 handoff requires at least one required context key")
        return self
