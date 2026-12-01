#!/usr/bin/env bash
# Create the Litmus TESTNET wallet on the VPS (P3-T01). Safe to re-run: existing keys are kept.
#   bash scripts/deploy/wallets.sh
# One encrypted coldkey (wallet "litmus-owner") with 7 hotkeys:
#   default = subnet owner, validator, miner1..miner5
# The coldkey password is also saved to ~/.litmus/coldkey.pw (mode 600) so the validator can
# publish its on-chain commitments unattended (SetChannelCommitment is signed by the coldkey).
# TESTNET ONLY: never put mainnet funds on these keys or reuse a mainnet mnemonic here.
set -euo pipefail
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source .venv/bin/activate
W="${LITMUS_WALLET:-litmus-owner}"
WPATH="${BT_WALLET_PATH:-$HOME/.bittensor/wallets}"
HOTKEYS=(validator miner1 miner2 miner3 miner4 miner5)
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
for hk in "${HOTKEYS[@]}"; do
  if [ -f "$WPATH/$W/hotkeys/$hk" ]; then
    echo "hotkey $hk exists: keeping it"
  else
    btcli wallet new-hotkey -w "$W" -H "$hk"
  fi
done
echo "(Hotkey mnemonics are less critical on testnet, but keep them if you can: a lost hotkey"
echo " means registering a new one.)"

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

python - "$W" "$WPATH" "$SECRETS" "${HOTKEYS[@]}" <<'PY'
import json, sys
from pathlib import Path
import bittensor as bt

name, path, secrets, *hotkeys = sys.argv[1:]
pw = (Path(secrets) / "coldkey.pw").read_text().strip()
w = bt.Wallet(name, "default", path)
try:
    w.get_coldkey(password=pw)
except Exception as e:  # noqa: BLE001
    (Path(secrets) / "coldkey.pw").unlink()
    sys.exit(f"the saved password doesn't unlock the coldkey ({type(e).__name__}); "
             "password file removed, run this script again")
addrs = {"coldkey": w.coldkeypub.ss58_address, "owner": w.hotkey.ss58_address}
for hk in hotkeys:
    addrs[hk] = bt.Wallet(name, hk, path).hotkey.ss58_address
(Path(secrets) / "addresses.json").write_text(json.dumps(addrs, indent=2))  # public keys only
print("\nPassword check: OK (unlocks the coldkey)\n")
for k, v in addrs.items():
    print(f"  {k:10s} {v}")
PY

COLD=$(python -c "import json,os;print(json.load(open(os.path.expanduser('~/.litmus/addresses.json')))['coldkey'])")
COST=$(btcli subnets create-cost -n test --json 2>/dev/null | python -c "import json,sys;print(json.load(sys.stdin)['tao'])" || echo "?")
cat <<MSG

== Funding (testnet TAO has no value; there is no faucet: ask in the Bittensor Discord)
Thread the docs point to: https://discord.com/channels/799672011265015819/1107738550373454028/threads/1331693251589312553
Subnet creation costs τ$COST right now (it changes). Hotkey registration is small (about
τ0.0005 each on netuid 1 when last checked), and the validator needs some stake for a permit.
Ask for 10 test TAO to the COLDKEY address. Suggested message:

  Hi! Building a subnet for the Bittensor hackathon and need testnet TAO for subnet creation
  and registration. Could I get 10 test TAO to $COLD ? Thank you!

Check the balance:  btcli wallet balance -w $W -n test
Then: python scripts/deploy/preflight.py
MSG
