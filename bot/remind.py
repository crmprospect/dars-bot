"""O‘zi boradigan eslatmalar: dars testini ishlamay qo‘ygan o‘quvchiga, bosh adminga haftalik ro‘yxat, muddati tugayotgan testni topshirmaganlarga.
Har xabardan oldin bazaga belgi qo‘yiladi: bot o‘rtada o‘chib yonsa, qolganlarga davom etadi, borganiga qayta bormaydi.
Internet uzilib xabar ketmasa, belgi qaytariladi va keyingi tekshiruvda yana uriniladi."""
import asyncio
import datetime as dt
import json
import logging
import time

from aiogram.exceptions import RestartingTelegram, TelegramAPIError, TelegramNetworkError, TelegramRetryAfter, TelegramServerError

from . import grading as g
from .app import App, e
from .report import split

log = logging.getLogger("dars")
DAYS = (3, 7, 14)               # shuncha kun ishlamaganda eslatiladi, keyin to‘xtaydi; ishlab, yana to‘xtasa boshidan
EVENING = (17, 21)              # o‘quvchiga eslatma shu soatlarda boradi
MONDAY, MORNING = 0, 9          # bosh adminga ro‘yxat: dushanba 9:00
LEAD = 3 * 3600                 # muddatdan shuncha oldin; qisqa muddatda uning uchdan biri qolganda
SHORT, LATE = 30 * 60, 15 * 60  # shundan qisqa muddatga eslatma yo‘q; muddatga shuncha qolganda endi yuborilmaydi
NIGHT = (22, 8)                 # eslatma vaqti tunga to‘g‘ri kelsa, kechki 21:00 ga ko‘chadi


async def deliver(app: App, uid, text, **kw) -> bool:
    """False: aloqa uzilgan, keyinroq yana urinish kerak. Botni bloklagan odamga qayta urinilmaydi."""
    for _ in range(3):
        try:
            await app.bot.send_message(uid, text, **kw)
            return True
        except TelegramRetryAfter as ex:
            await asyncio.sleep(ex.retry_after + 1)
        except (TelegramNetworkError, TelegramServerError, RestartingTelegram) as ex:
            log.warning("eslatma ketmadi, keyinroq uriniladi: %s", ex)
            return False
        except TelegramAPIError as ex:
            log.warning("eslatma ketmadi %s: %s", uid, ex)
            return True
    return False


def short(o) -> str:
    return e(o["title"].removesuffix(" testi")) + (f" ({o['level']}-daraja)" if o["level"] else "")


# ---------------- to‘xtab qolgan o‘quvchi
def stopped(app: App, now) -> list:
    """Botga ulangan, navbatida dars testi bor, lekin 3 kundan beri dars testi ishlamaganlar: [(o‘quvchi, qachondan, oxirgi testi, navbatdagilari)]"""
    db, ids = app.db, {t["id"]: t["created"] for t in app.db.lessons()}
    last, out = {}, []
    for r in db.all("SELECT student_id AS s, test_id AS t, MAX(at) AS at FROM attempts GROUP BY student_id, test_id"):
        if r["t"] in ids:
            last[r["s"]] = max(last.get(r["s"], 0), r["at"])
    for s in app.reachable():
        seen = max(last.get(s["id"], 0), s["joined"], s["linked"] or 0)
        if now - seen < DAYS[0] * 86400:
            continue
        todo = [o for o in db.agenda(s, now) if g.section(o) == "d"]
        if not todo or any(o["again"] > now for o in todo):       # hammasini o‘tgan yoki 1 soatlik kutishda
            continue
        seen = max(seen, min(ids[o["test_id"]] for o in todo))      # hammasini o‘tib bo‘lgach yangi dars qo‘shilgan bo‘lishi mumkin
        if now - seen >= DAYS[0] * 86400:
            out.append((s, seen, last.get(s["id"], 0), todo))
    return out


