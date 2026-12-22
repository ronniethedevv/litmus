# Your setup guide: everything you do yourself, in order

> **Working with a partner?** Use the two-person guides instead: you run the validator
> (`docs/SETUP_GUIDE_VALIDATOR.md`), your partner runs the miners on his own server
> (`docs/SETUP_GUIDE_MINERS.md`). Same total cost, split in half.

This guide covers every step only you can do: accounts, payments, the server, the wallet and the
live run. It assumes no technical background. Each grey box is one copy-paste. Do the parts in
order: some steps take days of waiting, and the order keeps that wait as short as possible.

**Money you'll spend, roughly:** VPS about $55–60 (Dec 10 → Jan 12), Hugging Face endpoints
about $5, OpenRouter pilot about $5. Test TAO is free.

---

## The golden rules (read once)
1. **Never type or paste these into any chat, Discord, email or website:** your wallet's
   12-word mnemonic, your wallet password, any token or API key. Nobody legitimate will ask.
2. **Safe to share with me:** wallet *addresses* (they start with `5`), the NetUID, the output
   of the check commands, and screenshots of them.
3. **Discord scams:** after you post in the Bittensor Discord, strangers may DM you offering
   help or TAO. Ignore every DM. Real help happens in the public thread.
4. **When a terminal asks for a password, nothing appears while you type.** That's normal. Type
   it and press Enter.
5. **If anything looks wrong, stop and send me a screenshot.** Don't improvise fixes.

---

## Part 1 — Get the tools ready (10 minutes, any time)
**1.1 Install Termius** (free) from the App Store or Google Play. It's the app that lets your
phone control the server. You'll use the free plan.

**1.2 Find paper and a pen** for the wallet's recovery words in Part 4. Keep that paper
somewhere safe; don't photograph it.

**1.3 Make sure you can log in to** GitHub (you already can) and create a Discord account at
discord.com if you don't have one.

---

## Part 2 — Rent the VPS on Spaceship (15 minutes)
The VPS is the always-on computer that runs the validator and the five miners.

**2.1 Order it.** In your Spaceship account, go to the VPS hosting page and choose:
- **Plan:** **Standard 4** (8 cores, 16 GiB RAM, 320 GB). Not CPU-optimized 3: it has too little
  memory for our setup.
- **Billing:** pay-as-you-go, with your card.
- **Operating system / image:** **Ubuntu 24.04** (it may say "Ubuntu 24.04 LTS"). Not Debian,
  not another Ubuntu version.
- **Location / region:** any. Pick whichever is first or closest to you.
- **Server name / hostname:** anything, for example `litmus`.
- **Login / authentication:** choose **password**, and make it long (at least 16 characters,
  letters and numbers). Write it down. If it only offers SSH keys, send me a screenshot and
  I'll walk you through that instead.

Only the plan and the operating system matter; the labels on Spaceship's page may differ a
little from the ones here.

**2.2 Wait until it shows as running**, then note two things from the server's page:
- its **IP address** (four numbers with dots, like `203.0.113.25`)
- the **username** (usually `root`)

**2.3 Save the support email** where Spaceship confirmed our workload is allowed. If anyone
ever asks about the server, reply on that thread.

---

## Part 3 — Connect to the server and make your own user (15 minutes)
**3.1 Add the server in Termius:** open Termius → **Hosts** → **+** (New Host).
- Alias: `litmus`
- Hostname: the IP address from 2.2
- Username: `root`
- Password: the server password from 2.1
- Save, then tap the host to connect. The first time, it asks whether to trust the server's
  "fingerprint": tap **Accept / Continue**.

You're in when you see a line ending in `#`.

**3.2 Make your own user.** The setup scripts must not run as `root`. Copy-paste:
```bash
adduser ronnie && usermod -aG sudo,adm ronnie
```
(`sudo` lets you run admin commands; `adm` lets the health check read the logs.) It asks for a
new password twice (invisible typing). Write this one down too; it's the one
you'll type whenever a command says `[sudo] password`. Then it asks for a full name, room number
and so on: just press **Enter** for each, then **Y**.

**3.3 Reconnect as that user.** In Termius, edit the host (long-press → Edit): change Username
to `ronnie` and Password to the one you just made. Save, close the old session, connect again.
You're right when the line ends in `$` instead of `#`.

---

## Part 4 — Install everything and create the wallet (about 45 minutes)
**4.1 Get the code:**
```bash
sudo apt-get update && sudo apt-get install -y git
```
```bash
git clone https://github.com/ronniethedevv/litmus.git && cd litmus
```

