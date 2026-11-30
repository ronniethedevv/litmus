# Litmus VPS setup (testnet)

Follow this from your phone over SSH. Each grey block is one copy-paste.
**Testnet only:** never use a mainnet mnemonic or mainnet TAO on this machine.

## 0. What you need
- A VPS: Ubuntu 24.04, x86-64, **8 dedicated vCPU**, 16 GB RAM, 40 GB disk, public IPv4.
- An SSH app on your phone (for example Termius). Log in as a normal user with `sudo`, not root.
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
3. It creates 6 more hotkeys (validator, miner1–5) and prints their mnemonics. On testnet these
   matter less; keep them if you can.
4. It prints your addresses and a message to ask for test TAO.

Re-running is safe: existing keys are never overwritten.

## 4. Ask for test TAO
Post the message the script printed in the Bittensor Discord (testnet help channel). It asks for
10 test TAO to your **coldkey** address. This can take a day or more. Check the balance with:
```bash
source .venv/bin/activate && btcli wallet balance -w litmus-owner -n test
```

## 5. Check the machine
```bash
source .venv/bin/activate && python scripts/deploy/preflight.py
```
Every line should say `OK`. `WARN` lines are fine to send me. Any `FAIL`: paste me the output.

## What's next
Once the TAO arrives, send me the preflight output. The next scripts (P3-T02/T03) create the
subnet, register the validator and miners, open the ports and start the processes.

## If something goes wrong
- `Permission denied` on sudo: your user needs sudo rights.
- A download fails: run the same command again (downloads resume).
- Lost the password but still have the mnemonic: `btcli wallet regen-coldkey -w litmus-owner`,
  then `rm ~/.litmus/coldkey.pw` and run `wallets.sh` again.
