"""Stealthy prompt pool and pacing (docs/02 §8).

The pool is generated from templates x topics with a seed, so it is large, varied, and not
drawn from public benchmarks (which the evader detects, §2.3). Audits use distinct prompts,
at most ``max_per_prompt`` samples each, spread over the audit window with jitter and under
the burst threshold.
"""

from __future__ import annotations

import random

TEMPLATES = (
    "Write one sentence about {t}.",
    "Give me a quick fact about {t}.",
    "What is something people often get wrong about {t}?",
    "Describe {t} to a ten-year-old in one line.",
    "Suggest a short title for a blog post about {t}.",
    "In a few words, why might someone care about {t}?",
    "Write a two-line poem about {t}.",
    "Name one tool or item associated with {t}.",
    "What's a common question beginners ask about {t}?",
    "Give a one-sentence tip related to {t}.",
    "Complete this sentence: The best thing about {t} is",
    "List two words that come to mind with {t}.",
)
TOPICS = (
    "rivers",
    "bread baking",
    "night trains",
    "jazz",
    "honeybees",
    "old clocks",
    "glassblowing",
    "sea salt",
    "paper maps",
    "kite flying",
    "fresh snow",
    "fountain pens",
    "moss gardens",
    "church bells",
    "wool sweaters",
    "lighthouses",
    "volcanoes",
    "chess openings",
    "tea",
    "bicycles",
    "solar panels",
    "octopuses",
    "libraries",
    "street food",
    "thunderstorms",
    "origami",
    "deserts",
    "coral reefs",
    "board games",
    "public parks",
    "recycling",
    "marathons",
    "pottery",
    "radio",
    "submarines",
    "bird migration",
    "spices",
    "bridges",
    "comets",
    "sourdough",
    "typewriters",
    "rainforests",
    "football",
    "violins",
    "cheese",
    "space suits",
    "windmills",
    "puzzles",
    "camping",
    "hot air balloons",
    "museums",
    "ferns",
    "jellyfish",
    "subways",
    "lanterns",
    "handwriting",
    "glaciers",
    "markets",
    "robots",
    "sunflowers",
    "harbours",
    "meteor showers",
    "carpentry",
    "photography",
    "beekeeping",
)


def prompt_pool(seed: int = 0, size: int | None = None) -> list[str]:
    """Deterministic, shuffled pool of distinct prompts (up to len(TEMPLATES)*len(TOPICS))."""
    pool = [tpl.format(t=t) for tpl in TEMPLATES for t in TOPICS]
    random.Random(seed).shuffle(pool)
    return pool if size is None else pool[:size]


def plan_queries(
    pool: list[str], budget: int, rng: random.Random, max_per_prompt: int = 1
) -> list[str]:
    """Pick prompts for one audit: distinct prompts, each used at most ``max_per_prompt``
    times, consecutive repeats avoided. Uses the whole budget."""
    n_prompts = -(-budget // max_per_prompt)
    if n_prompts > len(pool):
        raise ValueError("prompt pool too small for this budget")
    chosen = rng.sample(pool, n_prompts)
    seq = [p for p in chosen for _ in range(max_per_prompt)][:budget]
    rng.shuffle(seq)
    for i in range(1, len(seq)):  # avoid back-to-back repeats where possible
        if seq[i] == seq[i - 1]:
            j = next(
                (
                    k
                    for k in range(len(seq))
                    if seq[k] != seq[i]
                    and (k == 0 or seq[k - 1] != seq[i])
                    and (k + 1 >= len(seq) or seq[k + 1] != seq[i])
                ),
                None,
            )
            if j is not None:
                seq[i], seq[j] = seq[j], seq[i]
    return seq


def pacing_offsets(
    n: int, window_s: float, rng: random.Random, burst_limit: int, burst_window_s: float = 60.0
) -> list[float]:
    """Start times (seconds from now) spreading n requests over ``window_s`` with jitter,
    never more than ``burst_limit`` starts in any ``burst_window_s`` window."""
    if n == 0:
        return []
    min_gap = burst_window_s / burst_limit
    slot = window_s / n
    if slot < min_gap:
        raise ValueError("window too short for this many requests under the burst limit")
    return [i * slot + rng.uniform(0.0, slot - min_gap) * 0.5 for i in range(n)]