**4.2 Install** (a few minutes plus a 1.9 GB download; the screen scrolls a lot, that's fine):
```bash
bash scripts/deploy/install.sh
```
Done when it prints `== done`. If the connection drops: reconnect, type `cd litmus`, and run the
same command again; it carries on.

**4.3 Create the testnet wallet:**
```bash
bash scripts/deploy/wallets.sh
```
What happens, in order:
1. It shows a message and waits: press **Enter**.
2. It prints a **mnemonic: 12 words**. **Write them on paper, in order.** This is the only way
   to recover the wallet. No screenshot.
3. It asks you to choose a **wallet password**, twice. Write it down (a different one from your
   server password).
4. It creates six more keys and prints their 12 words each. Writing them down is optional.
5. It asks for the wallet password **once more** and saves it privately on the server, so the
   validator can run unattended.
6. It prints `Password check: OK`, a list of addresses, and a ready-made Discord message.

**4.4 Send me the list of addresses** (the lines starting `coldkey`, `owner`, `validator`,
`miner1` … `miner5`). These are public and safe to share.

**4.5 Check the machine:**
```bash
source .venv/bin/activate && python scripts/deploy/preflight.py
```
Send me a screenshot. No line should say `FAIL`. A `WARN` on the balance is expected (no TAO
yet), and `NTP` or `vCPUs` may show `WARN` too; I'll tell you if any of those matter.

---

## Part 5 — Ask for test TAO (5 minutes, then wait; can take days)
**5.1** Open Discord, join the Bittensor server: **discord.gg/bittensor**.

**5.2** Open this thread (the one the official docs point to for testnet TAO):
https://discord.com/channels/799672011265015819/1107738550373454028/threads/1331693251589312553

**5.3** Post the message that `wallets.sh` printed. It contains your **coldkey address** and
asks for 10 test TAO. Only ever post the address.

**5.4** Check the HackQuest page's sidebar (More → **Faucet**) in case it offers Bittensor
testnet TAO; it might be faster.

**5.5 Check your balance any time:**
```bash
cd ~/litmus && source .venv/bin/activate && btcli wallet balance -w litmus-owner -n test
```

---

## Part 6 — While you wait for TAO (one command, then a few hours)
Build the miners' reference data. It runs in the background; you can close Termius.
```bash
cd ~/litmus && bash scripts/deploy/services.sh caches
```
Check on it later (it ends with `CACHES DONE`):
```bash
tail -n 5 ~/.litmus/caches.log
```

---

## Part 7 — Hugging Face account (10 minutes, any time; no cost yet)
**7.1** Sign up at **huggingface.co**.

**7.2** Add your card: profile picture → **Settings** → **Billing** → add a payment method.
Nothing is charged until you create endpoints in Part 9.

**7.3** Create a token: **Settings** → **Access Tokens** → **Create new token**.
- Type: **Read** is the simplest. Name it `litmus-vps`.
- Copy it somewhere safe for a few minutes; you'll paste it into the server in Part 9.
- If Part 9's test later fails with an access error, create a **Fine-grained** token instead
  and tick the permission about **calling your Inference Endpoints**.

---

## Part 8 — When the TAO arrives: create the subnet (20 minutes)
Connect in Termius, then:
```bash
cd ~/litmus && source .venv/bin/activate
```
**8.1 Tell the scripts the server's IP** (the same IP as in Termius):
```bash
echo YOUR.SERVER.IP > ~/.litmus/public_ip
```
(Replace `YOUR.SERVER.IP` with the real numbers.)

**8.2 Preview, then create the subnet:**
```bash
python scripts/deploy/chain_setup.py create --dry-run
```
```bash
python scripts/deploy/chain_setup.py create
```
It prints the **NetUID**. **Send it to me.**

**8.3 Activate it:**
```bash
python scripts/deploy/chain_setup.py start
```
If it says it's too early, it tells you how long to wait; run it again then.

**8.4 Register the validator and miners:**
```bash
python scripts/deploy/chain_setup.py all --dry-run
```
```bash
python scripts/deploy/chain_setup.py all
```
It ends with a table. **Send me a screenshot of the table.**

---

## Part 9 — Hugging Face field test (30 minutes; starts the ~$5 cost)
Do this right before Part 10, not days earlier, because endpoints bill by the minute.

**9.1 Create endpoint 1:** go to **endpoints.huggingface.co** → **New endpoint** (or "+").
- Model: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`
- When it asks which file: `qwen2.5-0.5b-instruct-q8_0.gguf`
- Hardware: **CPU**, the **smallest** instance (around $0.03/hour). If it fails to start,
  delete it and pick the next size up.
- Security: **Protected**
- Autoscaling: set scale-to-zero to **never** / turn it **off**
- Name: `ep-1` (don't use words like "genuine" or "fake")

**9.2 Create endpoint 2** exactly the same way, but with the file
`qwen2.5-0.5b-instruct-q4_0.gguf` and the name `ep-2`.

**9.3** Wait until both show **Running**. Copy each one's **endpoint URL** into your notes
app, labelled 1 (q8_0) and 2 (q4_0).

**9.4 Put the token on the server.** Run this, paste the token when asked (nothing shows;
that's normal), press Enter:
```bash
mkdir -p ~/.litmus && read -r -s -p "Paste the Hugging Face token: " T && printf 'HF_TOKEN=%s\n' "$T" > ~/.litmus/secrets.env && chmod 600 ~/.litmus/secrets.env && unset T && echo && echo saved
```

**9.5 Seal the truth:**
```bash
cd ~/litmus && source .venv/bin/activate && python scripts/deploy/field_test.py setup
```
Paste endpoint 1's URL when it asks for the **genuine** one, then endpoint 2's for the
**swap**. It prints a **truth hash**: **send it to me** so I commit it before the run.

**9.6 Check both answer:**
```bash
python scripts/deploy/field_test.py ping
```
Both lines should say `OK`. Send me a screenshot either way.

---

## Part 10 — Start the live run (5 minutes)
```bash
cd ~/litmus && bash scripts/deploy/services.sh install && bash scripts/deploy/services.sh start
```
It asks for your **server user password** (Part 3.2), invisible typing.
```bash
bash scripts/deploy/services.sh status
```
Every line should say `active`. **Send me a screenshot.** The first audit round starts at the
next epoch (up to about 72 minutes).

---

## Part 11 — During the 72 hours (2 minutes, once or twice a day)
```bash
cd ~/litmus && bash scripts/deploy/services.sh check
```
Send me a screenshot each time. Lines say `OK`, `WARN` or `FAIL`; I'll tell you what, if
anything, to do. Don't restart or reboot the server unless I ask: a restart costs an epoch.

To see the private leaderboard page's data, I can also ask you to run:
```bash
bash scripts/deploy/services.sh leaderboard
```

---

## Part 12 — After the run (30 minutes)
**12.1 Export the results and the field-test report:**
```bash
cd ~/litmus && source .venv/bin/activate && python scripts/deploy/export_run.py
```
```bash
python scripts/deploy/field_test.py report
```

**12.2 Delete both Hugging Face endpoints** (endpoints.huggingface.co → each endpoint →
Settings → **Delete**). This stops their billing.

**12.3 Send the results to GitHub.** First make a one-time GitHub token:
- GitHub → profile picture → **Settings** → **Developer settings** → **Personal access tokens**
  → **Fine-grained tokens** → **Generate new token**
- Name: `litmus-results`. Expiration: **7 days**.
- Repository access: **Only select repositories** → `litmus`
- Permissions → Repository permissions → **Contents: Read and write**
- Generate, and copy it.

Then on the server:
```bash
cd ~/litmus && git config user.name "RONNIE" && git config user.email "102187721+ronniethedevv@users.noreply.github.com"
```
```bash
git checkout -b live-results && git add results/ && git commit -m "Live testnet results" && git push origin live-results
```
When it asks: **Username** = `ronniethedevv`, **Password** = paste the GitHub token (invisible).
Tell me when it's pushed; I'll take it from there.

---

## Part 13 — Market pilot (after the run, 15 minutes)
**13.1** Sign up at **openrouter.ai**, add **$5** of credits with your card.
**13.2** Create an API key (Keys → Create key, name `litmus-pilot`, credit limit **$5**).
I'll send the exact server commands for this part when we get there; the key goes onto the
server the same private way as the Hugging Face token.

---

## Part 14 — Demo video (before submission)
The script is in `docs/DEMO_SCRIPT.md`; I'll fill in the live numbers first. Record on your
phone with its screen recorder (Termius and the GitHub page), and read the voice-over. 3–5
minutes.

---

## Part 15 — Clean up after submission
- Spaceship: **delete** the VPS (not just stop it; a stopped server may still bill).
- Hugging Face: check both endpoints are deleted; delete the `litmus-vps` token.
- OpenRouter: delete the `litmus-pilot` key.
- GitHub: delete the `litmus-results` token (it also expires on its own).
- Keep the wallet's paper words in case you want the testnet subnet back later.

---

## Your checklist
- [ ] Termius installed; paper ready; Discord account (Part 1)
- [ ] VPS ordered: Standard 4, Ubuntu 24.04 (Part 2)
- [ ] Connected; own user created (Part 3)
- [ ] Installed; wallet created; addresses + preflight sent (Part 4)
- [ ] Test TAO requested on Discord (Part 5)
- [ ] Reference caches built (Part 6)
- [ ] Hugging Face account + card + token (Part 7)
- [ ] TAO arrived; subnet created; NetUID sent; registered (Part 8)
- [ ] Field test set up; truth hash sent; ping OK (Part 9)
- [ ] Services started; status sent (Part 10)
- [ ] Daily checks for 72 h (Part 11)
- [ ] Results exported and pushed; endpoints deleted (Part 12)
- [ ] Market pilot (Part 13)
- [ ] Demo video (Part 14)
- [ ] Cleanup (Part 15)
