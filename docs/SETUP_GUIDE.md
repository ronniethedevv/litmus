# Your setup guide: everything you do yourself, in order

This guide covers every step only you can do: accounts, the wallet, the subnet, the server and
the live run. It assumes no technical background. Each grey box is one copy-paste.

It is in two halves, so you pay for the server for as few hours as possible:
- **Phase A (free, no server):** accounts, the wallet, asking for test TAO (the slow part, it can
  take days), creating the subnet and registering it. All of this runs in a free **GitHub
  Codespace**: a temporary Linux computer that opens in your phone's browser.
- **Phase B (the server bills from here):** rent the VPS, move the wallet onto it, start the
  72-hour run, collect the results.

**Money, roughly:**
- VPS: Spaceship Standard 4 at $0.073/hour. The run itself is 72 hours, plus about half a day
  to set up and build the miners' data, so about **4 days ≈ $7**. Keeping it running until
  judging ends (Jan 16) costs about $1.75 a day more; see Part 12.
- Hugging Face field test: about $5.
- OpenRouter market pilot: about $5.
- Test TAO and the Codespace: free.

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

# Phase A: before the server (free)

## Part 1: Get the tools ready (10 minutes)
**1.1 Install Termius** (free) from the App Store or Google Play. It's the app that lets your
phone control the server later. You'll use the free plan.

**1.2 Find paper and a pen** for the wallet's recovery words in Part 3. Keep that paper
somewhere safe; don't photograph it.

**1.3 Make sure you can log in to** GitHub (you already can) and create a Discord account at
discord.com if you don't have one.

---

## Part 2: Open a GitHub Codespace (10 minutes)
A Codespace is a free temporary Linux computer that GitHub runs for you. You'll use it for every
chain step that doesn't need the server.

**2.1** In your phone's browser, open github.com/ronniethedevv/litmus. Turn on **desktop site**
(Chrome: ⋮ menu → Desktop site); the Codespace is much easier to use that way. Landscape helps.

**2.2** Tap the green **Code** button → **Codespaces** tab → **Create codespace on main**. Wait a
minute while it starts. It opens an editor that looks like VS Code.

**2.3 Find the terminal**: the panel at the bottom with a line ending in `$`. If you don't see
it: tap the ☰ menu (top left) → **Terminal** → **New Terminal**.

**2.4 Install the wallet and chain tools** (about a minute, no models):
```bash
pip install -q uv && uv venv -q --python 3.12 .venv && source .venv/bin/activate && uv pip install -q -e ".[chain]" && btcli --version
```
Done when it prints `11.3.7`.

**Coming back later:** go to github.com/codespaces, tap the codespace's name, open the
terminal, and run this first, every time:
```bash
source .venv/bin/activate
```
The Codespace switches itself off when you leave it for 30 minutes. That's fine: your files stay.
**Don't delete it** until Part 8 says so: it holds your wallet until then.

---

## Part 3: Create the testnet wallets (15 minutes)
In the Codespace terminal:
```bash
bash scripts/deploy/wallets.sh
```
What happens, in order:
1. It shows a message and waits: press **Enter**.
2. It prints a **mnemonic: 12 words**. **Write them on paper, in order.** This is the only way
   to recover the main wallet. No screenshot.
3. It asks you to choose a **wallet password**, twice. Write it down.
4. It creates the validator's key and prints its 12 words. Writing them down is optional.
5. It asks for the wallet password **once more** and saves it privately, so the validator can
   run unattended later.
6. It creates a **second wallet for the miners** (the chain should see them as independent
   miners, not as the subnet owner). Press **Enter**, then type **the same wallet password**
   when asked (twice). Its 12 words: writing them down is optional; it only ever holds a little
   test TAO.
7. It prints `Password check: OK (unlocks both coldkeys)`, a list of addresses, and a
   ready-made Discord message.

**3.1 Send me the list of addresses** (the lines starting `coldkey`, `miners_coldkey`, `owner`,
`validator`, `miner1` … `miner5`). These are public and safe to share.

---

## Part 4: Ask for test TAO (5 minutes, then wait; can take days)
**4.1** Open Discord, join the Bittensor server: **discord.gg/bittensor**.

