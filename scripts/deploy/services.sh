#!/usr/bin/env bash
# Run Litmus on the VPS as systemd services (P3-T03/T04). Testnet only.
#   bash scripts/deploy/services.sh caches            # build miner reference caches (background, hours)
#   bash scripts/deploy/services.sh install           # write the units, open the firewall
#   bash scripts/deploy/services.sh start|stop|restart|status
#   bash scripts/deploy/services.sh logs [validator|miner1..miner5]
#   bash scripts/deploy/services.sh leaderboard       # private page: ~/.litmus/leaderboard.html
#   bash scripts/deploy/services.sh check             # is the run healthy? (phone-friendly)
# Line-up (matches the compose demo and the P3-T05 prediction):
#   miner1-3 honest (shipped likelihood test), miner4 naive_repeat, miner5 lazy
set -euo pipefail
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
L="$HOME/.litmus"
W="${LITMUS_WALLET:-litmus-owner}"
UNITS=(litmus-validator litmus-miner@1 litmus-miner@2 litmus-miner@3 litmus-miner@4 litmus-miner@5)
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"
SYSTEMCTL="${SYSTEMCTL:-systemctl}"  # overridable for tests

need() { [ -f "$1" ] || { echo "missing $1: $2" >&2; exit 1; }; }

strategy() { case "$1" in 1|2|3) echo honest ;; 4) echo naive_repeat ;; 5) echo lazy ;; esac; }

