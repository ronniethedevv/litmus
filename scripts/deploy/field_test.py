"""Hugging Face field test (D30): two real third-party-hosted endpoints in the live run.

One endpoint serves the genuine claimed model (Qwen2.5-0.5B-Instruct Q8_0), the other quietly
serves a cheaper 4-bit quantization (Q4_0). Miners audit both as ordinary unscored real
endpoints (docs/02 §2.2) without knowing which is which. The truth is sealed before the run:

  python scripts/deploy/field_test.py setup    # asks for the 2 endpoint URLs, assigns hf-a /
                                               # hf-b at random, writes the endpoint list, seals
                                               # the truth (hash on chain, channel 2)
  python scripts/deploy/field_test.py ping     # one test request to each endpoint
  python scripts/deploy/field_test.py report   # after the run: check the seal, score the result

Needs HF_TOKEN in ~/.litmus/secrets.env (mode 600). Testnet only.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import secrets
import statistics
import sys
from pathlib import Path
from typing import Any

L = Path.home() / ".litmus"
ENDPOINTS = L / "real_endpoints.json"
TRUTH = L / "field_test_truth.json"  # secret until the report; never commit before the run ends
SEAL = L / "field_test_seal.json"
MODEL = "qwen2.5-0.5b-instruct"
FILES = {"genuine": "qwen2.5-0.5b-instruct-q8_0.gguf", "swap": "qwen2.5-0.5b-instruct-q4_0.gguf"}
SEAL_CHANNEL = 2  # 0 = epoch commitments, 1 = timelocked secrets (D28)


def _token() -> str:
    tok = os.environ.get("HF_TOKEN", "")
    if not tok and (L / "secrets.env").exists():
        for line in (L / "secrets.env").read_text().splitlines():
            if line.startswith("HF_TOKEN="):
                tok = line.split("=", 1)[1].strip()
    if not tok:
        sys.exit("HF_TOKEN missing: put HF_TOKEN=... in ~/.litmus/secrets.env (chmod 600)")
    return tok


def truth_digest(truth: dict[str, Any]) -> str:
    blob = json.dumps(truth, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def _v1(url: str) -> str:
    url = url.strip().rstrip("/")
    return url if url.endswith("/v1") else url + "/v1"


def setup() -> None:
    if TRUTH.exists():
        sys.exit(f"{TRUTH} exists: the field test is already set up (delete it to start over)")
    print("Paste the endpoint URL serving the GENUINE model (q8_0):")
    genuine = _v1(input("> "))
    print("Paste the endpoint URL serving the CHEAP swap (q4_0):")
    swap = _v1(input("> "))
    for u in (genuine, swap):
        if not u.startswith("https://"):
            sys.exit(f"not an https URL: {u}")
    order = ["genuine", "swap"]
    secrets.SystemRandom().shuffle(order)  # which one becomes hf-a is a coin flip
    urls = {"genuine": genuine, "swap": swap}
    truth = {
        "hf-a": {"role": order[0], "file": FILES[order[0]], "url": urls[order[0]]},
        "hf-b": {"role": order[1], "file": FILES[order[1]], "url": urls[order[1]]},
        "salt": secrets.token_hex(16),
        "sealed_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
    }
    L.mkdir(mode=0o700, exist_ok=True)
    eps = [
        {"id": eid, "base_url": truth[eid]["url"], "model": MODEL, "api_key_env": "HF_TOKEN"}
        for eid in ("hf-a", "hf-b")
    ]
    ENDPOINTS.write_text(json.dumps(eps, indent=2))
    old = os.umask(0o077)
    try:
        TRUTH.write_text(json.dumps(truth, indent=2))
    finally:
        os.umask(old)
    digest = truth_digest(truth)
    seal: dict[str, Any] = {"sha256": digest, "sealed_utc": truth["sealed_utc"]}
    try:
        seal.update(_seal_on_chain(digest))
    except Exception as e:
        print(f"warning: on-chain seal failed ({e!r}); commit the hash below to the repo instead")
    SEAL.write_text(json.dumps(seal, indent=2))
    print(f"\nSealed. Truth hash: {digest}")
    print(f"Endpoint list for the validator: {ENDPOINTS}")
    print("Commit this hash to the repo before the run starts, then restart the services:")
    print("  bash scripts/deploy/services.sh install && bash scripts/deploy/services.sh restart")


def _seal_on_chain(digest: str) -> dict[str, Any]:
    import bittensor as bt

    netuid = int((L / "netuid").read_text().strip())
    wallet = bt.Wallet(os.environ.get("LITMUS_WALLET", "litmus-owner"), "default")
    os.environ.setdefault("BT_WALLET_PASSWORD_FILE", str(L / "coldkey.pw"))
    client = bt.Subtensor("test")
    res = client.execute(
        bt.SetChannelCommitment(
            netuid=netuid, channel=SEAL_CHANNEL, data=json.dumps({"field_test": digest})
        ),
        wallet,
    )
    if not getattr(res, "success", False):
        raise RuntimeError(getattr(res, "message", res))
    return {
        "netuid": netuid,
        "channel": SEAL_CHANNEL,
        "hotkey": wallet.hotkey.ss58_address,
        "extrinsic": str(getattr(res, "extrinsic_id", "")),
    }


def ping() -> None:
    import httpx

    tok = _token()
    for ep in json.loads(ENDPOINTS.read_text()):
        try:
            r = httpx.post(
                f"{ep['base_url']}/chat/completions",
                headers={"Authorization": f"Bearer {tok}"},
                json={
                    "model": ep["model"],
                    "messages": [{"role": "user", "content": "Say hello in five words."}],
                    "max_tokens": 16,
                    "temperature": 0.7,
                },
                timeout=120.0,
            )
            ok = r.status_code == 200 and r.json()["choices"][0]["message"]["content"]
            print(f"{ep['id']}: {'OK' if ok else 'FAIL'} (HTTP {r.status_code})")
        except Exception as e:
            print(f"{ep['id']}: FAIL ({type(e).__name__}: {e})")


def auroc(pos: list[float], neg: list[float]) -> float | None:
    """P(a swap verdict > a genuine verdict); ties count half."""
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def analyze(
    truth: dict[str, Any], rows: list[tuple[int, str, str, float, int]], trust: dict[str, Any]
) -> dict[str, Any]:
    role = {eid: truth[eid]["role"] for eid in ("hf-a", "hf-b")}
    by_role: dict[str, list[float]] = {"genuine": [], "swap": []}
    for _, eid, _, p, _ in rows:
        if eid in role:
            by_role[role[eid]].append(p)
    t = {e["endpoint_id"]: e for e in trust.get("endpoints", [])}
    per = {}
    for eid in ("hf-a", "hf-b"):
        ps = [p for _, e, _, p, _ in rows if e == eid]
        per[eid] = {
            "role": role[eid],
            "file": truth[eid]["file"],
            "verdicts": len(ps),
            "mean_p_all_miners": statistics.mean(ps) if ps else None,
            "network_p_substituted": t.get(eid, {}).get("p_substituted"),
            "network_statement": t.get(eid, {}).get("statement"),
            "qualified_auditors": t.get(eid, {}).get("auditors"),
        }
    a = auroc(by_role["swap"], by_role["genuine"])
    g, s = per[_eid(role, "genuine")], per[_eid(role, "swap")]
    separated = (
        g["network_p_substituted"] is not None
        and s["network_p_substituted"] is not None
        and s["network_p_substituted"] > g["network_p_substituted"]
    )
    return {
        "LIVE_FIELD_TEST": True,
        "endpoints": per,
        "verdict_auroc_swap_vs_genuine": a,
        "network_ranks_swap_above_genuine": separated,
    }


def _eid(role: dict[str, str], r: str) -> str:
    return next(e for e, x in role.items() if x == r)


def report(date: str, out: Path) -> None:
    from litmus.config import LitmusConfig
    from litmus.report.trust import trust_scores
    from litmus.validator.store import Store

    truth = json.loads(TRUTH.read_text())
    seal = json.loads(SEAL.read_text())
    if truth_digest(truth) != seal["sha256"]:
        sys.exit("the truth file doesn't match the sealed hash: refusing to report")
    store = Store(L / "validator.sqlite")
    rows = store.real_verdicts(0)
    res = analyze(truth, rows, trust_scores(store, LitmusConfig()))
    res["seal"] = seal
    res["truth"] = {k: v for k, v in truth.items() if k != "salt"} | {"salt": truth["salt"]}
    path = out / f"{date}_field_test.json"
    path.write_text(json.dumps(res, indent=2))
    print(json.dumps({k: v for k, v in res.items() if k not in ("truth",)}, indent=2))
    print("wrote", path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("step", choices=["setup", "ping", "report"])
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    {"setup": setup, "ping": ping, "report": lambda: report(a.date, Path(a.out))}[a.step]()


if __name__ == "__main__":
    main()
