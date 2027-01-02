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

from . import exam, grading as g
from . import progress, report

log = logging.getLogger("dars")
e = html.escape
WEB_VERSION = "15"         # sahifa o‘zgarganda oshiring, Telegram keshi yangilanadi
B_TESTS, B_GROUPS, B_NEW, B_REFRESH, B_PHONE, B_STATS = "📝 Testlar", "👥 Guruhlar", "➕ Yangi test", "🔄 Yangilash", "📱 Telefon raqamimni yuborish", "📊 Bilim tahlilim"
B_REPORT, B_ADMINS = "📊 Hisobot", "🔑 Adminlar"
MARK = "\n\n\0"             # natija matnida mavzular tahlilining o‘rni: rasm ketsa bo‘sh qoladi, ketmasa matn bo‘lib yoziladi
BACKUPS = 14               # serverda shuncha kunlik nusxa turadi
OLD_TESTS = "⏰ Muddat va natijalar"     # avvalgi menyu tugmasi, eski klaviaturalarda qolgan


def ikb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t, callback_data=c) for t, c in row]
                                                 for row in rows if row])


class App:
    def __init__(self, cfg, db, bot):
        self.cfg, self.db, self.bot = cfg, db, bot
        self.username = ""
        self.tasks = set()
        self.picked = {}        # ustoz bir nechta test belgilayotganda: (ustoz, bo‘lim, daraja) -> testlar
        self.plan = {}          # ustoz test ochayotganda: ustoz -> {n, tids, due, gids}
        self.backup_at = 0      # keyingi zaxira urinishi vaqti
        self.late = {}          # muddatida yuborilib, natijalardan keyin yetgan sertifikat javoblari: test -> (vaqt, o‘quvchilar)
        self.relevel = {}       # daraja o‘zgargan o‘quvchi: (eski daraja, vaqt)

    def spawn(self, coro):
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self._done)

    def _done(self, t):
        self.tasks.discard(t)
        if not t.cancelled() and t.exception():
            log.error("fon ishida xato", exc_info=t.exception())

    # ---- adminlar: bosh admin .env da (ADMIN_IDS), qo‘shimchalari bazada
    def is_main(self, uid) -> bool:
        return uid in self.cfg.admins

    def is_admin(self, uid) -> bool:
        return self.is_main(uid) or self.db.is_admin(uid)

    def admins(self) -> list[int]:
        """Hisobot va xabarlar boradigan hamma admin."""
        return list(dict.fromkeys([*self.cfg.admins, *(x["tg_id"] for x in self.db.extra_admins())]))

    def tell_main(self, uid, what):
        """Qo‘shimcha admin nimanidir o‘chirdi yoki kalitni o‘zgartirdi: bosh adminga darrov xabar. Bosh adminning o‘z ishi aytilmaydi."""
        if self.is_main(uid):
            return
        x = self.db.admin_by_tg(uid)

        async def go():
            for a in self.cfg.admins:
                for part in report.split(f"🔔 Admin <b>{e(x['name'] if x else str(uid))}</b>: {what}"):
                    await self.send(a, part)
        self.spawn(go())

    def gone(self, uid, t):
        """Testni o‘chiradi; qo‘shimcha admin bo‘lsa, bosh adminga aytiladi."""
        n = self.db.one("SELECT COUNT(*) n FROM subs WHERE test_id=?", t["id"])["n"]
        self.db.x("DELETE FROM tests WHERE id=?", t["id"])
        self.tell_main(uid, f"<b>{e(g.name(t))}</b> testini o‘chirdi" + (f", {n} ta o‘quvchining javobi ham o‘chdi." if n else ". Javob topshirgan o‘quvchi yo‘q edi."))

    def rekey(self, uid, t, i, key) -> int:
        """Bitta savol kalitini almashtiradi (yozilishi tekshirilgan); natijasi o‘zgargan o‘quvchilar soni."""
        old, t["keys"][i] = t["keys"][i], key
        n = self.db.set_keys(t["id"], t["keys"])
        if old != key:
            self.tell_main(uid, f"<b>{e(g.name(t))}</b>, {g.labels(t['types'])[i]}-savol kalitini o‘zgartirdi: {e(old)} → <b>{e(key)}</b>. "
                           + (f"{n} ta o‘quvchining natijasi qayta hisoblandi." if n else "Natijalar o‘zgarmadi."))
        return n

    def out_of(self, s) -> str:
        return f"<b>{e(s['name'])}</b> ({e(self.db.group(s['group_id'])['name'])})"

    def link(self, grp):
        return f"https://t.me/{self.username}?start={grp['code']}"

    # ---- vaqt
    def fmt(self, ts):
        return dt.datetime.fromtimestamp(ts, self.cfg.tz).strftime("%d.%m.%Y %H:%M")

    def hour(self, ts):
        """14:50; boshqa kun bo‘lsa sanasi bilan."""
        t = dt.datetime.fromtimestamp(ts + 59, self.cfg.tz)      # daqiqa yuqoriga yaxlitlanadi
        return t.strftime("%H:%M" if t.date() == dt.datetime.now(self.cfg.tz).date() else "%d.%m.%Y %H:%M")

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
    def test_url(self, test, student, trial=False):
        if test["body"]:
            web = self.db.body(test["id"]).get("web")
            return web and self.cfg.web_url + "matn.html?" + urlencode({
                "t": test["id"], "u": student["id"] if student and not trial else 0, "n": test["title"], "f": web, "v": WEB_VERSION, **({"p": 1} if trial else {}),
                **({"r": int(at)} if student and not trial and (at := self.db.retry_at(test["id"], student["id"])) > time.time() else {})})
        return self.cfg.web_url + "index.html?" + urlencode({
            "t": test["id"], "u": student["id"] if student else 0, "n": g.name(test), "s": g.pack_types(test["types"]),
            "w": student["name"] if student else "Ustoz (sinov)", "v": WEB_VERSION, "m": g.PASS, **({"x": 1} if test["exam"] else {}),
            **({"r": int(at)} if student and (at := self.db.retry_at(test["id"], student["id"])) > time.time() else {})})

    def menu(self, tg_id, lesson=None):
        rows, retry = [], ()
        st = self.db.by_tg(tg_id)
        admin = self.is_admin(tg_id)
        if admin:       # ustoz istalgan titulni ochib ko‘ra oladi
            ls = self.lessons()
            live = {o["test_id"] for o in self.db.opens() if not o["closed_at"]}
            tests = self.db.levels(lesson) if lesson else \
                [t for x in ([x for x in ls if x[0]["id"] in live] or ls[-1:])[:5] for t in x]
        elif st:
            items = self.db.agenda(st, time.time())[:20]
            tests, retry = [self.db.test(o["test_id"]) for o in items], {o["test_id"] for o in items if o["pct"] is not None}
        else:
            tests = []
        prev = None
        for t in tests:     # bir darsning darajalari bir qatorda
            b = KeyboardButton(text=g.button(t, t["id"] in retry), web_app=WebAppInfo(url=url) if (url := self.test_url(t, st, admin)) else None)
            if t["body"] and prev == "matn" and len(rows[-1]) < 2 or t["level"] and prev == t["title"]:
                rows[-1].append(b)
            else:
                rows.append([b])
            prev = "matn" if t["body"] else t["title"] if t["level"] else None
        if admin:
            rows.append([KeyboardButton(text=B_TESTS), KeyboardButton(text=B_REPORT)])
            rows.append([KeyboardButton(text=B_GROUPS), KeyboardButton(text=B_NEW, web_app=WebAppInfo(
                url=f"{self.cfg.web_url}ustoz.html?v={WEB_VERSION}"))])
            if self.is_main(tg_id):
                rows.append([KeyboardButton(text=B_ADMINS)])
        elif st:
            if not st["phone"]:
                rows.append([KeyboardButton(text=B_PHONE, request_contact=True)])
            rows.append([KeyboardButton(text=B_STATS), KeyboardButton(text=B_REFRESH)])
        return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=True) if rows else None

    def lessons(self):
        """Darslar, oxirgi dars birinchi; har biri darajalar ro‘yxati."""
        out = {}
        for t in [t for t in self.db.tests() if not t["body"]]:
            out.setdefault((t["title"], 0 if t["level"] else t["id"]), []).append(t)
        return [sorted(x, key=lambda t: t["level"]) for _, x in
                sorted(out.items(), key=lambda i: g.order(i[0][0]), reverse=True)]

    def pending_text(self, st):
        items, road = self.db.agenda(st, time.time()), self.db.progress(st)
        out, given = [], [o for o in items if not g.line(o)]
        if road:
            lines = []
            for o in items:
                if g.section(o) == "d":
                    lines.append(f"• <b>{e(g.name(o))}</b>" + self._again(o))
            lines += [f"• 🎉 {f'{lv}-daraja: ' if lv else ''}hamma darsdan o‘tdingiz" for lv, a, n in road if a == n]
            out.append("📘 <b>Dars testlari</b> (doim ochiq, muddatsiz)\n" + "\n".join(lines)
                       + (f"\n{g.PASS}% olsangiz, keyingi dars testi ochiladi." if any(a < n for _, a, n in road) else ""))
        if texts := self.db.texts(st):
            now = [o for o in items if o["body"]]
            lines = [f"• <b>{e(o['title'])}</b>" + self._again(o) for o in now] + [
                f"• 🎉 hamma {e(w)}dan o‘tdingiz" for w, a, n in texts if a == n]
            out.append("📖 <b>Matnlar</b> (doim ochiq, muddatsiz)\n" + "\n".join(lines)
                       + (f"\n{len(self.db.test(now[0]['test_id'])['types'])} ta savoldan kamida {g.enough(self.db.test(now[0]['test_id']))} tasiga to‘g‘ri javob bersangiz, keyingi matn chiqadi." if now else ""))
        if given:
            out.append("⏰ <b>Ustoz ochgan testlar</b>\n" + "\n".join(
                f"• <b>{e(g.name(o))}</b>: " + (f"{self.fmt(o['due'])} gacha" if o["due"] else "muddatsiz") + self._again(o) for o in given))
        if not items:
            return "\n\n".join(out + ["Hozir topshiriladigan ochiq test yo‘q. Yangi test ochilganda xabar beraman."])
        return "\n\n".join(out + ["Ochish uchun pastdagi tugmani bosing." if any(o["body"] for o in items) else "Titulni ochish uchun pastdagi tugmani bosing."])

    def _again(self, o) -> str:
        """Qayta ishlanadigan testning izohi."""
        if o["pct"] is None:
            return ""
        s, at = f", 🔁 natijangiz {o['pct']}%", o["again"]
        if at <= time.time():
            return s + ", qayta ishlang"
        if o["due"] and at >= o["due"]:
            return s + ", muddat tugaguncha qayta ishlash vaqti qolmadi"
        return s + f", soat {self.hour(at)} dan keyin qayta yuborasiz"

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

    async def announce(self, tids, gid):
        """Guruhga ochilgan testlar yoki yangi muddat haqida har o‘quvchiga bitta xabar."""
        rows = [(t, o) for tid in tids if (t := self.db.test(tid)) and (o := self.db.open_(tid, gid))]
        for s in self.db.students(gid):
            lines = [f"📝 <b>{e(g.name(t))}</b>: " + (f"<b>{self.fmt(o['due'])}</b> gacha" if o["due"] else "muddatsiz")
                     for t, o in rows if not self.db.passed(t, s["id"])]
            if s["tg_id"] and lines:
                await self.send(s["tg_id"], "Test ochildi:\n" + "\n".join(lines) + "\n\nTitulni ochish uchun pastdagi tugmani bosing.",
                                reply_markup=self.menu(s["tg_id"]))
                await asyncio.sleep(0.05)

    async def new_lessons(self, tids):
        """Yangi dars testi qo‘shildi: navbati shu darsga yetgan o‘quvchilarga xabar."""
        for s in self.reachable():
            new = [o for o in self.db.agenda(s, time.time()) if o["test_id"] in tids]
            if new:
                await self.send(s["tg_id"], "\n".join(f"{head}: " + ", ".join(f"<b>{e(g.name(o))}</b>" for o in x) for head, x in (
                    ("📘 Yangi dars testi", [o for o in new if not o["body"]]), ("📖 Yangi matn", [o for o in new if o["body"]])) if x)
                                + "\n\nOchish uchun pastdagi tugmani bosing.", reply_markup=self.menu(s["tg_id"]))
                await asyncio.sleep(0.05)

    def reachable(self) -> list:
        """Botga ulangan hamma o‘quvchi."""
        return [s for x in self.db.groups() for s in self.db.students(x["id"]) if s["tg_id"]]

    async def send_agendas(self, chat_id=None, students=None):
        """Har o‘quvchiga hozirgi testlari va yangi tugmalari (ustoz bosganda); chat_id — natija aytiladigan ustoz."""
        n = 0
        for s in self.reachable() if students is None else [s for s in students if s["tg_id"]]:
            n += bool(await self.send(s["tg_id"], self.pending_text(s), reply_markup=self.menu(s["tg_id"])))
            await asyncio.sleep(0.05)
        if chat_id:
            await self.send(chat_id, f"✅ {n} ta o‘quvchiga testlari yuborildi.")

    async def send_report(self, chat_id, tid, gid):
        reps = [report.build(self.db, self.db.test(tid), gid)]
        for r in reps:
            for img in await asyncio.to_thread(report.images, r) if r.rows else []:
                try:
                    await self.bot.send_photo(chat_id, BufferedInputFile(img, "natija.png"))
                except TelegramAPIError as ex:
                    log.warning("rasm ketmadi: %s", ex)
        for r in reps:
            for part in report.split(report.text(r)):
                await self.send(chat_id, part)

    async def send_student(self, chat_id, st, days, cache=None, end=None):
        """O‘quvchining alohida varaqasi: ustoz uni ota-onaga yo‘naltiradi."""
        s = progress.student(self.db, st, days, self.cfg.tz, cache, end)
        return await self._sheet(chat_id, progress.summary(s), s.items and await asyncio.to_thread(progress.image, s))

    async def send_one(self, chat_id, st, t, cache=None):
        """O‘quvchining bitta test bo‘yicha varaqasi."""
        s = progress.one(self.db, st, t, self.cfg.tz, cache)
        await self._sheet(chat_id, progress.one_text(s), await asyncio.to_thread(progress.one_image, s))

    async def _sheet(self, chat_id, text, img, **kw):
        return img and await self._photo(chat_id, img, text, **kw) or await self.send(chat_id, text, **kw)

    async def _photo(self, chat_id, img, caption=None, **kw):
        for _ in range(3):
            try:
                return await self.bot.send_photo(chat_id, BufferedInputFile(img, "hisobot.png"), caption=caption, **kw)
            except TelegramRetryAfter as ex:
                await asyncio.sleep(ex.retry_after + 1)
            except TelegramAPIError as ex:
                log.warning("hisobot ketmadi: %s", ex)
                return None

    async def send_mine(self, st):
        """«📊 Bilim tahlilim»: o‘quvchining o‘ziga rasm. Foizlar ishlagan testlaridan, ishlanmaganlari alohida qizil."""
        kw = {"reply_markup": self.menu(st["tg_id"])}
        s, left = progress.student(self.db, st, 0, self.cfg.tz), progress.todo(self.db, st, self.cfg.tz)
        if not s.done and not left:
            return await self.send(st["tg_id"], "Hali test topshirmagansiz.", **kw)
        text = "📊 Bilim tahlilingiz. Foizlar faqat ishlagan testlaringizdan hisoblangan." if s.done else \
            "Hali test ishlamagansiz. Birinchi natijangizdan keyin tahlilingiz shu yerda chiqadi."
        if not await self._photo(st["tg_id"], await asyncio.to_thread(progress.mine, s, left), text, **kw):
            for text in self.stats(st) or ["Hali test topshirmagansiz."]:
                for part in report.split(text):
                    await self.send(st["tg_id"], part, **kw)

    async def send_result(self, st, t, answers, text, prev=(), status=None):
        """O‘quvchiga test natijasi: tahlil rasmda, qolgan gaplar matnda (MARK — tahlilning matndagi o‘rni)."""
        m = g.marks(t, answers)
        topics, (ball, n), p = g.by_topic(t, m), g.tally(t, m), g.result(t, answers)
        kw, img = {"reply_markup": self.menu(st["tg_id"])}, None
        if topics:
            status = status or ("Natijangiz qabul qilindi" if t["exam"] else "Testdan o‘tdingiz" if p >= g.PASS else f"{g.PASS}% ga yetmadi, xato mavzularni takrorlang")
            img = await asyncio.to_thread(progress.result, st["name"], t, topics, prev, p, f"{g.num(ball)}/{n}", self.db.history(t["id"], st["id"]), status)
        short = text.replace(MARK, "")
        fits = len(html.unescape(re.sub(r"<[^>]+>", "", short)).encode("utf-16-le")) // 2 <= 1024      # Telegram izoh chegarasi
        sent = img and await self._photo(st["tg_id"], img, short if fits else None, **kw)
        if sent and fits:
            return
        diag = self.diagnosis(t, topics, prev)
        for part in report.split(short if sent else text.replace(MARK, f"\n\n{diag}" if diag else "")):
            await self.send(st["tg_id"], part, **kw)

    async def send_students(self, chat_id, gid, days, tid=0):
        """Hamma o‘quvchining alohida varaqasi: davr bo‘yicha yoki (tid) bitta test bo‘yicha."""
        cache, sts, t = {}, self.db.students(gid), self.db.test(tid) if tid else None
        if t:
            sts = [s for s in sts if self.db.applies(t, s)]
        for st in sts:
            if not self.is_admin(chat_id):      # shu orada olib tashlandi
                return
            await (self.send_one(chat_id, st, t, cache) if t else self.send_student(chat_id, st, days, cache))
            await asyncio.sleep(0.3)
        await self.send(chat_id, f"✅ {len(sts)} ta o‘quvchining hisoboti tayyor. Har birini o‘z ota-onasiga yo‘naltiring.")

    async def send_group(self, chat_id, gid, days):
        r = progress.group(self.db, gid, days, self.cfg.tz)
        for img in await asyncio.to_thread(progress.group_images, r):
            try:
                await self.bot.send_photo(chat_id, BufferedInputFile(img, "guruh.png"))
            except TelegramAPIError as ex:
                log.warning("rasm ketmadi: %s", ex)
        for part in report.split(progress.group_text(r)):
            await self.send(chat_id, part)

    async def finish(self, tid, gid, why):
        """Testni guruh uchun yakunlaydi: ustozga hisobot, o‘quvchilarga shaxsiy tahlil."""
        t, grp = self.db.test(tid), self.db.group(gid)
        if t["exam"]:
            return await self.finish_exam(tid, [gid], why)
        if not self.db.x("UPDATE opens SET closed_at=? WHERE test_id=? AND group_id=? AND closed_at IS NULL",
                         time.time(), tid, gid).rowcount:
            return
        for a in self.admins():
            await self.send(a, f"🔒 <b>{e(g.name(t))}</b>, {e(grp['name'])}: {why}. "
                               "Quyidagi natijalarni guruhga yo‘naltirishingiz mumkin.")
            await self.send_report(a, tid, gid)
        # to‘g‘ri javoblar faqat hech kimda qayta ishlash qolmaganda ko‘rsatiladi
        show_key = self.key_safe(t)
        for s in self.db.students(gid):
            if not s["tg_id"]:
                continue
            title, best = f"🔒 <b>{e(g.name(t))}</b>", self.db.best(t, s["id"])
            if best:
                await self.send_result(s, t, best[0]["answers"], self.personal(t, best[0]["answers"], show_key) if best[1] >= g.PASS else
                                       f"{title} muddati tugadi. Eng yaxshi natijangiz {best[1]}%, {g.PASS}% kerak edi.{MARK}\n\n❌ Xato savollar: {self.wrong(t, best[0]['answers'])}")
            else:
                await self.send(s["tg_id"], f"{title} muddati tugadi, siz topshirmadingiz.", reply_markup=self.menu(s["tg_id"]))
            await asyncio.sleep(0.05)

    async def send_exam(self, chat_id, x):
        for img in await asyncio.to_thread(exam.images, x):
            try:
                await self.bot.send_photo(chat_id, BufferedInputFile(img, "natija.png"))
            except TelegramAPIError as ex:
                log.warning("rasm ketmadi: %s", ex)
        for part in report.split(exam.text(x)):
            await self.send(chat_id, part)

    async def finish_exam(self, tid, gids, why):
        """Milliy sertifikat testi: Rasch natijasi oxirgi guruh ham tugagach, hammaga birdan chiqadi."""
        t = self.db.test(tid)
        done = [gid for gid in gids if self.db.x(
            "UPDATE opens SET closed_at=? WHERE test_id=? AND group_id=? AND closed_at IS NULL", time.time(), tid, gid).rowcount]
        if not done:
            return
        title = f"<b>{e(g.name(t))}</b>"
        if not self.db.fully_closed(tid):
            names = ", ".join(e(self.db.group(i)["name"]) for i in done)
            for a in self.admins():
                await self.send(a, f"🔒 {title}, {names}: {why}. Rasch natijasi qolgan guruhlar ham tugatgach hisoblanadi.")
            return
        x = exam.build(self.db, t)
        for a in self.admins():
            await self.send(a, f"🎓 {title}: {why}. Quyidagi natijalarni guruhga yo‘naltirishingiz mumkin.")
            await self.send_exam(a, x)
        for o in self.db.opens(tid=tid):
            for s in self.db.students(o["group_id"]):
                if not s["tg_id"]:
                    continue
                sub = self.db.sub(tid, s["id"])
                if sub:
                    await self.send_result(s, t, sub["answers"], self.personal(t, sub["answers"], True, "🎓 {} yakunlandi.", exam.personal(x, s["id"])))
                else:
                    await self.send(s["tg_id"], f"🔒 {title} yakunlandi, siz topshirmadingiz.", reply_markup=self.menu(s["tg_id"]))
                await asyncio.sleep(0.05)
        from . import parents
        await parents.tell_exam(self, t, [i["student_id"] for i in self.db.all("SELECT student_id FROM subs WHERE test_id=?", tid)])

    async def flush_late(self, wait=60):
        """Kechikib yetgan sertifikat javoblari qo‘shilgach, natija bir marta qayta hisoblanib, ustozga yuboriladi."""
        for tid, (at, sids) in list(self.late.items()):
            if time.time() - at < wait:
                continue
            del self.late[tid]
            t = self.db.test(tid)
            if not t or not self.db.fully_closed(tid):
                continue
            x = exam.build(self.db, t)
            names = ", ".join(e(self.db.student(i)["name"]) for i in sids)
            for a in self.admins():
                await self.send(a, f"🎓 <b>{e(g.name(t))}</b>: muddatida yuborilgan, lekin kechikib yetgan javob qo‘shildi ({names}). "
                                   "Natijalar qayta hisoblandi, boshqalarning balli ham biroz o‘zgargan bo‘lishi mumkin.")
                await self.send_exam(a, x)
            for sid in sids:
                s, sub = self.db.student(sid), self.db.sub(tid, sid)
                if s["tg_id"] and sub and x.of(sid):
                    await self.send_result(s, t, sub["answers"], self.personal(t, sub["answers"], True, "🎓 {} yakunlandi.", exam.personal(x, sid)))

    def key_safe(self, t):
        gids = [o["group_id"] for o in self.db.opens(tid=t["id"])]
        return self.db.fully_closed(t["id"]) and all(
            self.db.passed(t, s["id"]) for x in gids for s in self.db.students(x) if self.db.applies(t, s))

    @staticmethod
    def wrong(test, answers) -> str:
        """O‘quvchiga aytiladigan xato savollar raqami; to‘g‘ri javob aytilmaydi."""
        return g.join(n for n, ok in zip(g.labels(test["types"]), g.marks(test, answers)) if not ok)

    def diagnosis(self, test, topics, prev=()):
        """Mavzular bo‘yicha bilim tahlili; prev — oldingi urinish foizlari. Xato savol raqamlari alohida aytiladi (wrong)."""
        rng, old = g.ranges(test), {n: p for n, p in prev}
        out = []
        for head, lo, hi in (("🔴 <b>Qayta o‘rganing</b>", 0, g.WEAK), ("🟡 <b>Mustahkamlang</b>", g.WEAK, g.PASS),
                             ("🟢 <b>Yaxshi bilasiz</b>", g.PASS, 101)):
            rows = [f"• {e(n)} ({rng.get(n, '?')}): <b>{p}%</b>"
                    + (f" (oldin {old[n]}%)" if n in old and old[n] != p else "")
                    for n, p in sorted(topics, key=lambda t: t[1]) if lo <= p < hi]
            if rows:
                out.append(head + "\n" + "\n".join(rows))
        return "📊 <b>Mavzular bo‘yicha bilimingiz</b>\n\n" + "\n\n".join(out) if out else ""

    def stats(self, st, limit=5):
        """O‘quvchining oxirgi testlari: har urinish foizi va oxirgi urinish tahlili."""
        out = []
        ids = [r["test_id"] for r in self.db.all(
            "SELECT test_id, MAX(id) m FROM attempts WHERE student_id=? AND test_id IN (SELECT id FROM tests WHERE body IS NULL) GROUP BY test_id ORDER BY m DESC LIMIT ?", st["id"], limit)]
        for t in [self.db.test(i) for i in reversed(ids)]:
            at = self.db.attempts(t["id"], st["id"])
            if t["exam"]:
                x = exam.build(self.db, t) if self.db.fully_closed(t["id"]) else None
                out.append(f"🎓 <b>{e(g.name(t))}</b>\n" + (exam.personal(x, st["id"]) if x and x.of(st["id"]) else
                           "Sertifikat balli test tugagach chiqadi.")
                           + "\n\n" + self.diagnosis(t, at[-1]["topics"]))
                continue
            out.append(f"📝 <b>{e(g.name(t))}</b>\n{g.path([a['pct'] for a in at])}\n\n"
                       + self.diagnosis(t, at[-1]["topics"], at[-2]["topics"] if len(at) > 1 else ()))
        return out

    def personal(self, test, answers, show_key, state="🔒 {} yakunlandi.", summary=""):
        head = state.format(f"<b>{e(g.name(test))}</b>") + "\n"
        m = g.marks(test, answers)
        (ball, n), lab = g.tally(test, m), g.labels(test["types"])
        out = [head + (summary or f"Natijangiz: <b>{g.num(ball)}/{n}</b> ({g.pct(ball, n)}%)")]
        out[0] += MARK
        bad = [i for i, ok in enumerate(m) if not ok]
        if bad and show_key:
            out.append("\n❌ Xatolar:\n" + "\n".join(
                f"{lab[i]}. siz: {e(answers[i][:40]) or 'belgilanmagan'}, "
                f"to‘g‘ri: <b>{e(test['keys'][i].split('/')[0][:60])}</b>" for i in bad))
        elif bad:
            out.append("\n❌ Xato savollar: " + g.join(lab[i] for i in bad))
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
            if s["tg_id"] and s["level"] != old and self.db.agenda(s, time.time()):
                await self.send(s["tg_id"], "Testlaringiz yangilandi.\n" + self.pending_text(s), reply_markup=self.menu(s["tg_id"]))

    async def backup(self, force=False) -> bool:
        """Kuniga bir marta bazaning nusxasi serverga (data/zaxira) va ustozning Telegramiga saqlanadi."""
        now = dt.datetime.now(self.cfg.tz)
        day = now.date().isoformat()
        if not force and (now.hour < 3 or time.time() < self.backup_at or self.db.get("backup_day") == day):
            return False
        self.backup_at = time.time() + 3600     # ketmasa, bir soatdan keyin qayta uriniladi
        data = self.db.dump()
        d = self.cfg.data_dir / "zaxira"
        d.mkdir(exist_ok=True)
        tmp = d / "yangi.tmp"
        tmp.write_bytes(data)
        tmp.replace(d / f"dars-{day}.db")
        for old in sorted(d.glob("dars-*.db"))[:-BACKUPS]:
            old.unlink()
        ok = False
        for a in self.cfg.admins:      # butun baza faqat bosh adminga boradi
            try:
                await self.bot.send_document(a, BufferedInputFile(data, f"dars-{day}.db"), disable_notification=not force, caption=(
                    "🗄 Zaxira nusxa. Server buzilsa, natijalar shu fayldan tiklanadi.\n"
                    "Unda o‘quvchilar ismi, telefoni va test kalitlari bor, boshqalarga yubormang."))
                ok = True
            except TelegramAPIError as ex:
                log.warning("zaxira ketmadi: %s", ex)
        if ok:
            self.db.put("backup_day", day)
        return ok

    async def tick(self):
        await self.flush_levels()
        await self.flush_late()
        exams = {}
        for o in self.db.due_now(time.time()):
            if self.db.test(o["test_id"])["exam"]:
                exams.setdefault(o["test_id"], []).append(o["group_id"])
            else:
                await self.finish(o["test_id"], o["group_id"], "muddat tugadi")
        for tid, gids in exams.items():
            await self.finish_exam(tid, gids, "muddat tugadi")
        from . import mypage, parents, remind
        self.spawn(parents.weekly(self))
        self.spawn(mypage.sync(self))
        await remind.tick(self)
        await self.backup()

    async def scheduler(self):
        await asyncio.sleep(20)     # bot o‘chiq payt kelgan javoblar avval qabul qilinsin
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("muddat tekshiruvida xato")
            await asyncio.sleep(15)
