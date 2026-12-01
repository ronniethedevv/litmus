"""D30 field test: the sealed truth and the scoring of the result."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "field_test", Path(__file__).parents[1] / "scripts" / "deploy" / "field_test.py"
)
assert spec and spec.loader
ft = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ft)

TRUTH = {
    "hf-a": {"role": "swap", "file": ft.FILES["swap"], "url": "https://a.example/v1"},
    "hf-b": {"role": "genuine", "file": ft.FILES["genuine"], "url": "https://b.example/v1"},
    "salt": "00" * 16,
    "sealed_utc": "2026-12-15T00:00:00+00:00",
}


def test_seal_changes_if_the_truth_is_relabelled() -> None:
    d = ft.truth_digest(TRUTH)
    flipped = {
        **TRUTH,
        "hf-a": {**TRUTH["hf-a"], "role": "genuine"},
        "hf-b": {**TRUTH["hf-b"], "role": "swap"},
    }
    assert ft.truth_digest(flipped) != d
    assert ft.truth_digest(dict(reversed(list(TRUTH.items())))) == d  # key order irrelevant


def test_analyze_scores_separation() -> None:
    rows = [
        (1, "hf-a", "M1", 0.9, 30),
        (1, "hf-a", "M2", 0.8, 30),
        (1, "hf-b", "M1", 0.2, 30),
        (1, "hf-b", "M2", 0.3, 30),
    ]
    trust = {
        "endpoints": [
            {"endpoint_id": "hf-a", "p_substituted": 0.85, "statement": "x", "auditors": 2},
            {"endpoint_id": "hf-b", "p_substituted": 0.25, "statement": "y", "auditors": 2},
        ]
    }
    r = ft.analyze(TRUTH, rows, trust)
    assert r["verdict_auroc_swap_vs_genuine"] == 1.0
    assert r["network_ranks_swap_above_genuine"] is True
    assert r["endpoints"]["hf-a"]["role"] == "swap" and r["endpoints"]["hf-a"]["verdicts"] == 2
    swapped = {
        "endpoints": [{**trust["endpoints"][0], "p_substituted": 0.1}, trust["endpoints"][1]]
    }
    assert ft.analyze(TRUTH, rows, swapped)["network_ranks_swap_above_genuine"] is False


def test_v1_suffix() -> None:
    assert (
        ft._v1("https://x.endpoints.huggingface.cloud/")
        == "https://x.endpoints.huggingface.cloud/v1"
    )
    assert ft._v1("https://x.cloud/v1") == "https://x.cloud/v1"
