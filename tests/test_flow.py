"""Botning to‘liq yo‘li: soxta Telegram sessiyasi bilan."""
import asyncio
import datetime as dt
import json
import time
from zoneinfo import ZoneInfo

import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.types import CallbackQuery, Chat, Contact, Document, File, Message, Update, User, WebAppData

from bot import grading as g
from bot import progress, report
from bot.app import B_GROUPS, B_REPORT, B_TESTS, App
from bot.config import Config
from bot.db import DB
from bot.main import dispatcher

ADMIN = 1


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(g, "RETRY_WAIT", 0)     # kutish alohida testda tekshiriladi


class Fake(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent = []

    async def make_request(self, bot, method, timeout=None):
        self.sent.append(method)
        if type(method).__name__ in ("SendMessage", "SendPhoto", "EditMessageText"):
            return Message(message_id=1, date=dt.datetime.now(), chat=Chat(id=1, type="private"), text="x").as_(bot)
        if type(method).__name__ == "GetFile":
            return File(file_id="f", file_unique_id="f", file_path="x.json")
        return True

    file = b""

    async def stream_content(self, *a, **k):
        yield self.file

    async def close(self):
        pass


class Env:
    def __init__(self, tmp):
        self.s = Fake()
        bot = Bot("123456:" + "A" * 35, session=self.s, default=DefaultBotProperties(parse_mode="HTML"))
        self.app = App(Config("x", {ADMIN}, "https://x.uz/", ZoneInfo("Asia/Tashkent"), tmp), DB(tmp / "t.db"), bot)
        self.app.username = "dars_bot"
        self.dp, self.bot, self.n, self.db = ENVDP(self.app), bot, 0, self.app.db

    def msg(self, uid, text=None, data=None, date=None):
        self.n += 1
        return Message(message_id=self.n, date=date or dt.datetime.fromtimestamp(time.time(), dt.timezone.utc), chat=Chat(id=uid, type="private"),
                       from_user=User(id=uid, is_bot=False, first_name="U"), text=text,
                       web_app_data=WebAppData(data=json.dumps(data), button_text="b") if data else None)

    async def say(self, uid, text=None, data=None, date=None):
        m = self.msg(uid, text, data, date)
        return await self.feed(Update(update_id=self.n, message=m))

    async def phone(self, uid, owner=None):
        m = self.msg(uid).model_copy(update={"contact": Contact(phone_number=f"99890{uid}", first_name="U", user_id=owner or uid)})
        return await self.feed(Update(update_id=self.n, message=m))

    async def tap(self, uid, data):
        return await self.feed(Update(update_id=self.n, callback_query=CallbackQuery(
            id="1", from_user=User(id=uid, is_bot=False, first_name="U"), chat_instance="c",
            message=self.msg(uid, "m"), data=data)))

    async def feed(self, u):
        k = len(self.s.sent)
        await self.dp.feed_update(self.bot, u)
        while self.app.tasks:
            await asyncio.gather(*list(self.app.tasks))
        return self.s.sent[k:]


def ENVDP(app):
    from bot import admin, admins, joins, matn, parents, student
    for r in (admins.r, joins.r, parents.r, parents.own, matn.r, admin.r, student.r):
        r._parent_router = None
    return dispatcher(app)


def words(m):
    """Xabar matni; rasmda — izohi."""
    return getattr(m, "caption" if type(m).__name__ == "SendPhoto" else "text", None)


def text(ms, uid=None):
    return "\n".join(words(m) for m in ms if words(m) and (uid is None or getattr(m, "chat_id", None) == uid))


def buttons(ms, uid):
    kb = [m for m in ms if getattr(m, "chat_id", 0) == uid][-1].reply_markup.keyboard
    return [b.text for r in kb for b in r if b.web_app]


TEST = {"k": "test", "title": "1-dars <testi>", "types": "4*2,6*1,w*1", "keys": ["A", "B", "F", "O‘tkan kunlar/Mehrob"],
        "topics": [[1, 2, "Fonetika"], [3, 4, "Adabiyot & nazariya"]]}


MS = {**TEST, "title": "1-savol <testi>"}         # ustoz muddat bilan ochadigan test


def ans(*a, t=1):
    return {"k": "ans", "t": t, "a": list(a)}


async def setup(env, *groups):
    for i, name in enumerate(groups or ("11-A",), 1):
        await env.tap(ADMIN, "gnew")
        await env.say(ADMIN, name)
    await env.tap(ADMIN, "ga:1")
    await env.say(ADMIN, "1. Aliyev Vali\n2. Karimova Malika\n\nSobirov Anvar")
    code = env.db.group(1)["code"]
    for uid, name in ((10, "vali  ALIYEV"), (11, "Karimova Malika")):
        assert "Telefon" in text(await env.say(uid, f"/start {code}"))
        assert "Telefon" in text(await env.say(uid, name)) and not env.db.by_tg(uid)     # raqamsiz o‘tmaydi
        assert "boshqa odam" in text(await env.phone(uid, 999))
        assert "Familiya" in text(await env.phone(uid))
        await env.say(uid, name)
    assert [env.db.by_tg(u)["id"] for u in (10, 11)] == [1, 2]      # ustoz kiritgan ro‘yxatga ulandi
    return code


def run(coro):
    asyncio.run(coro)


def test_full_flow(tmp_path):
    """MS namunasi: ustoz muddat bilan ochadi, 81% olinmasa muddat ichida qayta ishlanadi."""
    async def go():
        env = Env(tmp_path)
        code = await setup(env)
        assert env.db.by_tg(10)["phone"] == "+9989010"
        out = await env.say(ADMIN, data=MS)
        assert "saqlandi" in text(out) and "ochiladi." not in text(out) and not text(out, 10)
        # ochilmagan testga javob o‘tmaydi
        assert "ochiq emas" in text(await env.say(10, data=ans("A", "B", "F", "x")))
        out = await env.tap(ADMIN, "d:1:1:-1")
        assert "muddatsiz" in text(out, 10)
        url = [m for m in out if getattr(m, "chat_id", 0) == 10][0].reply_markup.keyboard[0][0].web_app.url
        assert "s=4%2A2%2C6%2A1%2Cw%2A1" in url and "Mehrob" not in url
        out = await env.say(10, data=ans("A", "B", "F", " o'tkan  KUNLAR. "))
        assert "4/4" in text(out) and "Mehrob" not in text(out)
        assert "shart emas" in text(await env.say(10, data=ans("A", "A", "A", "")))
        out = await env.tap(ADMIN, "d:1:1:1")
        assert "23:59" in text(out, 11) and not text(out, 10)
        out = await env.say(11, data=ans("A", "", "C", "boshqa"))
        assert "1/4" in text(out) and "Belgilanmagan javoblar: 1" in text(out)
        assert "Diqqat" in text(out) and "keyingi" not in text(out)
        assert type(out[0]).__name__ == "SendPhoto" and env.db.attempts(1, 2)[-1]["topics"][0] == ["Fonetika", 50]     # tahlil rasmda
        assert buttons(out, 11) == ["🔁 Qayta: 1-savol <testi>"]
        # yomonroq urinish natijani tushirmaydi
        out = await env.say(11, data=ans("", "", "", ""))
        assert "Urinishlar: 25% → 0%" in text(out)
        assert env.db.best(env.db.test(1), 2)[1] == 25
        # muddat tugadi
        env.db.x("UPDATE opens SET due=?", time.time() - 5)
        k = len(env.s.sent)
        await env.app.tick()
        await env.app.tick()
        out = env.s.sent[k:]
        rep = text(out, ADMIN)
        assert rep.count("muddat tugadi") == 1 and "Qayta ishlashi kerak: <b>1</b>" in rep
        assert sum(type(m).__name__ == "SendPhoto" and m.chat_id == ADMIN for m in out) == 1
        assert "Topshirdi: <b>2/3</b>" in rep and "Sobirov Anvar" in rep and "62%" in rep
        assert "Adabiyot &amp; nazariya 0%" in rep
        assert "Eng yaxshi natijangiz 25%" in text(out, 11) and "to‘g‘ri:" not in text(out)
        assert "vaqti tugagan" in text(await env.say(11, data=ans("A", "B", "F", "Mehrob"))) and env.db.history(1, 2) == [25, 0]
        # ustoz muddatni uzaytirsa, yana ishlaydi
        out = await env.tap(ADMIN, "d:1:1:1")
        assert buttons(out, 11) == ["🔁 Qayta: 1-savol <testi>"] and not text(out, 10)
        assert "tugadi" in text(await env.say(11, data=ans("A", "B", "F", "Mehrob")))
        assert "urinishlar: 25% → 0% → 100%" in text(await env.tap(ADMIN, "r:1:1"))
        out = await env.say(11, "📊 Bilim tahlilim")
        assert [type(m).__name__ for m in out] == ["SendPhoto"] and "ishlagan testlaringizdan" in text(out)
        assert "25% → 0% → 100%" in text(await env.tap(ADMIN, "s:2"))
        await env.tap(ADMIN, "end:1:1")
        await env.say(14, f"/start {code}")
        await env.phone(14)
        assert "ochiq test yo‘q" in text(await env.say(14, "Yangi Bola"))
    run(go())


def test_all_submitted_closes_and_key_hidden(tmp_path):
    async def go():
        env = Env(tmp_path)
        code = await setup(env, "11-A", "11-B")
        await env.say(13, f"/start {code}")
        await env.phone(13)
        assert "to‘liq" in text(await env.say(13, "Ali"))
        await env.say(13, "Yangi Bola")
        env.db.x("UPDATE students SET active=0 WHERE id=3")
        await env.say(ADMIN, data=MS)
        await env.tap(ADMIN, "d:1:1:0")
        await env.tap(ADMIN, "d:1:2:-1")
        await env.say(10, data=ans("A", "B", "F", "Mehrob"))
        await env.say(11, data=ans("A", "B", "F", "Mehrob"))
        assert "hamma" not in text(await env.say(13, data=ans("B", "B", "F", "x")), ADMIN)
        assert "hamma 81% dan o‘tdi" in text(await env.say(13, data=ans("A", "B", "F", "Mehrob")), ADMIN)
    run(go())


def test_admin_guard_and_key_fix(tmp_path):
    async def go():
        env = Env(tmp_path)
        await setup(env)
        assert not env.db.tests()
        await env.say(10, data=TEST)
        await env.tap(10, "gnew")
        assert await env.say(10, B_GROUPS) == [] and not env.db.tests()
        await env.say(ADMIN, data=MS)
        await env.tap(ADMIN, "k:1")
        assert "varianti yo‘q" in text(await env.say(ADMIN, "1 F"))
        await env.say(ADMIN, "1 d")
        assert env.db.test(1)["keys"][0] == "D"
        await env.tap(ADMIN, "dd:1:1")
        assert "tushunarsiz" in text(await env.say(ADMIN, "40.12"))
        assert "gacha" in text(await env.say(ADMIN, "28.02 20:00"))
        for d in ("gl", "g:1", "gs:1", "s:1", "tl", "tg:1", "ms:1", "x:1:1", "xa:1", "xc:1", "pv:1", "t:1", "o:1:1", "r:1:1", "end:1:1", "un:1:1", "td:1", "tdd:1", "t:1", "o:1:1", "su:1", "sd:1"):
            assert await env.tap(ADMIN, d), d
        assert not env.db.tests()
    run(go())


def test_lessons_open_by_themselves(tmp_path):
    """Dars testlari ustozsiz ochiq: har darajada 81% olinsa, keyingi dars chiqadi."""
    good, bad = ("A", "B", "F", "Mehrob"), ("A", "B", "F", "x")

    async def go():
        env = Env(tmp_path)
        code = await setup(env)
        env.s.file = json.dumps([{**TEST, "title": f"{n}-dars testi", "level": lv} for n in (10, 2, 1) for lv in (1, 2)]).encode()
        m = env.msg(ADMIN).model_copy(update={"document": Document(file_id="f", file_unique_id="f", file_name="t.json")})
        out = await env.feed(Update(update_id=env.n, message=m))
        assert text(out).count("✅ Test saqlandi") == 6
        # faylda nechta dars bo‘lsa ham o‘quvchiga bitta xabar: ikki darajaning birinchi darsi
        first = ["✍️ 1-dars, 1-daraja", "✍️ 1-dars, 2-daraja"]
        assert text(out, 10).count("Yangi dars testi") == 1 and buttons(out, 10) == buttons(out, 11) == first
        out = await env.feed(Update(update_id=env.n, message=m))
        assert text(out).count("allaqachon bor") == 6 and not text(out, 10)
        ids = {(t["title"].split("-")[0], t["level"]): t["id"] for t in env.db.tests()}
        assert not env.db.all("SELECT 1 FROM opens")
        # 81% dan past: navbat siljimaydi, ikkinchi daraja va boshqa o‘quvchi bunga bog‘liq emas
        out = await env.say(10, data=ans(*bad, t=ids["1", 1]))
        assert "keyingi dars testi ochilmaydi" in text(out) and "Xato savollar: " in text(out) and "to‘g‘ri: <b>" not in text(out)
        assert buttons(out, 10) == ["🔁 Qayta: 1-dars, 1-daraja", "✍️ 1-dars, 2-daraja"]
        assert "Avval «1-dars testi, 1-daraja»" in text(await env.say(10, data=ans(*good, t=ids["2", 1])))
        out = await env.say(10, data=ans(*good, t=ids["1", 2]))
        assert "Test siz uchun tugadi" in text(out) and buttons(out, 10) == ["🔁 Qayta: 1-dars, 1-daraja", "✍️ 2-dars, 2-daraja"]
        out = await env.say(10, data=ans(*good, t=ids["1", 1]))
        assert buttons(out, 10) == ["✍️ 2-dars, 1-daraja", "✍️ 2-dars, 2-daraja"]
        assert "shart emas" in text(await env.say(10, data=ans(*good, t=ids["1", 1])))
        for n in ("2", "10"):           # 2-darsdan keyin 10-dars, alifbo bo‘yicha emas
            out = await env.say(10, data=ans(*good, t=ids[n, 2]))
        assert "2-daraja: hamma darsdan o‘tdingiz" in text(out) and buttons(out, 10) == ["✍️ 2-dars, 1-daraja"]
        assert buttons(await env.say(11, "🔄 Yangilash"), 11) == first
        # daraja belgilangan o‘quvchiga faqat o‘sha navbat
        await env.tap(ADMIN, "lvs:2")
        await env.tap(ADMIN, "lvs:2")
        await env.app.flush_levels()
        k = len(env.s.sent)
        await env.app.flush_levels(0)
        assert buttons(env.s.sent[k:], 11) == ["✍️ 1-dars, 2-daraja"]
        assert "mos emas" in text(await env.say(11, data=ans(*good, t=ids["1", 1])))
        # yangi o‘quvchi 1-darsdan boshlaydi
        await env.say(14, f"/start {code}")
        await env.phone(14)
        assert buttons(await env.say(14, "Yangi Bola"), 14) == first
        # muddat va yakunlash yo‘q, eski tugmalar hech narsani o‘zgartirmaydi
        env.db.set_open(ids["1", 1], 1, time.time() - 5)       # avvalgi tartibdan qolgan yozuv
        k = len(env.s.sent)
        await env.app.tick()
        assert not text(env.s.sent[k:]) and buttons(await env.say(14, "🔄 Yangilash"), 14) == first
        for d in (f"d:{ids['2', 1]}:1:1", f"td1:{ids['2', 1]}:1", f"dd:{ids['2', 1]}:1", f"tc:{ids['2', 1]}", f"un:{ids['1', 1]}:1"):
            out = await env.tap(ADMIN, d)
            assert "Doim ochiq" in text(out) and not text(out, 10)
        assert len(env.db.all("SELECT 1 FROM opens")) == 1
        assert "ochiq emas" in str(await env.tap(ADMIN, f"end:{ids['1', 1]}:1"))
        # ustoz natijani ko‘radi
        assert "1-dars, 1-daraja: 1/3" in str(await env.tap(ADMIN, "tb:1"))
        out = text(await env.tap(ADMIN, f"o:{ids['2', 1]}:1"))
        assert "doim ochiq" in out and "hali yubormagan:\n• Aliyev Vali" in out and "Navbati kelmaganlar:\n• Sobirov Anvar\n• Yangi Bola" in out
        rep = text(await env.tap(ADMIN, f"r:{ids['1', 1]}:1"), ADMIN)
        assert "Topshirdi: <b>1/3</b>" in rep and "Yubormaganlar (2)" in rep
        for d in ("sec:d", "sl:d:1", "mm:d:1", f"t:{ids['1', 1]}", f"l:{ids['1', 1]}:1", "tg:1"):
            assert await env.tap(ADMIN, d), d
        # hammaga o‘z testlarini yuborish: avval so‘raladi, faqat ustoz bosa oladi
        out = await env.tap(ADMIN, "sn")
        assert "3 ta o‘quvchining" in text(out) and not text(out, 10)
        assert not await env.tap(10, "sny")
        out = await env.tap(ADMIN, "sny")
        assert buttons(out, 10) == ["✍️ 2-dars, 1-daraja"] and buttons(out, 11) == ["✍️ 1-dars, 2-daraja"] and "3 ta o‘quvchiga" in text(out, ADMIN)
    run(go())


def test_student_who_joins_later_starts_from_chosen_lesson(tmp_path):
    good, bad = ("A", "B", "F", "Mehrob"), ("A", "B", "F", "x")

    async def go():
        env = Env(tmp_path)
        code = await setup(env)
        for n in (1, 2, 8, 9, 10, 11):
            for lv in (1, 2):
                await env.say(ADMIN, data={**TEST, "title": f"{n}-dars testi", "level": lv})
        ids = {(t["title"].split("-")[0], t["level"]): t["id"] for t in env.db.tests()}
        # bittasi 8-darsdan, ikkinchisi 10-darsdan; guruhdagi boshqalar o‘z joyida qoladi
        assert "'st:1:8'" in str(await env.tap(ADMIN, "ss:1"))
        out = await env.tap(ADMIN, "st:1:8")
        assert "8-darsdan boshlaydi" in str(out) and buttons(out, 10) == ["✍️ 8-dars, 1-daraja", "✍️ 8-dars, 2-daraja"] and not text(out, 11)
        assert not text(await env.tap(ADMIN, "st:1:8"), 10)     # o‘zgarmagan bo‘lsa qayta xabar yo‘q
        out = await env.tap(ADMIN, "gt:1:10")
        assert "Guruhda hozir bor" in text(out) and not text(out, 10) and env.db.student(2)["start"] == 1
        await env.say(14, f"/start {code}")
        await env.phone(14)
        assert buttons(await env.say(14, "Yangi Bola"), 14) == ["✍️ 10-dars, 1-daraja", "✍️ 10-dars, 2-daraja"]
        assert buttons(await env.say(11, "🔄 Yangilash"), 11) == ["✍️ 1-dars, 1-daraja", "✍️ 1-dars, 2-daraja"]
        # navbat shu darsdan davom etadi; oldingi darslar chiqmaydi, qarz ham, kamchilik ham emas
        assert "mos emas" in text(await env.say(14, data=ans(*good, t=ids["2", 1])))
        assert "Avval «10-dars testi, 1-daraja»" in text(await env.say(14, data=ans(*good, t=ids["11", 1])))
        assert buttons(await env.say(14, data=ans(*good, t=ids["10", 1])), 14) == ["✍️ 10-dars, 2-daraja", "✍️ 11-dars, 1-daraja"]
        assert env.db.progress(env.db.by_tg(14)) == [(1, 1, 2), (2, 0, 2)]
        page = text(await env.tap(ADMIN, f"o:{ids['2', 1]}:1"))
        assert "Yangi Bola" not in page and "Aliyev" not in page and "Karimova" in page
        assert "2-dars, 1-daraja: 0/2" in str(await env.tap(ADMIN, "tb:1"))
        assert "Yangi Bola" not in text(await env.tap(ADMIN, f"r:{ids['1', 1]}:1"))
        assert progress.student(env.db, env.db.by_tg(14), 30, env.app.cfg.tz).lessons == "1/4"
        # oldin 81% dan past ishlagan darsi boshlaydigan darsidan oldin qolsa, navbatni to‘smaydi, natijasi saqlanadi
        await env.say(11, data=ans(*bad, t=ids["1", 1]))
        out = await env.tap(ADMIN, "st:2:9")
        assert buttons(out, 11) == ["✍️ 9-dars, 1-daraja", "✍️ 9-dars, 2-daraja"] and env.db.history(ids["1", 1], 2) == [75]
        # butun guruh: alohida bosilgandagina, faqat ustoz bosa oladi
        assert not text(await env.tap(10, "gta:1:10")) and env.db.student(1)["start"] == 8
        out = await env.tap(ADMIN, "gta:1:10")
        assert {s["start"] for s in env.db.students(1)} == {10} and buttons(out, 10) == ["✍️ 10-dars, 1-daraja", "✍️ 10-dars, 2-daraja"]
        assert buttons(out, 14) == ["✍️ 10-dars, 2-daraja", "✍️ 11-dars, 1-daraja"] and "3 ta o‘quvchiga" in text(out, ADMIN)
        # orqaga qaytarsa ham bo‘ladi
        assert buttons(await env.tap(ADMIN, "st:1:1"), 10) == ["✍️ 1-dars, 1-daraja", "✍️ 1-dars, 2-daraja"]
        for d in ("gf:1", "gt:1:10", "g:1", "s:1", "ss:4"):
            assert await env.tap(ADMIN, d), d
    run(go())


def reading_test(n, kind="ilmiy", keys="ABCDA", **kw):
    return {"title": f"{n}-{kind} matn", "types": "4*5", "keys": list(keys), "topics": [[1, 2, "Perifraz"], [3, 5, "Xulosa"]],
            "body": {"nom": f"NOM <{n}>", "muallif": "", "matn": [["1", "Birinchi **qalin** qism"], ["2", "Ikkinchi"]], "lugat": "so‘z – ma’no",
                     "jadval": {"sarlavha": "J", "qatorlar": [["Yil", "2020", "2021"], ["Ulush", "1 %", "2 %"]]},
                     "savollar": [[f"Savol {i}?", ["bir", "ikki", "uch", "to‘rt"]] for i in range(1, 6)]}, **kw}


def test_new_student_starts_where_group_is(tmp_path):
    """Ustoz hech narsa tanlamaydi: guruhga keyin qo‘shilgan o‘quvchi guruh turgan darsdan boshlaydi."""
    async def go():
        env = Env(tmp_path)
        code = await setup(env, "11-A", "11-B")
        db = env.db
        env.s.file = json.dumps([{**TEST, "title": f"{n}-dars testi", "level": lv} for n in range(1, 13) for lv in (1, 2)]).encode()
        await env.feed(Update(update_id=env.n, message=env.msg(ADMIN).model_copy(update={"document": Document(file_id="f", file_unique_id="f", file_name="t.json")})))
        ids = {(g.lesson_no(t["title"]), t["level"]): t for t in db.tests()}
        day = 86400

        def solve(sid, upto, ago, lo=1):
            for n in range(lo, upto + 1):
                db.add_sub(ids[n, 1], sid, ["A", "B", "F", "Mehrob"], time.time() - ago * day)

        async def join(uid, name, c=code):
            await env.say(uid, f"/start {c}")
            await env.phone(uid)
            return await env.say(uid, name)
        db.x("UPDATE students SET joined=?", time.time() - 40 * day)
        assert db.pace(1) is None and db.newcomer(1) == 1
        # birinchi hafta: chaqqon o‘quvchi 5 ta dars ishlab qo‘ysa ham, sinfdoshi 1-darsdan boshlaydi
        solve(1, 5, 2)
        out = await join(12, "Olimov Olim")
        assert db.by_tg(12)["start"] == 1 and "✍️ 1-dars, 1-daraja" in buttons(out, 12)
        db.x("UPDATE attempts SET at=at-?", 20 * day)
        solve(2, 8, 3)
        solve(db.by_tg(12)["id"], 7, 1)
        solve(1, 8, 1, lo=6)
        assert db.pace(1) == 9 and db.newcomer(2) == 1        # navbatlar 9, 9, 8
        out = await join(13, "Yangi O‘quvchi")
        s = db.by_tg(13)
        assert s["start"] == 9 and buttons(out, 13) == ["✍️ 9-dars, 1-daraja", "✍️ 9-dars, 2-daraja"]
        # oldin ro‘yxatga kiritilgan, endi ulangan o‘quvchi ham; ustoz o‘zi tanlagani o‘zgarmaydi
        assert db.student(3)["start"] == 1
        await join(14, "Sobirov Anvar")
        assert db.by_tg(14)["id"] == 3 and db.student(3)["start"] == 9
        await env.tap(ADMIN, "ga:1")
        await env.say(ADMIN, "Tanlangan Bola\nTashlab Ketgan")
        a, b = (next(x for x in db.students(1) if x["name"] == n) for n in ("Tanlangan Bola", "Tashlab Ketgan"))
        assert a["start"] == 9
        await env.tap(ADMIN, f"st:{a['id']}:4")
        await join(15, "Tanlangan Bola")
        assert db.student(a["id"])["start"] == 4
        # uzoq vaqt ishlamaganlar guruhni orqaga tortmaydi
        await join(16, "Tashlab Ketgan")
        db.x("UPDATE students SET start=1, joined=? WHERE id IN (3,?,?,?)", time.time() - 40 * day, a["id"], b["id"], s["id"])
        assert db.pace(1) == 9
        # guruh sahifasida ko‘rinadi; orqadagi dars taklif qilinmaydi, keyinroqdagisini tanlasa bo‘ladi
        assert "Yangi o‘quvchi 9-darsdan boshlaydi" in str(await env.tap(ADMIN, "g:1"))
        out = await env.tap(ADMIN, "gf:1")
        assert "Tanlash shart emas" in text(out) and "gt:1:9" in str(out) and "gt:1:8" not in str(out)
        await env.tap(ADMIN, "gt:1:11")
        assert db.newcomer(1) == 11
        db.x("UPDATE groups SET start=1")
        # boshqa guruhdan o‘tgan o‘quvchi ham shu guruh darsidan; qaytib orqaga ketmaydi, natijalari qoladi
        await join(17, "Bobur Qodir", db.group(2)["code"])
        m = db.by_tg(17)
        solve(m["id"], 3, 0)
        assert m["start"] == 1
        await env.tap(ADMIN, f"sg:{m['id']}:1")
        assert db.student(m["id"])["start"] == 9 and db.passed(ids[3, 1], m["id"])
        await env.tap(ADMIN, f"sg:{m['id']}:2")
        assert db.student(m["id"])["start"] == 9
        # hammasi hamma darsni tugatgan bo‘lsa, oxirgi dars
        for x in db.students(1):
            solve(x["id"], 12, 0)
        assert db.pace(1) == 12
        # yaqinda chiqarilib qaytgan o‘quvchining navbati o‘zgarmaydi, uzoq yurgani guruhga yetkaziladi
        db.remove(2)
        db.x("UPDATE students SET start=1 WHERE id=2")
        await join(11, "Karimova Malika")
        assert db.student(2)["start"] == 1
        db.remove(2)
        db.x("UPDATE attempts SET at=at-? WHERE student_id=2", 60 * day)
        await join(11, "Karimova Malika")
        assert db.student(2)["start"] == 12
    run(go())


def test_reading_texts(tmp_path, monkeypatch):
    """Matnlar: doim ochiq, har turi o‘z navbatida; 5 tadan 4 ta to‘g‘ri bo‘lsa, keyingisi chiqadi."""
    monkeypatch.setattr(g, "RETRY_WAIT", 3600)

    async def go():
        env = Env(tmp_path)
        await setup(env)
        plain = lambda ms, uid: [b.text for r in [m for m in ms if getattr(m, "chat_id", 0) == uid][-1].reply_markup.keyboard for b in r]  # noqa: E731
        inline = lambda ms: [m for m in ms if getattr(m, "reply_markup", None) and m.reply_markup.inline_keyboard][-1].reply_markup.inline_keyboard  # noqa: E731
        await env.say(ADMIN, data=TEST)

        async def upload(items):
            env.s.file = json.dumps(items).encode()
            m = env.msg(ADMIN).model_copy(update={"document": Document(file_id="f", file_unique_id="f", file_name="t.json")})
            return await env.feed(Update(update_id=env.n, message=m))

        items = [reading_test(n, k) for k in ("ilmiy", "badiiy") for n in (1, 2, 10)]
        out = await upload([*items, reading_test(3, keys="ABC"), reading_test(3, body={**items[0]["body"], "savollar": []})])
        assert "<b>6</b> ta matn" in text(out) and "Qo‘shilmadi: 2" in text(out) and text(out, ADMIN).count("Qo‘shildi") == 1
        assert text(out, 10).count("Yangi matn") == 1 and plain(out, 10)[1:3] == ["📖 1-ilmiy matn", "📖 1-badiiy matn"]
        ids = {t["title"]: t["id"] for t in env.db.tests()}
        i1, i2, b1 = ids["1-ilmiy matn"], ids["2-ilmiy matn"], ids["1-badiiy matn"]
        # matn, jadval, lug‘at, savollar va javob tugmalari; kalit hech qayerda yo‘q
        out = await env.say(10, "📖 1-ilmiy matn")
        assert "NOM &lt;1&gt;" in text(out) and "<b>qalin</b>" in text(out) and "Ulush</b>: 2020 – 1 %; 2021 – 2 %" in text(out)
        assert "Savol 5?" in text(out) and "Lug‘at" in text(out) and [len(r) for r in inline(out)] == [4] * 5 + [1]
        assert "Belgilanmagan savol: 1, 2" in str(await env.tap(10, f"qs:{i1}")) and not env.db.sub(i1, 1)
        # navbati kelmagan matn tugmasi va savoli ishlamaydi
        assert "Savol" not in text(await env.say(10, "📖 2-ilmiy matn")) and "Avval «1-ilmiy matn»" in str(await env.tap(10, f"qa:{i2}:1:A"))
        # 3/5: o‘tmadi, bir soat kutadi, xato raqami aytiladi, kalit aytilmaydi
        for i, l in enumerate("ABCBB", 1):
            out = await env.tap(10, f"qa:{i1}:{i}:{l}")
        assert inline(out)[0][0].text == "✅ 1A" and inline(out)[-1][0].text == "📨 Yuborish (5/5)"
        out = await env.tap(10, f"qs:{i1}")
        assert "3/5 to‘g‘ri" in text(out) and "kamida 4 ta" in text(out) and "Xato savollar: " in text(out) and "to‘g‘ri: <b>" not in text(out)
        assert plain(out, 10)[1:3] == ["🔁 1-ilmiy matn", "📖 1-badiiy matn"]
        out = await env.say(10, "🔁 1-ilmiy matn")
        assert "Birinchi" in text(out) and "dan keyin ochiladi" in text(out) and not [m for m in out if getattr(m.reply_markup, "inline_keyboard", None)]
        for i, l in enumerate("ABCDB", 1):
            await env.tap(10, f"qa:{i1}:{i}:{l}")
        assert "dan keyin ochiladi" in str(await env.tap(10, f"qs:{i1}")) and env.db.history(i1, 1) == [60]
        env.db.x("UPDATE attempts SET at=at-3700")
        out = await env.tap(10, f"qs:{i1}")
        assert "4/5 to‘g‘ri" in text(out) and "Xato savollar: 5" in text(out) and plain(out, 10)[1:3] == ["📖 1-badiiy matn", "📖 2-ilmiy matn"]
        assert "o‘tgansiz" in str(await env.tap(10, f"qs:{i1}")) and env.db.history(i1, 1) == [60, 80]
        # ikkinchi tur va boshqa o‘quvchi alohida; dars testi ham o‘z navbatida
        for i, l in enumerate("ABCDA", 1):
            await env.tap(10, f"qa:{b1}:{i}:{l}")
        assert plain(await env.tap(10, f"qs:{b1}"), 10)[1:3] == ["📖 2-ilmiy matn", "📖 2-badiiy matn"]
        assert plain(await env.say(11, "🔄 Yangilash"), 11)[1:3] == ["📖 1-ilmiy matn", "📖 1-badiiy matn"]
        assert "o‘qilmadi" in text(await env.say(10, data=ans("A", "B", "C", "D", t=i2))) and not env.db.sub(i2, 1)
        assert "tugadi" in text(await env.say(10, data=ans("A", "B", "F", "Mehrob", t=1)))
        # ustoz: bo‘lim, natijalar, sinab ko‘rish (saqlanmaydi), muddat qo‘yilmaydi
        out = await env.tap(ADMIN, "sec:m")
        assert "Ilmiy matnlar (3)" in str(out) and "1-ilmiy matn: 1 kishi" in str(await env.tap(ADMIN, "sl:m:0"))
        assert "Aliyev Vali: ilmiy matn 1/3, badiiy matn 1/3" in text(await env.tap(ADMIN, "tm:1"))
        assert "80% dan o‘tdi: 1" in text(await env.tap(ADMIN, f"o:{i1}:1"))
        # ustoz o‘zi o‘quvchi sifatida yozilgan bo‘lsa ham, navbatidagi va boshqa matnni bemalol sinaydi
        for me in (0, env.db.add_student(1, "Ustoz Sinov", ADMIN, phone="+1")):
            for tid in (i2, i1):
                out = await env.tap(ADMIN, f"pv:{tid}")
                assert "Savol 1?" in text(out)
                for i, row in enumerate(inline(out)[:5], 1):
                    out = await env.tap(ADMIN, row[0].callback_data)
                    assert inline(out)[i - 1][0].text == f"✅ {i}A" and f"({i}/5)" in inline(out)[-1][0].text
                assert "saqlanmadi. To‘g‘ri: 2/5" in text(await env.tap(ADMIN, inline(out)[-1][0].callback_data))
            assert not env.db.one("SELECT 1 FROM subs WHERE test_id=? OR student_id=?", i2, me)
        env.db.remove(me)
        assert "ochiq" not in str(await env.tap(10, f"qa:{b1}:1:A:s")) and not env.db.get(f"q:s10:{b1}")      # o‘quvchi sinov yo‘lidan kira olmaydi
        assert "Doim ochiq" in text(await env.tap(ADMIN, f"d:{i2}:1:1")) and not env.db.all("SELECT 1 FROM opens")
        # hisobot: har turi bitta qator, mavzular foizi hisobga kiradi
        s = progress.student(env.db, env.db.by_tg(10), 30, env.app.cfg.tz)
        assert [(i.title, i.pct) for i in s.items] == [("1-dars <testi>", 100), ("Ilmiy matnlar", 80), ("Badiiy matnlar", 100)] and s.texts[0] == ("ilmiy matn", 1, 3)
        assert "ilmiy matn <b>1/3</b>" in [x.caption for x in await env.tap(ADMIN, "rs:1:30") if type(x).__name__ == "SendPhoto"][0]
        assert "matn" not in str(await env.tap(ADMIN, "rt:1")) and "matn" not in text(await env.say(10, "📊 Bilim tahlilim"))
        # tuzatilgan faylni qayta yuborsa, matn yangilanadi, natijalar saqlanadi va qayta hisoblanadi
        out = await upload([reading_test(1, keys="ABCDB")])
        assert "Yangilandi: <b>1</b>" in text(out) and not text(out, 10) and env.db.history(i1, 1) == [80, 100]
        for d in (f"t:{i1}", f"k:{i1}", f"td:{i2}", f"tdd:{i2}", "sl:m:7", "mm:m:0", "tg:1", "s:1", "ru:1", "rg:1:30"):
            assert await env.tap(ADMIN, d), d
        await env.tap(ADMIN, "sny")
    run(go())


def test_long_text_list_has_pages(tmp_path):
    """100 ta g‘azalning hammasi ustoz ro‘yxatida ko‘rinadi, orqaga qaytganda o‘sha sahifa ochiladi."""
    async def go():
        env = Env(tmp_path)
        await setup(env)
        body = {"nom": "Navoiy", "muallif": "", "matn": [["1", "a\nb"]], "jadval": None, "lugat": "", "savollar": [["Savol", ["a", "b", "c", "d"]]] * 5}
        for n in range(1, 105):
            env.db.add_test(f"{n}-g‘azal", ["4"] * 5, ["A"] * 5, [], body=body)
        assert "(104)" in str(await env.tap(ADMIN, "sec:m"))
        seen = set()
        for page in range(3):
            kb = [b for r in (await env.tap(ADMIN, f"sl:m:0:{page}"))[-1].reply_markup.inline_keyboard for b in r]
            assert len(kb) <= 60 and [b.text.lstrip("• ") for b in kb[:3]] == ["1–50", "51–100", "101–104"]
            seen |= {b.callback_data for b in kb if b.callback_data.startswith("t:")}
        assert len(seen) == 104
        tid = next(t["id"] for t in env.db.tests() if t["title"] == "97-g‘azal")
        assert "sl:m:0:1" in str(await env.tap(ADMIN, f"t:{tid}"))
        assert "1-g‘azal" in str(await env.tap(ADMIN, "sl:m:0")) and "104-g‘azal" in str(await env.tap(ADMIN, "sl:m:0:9"))
    run(go())


def test_group_told_when_all_passed_lesson(tmp_path):
    async def go():
        env = Env(tmp_path)
        await setup(env)
        env.db.x("UPDATE students SET active=0 WHERE id=3")
        await env.say(ADMIN, data=TEST)
        out = await env.say(10, data=ans("A", "B", "F", "Mehrob"))
        assert "hamma darsdan o‘tdingiz" in text(out) and not text(out, ADMIN)
        out = await env.say(11, data=ans("A", "B", "F", "Mehrob"))
        assert "hamma 81% dan o‘tdi" in text(out, ADMIN) and "r:1:1" in str(out)
        await env.say(ADMIN, data={**TEST, "title": "2-dars", "types": "4*10", "keys": ["A"] * 10, "topics": []})
        out = await env.say(10, data=ans(*"A" * 9, "B", t=2))
        assert "90%" in text(out) and "Xato savollar: 10" in text(out)      # o‘tgach, xato raqamlari aytiladi
    run(go())


def test_seed_and_free_choice(tmp_path, monkeypatch):
    from cryptography.fernet import Fernet
    from bot import seed
    key = Fernet.generate_key()
    d = tmp_path / "testlar"
    d.mkdir()
    monkeypatch.setattr(seed, "DIR", d)
    lesson = [{**TEST, "title": "1-dars testi", "level": 1},
              {"title": "1-dars testi", "level": 2, "types": "w*1,p*1", "keys": ["bir", "ikki", "uch"], "topics": [[1, 2, "M"]]}]
    (d / "1.enc").write_bytes(Fernet(key).encrypt(json.dumps(lesson).encode()))
    both = ["✍️ 1-dars, 1-daraja", "✍️ 1-dars, 2-daraja"]

    async def go():
        env = Env(tmp_path)
        assert seed.load(env.app) == [] and "/kalit" in text(await env.say(ADMIN, "/start"))
        await env.say(10, f"/kalit {key.decode()}")
        assert seed.waiting(env.app)
        assert "mos kelmadi" in text(await env.say(ADMIN, "/kalit xato"))
        out = await env.say(ADMIN, f"/kalit {key.decode()}")
        assert "Tayyor: 1-dars." in text(out) and "t.me/dars_bot?start=" in text(out)
        assert buttons(out, ADMIN) == both + ["➕ Yangi test"]
        assert out[-1].reply_markup.keyboard[0][1].text == both[1]        # ikkala daraja bir qatorda
        # ustoz sinovi saqlanmaydi
        out = await env.say(ADMIN, data=ans("bir", "IKKI", "x", t=2))
        assert "1,5/2" in text(out) and "2b. siz: X, to‘g‘ri: <b>UCH</b>" in text(out)
        assert not env.db.one("SELECT 1 FROM subs")
        code = env.db.groups()[0]["code"]
        # ustoz o‘z havolasini bosib, keyin menyuni bossa, menyu ism deb olinmaydi
        await env.say(ADMIN, f"/start {code}")
        assert "Qaysi bo‘limdagi" in text(await env.say(ADMIN, "⏰ Muddat va natijalar")) and not env.db.by_tg(ADMIN)
        assert "Qaysi bo‘limdagi" in text(await env.say(ADMIN, B_TESTS))
        assert "Mening guruhim" in text(await env.say(ADMIN, B_GROUPS)) and not env.db.by_tg(ADMIN)
        assert "Server yuklamasi" in text(await env.say(ADMIN, "/holat"))
        for uid in (10, 11, 12):
            await env.say(uid, f"/start {code}")
            await env.phone(uid)
            assert buttons(await env.say(uid, f"Familiya Ism{uid}"), uid) == both
        await env.say(11, data=ans("A", "B", "F", "x", t=1))
        rep = text(await env.tap(ADMIN, "r:1:1"), ADMIN)
        assert "Topshirdi: <b>1/3</b>" in rep and "Yubormaganlar (2)" in rep and "Ism12" in rep
        # qayta ishga tushish: takror qo‘shilmaydi; kalit tuzatilsa yangilanadi; o‘chirilgan test qaytmaydi
        assert seed.load(env.app) == [] and len(env.db.tests()) == 2
        lesson[0]["keys"] = ["C", *TEST["keys"][1:]]
        (d / "1.enc").write_bytes(Fernet(key).encrypt(json.dumps(lesson).encode()))
        assert seed.load(env.app) == ["1-dars testi, 1-daraja"] and env.db.test(1)["keys"][0] == "C"
        await env.tap(ADMIN, "tdd:2")
        assert seed.load(env.app) == [] and len(env.db.tests()) == 1
        await env.tap(ADMIN, "gnew")
        await env.say(ADMIN, "Ikkinchi")
        # repoga yangi dars qo‘shildi: bor hammasidan o‘tgan o‘quvchiga xabar boradi, 1-darsda turganga yo‘q
        await env.say(10, data=ans("C", "B", "F", "Mehrob", t=1))
        (d / "2.enc").write_bytes(Fernet(key).encrypt(json.dumps([{**lesson[0], "title": "2-dars testi"}]).encode()))
        k = len(env.s.sent)
        assert seed.load(env.app) == ["2-dars testi, 1-daraja"]
        await asyncio.gather(*list(env.app.tasks))
        assert "Yangi dars testi" in text(env.s.sent[k:], 10) and not text(env.s.sent[k:], 11)
    run(go())


def test_given_tests_do_not_block_each_other(tmp_path):
    """MS namunasi: bir nechta test birga ochiladi, biridan past olish boshqasini va darslarni to‘smaydi."""
    good, bad = ("A", "B", "F", "Mehrob"), ("A", "B", "F", "x")

    async def go():
        env = Env(tmp_path)
        await setup(env, "11-A", "11-B")
        for nm in ("1-dars testi", "2-savol testi", "1-savol testi", "Moslashtirish", "Sinonimlar"):
            await env.say(ADMIN, data={**TEST, "title": nm})
        ids = {t["title"].split(" ")[0]: t["id"] for t in env.db.tests()}
        out = await env.tap(ADMIN, "tg:1")
        rows = [r[0].text for r in out[-1].reply_markup.inline_keyboard]
        assert rows[:3] == ["📘 Dars testlari natijalari", "▫️ 1-savol: ochilmagan", "▫️ 2-savol: ochilmagan"]
        for nm in ("1-savol", "2-savol", "Moslashtirish", "Sinonimlar"):
            out = await env.tap(ADMIN, f"d:{ids[nm]}:1:1")
        assert buttons(out, 10) == ["✍️ 1-dars testi", "✍️ 1-savol testi", "✍️ 2-savol testi", "✍️ Moslashtirish", "✍️ Sinonimlar"]
        await env.say(10, data=ans(*bad, t=ids["1-savol"]))
        out = await env.say(10, data=ans(*bad, t=ids["Moslashtirish"]))
        assert buttons(out, 10) == ["✍️ 1-dars testi", "🔁 Qayta: 1-savol testi", "✍️ 2-savol testi", "🔁 Qayta: Moslashtirish", "✍️ Sinonimlar"]
        assert "tugadi" in text(await env.say(10, data=ans(*good, t=ids["Sinonimlar"])))
        assert "4/4" in text(await env.say(10, data=ans(*good, t=ids["2-savol"])))
        # topshirmagan test muddatdan keyin yopiladi va hech narsani to‘smaydi
        out = await env.tap(ADMIN, f"end:{ids['1-savol']}:1")
        assert "siz topshirmadingiz" in text(out, 11) and buttons(out, 11)[:2] == ["✍️ 1-dars testi", "✍️ 2-savol testi"]
        # adashib ochilgan test qaytarib olinadi
        await env.tap(ADMIN, f"un:{ids['2-savol']}:1")
        assert [o["title"] for o in env.db.agenda(env.db.by_tg(11), time.time())] == ["1-dars testi", "Moslashtirish", "Sinonimlar"]
        for d in ("ms:1", "x:1:1", "xd:1:1", "xc:1"):       # avvalgi menyudan qolgan tugmalar
            assert "eskirgan" in str(await env.tap(ADMIN, d))
        assert "+99890" in text(await env.tap(ADMIN, "s:1"))
    run(go())


def test_section_test_due_group(tmp_path):
    """Ustoz ochadigan testlar: bo‘lim → test → muddat → guruh."""
    async def go():
        env = Env(tmp_path)
        await setup(env, "11-A", "11-B", "11-V")
        env.db.add_student(2, "Olimov Olim", 20, phone="+1")
        kb = lambda ms: [(b.text, b.callback_data) for m in ms if getattr(m, "reply_markup", None) and m.reply_markup.inline_keyboard for r in m.reply_markup.inline_keyboard for b in r]  # noqa: E731
        find = lambda ms, s: next(d for t, d in kb(ms) if s in t)  # noqa: E731
        for n in (10, 2):
            for lv in (1, 2):
                await env.say(ADMIN, data={**TEST, "title": f"{n}-dars testi", "level": lv})
        for n in (1, 2):
            await env.say(ADMIN, data={**TEST, "title": f"{n}-savol testi"})
        await env.say(ADMIN, data={"k": "test", "title": "Moslashtirish", "types": "m*2", "keys": list("ABCDEF"), "topics": []})
        await env.say(ADMIN, data=EXAM)
        out = await env.say(ADMIN, B_TESTS)
        assert [t for t, _ in kb(out)] == ["📘 Dars testlari (4)", "📖 Matnlar (0)", "🎓 Milliy sertifikat testi (1)", "🧩 MS test namunasi (3)"]
        out = await env.tap(ADMIN, "sec:d")
        assert [t for t, _ in kb(out)][:2] == ["1-daraja", "2-daraja"]
        out = await env.tap(ADMIN, find(out, "2-daraja"))
        assert [t for t, _ in kb(out)][:2] == ["▫️ 2-dars: 0 kishi o‘tdi", "▫️ 10-dars: 0 kishi o‘tdi"]
        out = await env.tap(ADMIN, find(out, "2-dars"))
        assert "2-dars testi, 2-daraja" in text(out) and not [t for t, _ in kb(out) if "23:59" in t]
        out = await env.tap(ADMIN, find(await env.tap(ADMIN, "sec:n"), "2-savol"))
        tid = next(t["id"] for t in env.db.tests() if t["title"] == "2-savol testi")
        out = await env.tap(ADMIN, find(out, "Ertaga"))
        assert "Ochiladigan test" in text(out) and not [d for t, d in kb(out) if "Ochish" in t] and not env.db.all("SELECT 1 FROM opens")
        out = await env.tap(ADMIN, find(out, "11-B"))
        old = find(out, "Ochish (1")
        out = await env.tap(ADMIN, old)
        assert [tuple(o)[:2] for o in env.db.all("SELECT * FROM opens")] == [(tid, 2)]
        assert "2-savol" in text(out, 20) and not text(out, 10) and "11-B" in text(out)
        # ishlatilgan yoki eski xabardagi tugma hech narsa ochmaydi
        assert "eskirgan" in str(await env.tap(ADMIN, old)) and len(env.db.all("SELECT 1 FROM opens")) == 1
        # test sahifasidan guruh natijasi; ochiq holat guruh tanlashda ham ko‘rinadi
        out = await env.tap(ADMIN, f"t:{tid}")
        assert find(out, "📊 11-B") == f"o:{tid}:2"
        assert "11-B (" in str(kb(await env.tap(ADMIN, f"td1:{tid}:0")))
        # MS namunasi: bir nechtasi birdan, boshqa sana, hamma guruhga
        out = await env.tap(ADMIN, "sec:n")
        out = await env.tap(ADMIN, find(out, "Bir nechtasini"))
        assert not [t for t, _ in kb(out) if "Ertaga" in t]
        for nm in ("1-savol", "Moslashtirish"):
            out = await env.tap(ADMIN, find(out, nm))
        await env.tap(ADMIN, find(out, "Boshqa sana"))
        out = await env.say(ADMIN, "28.02 20:00")
        assert "28.02" in text(out) and "Moslashtirish" in text(out)
        out = await env.tap(ADMIN, find(out, "Hamma guruhni"))
        out = await env.tap(ADMIN, find(out, "Ochish (3"))
        assert len(env.db.all("SELECT 1 FROM opens")) == 7 and text(out, 10).count("Test ochildi") == 1
        # sertifikat: javoblar kiritilgach, muddat bosilsa hamma guruhga ochiladi
        out = await env.tap(ADMIN, "sec:e")
        out = await env.tap(ADMIN, find(await env.tap(ADMIN, find(out, "Sertifikat 1")), "Ertaga"))
        assert all("Sertifikat 1" in text(out, u) for u in (10, 11, 20))
        for d in ("sec:x", "sl:n:0", "sl:d:0", "mm:d:1", "md:d:1:1", "mc:d:1", "md:n:0:1", "tdd:1", "td1:1:1", "pg:1:1", "pa:1", "g:1", "tg:1"):
            assert await env.tap(ADMIN, d), d
        assert not text(await env.tap(10, "sec:d"))     # o‘quvchiga ustoz bo‘limi ochilmaydi
    run(go())


def test_key_fix_recounts_every_attempt(tmp_path):
    async def go():
        env = Env(tmp_path)
        await setup(env)
        await env.say(ADMIN, data={**MS, "keys": ["B", "B", "F", "Mehrob"]})      # 1-savol kaliti xato
        await env.tap(ADMIN, "d:1:1:1")
        await env.say(10, data=ans("A", "B", "F", "Mehrob"))       # aslida 100%, xato kalitda 75%
        await env.say(10, data=ans("B", "B", "F", "x"))            # xato kalitda 75%: teng, oxirgisi saqlanadi
        await env.say(11, data=ans("C", "B", "F", "x"))
        assert env.db.history(1, 1) == [75, 75] and not env.db.passed(env.db.test(1), 1)
        await env.tap(ADMIN, "k:1")
        assert "1 ta o‘quvchining" in text(await env.say(ADMIN, "1 A"))
        assert env.db.history(1, 1) == [100, 50] and env.db.best(env.db.test(1), 1)[1] == 100 and env.db.history(1, 2) == [50]
        assert env.db.attempts(1, 1)[0]["topics"][0] == ["Fonetika", 100]
        await env.tap(ADMIN, "k:1")
        assert "o‘zgarmadi" in text(await env.say(ADMIN, "1 A"))
        assert "shart emas" in text(await env.say(10, data=ans("A", "B", "F", "Mehrob")))
    run(go())


def test_attempts_without_answers_are_kept(tmp_path):
    """Yangilanishdan oldingi urinishlar: eng yaxshisiga javob yoziladi, qolganlari foizini saqlaydi."""
    db = DB(tmp_path / "o.db")
    gid = db.add_group("G")
    sid, tid = db.add_student(gid, "A B", 5), db.add_test("1-dars", ["4", "4"], ["B", "B"], [])
    t = db.test(tid)
    db.add_sub(t, sid, ["A", "A"], 1)
    db.add_sub(t, sid, ["A", "B"], 2)
    db.x("UPDATE attempts SET answers=NULL")
    db.x("PRAGMA user_version=1")
    db.c.close()
    db = DB(tmp_path / "o.db")
    assert [a["answers"] for a in db.attempts(tid, sid)] == [None, '["A", "B"]']
    assert db.set_keys(tid, ["A", "B"]) == 1 and db.history(tid, sid) == [0, 100]


def test_remove_asks_and_results_return(tmp_path):
    async def go():
        env = Env(tmp_path)
        code = await setup(env, "11-A", "11-B")
        await env.say(ADMIN, data=MS)
        await env.tap(ADMIN, "d:1:1:1")
        await env.say(10, data=ans("A", "B", "F", "Mehrob"))
        assert "chiqarilsinmi" in text(await env.tap(ADMIN, "sd:1")) and env.db.by_tg(10)
        await env.tap(10, "sdd:1")
        assert env.db.by_tg(10)         # o‘quvchi o‘zi bosa olmaydi
        out = await env.tap(ADMIN, "sdd:1")
        assert "saqlab qo‘yildi" in text(out) and not env.db.by_tg(10)
        assert "ro‘yxatdan o‘ting" in text(await env.say(10, data=ans("A", "B", "F", "x")))
        # adashib chiqarilgan bo‘lsa, bir bosishda qaytadi
        assert "yana guruhdasiz" in text(await env.tap(ADMIN, "sr:1"), 10) and env.db.by_tg(10)["id"] == 1
        await env.tap(ADMIN, "sr:1")
        # o‘zi qayta ro‘yxatdan o‘tsa ham (boshqa guruhga, ismi boshqacha yozilsa ham), natijalari tiklanadi
        await env.tap(ADMIN, "sdd:1")
        await env.tap(ADMIN, "ga:2")
        await env.say(ADMIN, "Vali Aliyev")
        await env.say(10, f"/start {env.db.group(2)['code']}")
        await env.phone(10)
        await env.say(10, "Aliyev Vali")
        st = env.db.by_tg(10)
        assert (st["id"], st["group_id"]) == (1, 2) and env.db.history(1, 1) == [100] and len(env.db.students(2)) == 1
        # «Telegramdan uzish» avvalgidek
        await env.tap(ADMIN, "su:2")
        assert env.db.student(2)["active"] and not env.db.by_tg(11) and code
    run(go())


def test_daily_backup(tmp_path):
    async def go():
        env = Env(tmp_path)
        await setup(env)
        env.db.put("backup_day", "2000-01-01")
        k = len(env.s.sent)
        assert await env.app.backup(force=True)
        docs = [m for m in env.s.sent[k:] if type(m).__name__ == "SendDocument"]
        assert [m.chat_id for m in docs] == [ADMIN]         # faqat ustozga
        assert not await env.app.backup()                   # shu kuni ikkinchi marta emas
        f = next((tmp_path / "zaxira").glob("dars-*.db"))
        copy = DB(f)                                        # nusxadan bot to‘liq ishlay oladi
        assert [x["name"] for x in copy.students(1)] == [x["name"] for x in env.db.students(1)]
        copy.c.close()
        for i in range(1, 20):
            (tmp_path / "zaxira" / f"dars-2020-01-{i:02}.db").write_bytes(b"x")
        await env.app.backup(force=True)
        assert len(list((tmp_path / "zaxira").glob("dars-*.db"))) == 14 and f.exists()
        assert not [m for m in await env.say(10, "/zaxira") if type(m).__name__ == "SendDocument"]
    run(go())





def test_exam_answer_sent_in_time_but_late(tmp_path):
    async def go():
        env = Env(tmp_path)
        await setup(env)
        await env.say(ADMIN, data=EXAM)
        await env.tap(ADMIN, "ea:1:1")
        for uid, n in ((10, 20),):
            await env.say(uid, data=exam_ans(n))
        env.db.add_student(1, "Olimov Olim", 20, phone="+1")
        await env.say(20, data=exam_ans(40))
        now = dt.datetime.now(dt.timezone.utc)
        env.db.x("UPDATE opens SET due=?", time.time() - 30)
        await env.app.tick()
        # muddatdan keyin yuborilgani o‘tmaydi
        assert "tugagan" in text(await env.say(11, data=exam_ans(30), date=now - dt.timedelta(seconds=10))) and not env.db.sub(1, 2)
        # muddatdan oldin yuborilib, kechikib yetgani qabul qilinadi
        out = await env.say(11, data=exam_ans(30), date=now - dt.timedelta(seconds=60))
        assert "qabul qilindi" in text(out) and "30/49" in text(out) and env.db.sub(1, 2)
        assert "bir marta" in text(await env.say(11, data=exam_ans(49), date=now - dt.timedelta(seconds=60)))
        k = len(env.s.sent)
        await env.app.tick()
        assert not text(env.s.sent[k:], 11)      # bir daqiqa kutib, hammasini birga hisoblaydi
        await env.app.flush_late(0)
        out = env.s.sent[k:]
        assert "kechikib yetgan" in text(out, ADMIN) and "Karimova Malika" in text(out, ADMIN) and "3/4" in text(out, ADMIN)
        assert "Sertifikat balli" in text(out, 11) and "2/3" in text(out, 11) and not text(out, 10)
        k = len(env.s.sent)
        await env.app.flush_late(0)
        assert len(env.s.sent) == k
    run(go())


def test_pass_mark():
    t = {"types": ["4"] * 100, "keys": ["A"] * 100, "topics": []}
    r = lambda n: g.result(t, ["A"] * n + ["B"] * (100 - n))  # noqa: E731
    assert g.PASS == 81 and r(81) >= g.PASS > r(80)
    t30 = {"types": ["4"] * 30, "keys": ["A"] * 30, "topics": []}
    assert g.result(t30, ["A"] * 25 + ["B"] * 5) >= g.PASS > g.result(t30, ["A"] * 24 + ["B"] * 6)


def test_retry_waits_an_hour(tmp_path, monkeypatch):
    async def go():
        monkeypatch.setattr(g, "RETRY_WAIT", 3600)
        env = Env(tmp_path)
        await setup(env)
        await env.say(ADMIN, data=MS)
        await env.tap(ADMIN, "d:1:1:1")
        url = lambda ms: [m for m in ms if getattr(m, "chat_id", 0) == 10][-1].reply_markup.keyboard[0][0].web_app.url  # noqa: E731
        now = dt.datetime.now(dt.timezone.utc)
        out = await env.say(10, data=ans("A", "A", "B", "x"))
        assert "dan keyin pastdagi" in text(out) and "&r=" in url(out)
        out = await env.say(10, data=ans("A", "B", "F", "Mehrob"))
        assert "hisoblanmadi" in text(out) and env.db.history(1, 1) == [25] and env.db.sub(1, 1)["tries"] == 1
        assert "dan keyin qayta yuborasiz" in text(await env.say(10, "🔄 Yangilash"))
        assert "1/4" in text(await env.say(11, data=ans("A", "A", "B", "x")))       # boshqaga ta’sir qilmaydi
        env.db.x("UPDATE attempts SET at=at-3601")
        out = await env.say(10, data=ans("A", "B", "F", "x"), date=now + dt.timedelta(seconds=30))
        assert env.db.history(1, 1) == [25, 75] and "&r=" in url(out)
        env.db.x("UPDATE attempts SET at=at-3700")
        out = await env.say(10, "🔄 Yangilash")
        assert "&r=" not in url(out) and "qayta ishlang" in text(out)
        assert "tugadi" in text(await env.say(10, data=ans("A", "B", "F", "Mehrob")))
        # muddat 1 soat ichida tugasa, buni to‘g‘ri aytadi
        env.db.x("UPDATE opens SET due=?", time.time() + 1800)
        assert "qayta ishlashga vaqt qolmadi" in text(await env.say(11, data=ans("A", "A", "B", "x")))
        assert "vaqti qolmadi" in text(await env.say(11, "🔄 Yangilash"))
        assert "vaqt qolmadi" in text(await env.say(11, data=ans("A", "B", "F", "Mehrob"))) and env.db.passed(env.db.test(1), 2) is False
        out = await env.say(ADMIN, data=ans("A", "B", "F", "x"))        # ustoz sinovida kutish yo‘q
        assert "sinov" in text(out) and "sinov" in text(await env.say(ADMIN, data=ans("A", "B", "F", "x")))
    run(go())


def test_report_section_for_parents(tmp_path):

    async def go():
        env = Env(tmp_path)
        await setup(env, "11-A", "11-B")
        for n in (1, 2, 3):
            await env.say(ADMIN, data={**TEST, "title": f"{n}-dars testi"})
        await env.say(ADMIN, data=EXAM)
        await env.tap(ADMIN, "ea:4:1")
        await env.say(ADMIN, data=MS)
        await env.tap(ADMIN, "d:5:1:1")
        await env.say(10, data=ans("A", "A", "B", "x", t=1))
        await env.say(10, data=ans("A", "B", "F", "Mehrob", t=1))
        await env.say(10, data=ans("A", "A", "B", "x", t=2))
        for uid, n in ((10, 40), (11, 20)):
            await env.say(uid, data=exam_ans(n, t=4))
        s = progress.student(env.db, env.db.by_tg(10), 30, env.app.cfg.tz)
        assert [(i.title, i.state) for i in s.items] == [("1-dars", "ok"), ("2-dars", "redo"), ("Sertifikat 1", "exam")]     # topshirilmagan, muddati tugamagan test hali kamchilik emas
        env.db.x("UPDATE students SET joined=0")
        env.db.x("UPDATE opens SET due=?", time.time() - 5)
        await env.app.tick()
        s = progress.student(env.db, env.db.by_tg(10), 30, env.app.cfg.tz)
        assert [i.state for i in s.items] == ["ok", "redo", "exam", "missed"] and s.road == [(0, 1, 3)] and "ball" in s.items[2].ball and s.items[0].history == [25, 100]
        m = progress.student(env.db, env.db.by_tg(11), 7, env.app.cfg.tz)
        assert [i.state for i in m.items] == ["exam", "missed"] and m.lessons == "0/3"
        # menyu → guruh → o‘quvchi varaqasi: faqat o‘zining ismi
        assert "Guruhni tanlang" in text(await env.say(ADMIN, B_REPORT))
        assert "👤 Aliyev Vali" in str(await env.tap(ADMIN, "rp:1:7"))
        out = await env.tap(ADMIN, "rs:1:30")
        cap = [x.caption for x in out if type(x).__name__ == "SendPhoto"]
        assert len(cap) == 1 and "Aliyev Vali" in cap[0] and "Topshirdi: <b>3/4</b>" in cap[0] and "<b>1/3</b> tasidan o‘tgan" in cap[0] and "Karimova" not in cap[0]
        assert not [x for x in out if getattr(x, "chat_id", None) not in (None, ADMIN)]       # hech kimga o‘zi yubormaydi
        out = await env.tap(ADMIN, "ra:1:0")
        assert sum(type(x).__name__ == "SendPhoto" for x in out) == 3 and "3 ta o‘quvchining" in text(out)
        out = await env.tap(ADMIN, "rg:1:30")
        assert "umumiy statistika" in text(out) and "Sobirov Anvar" in text(out) and sum(type(x).__name__ == "SendPhoto" for x in out) == 1
        # bitta test bo‘yicha: guruhda ham, o‘quvchida ham
        out = await env.tap(ADMIN, "ru:1")
        assert "1-dars: 100%" in str(out) and "1-savol <testi>: topshirmagan" in str(out) and "rs:1:7" in str(out)
        cap = [x.caption for x in await env.tap(ADMIN, "ry:1:2") if type(x).__name__ == "SendPhoto"]
        assert len(cap) == 1 and "2-dars" in cap[0] and "Natija: <b>25%</b> (1/4), qayta ishlashi kerak" in cap[0] and "1-dars" not in cap[0]
        one = lambda tg, tid: progress.one(env.db, env.db.by_tg(tg), env.db.test(tid), env.app.cfg.tz)  # noqa: E731
        assert [one(10, 3).item.state, one(11, 1).item.state, one(11, 2).item.state, one(11, 5).item.state] == ["locked", "wait", "locked", "missed"]
        assert "ball" in one(10, 4).item.ball and one(10, 1).mean is None and "Urinishlar: 25% → 100%" in one(10, 1).lines
        assert "2-dars" in str(await env.tap(ADMIN, "rt:1")) and "rz:1:2" in str(await env.tap(ADMIN, "rt:1:2"))
        out = await env.tap(ADMIN, "rz:1:1")
        assert sum(type(x).__name__ == "SendPhoto" for x in out) == 3
        assert "er:4" in str(await env.tap(ADMIN, "rt:1:4")) and "o‘zlashtirish" in text(await env.tap(ADMIN, "r:1:1"))
        for d in ("rt:2", "rt:2:4", "ry:1:4", "ry:3:1", "ry:1:99", "ru:3", "rp:0:30", "rp:2:30", "rg:2:30", "ra:2:7", "rs:1:7"):
            assert await env.tap(ADMIN, d), d
        env.db.x("UPDATE attempts SET at=at-40*86400")
        env.db.x("UPDATE opens SET due=due-40*86400")
        assert "test topshirmagan" in text(await env.tap(ADMIN, "rs:1:30"))
        assert not await env.tap(10, "rs:2:30") and not text(await env.say(10, B_REPORT))
    run(go())


def test_register_choose_group_and_move(tmp_path):
    async def go():
        env = Env(tmp_path)
        await env.say(10, "salom")
        assert "Hali guruh" not in text(await env.phone(10)) and "Hali guruh" in text(await env.say(10, "Aliyev Vali"))
        for name in ("11-A", "11-B", "Adashgan"):
            await env.tap(ADMIN, "gnew")
            await env.say(ADMIN, name)
        await env.tap(ADMIN, "gn:2")
        assert "11-V" in text(await env.say(ADMIN, "11-V"))
        await env.tap(ADMIN, "gd:3")
        assert [x["name"] for x in env.db.groups()] == ["11-A", "11-V"]
        out = await env.say(10, "/start")
        assert [r[0].text for r in out[-1].reply_markup.inline_keyboard] == ["11-A", "11-V"]
        assert "11-A" in text(await env.tap(10, "gr:1")) and env.db.by_tg(10)["group_id"] == 1
        await env.tap(10, "gr:2")
        assert "faqat ustoz" in text(await env.say(10, f"/start {env.db.group(2)['code']}")) and env.db.by_tg(10)["group_id"] == 1
        # test faqat tanlangan guruhga
        await env.say(ADMIN, data=MS)
        assert "Qaysi bo‘limdagi" in text(await env.say(ADMIN, "⏰ Muddat va natijalar"))
        out = await env.tap(ADMIN, "d:1:2:1")
        assert not text(out, 10)
        assert "ochiq emas" in text(await env.say(10, data=ans("A", "B", "F", "Mehrob")))
        await env.tap(ADMIN, "gd:1")
        assert len(env.db.groups()) == 2        # o‘quvchisi bor guruh o‘chmaydi
        # ustoz o‘tkazgach, yangi guruh testi ko‘rinadi
        assert "11-V" in str(await env.tap(ADMIN, "sm:1"))
        out = await env.tap(ADMIN, "sg:1:2")
        assert "o‘tkazdi" in text(out, 10) and buttons(out, 10) == ["✍️ 1-savol <testi>"]
        assert "Guruhi: 11-V" in text(await env.tap(ADMIN, "s:1"))
    run(go())


def test_old_database_migrates(tmp_path):
    import sqlite3
    c = sqlite3.connect(tmp_path / "o.db")
    c.executescript("""CREATE TABLE groups(id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE);
      CREATE TABLE students(id INTEGER PRIMARY KEY, group_id INTEGER, name TEXT, tg_id INTEGER UNIQUE, active INTEGER DEFAULT 1, level INTEGER DEFAULT 0);
      CREATE TABLE subs(test_id INTEGER, student_id INTEGER, answers TEXT, at REAL, PRIMARY KEY(test_id, student_id));
      CREATE TABLE tests(id INTEGER PRIMARY KEY, title TEXT, types TEXT, keys TEXT, topics TEXT, created REAL, level INTEGER DEFAULT 0);
      INSERT INTO groups VALUES(1,'G','c'); INSERT INTO students VALUES(1,1,'A B',5,1,0);
      INSERT INTO tests VALUES(1,'1-dars','["4"]','["A"]','[]',0,0); INSERT INTO subs VALUES(1,1,'["B"]',1); PRAGMA user_version=1;""")
    c.commit()
    c.close()
    db = DB(tmp_path / "o.db")
    assert db.agenda(db.by_tg(5), time.time())[0]["pct"] == 0 and db.sub(1, 1)["tries"] == 1
    db.add_sub(db.test(1), 1, ["A"], 2)
    assert db.agenda(db.by_tg(5), time.time()) == [] and db.sub(1, 1)["tries"] == 2


def test_shipped_files_are_encrypted():
    from bot import seed
    assert seed.files() and all(p.read_bytes().startswith(b"gAAAA") for p in seed.files())


@pytest.mark.parametrize("a,b", [("O‘zbek", "o'zbek"), ("gʻoz", "G`oz"), ("ot, sifat", "ot sifat"),
                                 ("Özbek", "o'zbek"), ("ega – kesim", "ega-kesim")])
def test_norm(a, b):
    assert g.norm(a) == g.norm(b)


def test_parts():
    title, types, keys, topics, _ = g.parse_test({"title": "x", "types": "4*1,w*1,p*2,4*1", "topics": [[1, 2, "A"], [3, 5, "B"]],
                                                  "keys": ["A", "loyqa, tiniq", "qari", "quloq soldi/quloq solmoq", "2", "3", "B"]})
    t = {"types": types, "keys": keys, "topics": topics}
    assert g.labels(types) == ["1", "2", "3a", "3b", "4a", "4b", "5"] and g.total(types) == 5
    assert g.pack_types(types) == "4*1,w*1,p*2,4*1"
    m = g.marks(t, ["A", "Tiniq va loyqa", "x", "Quloq solmoq", "2", "3", "C"])
    assert g.num(g.score(types, m)) == "3,5" and g.by_topic(t, m) == [("A", 100), ("B", 50)]
    assert not g.same("loyqa, tiniq", "loyqa") and not g.same("quloq soldi", "soldi quloq")


def test_matching_triples():
    old = {"title": "M", "types": "6*9", "keys": list("ABCDEFABC"),
           "topics": [[1, 3, "1-savol (33, 34, 35): Gap"], [4, 6, "2-savol (33, 34, 35): Gap"], [7, 9, "3-savol (33, 34, 35): Ega"]]}
    _, types, keys, topics, _ = g.parse_test(old)
    assert types == ["m"] * 9 and topics == [[1, 2, "Gap"], [3, 3, "Ega"]] and g.pack_types(types) == "m*3"
    assert g.parse_test({**old, "types": "m*3", "topics": topics})[1:4] == (types, keys, topics)
    assert g.labels(types)[2:5] == ["1 (35)", "2 (33)", "2 (34)"] and g.total(types) == 3 and g.full(types) == 9
    t = {"types": types, "keys": keys, "topics": topics}
    m = g.marks(t, list("ABCDEAAB") + [""])
    assert g.tally(t, m) == (7, 9) and g.by_topic(t, m) == [("Gap", 83), ("Ega", 66)]
    assert g.join(l for l, ok in zip(g.labels(types), m) if not ok) == "2 (35), 3 (35)"
    assert g.join(["1", "2 (33)", "2 (35)", "3a"]) == "1, 2 (33, 35), 3a"
    # oddiy A–F savollar o‘zgarmaydi
    assert g.parse_test({**old, "topics": [[1, 9, "Gap"]]})[1] == ["6"] * 9
    assert g.labels(["4", "6", "6", "6", "p", "p", "p", "p", "w"]) == ["1", "2", "3", "4", "5a", "5b", "6a", "6b", "7"]


def test_norm_keeps_spelling():
    assert g.norm("tong") != g.norm("to‘ng") and g.norm("!") == "!"


def test_parse_rejects():
    for bad in ({**TEST, "keys": ["A"]}, {**TEST, "types": "9*4"}, {**TEST, "title": " "},
                {**TEST, "topics": [[3, 9, "x"]]}, {**TEST, "keys": ["A", "E", "F", "x"]}):
        with pytest.raises(ValueError):
            g.parse_test(bad)


def test_split():
    assert all(len(p) <= 4001 for p in report.split("\n".join(["a" * 90] * 200)))


EXAM = {"k": "test", "title": "Sertifikat 1", "exam": 1, "types": "4*32,6*3,w*4,p*5", "keys": ["A"] * 35 + ["so‘z"] * 14,
        "topics": [[1, 35, "Yopiq"], [36, 44, "Yozma"]]}


def exam_ans(right, t=1):
    return ans(*[k if i < right else "B" if i < 35 else "yo‘q" for i, k in enumerate(EXAM["keys"])], t=t)


def test_exam_all_groups_rasch(tmp_path):
    """Milliy sertifikat: hamma guruhga birdan, bir urinish, 81% qoidasi yo‘q, natija hamma tugagach."""
    async def go():
        env = Env(tmp_path)
        await setup(env, "11-A", "11-B")
        for uid, name, gid in ((20, "Olimov Olim", 2), (21, "Zokirova Zuhra", 2)):
            env.db.add_student(gid, name, uid, phone="+1")
        out = await env.say(ADMIN, data=EXAM)
        assert "44 savol, 49 javob" in text(out)
        out = await env.tap(ADMIN, "ea:1:1")
        assert all("Sertifikat 1" in text(out, u) for u in (10, 11, 20, 21)) and len(env.db.due_now(9e12)) == 2
        url = [m for m in out if getattr(m, "chat_id", 0) == 20][0].reply_markup.keyboard[0][0].web_app.url
        assert "x=1" in url and "p%2A5" in url
        await env.say(ADMIN, data=MS)             # oddiy test sertifikat testi bilan yonma-yon, bir-birini yopmaydi
        await env.tap(ADMIN, "d:2:1:1")
        for uid, n in ((10, 20), (20, 45), (21, 30)):
            out = text(await env.say(uid, data=exam_ans(n)), None)
            assert f"{n}/49" in out and "Diqqat" not in out and "keyingi" not in out and "tugagach chiqadi" in out
        for uid in (10, 20):        # past olgan ham, baland olgan ham qayta topshirmaydi
            assert "bir marta" in text(await env.say(uid, data=exam_ans(49)))
            assert env.db.sub(1, env.db.by_tg(uid)["id"])["tries"] == 1
        assert [o["test_id"] for o in env.db.agenda(env.db.by_tg(10), time.time())] == [2]
        assert "oraliq" in text(await env.tap(ADMIN, "er:1"))
        # bitta guruh tugadi: ball hali chiqmaydi
        out = await env.tap(ADMIN, "end:1:1")
        assert "qolgan guruhlar" in text(out, ADMIN) and not text(out, 10)
        out = await env.tap(ADMIN, "ee:1")
        rep = text(out, ADMIN)
        assert "3/5" in rep and "JMLE" in rep and "taxminiy" in rep and "Sobirov Anvar (11-A)" in rep
        assert sum(type(m).__name__ == "SendPhoto" and m.chat_id == ADMIN for m in out) == 2
        assert "Sertifikat balli" in text(out, 20) and "1/3" in text(out, 20) and "Olimov" not in text(out, 21)
        assert "topshirmadingiz" in text(out, 11)
        later = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=2)       # xabar vaqti soniyagacha yaxlitlanadi
        assert "tugagan" in text(await env.say(11, data=exam_ans(49), date=later))
        s = progress.student(env.db, env.db.by_tg(20), 0, env.app.cfg.tz)
        assert "ball" in s.items[0].ball and type((await env.say(20, "📊 Bilim tahlilim"))[0]).__name__ == "SendPhoto"
        assert [o["test_id"] for o in env.db.agenda(env.db.by_tg(11), time.time())] == [2]     # tugagan test chiqmaydi
    run(go())


