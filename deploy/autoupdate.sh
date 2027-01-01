#!/usr/bin/env bash
# main tarmog‘ida yangi kod bo‘lsa, botni yangilaydi va ustozga xabar beradi (har 3 daqiqada).
set -uo pipefail
cd "$(dirname "$0")/.."
LOG="$HOME/dars-autoupdate.log"
notify() {
  local tok; tok=$(grep -E '^BOT_TOKEN=' .env | cut -d= -f2-)
  for id in $(grep -E '^ADMIN_IDS=' .env | cut -d= -f2- | tr ',' ' '); do
    curl -s -m 15 -o /dev/null "https://api.telegram.org/bot${tok}/sendMessage" \
      --data-urlencode "chat_id=${id}" --data-urlencode "text=$1" || true
  done
}
# boshqaruv sahifasini bir marta yoqadi (ustoz serverga kirmaydi); deploy/panel.version o‘zgarsa, yana bir marta urinadi
panel() {
  local want have out
  want=$(cat deploy/panel.version 2>/dev/null) || return 0
  have=$(cat "$HOME/.dars-panel" 2>/dev/null || true)
  [ -n "$want" ] && [ "$want" != "$have" ] || return 0
  echo "$want" > "$HOME/.dars-panel" || return 0       # natijasidan qat’i nazar qayta-qayta urinilmaydi
  if out=$(bash deploy/panel.sh 2>&1); then
    notify "✅ Boshqaruv sahifasi yoqildi. Xabar yozish joyining yonidagi «Boshqaruv» tugmasini bosing (ko‘rinmasa, botdan chiqib qayta kiring)."
  else
    notify "Boshqaruv sahifasi yoqilmadi, bot avvalgidek ishlayapti. Shu xabarni Claude’ga yuboring:"$'\n'"$(printf '%s' "$out" | grep -F '❌' | tail -1 | cut -c1-600)"$'\n'"$(printf '%s' "$out" | grep -iE '"level":"error"|timeout|refused' | tail -1 | cut -c1-500)"
  fi
  printf '%s\n' "$out" >> "$LOG"
}
timeout 900 bash deploy/watch.sh 2>>"$LOG" || true      # bot tirikmi? (GitHub ochilmasa ham tekshiriladi)
timeout 60 git fetch -q origin main 2>>"$LOG" || exit 0
OLD=$(git rev-parse HEAD); NEW=$(git rev-parse origin/main)
[ "$OLD" = "$NEW" ] && { panel; exit 0; }
git merge -q --ff-only origin/main >>"$LOG" 2>&1 || { notify "❌ Bot yangilanmadi (git)."; exit 1; }
# titul sahifasi Render da, shuning uchun docs/ uchun botni qayta yoqish shart emas
git diff --name-only "$OLD" "$NEW" | grep -qvE '(\.md$|^tests/|^deploy/|^docs/)' || exit 0
if sudo docker compose up -d --build >>"$LOG" 2>&1; then notify "✅ Bot yangilandi."
else notify "❌ Bot yangilanmadi, eski versiya ishlayapti."; fi
# uzoq yangilanish «server o‘chiq edi» deb hisoblanmasin
[ ! -d "$HOME/.dars-watch" ] || date +%s > "$HOME/.dars-watch/tick"
