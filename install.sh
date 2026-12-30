#!/usr/bin/env bash
# Dars botini serverga o‘rnatish (tarix-test-bot turgan serverda ham yonma-yon ishlaydi).
# curl -fsSL https://raw.githubusercontent.com/crmprospect/dars-bot/main/install.sh | bash
set -euo pipefail
REPO="${REPO:-https://github.com/crmprospect/dars-bot.git}"
DIR="${DIR:-$HOME/dars-bot}"
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"
say() { printf '\n==> %s\n' "$*"; }

say "1/4. Docker va git"
if ! command -v git >/dev/null; then
  if command -v apt-get >/dev/null; then $SUDO apt-get update -qq; $SUDO apt-get install -y -qq git; else $SUDO dnf install -y -q git; fi
fi
if ! command -v docker >/dev/null; then
  if command -v apt-get >/dev/null; then curl -fsSL https://get.docker.com | $SUDO sh
  else
    $SUDO dnf install -y -q dnf-plugins-core
    $SUDO dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
    $SUDO dnf install -y -q docker-ce docker-ce-cli containerd.io docker-compose-plugin docker-buildx-plugin
  fi
fi
$SUDO systemctl enable --now docker >/dev/null 2>&1 || true

say "2/4. Bot kodi"
if [ -d "$DIR/.git" ]; then git -C "$DIR" pull -q --ff-only; else git clone -q "$REPO" "$DIR"; fi
cd "$DIR"; mkdir -p data; $SUDO chown -R 1000:1000 data

say "3/4. Sozlamalar"
if [ ! -f .env ]; then
  echo "Token faqat shu serverdagi .env fayliga yoziladi. Yozganingiz ekranda ko‘rinmaydi."
  read -r -s -p "BotFather bergan token: " BT < /dev/tty; echo
  read -r -p "Telegram ID raqamingiz (bilmasangiz @userinfobot): " AI < /dev/tty
  ( umask 077; { printf 'BOT_TOKEN=%s\nADMIN_IDS=%s\n' "$BT" "$AI"; grep -E '^(WEB_URL|TIMEZONE)=' .env.example; } > .env )
else
  echo ".env bor, o‘zgartirilmadi."
fi

say "4/4. Ishga tushirish"
$SUDO docker compose up -d --build
bash deploy/install_autoupdate.sh
sleep 8
$SUDO docker compose logs --tail 5 bot
say "Tayyor. Telegramda botga /start yozing."
