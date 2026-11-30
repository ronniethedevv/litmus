"""P4-T03 / §7: trust scores for real endpoints, the endpoint list loader and the API."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from litmus.config import LitmusConfig
from litmus.gateway.real import load_real_endpoints
from litmus.gateway.router import Gateway, GatewayConfig, create_gateway_app
from litmus.report.trust import eligible_auditors, statement, trust_scores
from litmus.validator.commit import EpochSecret, make_commitment
from litmus.validator.store import Store

CFG = LitmusConfig(_env_file=None)


def _store() -> Store:
    st = Store()
    st.save_commitment(make_commitment(720, EpochSecret.new(), 720, ["A"], CFG))
    # current smoothed skill: A and B qualify, C is positive but below the 25th percentile,
    # D is negative
    st.save_scores({"A": 0.30, "B": 0.10, "C": 0.01, "D": -0.2})
    st.save_real_verdicts(
        720,
        [
            ("prov-x", "A", 0.97, 30),
            ("prov-x", "B", 0.85, 30),
            ("prov-x", "C", 0.0, 30),  # ignored: below the percentile cut
            ("prov-x", "D", 0.0, 30),  # ignored: negative skill
            ("prov-y", "D", 1.0, 30),  # only unqualified auditors
        ],
    )
    return st


def test_eligible_auditors_cut() -> None:
    assert set(eligible_auditors({"A": 0.3, "B": 0.1, "C": 0.01, "D": -0.2}, 25.0)) == {"A", "B"}
    assert eligible_auditors({"D": -0.1}, 25.0) == {}


def test_trust_is_the_skill_weighted_mean_of_qualified_auditors() -> None:
    t = trust_scores(_store(), CFG, {"prov-x": "model-x"})
    x = next(e for e in t["endpoints"] if e["endpoint_id"] == "prov-x")
    assert x["p_substituted"] == pytest.approx((0.30 * 0.97 + 0.10 * 0.85) / 0.40)  # 0.94
    assert x["auditors"] == 2 and x["verdicts"] == 2 and x["queries"] == 60
    assert x["statement"] == "inconsistent with the reference model"
    assert x["provider_model"] == "model-x"
    y = next(e for e in t["endpoints"] if e["endpoint_id"] == "prov-y")
    assert y["p_substituted"] is None and y["statement"] == "no qualified auditors yet"


def test_statement_is_statistical() -> None:
    assert statement(0.05, CFG) == "consistent with the reference model"
    assert statement(0.5, CFG) == "inconclusive"
    for p in (0.0, 0.5, 1.0):
        assert "cheat" not in statement(p, CFG)


def test_trust_api_routes() -> None:
    st = _store()
    gw = Gateway(GatewayConfig("m", 0.7, 32, 512), len, None, None)  # type: ignore[arg-type]
    client = TestClient(create_gateway_app(gw, st, lambda: trust_scores(st, CFG)))
    assert {e["endpoint_id"] for e in client.get("/trust").json()["endpoints"]} == {
        "prov-x",
        "prov-y",
    }
    one = client.get("/trust/prov-x").json()
    assert one["endpoint_id"] == "prov-x" and "method" in one
    assert client.get("/trust/nope").status_code == 404


def test_real_endpoint_list_validation(tmp_path: Path) -> None:
    p = tmp_path / "eps.json"
    good = {
        "id": "prov-x",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "some/model",
        "api_key_env": "OPENROUTER_API_KEY",
        "extra_body": {"provider": {"order": ["X"], "allow_fallbacks": False}},
    }
    p.write_text(json.dumps([good]))
    (ep,) = load_real_endpoints(p)
    assert ep.api_key_env == "OPENROUTER_API_KEY" and ep.extra_body["provider"]["order"] == ["X"]
    assert load_real_endpoints(None) == []
    for bad in (
        {**good, "base_url": "http://plain.example/v1"},  # keys only over https
        {**good, "id": "Has Spaces"},
        {**good, "extra_body": {"temperature": 0}},  # can't undo the T_min floor
    ):
        p.write_text(json.dumps([bad]))
        with pytest.raises(ValueError):
            load_real_endpoints(p)
    p.write_text(json.dumps([good, good]))
    with pytest.raises(ValueError):
        load_real_endpoints(p)