caches() {
  mkdir -p "$L"
  nohup bash -c "
    cd '$REPO' && source .venv/bin/activate
    for i in 1 2 3 4; do
      out='$L/cache_miner'\$i'.json'
      [ -f \"\$out\" ] && { echo \"miner\$i: cache exists\"; continue; }
      echo \"miner\$i: building (\$(date -u +%H:%M) UTC)\"
      python scripts/build_ref_cache.py --prompts 120 --per-prompt 32 --out \"\$out.tmp\" && mv \"\$out.tmp\" \"\$out\"
    done
    echo CACHES DONE \$(date -u +%H:%M) UTC
  " > "$L/caches.log" 2>&1 &
  echo "Building 4 reference caches in the background (each prompt pool has a secret random seed)."
  echo "Progress: tail -n 5 $L/caches.log   (ends with 'CACHES DONE')"
}

install_units() {
  need "$L/netuid" "run: python scripts/deploy/chain_setup.py create"
  need "$L/public_ip" "run: echo <VPS public IP> > ~/.litmus/public_ip"
  need "$L/coldkey.pw" "run: bash scripts/deploy/wallets.sh"
  NETUID=$(cat "$L/netuid"); IP=$(cat "$L/public_ip")
  for i in 1 2 3 4; do need "$L/cache_miner$i.json" "run: bash scripts/deploy/services.sh caches (and wait)"; done
  printf 'NETUID=%s\nPUBLIC_IP=%s\n' "$NETUID" "$IP" > "$L/common.env"
  if [ -f "$L/real_endpoints.json" ]; then  # D30 field test (scripts/deploy/field_test.py)
    printf 'LITMUS_REAL_ENDPOINTS_PATH=%s\n' "$L/real_endpoints.json" >> "$L/common.env"
    [ -f "$L/secrets.env" ] || { echo "missing $L/secrets.env with HF_TOKEN=..." >&2; exit 1; }
    chmod 600 "$L/secrets.env"
    echo "field test: real endpoints enabled ($(grep -c '"id"' "$L/real_endpoints.json") endpoints)"
  fi
  for i in 1 2 3 4 5; do
    engine=llama; [ "$i" = 5 ] && engine=fake  # lazy never scores anything
    printf 'PORT=%s\nSTRATEGY=%s\nENGINE=%s\nCACHE=%s\n' \
      "$((8090 + i))" "$(strategy "$i")" "$engine" "$L/cache_miner$i.json" > "$L/miner$i.env"
  done
  $SUDO tee /etc/systemd/system/litmus-validator.service >/dev/null <<UNIT
[Unit]
Description=Litmus validator (gateway + decoys + epoch loop), testnet
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$REPO
EnvironmentFile=$L/common.env
EnvironmentFile=-$L/secrets.env
Environment=BT_WALLET_PASSWORD_FILE=$L/coldkey.pw
Environment=PYTHONUNBUFFERED=1
ExecStart=$REPO/.venv/bin/python -m litmus.apps.validator --signer $W/validator --chain test --netuid \${NETUID} --port 8100 --public-url http://\${PUBLIC_IP}:8100 --engine llama --epochs 0 --set-weights --db $L/validator.sqlite
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
UNIT
  $SUDO tee /etc/systemd/system/litmus-miner@.service >/dev/null <<UNIT
[Unit]
Description=Litmus miner %i, testnet
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$REPO
EnvironmentFile=$L/common.env
EnvironmentFile=$L/miner%i.env
Environment=PYTHONUNBUFFERED=1
ExecStart=$REPO/.venv/bin/python -m litmus.apps.miner --signer $W/miner%i --chain test --netuid \${NETUID} --port \${PORT} --strategy \${STRATEGY} --engine \${ENGINE} --cache \${CACHE}
Restart=always
RestartSec=30

[Install]
WantedBy=multi-user.target
UNIT
  $SUDO tee /etc/systemd/system/litmus-snapshot.service >/dev/null <<UNIT
[Unit]
Description=Litmus metagraph snapshot (incentive history for the results export)

[Service]
Type=oneshot
User=$USER
WorkingDirectory=$REPO
ExecStart=$REPO/.venv/bin/python scripts/deploy/snapshot.py
UNIT
  $SUDO tee /etc/systemd/system/litmus-snapshot.timer >/dev/null <<UNIT
[Unit]
Description=Snapshot the Litmus metagraph every 30 minutes

[Timer]
OnBootSec=5min
OnUnitActiveSec=30min

[Install]
WantedBy=timers.target
UNIT
  $SUDO $SYSTEMCTL daemon-reload
  if command -v ufw >/dev/null 2>&1; then
    $SUDO ufw allow OpenSSH >/dev/null
    $SUDO ufw allow 8100/tcp >/dev/null
    $SUDO ufw allow 8091:8095/tcp >/dev/null
    $SUDO ufw --force enable >/dev/null
    echo "firewall: SSH, 8100 (validator gateway), 8091-8095 (miners) open"
  fi
  echo "Installed. Start with: bash scripts/deploy/services.sh start"
}

case "${1:-}" in
  caches) caches ;;
  install) install_units ;;
  start)
    $SUDO systemctl enable --now "${UNITS[@]}" litmus-snapshot.timer
    echo "started; check with: bash scripts/deploy/services.sh status" ;;
  stop) $SUDO systemctl stop litmus-snapshot.timer "${UNITS[@]}" ;;
  restart) $SUDO systemctl restart "${UNITS[@]}" ;;
  status)
    for u in "${UNITS[@]}" litmus-snapshot.timer; do
      printf '%-24s %s\n' "$u" "$(systemctl is-active "$u" 2>/dev/null || true)"
    done ;;
  logs)
    u="litmus-validator"; case "${2:-validator}" in miner[1-5]) u="litmus-miner@${2#miner}" ;; esac
    journalctl -u "$u" -n 40 --no-pager ;;
  check) "$REPO/.venv/bin/python" "$REPO/scripts/deploy/check.py" ;;
  leaderboard)
    "$REPO/.venv/bin/python" -m litmus.report.leaderboard --db "$L/validator.sqlite" \
      --names "$L/addresses.json" --out "$L/leaderboard.html" \
      --title "Litmus leaderboard (testnet NetUID $(cat "$L/netuid" 2>/dev/null || echo '?'))" ;;
  *) sed -n 2,11p "$0"; exit 2 ;;
esac
