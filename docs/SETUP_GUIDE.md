# Your setup guide: what's left

Everything before the server is done. This guide now holds only what's left, in order: rent the
server, move the wallets onto it, run the subnet for 72 hours, and send the results. It assumes
no technical background. A grey box is either a command to copy-paste or, where the guide says
so, what you should see after one.

(The earlier steps, from making the wallets to creating the subnet, are in this file's git
history. For a setup from scratch on a single server, see `scripts/deploy/README.md`.)

---

## Where things stand (done, nothing to do)
- **Subnet NetUID 843** exists on testnet (created 2 January 2027 at block 8794898) and is
  started, so emissions are on.
- **Registered:** `default` (the owner, uid 0), `validator` (uid 1), `miner1` to `miner5`
  (uids 2 to 6).
- **The validator has stake and a permit:** τ2 staked, which became 30.6 of the subnet's own
  tokens, and the chain gave it its validator permit at the next round.
- **The wallets** (`litmus-owner`, `litmus-miners`) and the password file are in your GitHub
  Codespace. Grok's computer deleted its copy.
- **No wallet needs more test TAO.** The owner wallet (about τ9.76) pays the only recurring
  cost: the validator's on-chain commitment each round, about τ0.0144 each, so about τ0.9 for
  the 72-hour run and about τ3.7 if the server stays on until 16 January. Publishing the
  addresses and setting weights cost nothing, and the miners make no paid transactions, so the
  miners' wallet (about τ0.02) is fine as it is.

## What's left, at a glance
| Part | What | Your time |
|---|---|---|
| 1 to 2 | Rent the server and connect to it | 30 min |
| 3 to 4 | Install, then start building the miners' data (takes hours, runs by itself) | 20 min + waiting |
| 5 | Copy the wallets from the Codespace to the server | 10 min |
| 6 | Publish the server's address on chain, check the machine | 10 min |
| 7 | Hugging Face field test (do it while Part 4 builds) | 30 min |
| 8 | Start the 72-hour run, once Part 4 has finished | 10 min |
| 9 | During the run: a 2-minute check twice a day, record demo footage | 5 min a day |
| 10 | After the run: export the results and send them to GitHub | 30 min |
| 11 to 13 | Decide when to switch the server off, market pilot, cleanup | 20 min |

**Sitting 1** is Parts 1 to 7: about two hours, much of it waiting for downloads.
**Sitting 2** is Part 8, a few hours later, when the miners' data is ready.

**Deadline:** submissions close on 12 January 2027. Start the run (Part 8) by **6 January** at
the latest, so it ends by 9 January and leaves time to write up the results.

**Money, roughly:**
- The server (Spaceship Standard 4): about $0.073 an hour. Setup plus the 72-hour run is about
  4 days, so **about $7**. Keeping it on until judging ends (16 January) adds about $1.75 a day
  (Part 11).
- Hugging Face field test: **about $5** (two endpoints at about $0.033 an hour each).
- OpenRouter market pilot, after the run: **about $5**.

---

## The golden rules (read once)
1. **Never type or paste these into any chat, Discord, email or website:** the wallet's 12
   words, the wallet password, the server passwords, your Hugging Face token, your GitHub token.
   Nobody legitimate will ask for them, including me.
2. **Safe to send me:** wallet addresses (they start with `5`), the NetUID, the server's IP
   address, the truth hash from Part 7, and screenshots of the commands in this guide.
3. **When a terminal asks for a password, nothing appears while you type.** That's normal. Type
   it and press Enter.
4. **If anything looks wrong, stop and send me a screenshot.** Don't improvise fixes, and don't
   run a step twice "just in case" unless this guide says it's safe.
5. **How to paste in Termius:** long-press inside the terminal, then tap **Paste**. After
   pasting a command, press Enter (the return key) to run it.

---

## Before you start (2 minutes)
- **Delete the wallet file you downloaded for Grok.** The `owner.tgz` file is still on the
  device you downloaded it to (usually the **Downloads** folder). Delete it, and empty the bin
  or trash if you use one. It holds the owner wallet and its password.