async def nudge(app: App, now: dt.datetime) -> bool:
    """Har kuni kechqurun bir marta ko‘riladi; o‘quvchiga 3, 7 va 14-kuni bittadan eslatma."""
    db, day, ts = app.db, now.date().isoformat(), now.timestamp()
    if not EVENING[0] <= now.hour < EVENING[1] or db.get("nudge_day") == day:
        return False
    for s, seen, last, todo in stopped(app, ts):
        k, days = f"nudge:{s['id']}", int((ts - seen) // 86400)
        old = db.get(k)
        at, n = json.loads(old) if old else (0, 0)
        step = sum(days >= d for d in DAYS)
        if step <= (n if at == int(seen) else 0):
            continue
        db.put(k, json.dumps([int(seen), step]))
        names = "\n".join(f"• <b>{e(g.name(o))}</b>" for o in todo)
        head = f"📘 Oxirgi dars testingizni {days} kun oldin ishlagansiz. Navbatingizda:" if last and last >= seen else f"📘 {days} kundan beri sizni dars testi kutyapti:"
        if not await deliver(app, s["tg_id"], f"{head}\n{names}\n\nMuddati yo‘q, ochish uchun pastdagi tugmani bosing.", reply_markup=app.menu(s["tg_id"])):
            db.put(k, old) if old else db.drop(k)
            return False
        await asyncio.sleep(0.05)
    db.put("nudge_day", day)
    return True


async def weekly(app: App, now: dt.datetime) -> bool:
    """Dushanba 9:00 da bosh adminga to‘xtab qolganlar ro‘yxati; bot o‘chiq bo‘lgan bo‘lsa, shu hafta ichida yonganida. Hech kim to‘xtamagan bo‘lsa, xabar yo‘q."""
    db, week = app.db, "{}-{}".format(*now.isocalendar())
    if db.get("stopped_week") is None:          # birinchi yonishda hafta o‘rtasida ro‘yxat bormasin
        db.put("stopped_week", week)
    if db.get("stopped_week") == week or not MORNING <= now.hour < NIGHT[0]:
        return False
    old = db.get("stopped_week")
    db.put("stopped_week", week)
    ts, rows = now.timestamp(), stopped(app, now.timestamp())
    if not rows:
        return False
    out = [f"📋 <b>Dars testini ishlamay qo‘yganlar: {len(rows)} ta</b>\n3 kun va undan ko‘p ishlamaganlar."]
    for x in db.groups():
        mine = sorted((r for r in rows if r[0]["group_id"] == x["id"]), key=lambda r: r[1])
        if mine:
            out.append(f"\n👥 <b>{e(x['name'])}</b>\n" + "\n".join(
                f"• {e(s['name'])}: {int((ts - seen) // 86400)} kun, navbatida {', '.join(map(short, todo))}" for s, seen, _, todo in mine))
    out.append("\nO‘zlariga 3, 7 va 14-kuni eslatma boradi, keyin bot bezovta qilmaydi.")
    for a in app.cfg.admins:
        for part in split("\n".join(out)):
            if not await deliver(app, a, part):
                db.put("stopped_week", old)     # aloqa tiklangach yana uriniladi
                return False
    return True


# ---------------- muddati tugayotgan test
def warn_at(opened, due, tz):
    """Eslatma vaqti: muddatdan 3 soat oldin, qisqa muddatda uning uchdan biri qolganda. Tunga tushsa, kechki 21:00 yoki ertalab 8:00; kerak bo‘lmasa None."""
    span = due - (opened or 0)
    if span < SHORT:
        return None
    at = (due - min(LEAD, span / 3)) // 60 * 60
    t = dt.datetime.fromtimestamp(at, tz)
    if NIGHT[1] <= t.hour < NIGHT[0]:
        return at
    eve = t.replace(hour=21, minute=0, second=0) - dt.timedelta(days=t.hour < NIGHT[1])
    if eve.timestamp() >= (opened or 0) + SHORT:
        return eve.timestamp()
    morning = (eve + dt.timedelta(days=1)).replace(hour=NIGHT[1]).timestamp()
    return morning if morning <= due - SHORT else None


def left(sec) -> str:
    m = round(sec / 60)
    return f"{round(m / 60)} soat" if m >= 90 else f"{m} daqiqa"


async def deadlines(app: App, now: dt.datetime) -> bool:
    """Ustoz ochgan testni hali topshirmaganlarga; bir vaqtda tugaydigan testlar bitta xabarda."""
    db, ts, go = app.db, now.timestamp(), []
    for o in db.opens():
        if o["closed_at"] or o["warned"] or not o["due"] or o["due"] <= ts:
            continue
        at = warn_at(o["opened"], o["due"], app.cfg.tz)
        if at is None or o["due"] - ts < LATE:
            db.x("UPDATE opens SET warned=? WHERE test_id=? AND group_id=?", ts, o["test_id"], o["group_id"])
        elif ts >= at and NIGHT[1] - 1 <= now.hour <= NIGHT[0]:         # bot kechikib yongan bo‘lsa ham kechki 23 gacha boradi
            go.append(o)
    if not go:
        return False
    for gid in dict.fromkeys(o["group_id"] for o in go):
        for s in db.students(gid):
            lines, keys = [], []
            for o in [o for o in go if o["group_id"] == gid]:
                k, t = f"warn:{o['test_id']}:{s['id']}", db.test(o["test_id"])
                if s["tg_id"] and t and db.missing(t, s) and db.get(k) != str(int(o["due"])):
                    keys.append((k, str(int(o["due"]))))
                    lines.append(f"• <b>{e(g.name(t))}</b>: <b>{app.fmt(o['due'])}</b> gacha, {left(o['due'] - ts)} qoldi" + (". Bir marta topshiriladi" if t["exam"] else ""))
            if not keys:
                continue
            for k, v in keys:
                db.put(k, v)
            if not await deliver(app, s["tg_id"], "⏰ Muddat tugayapti, siz hali topshirmagansiz:\n" + "\n".join(lines) + "\n\nOchish uchun pastdagi tugmani bosing.", reply_markup=app.menu(s["tg_id"])):
                for k, _ in keys:
                    db.drop(k)
                return False
            await asyncio.sleep(0.05)
    for o in go:        # shu orada muddat o‘zgargan bo‘lsa, yangisiga alohida eslatma boradi
        db.x("UPDATE opens SET warned=? WHERE test_id=? AND group_id=? AND due=?", ts, o["test_id"], o["group_id"], o["due"])
        for s in db.students(o["group_id"]):
            db.drop(f"warn:{o['test_id']}:{s['id']}")
    return True


async def tick(app: App, now=None):
    now = now or dt.datetime.fromtimestamp(time.time(), app.cfg.tz)
    from . import joins
    for f in (lambda app, _: joins.flush(app), deadlines, nudge, weekly):
        try:
            await f(app, now)
        except Exception:       # bittasidagi xato qolganini to‘xtatmasin
            log.exception("eslatmada xato")
