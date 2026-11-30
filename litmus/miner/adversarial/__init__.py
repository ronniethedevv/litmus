"""Miner strategies for the simulator and demo (docs/02 §6, §8): the reference RUT auditor and
the adversarial baselines lazy, random, copier, naive_repeat and timing_only."""

from litmus.miner.adversarial.strategies import (
    Copier,
    EpochContext,
    Lazy,
    LoglikAuditor,
    NaiveRepeat,
    OptionalStopper,
    Probe,
    RandomMiner,
    Rotating,
    RutAuditor,
    Strategy,
    TimingOnly,
)

__all__ = [
    "Copier",
    "EpochContext",
    "Lazy",
    "LoglikAuditor",
    "NaiveRepeat",
    "OptionalStopper",
    "Probe",
    "RandomMiner",
    "Rotating",
    "RutAuditor",
    "Strategy",
    "TimingOnly",
]
