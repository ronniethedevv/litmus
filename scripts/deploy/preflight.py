"""VPS readiness check (P3-T01). Read-only apart from unlocking the coldkey in memory.

  python scripts/deploy/preflight.py [--wallet litmus-owner] [--no-chain]

Prints one line per check (OK / WARN / FAIL) and exits 1 if anything failed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib.metadata as md
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODELS = {
    "qwen2.5-0.5b-instruct-q8_0.gguf": 675710816,
    "qwen2.5-0.5b-instruct-fp16.gguf": 1266425696,
}
HOTKEYS = ("default", "validator")  # in the owner's wallet
MINER_HOTKEYS = ("miner1", "miner2", "miner3", "miner4", "miner5")  # in the miners' wallet
MINER_WALLET = os.environ.get("LITMUS_MINER_WALLET", "litmus-miners")
results: list[tuple[str, str, str]] = []


def check(name: str, status: str, detail: str = "") -> None:
    results.append((status, name, detail))


def software() -> None:
    v = sys.version_info
    check("python 3.12", "OK" if v[:2] == (3, 12) else "FAIL", sys.version.split()[0])
    for pkg, want in (("bittensor", "11."), ("llama_cpp_python", "0.3.38"), ("gguf", "")):
        try:
            got = md.version(pkg)
            check(pkg, "OK" if got.startswith(want) else "FAIL", got)
        except md.PackageNotFoundError:
            check(pkg, "FAIL", "not installed (run scripts/deploy/install.sh)")


def models() -> None:
    d = Path(os.environ.get("LITMUS_MODELS_DIR", ROOT / "models"))
    role_file = Path.home() / ".litmus" / "role"
    miners_only = role_file.exists() and role_file.read_text().strip() == "miners"
    for f, size in MODELS.items():
        if miners_only and "fp16" in f:
            continue  # only the validator builds secret quant mixes from FP16
        p = d / f
        ok = p.exists() and p.stat().st_size == size
        check(f"model {f}", "OK" if ok else "FAIL", "" if ok else "missing or wrong size")


def machine() -> None:
    cpus = os.cpu_count() or 0
    check("vCPUs", "OK" if cpus >= 8 else "WARN", f"{cpus} (plan assumes 8 dedicated)")
    mem_kb = 0
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemTotal:"):
            mem_kb = int(line.split()[1])
    gb = mem_kb / 1024**2
    check("RAM", "OK" if gb >= 15 else "WARN", f"{gb:.1f} GB (plan: 16)")
    free = shutil.disk_usage(ROOT).free / 1024**3
    check("free disk", "OK" if free >= 10 else "WARN", f"{free:.0f} GB")
    try:
        out = subprocess.run(
            ["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        check("NTP synchronised", "OK" if out == "yes" else "WARN", out or "unknown")
    except (OSError, subprocess.SubprocessError):
        check("NTP synchronised", "WARN", "timedatectl unavailable")


def wallet(name: str) -> str | None:
    import bittensor as bt

    path = Path(os.environ.get("BT_WALLET_PATH", Path.home() / ".bittensor" / "wallets"))
    keys = [(name, h) for h in HOTKEYS] + [(MINER_WALLET, h) for h in MINER_HOTKEYS]
    missing = [f"{w}/{h}" for w, h in keys if not (path / w / "hotkeys" / h).exists()]
    for w in (name, MINER_WALLET):
        if not (path / w / "coldkeypub.txt").exists():
            check("wallet", "FAIL", f"no coldkey '{w}' (run scripts/deploy/wallets.sh)")
            return None
    n = len(keys)
    check("hotkeys", "FAIL" if missing else "OK", f"missing: {missing}" if missing else f"{n}/{n}")
    pw = Path.home() / ".litmus" / "coldkey.pw"
    if not pw.exists():
        check("coldkey password file", "FAIL", "missing (run scripts/deploy/wallets.sh)")
    else:
        mode = pw.stat().st_mode & 0o777
        check("password file permissions", "OK" if mode == 0o600 else "FAIL", oct(mode))
        try:
            for w, h in ((name, "default"), (MINER_WALLET, "miner1")):
                bt.Wallet(w, h, str(path)).get_coldkey(password=pw.read_text().strip())
            check("password unlocks both coldkeys", "OK")
        except Exception as e:
            check("password unlocks both coldkeys", "FAIL", type(e).__name__)
    return str(bt.Wallet(name, "default", str(path)).coldkeypub.ss58_address)


def chain(cold: str | None) -> None:
    import bittensor as bt

    try:
        c = bt.Subtensor("test")
        b = c.block
        ts = c.block_info(b).timestamp
        check("testnet reachable", "OK", f"block {b}")
        drift = abs((dt.datetime.now(dt.UTC) - ts).total_seconds())
        # a block is 12 s, so up to ~15 s here is normal
        check("clock vs chain", "OK" if drift < 20 else "WARN", f"{drift:.0f} s")
        if cold:
            bal = c.read("balance", coldkey_ss58=cold)
            tao = float(getattr(bal, "tao", 0.0))
            cost = float(c.read("subnet_registration_cost").tao)
            status = "OK" if tao >= cost + 1 else "WARN"
            check("coldkey balance", status, f"τ{tao:.4f} (subnet creation now τ{cost:.4f})")
    except Exception as e:
        check("testnet reachable", "FAIL", f"{type(e).__name__}: {str(e)[:80]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--wallet", default=os.environ.get("LITMUS_WALLET", "litmus-owner"))
    ap.add_argument("--no-chain", action="store_true")
    a = ap.parse_args()
    software()
    models()
    machine()
    cold = None
    try:
        cold = wallet(a.wallet)
    except ImportError:
        check("wallet", "FAIL", "bittensor not installed")
    if not a.no_chain:
        chain(cold)
    for status, name, detail in results:
        print(f"{status:4s}  {name:28s} {detail}")
    failed = [r for r in results if r[0] == "FAIL"]
    print(json.dumps({"ok": not failed, "fail": len(failed)}))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
