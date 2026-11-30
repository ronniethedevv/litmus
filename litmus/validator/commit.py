"""Seed-first commitment and reveal (docs/02 §3, D11; roadmap P1-T10).

Before the epoch's randomness block the validator publishes a ``Commitment`` (on-chain and on
its JSON endpoint). After scoring it publishes the ``Reveal``. ``litmus.validator.verify``
lets anyone check one against the other.
"""

from __future__ import annotations

import json
import secrets
from collections.abc import Sequence
from dataclasses import dataclass

from litmus.config import LitmusConfig
from litmus.protocol import (
    Commitment,
    EpochSchedule,
    Reveal,
    VerdictBatch,
    compute_h_seed,
    miners_hash,
    verdict_batch_hash,
)


@dataclass(frozen=True)
class EpochSecret:
    seed: bytes
    salt: bytes

    @classmethod
    def new(cls) -> EpochSecret:
        return cls(seed=secrets.token_bytes(32), salt=secrets.token_bytes(32))


def timelock_payload(epoch: int, secret: EpochSecret) -> str:
    """D28: what the validator timelocks; once the chain reveals it, anyone can check it
    against the epoch's H_seed (`verify.timelocked_secret_ok`)."""
    return json.dumps(
        {"epoch": epoch, "seed": secret.seed.hex(), "salt": secret.salt.hex()},
        sort_keys=True,
        separators=(",", ":"),
    )


def secret_from_payload(payload: str) -> tuple[int, EpochSecret]:
    d = json.loads(payload)
    return int(d["epoch"]), EpochSecret(bytes.fromhex(d["seed"]), bytes.fromhex(d["salt"]))


def randomness_block_for(epoch_start_block: int, cfg: LitmusConfig) -> int:
    """D24: the randomness block is fixed by rule, not chosen by the validator."""
    return epoch_start_block + cfg.commit_delta_blocks


def make_commitment(
    epoch: int,
    secret: EpochSecret,
    epoch_start_block: int,
    responsive_miners: Sequence[str],
    cfg: LitmusConfig,
) -> Commitment:
    """Must be posted on-chain before ``randomness_block_for(epoch_start_block)``."""
    return Commitment(
        epoch=epoch,
        h_seed=compute_h_seed(epoch, secret.seed, secret.salt),
        randomness_block=randomness_block_for(epoch_start_block, cfg),
        miners_hash=miners_hash(list(responsive_miners)),
        config_hash=cfg.mechanism_hash(),
    )


def make_reveal(
    epoch: int,
    secret: EpochSecret,
    schedule: EpochSchedule,
    responsive_miners: Sequence[str],
    verdicts: Sequence[VerdictBatch] = (),
) -> Reveal:
    return Reveal(
        epoch=epoch,
        seed=secret.seed.hex(),
        salt=secret.salt.hex(),
        schedule=schedule,
        responsive_miners=tuple(sorted(set(responsive_miners))),
        verdict_hashes={b.miner_hotkey: verdict_batch_hash(b) for b in verdicts},
    )
