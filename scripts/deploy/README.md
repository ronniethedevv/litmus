# Litmus VPS setup (testnet)

> Two people, two servers? See `docs/SETUP_GUIDE_VALIDATOR.md` and `docs/SETUP_GUIDE_MINERS.md`:
> write `validator` or `miners` to `~/.litmus/role` and each script only does that machine's part.

Follow this from your phone over SSH. Each grey block is one copy-paste.
**Testnet only:** never use a mainnet mnemonic or mainnet TAO on this machine.

## 0. What you need
- A VPS: Ubuntu 24.04, x86-64, **8 dedicated vCPU**, 16 GB RAM, 40 GB disk, public IPv4.
- An SSH app on your phone (for example Termius). Log in as a normal user with `sudo`, not root,
  and in the `adm` group so the health check can read the logs (`usermod -aG sudo,adm <user>`).
- Paper and a pen for the wallet mnemonic.

## 1. Get the code
```bash
sudo apt-get update && sudo apt-get install -y git
```
```bash
git clone https://github.com/ronniethedevv/litmus.git && cd litmus
```

## 2. Install everything (a few minutes, plus a 1.9 GB model download)
```bash
bash scripts/deploy/install.sh
```
It ends with `== done`. If the SSH connection drops, reconnect, `cd litmus` and run it again:
it picks up where it stopped.

## 3. Create the testnet wallet
```bash
bash scripts/deploy/wallets.sh
```
What happens:
1. btcli shows the **coldkey mnemonic** (12 words). Write it on paper. Don't screenshot it and
   don't paste it anywhere.
2. You choose a password and type it twice. Then the script asks for it **once more** and saves
   it to `~/.litmus/coldkey.pw` (only your user can read it). The validator needs it to publish
   its commitments without you typing it.
3. It creates the validator hotkey, then a **second coldkey, `litmus-miners`**, holding
   miner1–5 (type the same password for it). The miners sit under their own coldkey because the
   chain may treat hotkeys owned by the subnet owner's coldkey as owner hotkeys and withhold
   their miner emission. Hotkey mnemonics matter less on testnet; keep them if you can.
4. It prints your addresses and a message to ask for test TAO.

The wallet, test TAO, subnet creation, registration and stake (steps 3, 4, 7 and 8) don't need
the VPS. For NetUID 843 we ran them in a free GitHub Codespace, then copied the wallets to the
VPS with `scp` and ran only `serve` there (`docs/SETUP_GUIDE.md` covers that part).
`chain_setup.py register` first tops up `litmus-miners` from `litmus-owner` with what the
remaining registrations need (step `fund`). On a new subnet the burn rises after each
registration: on NetUID 843 it went from τ0.80 to about τ2.48 over six (2027-01-02).

Re-running is safe: existing keys are never overwritten.

## 4. Ask for test TAO
There is no testnet faucet (checked 2026-12-01: btcli has none, and the docs say the faucet
only exists on local chains). Join the Bittensor Discord (discord.gg/bittensor) and post the
message the script printed in the testnet TAO thread the official docs point to:
https://discord.com/channels/799672011265015819/1107738550373454028/threads/1331693251589312553
It asks for 10 test TAO to your **coldkey** address. Only ever share the address, never the
mnemonic. This can take a day or more. Check the balance with:
```bash
source .venv/bin/activate && btcli wallet balance -w litmus-owner -n test
```

## 5. Check the machine
```bash
source .venv/bin/activate && python scripts/deploy/preflight.py
```
Every line should say `OK`. `WARN` lines are fine to send me. Any `FAIL`: paste me the output.

## 6. Build the miners' reference data (while you wait for TAO)
Each honest miner needs a reference cache made with the local model. This runs in the
background for a few hours. You can log out.
```bash
bash scripts/deploy/services.sh caches
```
Check progress (it ends with `CACHES DONE`):
```bash
tail -n 5 ~/.litmus/caches.log
```

## 7. Create the subnet (needs the test TAO)
Tell the scripts the VPS's public IP (`hostname -I` shows it; otherwise use the one in your
provider's dashboard):
```bash
echo YOUR.PUBLIC.IP > ~/.litmus/public_ip
```
Preview first (nothing is sent), then do it for real:
```bash
source .venv/bin/activate && python scripts/deploy/chain_setup.py create --dry-run
```
```bash
python scripts/deploy/chain_setup.py create --wait
```
Testnet allows one new subnet per 720 blocks (about 2.4 hours) across the whole network.
`--wait` counts down to the next slot, sends a freshly signed transaction from two blocks
before it (τ0.25 priority tip, paid only if included) and tries again at the next slot if
another team gets in first. It prints the **NetUID**: send it to me. Then activate the subnet. If the chain says it's too
early, it tells you how long to wait; run it again then:
```bash
python scripts/deploy/chain_setup.py start
```

## 8. Register the validator and miners
```bash
python scripts/deploy/chain_setup.py all --dry-run
```
```bash
python scripts/deploy/chain_setup.py all
```
This registers 6 hotkeys, stakes 2 test TAO on the validator, publishes the 6 addresses and
prints a table. Every row should have a uid and an address. Paste me the table.

## 8b. Real APIs on Hugging Face (field test)
Set up the two Hugging Face endpoints and seal the truth **before** starting the run:
follow [docs/FIELD_TEST.md](../../docs/FIELD_TEST.md) steps 1–5 (about $5 in total).

## 9. Start everything
```bash
bash scripts/deploy/services.sh install && bash scripts/deploy/services.sh start
```
```bash
bash scripts/deploy/services.sh status
```
All lines should say `active`. The first audit round starts at the next epoch (up to 72 min).
To look at the validator's log:
```bash
bash scripts/deploy/services.sh logs validator
```
The services restart themselves after a crash or a reboot.

Is everything healthy? (services up, last epoch on time, every miner delivered, recent errors,
and each miner's last skill and weight):
```bash
bash scripts/deploy/services.sh check
```

Private leaderboard page (skill over time, weights, commit/reveal log), any time:
```bash
bash scripts/deploy/services.sh leaderboard
```
It writes `~/.litmus/leaderboard.html`. Nothing is published.

## 10. After 72 hours
```bash
python scripts/deploy/export_run.py
```
It writes the results files into `results/`. I'll send you the step to get them to GitHub then.

## If something goes wrong
- `Permission denied` on sudo: your user needs sudo rights.
- A download fails: run the same command again (downloads resume).
- Lost the password but still have the mnemonic: `btcli wallet regen-coldkey -w litmus-owner`,
  then `rm ~/.litmus/coldkey.pw` and run `wallets.sh` again.