def test_exam_deadline_once(tmp_path):
    async def go():
        env = Env(tmp_path)
        await setup(env, "11-A", "11-B")
        await env.say(ADMIN, data=EXAM)
        await env.tap(ADMIN, "ec:1")
        await env.say(ADMIN, "31.12 23:59")
        assert env.db.open_(1, 1)["due"] == env.db.open_(1, 2)["due"] > time.time()
        await env.say(10, data=exam_ans(49))
        env.db.x("UPDATE opens SET due=1")
        k = len(env.s.sent)
        await env.app.tick()
        out = text(env.s.sent[k:], ADMIN)
        assert out.count("muddat tugadi") == 1 and "Sertifikat balli chiqmadi" in out
    run(go())


def test_rasch_jmle():
    import random
    from bot import rasch
    rnd = random.Random(1)
    b = [rnd.gauss(0, 1) for _ in range(49)]
    rows = [[rnd.random() < rasch._p(t, x) for x in b] for t in (rnd.gauss(0, 1) for _ in range(300))]
    r = rasch.analyse(rows)
    assert rasch._corr(b, r.b) > .97 and abs(sum(r.b)) < 1e-6
    for th, row in zip(r.theta, rows):          # JMLE sharti: kutilgan ball = haqiqiy ball
        assert 0 < sum(row) < 49 and abs(sum(rasch._p(th, x) for x in r.b) - sum(row)) < 1e-3
    for i, x in enumerate(r.b):
        assert abs(sum(rasch._p(th, x) for th in r.theta) - sum(row[i] for row in rows)) < 1e-2
    m = sum(r.t) / 300
    assert abs(m - 50) < .2
    assert [rasch.grade(t) for t in (70, 69.9, 60, 55, 50, 46, 45.9, None)] == ["A+", "A", "B+", "B", "C+", "C", "", ""]
    ext = rasch.analyse([[1] * 5, [0] * 5, [1, 1, 0, 0, 1]])
    assert ext.t[0] > ext.t[2] > ext.t[1] and rasch.analyse([[1, 0]]).t == [None]


