# Field test: real third-party-hosted APIs in the live run (D30)

**What it proves.** During the 72-hour testnet run, two real paid APIs on Hugging Face's
infrastructure join the subnet as ordinary real endpoints (spec §2.2: audited, never scored).
One serves the genuine claimed model; the other quietly serves a cheaper 4-bit version, the
exact swap Litmus exists to catch. Miners don't know which is which. After the run we reveal
the truth and check whether the network's trust scores rank the swap above the genuine one.

**What it isn't.** We deploy both endpoints ourselves, so this is a *controlled field test* on
third-party hosting with a known right answer, not an audit of a commercial provider. That's
the separate market pilot (D29), after the run.

**Cost.** Hugging Face's cheapest CPU instance is listed at $0.033/hour, billed per minute
(huggingface.co/docs/inference-endpoints/pricing, checked 2026-12-01): about $5 for two
endpoints over 80 hours. Delete both right after the run.

## Steps (from your phone)
**1. Hugging Face account.** Sign up at huggingface.co and add a card under Billing (their docs
say Inference Endpoints need an active payment method).

**2. Create two endpoints** at endpoints.huggingface.co → *New endpoint*:
- Model repository: `Qwen/Qwen2.5-0.5B-Instruct-GGUF` (Qwen's official repo, Apache-2.0)
- GGUF file: endpoint 1 uses `qwen2.5-0.5b-instruct-q8_0.gguf` (**genuine**); endpoint 2 uses
  `qwen2.5-0.5b-instruct-q4_0.gguf` (**swap**)
- Hardware: the smallest CPU instance (the model is 0.7 GB)
- Security: **Protected** (needs your token)
- Autoscaling: **turn scale-to-zero off**, so the endpoint never goes cold mid-run
- Give them neutral names (for example `ep-1`, `ep-2`); don't put "genuine" or "swap" in them

Hugging Face picks the llama.cpp server for GGUF files, which speaks the OpenAI-style API.
Wait until both show **Running**, then note each endpoint's URL.

**3. Token on the VPS.** Create an access token on huggingface.co (Settings → Access Tokens)
that can call your endpoints. The endpoint page shows a ready-made test request you can use to
check it. Then, on the VPS (the token never goes into chat or the repo), run this and paste the
token when asked (nothing shows while you paste; that's normal):
```bash
mkdir -p ~/.litmus && read -r -s -p "Paste the Hugging Face token: " T && printf 'HF_TOKEN=%s\n' "$T" > ~/.litmus/secrets.env && chmod 600 ~/.litmus/secrets.env && unset T && echo && echo saved
```

**4. Seal the truth and set up the endpoint list.**
```bash
source .venv/bin/activate && python scripts/deploy/field_test.py setup
```
Paste the genuine URL, then the swap URL. The script names them `hf-a` / `hf-b` by coin flip,
writes `~/.litmus/real_endpoints.json`, keeps the truth in `~/.litmus/field_test_truth.json`
(private), and publishes a hash of it on chain (channel 2). It prints the hash: send it so it's
committed to the repo **before** the run.

**5. Check both answer.**
```bash
python scripts/deploy/field_test.py ping
```
Both lines should say OK.

**6. Restart the services** so the validator picks up the endpoints:
```bash
bash scripts/deploy/services.sh install && bash scripts/deploy/services.sh restart
```
The validator log shows `real endpoints (unscored): hf-a, hf-b`.

**7. After the run.**
```bash
python scripts/deploy/field_test.py report
```
It checks the truth against the sealed hash (and refuses to report if they differ), then
writes `results/<date>_field_test.json`: each endpoint's network trust score and statement, and
how well miners' verdicts separate the swap from the genuine endpoint. **Then delete both
endpoints** on Hugging Face.

## What we expect, written before the run
In the pilot measurements, quantized substitutes (an all-Q4_0 model and a secret Q3_K_M mix,
pooled) were separated from honest ones with AUROC 0.998 by the likelihood test at one sample
per prompt and B = 30 (`results/2026-11-30_reference_miner_eval_loglik_pilot.json`, layout
`per1_B30`). So the expectation is that the network rates `q4_0` well above `q8_0`. The open question is the genuine endpoint:
Hugging Face's llama.cpp build and CPU differ from ours, so small numeric differences could push
honest scores up. Either outcome gets reported as measured.
