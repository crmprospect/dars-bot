#!/usr/bin/env bash
# Botni kuzatadi (autoupdate.sh har 3 daqiqada chaqiradi): to‘xtagan yoki qotib qolgan bo‘lsa, qayta yoqadi va bosh adminga Telegramdan yozadi.
# Faqat dars-bot ga tegadi, serverdagi boshqa dasturlarga emas. Ish paytida jim tursin desangiz: touch ~/dars-bot/.pauza (keyin o‘chiring).
# Butun server o‘chib qolsa, bu ham to‘xtaydi: server yonganidan keyingina aytadi.
set -uo pipefail
cd "$(dirname "$0")/.."
BOT=dars-bot; D="${WATCH_DIR:-$HOME/.dars-watch}"; mkdir -p "$D"
NOW=$(date +%s)
get() { cat "$D/$1" 2>/dev/null || echo "${2:-0}"; }
put() { printf '%s\n' "$2" > "$D/$1.tmp" && mv "$D/$1.tmp" "$D/$1"; }
val() { grep -E "^$1=" .env | tail -1 | cut -d= -f2- | tr -d "\"' \r"; }
dock() { timeout "${T:-30}" sudo docker "$@"; }
# token buyruq qatorida ko‘rinmasin: manzil kirish orqali beriladi. Javob kodi chiqadi, aloqa bo‘lmasa 000
tg() { printf 'url = "https://api.telegram.org/bot%s/%s"\n' "$(val BOT_TOKEN)" "$1" | curl -s -m 15 -o /dev/null -w '%{http_code}' -K - "${@:2}" 2>/dev/null; }
sent() { case "$1" in 000|""|429|5??) return 1;; esac; }
# ketmagan xabar saqlanadi, aloqa tiklangach boradi
tell() { printf '%s\n\n' "$1" >> "$D/outbox"; flush; }
flush() {
  [ -s "$D/outbox" ] || return 0
  local id ok=1 text; text=$(tail -c 3500 "$D/outbox")
  for id in $(val ADMIN_IDS | tr ',' ' '); do sent "$(tg sendMessage --data-urlencode "chat_id=$id" --data-urlencode "text=$text")" && ok=0; done
  [ $ok = 0 ] && rm -f "$D/outbox"
}
clock() { local z; z=$(val TIMEZONE); TZ=${z:-Asia/Tashkent} date -d "@$1" +%H:%M; }
long() { local m=$(( ($1 + 30) / 60 )); [ $m -lt 1 ] && m=1; if [ $m -lt 90 ]; then echo "$m daqiqa"; else echo "$(( (m + 30) / 60 )) soat"; fi; }