def test_written_answers_any_keyboard():
    """Oʻ, Gʻ va tutuq belgisi har qanday telefonda, katta-kichik harf va bir nechta to‘g‘ri javob."""
    import unicodedata
    apos = "'‘’ʻʼʽ`´′‵‛ʹˈˊˋꞌ＇"
    for a in apos:
        for w in (f"O{a}G{a}IL", f"o{a}g{a}il", f"O{a}g{a}Il", f" o {a}g{a}il. "):
            assert g.is_right("w", "o‘g‘il", w) and g.is_right("p", f"BOLA/O{a}G{a}IL", "OʻGʻIL"), (a, w)
        assert g.is_right("w", "MA’NO", f"ma{a}no")
    for w in ("Öğil", "ÕĞIL", "ÓǴIL", "ўғil", "ŌḠIL", "o''g''il", 'o"g"il', "O\u200bʻgʻil"):
        for form in ("NFC", "NFD"):
            assert g.is_right("w", "o‘g‘il", unicodedata.normalize(form, w)), w
    assert not g.is_right("w", "o‘t", "ot")             # boshqa so‘z
    for v in ("ot", "OT SOʻZ TURKUMI", "Ism"):
        assert g.is_right("w", "OT / OT SO‘Z TURKUMI / ISM", v)
    assert not g.is_right("w", "OT/ISM", "fe‘l")
    t = {"types": ["w", "4"]}
    assert g.clean_answers(t, ["oʻtkan kunlar", "a"]) == ["OʻTKAN KUNLAR", "A"]


