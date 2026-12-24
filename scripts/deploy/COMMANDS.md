# btcli v11 cheat-sheet (testnet)

Checked against `btcli 11.3.7` (from `bittensor==11.3.7`) on 2026-11-30.
- **verified via --help**: the command and flags exist in `btcli <cmd> --help`.
- **verified live**: also run read-only against testnet from the cloud session.
- **docs only**: from https://bittensor.com/llms-full.txt; not checked in the CLI.

Every command takes `-n test` (or `--network test`; env `BT_NETWORK=test`) and `-w <wallet> -H <hotkey>` (env `BT_WALLET`, `BT_WALLET_HOTKEY`). Add `--dry-run` to preview any transaction without sending it.

> v11 changes from older guides:
> - `btcli subnets burn-cost` is the cost to register a **hotkey**. The cost to create a **subnet** is `btcli subnets create-cost`.
> - There is no testnet faucet in btcli. The `faucet` extrinsic exists only on a localnet built with `pow-faucet`. Get test TAO from the Bittensor Discord.
> - Activating a subnet is `btcli hparams start` (`tx start-call`), not `subnets start`.

## Wallets
| Purpose | Command | Status |
|---|---|---|
| Create coldkey + hotkey | `btcli wallet create -w litmus-owner -H default` | verified via --help |
| Extra hotkey on the same coldkey | `btcli wallet new-hotkey -w litmus-owner -H miner1` | verified via --help |
| Show addresses and registrations | `btcli wallet show -w litmus-owner -n test` | verified via --help |
| Balance | `btcli wallet balance -w litmus-owner -n test` | verified via --help |
| All wallets | `btcli wallet balance --all -n test` | verified via --help |
| Transfer TAO | `btcli wallet transfer -w litmus-owner -n test` | verified via --help |
| Miners' coldkey (separate from the owner's) | `btcli wallet create -w litmus-miners -H miner1` | ran 2026-12-24 with a throwaway test key |
| Fund the miners' coldkey | `btcli wallet transfer --dest <miners coldkey> --amount-tao 0.1 -w litmus-owner -n test` | `--dry-run` accepted on testnet 2026-12-24 |

Note (2026-12-24): `btcli wallet create --wallet-password-file` still prompts for the new key's
encryption password; the file only unlocks existing keys.

## Costs
| Purpose | Command | Status |
|---|---|---|
| Subnet creation cost | `btcli subnets create-cost -n test` | verified live (τ1.0 on 2026-11-30) |
| Hotkey registration cost on a subnet | `btcli subnets burn-cost <NETUID> -n test` | verified live (netuid 1: τ0.0005 on 2026-11-30) |

## Subnet (owner)
| Purpose | Command | Status |
|---|---|---|
| Create subnet | `btcli subnets create -w litmus-owner -H default -n test` | verified via --help |
| Show subnet | `btcli subnets show <NETUID> -n test` | verified via --help |
| When can I start? | `btcli hparams check-start --netuid <NETUID> -n test` | verified via --help |
| Activate (start call; cannot be undone) | `btcli hparams start --netuid <NETUID> -w litmus-owner -n test` | verified via --help |
| Read hyperparameters | `btcli hparams get --netuid <NETUID> -n test` | verified via --help |
| Explain one hyperparameter | `btcli hparams get --netuid <NETUID> --name tempo -n test` | verified via --help |
| Set hyperparameter | `btcli hparams set --netuid <NETUID> --name <NAME> --value <VALUE> -w litmus-owner -n test` | verified via --help |
| Emission split (burn / recycle / owner / validator / miner) | `btcli subnets emission --help` | verified via --help (subcommands not yet checked) |

Owner-settable names include `tempo` (360–50,400; at most once per 360 blocks), `commit_reveal_weights_enabled`, `commit_reveal_period`, `immunity_period`, `min_burn`, `max_burn`, `registration_allowed`, `network_pow_registration_allowed` and `serving_rate_limit` (list from llms-full.txt; `hparams set` with an unknown name prints the full list).

## Neurons (validator and miners)
| Purpose | Command | Status |
|---|---|---|
| Register a hotkey (burned) | `btcli subnets register --netuid <NETUID> -w litmus-owner -H miner1 -n test` | verified via --help |
| Same, as a raw intent | `btcli tx burned-register --help` | verified via --help |
| Publish miner endpoint | `btcli tx serve-axon --netuid <NETUID> --ip <PUBLIC_IP> --port <PORT> -w litmus-owner -H miner1 -n test` | verified via --help |
| Metagraph | `btcli subnets metagraph <NETUID> -n test` | verified via --help |
| Set weights (manual test) | `btcli tx set-weights --netuid <NETUID> --weights '{"1":0.5,"2":0.5}' -w litmus-owner -H validator -n test` | verified via --help |

Setting weights needs a validator permit and the minimum stake. With commit-reveal on (the default), `set-weights` sends a timelock commit, and the chain reveals it automatically.

## Help for anything else
```bash
btcli <group> --help
btcli explain <ErrorName>
btcli tools          # machine-readable catalog of every operation
```
