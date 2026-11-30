# Localnet (P2-T04): run on the VPS, not in the cloud session

**Why it was skipped in the cloud session (2026-11-30):** the localnet image
`ghcr.io/raofoundation/subtensor-localnet` pulls its layers from
`pkg-containers.githubusercontent.com`, which the cloud session's network policy blocks, and
building from source needs github.com (also blocked). Docker itself works there (Docker Hub
pulls succeed), so docker-compose (P2-T05) was tested in the cloud session instead.

**On the VPS (optional pre-testnet check, about 15 minutes):**
```bash
docker run -d --rm --name local_chain -p 9944:9944 -p 9945:9945 \
  ghcr.io/raofoundation/subtensor-localnet:testnet False   # real 12 s blocks
```
A fresh localnet ships with subnets 0 and 1 and a pre-funded dev account (Alice).
Then follow the testnet runbook with `--network ws://127.0.0.1:9945` in place of
`--network test`. That exercises the write path (register, serve-axon, channel commitment,
set_weights with commit-reveal) without spending test TAO. Status: not yet run.