**4.2** Open this thread (the one the official docs point to for testnet TAO):
https://discord.com/channels/799672011265015819/1107738550373454028/threads/1331693251589312553

**4.3** Post the message that `wallets.sh` printed. It contains your **coldkey address** (the
first one) and asks for 10 test TAO. Only ever post the address.

**4.4** Check the HackQuest page's sidebar (More → **Faucet**) in case it offers Bittensor
testnet TAO; it might be faster.

**4.5 Check your balance any time** in the Codespace:
```bash
source .venv/bin/activate && btcli wallet balance -w litmus-owner -n test
```

---

## Part 5: Hugging Face account (10 minutes, any time; no cost yet)
**5.1** Sign up at **huggingface.co**.

**5.2** Add your card: profile picture → **Settings** → **Billing** → add a payment method.
Nothing is charged until you create endpoints in Part 10.

**5.3** Create a token: **Settings** → **Access Tokens** → **Create new token**.
- Type: **Read** is the simplest. Name it `litmus-vps`.
- Save it in your phone's password manager for now; you'll paste it into the server in Part 10.
- If Part 10's test later fails with an access error, create a **Fine-grained** token instead
  and tick the permission about **calling your Inference Endpoints**.

---

## Part 6: When the TAO arrives: create and register the subnet (20 minutes, still free)
All in the Codespace terminal. Start with:
```bash
source .venv/bin/activate
```
**6.1 Preview, then create the subnet:**
```bash
python scripts/deploy/chain_setup.py create --dry-run
```
```bash
python scripts/deploy/chain_setup.py create --wait
```
Testnet allows only **one new subnet every 720 blocks (about 2.4 hours) across the whole
network**, and every team races for it. Recent slots all went to whoever landed in the slot's very
first block, so `--wait` signs the transaction in advance with a small priority tip (τ0.25, only
paid if it gets in) and sends it from two blocks before the slot, every half second. If
another team still gets in first, it tries again at the next slot. You need at least τ1.25 for
this step. Keep the Codespace tab open
while it waits (its countdown output keeps the Codespace awake). When it succeeds it prints
the **NetUID**. **Send it to me.**

**6.2 Activate it:**
```bash
python scripts/deploy/chain_setup.py start
```
If it says it's too early, it tells you how long to wait; run it again then.

**6.3 Register the validator and the five miners.** This first moves τ0.1 from your main wallet
to the miners' wallet to pay their registrations (each costs about τ0.0005 right now):
```bash
python scripts/deploy/chain_setup.py register --dry-run
```
```bash
python scripts/deploy/chain_setup.py register
```

**6.4 Stake on the validator** (this gives it permission to set weights):
```bash
python scripts/deploy/chain_setup.py stake
```

**6.5 Check:**
```bash
python scripts/deploy/chain_setup.py status
```
It shows a table of six names with numbers. **Send me a screenshot.** The `axon` column is
empty for now; that gets filled once the server exists (Part 9).

**Now you're ready to rent the server.** Everything before this point was free.

---

# Phase B: the server (billing starts here)

## Part 7: Rent the VPS and connect (30 minutes)
**7.1 Order it.** In your Spaceship account, go to the VPS hosting page and choose:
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
little from the ones here. Keep the support email where Spaceship confirmed our workload is
allowed, in case anyone asks.

**7.2 Wait until it shows as running**, then note its **IP address** (four numbers with dots,
like `203.0.113.25`). The username is usually `root`.

**7.3 Add the server in Termius:** open Termius → **Hosts** → **+** (New Host).
- Alias: `litmus`
- Hostname: the IP address
- Username: `root`
- Password: the server password from 7.1
- Save, then tap the host to connect. The first time, it asks whether to trust the server's
  "fingerprint": tap **Accept / Continue**.

You're in when you see a line ending in `#`.

**7.4 Make your own user.** The setup scripts must not run as `root`. Copy-paste:
```bash
adduser ronnie && usermod -aG sudo,adm ronnie
```
(`sudo` lets you run admin commands; `adm` lets the health check read the logs.) It asks for a
new password twice (invisible typing). Write this one down too; it's the one you'll type
whenever a command says `[sudo] password`. Then it asks for a full name, room number and so on:
just press **Enter** for each, then **Y**.