def test_student_picture_counts_only_done_tests(tmp_path):
    """O‘quvchining tahlili rasm: foiz faqat ishlagan testlaridan, ishlanmaganlari alohida ro‘yxatda."""
    async def go():
        env = Env(tmp_path)
        await setup(env)
        db, tz = env.db, env.app.cfg.tz
        three = {"types": ["4"] * 3, "keys": ["A"] * 3, "topics": [[1, 2, "Fonetika"], [3, 3, "Imlo"]]}
        for n in (1, 2, 3):
            db.add_test(f"{n}-dars testi", *three.values())
        db.add_test("1-namuna", *three.values())
        ms = db.add_test("2-namuna", *three.values())
        db.set_open(ms, 1, time.time() + 3600)
        st = lambda: db.by_tg(10)  # noqa: E731
        assert progress.todo(db, st(), tz)[0] == ("Dars testlari", "3 ta", "navbatdagisi: 1-dars testi")
        out = await env.say(10, "📊 Bilim tahlilim")        # hali birorta ham test ishlamagan
        assert type(out[0]).__name__ == "SendPhoto" and "Hali test ishlamagansiz" in text(out)
        first = db.lessons()[0]["id"]
        out = await env.say(10, data={"k": "ans", "t": first, "a": ["A", "A", "B"]})
        assert [type(m).__name__ for m in out] == ["SendPhoto"] and "Diqqat" in text(out)
        s, left = progress.student(db, st(), 0, tz), progress.todo(db, st(), tz)
        assert progress.Student(1, "", "", "", [progress.Item("", "ok", 60), progress.Item("", "matn", 90, n=3)], []).avg == 82
        assert s.avg == 66 and s.topics == [("Imlo", 0), ("Fonetika", 100)]     # ishlanmagani foizni tushirmaydi
        assert left[0] == ("Dars testlari", "2 ta", "avval qayta ishlang: 1-dars testi") and left[1][0] == "2-namuna" and "gacha ochiq" in left[1][2] and len(left) == 2
        db.x("UPDATE students SET joined=0")
        db.x("UPDATE opens SET due=? WHERE test_id=?", time.time() - 5, ms)
        assert progress.todo(db, st(), tz)[1] == ("2-namuna", "1 ta", "muddati tugagan, topshirilmagan")
        # rasm ketmasa, tahlil matn bo‘lib boradi

        async def broken(*a, **k):
            return None
        env.app._photo = broken
        out = await env.say(10, data={"k": "ans", "t": first, "a": ["A", "A", "B"]})
        assert "Mavzular bo‘yicha bilimingiz" in text(out) and "\0" not in text(out)
        assert "Mavzular bo‘yicha bilimingiz" in text(await env.say(10, "📊 Bilim tahlilim"))
    run(go())


