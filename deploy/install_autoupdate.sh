#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)"
sudo tee /etc/systemd/system/dars-autoupdate.service >/dev/null <<U
[Unit]
After=network-online.target docker.service
[Service]
Type=oneshot
User=$(id -un)
ExecStart=/bin/bash $DIR/deploy/autoupdate.sh
U
sudo tee /etc/systemd/system/dars-autoupdate.timer >/dev/null <<U
[Timer]
OnBootSec=2min
OnUnitActiveSec=3min
[Install]
WantedBy=timers.target
U
sudo systemctl daemon-reload
sudo systemctl enable --now dars-autoupdate.timer