**7.5 Reconnect as that user.** In Termius, edit the host (long-press → Edit): change Username
to `ronnie` and Password to the one you just made. Save, close the old session, connect again.
You're right when the line ends in `$` instead of `#`.

---

## Part 8: Install, then move the wallet over (about 45 minutes)
**8.1 Get the code:**
```bash
sudo apt-get update && sudo apt-get install -y git
```
```bash
git clone https://github.com/ronniethedevv/litmus.git && cd litmus
```

**8.2 Install** (a few minutes plus a 1.9 GB download; the screen scrolls a lot, that's fine):
```bash
bash scripts/deploy/install.sh
```
Done when it prints `== done`. If the connection drops: reconnect, type `cd litmus`, and run the
same command again; it carries on.

**8.3 Start building the miners' reference data straight away.** It takes a few hours and runs
in the background, so start it now and do the rest while it works:
```bash
cd ~/litmus && bash scripts/deploy/services.sh caches
```

**8.4 Copy the wallet from the Codespace to the server.** Go back to the **Codespace** terminal
(Part 2, "Coming back later") and run this, with your server's IP in place of `YOUR.SERVER.IP`:
```bash
scp -r ~/.bittensor ~/.litmus ronnie@YOUR.SERVER.IP:~/
```
It asks whether to continue connecting: type `yes`. Then it asks for **ronnie's server password**
(Part 7.4). It copies a handful of small files and finishes.

**8.5 Check it arrived.** Back in **Termius** (on the server):
```bash
cd ~/litmus && bash scripts/deploy/wallets.sh
```
This time it creates nothing: every line says `exists: keeping it`, then
`Password check: OK (unlocks both coldkeys)` and the same addresses as in Part 3. **Check the
`coldkey` line matches** what you sent me in 3.1.

**8.6 Delete the Codespace** now that the wallet is on the server: github.com/codespaces → the
`⋯` next to it → **Delete**. (Your paper words can always restore the wallet.)

---

## Part 9: Publish the server's address and check the machine (10 minutes)
```bash
cd ~/litmus && source .venv/bin/activate
```
**9.1 Tell the scripts the server's IP** (the same IP as in Termius):
```bash
echo YOUR.SERVER.IP > ~/.litmus/public_ip
```
(Replace `YOUR.SERVER.IP` with the real numbers.)

**9.2 Publish it on chain, then check:**
```bash
python scripts/deploy/chain_setup.py serve
```
```bash
python scripts/deploy/chain_setup.py status
```
The `axon` column now shows your IP for all six. **Send me a screenshot.**

**9.3 Check the machine:**
```bash
python scripts/deploy/preflight.py
```
**Send me a screenshot.** No line should say `FAIL`. A `WARN` on the balance is expected (the
subnet already used most of it), and `NTP` or `vCPUs` may show `WARN` too; I'll tell you if any
of those matter.

**9.4 Check the reference data** now and then (it ends with `CACHES DONE`):
```bash
tail -n 5 ~/.litmus/caches.log
```

---

## Part 10: Hugging Face field test (30 minutes; starts the ~$5 cost)
Do this **once the log in 9.4 shows `miner4: building`** (the last of the four), not earlier,
because endpoints bill by the minute.

**10.1 Create endpoint 1:** go to **endpoints.huggingface.co** → **New endpoint** (or "+").
- Model: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`
- When it asks which file: `qwen2.5-0.5b-instruct-q8_0.gguf`
- Hardware: **CPU**, the **smallest** instance (around $0.03/hour). If it fails to start,
  delete it and pick the next size up.
- Security: **Protected**
- Autoscaling: set scale-to-zero to **never** / turn it **off**
- Name: `ep-1` (don't use words like "genuine" or "fake")

**10.2 Create endpoint 2** exactly the same way, but with the file
`qwen2.5-0.5b-instruct-q4_0.gguf` and the name `ep-2`.

**10.3** Wait until both show **Running**. Copy each one's **endpoint URL** into your notes
app, labelled 1 (q8_0) and 2 (q4_0).

**10.4 Put the token on the server.** Run this, paste the token when asked (nothing shows;
that's normal), press Enter:
```bash
mkdir -p ~/.litmus && read -r -s -p "Paste the Hugging Face token: " T && printf 'HF_TOKEN=%s\n' "$T" > ~/.litmus/secrets.env && chmod 600 ~/.litmus/secrets.env && unset T && echo && echo saved
```

**10.5 Seal the truth:**
```bash
cd ~/litmus && source .venv/bin/activate && python scripts/deploy/field_test.py setup
```
Paste endpoint 1's URL when it asks for the **genuine** one, then endpoint 2's for the
**swap**. It prints a **truth hash**: **send it to me** so I commit it before the run.

**10.6 Check both answer:**
```bash
python scripts/deploy/field_test.py ping
```
Both lines should say `OK`. Send me a screenshot either way.

---

## Part 11: Start the live run (5 minutes)
Once 9.4 shows `CACHES DONE`:
```bash
cd ~/litmus && bash scripts/deploy/services.sh install && bash scripts/deploy/services.sh start
```
It asks for your **server user password** (Part 7.4), invisible typing.
```bash
bash scripts/deploy/services.sh status
```
Every line should say `active`. **Send me a screenshot.** The first audit round starts at the
next epoch (up to about 72 minutes).

**During the 72 hours (2 minutes, once or twice a day):**
```bash
cd ~/litmus && bash scripts/deploy/services.sh check
```
Send me a screenshot each time. Lines say `OK`, `WARN` or `FAIL`; I'll tell you what, if
anything, to do. Don't restart or reboot the server unless I ask: a restart costs an epoch.

**Record the demo footage during the run**, while everything is live, so the server isn't
needed for it afterwards. I'll send you a short shot list (the `check` output, the metagraph,
the leaderboard) once the first epochs are in.

---

## Part 12: After the run (30 minutes)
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
Tell me when it's pushed.

**12.4 Decide when to switch the server off.** Two options:
- **Cheapest:** once I confirm the results arrived, delete the VPS (Spaceship → the server →
  **Delete**, not just stop; a stopped server may still bill). The subnet stays registered on
  testnet, but nothing runs on it any more.
- **Recommended if the budget allows:** keep it running until judging ends (Jan 16), about
  $1.75 a day, so judges who look at the NetUID see a live subnet with incentive flowing.

---

## Part 13: Market pilot (after the run, 15 minutes)
**13.1** Sign up at **openrouter.ai**, add **$5** of credits with your card.
**13.2** Create an API key (Keys → Create key, name `litmus-pilot`, credit limit **$5**).
I'll send the exact commands when we get there, and I'll aim to make it run in a Codespace so it
doesn't need the VPS. The key goes in the same private way as the Hugging Face token.

---

## Part 14: Clean up after submission
- Spaceship: **delete** the VPS if you haven't already.
- Hugging Face: check both endpoints are deleted; delete the `litmus-vps` token.
- OpenRouter: delete the `litmus-pilot` key.
- GitHub: delete the `litmus-results` token (it also expires on its own), and any leftover
  Codespace.
- Keep the wallet's paper words in case you want the testnet subnet back later.

---

## Your checklist
**Phase A (free)**
- [ ] Termius installed; paper ready; Discord account (Part 1)
- [ ] Codespace created; tools installed (Part 2)
- [ ] Wallets created; addresses sent (Part 3)
- [ ] Test TAO requested on Discord (Part 4)
- [ ] Hugging Face account + card + token (Part 5)
- [ ] TAO arrived; subnet created; NetUID sent; registered; staked; status sent (Part 6)

**Phase B (paid)**
- [ ] VPS ordered (Standard 4, Ubuntu 24.04); connected; own user (Part 7)
- [ ] Installed; caches started; wallet copied and checked; Codespace deleted (Part 8)
- [ ] Served; status + preflight sent (Part 9)
- [ ] Field test set up; truth hash sent; ping OK (Part 10)
- [ ] Services started; status sent; daily checks; demo footage (Part 11)
- [ ] Results exported and pushed; endpoints deleted; VPS decision (Part 12)
- [ ] Market pilot (Part 13)
- [ ] Cleanup (Part 14)