# WHY: bo‘sh — ishlayapti; SEEN: bot oxirgi marta tirik bo‘lgan vaqt; UP: yonganiga necha soniya
look() {
  local st rest started hb alive poll
  WHY=""; UP=0; SEEN=$(get seen "$NOW"); NOW=$(date +%s)
  if ! st=$(dock inspect -f '{{.State.Status}} {{.RestartCount}} {{.State.StartedAt}}' $BOT 2>/dev/null); then
    dock ps >/dev/null 2>&1 && WHY=missing || WHY=docker; return
  fi
  read -r st rest started <<< "$st"
  started=$(date -d "$started" +%s 2>/dev/null || echo "$NOW")
  [ "$st" = running ] && UP=$(( NOW - started ))
  local old; old=$(get restarts "$rest"); put restarts "$rest"
  case "$st" in running) ;; restarting) WHY=loop; return;; paused) WHY=paused; return;; *) WHY=stopped; return;; esac
  [ $(( rest - old )) -ge 2 ] && { WHY=loop; return; }
  hb=$(T=20 dock exec $BOT cat /app/data/alive 2>/dev/null) || hb=""
  read -r alive poll <<< "$hb"
  [[ "${alive:-}" =~ ^[0-9]+$ && "${poll:-}" =~ ^[0-9]+$ ]] || return 0      # belgi qo‘ymaydigan eski kod: xato xabar bermaslik uchun jim
  GOOD=""; [ "$alive" -ge "$started" ] && [ $(( NOW - alive )) -lt 90 ] && [ $(( NOW - poll )) -lt 120 ] && GOOD=1
  [ -n "$GOOD" ] && { SEEN=$NOW; put seen "$NOW"; }
  [ $UP -lt 300 ] && return 0          # endi yondi, hali baholanmaydi
  if [ $(( NOW - alive )) -gt 300 ]; then WHY=hang
  elif [ $(( NOW - poll )) -gt 600 ]; then sent "$(tg getMe)" && WHY=deaf; fi      # Telegramga serverning o‘zidan ham yo‘l bo‘lmasa, aybi botda emas
}
cure() {
  case "$WHY" in
    hang|deaf) T=90 dock restart -t 20 $BOT >/dev/null 2>&1;;
    stopped) T=60 dock start $BOT >/dev/null 2>&1;;
    missing) T=600 dock compose up -d >/dev/null 2>&1;;
    *) return 1;;
  esac
  local was=$WHY; GOOD=""
  for _ in $(seq 1 10); do sleep 10; look; [ -n "$GOOD" ] && [ -z "$WHY" ] && { WHY=$was; return 0; }; done
  WHY=$was; return 1
}
why_text() {
  case "$1" in
    hang|deaf) echo "qotib qolgan";; stopped|missing) echo "to‘xtab qolgan";; paused) echo "to‘xtatib qo‘yilgan";;
    loop) echo "xato berib, qayta-qayta o‘chyapti";; docker) echo "ishga tushiradigan dastur (Docker) javob bermayapti";;
  esac
}
# oxirgi xatoning bitta qatori; token chiqib ketmasin
last_error() { dock logs --tail 200 $BOT 2>&1 | grep -E '^[A-Za-z0-9_.]+(Error|Exception|Exit|Conflict)[A-Za-z]*:|ERROR' | tail -1 | sed -E 's/[0-9]{6,}:[A-Za-z0-9_-]{20,}/***/g' | cut -c1-250; }

main() {
  local tick down; tick=$(get tick); put tick "$NOW"
  [ -e .pauza ] && return 0
  flush
  GOOD=""; look; down=$(get down)
  if [ -z "$WHY" ]; then
    if [ "$down" != 0 ]; then
      [ $UP -ge 300 ] && [ -n "$GOOD" ] || return 0          # yonib, yana o‘chib turgan bo‘lishi mumkin
      rm -f "$D/down" "$D/told" "$D/tried"; put fixed "$NOW"
      tell "✅ Bot yana ishlayapti. Taxminan $(long $(( NOW - down ))) ishlamadi."
    elif [ "$tick" != 0 ] && [ $(( NOW - tick )) -gt 1200 ]; then
      tell "ℹ️ Server taxminan $(clock "$tick") dan $(clock "$NOW") gacha o‘chiq bo‘lgan, bot ham ishlamagan.${GOOD:+ Hozir ishlayapti.}"
    fi
    return 0
  fi
  local why=$WHY from=$SEEN
  if [ "$down" = 0 ] && [ $(( NOW - $(get fixed) )) -gt 3600 ]; then       # birinchi marta: tuzatib ko‘ramiz
    put tried "$NOW"
    if cure; then
      put fixed "$(date +%s)"
      tell "⚠️ Bot $(why_text "$why") edi, server uni qayta yoqdi. Hozir ishlayapti. Taxminan $(long $(( $(date +%s) - from ))) javob bermadi, shu payt yuborilgan javoblar yo‘qolmaydi."
      return 0
    fi
  elif [ $(( NOW - $(get tried) )) -gt 1800 ]; then
    put tried "$NOW"; cure
  fi
  [ "$down" = 0 ] && { down=$from; put down "$down"; }
  if [ $(( NOW - $(get told) )) -gt 21600 ]; then         # boshida bir marta, keyin 6 soatda bir
    put told "$NOW"
    local err note="Server uni o‘zi tuzata olmaydi."; err=$(last_error)
    case "$why" in hang|deaf|stopped|missing) note="Qayta yoqish yordam bermadi, har 30 daqiqada yana urinib ko‘raman.";; esac
    tell "❌ Bot ishlamayapti: $(why_text "$why"). $note Shu xabarni Claude’ga yuboring.${err:+$'\n'Xato: $err}"
  fi
}
main
