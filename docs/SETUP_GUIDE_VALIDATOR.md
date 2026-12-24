# Two-person setup — Part A: the validator side (Ronnie)

> **Not in use (2026-12-24).** Ronnie runs everything on one server now; follow
> `docs/SETUP_GUIDE.md`. This guide also predates the miners' separate wallet, so its wallet
> steps are out of date.

Two people, two servers: **you run the validator**, your partner runs the five miners on his own
server with his own wallet. That's how a real subnet works (validator and miners on different
machines, owned by different people), and nobody ever shares a password or key.

**Your share:** about 55% of the work and 50% of the cost.
- **Costs:** your server (Spaceship Standard 3, $0.036/hour: about $0.86 a day, or about $28 if kept from Dec 10 to Jan 12) and the Hugging Face field test
  (about $5).
- **Your partner's share:** his server (Standard 3, the same price) and the OpenRouter pilot
  (about $5).

**Why Standard 3 (4 cores, 8 GB) is enough:** we measured the parts. A complete miner process
uses 0.83 GB, and the validator's model engine 1.4 GB. The decoy workload was sized from a
4-core benchmark.

The steps marked **HANDOFF** are where one of you waits for the other. Your partner's steps are
in `docs/SETUP_GUIDE_MINERS.md`. For anything not explained here, the one-person guide
(`docs/SETUP_GUIDE.md`) has the same step in more detail.

## Golden rules (both of you)
- Never paste a 12-word mnemonic, wallet password or token anywhere: not to each other, not to
  me, not in Discord.
- Safe to share with each other and with me: wallet **addresses** (start with `5`), the NetUID,
  server IPs, and screenshots of check commands.
- Ignore Discord DMs. Passwords type invisibly in the terminal; that's normal.

---

## A1. Tools (any time)
Install **Termius**, keep paper and a pen ready, and have a Discord account (SETUP_GUIDE Part 1).

## A2. Rent your server
On Spaceship, as in SETUP_GUIDE Part 2, but choose **Standard 3** (4 cores, 8 GiB):
- Operating system: **Ubuntu 24.04**
- Billing: pay-as-you-go
- Login: a long password, written down

Note the **IP address**.

## A3. Connect and make your user
As in SETUP_GUIDE Part 3 (Termius host, then `adduser … && usermod -aG sudo,adm …`, then
reconnect as your user).

## A4. Install, set the role, create the wallet
```bash
sudo apt-get update && sudo apt-get install -y git
```
```bash
git clone https://github.com/ronniethedevv/litmus.git && cd litmus
```
```bash
bash scripts/deploy/install.sh
```
Tell the scripts this is the validator machine:
```bash
mkdir -p ~/.litmus && echo validator > ~/.litmus/role
```
```bash
bash scripts/deploy/wallets.sh
```
Write the 12 words on paper. Send me the address list it prints.

## A5. Ask for test TAO (then wait, can be days)
Post the printed message in the Bittensor Discord thread (SETUP_GUIDE Part 5). Ask for **10
test TAO**; you'll pass a little to your partner.

## A6. Hugging Face account (any time, no cost yet)
Account, card, Read token (SETUP_GUIDE Part 7).

## A7. Check your machine
```bash
cd ~/litmus && source .venv/bin/activate && python scripts/deploy/preflight.py
```
Send me a screenshot (no `FAIL` lines expected; a balance `WARN` is fine until the TAO arrives).

---

## A8. When the TAO arrives: create the subnet and register the validator
```bash
cd ~/litmus && source .venv/bin/activate
```
```bash
echo YOUR.SERVER.IP > ~/.litmus/public_ip
```
```bash
python scripts/deploy/chain_setup.py create
```
It prints the **NetUID**: send it to me **and to your partner**.
```bash
python scripts/deploy/chain_setup.py start
```
```bash
python scripts/deploy/chain_setup.py all
```
That registers the validator, stakes 2 test TAO on it and publishes its address.

## A9. HANDOFF: send your partner test TAO
Your partner sends you his **coldkey address** (from his wallet step). Send him 0.5 test TAO,
enough to register his five miners:
```bash
btcli wallet transfer -w litmus-owner -n test --dest HIS_COLDKEY_ADDRESS --amount 0.5
```
(Replace `HIS_COLDKEY_ADDRESS`. It asks you to confirm and for your wallet password.)

## A10. HANDOFF: wait for your partner's miners, then add their names
He registers his five miners and sends you the contents of his `~/.litmus/addresses.json`
(public addresses only). Then:
```bash
python scripts/deploy/chain_setup.py names
```
Paste what he sent, press Enter on an empty line. Then check that all six show up:
```bash
python scripts/deploy/chain_setup.py status
```
Send me the table.

## A11. Field test (right before starting)
SETUP_GUIDE Part 9: two Hugging Face endpoints, the token step, `field_test.py setup` (send me
the hash), `field_test.py ping`.

## A12. HANDOFF: start, after your partner's miners are running
When he confirms his miners are active:
```bash
cd ~/litmus && bash scripts/deploy/services.sh install && bash scripts/deploy/services.sh start
```
```bash
bash scripts/deploy/services.sh status
```
Both lines (`litmus-validator`, `litmus-snapshot.timer`) should say `active`. Send me a screenshot.

## A13. During the 72 hours
Once or twice a day:
```bash
cd ~/litmus && bash scripts/deploy/services.sh check
```
Send me a screenshot. Your check shows every miner's last skill and weight, so you'll see if
your partner's machine has trouble before he does.

## A14. After the run
SETUP_GUIDE Part 12: `export_run.py`, `field_test.py report`, **delete the Hugging Face
endpoints**, push the results with a 7-day GitHub token. Then the demo video (SETUP_GUIDE Part
14).

## A15. Clean up
Delete your server (not just stop it), and delete the Hugging Face and GitHub tokens.

## Checklist
- [ ] A1–A3 tools, server, user
- [ ] A4 installed, role `validator`, wallet created, addresses sent
- [ ] A5 test TAO requested
- [ ] A6 Hugging Face account
- [ ] A7 preflight sent
- [ ] A8 subnet created, NetUID sent to me and your partner, validator registered
- [ ] A9 0.5 test TAO sent to your partner
- [ ] A10 partner's names added, status table sent
- [ ] A11 field test sealed, hash sent, ping OK
- [ ] A12 validator started after the miners
- [ ] A13 daily checks
- [ ] A14 results exported and pushed, endpoints deleted, demo video
- [ ] A15 cleanup
