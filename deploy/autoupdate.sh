#!/usr/bin/env bash
# main tarmog‘ida yangi kod bo‘lsa, botni yangilaydi va ustozga xabar beradi (har 3 daqiqada).
set -uo pipefail
cd "$(dirname "$0")/.."
LOG="$HOME/dars-autoupdate.log"
git fetch -q origin main 2>>"$LOG" || exit 0
OLD=$(git rev-parse HEAD); NEW=$(git rev-parse origin/main)
[ "$OLD" = "$NEW" ] && exit 0
notify() {
  local tok; tok=$(grep -E '^BOT_TOKEN=' .env | cut -d= -f2-)
  for id in $(grep -E '^ADMIN_IDS=' .env | cut -d= -f2- | tr ',' ' '); do
    curl -s -m 15 -o /dev/null "https://api.telegram.org/bot${tok}/sendMessage" \
      --data-urlencode "chat_id=${id}" --data-urlencode "text=$1" || true
  done
}
git merge -q --ff-only origin/main >>"$LOG" 2>&1 || { notify "❌ Bot yangilanmadi (git)."; exit 1; }
# titul sahifasi GitHub Pages da, shuning uchun docs/ uchun botni qayta yoqish shart emas
git diff --name-only "$OLD" "$NEW" | grep -qvE '(\.md$|^tests/|^deploy/|^docs/)' || exit 0
if sudo docker compose up -d --build >>"$LOG" 2>&1; then notify "✅ Bot yangilandi."
else notify "❌ Bot yangilanmadi, eski versiya ishlayapti."; fi
