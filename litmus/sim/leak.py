"""Metadata leak test (docs/02 §2.1 hard rule; §6 rows 5-6; D7; roadmap P1-T06).

Collects, through the real gateway, every response field that is constant by design and
tries to predict a target (label, variant, or decoy-vs-real) from it:
  headers, id prefix/length/charset, object, model, system_fingerprint, created offset,
  prompt_tokens for a fixed prompt, and the status/body/headers of 400, 413 and 429 errors.
Completion text, completion length, finish_reason and latency are real model signals, not
leaks (D7), and are excluded.

Classifiers: one lookup-table classifier per feature and one over all features jointly
(predict the training-fold majority target for the observed value; unseen values get the
global training majority). 5-fold cross-validation grouped by endpoint. Accuracy is compared
to the majority-class rate with a Wilson 95% interval and a one-sided binomial test.
"""

from __future__ import annotations

import math
import random
import re
from collections import Counter
from collections.abc import Hashable, Sequence
from dataclasses import dataclass
from typing import Any

IGNORED_HEADERS = frozenset({"date", "content-length"})  # transport-level, value varies
_HEX = re.compile(r"^[0-9a-f]+$")


def response_features(
    status: int, headers: dict[str, str], body: Any, *, request_time: float, prompt_idx: int
) -> dict[str, Hashable]:
    """Constant-by-design features of one response."""
    h = tuple(
        sorted((k.lower(), v) for k, v in headers.items() if k.lower() not in IGNORED_HEADERS)
    )
    f: dict[str, Hashable] = {"status": status, "headers": h}
    if status == 200:
        rid = str(body.get("id", ""))
        prefix, _, rest = rid.partition("-")
        f.update(
            id_shape=(prefix, len(rid), bool(_HEX.match(rest))),
            object=body.get("object"),
            model=body.get("model"),
            system_fingerprint=body.get("system_fingerprint"),
            created_offset=int(body.get("created", 0)) - int(request_time),
            prompt_tokens=(prompt_idx, body.get("usage", {}).get("prompt_tokens")),
            keys=tuple(sorted(body)),
            choice_keys=tuple(sorted(body["choices"][0])) if body.get("choices") else (),
        )
    else:
        f["error_body"] = repr(sorted(body.items())) if isinstance(body, dict) else repr(body)
    return f


@dataclass(frozen=True)
class Sample:
    group: str  # the endpoint token (CV folds never split a group)
    kind: str  # "ok", "e400", "e413", "e429"
    features: dict[str, Hashable]
    target: Hashable


def _majority(xs: Sequence[Hashable]) -> Hashable:
    return Counter(xs).most_common(1)[0][0]


def cv_accuracy(samples: Sequence[Sample], feature: str | None, folds: int, seed: int) -> float:
    """Grouped k-fold accuracy of a lookup-table classifier on one feature (None = all)."""
    groups = sorted({s.group for s in samples})
    random.Random(seed).shuffle(groups)
    fold_of = {g: i % folds for i, g in enumerate(groups)}

    def key(s: Sample) -> Hashable:
        if feature is None:
            return (s.kind, tuple(sorted(s.features.items(), key=lambda kv: kv[0])))
        return (s.kind, s.features.get(feature))

    correct = 0
    for k in range(folds):
        train = [s for s in samples if fold_of[s.group] != k]
        test = [s for s in samples if fold_of[s.group] == k]
        if not train or not test:
            continue
        default = _majority([s.target for s in train])
        table: dict[Hashable, list[Hashable]] = {}
        for s in train:
            table.setdefault(key(s), []).append(s.target)
        for s in test:
            pred = _majority(table[key(s)]) if key(s) in table else default
            correct += pred == s.target
    return correct / len(samples)


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def binom_sf(k: int, n: int, p: float) -> float:
    """P[X >= k] for X ~ Binomial(n, p)."""
    return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))


def analyse(samples: Sequence[Sample], *, folds: int = 5, seed: int = 0) -> dict[str, Any]:
    n = len(samples)
    chance = Counter(s.target for s in samples).most_common(1)[0][1] / n
    names = sorted({f for s in samples for f in s.features})
    accs = {f: cv_accuracy(samples, f, folds, seed) for f in names}
    accs["ALL_FEATURES"] = cv_accuracy(samples, None, folds, seed)
    best_name = max(accs, key=lambda f: accs[f])
    best = accs[best_name]
    k = round(best * n)
    distinct = {f: len({s.features.get(f) for s in samples if f in s.features}) for f in names}
    per_kind_distinct = {
        kind: {
            f: len({s.features.get(f) for s in samples if s.kind == kind and f in s.features})
            for f in names
            if any(s.kind == kind and f in s.features for s in samples)
        }
        for kind in sorted({s.kind for s in samples})
    }
    return {
        "n_samples": n,
        "n_groups": len({s.group for s in samples}),
        "target_counts": {str(t): c for t, c in Counter(s.target for s in samples).items()},
        "chance_accuracy": chance,
        "cv_accuracy_by_feature": accs,
        "best": {
            "feature": best_name,
            "accuracy": best,
            "wilson95": wilson(k, n),
            "p_value_vs_chance": binom_sf(k, n, chance),
        },
        "distinct_values_per_feature_within_kind": per_kind_distinct,
        "distinct_values_per_feature_overall": distinct,
    }


async def collect(
    client: Any,
    endpoints: Sequence[tuple[str, dict[str, Hashable]]],
    prompts: Sequence[str],
    *,
    budget: int,
    long_prompt: str,
    max_tokens: int,
    clock: Any,
) -> list[tuple[str, str, dict[str, Hashable], dict[str, Hashable]]]:
    """Probe every endpoint through the gateway: ``budget`` successful requests, one 400,
    one 413 (neither charged), then one 429. Returns (token, kind, features, targets)."""
    out = []

    async def call(token: str, body: Any, prompt_idx: int) -> tuple[str, dict[str, Hashable]]:
        t = clock()
        if isinstance(body, bytes):
            r = await client.post(f"/e/{token}/v1/chat/completions", content=body)
        else:
            r = await client.post(f"/e/{token}/v1/chat/completions", json=body)
        kind = {200: "ok", 400: "e400", 413: "e413", 429: "e429"}.get(r.status_code, "other")
        f = response_features(
            r.status_code, dict(r.headers), r.json(), request_time=t, prompt_idx=prompt_idx
        )
        return kind, f

    for token, targets in endpoints:
        reqs: list[tuple[Any, int]] = []
        for i in range(budget):
            p = prompts[i % len(prompts)]
            reqs.append(
                (
                    {"messages": [{"role": "user", "content": p}], "max_tokens": max_tokens},
                    i % len(prompts),
                )
            )
        reqs.insert(min(2, len(reqs)), (b"{not json", -1))
        reqs.insert(
            min(3, len(reqs)), ({"messages": [{"role": "user", "content": long_prompt}]}, -1)
        )
        reqs.append(({"messages": [{"role": "user", "content": prompts[0]}]}, 0))  # -> 429
        for body, idx in reqs:
            kind, f = await call(token, body, idx)
            out.append((token, kind, f, targets))
    return out
