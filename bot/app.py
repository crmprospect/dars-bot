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
WEB_VERSION = "1"          # sahifa o‘zgarganda oshiring, Telegram keshi yangilanadi
B_TESTS, B_GROUPS, B_NEW, B_REFRESH = "📝 Testlar", "👥 Guruhlar", "➕ Yangi test", "🔄 Yangilash"


def ikb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=c) for t, c in row]
                                                 for row in rows if row])


class App:
    def __init__(self, cfg, db, bot):
        self.cfg, self.db, self.bot = cfg, db, bot
        self.username = ""
        self.tasks = set()

    def spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self._done)

    def _done(self, t):
        self.tasks.discard(t)
        if not t.cancelled() and t.exception():
            log.error("fon ishida xato", exc_info=t.exception())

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
            "t": test["id"], "u": student["id"], "n": test["title"], "s": g.pack_types(test["types"]),
            "w": student["name"], "v": WEB_VERSION})

    def menu(self, tg_id):
        rows = []
        st = self.db.by_tg(tg_id)
        if st:
            for o in self.db.pending(st, time.time())[:20]:
                rows.append([KeyboardButton(text=f"✍️ {o['title']}",
                                            web_app=WebAppInfo(url=self.test_url(self.db.test(o["test_id"]), st)))])
            rows.append([KeyboardButton(text=B_REFRESH)])
        if tg_id in self.cfg.admins:
            rows.append([KeyboardButton(text=B_NEW, web_app=WebAppInfo(
                url=f"{self.cfg.web_url}ustoz.html?v={WEB_VERSION}"))])
            rows.append([KeyboardButton(text=B_TESTS), KeyboardButton(text=B_GROUPS)])
        return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True) if rows else None

    def pending_text(self, st):
        items = self.db.pending(st, time.time())
        if not items:
            return "Hozir topshiriladigan ochiq test yo‘q. Yangi test ochilganda xabar beraman."
        lines = [f"• <b>{e(o['title'])}</b>: " + (f"{self.fmt(o['due'])} gacha" if o["due"] else "muddat hali qo‘yilmagan")
                 for o in items]
        return "Ochiq testlar:\n" + "\n".join(lines) + "\n\nTitulni ochish uchun pastdagi ✍️ tugmani bosing."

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
        test, o = self.db.test(tid), self.db.open_(tid, gid)
        when = f"Topshirish muddati: <b>{self.fmt(o['due'])}</b> gacha." if o["due"] \
            else "Muddat hali qo‘yilmagan, oldindan yechib yuborishingiz mumkin."
        for s in self.db.students(gid):
            if s["tg_id"] and not self.db.sub(tid, s["id"]):
                await self.send(s["tg_id"], f"📝 <b>{e(test['title'])}</b> ochiq.\n{when}\n\n"
                                            "Titulni ochish uchun pastdagi ✍️ tugmani bosing.",
                                reply_markup=self.menu(s["tg_id"]))
                await asyncio.sleep(0.05)

    async def send_report(self, chat_id, tid, gid):
        r = report.build(self.db, self.db.test(tid), gid)
        if r.rows:
            for img in await asyncio.to_thread(report.images, r):
                try:
                    await self.bot.send_photo(chat_id, BufferedInputFile(img, "natija.png"))
                except TelegramAPIError as ex:
                    log.warning("rasm ketmadi: %s", ex)
        for part in report.split(report.text(r)):
            await self.send(chat_id, part)

    async def finish(self, tid, gid, why):
        """Testni guruh uchun yakunlaydi: ustozga hisobot, o‘quvchilarga shaxsiy tahlil."""
        cur = self.db.x("UPDATE opens SET closed_at=? WHERE test_id=? AND group_id=? AND closed_at IS NULL",
                        time.time(), tid, gid)
        if not cur.rowcount:
            return
        test, grp = self.db.test(tid), self.db.group(gid)
        for a in self.cfg.admins:
            await self.send(a, f"🔒 <b>{e(test['title'])}</b>, {e(grp['name'])}: {why}. "
                               "Quyidagi natijalarni guruhga yo‘naltirishingiz mumkin.")
            await self.send_report(a, tid, gid)
        # kalit boshqa guruhda test ochiq turganda ko‘rsatilmaydi
        show_key = self.db.fully_closed(tid)
        for s in self.db.students(gid):
            if s["tg_id"]:
                await self.send(s["tg_id"], self.personal(test, s, show_key), reply_markup=self.menu(s["tg_id"]))
                await asyncio.sleep(0.05)

    def personal(self, test, s, show_key):
        sub = self.db.sub(test["id"], s["id"])
        head = f"🔒 <b>{e(test['title'])}</b> yakunlandi.\n"
        if not sub:
            return head + "Siz bu testni topshirmadingiz."
        m = g.marks(test, sub["answers"])
        out = [head + f"Natijangiz: <b>{sum(m)}/{len(m)}</b> ({g.pct(sum(m), len(m))}%)"]
        weak = g.weak(g.by_topic(test, m))
        if weak:
            out.append("\n📌 Qayta ko‘rib chiqing:\n" + "\n".join(f"• {e(n)}: {p}%" for n, p in weak))
        bad = [i for i, ok in enumerate(m) if not ok]
        if bad and show_key:
            lines = [f"{i + 1}. siz: {e(sub['answers'][i][:40]) or 'belgilanmagan'}, to‘g‘ri: <b>{e(test['keys'][i][:40])}</b>"
                     for i in bad]
            body = "\n❌ Xatolar:\n" + "\n".join(lines)
            if len("\n".join(out)) + len(body) > 3900:
                body = "\n❌ Xato savollar: " + ", ".join(str(i + 1) for i in bad)
            out.append(body)
        elif bad:
            out.append("\n❌ Xato savollar: " + ", ".join(str(i + 1) for i in bad))
        else:
            out.append("\n🎉 Hammasi to‘g‘ri!")
        return "\n".join(out)

    async def tick(self):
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
