import statistics
from collections import Counter

import pytest

from litmus.config import LitmusConfig
from litmus.protocol import Variant
from litmus.validator.assign import build_schedule

CFG = LitmusConfig(_env_file=None, other_family_enabled=False)
MINERS = [f"5Miner{i:02d}" for i in range(8)]
SEED = bytes(range(32))


def _sched(epoch: int = 1, seed: bytes = SEED, bh: str = "0xabc", miners=MINERS, cfg=CFG):
    return build_schedule(
        epoch=epoch,
        seed=seed,
        randomness_block=100,
        block_hash=bh,
        responsive_miners=miners,
        cfg=cfg,
    )


def test_deterministic_and_sensitive_to_every_input() -> None:
    a = _sched()
    assert a == _sched()  # anyone can recompute it after the reveal
    assert a.canonical_json() == _sched().canonical_json()
    assert a != _sched(bh="0xabd")
    assert a != _sched(seed=bytes(32))
    assert a != _sched(epoch=2)
    assert _sched(miners=list(reversed(MINERS))) == a  # order of the miner list doesn't matter


def test_audited_subset_and_shape() -> None:
    s = _sched()
    assert len(s.audited_miners) == CFG.n_max_audited
    assert set(s.audited_miners) <= set(MINERS)
    assert len(s.entries) == CFG.k_decoys * CFG.n_max_audited
    assert len({e.token for e in s.entries}) == len(s.entries)
    for m in s.audited_miners:
        assert len(s.entries_for(m)) == CFG.k_decoys
    few = _sched(miners=MINERS[:3])
    assert few.audited_miners == tuple(sorted(MINERS[:3]))
    assert CFG.pi_min <= s.pi <= CFG.pi_max
    assert s.quant_mix_base in CFG.quant_mix_bases and len(s.quant_mix_rules) == 8


def test_every_miner_is_audited_sometimes() -> None:
    counts = Counter(m for e in range(60) for m in _sched(epoch=e).audited_miners)
    assert set(counts) == set(MINERS)
    expected = 60 * CFG.n_max_audited / len(MINERS)
    assert all(abs(c - expected) < 0.5 * expected for c in counts.values())


def test_label_rate_and_variant_mix_follow_config() -> None:
    labels, variants, masked, subs = [], Counter(), 0, 0
    pis = []
    for e in range(400):
        s = _sched(epoch=e)
        pis.append(s.pi)
        for x in s.entries:
            labels.append((x.label, s.pi))
            if x.label == 1:
                subs += 1
                variants[x.variant] += 1
                masked += x.latency_masked
    share = sum(y for y, _ in labels) / len(labels)
    assert abs(share - statistics.mean(pis)) < 0.02
    mix = CFG.effective_variant_mix()
    for name, w in mix.items():
        assert abs(variants[Variant(name)] / subs - w) < 0.03, name
    assert abs(masked / subs - CFG.latency_masked_share) < 0.03
    assert 0.4 < sum(_sched(epoch=e).honest_flash_attn for e in range(200)) / 200 < 0.6


def test_no_miners_or_bad_inputs() -> None:
    s = _sched(miners=[])
    assert s.audited_miners == () and s.entries == ()
    with pytest.raises(ValueError):  # the config itself rejects k_decoys = 0
        _sched(cfg=LitmusConfig(_env_file=None, k_decoys=0))


def test_d23_secret_evader_params_in_committed_ranges_and_vary() -> None:
    seen_r, seen_w, seen_b = set(), [], []
    for e in range(200):
        s = _sched(epoch=e)
        assert s.evader_repeat_r in CFG.evader_repeat_r_choices
        assert CFG.evader_window_s_range[0] <= s.evader_window_s <= CFG.evader_window_s_range[1]
        lo, hi = CFG.evader_burst_factor_range
        assert lo <= s.evader_burst_factor <= hi
        seen_r.add(s.evader_repeat_r)
        seen_w.append(s.evader_window_s)
        seen_b.append(s.evader_burst_factor)
    assert seen_r == set(CFG.evader_repeat_r_choices)
    assert max(seen_w) - min(seen_w) > 600 and max(seen_b) - min(seen_b) > 1.0


def test_real_endpoints_leave_decoys_unchanged_and_verify() -> None:
    from litmus.config import LitmusConfig
    from litmus.validator.assign import build_schedule
    from litmus.validator.commit import EpochSecret, make_commitment, make_reveal
    from litmus.validator.verify import verify_reveal

    cfg = LitmusConfig(_env_file=None, other_family_enabled=False)
    miners = [f"5M{i}" for i in range(7)]
    secret = EpochSecret(seed=bytes(range(32)), salt=bytes(32))
    kw = dict(
        epoch=9,
        seed=secret.seed,
        randomness_block=12,
        block_hash="0xh",
        responsive_miners=miners,
        cfg=cfg,
    )
    plain = build_schedule(**kw)
    pool = ["prov-b", "prov-a", "prov-c", "prov-d"]
    mixed = build_schedule(**kw, real_endpoint_ids=pool)
    decoys = tuple(e for e in mixed.entries if not e.real_endpoint)
    assert decoys == plain.entries  # §2.2 real endpoints use their own PRF stream
    real = [e for e in mixed.entries if e.real_endpoint]
    assert real and all(e.label is None and e.real_endpoint_id in pool for e in real)
    for m in mixed.audited_miners:
        n = sum(1 for e in real if e.miner_hotkey == m)
        assert cfg.m_real_min <= n <= cfg.m_real_max
    assert mixed.real_endpoint_ids == tuple(sorted(pool))
    c = make_commitment(9, secret, 9, miners, cfg)
    c = c.model_copy(update={"randomness_block": 12})
    r = make_reveal(9, secret, mixed, miners)
    assert verify_reveal(c, r, chain_block_hash="0xh", cfg=cfg).checks["derivation"]
    swapped = mixed.model_copy(update={"real_endpoint_ids": ("prov-a",)})
    bad = r.model_copy(update={"schedule": swapped})
    assert not verify_reveal(c, bad, chain_block_hash="0xh", cfg=cfg).checks["derivation"]
