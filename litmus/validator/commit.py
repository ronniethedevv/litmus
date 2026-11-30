"""Seed-first commitment and reveal (docs/02 §3, D11; roadmap P1-T10).

Before the epoch's randomness block the validator publishes a ``Commitment`` (on-chain and on
its JSON endpoint). After scoring it publishes the ``Reveal``. ``litmus.validator.verify``
lets anyone check one against the other.
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import dataclass

from litmus.config import LitmusConfig
from litmus.protocol import Commitment, EpochSchedule, Reveal, compute_h_seed, miners_hash


@dataclass(frozen=True)
class EpochSecret:
    seed: bytes
    salt: bytes

    @classmethod
    def new(cls) -> EpochSecret:
        return cls(seed=secrets.token_bytes(32), salt=secrets.token_bytes(32))


def make_commitment(
    epoch: int,
    secret: EpochSecret,
    randomness_block: int,
    responsive_miners: Sequence[str],
    cfg: LitmusConfig,
) -> Commitment:
    return Commitment(
        epoch=epoch,
        h_seed=compute_h_seed(epoch, secret.seed, secret.salt),
        randomness_block=randomness_block,
        miners_hash=miners_hash(list(responsive_miners)),
        config_hash=cfg.mechanism_hash(),
    )


def make_reveal(
    epoch: int, secret: EpochSecret, schedule: EpochSchedule, responsive_miners: Sequence[str]
) -> Reveal:
    return Reveal(
        epoch=epoch,
        seed=secret.seed.hex(),
        salt=secret.salt.hex(),
        schedule=schedule,
        responsive_miners=tuple(sorted(set(responsive_miners))),
    )