def test_reading_text_on_page(tmp_path):
    """Sahifada ochiladigan matn: javobni bot tekshiradi, sahifaga va tugma manziliga kalit chiqmaydi."""
    async def go():
        env = Env(tmp_path)
        await setup(env)
        from bot import matn
        items = [reading_test(n, keys="ABCDA") for n in (1, 2)]
        for d in items:
            body, k = matn.parse(d)[4], "k" * 22
            d["body"]["web"] = f"{matn.web_name(body, k)}.{k}"
            assert b"keys" not in matn.web_data(body) and matn.web_key(matn.parse(d)[4]) == k
        broken = json.loads(json.dumps(items[0]))
        broken["body"]["nom"] = "boshqa"
        assert "web" not in matn.parse(broken)[4]        # matni o‘zgargan, sahifadagi nusxasi eskirgan: chatda ochiladi
        matn.load(env.app, items)
        i1, i2 = (next(t["id"] for t in env.db.tests() if t["title"] == f"{n}-ilmiy matn") for n in (1, 2))
        btn = lambda uid: [b for r in env.app.menu(uid).keyboard for b in r if b.text[:1] in "📖🔁"]  # noqa: E731
        b = btn(10)[0]
        assert b.text == "📖 1-ilmiy matn" and "/matn.html?" in b.web_app.url and "ABCDA" not in b.web_app.url and "&r=" not in b.web_app.url
        assert "alohida sahifada" in text(await env.say(10, "📖 1-ilmiy matn"))       # eski klaviatura
        send = lambda uid, a, t=i1, **k: env.say(uid, data={"k": "ans", "t": t, "a": list(a), **k})  # noqa: E731
        for bad in ("ABCD", ["A", "B", "C", "D", ""], ["A"] * 4 + [1]):
            assert "o‘qilmadi" in text(await send(10, bad))
        assert "Avval «1-ilmiy matn»" in text(await send(10, "ABCDA", i2)) and not env.db.all("SELECT 1 FROM subs")
        g_wait, g.RETRY_WAIT = g.RETRY_WAIT, 3600
        try:
            assert "2/5" in text(await send(10, "ABAAB")) and "&r=" in btn(10)[0].web_app.url
            assert "hisoblanmadi" in text(await send(10, "ABCDA")) and len(env.db.history(i1, 1)) == 1
        finally:
            g.RETRY_WAIT = g_wait
        assert "5/5" in text(await send(10, "ABCDA")) and btn(10)[0].text == "📖 2-ilmiy matn"
        assert "o‘tgansiz" in text(await send(10, "ABCDA"))
        # ustoz: sahifada sinab ko‘radi, natija saqlanmaydi; o‘quvchi p belgisi bilan ham haqiqiy topshiradi
        out = await env.tap(ADMIN, f"pv:{i2}")
        assert "&p=1" in out[-1].reply_markup.keyboard[0][0].web_app.url
        assert "saqlanmadi" in text(await send(ADMIN, "ABCDB", i2, p=1)) and not env.db.all("SELECT 1 FROM subs WHERE test_id=?", i2)
        await send(10, "BBBBB", i2, p=1)
        assert env.db.history(i2, 1) == [20]
    run(go())


