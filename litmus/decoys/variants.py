"""Map a schedule entry to the model that answers each request (docs/02 §2.1, D10).

| variant      | answered by                                              |
|--------------|----------------------------------------------------------|
| honest       | claimed model (through an all-zero adapter, see below)    |
| perturbed    | claimed model + the task's secret LoRA                   |
| quantized    | epoch quant mix + the task's secret LoRA                 |
| other_family | other-family model + the task's secret LoRA (optional)   |
| mixed(p)     | per request: with prob p the quantized route, else honest |
| evader       | honest if the request is audit-like (§2.3), else quantized |
"""

from __future__ import annotations

import hashlib
import random

from litmus.decoys.engine import Route
from litmus.decoys.substitutes import LoraSpec
from litmus.protocol import ScheduleEntry, Variant

SUPPORTED = frozenset(
    {
        Variant.HONEST,
        Variant.PERTURBED,
        Variant.QUANTIZED,
        Variant.OTHER_FAMILY,
        Variant.MIXED,
        Variant.EVADER,
    }
)


def task_rng(entry: ScheduleEntry) -> random.Random:
    """Secret per-task RNG for per-request choices (mixed routing). Seeded from the task's
    secret lora_seed, so it is reproducible after the reveal."""
    digest = hashlib.sha256(f"litmus-task-rng|{entry.lora_seed}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def honest_route(lora_rank: int) -> Route:
    """Honest answers go through an all-zero LoRA of the same rank: outputs are identical to
    no adapter (results/2026-11-30_zero_lora.json, 0/12 differ) but the compute path and
    adapter swaps match the substitutes', so latency doesn't give substitutes away."""
    return Route("honest", LoraSpec(seed=0, rank=lora_rank, b_std=0.0))


def route_for(
    entry: ScheduleEntry,
    rng: random.Random,
    *,
    lora_rank: int,
    perturbed_b_stds: tuple[float, ...],
    quantized_b_std: float,
    audit_like: bool = False,
) -> Route:
    if entry.real_endpoint or entry.variant is None:
        raise ValueError("real endpoints are not served by the decoy farm")
    if entry.variant is Variant.HONEST:
        return honest_route(lora_rank)
    assert entry.lora_seed is not None  # guaranteed by ScheduleEntry validation (D10)
    lora = LoraSpec(seed=entry.lora_seed, rank=lora_rank, b_std=quantized_b_std)
    match entry.variant:
        case Variant.PERTURBED:  # D15: strength drawn per task from the ladder
            b = perturbed_b_stds[entry.lora_seed % len(perturbed_b_stds)]
            return Route("honest", LoraSpec(seed=entry.lora_seed, rank=lora_rank, b_std=b))
        case Variant.QUANTIZED:
            return Route("quantmix", lora)
        case Variant.OTHER_FAMILY:
            return Route("other", lora)
        case Variant.MIXED:
            assert entry.mixed_p is not None
            return (
                Route("quantmix", lora) if rng.random() < entry.mixed_p else honest_route(lora_rank)
            )
        case Variant.EVADER:
            return honest_route(lora_rank) if audit_like else Route("quantmix", lora)
        case _:  # pragma: no cover - Variant is exhaustive above
            raise NotImplementedError(f"variant {entry.variant} is not supported")
