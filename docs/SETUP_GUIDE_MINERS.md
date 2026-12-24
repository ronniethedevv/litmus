# Two-person setup — Part B: the miner side (partner)

> **Not in use (2026-12-24).** Ronnie runs everything on one server now; follow
> `docs/SETUP_GUIDE.md`. This guide also predates the miners' separate wallet, so its wallet
> steps are out of date.

You run the subnet's five **miners** (the auditors) on your own server, with your own wallet.
Ronnie runs the validator on his. Neither of you ever shares a password or key.

**Your share:** about 45% of the work and 50% of the cost.
- **Costs:** your server (Spaceship Standard 3, $0.036/hour: about $0.86 a day, or about $28 if kept from Dec 10 to Jan 12) and the OpenRouter market pilot
  after the run (about $5).
- **Ronnie's share:** his server (the same price) and the Hugging Face field test (about $5).

**What you're running:** three honest miners using the shipped audit method, one "naive" miner
that audits too obviously, and one lazy miner. The live run checks the design's prediction: the
honest ones earn and the other two earn (almost) nothing. A complete miner process uses about
0.83 GB of memory (measured), so a 4-core, 8 GB server is plenty.

The steps marked **HANDOFF** are where one of you waits for the other. Assume no technical
background: copy each grey box exactly.

## Golden rules
1. **Never paste your 12-word mnemonic, wallet password or any token anywhere**: not to Ronnie,
   not into any chat, not in Discord. Nobody legitimate will ask.
2. **Safe to share:** wallet *addresses* (they start with `5`), your server's IP, and
   screenshots of the check commands.
3. When a terminal asks for a password, **nothing appears while you type**. That's normal.
4. If anything looks wrong, stop and send a screenshot to Ronnie.

---

## B1. Tools (10 minutes)
- Install **Termius** (free) from the App Store or Google Play. It lets your phone control the
  server.
- Have paper and a pen for your wallet's recovery words.

## B2. Rent your server on Spaceship (15 minutes)
In your Spaceship account, open VPS hosting and choose:
- **Plan:** **Standard 3** (4 cores, 8 GiB RAM)
- **Billing:** pay-as-you-go, with your card
- **Operating system:** **Ubuntu 24.04** (may say "Ubuntu 24.04 LTS")
- **Location:** any
- **Login:** **password**: make it long (16+ characters) and write it down. If only SSH keys
  are offered, send Ronnie a screenshot.

When it shows as running, note its **IP address** and **username** (usually `root`).

## B3. Connect from your phone and make your own user (15 minutes)
In Termius: **Hosts → +**. Hostname = your IP, Username = `root`, Password = the server
password. Save, tap to connect, and accept the "fingerprint" question.

Make your own user (choose any name instead of `partner` if you like, and use it below):
```bash
adduser partner && usermod -aG sudo,adm partner
```
It asks for a new password twice (write it down), then some details: press **Enter** for each,
then **Y**. In Termius, edit the host: Username = `partner`, Password = the new one. Reconnect.
The line should end in `$`.

## B4. Install the miner software (about 20 minutes)
```bash
sudo apt-get update && sudo apt-get install -y git
```
```bash
git clone https://github.com/ronniethedevv/litmus.git && cd litmus
```
```bash
bash scripts/deploy/install.sh --miner
```
Done when it prints `== done`. If the connection drops, reconnect, `cd litmus`, and run it again.

Tell the scripts this is the miner machine:
```bash
mkdir -p ~/.litmus && echo miners > ~/.litmus/role
```

## B5. Create your testnet wallet (10 minutes)
```bash
bash scripts/deploy/wallets.sh
```
- Press **Enter** when asked.
- It shows **12 words**: write them on paper, in order. No screenshot.
- Choose a **wallet password**, twice, and write it down. It asks once more, then saves it
  privately on your server.
- It ends with your addresses. You can ignore the Discord message it prints: Ronnie sends you
  the test TAO you need.

**HANDOFF:** send Ronnie your **coldkey address** (the line starting `coldkey`).

## B6. Build the miners' reference data (one command, then a few hours)
```bash
cd ~/litmus && bash scripts/deploy/services.sh caches
```
It runs in the background, so you can close Termius. Check later; it ends with `CACHES DONE`:
```bash
tail -n 5 ~/.litmus/caches.log
```

## B7. Check your machine
```bash
cd ~/litmus && source .venv/bin/activate && python scripts/deploy/preflight.py
```
Send Ronnie a screenshot. A balance `WARN` is expected until he sends you test TAO.

---

## B8. HANDOFF: when Ronnie sends the NetUID and test TAO
Save the NetUID and your server's IP (replace the placeholders):
```bash
echo NETUID_FROM_RONNIE > ~/.litmus/netuid
```
```bash
echo YOUR.SERVER.IP > ~/.litmus/public_ip
```
Check the test TAO arrived:
```bash
cd ~/litmus && source .venv/bin/activate && btcli wallet balance -w litmus-owner -n test
```

## B9. Register your five miners (10 minutes)
Preview first (nothing is sent), then do it:
```bash
python scripts/deploy/chain_setup.py all --dry-run
```
```bash
python scripts/deploy/chain_setup.py all
```
It registers miner1–miner5 and publishes their addresses. It ends with a table.

**HANDOFF:** send Ronnie the table, and your public address list:
```bash
cat ~/.litmus/addresses.json
```
(Addresses only, safe to share.)

## B10. Start your miners (once B6 says CACHES DONE)
```bash
cd ~/litmus && bash scripts/deploy/services.sh install && bash scripts/deploy/services.sh start
```
It asks for your **server user password** (B3).
```bash
bash scripts/deploy/services.sh status
```
All five lines should say `active`. **HANDOFF:** tell Ronnie your miners are running; he starts
the validator after that.

## B11. During the 72 hours (2 minutes, once or twice a day)
```bash
cd ~/litmus && bash scripts/deploy/services.sh check
```
Send the screenshot to Ronnie. Don't restart or reboot unless asked.

## B12. Outreach (during the run, about an hour in total)
This tests whether people would pay for what Litmus does, the one thing research can't answer.
Use the drafts in `docs/research/outreach_drafts.md` (model makers, agent builders,
researchers). Send at least five messages from your own X or email accounts, and log every reply,
including "no", with the date, in a note you share with Ronnie.

## B13. After the run: the market pilot (about an hour, about $5)
1. Sign up at **openrouter.ai**, add **$5** of credits, and create an API key named
   `litmus-pilot` with a **$5 credit limit**.
2. Ronnie will send the exact server commands. The key goes onto your server the same private
   way as any token (pasted only into the server, never into chat).

## B14. Clean up after submission
Delete your server on Spaceship (not just stop it) and delete the OpenRouter key. Keep your
wallet's paper words.

## Checklist
- [ ] B1–B3 tools, server, user
- [ ] B4 installed (`--miner`), role `miners`
- [ ] B5 wallet created; coldkey address sent to Ronnie
- [ ] B6 reference data built (`CACHES DONE`)
- [ ] B7 preflight sent
- [ ] B8 NetUID and test TAO received
- [ ] B9 miners registered; table and addresses sent
- [ ] B10 miners started; Ronnie told
- [ ] B11 daily checks
- [ ] B12 outreach sent and replies logged
- [ ] B13 market pilot
- [ ] B14 cleanup