- **Optional:** delete the Grok conversation you sent `owner.tgz` in, so no copy stays in the
  chat.
- **Have ready:** your Spaceship login and card, the Termius app, a notes app for the server's
  IP address and passwords, and your Hugging Face login if you already made one.

---

# Sitting 1

## Part 1: Rent the server (15 minutes)
**1.1 Order it.** In your Spaceship account, go to the VPS hosting page and choose:
- **Plan:** **Standard 4** (8 cores, 16 GiB RAM, 320 GB). Not a smaller plan: 8 GiB plans are
  too small for the validator and five miners together.
- **Billing:** pay-as-you-go, with your card.
- **Operating system / image:** **Ubuntu 24.04** (it may say "Ubuntu 24.04 LTS"). Not Debian,
  not another Ubuntu version.
- **IP address:** it needs a **public IPv4** address (four numbers with dots). If the page
  offers IPv4 as an option, tick it.
- **Location / region:** any. Pick the first one or the closest to you.
- **Server name / hostname:** anything, for example `litmus`.
- **Login / authentication:** choose **password**, and make it long (at least 16 characters,
  letters and numbers). Save it in your notes. If it only offers SSH keys, stop and send me a
  screenshot; I'll walk you through that instead.

Only the plan and the operating system really matter; Spaceship's labels may differ a little
from the ones here. Keep the support email where Spaceship confirmed our kind of workload is
allowed, in case anyone asks.

