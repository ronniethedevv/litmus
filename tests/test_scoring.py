import math

import pytest

from litmus.scoring import (
    baseline_log_loss,
    clip,
    ema_update,
    log_loss,
    own_share,
    probs_with_missing,
    raw_skill,
    update_scores,
    weights,
)

LO, HI = 0.02, 0.98
# §5.3: K = 10, six substituted.
Y = [1] * 6 + [0] * 4


def _right(p: float) -> list[float]:
    """Report p on the correct side for every task."""
    return [p if y else 1 - p for y in Y]


def test_spec_5_3_worked_example() -> None:
    assert baseline_log_loss(Y, LO, HI) == pytest.approx(0.673, abs=5e-4)
    a = _right(0.9)
    b = _right(0.7)
    c = _right(0.98)
    c[0] = 0.02  # confidently wrong on one substituted task
    d = [0.6] * 10
    e = [0.5] * 10
    ll = {k: log_loss(Y, v, LO, HI) for k, v in zip("ABCDE", (a, b, c, d, e), strict=True)}
    assert ll["A"] == pytest.approx(0.105, abs=5e-4)
    assert ll["B"] == pytest.approx(0.357, abs=5e-4)
    assert ll["C"] == pytest.approx(0.409, abs=5e-4)
    assert ll["D"] == pytest.approx(0.673, abs=5e-4)
    assert ll["E"] == pytest.approx(0.693, abs=5e-4)
    s = {k: raw_skill(Y, v, LO, HI) for k, v in zip("ABCDE", (a, b, c, d, e), strict=True)}
    assert s["A"] == pytest.approx(0.568, abs=5e-4)
    assert s["B"] == pytest.approx(0.316, abs=5e-4)
    assert s["C"] == pytest.approx(0.264, abs=5e-4)
    assert s["D"] == pytest.approx(0.0, abs=1e-12)
    assert s["E"] == pytest.approx(-0.020, abs=5e-4)
    w = weights(s, responsive=s.keys())
    assert round(100 * w["A"], 1) == 49.5
    assert round(100 * w["B"], 1) == 27.6
    assert round(100 * w["C"], 1) == 23.0
    assert w["D"] == pytest.approx(0.0, abs=1e-12)  # float rounding of LL_0 - LL
    assert w["E"] == 0.0
    assert sum(w.values()) == pytest.approx(1.0)


def test_any_constant_report_has_nonpositive_skill() -> None:
    for c in [0.02, 0.1, 0.3, 0.5, 0.6, 0.7, 0.9, 0.98]:
        assert raw_skill(Y, [c] * 10, LO, HI) <= 1e-12


def test_clip_and_bounds() -> None:
    assert clip(0.0, LO, HI) == LO
    assert clip(1.0, LO, HI) == HI
    assert clip(0.4, LO, HI) == 0.4
    with pytest.raises(ValueError):
        clip(0.5, 0.6, 0.4)
    # an extreme wrong report costs -ln(0.02), not infinity
    assert log_loss([1], [0.0], LO, HI) == pytest.approx(-math.log(0.02))


def test_own_share_baseline_edges() -> None:
    assert own_share([1, 0, 0, 0]) == 0.25
    # D14: all-honest -> baseline is the loss of the constant 0.02, so it can't be beaten
    assert baseline_log_loss([0] * 8, LO, HI) == pytest.approx(-math.log(0.98))
    assert baseline_log_loss([1] * 8, LO, HI) == pytest.approx(-math.log(0.98))
    for labels in ([0] * 8, [1] * 8, [1] + [0] * 7):
        for c in [0.02, 0.1, 0.5, 0.9, 0.98]:
            assert raw_skill(labels, [c] * len(labels), LO, HI) <= 1e-12


@pytest.mark.parametrize(
    ("labels", "probs"),
    [([], []), ([2], [0.5]), ([1, 0], [0.5])],
)
def test_input_validation(labels: list[int], probs: list[float]) -> None:
    with pytest.raises(ValueError):
        log_loss(labels, probs, LO, HI)


def test_missing_verdicts_count_as_half() -> None:
    assert probs_with_missing(["a", "b", "c"], {"a": 0.9, "c": 0.1}, 0.5) == [0.9, 0.5, 0.1]


def test_ema_and_update_scores() -> None:
    assert ema_update(1.0, 0.0, 0.2) == pytest.approx(0.8)
    with pytest.raises(ValueError):
        ema_update(0.0, 1.0, 0.0)
    prev = {"a": 0.5, "b": -0.1}
    new = update_scores(prev, {"a": 0.0, "c": 1.0}, alpha=0.2)
    assert new == pytest.approx({"a": 0.4, "b": -0.1, "c": 0.2})  # b not audited: unchanged
    assert prev == {"a": 0.5, "b": -0.1}  # pure


def test_weights_clip_negative_ema_and_fallbacks() -> None:
    assert weights({"a": 0.3, "b": -0.2, "c": 0.1}, ["a", "b", "c"]) == pytest.approx(
        {"a": 0.75, "b": 0.0, "c": 0.25}
    )
    # D21: an offline miner with a high frozen score gets nothing
    assert weights({"a": 0.3, "off": 0.9}, ["a"]) == {"a": 1.0}
    # D26: nobody positive -> everything to the subnet owner, not to placeholder miners
    assert weights({"a": -0.1, "b": 0.0}, ["b", "a", "b"], owner="own") == {"own": 1.0}
    assert weights({"a": -0.1, "b": 0.0}, ["a", "b"]) == {}
    assert weights({"a": -0.1}, [], owner="own") == {"own": 1.0}
    assert weights({}, []) == {}


def test_d21_nonresponsive_scores_decay_and_conflicts_rejected() -> None:
    s = update_scores({"a": 0.5, "off": 0.5, "idle": 0.5}, {"a": 0.5}, 0.2, nonresponsive=["off"])
    assert s == pytest.approx({"a": 0.5, "off": 0.4, "idle": 0.5})  # idle: responsive, unaudited
    for _ in range(30):
        s = update_scores(s, {}, 0.2, nonresponsive=["off"])
    assert s["off"] < 0.001
    with pytest.raises(ValueError):
        update_scores({}, {"a": 0.1}, 0.2, nonresponsive=["a"])
