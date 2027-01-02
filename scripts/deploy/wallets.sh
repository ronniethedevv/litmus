#!/usr/bin/env bash
# Create the Litmus TESTNET wallet on the VPS (P3-T01). Safe to re-run: existing keys are kept.
#   bash scripts/deploy/wallets.sh
# Two encrypted coldkeys, same password:
#   wallet "litmus-owner":  hotkeys default (= subnet owner) and validator
#   wallet "litmus-miners": hotkeys miner1..miner5
# The miners sit under their own coldkey because the chain may treat hotkeys owned by the
# subnet owner's coldkey as owner hotkeys and withhold their miner emission.
# The password is also saved to ~/.litmus/coldkey.pw (mode 600) so the validator can publish
# its on-chain commitments unattended (SetChannelCommitment is signed by the coldkey).
# Works anywhere bittensor is installed (a GitHub Codespace before the VPS exists, or the VPS).
# TESTNET ONLY: never put mainnet funds on these keys or reuse a mainnet mnemonic here.
set -euo pipefail
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source .venv/bin/activate
W="${LITMUS_WALLET:-litmus-owner}"
MW="${LITMUS_MINER_WALLET:-litmus-miners}"
WPATH="${BT_WALLET_PATH:-$HOME/.bittensor/wallets}"
MINERS=(miner1 miner2 miner3 miner4 miner5)
SECRETS="$HOME/.litmus"

echo "Wallet '$W' in $WPATH (testnet only)."
if [ -f "$WPATH/$W/coldkeypub.txt" ]; then
  echo "coldkey exists: keeping it"
else
  echo
  echo ">>> btcli will print a MNEMONIC and ask for a password."
  echo ">>> Write the coldkey mnemonic on paper. It is the only way to recover the wallet."
  echo ">>> Don't screenshot it or paste it into any chat."
  read -r -p "Press Enter when ready... " _
  btcli wallet create -w "$W" -H default
fi
newhk() {  # wallet hotkey
  if [ -f "$WPATH/$1/hotkeys/$2" ]; then
    echo "hotkey $1/$2 exists: keeping it"
  else
    btcli wallet new-hotkey -w "$1" -H "$2"
  fi
}
newhk "$W" validator

mkdir -p "$SECRETS"; chmod 700 "$SECRETS"
if [ -f "$SECRETS/coldkey.pw" ]; then
  echo "password file exists: $SECRETS/coldkey.pw"
else
  TTY=/dev/stdin; { : < /dev/tty; } 2>/dev/null && TTY=/dev/tty
  if ! read -r -s -p "Type the coldkey password once more (saved for the validator): " PW < "$TTY"; then
    echo; echo "no input: run this script again in an interactive SSH session" >&2; exit 1
  fi
  echo
  if [ -z "$PW" ]; then echo "empty password: run this script again" >&2; exit 1; fi
  (umask 077; printf '%s\n' "$PW" > "$SECRETS/coldkey.pw"); unset PW
fi
chmod 600 "$SECRETS/coldkey.pw"

if [ -f "$WPATH/$MW/coldkeypub.txt" ]; then
  echo "miners coldkey exists: keeping it"
else
  echo
  echo ">>> Now the miners' wallet (a second coldkey, so the chain treats them as independent"
  echo ">>> miners). When asked for a password, type THE SAME wallet password as before."
  echo ">>> It prints another mnemonic: writing it down is optional (this wallet only ever holds"
  echo ">>> a little test TAO for the miners' registrations)."
  read -r -p "Press Enter when ready... " _
  btcli wallet create -w "$MW" -H miner1
fi
for hk in "${MINERS[@]}"; do newhk "$MW" "$hk"; done
echo "(Hotkey mnemonics are less critical on testnet, but keep them if you can: a lost hotkey"
echo " means registering a new one.)"

python - "$W" "$MW" "$WPATH" "$SECRETS" "${MINERS[@]}" <<'PY'
import json, sys
from pathlib import Path
import bittensor as bt

name, mname, path, secrets, *miners = sys.argv[1:]
pw = (Path(secrets) / "coldkey.pw").read_text().strip()
w = bt.Wallet(name, "default", path)
mw = bt.Wallet(mname, "miner1", path)
for label, wal in (("owner", w), ("miners", mw)):
    try:
        wal.get_coldkey(password=pw)
    except Exception as e:  # noqa: BLE001
        if label == "owner":
            (Path(secrets) / "coldkey.pw").unlink()
            sys.exit(f"the saved password doesn't unlock the coldkey ({type(e).__name__}); "
                     "password file removed, run this script again")
        sys.exit(f"the saved password doesn't unlock the miners' coldkey ({type(e).__name__})")
addrs = {
    "coldkey": w.coldkeypub.ss58_address,
    "miners_coldkey": mw.coldkeypub.ss58_address,
    "owner": w.hotkey.ss58_address,
    "validator": bt.Wallet(name, "validator", path).hotkey.ss58_address,
}
for hk in miners:
    addrs[hk] = bt.Wallet(mname, hk, path).hotkey.ss58_address
(Path(secrets) / "addresses.json").write_text(json.dumps(addrs, indent=2))  # public keys only
print("\nPassword check: OK (unlocks both coldkeys)\n")
for k, v in addrs.items():
    print(f"  {k:14s} {v}")
PY

COLD=$(python -c "import json,os;print(json.load(open(os.path.expanduser('~/.litmus/addresses.json')))['coldkey'])")
COST=$(btcli subnets create-cost -n test --json 2>/dev/null | python -c "import json,sys;print(json.load(sys.stdin)['tao'])" || echo "?")
cat <<MSG

== Funding (testnet TAO has no value; there is no faucet: ask in the Bittensor Discord)
Thread the docs point to: https://discord.com/channels/799672011265015819/1107738550373454028/threads/1331693251589312553
Subnet creation costs τ$COST right now (it changes). On a brand-new subnet, registering
hotkeys is not cheap: the burn rises after each registration (τ0.80 rising to about τ2.48 over
six on NetUID 843, 2027-01-02), and the validator needs τ2 of stake for a permit.
Ask for 20 test TAO to the COLDKEY address. Suggested message:

  Hi! Building a subnet for the Bittensor hackathon and need testnet TAO for subnet creation
  and registration. Could I get 20 test TAO to $COLD ? Thank you!

Check the balance:  btcli wallet balance -w $W -n test
Then: python scripts/deploy/preflight.py
MSG
