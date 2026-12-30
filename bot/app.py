"""Umumiy obyekt va yordamchi amallar: menyu, muddat, testni yakunlash, xabar tarqatish."""
import asyncio
import datetime as dt
import html
import logging
import re
import time
from urllib.parse import urlencode

from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from aiogram.types import (BufferedInputFile, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
                           ReplyKeyboardMarkup, WebAppInfo)

from . import grading as g
from . import report

log = logging.getLogger("dars")
e = html.escape
WEB_VERSION = "3"          # sahifa o‘zgarganda oshiring, Telegram keshi yangilanadi
B_TESTS, B_GROUPS, B_NEW, B_REFRESH = "⏰ Muddat va natijalar", "👥 Guruhlar", "➕ Yangi test", "🔄 Yangilash"


def ikb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=c) for t, c in row]
                                                 for row in rows if row])


class App:
    def __init__(self, cfg, db, bot):
        self.cfg, self.db, self.bot = cfg, db, bot
        self.username = ""
        self.tasks = set()
        self.relevel = {}       # daraja o‘zgargan o‘quvchi: (eski daraja, vaqt)

    def spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self._done)

    def _done(self, t):
        self.tasks.discard(t)
        if not t.cancelled() and t.exception():
            log.error("fon ishida xato", exc_info=t.exception())

    def link(self, grp):
        return f"https://t.me/{self.username}?start={grp['code']}"

    # ---- vaqt
    def fmt(self, ts):
        return dt.datetime.fromtimestamp(ts, self.cfg.tz).strftime("%d.%m.%Y %H:%M")

    def day_end(self, days=0):
        d = dt.datetime.now(self.cfg.tz).date() + dt.timedelta(days=days)
        return dt.datetime.combine(d, dt.time(23, 59, 59), self.cfg.tz).timestamp()

    def parse_due(self, s):
        """31.12 | 31.12 20:00 | 31.12.2026 20:00 (soat yozilmasa 23:59)"""
        m = re.fullmatch(r"\s*(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?(?:\s+(\d{1,2})[:.](\d{2}))?\s*", s or "")
        if not m:
            return None
        d, mo, y, h, mi = m.groups()
        now = dt.datetime.now(self.cfg.tz)
        try:
            t = dt.datetime(int(y or now.year), int(mo), int(d), int(h or 23), int(mi or 59), 59, tzinfo=self.cfg.tz)
            if not y and t < now:
                t = t.replace(year=now.year + 1)
        except ValueError:
            return None
        return t.timestamp()

    # ---- menyu
    def test_url(self, test, student):
        return self.cfg.web_url + "index.html?" + urlencode({
            "t": test["id"], "u": student["id"] if student else 0, "n": g.name(test), "s": g.pack_types(test["types"]),
            "w": student["name"] if student else "Ustoz (sinov)", "v": WEB_VERSION})

    def menu(self, tg_id):
        rows = []
        st = self.db.by_tg(tg_id)
        admin = tg_id in self.cfg.admins
        if admin:       # ustoz istalgan titulni ochib ko‘ra oladi
            tests = [t for x in self.lessons()[:5] for t in x]
        else:
            tests = [self.db.test(o["test_id"]) for o in self.db.pending(st, time.time())[:20]] if st else []
        prev = None
        for t in tests:     # bir darsning darajalari bir qatorda
            b = KeyboardButton(text=g.button(t), web_app=WebAppInfo(url=self.test_url(t, st)))
            if t["level"] and prev == t["title"]:
                rows[-1].append(b)
            else:
                rows.append([b])
            prev = t["title"] if t["level"] else None
        if admin:
            rows.append([KeyboardButton(text=B_TESTS), KeyboardButton(text=B_GROUPS)])
            rows.append([KeyboardButton(text=B_NEW, web_app=WebAppInfo(
                url=f"{self.cfg.web_url}ustoz.html?v={WEB_VERSION}"))])
        elif st:
            rows.append([KeyboardButton(text=B_REFRESH)])
        return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True) if rows else None

    def lessons(self):
        """Darslar, yangisi birinchi; har biri darajalar ro‘yxati."""
        out = {}
        for t in self.db.tests():
            out.setdefault((t["title"], 0 if t["level"] else t["id"]), []).append(t)
        return [sorted(x, key=lambda t: t["level"]) for x in out.values()]

    def open_all(self, tid):
        """Tayyor darsni hali ochilmagan guruhlarga muddatsiz ochadi va o‘quvchilarga xabar beradi."""
        for grp in self.db.groups():
            if not any(self.db.open_(t["id"], grp["id"]) for t in self.db.levels(tid)):
                self.db.set_open(tid, grp["id"], None)
                self.spawn(self.announce(tid, grp["id"]))

    def pending_text(self, st):
        items = self.db.pending(st, time.time())
        if not items:
            return "Hozir topshiriladigan ochiq test yo‘q. Yangi test ochilganda xabar beraman."
        choose = "" if st["level"] or not any(o["level"] for o in items) \
            else "\nDarajangizni tanlang: har darsda bittasini topshirasiz."
        lines = [f"• <b>{e(g.name(o))}</b>: " + (f"{self.fmt(o['due'])} gacha" if o["due"] else "muddat hali qo‘yilmagan")
                 for o in items]
        return "Ochiq testlar:\n" + "\n".join(lines) + "\n\nTitulni ochish uchun pastdagi ✍️ tugmani bosing." + choose

    # ---- yuborish
    async def send(self, chat_id, text, **kw):
        for _ in range(3):
            try:
                return await self.bot.send_message(chat_id, text, **kw)
            except TelegramRetryAfter as ex:
                await asyncio.sleep(ex.retry_after + 1)
            except TelegramAPIError as ex:      # botni bloklagan va h.k.
                log.warning("xabar ketmadi %s: %s", chat_id, ex)
                return None

    async def announce(self, tid, gid):
        """Guruhdagi topshirmagan o‘quvchilarga test ochilgani yoki muddat haqida xabar."""
        tests, o = self.db.levels(tid), self.db.open_(tid, gid)
        when = f"Topshirish muddati: <b>{self.fmt(o['due'])}</b> gacha." if o["due"] \
            else "Muddat hali qo‘yilmagan, oldindan yechib yuborishingiz mumkin."
        for s in self.db.students(gid):
            if s["tg_id"] and self.db.missing(tests, s):
                await self.send(s["tg_id"], f"📝 <b>{e(tests[0]['title'])}</b> ochiq.\n{when}\n\n"
                                            "Titulni ochish uchun pastdagi ✍️ tugmani bosing.",
                                reply_markup=self.menu(s["tg_id"]))
                await asyncio.sleep(0.05)

    async def send_report(self, chat_id, tid, gid):
        reps = report.build(self.db, self.db.levels(tid), gid)
        for r in reps:
            for img in await asyncio.to_thread(report.images, r) if r.rows else []:
                try:
                    await self.bot.send_photo(chat_id, BufferedInputFile(img, "natija.png"))
                except TelegramAPIError as ex:
                    log.warning("rasm ketmadi: %s", ex)
        for r in reps:
            for part in report.split(report.text(r)):
                await self.send(chat_id, part)

    async def finish(self, tid, gid, why):
        """Testni guruh uchun yakunlaydi: ustozga hisobot, o‘quvchilarga shaxsiy tahlil."""
        tests, grp = self.db.levels(tid), self.db.group(gid)
        n = sum(self.db.x("UPDATE opens SET closed_at=? WHERE test_id=? AND group_id=? AND closed_at IS NULL",
                          time.time(), t["id"], gid).rowcount for t in tests)
        if not n:
            return
        for a in self.cfg.admins:
            await self.send(a, f"🔒 <b>{e(tests[0]['title'])}</b>, {e(grp['name'])}: {why}. "
                               "Quyidagi natijalarni guruhga yo‘naltirishingiz mumkin.")
            await self.send_report(a, tid, gid)
        # kalit boshqa guruhda test ochiq turganda ko‘rsatilmaydi
        show_key = all(self.db.fully_closed(t["id"]) for t in tests)
        for s in self.db.students(gid):
            if s["tg_id"]:
                mine = [t for t in tests if self.db.sub(t["id"], s["id"])]
                for part in [p for t in mine for p in report.split(self.personal(t, self.db.sub(t["id"], s["id"])["answers"], show_key))]:
                    await self.send(s["tg_id"], part, reply_markup=self.menu(s["tg_id"]))
                if self.db.missing(tests, s):
                    await self.send(s["tg_id"], f"🔒 <b>{e(tests[0]['title'])}</b> yakunlandi.\nSiz bu testni topshirmadingiz.",
                                    reply_markup=self.menu(s["tg_id"]))
                await asyncio.sleep(0.05)

    def personal(self, test, answers, show_key, state="🔒 {} yakunlandi."):
        head = state.format(f"<b>{e(g.name(test))}</b>") + "\n"
        m = g.marks(test, answers)
        ball, n, lab = g.score(test["types"], m), g.total(test["types"]), g.labels(test["types"])
        out = [head + f"Natijangiz: <b>{g.num(ball)}/{n}</b> ({g.pct(ball, n)}%)"]
        weak = g.weak(g.by_topic(test, m))
        if weak:
            out.append("\n📌 Qayta ko‘rib chiqing:\n" + "\n".join(f"• {e(n)}: {p}%" for n, p in weak))
        bad = [i for i, ok in enumerate(m) if not ok]
        if bad and show_key:
            out.append("\n❌ Xatolar:\n" + "\n".join(
                f"{lab[i]}. siz: {e(answers[i][:40]) or 'belgilanmagan'}, "
                f"to‘g‘ri: <b>{e(test['keys'][i].split('/')[0][:60])}</b>" for i in bad))
        elif bad:
            out.append("\n❌ Xato savollar: " + ", ".join(lab[i] for i in bad))
        else:
            out.append("\n🎉 Hammasi to‘g‘ri!")
        return "\n".join(out)

    def set_level(self, s, level):
        if s["level"] != level:
            self.relevel[s["id"]] = (self.relevel.get(s["id"], (s["level"],))[0], time.time())
            self.db.x("UPDATE students SET level=? WHERE id=?", level, s["id"])

    async def flush_levels(self, wait=20):
        """Darajasi o‘zgargan o‘quvchining titul tugmasini yangilaydi (ustoz bosib bo‘lgach, bir marta)."""
        for sid, (old, at) in list(self.relevel.items()):
            if time.time() - at < wait:
                continue
            del self.relevel[sid]
            s = self.db.student(sid)
            if s["tg_id"] and s["level"] != old and self.db.pending(s, time.time()):
                await self.send(s["tg_id"], "Testlaringiz yangilandi.\n" + self.pending_text(s), reply_markup=self.menu(s["tg_id"]))

    async def tick(self):
        await self.flush_levels()
        for o in self.db.due_now(time.time()):
            await self.finish(o["test_id"], o["group_id"], "muddat tugadi")

    async def scheduler(self):
        await asyncio.sleep(20)     # bot o‘chiq payt kelgan javoblar avval qabul qilinsin
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("muddat tekshiruvida xato")
            await asyncio.sleep(15)
