"""Testnet subnet setup for Litmus (P3-T02/T03). Wraps btcli; every step is re-run safe.

  python scripts/deploy/chain_setup.py <step> [--dry-run]

Steps, in order:
  create      create the subnet (owner = hotkey "default"); records the NetUID in
              ~/.litmus/netuid. Testnet allows one new subnet per 720 blocks network-wide
              (about 2.4 h); with --wait it counts down to the next slot, submits the moment
              it opens, and keeps trying if another team takes that slot first
  start       activate emissions (start call; only once the chain allows it, can't be undone)
  fund        send a little test TAO from the owner's coldkey to the miners' coldkey (it pays
              their registrations)
  register    burn-register the validator and miner1..miner5 hotkeys (funds the miners'
              coldkey first if needed)
  stake       stake TAO on the validator hotkey (validator permit)
  serve       publish the validator gateway and the miners' ip:port on chain
  status      show what is registered, served and permitted (read-only)
  all         register, stake, serve, status (after create and start)

Wallets (scripts/deploy/wallets.sh): "litmus-owner" holds the owner and validator hotkeys,
"litmus-miners" holds miner1..miner5. Separate coldkeys, because the chain may treat hotkeys
owned by the subnet owner's coldkey as owner hotkeys and withhold their miner emission.
Everything except serve works before the VPS exists (for example in a GitHub Codespace).
  names       (validator machine) paste the miner machine's address list so reports show
              miner1..miner5 by name

Two-machine setup: write the machine's role once, `echo validator > ~/.litmus/role` or
`echo miners > ~/.litmus/role`. Each step then only touches that machine's own neurons
(validator: create, start, the validator hotkey and its stake; miners: miner1..miner5).
Without a role file, one machine does everything.

--dry-run previews every transaction with btcli's own --dry-run (nothing is sent).
The coldkey password comes from ~/.litmus/coldkey.pw (scripts/deploy/wallets.sh).
Testnet only: the network is hard-coded to "test".
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

NETWORK = "test"
HOME = Path.home() / ".litmus"
WALLET = os.environ.get("LITMUS_WALLET", "litmus-owner")
MINER_WALLET = os.environ.get("LITMUS_MINER_WALLET", "litmus-miners")
PW_FILE = HOME / "coldkey.pw"
NETUID_FILE = HOME / "netuid"
BATCH = 80  # transactions signed ahead per batch: 40 s of sends at two per second
VALIDATOR_PORT = 8100
MINERS = {f"miner{i}": 8090 + i for i in range(1, 6)}  # miner1 -> 8091 ... miner5 -> 8095
NEURONS = ["validator", *MINERS]
ROLE_FILE = HOME / "role"


def role() -> str:
    r = os.environ.get("LITMUS_ROLE") or (
        ROLE_FILE.read_text().strip() if ROLE_FILE.exists() else "all"
    )
    if r not in ("all", "validator", "miners"):
        sys.exit(f"unknown role {r!r} in {ROLE_FILE}: use validator, miners or all")
    return r


def my_neurons() -> list[str]:
    return {"all": NEURONS, "validator": ["validator"], "miners": list(MINERS)}[role()]


class RateLimited(Exception):
    """The chain's rate limit refused the transaction (for create: the network-wide slot)."""


def wallet_name(hotkey: str) -> str:
    return MINER_WALLET if hotkey in MINERS else WALLET


