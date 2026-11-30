"""Pydantic v2 models for every wire format (docs/02 §2-§4, decisions D9-D12).

- ``AuditTask`` / ``AuditBatch``: validator -> miner (one batch per miner per epoch).
- ``AuditVerdict`` / ``VerdictBatch``: miner -> validator (§4).
- ``ScheduleEntry`` / ``EpochSchedule``: the secret ground truth, revealed after scoring.
- ``Commitment`` / ``Reveal``: seed-first commitment (D11).
"""

from __future__ import annotations

import hashlib
import json
from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Hex32 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Token = Annotated[str, Field(min_length=16, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")]


class Variant(StrEnum):
    """Decoy variants (§2.1). ``latency_masked`` is a wrapper flag, not a variant."""

    HONEST = "honest"
    QUANTIZED = "quantized"
    PERTURBED = "perturbed"
    OTHER_FAMILY = "other_family"
    MIXED = "mixed"
    EVADER = "evader"


VariantGuess = Literal[
    "honest", "quantized", "perturbed", "other_family", "mixed", "evader", "unknown"
]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --------------------------------------------------------------------------- tasks


class AuditTask(_Frozen):
    """One endpoint to audit. Decoys and real endpoints look identical here (§2.2)."""

    token: Token
    endpoint_url: str = Field(min_length=1, max_length=512)
    claimed_model: str = Field(min_length=1, max_length=128)
    budget_b: int = Field(ge=1)
    max_tokens: int = Field(ge=1)


class AuditBatch(_Frozen):
    """Everything a miner is asked to audit in one epoch."""

    epoch: int = Field(ge=0)
    h_seed: Hex32  # the epoch's commitment, so the miner can check it on-chain
    deadline_unix: float = Field(gt=0)
    tasks: tuple[AuditTask, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_tokens(self) -> Self:
        tokens = [t.token for t in self.tasks]
        if len(set(tokens)) != len(tokens):
            raise ValueError("duplicate token in batch")
        return self


# ------------------------------------------------------------------------ verdicts


class AuditVerdict(_Frozen):
    """A miner's verdict on one token (§4). Only ``p_substituted`` is scored."""

    token: Token
    p_substituted: float = Field(ge=0.0, le=1.0, allow_inf_nan=False)
    variant_guess: VariantGuess = "unknown"
    n_queries: int = Field(ge=0)
    method: str | None = Field(default=None, max_length=2000)


class VerdictBatch(_Frozen):
    epoch: int = Field(ge=0)
    miner_hotkey: str = Field(min_length=1, max_length=64)
    verdicts: tuple[AuditVerdict, ...]

    @model_validator(mode="after")
    def _unique_tokens(self) -> Self:
        tokens = [v.token for v in self.verdicts]
        if len(set(tokens)) != len(tokens):
            raise ValueError("duplicate token in verdicts")
        return self


# ------------------------------------------------------------------------ schedule


class ScheduleEntry(_Frozen):
    """Ground truth for one opaque token. ``label`` is None for real (unscored) endpoints."""

    token: Token
    miner_hotkey: str = Field(min_length=1, max_length=64)
    real_endpoint: bool = False
    real_endpoint_id: str | None = Field(default=None, max_length=128)  # which real API (§2.2)
    variant: Variant | None = None
    mixed_p: float | None = Field(default=None, gt=0.0, lt=1.0)
    latency_masked: bool = False
    lora_seed: int | None = Field(default=None, ge=0)  # per-task secret LoRA (D10)

    @property
    def label(self) -> int | None:
        if self.real_endpoint:
            return None
        return 0 if self.variant is Variant.HONEST else 1

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.real_endpoint:
            if self.variant is not None or self.latency_masked or self.lora_seed is not None:
                raise ValueError("real endpoints carry no variant, masking or LoRA")
            return self
        if self.real_endpoint_id is not None:
            raise ValueError("real_endpoint_id is only for real endpoints")
        if self.variant is None:
            raise ValueError("decoy entries need a variant")
        if (self.variant is Variant.MIXED) != (self.mixed_p is not None):
            raise ValueError("mixed_p is required for, and only for, the mixed variant")
        if self.variant is Variant.HONEST and (self.latency_masked or self.lora_seed is not None):
            raise ValueError("honest decoys are not masked and have no LoRA")
        if self.variant is not Variant.HONEST and self.lora_seed is None:
            raise ValueError("substituted decoys need a per-task lora_seed (D10)")
        return self


class EpochSchedule(_Frozen):
    """The secret schedule for one epoch, revealed after scoring (§3, D11)."""

    epoch: int = Field(ge=0)
    randomness_block: int = Field(ge=0)
    randomness_block_hash: str = Field(min_length=1, max_length=130)
    pi: float = Field(gt=0.0, lt=1.0)
    audited_miners: tuple[str, ...]
    honest_flash_attn: bool
    quant_mix_base: str = "Q8_0"  # D15: Q4_0 or Q3_K_M in production
    # D23: this epoch's secret evader thresholds (revealed with the schedule)
    evader_repeat_r: int = Field(default=3, ge=1)
    evader_window_s: int = Field(default=600, ge=1)
    evader_burst_factor: float = Field(default=2.0, gt=0.0)
    quant_mix_rules: tuple[tuple[str, str], ...] = ()
    # §2.2: the pool of real (unscored) endpoints this epoch drew from; ids only, no URLs
    real_endpoint_ids: tuple[str, ...] = ()
    entries: tuple[ScheduleEntry, ...]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        tokens = [e.token for e in self.entries]
        if len(set(tokens)) != len(tokens):
            raise ValueError("duplicate token in schedule")
        audited = set(self.audited_miners)
        if len(audited) != len(self.audited_miners):
            raise ValueError("duplicate audited miner")
        if any(e.miner_hotkey not in audited for e in self.entries):
            raise ValueError("entry assigned to a miner outside the audited subset")
        return self

    def entries_for(self, miner_hotkey: str) -> tuple[ScheduleEntry, ...]:
        return tuple(e for e in self.entries if e.miner_hotkey == miner_hotkey)

    def canonical_json(self) -> str:
        return canonical_json(self.model_dump(mode="json"))


def canonical_json(obj: Any) -> str:
    """Deterministic JSON: sorted keys, no whitespace, UTF-8 (review m9)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# ---------------------------------------------------------------------- commitment


def compute_h_seed(epoch: int, seed: bytes, salt: bytes) -> str:
    """``sha256(epoch ∥ seed ∥ salt)`` with epoch as 8-byte big-endian (D11)."""
    if len(seed) != 32 or len(salt) != 32:
        raise ValueError("seed and salt must be 32 bytes")
    if epoch < 0:
        raise ValueError("epoch must be >= 0")
    return hashlib.sha256(epoch.to_bytes(8, "big") + seed + salt).hexdigest()


def verdict_batch_hash(batch: VerdictBatch) -> str:
    """sha256 of the canonical JSON of a verdict batch (D24 receipts)."""
    return hashlib.sha256(canonical_json(batch.model_dump(mode="json")).encode()).hexdigest()


def miners_hash(miners: tuple[str, ...] | list[str]) -> str:
    """sha256 of the canonical JSON of the sorted responsive-miner set (P1-T10 proposal)."""
    return hashlib.sha256(canonical_json(sorted(set(miners))).encode()).hexdigest()


class Commitment(_Frozen):
    """Published on-chain before the epoch's randomness block (D11, D20). Binds the seed, the
    responsive-miner set and the mechanism parameters the schedule is derived from."""

    epoch: int = Field(ge=0)
    h_seed: Hex32
    randomness_block: int = Field(ge=0)
    miners_hash: Hex32
    config_hash: Hex32


class Reveal(_Frozen):
    """Published after scoring. Anyone can check it against the Commitment."""

    epoch: int = Field(ge=0)
    seed: Hex32
    salt: Hex32
    schedule: EpochSchedule
    responsive_miners: tuple[str, ...] = ()  # the set the schedule was derived from
    # D24: hotkey -> sha256 of the canonical verdict batch the validator scored, so a miner
    # can prove its delivered verdicts were used (not dropped as "late").
    verdict_hashes: dict[str, Hex32] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _epochs_match(self) -> Self:
        if self.schedule.epoch != self.epoch:
            raise ValueError("schedule epoch differs from reveal epoch")
        return self

    def matches(self, commitment: Commitment) -> bool:
        """True iff the revealed seed/salt hash to the committed value for the same epoch
        and randomness block. Re-deriving the schedule from the seed is P1-T10."""
        return (
            commitment.epoch == self.epoch
            and commitment.randomness_block == self.schedule.randomness_block
            and compute_h_seed(self.epoch, bytes.fromhex(self.seed), bytes.fromhex(self.salt))
            == commitment.h_seed
        )