**1.2 Wait until it shows as running**, then write down:
- its **IP address** (four numbers with dots, like `203.0.113.25`);
- the **username** (usually `root`; the server's page or welcome email says).

Billing starts now.

---

## Part 2: Connect with Termius and make your own user (15 minutes)
**2.1 Add the server in Termius:** open Termius → **Hosts** → **+** → **New Host**.
- Alias: `litmus`
- Hostname: the IP address
- Username: `root` (or the username from 1.2)
- Password: the server password from 1.1
- Save.

**2.2 Connect:** tap the `litmus` host. The first time, it asks whether to trust the server's
"fingerprint": tap **Accept** (or **Continue**). You're in when you see a line ending in `#`
(for root) or `$`. A welcome text above it is normal; ignore it, including any line that says a
restart is required.

**2.3 Make your own user.** The setup scripts must not run as `root`. If your line ends in `#`,
paste:
```bash
adduser ronnie && usermod -aG sudo,adm ronnie
```
(If your line ends in `$` because Spaceship gave you a different user, use
`sudo adduser ronnie && sudo usermod -aG sudo,adm ronnie` instead.)

What happens:
1. `New password:` type a new password for `ronnie` (invisible), Enter. `Retype new password:`
   type it again. **Save it in your notes.** This is the password you'll type whenever a command
   says `[sudo] password for ronnie`.
2. It asks for Full Name, Room Number, Work Phone and so on: press **Enter** for each one.
3. `Is the information correct? [Y/n]` press **Enter**.

(`sudo` lets this user run admin commands; `adm` lets the health check read the logs.)

**2.4 Reconnect as `ronnie`.** In Termius, close the session (swipe it away or tap the ✕), then
go to **Hosts**, long-press `litmus` → **Edit**. Change **Username** to `ronnie` and **Password**
to the one you just made. Save, then tap `litmus` to connect again. You're right when the line
looks like `ronnie@...:~$` (ending in `$`).

**2.5 Check that `sudo` works:**
```bash
sudo whoami
```
It may show a short notice about using sudo responsibly, then `[sudo] password for ronnie:`.
Type ronnie's password. It should print `root`. If it says `ronnie is not in the sudoers file`,
send me a screenshot.

**Coming back to the server later:** open Termius → **Hosts** → tap `litmus`. After Part 3 is
done, run this first, every time:
```bash
cd ~/litmus && source .venv/bin/activate
```

---

## Part 3: Install the software (about 20 minutes, mostly downloading)
Keep your phone's screen on and Termius open during this part. If the phone locks or you switch
apps for long, the connection can drop. That does no harm: reconnect and run the same command
again, and it carries on where it stopped.

**3.1 Install git:**
```bash
sudo apt-get update && sudo apt-get install -y git
```
If it asks for ronnie's password, type it. Lots of text scrolls past; it's done when you get
the `$` line back.

**3.2 Download Litmus.** This downloads our work branch, which has today's fixes (the default
branch doesn't have them yet):
```bash
git clone -b claude/clever-gauss-azqpyp https://github.com/ronniethedevv/litmus.git && cd litmus && git log -1 --oneline
```
It ends with one line: a short code and a description of the latest change. Any line there is
fine.

**3.3 Install everything** (a few minutes, plus a 1.9 GB download of the two model files):
```bash
bash scripts/deploy/install.sh
```
It works through sections that start with `==` (with other lines in between):
```text
== system packages
== clock sync (btauth/1 rejects requests more than 30 s off)
== uv
== Python environment (.venv)
bittensor 11.3.7, llama-cpp-python 0.3.38, gguf ok
== models (claimed model Q8_0 + FP16 for the validator's secret quant mixes)
ok   qwen2.5-0.5b-instruct-q8_0.gguf
ok   qwen2.5-0.5b-instruct-fp16.gguf
== done
```
The model downloads show a progress bar. It's done when it prints `== done`. Ignore the
`Next: bash scripts/deploy/wallets.sh ...` line after it; this guide covers what's next.

If it stops with an error, or the connection drops:
```bash
cd ~/litmus && bash scripts/deploy/install.sh
```
Running it again is safe: it skips what's already done and resumes downloads. If the same
error comes back, send me a screenshot.

---

## Part 4: Start building the miners' data (2 minutes, then it runs by itself for hours)
Each honest miner needs its own reference data, made with the model on this server. Building it
takes a few hours: four miners, one after another, each needing 3,840 samples from the model. It
runs in the background, so start it now and carry on with Part 5 while it works. You can even
disconnect; it keeps going.

**4.1 Start it:**
```bash
cd ~/litmus && bash scripts/deploy/services.sh caches
```
It prints:
```text
Building 4 reference caches in the background (each prompt pool has a secret random seed).
Progress: tail -n 5 /home/ronnie/.litmus/caches.log   (ends with 'CACHES DONE')
```

**4.2 Check progress whenever you like:**
```bash
tail -n 5 ~/.litmus/caches.log
```
- At first it shows `miner1: building (09:15 UTC)` (your time will differ). Times are in UTC:
  add 1 hour for Lagos time.
- When one finishes you'll see `generated 3840 samples in ...s` and `saved ...`, then the next
  one starts with `miner2: building (...)`, and so on up to `miner4`.
- **It's finished when the last line says `CACHES DONE`.** Part 8 needs that.
- There's no `miner5` line: miner5 plays the lazy miner and doesn't need data.

---

## Part 5: Copy the wallets from the Codespace to the server (10 minutes)
**5.1 Open the Codespace.** In your browser (on a phone, turn on desktop site), go to
**github.com/codespaces** and tap your codespace's name. Wait for it to start (a minute or so).
Open the terminal at the bottom; if you don't see it: ☰ menu (top left) → **Terminal** →
**New Terminal**.

**5.2 Tidy up and check the files are there** (in the **Codespace** terminal):
```bash
cd /workspaces/litmus && rm -f wallets/owner.tgz && ls ~/.litmus
```
This deletes the leftover `owner.tgz` copy if there is one (no message either way), then lists
the Codespace's private Litmus folder. You should see at least `addresses.json`, `coldkey.pw`
and `netuid`.

**5.3 Copy the wallets and that folder to the server.** Replace `YOUR.SERVER.IP` with your
server's IP before pressing Enter (tap into the line and edit it):
```bash
scp -r ~/.bittensor ~/.litmus ronnie@YOUR.SERVER.IP:~/
```
What happens:
1. `Are you sure you want to continue connecting (yes/no/[fingerprint])?` type `yes`, Enter.
2. `ronnie@...'s password:` type **ronnie's server password** (Part 2.3), invisible, Enter.
3. It lists a handful of small files as it copies them, then gives you the `$` line back.

If it says `Connection timed out` or `Permission denied`, check the IP, try once more, then send
me a screenshot.

**5.4 Check the wallets on the server.** Back in **Termius** (the server), run:
```bash
cd ~/litmus && bash scripts/deploy/wallets.sh
```
This time it creates nothing and asks for nothing. You should see:
```text
coldkey exists: keeping it
hotkey litmus-owner/validator exists: keeping it
password file exists: /home/ronnie/.litmus/coldkey.pw
miners coldkey exists: keeping it
hotkey litmus-miners/miner1 exists: keeping it
... (the same for miner2 to miner5)

Password check: OK (unlocks both coldkeys)
```
followed by the list of addresses. **Check two of them:**
- `coldkey` should start with `5FqZne8S`
- `validator` should start with `5G1mMV1x`

**Ignore the "== Funding" message at the end** (the one asking for test TAO): it's for new
wallets, and yours are already funded.

**5.5 Check the server knows the NetUID:**
```bash
cat ~/.litmus/netuid
```
It should print `843`.

**5.6 Keep the Codespace.** Don't delete it yet: it's your backup copy of both wallets until the
results are safely on GitHub (Part 13 deletes it). Don't run any more `chain_setup` commands in
it; from now on, everything happens on the server. You can close the browser tab; the Codespace
switches itself off when idle.

---

## Part 6: Publish the server's address and check the machine (10 minutes)
All in Termius, on the server.

**6.1 Get ready:**
```bash
cd ~/litmus && source .venv/bin/activate
```
The line now starts with `(.venv)`.

**6.2 Tell the scripts the server's IP.** Replace `YOUR.SERVER.IP` with the same IP you used in
Termius:
```bash
echo YOUR.SERVER.IP > ~/.litmus/public_ip && cat ~/.litmus/public_ip
```
It prints the IP back. Check it carefully: four numbers with dots, no spaces, no letters.

**6.3 Publish the six addresses on chain** (the validator's and the five miners'):
```bash
python scripts/deploy/chain_setup.py serve
```
It prints six lines starting with `$ btcli tx serve-axon --netuid 843 ...`, one each for
`validator` (port 8100) and `miner1` to `miner5` (ports 8091 to 8095), then gives the `$` line
back. It takes a minute or two. If any line is followed by `btcli failed`, send me a screenshot.
**Don't run it twice within 10 minutes:** the chain only allows one address change per hotkey
every 50 blocks, so a quick second run fails for no useful reason.

**6.4 Check:**
```bash
python scripts/deploy/chain_setup.py status
```
The same table as in the Codespace, with two differences:
- The **`axon`** column now shows your server's IP (with a port) for `validator` and `miner1` to
  `miner5`. The `default` row stays `-`; that's normal (the owner key doesn't serve anything).