def test_parents_get_results(tmp_path):
    """Ota-ona bir kishilik havola bilan ulanadi, faqat o‘z farzandining natijasi va haftalik hisobotini oladi."""
    async def go():
        env = Env(tmp_path)
        await setup(env)
        db, tz = env.db, env.app.cfg.tz
        from bot import parents
        three = (["4"] * 3, ["A"] * 3, [[1, 2, "Fonetika"], [3, 3, "Imlo"]])
        for n in (1, 2):
            db.add_test(f"{n}-dars testi", *three)
        t1, t2 = (t["id"] for t in db.lessons())
        kinds = lambda out, uid: [type(m).__name__ for m in out if getattr(m, "chat_id", 0) == uid]  # noqa: E731

        async def new(sid):
            assert "Hali hech kim" in text([m for m in await env.tap(ADMIN, f"ota:{sid}")]) or db.parents(sid)
            msg = text(await env.tap(ADMIN, f"otn:{sid}"))
            return "/start " + msg.split("?start=")[1].split()[0]
        link = await new(1)
        assert "ishlatilmaydi" in text(await env.say(ADMIN, link)) and not db.parents(1)       # ustoz bosib ko‘rsa, sarflanmaydi
        out = await env.say(50, link)
        assert "Ulandingiz" in text(out, 50) and "Aliyev Vali" in text(out, 50) and "ota-ona bo‘lib ulandi" in text(out, ADMIN)
        assert "ishlatilgan" in text(await env.say(51, link)) and "Ulandingiz" in text(await env.say(50, link)) and len(db.parents(1)) == 1
        assert "ishlatilgan" in text(await env.say(51, "/start p_yolgon"))
        # ota-onadan ro‘yxatdan o‘tish so‘ralmaydi, begona odamdan so‘raladi
        for x in ("/start", "salom"):
            assert "natijalarini olasiz" in text(await env.say(50, x))
        assert "ro‘yxatdan" in text(await env.say(51, "/start"))
        # har urinish: o‘quvchiga ham, ota-onaga ham bittadan rasm; boshqa o‘quvchiniki kelmaydi
        out = await env.say(10, data={"k": "ans", "t": t1, "a": ["A", "A", "B"]})
        assert kinds(out, 50) == ["SendPhoto"] and "2/3" in text(out, 50) and "qayta ishlashi lozim" in text(out, 50) and kinds(out, 10) == ["SendPhoto"]
        assert "o‘zlashtirdi" in text(await env.say(10, data={"k": "ans", "t": t1, "a": ["A", "A", "A"]}), 50)
        assert not kinds(await env.say(11, data={"k": "ans", "t": t1, "a": ["A", "A", "A"]}), 50)
        # matnli test: qisqa xabar
        from bot import matn
        matn.load(env.app, [reading_test(1)])
        rid = next(t["id"] for t in db.tests() if t["body"])
        out = await env.say(10, data={"k": "ans", "t": rid, "a": list("ABCDA")})
        assert kinds(out, 50) == ["SendMessage"] and "5/5" in text(out, 50)
        # o‘quvchi ota-ona Telegramidan ro‘yxatdan o‘tgan: test natijasi ikki marta bormaydi, haftalik boradi
        out = await env.say(11, await new(2))
        assert "ro‘yxatdan o‘tgan Telegramning o‘zi" in text(out, ADMIN)
        assert kinds(await env.say(11, data={"k": "ans", "t": t2, "a": ["A", "A", "A"]}), 11) == ["SendPhoto"]
        # haftalik: faqat yakshanba 19:00 dan keyin, bir marta
        sunday = dt.datetime(2027, 1, 3, 19, 0, tzinfo=tz)
        assert sunday.weekday() == 6
        for bad in (sunday - dt.timedelta(hours=1), sunday - dt.timedelta(days=1)):
            assert not await parents.weekly(env.app, bad)
        k = len(env.s.sent)
        assert await parents.weekly(env.app, sunday) and not await parents.weekly(env.app, sunday + dt.timedelta(hours=1))
        out = env.s.sent[k:]
        assert kinds(out, 50) == ["SendPhoto"] and "Aliyev Vali" in text(out, 50) and "Karimova" not in text(out, 50) and kinds(out, 11) == ["SendPhoto"] and "2 ta ota-onaga" in text(out, ADMIN)
        assert kinds(await env.tap(50, "week"), 50) == ["SendPhoto"] and not kinds(await env.tap(51, "week"), 51)
        # bitta urinish faqat bitta haftaning hisobotiga tushadi
        end, sid = sunday.timestamp(), db.add_student(1, "Hafta Sinov")
        for at in (end - 7 * 86400 - 1, end - 7 * 86400, end - 60, end, end + 1):
            db.x("DELETE FROM attempts WHERE student_id=?", sid)
            db.x("DELETE FROM subs WHERE student_id=?", sid)
            db.add_sub(db.test(t1), sid, ["A"] * 3, at)
            weeks = [len(progress.student(db, db.student(sid), 7, tz, None, end + k * 7 * 86400).done) for k in (-1, 0, 1)]
            assert sum(weeks) == 1 and weeks.index(1) == (0 if at <= end - 7 * 86400 else 1 if at <= end else 2)
        assert progress.student(db, db.student(sid), 7, tz, None, end).period == "28.12.2026 – 03.01.2027"
        db.remove(sid)
        # begona odam ustoz tugmalarini bosa olmaydi
        pid = db.parents(1)[0]["id"]
        await env.tap(50, f"otdd:{pid}")
        await env.tap(51, "otn:1")
        assert len(db.parents(1)) == 1
        # guruh bo‘yicha: ulanmaganlarning har biriga alohida havola
        assert "Ulangan: 2/3" in text(await env.tap(ADMIN, "otg:1"))
        out = text(await env.tap(ADMIN, "otga:1"))
        assert out.count("?start=p_") == 1 and "Sobirov Anvar" in out
        # uzilgach hech narsa bormaydi
        assert "Uzilsinmi" in text(await env.tap(ADMIN, f"otd:{pid}"))
        await env.tap(ADMIN, f"otdd:{pid}")
        assert not kinds(await env.say(10, data={"k": "ans", "t": t2, "a": ["A", "A", "A"]}), 50) and "ro‘yxatdan" in text(await env.say(50, "/start"))
        db.remove(2)
        assert not db.parents()
    run(go())


def init_data(uid, token="123456:" + "A" * 35, age=0, **kw):
    """Telegram sahifaga beradigan imzolangan ma’lumot."""
    import hashlib
    import hmac
    from urllib.parse import urlencode
    d = {"auth_date": str(int(time.time() - age)), "query_id": "q", "user": json.dumps({"id": uid, "first_name": "U"}), **kw}
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return urlencode({**d, "hash": hmac.new(key, "\n".join(f"{k}={d[k]}" for k in sorted(d)).encode(), hashlib.sha256).hexdigest()})


def test_panel_only_for_teacher(tmp_path):
    """Boshqaruv sahifasi: imzosiz, eskirgan yoki ustoz bo‘lmagan so‘rov hech narsa ololmaydi."""
    async def go():
        from aiohttp import ClientSession
        from bot import panel
        env = Env(tmp_path)
        await setup(env)
        assert await panel.start(env.app) is None and not env.s.sent[-1:] == ["SetChatMenuButton"]       # PANEL_URL yo‘q: yonmaydi
        env.app.cfg.panel_url = "https://panel.uz"
        run_ = await panel.start(env.app, "127.0.0.1", 0)
        port = run_.addresses[0][1]
        assert type(env.s.sent[-1]).__name__ == "SetChatMenuButton" and "panel.html?api=https" in env.s.sent[-1].menu_button.web_app.url
        async with ClientSession() as ses:
            async def call(auth, body, raw=None):
                async with ses.post(f"http://127.0.0.1:{port}/api", data=raw or json.dumps(body), headers={"X-Init": auth, "Content-Type": "application/json"}) as r:
                    assert r.headers["Access-Control-Allow-Origin"] == "https://x.uz" and r.headers["Cache-Control"] == "no-store"
                    return r.status, await r.json()
            good = init_data(ADMIN)
            assert (await call(good, {"op": "home"}))[1]["ok"]["groups"][0]["name"] == "11-A"
            for bad in ("", "user=1", init_data(10), init_data(ADMIN, "999999:" + "B" * 35), init_data(ADMIN, age=90000), init_data(ADMIN, age=-9000),
                        good.replace("%22id%22%3A+1", "%22id%22%3A+2"), good[:-1] + ("0" if good[-1] != "0" else "1")):
                st, d = await call(bad, {"op": "students", "gid": 1})
                assert st == 403 and set(d) == {"error"}
            assert (await call(good, {"op": "yoq"}))[0] == 400 and (await call(good, {"op": "card"}))[0] == 400 and (await call(good, None, "{"))[0] == 400
            assert (await call(good, {"op": "card", "sid": 999}))[1]["error"] == "Bu o‘quvchi guruhda emas."
        await run_.cleanup()
    run(go())


def test_panel_does_what_menus_do(tmp_path):
    async def go():
        from bot import panel
        env = Env(tmp_path)
        await setup(env, "11-A", "11-B")
        db = env.db

        async def do(name, /, **kw):
            k = len(env.s.sent)
            x = await panel.OPS[name](env.app, ADMIN, **kw)
            while env.app.tasks:
                await asyncio.gather(*list(env.app.tasks))
            return x, env.s.sent[k:]

        async def fails(name, /, **kw):
            with pytest.raises(panel.Bad):
                await do(name, **kw)
        kinds = lambda out, uid: [type(m).__name__ for m in out if getattr(m, "chat_id", 0) == uid]  # noqa: E731
        q = {"types": "4*4", "keys": list("ABCD"), "topics": [[1, 4, "Imlo"]]}
        x, _ = await do("upload", items=[{"title": f"{n}-dars testi", "level": lv, **q} for n in (1, 2) for lv in (1, 2)] + [{"title": f"{n}-namuna", **q} for n in (1, 2)])
        assert len(x) == 6 and (await do("home"))[0]["lessons"] == [1, 2]
        assert "allaqachon" in (await do("upload", items={"title": "1-namuna", **q}))[0][0]
        x, out = await do("upload", items=[reading_test(1), reading_test(2)])
        assert "2 ta matn" in x[0] and "Yangi matn" in text(out, 10)
        t = {f"{x['title']}{x['level']}": x["id"] for x in db.tests()}
        # ochish: muddat, guruhlar, xabar
        ns = [t["1-namuna0"], t["2-namuna0"]]
        assert "gacha" in (r := await do("open_tests", tids=ns, gids=[1], days=1))[0] and "Test ochildi" in text(r[1], 10)
        for kw in ({"gids": []}, {"tids": []}, {"date": "2020-01-01T10:00"}, {"date": "x"}, {"tids": [t["1-dars testi1"]]}, {"gids": [77]}):
            await fails("open_tests", **{"tids": ns, "gids": [1], "days": 1, **kw})
        assert (await do("open_tests", tids=ns[:1], gids=[1, 2], date="2099-01-05T20:00"))[0] == "Ochildi: 05.01.2099 20:00 gacha"
        await env.say(10, data=ans(*"ABCD", t=ns[0]))
        await env.say(11, data=ans(*"ABAA", t=ns[0]))
        rows = (await do("test_group", tid=ns[0], gid=1))[0]["rows"]
        assert [(r["pct"], r["ok"]) for r in rows] == [(100, True), (50, False), (None, False)]
        x = (await do("one_test", tid=ns[0]))[0]
        assert x["groups"][0]["passed"] == 1 and x["groups"][0]["done"] == 2 and x["subs"] == 2 and [k[2] for k in x["keys"]] == list("ABCD")
        assert (await do("set_key", tid=ns[0], i=2, key="a"))[0]["text"].startswith("3-savol: A. 2 ta") and db.history(ns[0], 1) == [75]
        await fails("set_key", tid=ns[0], i=2, key="Z")
        await fails("set_key", tid=ns[0], i=9, key="A")
        # yakunlash hisobotni chatga yuboradi
        x, out = await do("close_test", tid=ns[0], gid=1)
        assert "SendPhoto" in kinds(out, ADMIN) and db.open_(ns[0], 1)["closed_at"]
        await fails("close_test", tid=ns[0], gid=1)
        await do("cancel_test", tid=ns[1], gid=1)
        assert not db.open_(ns[1], 1)
        # o‘quvchi kartasi va boshqarish
        c = (await do("card", sid=1))[0]
        assert c["avg"] == 75 and c["results"][0]["hist"] == [75] and c["road"] == [(1, 0, 2), (2, 0, 2)]
        json.dumps(c)
        await do("set_level", sid=1, level=2)
        assert db.student(1)["level"] == 2
        assert "2-dars" in text((await do("set_start", sid=1, n=2))[1], 10) and db.student(1)["start"] == 2
        await fails("set_start", sid=1, n=40)
        await do("set_start", gid=1, n=2, everyone=True)
        assert {s["start"] for s in db.students(1)} == {2} and db.group(1)["start"] == 2
        assert "11-B" in text((await do("move", sid=1, gid=2))[1], 10)
        await do("remove", sid=1)
        await fails("card", sid=1)
        await do("restore", sid=1)
        assert db.by_tg(10)["group_id"] == 2
        await do("unlink", sid=1)
        assert not db.by_tg(10)
        # guruh, ro‘yxat, ota-ona
        gid = (await do("group_new", name="  12-A "))[0]
        assert "2 ta" in (await do("roster", gid=gid, names="1. Olimova Dilnoza 1\nSodiqov Umar"))[0] and [s["level"] for s in db.students(gid)] == [1, 0]
        await fails("group_del", gid=gid)
        await fails("group_name", gid=gid, name=" ")
        _, out = await do("parent_links", gid=gid)
        assert text(out, ADMIN).count("start=p_") == 2
        _, out = await do("parent_link", sid=2)
        await env.say(50, "/start " + text(out).split("?start=")[1].split()[0])
        p = (await do("card", sid=2))[0]["parents"]
        assert len(p) == 1 and next(s for s in (await do("students", gid=1))[0] if s["id"] == 2)["parents"] == 1
        await do("parent_del", pid=p[0]["id"])
        assert not db.parents(2)
        # hisobot
        s = (await do("stats", gid=1, days=0))[0]
        assert s["rows"][0]["name"] == "Karimova Malika" and s["tests"]
        for kw in ({"sid": 2, "days": 7}, {"sid": 2, "tid": ns[0]}, {"gid": 1, "days": 30}, {"gid": 1, "tid": ns[0]}, {"gid": 1, "everyone": True, "days": 0}):
            assert "SendPhoto" in kinds((await do("send_report", **kw))[1], ADMIN)
        m = (await do("tests"))[0]
        assert [k["name"] for k in m["m"]] == ["Ilmiy matnlar"] and len(m["d"]) == 4 and m["n"][0]["state"] == "live"      # 11-B da hali ochiq
        assert "saqlanmaydi" in text((await do("preview", tid=ns[0]))[1], ADMIN) and "yuborilyapti" in (await do("send_all"))[0]
        await do("delete_test", tid=ns[1])
        await fails("one_test", tid=ns[1])
    run(go())