def btcli(
    *args: str, dry: bool, password: bool = True, tx: bool = True, w: str = WALLET
) -> dict | list | None:
    cmd = ["btcli", *args, "-w", w, "-n", NETWORK, "--json"]
    if tx:
        cmd.append("-y")  # transactions only; read commands reject it
    if password and PW_FILE.exists():
        cmd += ["--wallet-password-file", str(PW_FILE)]
    if dry:
        cmd.append("--dry-run")
    print("$", " ".join("<password file>" if c == str(PW_FILE) else c for c in cmd), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    out = r.stdout.strip()
    try:
        data = json.loads(out) if out else None
    except json.JSONDecodeError:
        data = None
    if r.returncode != 0:
        if isinstance(data, dict) and (data.get("error") or {}).get("code") == "rate_limited":
            raise RateLimited(out)
        sys.exit(f"btcli failed ({r.returncode}):\n{out}\n{r.stderr.strip()}")
    if isinstance(data, dict) and data.get("violations"):
        sys.exit(f"btcli refused: {data['violations']}")
    return data


def client():
    import bittensor as bt

    return bt.Subtensor(NETWORK)


def wallet(hotkey: str):
    import bittensor as bt

    return bt.Wallet(wallet_name(hotkey), hotkey)


def metagraph(n: int):
    import asyncio

    import bittensor as bt

    async def fetch():
        async with bt.Subtensor(NETWORK) as ac:
            return await bt.metagraph.fetch(ac, n, commitments=False)

    return asyncio.run(fetch())


def owner_hotkey(c, netuid: int) -> str | None:  # c kept for call-site symmetry
    hk = getattr(metagraph(netuid), "owner_hotkey", None)
    return str(hk) if hk else None


def netuid() -> int:
    if not NETUID_FILE.exists():
        sys.exit("no NetUID yet: run the 'create' step first")
    return int(NETUID_FILE.read_text().strip())


def public_ip() -> str:
    ip = os.environ.get("LITMUS_PUBLIC_IP", "")
    if not ip and (HOME / "public_ip").exists():
        ip = (HOME / "public_ip").read_text().strip()
    if not ip:
        sys.exit("set the VPS public IP first: echo <IP> > ~/.litmus/public_ip")
    return ip


def next_subnet_slot(c) -> tuple[int, int]:
    """(current block, first block at which a new subnet may be registered)."""
    import bittensor as bt

    sm = bt.storage.SubtensorModule
    last = int(c.query(sm.LastRateLimitedBlock, ["NetworkLastRegistered"]) or 0)
    limit = int(c.query(sm.NetworkRateLimit) or 0)
    return int(c.block), last + limit


async def _aw(x):
    import inspect

    return await x if inspect.isawaitable(x) else x


async def race_create(owner: str, cost: float, tip: float = 0.25) -> int:
    """Wait for the next network-wide subnet slot and land in its first block.

    Every recent testnet subnet was registered in the very first block of its slot, some
    with a tip of up to τ0.1 for priority. So about eight blocks before the slot this builds
    and signs a batch of register_network transactions in advance, and from two blocks
    before the slot sends one every half second until the chain accepts one.

    Each transaction in the batch carries a slightly different tip (τ0.25 plus 0, 1, 2 ...
    rao), so each has its own hash. This matters: when the chain refuses a transaction
    (for example "too early"), its transaction pool bans that exact transaction for a while,
    and resending the same bytes is then refused as "temporarily banned" even after the slot
    opens (seen on 2027-01-02, slot 8794838). Refused sends are rejected before inclusion and
    cost nothing; the tip is only paid if the transaction is included. It then checks
    SubnetOwnerHotkey for our subnet, and if another team got the slot it starts over for the
    next one. Returns the new NetUID.
    """
    import asyncio

    import bittensor as bt

    os.environ.setdefault("BT_WALLET_PASSWORD_FILE", str(PW_FILE))
    w = bt.Wallet(WALLET, "default")
    coldkey = w.get_coldkey(password=PW_FILE.read_text().strip())  # fail now, not at the slot
    sm = bt.storage.SubtensorModule
    tip_rao = round(tip * 1e9)
    shown, refusals, check_owner = None, set(), True
    batch: list = []  # pre-signed (unsigned, signature) pairs, each sent at most once
    batch_slot = None  # the slot the batch was signed for
    variant, sends = 0, 0  # tip offset in rao (unique per transaction); sends this run
    while True:
        try:
            async with bt.Subtensor(NETWORK) as c:
                limit = int(await c.query(sm.NetworkRateLimit))
                while True:
                    if check_owner:  # slow (every subnet's owner): never in the last blocks
                        m = await _aw(c.query_map(sm.SubnetOwnerHotkey))
                        items = m.items() if hasattr(m, "items") else m
                        mine = sorted(int(n) for n, hk in items if str(hk) == owner)
                        if mine:
                            return mine[0]
                    last = int(await c.query(sm.LastRateLimitedBlock, ["NetworkLastRegistered"]))
                    opens = last + limit
                    block = int(await _aw(c.block()))
                    left = opens - block
                    if batch_slot is not None and batch_slot != opens:
                        batch, batch_slot = [], None  # the slot moved on: sign afresh
                        check_owner = True  # maybe it was us
                        continue
                    check_owner = left > 8
                    if left > 8:
                        minutes = left * 12 // 60
                        if minutes != shown:
                            print(
                                f"next subnet slot opens at block {opens}: {left} blocks, "
                                f"about {minutes} min. Waiting (keep this tab open)...",
                                flush=True,
                            )
                            shown = minutes
                        await asyncio.sleep(min(60, (left - 8) * 12))
                        continue
                    if not batch:
                        bal = float(
                            (await c.read("balance", coldkey_ss58=w.coldkeypub.ss58_address)).tao
                        )
                        if bal < cost + tip:
                            sys.exit(
                                f"not enough test TAO: τ{bal:.4f}; creation costs τ{cost:.4f} "
                                f"plus a τ{tip} tip"
                            )
                        plan = await c.plan(bt.RegisterSubnet(), w)
                        # a full batch ahead of the slot; if it runs out, one at a time
                        # (about 0.3 s each on testnet, so no gap in the sends)
                        for _ in range(BATCH if batch_slot != opens else 1):
                            unsigned = await c.prepare_call(
                                plan.call,
                                address=plan.signer_address,
                                tip=tip_rao + variant,
                                period=64,
                            )
                            batch.append((unsigned, coldkey.sign(unsigned.payload)))
                            variant += 1
                        if batch_slot != opens:
                            print(
                                f"signed {len(batch)} unique transactions (tip τ{tip}); "
                                f"slot at block {opens}",
                                flush=True,
                            )
                        batch_slot = opens
                    if left > 2:
                        await asyncio.sleep(0.5)
                        continue
                    unsigned, sig = batch.pop(0)
                    sends += 1
                    r = await c.submit_signature(
                        unsigned,
                        sig,
                        policy=bt.Policy(allow_raw_calls=True),
                        wait_for_inclusion=False,
                        wait_for_finalization=False,
                    )
                    code = str(getattr(getattr(r, "error", None), "code", "") or "").lower()
                    if r.success:
                        print(
                            f"block {block}: accepted; checking whether we got the slot...",
                            flush=True,
                        )
                        batch, batch_slot, check_owner = [], None, True
                        await asyncio.sleep(15)
                        continue
                    if code not in refusals:  # report each kind of refusal once
                        refusals.add(code)
                        print(
                            f"block {block} (slot {opens}): refused ({code}): {r.message}",
                            flush=True,
                        )
                    if "insufficient_balance" in code:
                        sys.exit("refused: not enough test TAO for the cost plus the tip")
                    if sends % 60 == 0:  # a heartbeat, so a quiet log never looks stuck
                        print(
                            f"block {block} (slot {opens}): still trying, {sends} sends so far, "
                            f"last refusal: {code}",
                            flush=True,
                        )
                    if "stale" in code or "outdated" in code or "nonce" in code:
                        batch, batch_slot = [], None  # nonce or runtime changed: sign again
                    await asyncio.sleep(0.5)
        except SystemExit:
            raise
        except Exception as e:  # dropped connection: reconnect and carry on
            print(
                f"connection problem ({type(e).__name__}: {str(e)[:120]}); reconnecting", flush=True
            )
            batch, batch_slot = [], None
            await asyncio.sleep(5)


def owned_subnets(c, owner: str) -> list[int]:
    """NetUIDs whose owner hotkey is ours, straight from chain storage (about 6 s)."""
    import bittensor as bt

    m = c.query_map(bt.storage.SubtensorModule.SubnetOwnerHotkey)
    items = m.items() if hasattr(m, "items") else m
    return sorted(int(n) for n, hk in items if str(hk) == owner)


def record_netuid(n: int) -> None:
    HOME.mkdir(mode=0o700, exist_ok=True)
    NETUID_FILE.write_text(f"{n}\n")
    print(f"\nNetUID {n} (saved to {NETUID_FILE}). Record it in docs/PROGRESS.md.")


def step_create(dry: bool, wait: bool = False, tip: float = 0.25) -> None:
    c = client()
    owner = wallet("default").hotkey.ss58_address
    if NETUID_FILE.exists():
        n = netuid()
        print(f"already created: NetUID {n} (owner hotkey {owner_hotkey(c, n)})")
        return
    # safe to re-run after a lost connection: never create a second subnet
    mine = owned_subnets(c, owner)
    if mine:
        print(f"this wallet already owns subnet(s) {mine}: not creating another")
        record_netuid(mine[0])
        return
    if wait and not dry:
        import asyncio

        cost = float(c.read("subnet_registration_cost").tao)
        bal = float(c.read("balance", coldkey_ss58=wallet("default").coldkeypub.ss58_address).tao)
        print(f"subnet creation now costs τ{cost:.4f}; coldkey balance τ{bal:.4f}")
        if bal < cost + tip:
            sys.exit(f"not enough test TAO yet: creation τ{cost:.4f} plus a τ{tip} tip")
        record_netuid(asyncio.run(race_create(owner, cost, tip)))
        return
    cost = float(c.read("subnet_registration_cost").tao)
    bal = float(c.read("balance", coldkey_ss58=wallet("default").coldkeypub.ss58_address).tao)
    print(f"subnet creation now costs τ{cost:.4f}; coldkey balance τ{bal:.4f}")
    if bal < cost and not dry:
        sys.exit("not enough test TAO yet")
    try:
        btcli("subnets", "create", "-H", "default", dry=dry)
    except RateLimited:
        block, opens = next_subnet_slot(client())
        sys.exit(
            f"the network-wide subnet slot is taken: the next one opens at block {opens} "
            f"(about {max(opens - block, 0) * 12 // 60} min). Run again with --wait: it "
            "submits one block before the slot opens."
        )
    if dry:
        return
    mine = owned_subnets(client(), owner)
    if len(mine) != 1:
        sys.exit(f"couldn't identify the new subnet (owned: {mine}); check btcli output")
    record_netuid(mine[0])


def step_start(dry: bool) -> None:
    n = netuid()
    info = btcli("hparams", "check-start", "--netuid", str(n), dry=False, password=False, tx=False)
    print(json.dumps(info, indent=2))
    if isinstance(info, dict) and info.get("current_block", 0) < info.get(
        "earliest_start_block", 0
    ):
        wait = (info["earliest_start_block"] - info["current_block"]) * 12 / 3600
        sys.exit(f"too early: the chain allows the start call in about {wait:.1f} h")
    btcli("hparams", "start", "--netuid", str(n), dry=dry)


def registered(c, n: int) -> dict[str, int]:
    return {str(x.hotkey): int(x.uid) for x in c.read("neurons", netuid=n)}


BURN_STEP = 1.25  # the burn rose about 1.2x per registration on NetUID 843 (2027-01-02)
FEE_MARGIN = 0.01  # τ, transaction fees on top of the burns


def registration_budget(burn: float, count: int) -> float:
    """TAO to register `count` more hotkeys now: the burn rises after each registration."""
    return sum(burn * BURN_STEP**i for i in range(count)) + FEE_MARGIN if count else 0.0


def step_fund(dry: bool, count: int = 5) -> None:
    """Top up the miners' coldkey from the owner's so it can pay `count` more registrations."""
    if role() == "miners":
        print("fund: skipped (miner machine; this coldkey is funded by its owner)")
        return
    c = client()
    dest = wallet("miner1").coldkeypub.ss58_address
    have = float(c.read("balance", coldkey_ss58=dest).tao)
    burn = float(c.read("burn", netuid=netuid()).tao) if NETUID_FILE.exists() else 0.0005
    need = registration_budget(burn, count)
    print(
        f"miners' coldkey {dest}: τ{have:.4f}; registration burn now τ{burn:.4f}; "
        f"{count} to register needs about τ{need:.4f}"
    )
    if have >= need:
        print("fund: enough already")
        return
    owner_has = float(c.read("balance", coldkey_ss58=wallet("default").coldkeypub.ss58_address).tao)
    send = round(need - have, 4)
    if owner_has < send + FEE_MARGIN:
        print(
            f"fund: the owner's coldkey has only τ{owner_has:.4f}, not enough to send τ{send}; "
            "not transferring"
        )
        return
    btcli("wallet", "transfer", "--dest", dest, "--amount-tao", str(send), dry=dry)


def step_register(dry: bool) -> None:
    n, c = netuid(), client()
    reg = registered(c, n)
    todo = [hk for hk in my_neurons() if wallet(hk).hotkey.ss58_address not in reg]
    miners_todo = [hk for hk in todo if hk in MINERS]
    if miners_todo:
        step_fund(dry, len(miners_todo))
    for hk in my_neurons():
        ss = wallet(hk).hotkey.ss58_address
        if ss in reg:
            print(f"{hk}: already uid {reg[ss]}")
            continue
        burn = float(c.read("burn", netuid=n).tao)
        payer = wallet(hk).coldkeypub.ss58_address
        bal = float(c.read("balance", coldkey_ss58=payer).tao)
        if bal < burn + FEE_MARGIN and not dry:
            sys.exit(
                f"{hk}: registration now costs τ{burn:.4f} but its coldkey has τ{bal:.4f}. "
                "The cost falls a little every block, so run register again later "
                "(or add test TAO to that coldkey)"
            )
        btcli("subnets", "register", "--netuid", str(n), "-H", hk, dry=dry, w=wallet_name(hk))


def step_stake(dry: bool, amount: float) -> None:
    if role() == "miners":
        print("stake: skipped (miner machine; the validator machine stakes)")
        return
    n = netuid()
    btcli(
        "stake",
        "add",
        "--netuid",
        str(n),
        "--hotkey",
        "validator",
        "--amount-tao",
        str(amount),
        # a new subnet's pool is tiny (NetUID 843 held about τ10), so τ2 moves the price far
        # past btcli's default 5% limit (SlippageTooHigh, 2027-01-02). Test TAO only: accept
        # fewer alpha rather than fail; the stake still gives the validator its permit.
        "--no-slippage-protection",
        dry=dry,
    )


def step_serve(dry: bool) -> None:
    n, ip = netuid(), public_ip()
    ports = {"validator": VALIDATOR_PORT, **MINERS}
    for hk, port in [(h, ports[h]) for h in my_neurons()]:
        btcli(
            "tx",
            "serve-axon",
            "--netuid",
            str(n),
            "--ip",
            ip,
            "--port",
            str(port),
            "-H",
            hk,
            dry=dry,
            password=False,
            w=wallet_name(hk),
        )


def step_status() -> None:
    n = netuid()
    mg = metagraph(n)
    names = {wallet(h).hotkey.ss58_address: h for h in ["default", *my_neurons()]}
    addr = HOME / "addresses.json"
    if addr.exists():  # includes the other machine's neurons after `names`
        for k, v in json.loads(addr.read_text()).items():
            if k in NEURONS and v not in names:
                names[v] = k
    c = client()
    print(f"NetUID {n}, owner hotkey {mg.owner_hotkey}, block {c.block}")
    print(f"{'name':10s} {'uid':>4s} {'permit':>6s} {'axon':22s} hotkey")
    seen = set()
    for x in mg.neurons:
        name = names.get(str(x.hotkey), "-")
        seen.add(name)
        print(
            f"{name:10s} {int(x.uid):4d} {bool(x.validator_permit)!s:>6s} "
            f"{x.axon or '-'!s:22s} {x.hotkey}"
        )
    # the validator machine expects all six once `names` added the partner's miners
    expected = NEURONS if role() in ("all", "validator") and addr.exists() else my_neurons()
    missing = [h for h in expected if h not in seen]
    print("not registered yet:", missing or "none")


def step_names() -> None:
    """Merge the miner machine's addresses (the JSON its wallets.sh printed to
    ~/.litmus/addresses.json) into this machine's list, miner1..miner5 only."""
    print("Paste the miner machine's addresses.json (one line or several), then press Enter")
    print("on an empty line:")
    lines = []
    while (line := input()).strip():
        lines.append(line)
    theirs = json.loads("\n".join(lines))
    addr = HOME / "addresses.json"
    mine = json.loads(addr.read_text()) if addr.exists() else {}
    for k in MINERS:
        v = str(theirs.get(k, ""))
        if not (v.startswith("5") and len(v) == 48):
            sys.exit(f"{k}: missing or not an ss58 address: {v!r}")
        mine[k] = v
    addr.write_text(json.dumps(mine, indent=2))
    print("saved:", ", ".join(f"{k}={mine[k][:8]}…" for k in MINERS))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument(
        "step",
        choices=["create", "start", "fund", "register", "stake", "serve", "status", "all", "names"],
    )
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--wait", action="store_true", help="create: wait for the next subnet slot")
    ap.add_argument(
        "--tip",
        type=float,
        default=0.25,
        help="create --wait: priority tip in TAO (paid only if included)",
    )
    ap.add_argument("--stake-tao", type=float, default=2.0)
    a = ap.parse_args()
    if a.step in ("create", "start") and role() == "miners":
        sys.exit("create and start are done on the validator machine")
    if not PW_FILE.exists() and not a.dry_run and a.step not in ("status", "serve", "names"):
        sys.exit(f"{PW_FILE} missing: run scripts/deploy/wallets.sh first")
    steps = {
        "create": lambda: step_create(a.dry_run, a.wait, a.tip),
        "start": lambda: step_start(a.dry_run),
        "fund": lambda: step_fund(a.dry_run),
        "register": lambda: step_register(a.dry_run),
        "stake": lambda: step_stake(a.dry_run, a.stake_tao),
        "serve": lambda: step_serve(a.dry_run),
        "status": step_status,
        "names": step_names,
    }
    if a.step == "all":
        for s in ("register", "stake", "serve", "status"):
            steps[s]()
    else:
        steps[a.step]()


if __name__ == "__main__":
    main()
