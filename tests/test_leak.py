import subprocess
import sys

from litmus.sim.leak import Sample, analyse, binom_sf, response_features, wilson


def test_stats_helpers() -> None:
    lo, hi = wilson(50, 100)
    assert lo < 0.5 < hi and lo > 0.39 and hi < 0.61
    assert wilson(0, 0) == (0.0, 1.0)
    assert abs(binom_sf(0, 10, 0.3) - 1.0) < 1e-12
    assert abs(binom_sf(10, 10, 0.5) - 0.5**10) < 1e-12


def test_classifier_has_power_against_a_planted_leak() -> None:
    samples = []
    for g in range(60):
        label = g % 2
        for r in range(3):
            f = response_features(
                200,
                {"x-v": str(label), "content-length": str(r)},
                {
                    "id": "chatcmpl-ab",
                    "object": "chat.completion",
                    "model": "m",
                    "created": 100,
                    "usage": {"prompt_tokens": 3},
                    "choices": [{"index": 0}],
                },
                request_time=100.0,
                prompt_idx=r,
            )
            samples.append(Sample(f"g{g}", "ok", f, label))
    res = analyse(samples)
    assert res["best"]["feature"] in ("headers", "ALL_FEATURES")
    assert res["best"]["accuracy"] == 1.0
    assert res["best"]["p_value_vs_chance"] < 1e-6
    assert res["cv_accuracy_by_feature"]["model"] <= 0.55  # constant field: no signal


def test_fake_stack_leak_test_end_to_end(tmp_path: object) -> None:
    import json
    from pathlib import Path

    out_dir = Path(str(tmp_path))
    cmd = [
        sys.executable,
        "scripts/leak_test.py",
        "--engine",
        "fake",
        "--decoys",
        "30",
        "--real",
        "8",
        "--out-dir",
        str(out_dir),
    ]
    out = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=300)
    assert "wrote" in out.stdout
    res = json.loads(sorted(out_dir.glob("*_leak_test_fake.json"))[-1].read_text())
    for k in ("label_honest_vs_substituted", "variant_multiclass", "decoy_vs_real"):
        assert res[k]["best"]["accuracy"] <= res[k]["chance_accuracy"] + 1e-9
        assert res[k]["best"]["p_value_vs_chance"] > 0.05