- The **`permit`** column says `True` for `default` and `validator`, and `False` for the
  miners. That's right: only the validator needs a permit. If `validator` says `False`, tell me.

**Send me a screenshot.**

**6.5 Check the machine:**
```bash
python scripts/deploy/preflight.py
```
One line per check. What you should see:
```text
OK    python 3.12                  3.12.x
OK    bittensor                    11.3.7
OK    llama_cpp_python             0.3.38
OK    gguf                         ...
OK    model qwen2.5-0.5b-instruct-q8_0.gguf
OK    model qwen2.5-0.5b-instruct-fp16.gguf
OK    vCPUs                        8 (plan assumes 8 dedicated)
OK    RAM                          ... GB (plan: 16)
OK    free disk                    ...
OK    NTP synchronised             yes
OK    hotkeys                      7/7
OK    password file permissions    0o600
OK    password unlocks both coldkeys
OK    testnet reachable            block ...
OK    clock vs chain               ... s
OK    coldkey balance              τ9.7... (subnet creation now τ...)
{"ok": true, "fail": 0}
```
Your numbers will differ a little. **No line should say `FAIL`.** A `WARN` on `NTP`, `vCPUs`,
`RAM` or the balance is not an emergency. **Send me a screenshot** either way.

---

## Part 7: Hugging Face field test (30 minutes; billing starts at 7.2)
During the run, two real paid endpoints on Hugging Face join in. One serves the genuine model and
one quietly serves a cheaper version. Miners don't know which is which. After the run we reveal
the answer and check whether the network caught the cheap one.