async def new_admin(env, uid):
    """Bosh admin havola oladi, uid bosadi."""
    code = text(await env.tap(ADMIN, "admn")).split("?start=")[1].split()[0]
    return code, await env.say(uid, f"/start {code}")


def test_extra_admin_in_bot(tmp_path):
    """Qo‘shimcha admin: bir kishilik havola, hamma ish, lekin admin boshqarish va zaxira faqat bosh adminda."""
    async def go():
        from bot.app import B_ADMINS
        env = Env(tmp_path)
        await setup(env)
        db, app = env.db, env.app
        keys = lambda out, uid: [b.text for m in out if getattr(m, "chat_id", 0) == uid and getattr(getattr(m, "reply_markup", None), "keyboard", None) for r in m.reply_markup.keyboard for b in r]  # noqa: E731
        assert "Hali qo‘shimcha admin yo‘q" in text(await env.say(ADMIN, B_ADMINS)) and B_ADMINS in keys(await env.say(ADMIN, "/start"), ADMIN)
        code = text(await env.tap(ADMIN, "admn")).split("?start=")[1].split()[0]
        assert "ishlatilmaydi" in text(await env.say(ADMIN, f"/start {code}"))      # o‘zi bosib ko‘rsa, sarflanmaydi
        out = await env.say(10, f"/start {code}")                                   # o‘quvchi bosdi: admin bo‘lmaydi, havola qoladi
        assert "siz uchun emas" in text(out, 10) and "o‘quvchi" in text(out, ADMIN) and not app.is_admin(10)
        for bad in ("a_yolgon", "a_", "a_None", code + "x", code.lower() + "_"):
            await env.say(66, f"/start {bad}")
        assert not app.is_admin(66) and db.admin_waiting() == 1
        out = await env.say(60, f"/start {code}")
        assert app.is_admin(60) and not app.is_main(60) and "admin bo‘ldi" in text(out, ADMIN)
        assert B_TESTS in keys(out, 60) and B_ADMINS not in keys(out, 60)
        assert "ishlatilgan" in text(await env.say(61, f"/start {code}")) and not app.is_admin(61)        # ikkinchi odamga ishlamaydi
        assert "allaqachon" in text(await env.say(60, f"/start {code}"))
        # eskirgan va bekor qilingan havola
        code2 = text(await env.tap(ADMIN, "admn")).split("?start=")[1].split()[0]
        db.x("UPDATE admins SET created=created-3*86400 WHERE code=?", code2[2:])
        assert "eskirgan" in text(await env.say(61, f"/start {code2}"))
        code3 = text(await env.tap(ADMIN, "admn")).split("?start=")[1].split()[0]
        await env.tap(ADMIN, "admc")
        assert "eskirgan" in text(await env.say(61, f"/start {code3}")) and not app.is_admin(61)
        # hamma ishni qiladi
        assert "11-A" in text(await env.say(60, B_GROUPS)) and "Assalomu alaykum, ustoz" in text(await env.say(60, "/start"))
        await env.say(60, data=MS)
        out = await env.tap(60, "d:1:1:0")
        assert "Test ochildi" in text(out, 10)
        out = await env.tap(60, "end:1:1")
        assert "yakunlandi" in text(out, ADMIN) and "yakunlandi" in text(out, 60)        # hisobot ikkalasiga ham
        # adminlarni boshqara olmaydi, zaxira kelmaydi
        me = db.admin_by_tg(60)["id"]
        for who in (60, 10, 61):
            for data in ("adm", "admn", "admc", f"admd:{me}", f"admdd:{me}"):
                assert not await env.tap(who, data)
            for t in (B_ADMINS, "/adminlar"):
                assert "bosh admin" not in text(await env.say(who, t)).lower()
        assert app.is_admin(60) and db.admin_waiting() == 0
        assert not await env.say(60, "/zaxira")
        out = await env.say(ADMIN, "/zaxira")
        assert {m.chat_id for m in out if type(m).__name__ == "SendDocument"} == {ADMIN}
        # olib tashlash: yarim qolgan ish ham, qo‘lidagi havola ham to‘xtaydi
        await env.tap(60, "k:1")
        link = text(await env.tap(60, "otn:2")).split("?start=")[1].split()[0]
        keep = text(await env.tap(ADMIN, "otn:3")).split("?start=")[1].split()[0]
        assert "Olib tashlansinmi" in text(await env.tap(ADMIN, f"admd:{me}"))
        out = await env.tap(ADMIN, f"admdd:{me}")
        assert "admin emassiz" in text(out, 60) and "allaqachon" not in text(out) and not app.is_admin(60)
        old = db.test(1)["keys"]
        await env.say(60, "1 D")
        await env.say(60, data={**MS, "title": "9-dars"})
        for data in ("gl", "s:1", "tdd:1", "k:1", "otn:1", "adm"):
            assert not await env.tap(60, data)
        assert db.test(1)["keys"] == old and len(db.tests()) == 1
        assert "ishlatilgan" in text(await env.say(60, f"/start {code}")) and not app.is_admin(60)
        assert "ishlatilgan" in text(await env.say(60, f"/start {link}")) and not db.parents(2)
        assert "Ulandingiz" in text(await env.say(70, f"/start {keep}"))        # bosh admin bergan ota-ona havolasi ishlayveradi
        # ota-ona admin bo‘lsa, admin menyusi chiqadi
        await new_admin(env, 70)
        assert B_TESTS in keys(await env.say(70, "/start"), 70)
        out = await env.say(ADMIN, "/adminlar")
        assert "admdd" not in str(out) and len(db.extra_admins()) == 1
    run(go())


def test_extra_admin_on_page(tmp_path):
    """Sahifa: qo‘shimcha admin hammasini ko‘radi, admin amallari qo‘lda yasalgan so‘rovda ham o‘tmaydi, olib tashlangani darrov yopiladi."""
    async def go():
        from aiohttp import ClientSession
        from bot import panel
        env = Env(tmp_path)
        await setup(env)
        env.app.cfg.panel_url = "https://panel.uz"
        run_ = await panel.start(env.app, "127.0.0.1", 0)
        _, out = await new_admin(env, 60)
        assert [m.chat_id for m in out if type(m).__name__ == "SetChatMenuButton" and m.menu_button.type == "web_app"] == [60]
        await new_admin(env, 62)
        async with ClientSession() as ses:
            async def call(u, op, auth=None, **kw):
                async with ses.post(f"http://127.0.0.1:{run_.addresses[0][1]}/api", json={"op": op, **kw}, headers={"X-Init": auth or init_data(u)}) as r:
                    return r.status, await r.json()
            me, other = (env.db.admin_by_tg(u)["id"] for u in (60, 62))
            held = init_data(60)        # ochiq turgan sahifaning imzosi
            x = (await call(60, "home", held))[1]["ok"]
            assert x["main"] is False and x["groups"] and (await call(ADMIN, "home"))[1]["ok"]["main"] is True
            assert (await call(60, "card", held, sid=1))[0] == 200 and (await call(60, "group_new", held, name="Yangi"))[0] == 200
            for op, kw in (("admin_list", {}), ("admin_link", {}), ("admin_cancel", {}), ("admin_del", {"aid": other}), ("admin_del", {"aid": me}),
                           ("admin_link", {"uid": ADMIN}), ("main_op", {}), ("go", {}), ("who", {})):
                st, d = await call(60, op, held, **kw)
                assert st == 400 and set(d) == {"error"}, op
            assert len(env.db.extra_admins()) == 2 and env.db.admin_waiting() == 0
            # imzodagi raqamni bosh adminnikiga almashtirish
            assert (await call(60, "admin_list", held.replace("%22id%22%3A+60", f"%22id%22%3A+{ADMIN}")))[0] == 403
            k = len(env.s.sent)
            assert (await call(ADMIN, "admin_link"))[0] == 200 and "start=a_" in text(env.s.sent[k:], ADMIN)
            d = (await call(ADMIN, "admin_list"))[1]["ok"]
            assert len(d["rows"]) == 2 and d["waiting"] == 1 and "tg_id" not in str(d) and "code" not in str(d)
            # olib tashlandi: sahifasi ochiq turgan bo‘lsa ham hech narsa ololmaydi
            k = len(env.s.sent)
            assert (await call(ADMIN, "admin_del", aid=me))[0] == 200
            assert any(type(m).__name__ == "SetChatMenuButton" and m.chat_id == 60 and m.menu_button.type == "default" for m in env.s.sent[k:])
            for op, kw in (("home", {}), ("card", {"sid": 1}), ("delete_test", {"tid": 1}), ("upload", {"items": []})):
                assert (await call(60, op, held, **kw))[0] == 403
            assert (await call(ADMIN, "admin_del", aid=me))[0] == 400 and (await call(ADMIN, "admin_del", aid=999))[0] == 400
            assert (await call(62, "home"))[0] == 200
        await run_.cleanup()
        # bot qayta yonsa, tugma qolgan adminlarga qo‘yiladi
        k = len(env.s.sent)
        await (await panel.start(env.app, "127.0.0.1", 0)).cleanup()
        assert {m.chat_id for m in env.s.sent[k:]} == {ADMIN, 62}
    run(go())


Q = {"types": "4*4", "keys": list("ABCD"), "topics": [[1, 4, "Imlo"]]}


class Clock:
    """Vaqtni o‘zimiz suramiz: bot ham, baza ham shu soatga qaraydi."""
    def __init__(self, monkeypatch, tz, *a):
        self.tz, self.now = tz, dt.datetime(*a, tzinfo=tz)
        monkeypatch.setattr(time, "time", lambda: self.now.timestamp())

    def to(self, *a):
        self.now = dt.datetime(*a, tzinfo=self.tz)
        return self.now


def test_stopped_student_is_nudged(tmp_path, monkeypatch):
    """3, 7 va 14-kuni bittadan, kechqurun; ishlasa boshidan; hammasini o‘tgan, yangi qo‘shilgan va ulanmaganga bormaydi; bot qayta yonsa ikkilanmaydi."""
    async def go():
        from bot import remind
        env = Env(tmp_path)
        db, app, tz = env.db, env.app, env.app.cfg.tz
        ck = Clock(monkeypatch, tz, 2027, 1, 4, 12, 0)       # dushanba
        await setup(env)
        for n in (1, 2):
            db.add_test(f"{n}-dars testi", ["4"] * 4, list("ABCD"), [[1, 4, "Imlo"]])
        t1, t2 = (t["id"] for t in db.lessons())

        async def at(*a, fresh=False):
            """Shu vaqtda bot ikki marta tekshiradi; fresh: orada bot o‘chib yonadi."""
            k = len(env.s.sent)
            await remind.tick(app, ck.to(*a))
            if fresh:
                app.db = DB(tmp_path / "t.db")
            await remind.tick(app, ck.now)
            out = env.s.sent[k:]
            assert all(17 <= ck.now.hour < 21 for m in out if m.chat_id != ADMIN)
            return [m.chat_id for m in out if "dars testi" in (m.text or "") and m.chat_id != ADMIN], text(out)
        assert (await at(2027, 1, 6, 18, 0))[0] == []                   # 2 kun: hali erta
        assert (await at(2027, 1, 7, 12, 30))[0] == []                  # 3 kun to‘ldi, lekin kunduzi bormaydi
        assert (await at(2027, 1, 7, 3, 0))[0] == [] and (await at(2027, 1, 7, 21, 30))[0] == []
        ck.to(2027, 1, 7, 13, 0)
        await env.say(11, data=ans(*"ABCD", t=t1))                      # 11 bugun ishladi
        got, tx = await at(2027, 1, 7, 17, 0, fresh=True)
        assert got == [10] and "3 kundan beri" in tx and "1-dars testi" in tx and "2-dars" not in tx
        assert [(await at(2027, 1, d, 18, 0))[0] for d in (8, 9)] == [[], []]       # har kuni takrorlanmaydi
        got, tx = await at(2027, 1, 10, 18, 0)
        assert got == [11] and "3 kun oldin ishlagansiz" in tx and "2-dars testi" in tx
        assert (await at(2027, 1, 11, 18, 0))[0] == [10]                 # 7-kun
        ck.to(2027, 1, 12, 19, 0)
        await env.say(11, data=ans(*"ABCD", t=t2))                      # hammasini o‘tdi: endi bezovta qilinmaydi
        days = {d: (await at(2027, 1, d, 18, 0))[0] for d in range(12, 32)}
        assert {d: v for d, v in days.items() if v} == {18: [10]}       # 14-kun oxirgisi, keyin jim
        ck.to(2027, 2, 1, 15, 0)
        await env.say(10, data=ans(*"BBBB", t=t1))                      # qaytib ishladi va yana to‘xtadi: boshidan
        assert [(await at(2027, 2, d, 18, 0))[0] for d in (2, 3, 4, 5, 8)] == [[], [], [10], [], [10]]
        # hammasini o‘tganidan keyin yangi dars qo‘shildi: shu kundan sanaladi
        ck.to(2027, 2, 8, 20, 0)
        db.add_test("3-dars testi", ["4"] * 4, list("ABCD"), [[1, 4, "Imlo"]])
        assert 11 not in (await at(2027, 2, 9, 18, 0))[0] and (await at(2027, 2, 12, 18, 0))[0] == [11]
        # ro‘yxatga ancha oldin yozilgan, endi ulangan o‘quvchi
        ck.to(2027, 3, 1, 16, 0)
        await env.say(12, f"/start {db.group(1)['code']}")
        await env.phone(12)
        await env.say(12, "Sobirov Anvar")
        assert 12 not in (await at(2027, 3, 1, 17, 0))[0] and 12 in (await at(2027, 3, 4, 17, 0))[0]
        # uzoq vaqt o‘chiq turgan bot bir nechta emas, bitta eslatma yuboradi
        db.x("DELETE FROM kv WHERE k LIKE 'nudge%'")
        assert sorted((await at(2027, 4, 1, 18, 0))[0]) == [10, 11, 12] and (await at(2027, 4, 2, 18, 0))[0] == []
    run(go())


def test_nudge_survives_lost_connection(tmp_path, monkeypatch):
    """Aloqa o‘rtada uzilsa, ketmaganlarga keyin boradi, ketganlarga qayta bormaydi. Botni bloklagan o‘quvchi qolganini to‘xtatmaydi."""
    async def go():
        from aiogram.exceptions import TelegramForbiddenError, TelegramNetworkError
        from bot import remind
        env = Env(tmp_path)
        db, app = env.db, env.app
        ck = Clock(monkeypatch, app.cfg.tz, 2027, 1, 4, 12, 0)
        await setup(env)
        db.add_test("1-dars testi", ["4"] * 4, list("ABCD"), [[1, 4, "Imlo"]])
        for i in (1, 2, 3):
            db.add_student(1, f"Yana {i}", 20 + i)
        ms = db.add_test("1-namuna", ["4"] * 4, list("ABCD"), [[1, 4, "Imlo"]])
        real, got, down = env.s.make_request, [], [22]

        async def req(bot, m, timeout=None):
            uid = getattr(m, "chat_id", 0)
            if type(m).__name__ == "SendMessage" and uid != ADMIN:
                if uid in down:
                    raise TelegramNetworkError(method=m, message="uzildi")
                if uid == 11:
                    raise TelegramForbiddenError(method=m, message="blocked")
                got.append(uid)
            return await real(bot, m, timeout)
        env.s.make_request = req
        for when, prep in (((2027, 1, 7, 17, 0), None), ((2027, 1, 7, 21, 30), lambda: db.set_open(ms, 1, dt.datetime(2027, 1, 7, 23, 59, tzinfo=app.cfg.tz).timestamp()))):
            got.clear()
            down[:] = [22]
            if prep:
                ck.to(2027, 1, 7, 9, 0)
                prep()
            await remind.tick(app, ck.to(*when))
            await remind.tick(app, ck.now)
            assert 22 not in got and len(got) == len(set(got)) < 4
            app.db = DB(tmp_path / "t.db")          # shu orada bot ham qayta yondi
            down.clear()
            await remind.tick(app, ck.now)
            await remind.tick(app, ck.now)
            assert sorted(got) == [10, 21, 22, 23]
        # bosh adminning ro‘yxati ham yo‘qolmaydi
        down[:], k = [ADMIN], len(env.s.sent)
        env.s.make_request = real
        monkeypatch.setattr(remind, "deliver", lambda *a, **kw: asyncio.sleep(0, False))
        assert not await remind.weekly(app, ck.to(2027, 1, 11, 9, 0))
        monkeypatch.undo()
        assert await remind.weekly(app, ck.now) and not await remind.weekly(app, ck.now) and len(env.s.sent) == k + 1
    run(go())


