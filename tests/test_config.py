import pytest
from pydantic import ValidationError

from litmus.config import LitmusConfig


def test_defaults_match_spec_section_9() -> None:
    c = LitmusConfig(_env_file=None)
    assert c.claimed_model == "Qwen2.5-0.5B-Instruct-Q8_0"
    assert (c.k_decoys, c.budget_b, c.max_tokens) == (8, 30, 32)
    assert (c.pi_min, c.pi_max) == (0.5, 0.7)
    assert (c.clip_lo, c.clip_hi) == (0.02, 0.98)
    assert c.ema_alpha == 0.2
    assert (c.evader_repeat_r, c.evader_window_s) == (3, 600)
    assert c.mixed_p == (0.1, 0.3, 0.5)
    assert c.audit_deadline_s == 45 * 60
    assert c.latency_masked_share == 1.0  # D22
    assert c.n_max_audited == 5
    assert c.t_min == 0.7
    assert c.lora_rank == 8
    assert c.honest_flash_attn_toggle is True
    assert (c.m_real_min, c.m_real_max) == (0, 3)
    assert c.missing_p == 0.5
    assert (c.evader_burst_floor, c.evader_burst_factor, c.evader_burst_window_s) == (4, 2.0, 60)
    assert c.benchmark_prompts_per_source == 500
    assert c.trust_min_percentile == 25.0
    assert c.netuid is None
    assert c.variant_mix == {
        "quantized": 0.203125,
        "perturbed": 0.203125,
        "mixed": 0.1625,
        "evader": 0.35,
        "other_family": 0.08125,
    }


def test_burst_threshold_spec_formula() -> None:
    # D13: 2 * 30 req * 60 s / 2700 s = 1.33 -> floor 4
    assert LitmusConfig(_env_file=None).evader_burst_threshold() == 4
    # 2 * 120 * 60 / 2700 = 5.33 -> 5
    assert LitmusConfig(_env_file=None, budget_b=120).evader_burst_threshold() == 5


def test_other_family_disabled_moves_share_to_perturbed() -> None:
    mix = LitmusConfig(_env_file=None, other_family_enabled=False).effective_variant_mix()
    assert "other_family" not in mix
    assert mix["perturbed"] == pytest.approx(0.203125 + 0.08125)
    assert sum(mix.values()) == pytest.approx(1.0)


def test_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LITMUS_K_DECOYS", "7")
    assert LitmusConfig(_env_file=None).k_decoys == 7


@pytest.mark.parametrize(
    "kwargs",
    [
        {"clip_lo": 0.6, "clip_hi": 0.4},
        {"pi_min": 0.7, "pi_max": 0.5},
        {"m_real_min": 3, "m_real_max": 1},
        {"variant_mix": {"quantized": 1.0, "bogus": 0.0}},
        {"variant_mix": {"quantized": 0.5}},
        {"mixed_p": (0.0, 0.5)},
    ],
)
def test_invalid_configs_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        LitmusConfig(_env_file=None, **kwargs)