You can do this part while Part 4 is still building. The endpoints then bill for a few extra
hours, at about 7 cents an hour for the two together.

**7.1 Account, card and token** (skip any you've already done):
- Sign up at **huggingface.co**.
- Add your card: profile picture → **Settings** → **Billing** → add a payment method. Endpoints
  need one.
- Create a token: **Settings** → **Access Tokens** → **Create new token**. Type: **Read**. Name:
  `litmus-vps`. Copy it into your phone's password manager (not a chat). You'll paste it into
  the server in 7.5.

**7.2 Create endpoint 1:** go to **endpoints.huggingface.co** → **New** (or **+ New
endpoint**).
- Model repository: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`
- When it asks which file: `qwen2.5-0.5b-instruct-q8_0.gguf`
- Hardware: **CPU**, the **smallest** instance (about $0.03 an hour). If it fails to start,
  delete it and pick the next size up.
- Security level: **Protected**
- Autoscaling: set scale-to-zero to **never** (or turn it **off**), so it never goes to sleep
  during the run
- Name: `ep-1` (don't use words like "genuine", "real" or "fake" in the name)
- Tap **Create endpoint**.

**7.3 Create endpoint 2** exactly the same way, but with the file
`qwen2.5-0.5b-instruct-q4_0.gguf` and the name `ep-2`.

**7.4 Wait until both show Running** (it can take 10 minutes or more). Open each one and copy
its **Endpoint URL** (it starts with `https://`) into your notes, labelled:
- `ep-1 (q8_0)`
- `ep-2 (q4_0)`

**7.5 Put the token on the server.** In Termius, run this, paste the token when asked (nothing
shows; that's normal), and press Enter:
```bash
mkdir -p ~/.litmus && read -r -s -p "Paste the Hugging Face token: " T && printf 'HF_TOKEN=%s\n' "$T" > ~/.litmus/secrets.env && chmod 600 ~/.litmus/secrets.env && unset T && echo && echo saved
```
It prints `saved`.

**7.6 Seal the answer** (the "truth"):
```bash
cd ~/litmus && source .venv/bin/activate && python scripts/deploy/field_test.py setup
```
1. `Paste the endpoint URL serving the GENUINE model (q8_0):` paste **ep-1's** URL, Enter.
2. `Paste the endpoint URL serving the CHEAP swap (q4_0):` paste **ep-2's** URL, Enter.

The script flips a coin to name them `hf-a` and `hf-b`, keeps the answer in a private file on the
server, and publishes a fingerprint of the answer on chain. It prints
`Sealed. Truth hash: ...` followed by 64 letters and numbers. **Send me the hash** (it's safe to
share: it reveals nothing). I'll commit it to GitHub before the run starts, so nobody can say we
changed the answer afterwards.

It also prints a line telling you to restart the services: **ignore it for now.** Nothing is
running yet; Part 8 starts everything and picks the endpoints up by itself.

If it prints `warning: on-chain seal failed`, send me a screenshot. The field test still works,
because the hash on GitHub is the backup seal.

**Run `setup` only once.** If something went wrong (a wrong URL, for example), tell me before
running it again.

**7.7 Check both endpoints answer:**
```bash
python scripts/deploy/field_test.py ping
```
You want:
```text
hf-a: OK (HTTP 200)
hf-b: OK (HTTP 200)
```
- `FAIL (HTTP 401)` or `FAIL (HTTP 403)`: the token can't call your endpoints. Create a
  **Fine-grained** token instead, tick the permission about **calling your Inference
  Endpoints**, run 7.5 again with the new token, then run this ping again. (No need to redo
  7.6.)
- Other failures: check both endpoints show Running, wait 5 minutes, ping again.

**Send me a screenshot.**

**That's the end of Sitting 1.** What you've sent me by now: the status table (6.4), the
preflight check (6.5), the truth hash (7.6) and the ping result (7.7).

---

# Sitting 2

## Part 8: Start the live run (10 minutes, once the data is built)
**8.1 Check the miners' data has finished.** Reconnect (Termius → `litmus`), then:
```bash
tail -n 5 ~/.litmus/caches.log
```
The last line must say `CACHES DONE`. If it doesn't, come back later.

**8.2 Install the services and start everything:**
```bash
cd ~/litmus && bash scripts/deploy/services.sh install && bash scripts/deploy/services.sh start
```
Along the way it asks for **ronnie's password** (`[sudo] password for ronnie:`). You should see:
```text
field test: real endpoints enabled (2 endpoints)
firewall: SSH, 8100 (validator gateway), 8091-8095 (miners) open
Installed for role 'all'. Start with: bash scripts/deploy/services.sh start
```
then a few lines starting `Created symlink` (normal), then
`started; check with: bash scripts/deploy/services.sh status`.

- `missing .../cache_miner4.json`: the data isn't finished. Wait for `CACHES DONE` and run 8.2
  again.
- No `field test:` line: tell me before going on (the endpoints wouldn't be in the run).
- No `firewall:` line: the server has no firewall program, which is fine; 8.5 checks that the
  ports are reachable.

**8.3 Check every part is running:**
```bash
bash scripts/deploy/services.sh status
```
Seven lines, all `active`:
```text
litmus-validator         active
litmus-miner@1           active
litmus-miner@2           active
litmus-miner@3           active
litmus-miner@4           active
litmus-miner@5           active
litmus-snapshot.timer    active
```
`activating` right after starting is fine; run it again a minute later. **Send me a screenshot.**

**8.4 Look at the validator's log:**
```bash
bash scripts/deploy/services.sh logs validator
```
Near the bottom you should see `real endpoints (unscored): hf-a, hf-b` and
`validator 5G1mMV1x...: gateway on 0.0.0.0:8100 (http://YOUR.SERVER.IP:8100)`. **Send me a
screenshot.**

**8.5 Check the server can be reached from outside.** Judges will check the validator from their
own computers, so test it from your phone's browser (not Termius). Type this address, with your
IP:
```text
http://YOUR.SERVER.IP:8100/epochs/latest
```
- Before the first round you'll see `{"error":"no epochs yet"}`. Afterwards it shows
  `{"epoch": ...}`. Either one means it's reachable.
- If your browser warns that the site isn't secure (it's `http`, not `https`), tap **Continue**.
  Nothing private is on this page.
- Then try a miner: `http://YOUR.SERVER.IP:8091/health`. It should show
  `{"error":"unauthorized"}`. That's correct: the miner only talks to the validator, but the
  message proves it's reachable.

If either page never loads (it spins, then times out), Spaceship may have its own firewall.
Send me a screenshot of that, and of any **Firewall** or **Security** section in the server's
page on Spaceship.

**8.6 Wait for the first round, then run the health check.** The first audit round starts at
the subnet's next round boundary: up to about 72 minutes after 8.2. After that:
```bash
cd ~/litmus && bash scripts/deploy/services.sh check
```
**Send me a screenshot.** Part 9 explains the lines.

The services restart by themselves if they crash, and after a reboot.

---

# During the run (72 hours)

## Part 9: Check on it twice a day (2 minutes each), and record demo footage
**9.1 The check.** Morning and evening, reconnect and run:
```bash
cd ~/litmus && bash scripts/deploy/services.sh check
```
**Send me a screenshot each time.** Each line starts with `OK`, `WARN` or `FAIL`:
- `services: all active`: everything is running.
- `last epoch: 8795..., committed 12 min ago`: the round number is a block number, so it's big,
  and it goes up by about 360 each round. "Committed N min ago" is normally under about 75
  minutes (one round); the check only says `FAIL` after about 160.
- `reveal: latest epoch still running` (WARN) is normal for the first round.
- `verdicts delivered: 5/5 responsive miners`: the miners handed in their reports. The two
  numbers should be equal.
- `errors in last 2 h of logs`: `none` is ideal. A `WARN` here isn't always a problem; I'll
  look at it.
- `free disk`: space left on the server.
- Under `last revealed epoch`, one line per miner: its latest score (`skill`), its smoothed
  score, and its share of the weight.

**What to expect:** our written prediction, committed before the run, says that over the last
day of the run miner1 to miner3 (the honest auditors) get about 33% of the weight each, miner4
(the naive auditor) about 1%, and miner5 (the lazy one) zero. Source:
`results/2026-11-30_testnet_prediction.json`. The first rounds bounce around more while the
smoothed scores warm up.

**9.2 Rules during the run:**
- **Don't reboot the server, and don't run `services.sh restart` or `stop`** unless I ask. A
  restart costs a round.
- **Don't run `chain_setup.py serve` again.**
- **Don't pause or delete the Hugging Face endpoints** until Part 10.
- A `FAIL` line: send me a screenshot and wait for my answer.

**9.3 Demo footage.** Record it during the run, while everything is live, so you don't need the
server for it afterwards. The demo script needs screen recordings of the services status, the
subnet status table, the one-command epoch verification and the leaderboard. I'll send you the
exact commands and the order once the first few rounds are in.

---

# After the run

## Part 10: Export the results and send them to GitHub (30 minutes)
**10.1 When:** 72 hours after you started the run in Part 8. The services keep running while you
export; that's fine.

**10.2 Export the run:**
```bash
cd ~/litmus && source .venv/bin/activate && python scripts/deploy/export_run.py
```
It prints a summary starting with `"LIVE_TESTNET": true` and `"netuid": 843`, with the number of
rounds (`"epochs"`, about 60 for 72 hours), then one line per neuron. **Send me a screenshot.**

**10.3 Reveal and score the field test:**
```bash
python scripts/deploy/field_test.py report
```
It first checks the private answer against the sealed hash (and refuses to go on if they
differ), then prints each endpoint's trust score and ends with `wrote results/..._field_test.json`.
**Send me a screenshot.**

**10.4 Delete both Hugging Face endpoints** to stop their billing: endpoints.huggingface.co →
`ep-1` → **Settings** → **Delete**, then the same for `ep-2`.

**10.5 Make a one-time GitHub token** so the server can upload the results:
- GitHub → profile picture → **Settings** → **Developer settings** → **Personal access tokens**
  → **Fine-grained tokens** → **Generate new token**
- Name: `litmus-results`. Expiration: **7 days**.
- Repository access: **Only select repositories** → `litmus`
- Permissions → Repository permissions → **Contents: Read and write**
- Tap **Generate token** and copy it (password manager, not a chat).

**10.6 Upload the results.** On the server, set the author name first:
```bash
cd ~/litmus && git config user.name "RONNIE" && git config user.email "102187721+ronniethedevv@users.noreply.github.com"
```
Then commit the new results files and upload them to a new branch:
```bash
git checkout -b live-results && git add results/ && git commit -m "Live testnet results, NetUID 843" && git push origin live-results
```
When it asks:
- `Username for 'https://github.com':` type `ronniethedevv`, Enter.
- `Password for 'https://ronniethedevv@github.com':` paste the **GitHub token** (invisible),
  Enter.

It ends with a line mentioning `live-results`. **Tell me when it's pushed**, and I'll take it
from there (checking the numbers, comparing them with the prediction, writing them up).

---

## Part 11: Decide when to switch the server off
Two options:
- **Cheapest:** once I confirm the results arrived, delete the server (Spaceship → the server →
  **Delete**; not just stop, because a stopped server may still bill). The subnet stays
  registered on testnet, but nothing runs on it any more.
- **Recommended if the budget allows:** keep it running until judging ends (16 January), about
  $1.75 a day, so judges who look up NetUID 843 see a live subnet with incentive flowing. In
  that case, first stop the validator calling the endpoints you deleted in 10.4:
```bash
cd ~/litmus && rm ~/.litmus/real_endpoints.json && bash scripts/deploy/services.sh install && bash scripts/deploy/services.sh restart
```
It asks for ronnie's password. This time there's no `field test:` line; that's expected.

---

## Part 12: Market pilot (after the run, 15 minutes)
**12.1** Sign up at **openrouter.ai** and add **$5** of credits with your card.
**12.2** Create an API key: **Keys** → **Create key**, name `litmus-pilot`, credit limit **$5**.
Keep it in your password manager. I'll send the exact commands when we get there. The key goes
onto the machine the same private way as the Hugging Face token, never into a chat.

---

## Part 13: Clean up after submission
- Spaceship: **delete** the server if you haven't already.
- Hugging Face: check both endpoints are gone; delete the `litmus-vps` token (Settings → Access
  Tokens).
- OpenRouter: delete the `litmus-pilot` key.
- GitHub: delete the `litmus-results` token (it also expires by itself), and delete the
  Codespace (github.com/codespaces → `⋯` next to it → **Delete**).
- Keep the paper with the wallet's 12 words, in case you ever want the testnet subnet back.

---

## If something goes wrong
- **`[sudo] password for ronnie` keeps failing:** you're typing a different password. It's the
  one you made in 2.3, not the server's root password.
- **`ronnie is not in the sudoers file`:** the `usermod` part of 2.3 didn't run. Reconnect as
  root (edit the host back to `root`), run `usermod -aG sudo,adm ronnie`, then reconnect as
  ronnie.
- **The connection dropped in the middle of a command:** reconnect, run
  `cd ~/litmus && source .venv/bin/activate`, and run the same command again. That's safe for
  everything in this guide except 7.6 (`field_test.py setup`): ask me first for that one.
- **`No such file or directory` for `.venv/bin/activate`:** you're not in the `litmus` folder,
  or Part 3 didn't finish. Run `cd ~/litmus` and try again.
- **`fatal: destination path 'litmus' already exists`** (when running 3.2 again): the download
  already worked. Run `cd ~/litmus` and carry on with 3.3.
- **Anything that says `FAIL`, `error` or `Traceback`:** screenshot it and send it to me.

---

## Your checklist
**Sitting 1**
- [ ] Deleted the downloaded `owner.tgz` (Before you start)
- [ ] Server ordered (Standard 4, Ubuntu 24.04, public IPv4); IP and password saved (Part 1)
- [ ] Connected in Termius; user `ronnie` made; `sudo whoami` says `root` (Part 2)
- [ ] Installed; `== done` (Part 3)
- [ ] Miners' data building (Part 4)
- [ ] Wallets copied; `Password check: OK`; NetUID `843` on the server (Part 5)
- [ ] Served; status and preflight screenshots sent (Part 6)
- [ ] Endpoints running; token saved; truth hash sent; ping OK (Part 7)

**Sitting 2**
- [ ] `CACHES DONE`; services installed and started; status, log and first check sent; outside
      check done (Part 8)

**During and after**
- [ ] Checks twice a day; demo footage recorded (Part 9)
- [ ] Results exported and pushed; field test reported; endpoints deleted (Part 10)
- [ ] Server decision made (Part 11)
- [ ] Market pilot (Part 12)
- [ ] Cleanup (Part 13)
