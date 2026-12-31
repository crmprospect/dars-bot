#!/usr/bin/env bash
# Boshqaruv sahifasini yoqadi: bot serverini https orqali ochadi (domen kerak emas, sertifikat bepul va o‘zi yangilanadi).
# Serverda bir marta: bash ~/dars-bot/deploy/panel.sh        O‘chirish: bash ~/dars-bot/deploy/panel.sh off
set -uo pipefail
cd "$(dirname "$0")/.."
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"
say() { printf '\n==> %s\n' "$*"; }
die() { printf '\n❌ %s\n' "$*"; exit 1; }
set_url() { touch .env; sed -i '/^PANEL_URL=/d' .env; [ -z "$1" ] || printf '\nPANEL_URL=%s\n' "$1" >> .env; $SUDO docker compose up -d; }
# avval yoqilgan bo‘lsa, ishlamaydigan «Boshqaruv» tugmasi qolib ketmasin
fail() { ! grep -q '^PANEL_URL=' .env || set_url "" >/dev/null 2>&1; die "$1"; }

if [ "${1:-}" = off ]; then
  $SUDO docker rm -f dars-panel >/dev/null 2>&1; set_url "" >/dev/null 2>&1
  say "Boshqaruv sahifasi o‘chirildi. Bot avvalgidek ishlayveradi."; exit 0
fi

say "Nima qilinadi: dars-panel nomli bitta alohida dastur qo‘shiladi (443-port), .env ga PANEL_URL qatori yoziladi, dars-bot qayta yonadi. Boshqa botlarga tegilmaydi."
say "1/3. Tekshiruv"
NET=$($SUDO docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{"\n"}}{{end}}' dars-bot 2>/dev/null | head -1)
[ -n "$NET" ] || die "dars-bot ishlamayapti. Avval botni yoqing: docker compose up -d"
IP=$(curl -4 -fsS -m 15 https://api.ipify.org || curl -4 -fsS -m 15 https://ifconfig.me)
[[ "$IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "Serverning tashqi manzili aniqlanmadi. Birozdan keyin qayta urining."
$SUDO docker rm -f dars-panel >/dev/null 2>&1
BUSY=$($SUDO ss -ltnpH 'sport = :443' 2>/dev/null)
[ -z "$BUSY" ] || fail "443-portni boshqa dastur band qilgan, unga tegilmadi. Shu qatorni yuboring: $BUSY"
echo "Server manzili: $IP, 443-port bo‘sh."

say "2/3. Himoyalangan manzilni ochish"
$SUDO docker run -d --name dars-panel --restart unless-stopped --network "$NET" -p 443:443 \
  --log-opt max-size=5m --log-opt max-file=2 -e "PANEL_IP=$IP" \
  -v dars-panel-data:/data -v "$PWD/deploy/Caddyfile:/etc/caddy/Caddyfile:ro,Z" caddy:2 >/dev/null || { $SUDO docker rm -f dars-panel >/dev/null 2>&1; fail "Yoqilmadi (443-port band bo‘lishi mumkin), boshqa dasturlarga tegilmadi. Yuqoridagi xatoni yuboring."; }
for _ in $(seq 1 30); do
  sleep 3
  # sertifikat faqat internetdan 443-portga kira olgandagina beriladi: shu tekshiruv ochiqligini ham isbotlaydi
  [ "$(curl -sS -m 5 --connect-to "$IP:443:127.0.0.1:443" "https://$IP/ping" 2>/dev/null)" = ok ] && OK=1 && break
done
if [ -z "${OK:-}" ]; then
  $SUDO docker logs --tail 40 dars-panel 2>&1 | grep -iE 'error|timeout|refused' | tail -3 | cut -c1-400
  $SUDO docker rm -f dars-panel >/dev/null 2>&1
  fail "Serverga tashqaridan kirib bo‘lmadi. Server provayderining sahifasida kiruvchi 443-port (TCP) ni oching, keyin shu buyruqni qayta bering. Bot avvalgidek ishlayapti."
fi

say "3/3. Botga ulash"
set_url "https://$IP" || die "Bot qayta yonmadi, yuqoridagi xatoni yuboring."
say "Tayyor. Botni oching: xabar yozish joyining yonida «Boshqaruv» tugmasi chiqadi."