def test_weekly_list_of_stopped(tmp_path, monkeypatch):
    """Dushanba 9:00 da faqat bosh adminga; bot o‘chiq bo‘lsa, shu hafta keyinroq; hech kim to‘xtamagan bo‘lsa, jim."""
    async def go():
        from bot import remind
        env = Env(tmp_path)
        db, app = env.db, env.app
        ck = Clock(monkeypatch, app.cfg.tz, 2027, 1, 1, 12, 0)      # juma
        await setup(env, "11-A", "11-B")
        await new_admin(env, 60)
        t = db.add_test("1-dars testi", ["4"] * 4, list("ABCD"), [[1, 4, "Imlo"]])
        db.add_student(2, "Zokirova <Zuhra>", 20)

        async def at(*a):
            k = len(env.s.sent)
            await remind.weekly(app, ck.to(*a))
            app.db = DB(tmp_path / "t.db")
            await remind.weekly(app, ck.now)
            return env.s.sent[k:]
        assert not await at(2027, 1, 1, 12, 0) and not await at(2027, 1, 3, 12, 0) and not await at(2027, 1, 4, 8, 59)     # o‘rnatilgan hafta ham, erta tong ham jim
        out = await at(2027, 1, 4, 12, 30)
        assert [m.chat_id for m in out] == [ADMIN] and "3 ta" in text(out) and "Zokirova &lt;Zuhra&gt;: 3 kun" in text(out) and "Sobirov" not in text(out)     # ulanmagan o‘quvchi kirmaydi
        assert text(out).index("11-A") < text(out).index("11-B") and not await at(2027, 1, 5, 9, 0)
        ck.to(2027, 1, 10, 20, 0)
        await env.say(10, data=ans(*"ABCD", t=t))
        out = await at(2027, 1, 13, 21, 0)       # dushanba kuni bot o‘chiq edi
        assert "2 ta" in text(out) and "Aliyev" not in text(out)
        ck.to(2027, 1, 17, 20, 0)
        for u in (11, 20):
            await env.say(u, data=ans(*"ABCD", t=t))
        assert not await at(2027, 1, 18, 9, 0)
    run(go())


def test_warn_time():
    """Muddat eslatmasi qachon: 3 soat oldin, qisqa muddatda uchdan biri qolganda, tunda emas."""
    from bot.remind import warn_at
    tz = ZoneInfo("Asia/Tashkent")
    d = lambda day, h, m=0: dt.datetime(2027, 1, day, h, m, tzinfo=tz).timestamp()  # noqa: E731
    for opened, due, want in ((d(1, 9), d(3, 23, 59), d(3, 20, 59)), (None, d(3, 23, 59), d(3, 20, 59)), (d(1, 15), d(1, 17), d(1, 16, 20)), (d(1, 15), d(1, 16), d(1, 15, 40)),
                              (d(1, 15), d(1, 15, 20), None), (d(1, 9), d(2, 8), d(1, 21)), (d(1, 22), d(2, 10), d(2, 8)), (d(1, 22), d(1, 23, 59), None),
                              (d(1, 20, 30), d(1, 23, 59), d(1, 21)), (d(1, 9), d(2, 1), d(1, 21)), (d(1, 23), d(2, 8, 20), None)):
        assert warn_at(opened, due, tz) == want, (opened, due)


def test_deadline_warning(tmp_path, monkeypatch):
    """Faqat topshirmaganlarga, bir marta, bir nechta test bitta xabarda; muddat o‘zgarsa qaytadan; yakunlangan yoki qaytarib olinganida jim."""
    async def go():
        from bot import remind
        env = Env(tmp_path)
        db, app, tz = env.db, env.app, env.app.cfg.tz
        ck = Clock(monkeypatch, tz, 2027, 1, 4, 9, 0)
        await setup(env, "11-A", "11-B")
        db.add_student(2, "Boshqa Guruh", 20)
        db.drop("joins:new")
        a, b = (db.add_test(f"{n}-namuna", ["4"] * 4, list("ABCD"), [[1, 4, "Imlo"]]) for n in (1, 2))
        ex = db.add_test("Sertifikat 1", ["4"] * 4, list("ABCD"), [[1, 4, "Imlo"]], exam=True)
        due = dt.datetime(2027, 1, 4, 23, 59, 59, tzinfo=tz).timestamp()
        for t in (a, b, ex):
            db.set_open(t, 1, due)

        async def at(*x):
            k = len(env.s.sent)
            await remind.tick(app, ck.to(*x))
            app.db = DB(tmp_path / "t.db")
            await remind.tick(app, ck.now)
            return env.s.sent[k:]
        await env.say(10, data=ans(*"ABCD", t=a))
        await env.say(10, data=ans(*"AAAA", t=b))           # 81% dan past, lekin topshirgan
        assert not await at(2027, 1, 4, 20, 58)
        out = await at(2027, 1, 4, 20, 59)
        assert [m.chat_id for m in out] == [10, 11] and "3 soat qoldi" in text(out)
        assert "Sertifikat" in text(out, 10) and "namuna" not in text(out, 10) and text(out, 11).count("namuna") == 2 and "Bir marta topshiriladi" in text(out, 11)
        assert not await at(2027, 1, 4, 21, 30) and not db.one("SELECT 1 FROM kv WHERE k LIKE 'warn:%'")
        # muddat uzaytirildi: yangisiga yana bitta
        ck.to(2027, 1, 4, 22, 0)
        db.set_open(a, 1, dt.datetime(2027, 1, 5, 20, 0, tzinfo=tz).timestamp())
        for t in (b, ex):
            db.cancel(t, 1)
        assert not await at(2027, 1, 5, 10, 0)
        assert [m.chat_id for m in await at(2027, 1, 5, 17, 0)] == [11]
        # bot eslatma vaqtida o‘chiq edi: yonganida boradi, muddatga 15 daqiqa qolganda endi yo‘q
        for h, want in ((19, [11]), (20, [])):
            ck.to(2027, 1, 6, 9, 0)
            db.set_open(a, 1, dt.datetime(2027, 1, 6, 20, 10, tzinfo=tz).timestamp())
            assert [m.chat_id for m in await at(2027, 1, 6, h, 0)] == want
        # muddatsiz, yakunlangan va boshqa guruh
        db.set_open(a, 1, None)
        db.set_open(a, 2, dt.datetime(2027, 1, 7, 20, 0, tzinfo=tz).timestamp())
        db.x("UPDATE opens SET closed_at=1 WHERE group_id=2")
        assert not await at(2027, 1, 7, 18, 0)
    run(go())


def test_main_admin_hears_about_deletions(tmp_path):
    """Qo‘shimcha admin o‘chirsa yoki kalitni o‘zgartirsa, botdan ham, sahifadan ham bosh adminga bitta xabar; bosh adminning o‘zinikiga xabar yo‘q."""
    async def go():
        from bot import panel
        env = Env(tmp_path)
        await setup(env, "11-A", "Bo‘sh", "Yana")
        db, app = env.db, env.app
        await new_admin(env, 60)

        async def page(uid, op, **kw):
            k = len(env.s.sent)
            await panel.OPS[op](app, uid, **kw)
            while app.tasks:
                await asyncio.gather(*list(app.tasks))
            return env.s.sent[k:]

        def told(out):
            x = [m.text for m in out if getattr(m, "chat_id", 0) == ADMIN and "🔔" in (getattr(m, "text", None) or "")]
            assert all("Admin <b>U" in t for t in x) and not any("🔔" in (getattr(m, "text", None) or "") for m in out if getattr(m, "chat_id", 0) != ADMIN)
            return x
        for uid in (60, ADMIN):
            n = 1 if uid == 60 else 0

            def saw(out, *words):
                x = told(out)
                assert len(x) == n and all(w in t for t in x for w in words), (x, words)
            ids = [db.add_test(f"{i}-namuna{uid} <x>", ["4"] * 4, list("ABCD"), [[1, 4, "Imlo"]]) for i in (1, 2)]
            for t in ids:
                db.set_open(t, 1, None)
                await env.say(11, data=ans(*"ABCD", t=t))
            # kalit
            await env.tap(uid, f"k:{ids[0]}")
            saw(await env.say(uid, "1 B"), "1-savol", "A → <b>B</b>", "1 ta o‘quvchining", "&lt;x&gt;")
            assert not told(await env.say(uid, "1 B")) and not told(await env.say(uid, "1 Z"))       # o‘zgarmadi yoki xato yozildi
            await env.say(uid, "/start")
            saw(await page(uid, "set_key", tid=ids[1], i=1, key="c"), "2-savol", "B → <b>C</b>")
            # guruhdan qaytarib olish va o‘chirish
            saw(await env.tap(uid, f"un:{ids[0]}:1"), "qaytarib oldi")
            assert not told(await env.tap(uid, f"un:{ids[0]}:1"))
            saw(await page(uid, "cancel_test", tid=ids[1], gid=1), "qaytarib oldi")
            assert not told(await env.tap(uid, f"td:{ids[0]}"))                                     # hali so‘ralyapti
            saw(await env.tap(uid, f"tdd:{ids[0]}"), "testini o‘chirdi", "1 ta o‘quvchining javobi")
            assert not told(await env.tap(uid, f"tdd:{ids[0]}"))                                    # ikkinchi bosish
            saw(await page(uid, "delete_test", tid=ids[1]), "testini o‘chirdi")
            # o‘quvchi
            saw(await env.tap(uid, "sdd:3"), "Sobirov Anvar", "11-A", "chiqardi")
            saw(await env.tap(uid, "sr:3"), "qaytardi")
            saw(await page(uid, "remove", sid=3), "chiqardi")
            saw(await page(uid, "restore", sid=3), "qaytardi")
            for f in (lambda: env.tap(uid, "su:1"), lambda: page(uid, "unlink", sid=1)):
                db.x("UPDATE students SET tg_id=10 WHERE id=1")
                saw(await f(), "Aliyev Vali", "Telegramdan uzdi")
            # ota-ona
            for j, f in enumerate((lambda p: env.tap(uid, f"otdd:{p}"), lambda p: page(uid, "parent_del", pid=p))):
                db.link_parent(db.parent_code(2), 50 + j, "Ota <b>")
                saw(await f(db.parents(2)[0]["id"]), "Karimova Malika", "Ota &lt;b&gt;")
            # bo‘sh guruh
            gid = db.add_group("G1"), db.add_group("G2")
            saw(await env.tap(uid, f"gd:{gid[0]}"), "G1")
            saw(await page(uid, "group_del", gid=gid[1]), "G2")
            # matnlar fayli: kalit o‘zgarsagina
            await page(uid, "upload", items=[reading_test(1), reading_test(2)])
            assert not told(await page(uid, "upload", items=[reading_test(1), reading_test(2)]))
            r = reading_test(2)
            old = r["keys"]
            r["keys"] = ["B" if old[0] == "A" else "A", *old[1:]]
            saw(await page(uid, "upload", items=[reading_test(1), r]), "1 ta matnning", "2-ilmiy matn")
            await page(uid, "upload", items=[reading_test(2)])
    run(go())


def test_new_student_is_reported(tmp_path, monkeypatch):
    """Yangi o‘quvchi: 1 daqiqada bitta xabar, sinf birdan kirsa bitta ro‘yxat; bloklangan begona qayta kira olmaydi."""
    async def go():
        from bot import joins
        env = Env(tmp_path)
        db, app = env.db, env.app
        ck = Clock(monkeypatch, app.cfg.tz, 2027, 1, 4, 12, 0)
        await setup(env, "11-A", "11-B")
        await new_admin(env, 60)
        code = db.group(1)["code"]

        async def flush(sec):
            ck.now += dt.timedelta(seconds=sec)
            app.db = DB(tmp_path / "t.db")       # bot qayta yonsa ham yo‘qolmaydi
            k = len(env.s.sent)
            await joins.flush(app)
            await joins.flush(app)
            return env.s.sent[k:]

        async def enter(uid, name, start="/start", group=None):
            await env.say(uid, start)
            await env.phone(uid)
            out = await env.say(uid, name)
            return await env.tap(uid, f"gr:{group}") if group else out
        keys = lambda m: [b.callback_data for r in m.reply_markup.inline_keyboard for b in r]  # noqa: E731
        # ro‘yxatdagi ikki o‘quvchi ulandi
        assert not await flush(50)
        out = await flush(11)
        assert [m.chat_id for m in out] == [ADMIN, 60] and "2 ta yangi" in text(out, ADMIN) and text(out, ADMIN).count("ro‘yxatingizda bor edi") == 2 and "havolasisiz" not in text(out)
        assert not await flush(600)
        # begona: havolasiz kirib, guruhni o‘zi tanladi
        await enter(70, "Begona Odam", group=1)
        out = await flush(61)
        sid = db.by_tg(70)["id"]
        assert "Begona Odam" in text(out, 60) and "+9989070" in text(out, ADMIN) and "11-A" in text(out) and "havolasisiz" in text(out) and keys(out[0]) == [f"jn:{sid}"] and not out[0].disable_notification
        for who in (70, 10):
            assert not await env.tap(who, f"jn:{sid}") and not await env.tap(who, f"jb:{sid}")
        out = await env.tap(60, f"jn:{sid}")
        assert keys(out[-1]) == [f"jb:{sid}", f"jk:{sid}", "jx"] and db.by_tg(70)
        out = await env.tap(60, f"jb:{sid}")
        assert not db.by_tg(70) and "blokladi" in text(out, ADMIN) and "🔔" in text(out, ADMIN)
        assert "allaqachon" in str(await env.tap(ADMIN, f"jn:{sid}")) and "allaqachon" in text(await env.tap(ADMIN, f"jb:{sid}"))
        # qayta kira olmaydi: start, havola, eski tugma, boshqa Telegramdan shu raqam
        for t in ("/start", f"/start {code}", "salom", "Begona Odam"):
            assert "ro‘yxatdan o‘ta olmaysiz" in text(await env.say(70, t)), t
        await env.phone(70)
        await env.tap(70, "gr:1")
        await env.say(71, f"/start {code}")
        m = env.msg(71).model_copy(update={"contact": Contact(phone_number="9989070", first_name="U", user_id=71)})
        assert "ro‘yxatdan o‘ta olmaysiz" in text(await env.feed(Update(update_id=env.n, message=m)))
        assert not db.by_tg(70) and not db.by_tg(71) and not await flush(600)
        # blokdan chiqarish
        assert "jl" in str(await env.say(ADMIN, B_GROUPS))
        out = await env.tap(ADMIN, "jl")
        assert "Begona Odam" in str(out)
        await env.tap(ADMIN, f"ju:{db.blocked_all()[0]['id']}")
        assert not db.blocked_all() and "jl" not in str(await env.tap(ADMIN, "gl"))
        await enter(70, "Begona Odam", f"/start {code}")
        out = await flush(61)
        assert "avval ham shu botda" in text(out) and "havolasisiz" not in text(out)
        # faqat chiqarish: o‘zi qayta kira oladi; bloklab, «Qaytarish» bosilsa blok ham ketadi
        await env.tap(ADMIN, f"jk:{sid}")
        assert not db.by_tg(70) and not db.blocked_all()
        await enter(70, "Begona Odam", f"/start {code}")
        await env.tap(ADMIN, f"jb:{sid}")
        await env.tap(ADMIN, f"sr:{sid}")
        assert db.by_tg(70) and not db.blocked_all()
        await flush(600)
        # 25 kishilik sinf 4 daqiqada: har adminga bir necha xabar, 25 ta emas
        out = []
        for i in range(25):
            await enter(100 + i, f"Sinf Bola{chr(97 + i)}", f"/start {code}")
            out += await flush(10)
        out += await flush(61)
        mine = [m for m in out if m.chat_id == ADMIN]
        assert len(mine) <= 3 and sum(len(keys(m)) for m in mine) == 25 and max(len(keys(m)) for m in mine) <= joins.PAGE
        # tunda ovozsiz; xabargacha chiqarilgan o‘quvchi kirmaydi
        ck.to(2027, 1, 5, 2, 0)
        await enter(200, "Tungi Mehmon", f"/start {code}")
        await enter(201, "Ketgan Mehmon", f"/start {code}")
        db.remove(db.by_tg(201)["id"])
        out = await flush(61)
        assert out[0].disable_notification and "Ketgan" not in text(out) and "👤" in text(out)
        # aloqa uzildi: ikkinchi adminga keyin boradi, birinchisiga qaytarilmaydi
        await enter(202, "Yangi Mehmon", f"/start {code}")
        real, got, down = joins.deliver, [], [60]

        async def flaky(app_, uid, t, **kw):
            if uid in down:
                return False
            got.append(uid)
            return await real(app_, uid, t, **kw)
        monkeypatch.setattr(joins, "deliver", flaky)
        await flush(61)
        assert got == [ADMIN]
        down.clear()
        await flush(15)
        assert got == [ADMIN, 60]
    run(go())

