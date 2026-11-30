import json

import pytest
from pydantic import ValidationError

from litmus.protocol import (
    AuditBatch,
    AuditTask,
    AuditVerdict,
    Commitment,
    EpochSchedule,
    Reveal,
    ScheduleEntry,
    Variant,
    VerdictBatch,
    canonical_json,
    compute_h_seed,
)

TOK = "a" * 32
SEED = bytes(range(32))
SALT = bytes(range(32, 64))


def _task(token: str = TOK) -> AuditTask:
    return AuditTask(
        token=token,
        endpoint_url=f"http://gw/e/{token}/v1",
        claimed_model="Qwen2.5-0.5B-Instruct-Q8_0",
        budget_b=30,
        max_tokens=32,
    )


def _schedule() -> EpochSchedule:
    return EpochSchedule(
        epoch=7,
        randomness_block=1003,
        randomness_block_hash="0x" + "ab" * 32,
        pi=0.6,
        audited_miners=("m1", "m2"),
        honest_flash_attn=True,
        quant_mix_rules=((r"blk\.3\.ffn_.*", "Q4_0"),),
        entries=(
            ScheduleEntry(token="t" * 20, miner_hotkey="m1", variant=Variant.HONEST),
            ScheduleEntry(
                token="u" * 20,
                miner_hotkey="m1",
                variant=Variant.MIXED,
                mixed_p=0.3,
                lora_seed=11,
                latency_masked=True,
            ),
            ScheduleEntry(
                token="v" * 20, miner_hotkey="m2", variant=Variant.QUANTIZED, lora_seed=12
            ),
            ScheduleEntry(token="w" * 20, miner_hotkey="m2", real_endpoint=True),
        ),
    )


@pytest.mark.parametrize(
    "obj",
    [
        _task(),
        AuditBatch(epoch=7, h_seed="0" * 64, deadline_unix=1.7e9, tasks=(_task(),)),
        AuditVerdict(token=TOK, p_substituted=0.83, variant_guess="mixed", n_queries=27),
        VerdictBatch(
            epoch=7,
            miner_hotkey="m1",
            verdicts=(AuditVerdict(token=TOK, p_substituted=0.1, n_queries=3),),
        ),
        _schedule(),
        Commitment(
            epoch=7,
            h_seed="f" * 64,
            randomness_block=1003,
            miners_hash="a" * 64,
            config_hash="b" * 64,
        ),
        Reveal(epoch=7, seed=SEED.hex(), salt=SALT.hex(), schedule=_schedule()),
    ],
)
def test_json_round_trip(obj: object) -> None:
    cls = type(obj)
    raw = obj.model_dump_json()  # type: ignore[attr-defined]
    assert cls.model_validate_json(raw) == obj  # type: ignore[attr-defined]


def test_labels() -> None:
    s = _schedule()
    assert [e.label for e in s.entries] == [0, 1, 1, None]
    assert [e.token for e in s.entries_for("m2")] == ["v" * 20, "w" * 20]


def test_canonical_json_is_deterministic_and_compact() -> None:
    s = _schedule()
    a = s.canonical_json()
    assert a == EpochSchedule.model_validate_json(a).canonical_json()
    assert " " not in a.replace(r"blk\\.3\\.ffn_.*", "")  # no whitespace separators
    assert list(json.loads(a)) == sorted(json.loads(a))
    assert canonical_json({"b": 1, "a": "é"}) == '{"a":"é","b":1}'


def test_commitment_reveal_matches_and_detects_tampering() -> None:
    h = compute_h_seed(7, SEED, SALT)
    c = Commitment(
        epoch=7, h_seed=h, randomness_block=1003, miners_hash="a" * 64, config_hash="b" * 64
    )
    r = Reveal(epoch=7, seed=SEED.hex(), salt=SALT.hex(), schedule=_schedule())
    assert r.matches(c)
    bad_seed = Reveal(epoch=7, seed=bytes(32).hex(), salt=SALT.hex(), schedule=_schedule())
    assert not bad_seed.matches(c)
    assert not r.matches(c.model_copy(update={"epoch": 8}))
    assert not r.matches(c.model_copy(update={"randomness_block": 1004}))


def test_h_seed_input_checks() -> None:
    with pytest.raises(ValueError):
        compute_h_seed(1, b"short", SALT)
    with pytest.raises(ValueError):
        compute_h_seed(-1, SEED, SALT)
    assert compute_h_seed(1, SEED, SALT) != compute_h_seed(2, SEED, SALT)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"variant": None},  # decoy without variant
        {"variant": Variant.MIXED, "lora_seed": 1},  # mixed without mixed_p
        {"variant": Variant.QUANTIZED, "mixed_p": 0.1, "lora_seed": 1},  # mixed_p on non-mixed
        {"variant": Variant.HONEST, "latency_masked": True},
        {"variant": Variant.HONEST, "lora_seed": 3},
        {"variant": Variant.PERTURBED},  # substituted without per-task LoRA (D10)
        {"real_endpoint": True, "variant": Variant.HONEST},
        {"real_endpoint": True, "lora_seed": 1},
    ],
)
def test_invalid_schedule_entries(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ScheduleEntry(token=TOK, miner_hotkey="m1", **kwargs)


def test_schedule_consistency_checks() -> None:
    e = ScheduleEntry(token=TOK, miner_hotkey="m9", variant=Variant.HONEST)
    base = _schedule().model_dump()
    with pytest.raises(ValidationError):  # miner not in audited subset
        EpochSchedule(**{**base, "entries": [e]})
    with pytest.raises(ValidationError):  # duplicate token
        EpochSchedule(**{**base, "entries": [base["entries"][0]] * 2})
    with pytest.raises(ValidationError):  # duplicate audited miner
        EpochSchedule(**{**base, "audited_miners": ["m1", "m1", "m2"]})
    with pytest.raises(ValidationError):  # reveal epoch mismatch
        Reveal(epoch=8, seed=SEED.hex(), salt=SALT.hex(), schedule=_schedule())


@pytest.mark.parametrize(
    "kwargs",
    [
        {"p_substituted": 1.2},
        {"p_substituted": float("nan")},
        {"n_queries": -1},
        {"variant_guess": "swapped"},
        {"token": "short"},
        {"token": "bad token with spaces!!"},
    ],
)
def test_invalid_verdicts(kwargs: dict[str, object]) -> None:
    base: dict[str, object] = {"token": TOK, "p_substituted": 0.5, "n_queries": 1}
    with pytest.raises(ValidationError):
        AuditVerdict(**{**base, **kwargs})


def test_batches_reject_duplicates_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        AuditBatch(epoch=1, h_seed="0" * 64, deadline_unix=1.0, tasks=(_task(), _task()))
    v = AuditVerdict(token=TOK, p_substituted=0.5, n_queries=1)
    with pytest.raises(ValidationError):
        VerdictBatch(epoch=1, miner_hotkey="m", verdicts=(v, v))
    with pytest.raises(ValidationError):
        AuditVerdict.model_validate({"token": TOK, "p_substituted": 0.5, "n_queries": 1, "x": 1})
