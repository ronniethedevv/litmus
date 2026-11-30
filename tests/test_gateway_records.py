"""Gate 2 M1: the gateway publishes commitments and reveals from the store."""

from __future__ import annotations

from fastapi.testclient import TestClient

from litmus.config import LitmusConfig
from litmus.gateway.router import Gateway, GatewayConfig, create_gateway_app
from litmus.protocol import Commitment
from litmus.validator.commit import EpochSecret, make_commitment
from litmus.validator.store import Store


def _gw() -> Gateway:
    cfg = GatewayConfig("m", 0.7, 32, 512)
    return Gateway(cfg, len, None, None)  # type: ignore[arg-type]


def test_commitment_then_reveal_404_until_revealed() -> None:
    cfg = LitmusConfig()
    store = Store()
    c = make_commitment(720, EpochSecret.new(), 720, ["a", "b"], cfg)
    store.save_commitment(c)
    client = TestClient(create_gateway_app(_gw(), store))
    assert client.get("/epochs/latest").json() == {"epoch": 720}
    got = client.get("/epochs/720/commitment")
    assert got.status_code == 200
    assert Commitment.model_validate(got.json()) == c
    assert client.get("/epochs/720/reveal").status_code == 404
    assert client.get("/epochs/1/commitment").status_code == 404


def test_no_records_routes_without_store() -> None:
    client = TestClient(create_gateway_app(_gw()))
    assert client.get("/epochs/latest").status_code == 404
