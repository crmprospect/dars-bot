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
from aiogram.types import CallbackQuery, Chat, Document, File, Message, Update, User, WebAppData

from bot import grading as g
from bot import report
from bot.app import B_GROUPS, App
from bot.config import Config
from bot.db import DB
from bot.main import dispatcher

ADMIN = 1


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
        return Message(message_id=self.n, date=date or dt.datetime.now(dt.timezone.utc), chat=Chat(id=uid, type="private"),
                       from_user=User(id=uid, is_bot=False, first_name="U"), text=text,
                       web_app_data=WebAppData(data=json.dumps(data), button_text="b") if data else None)

    async def say(self, uid, text=None, data=None, date=None):
        m = self.msg(uid, text, data, date)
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
    from bot import admin, student
    for r in (admin.r, student.r):
        r._parent_router = None
    return dispatcher(app)


def text(ms, uid=None):
    return "\n".join(m.text for m in ms if getattr(m, "text", None) and (uid is None or getattr(m, "chat_id", None) == uid))


def buttons(ms, uid):
    kb = [m for m in ms if getattr(m, "chat_id", 0) == uid][-1].reply_markup.keyboard
    return [b.text for r in kb for b in r if b.web_app]


TEST = {"k": "test", "title": "1-dars <testi>", "types": "4*2,6*1,w*1", "keys": ["A", "B", "F", "O‘tkan kunlar/Mehrob"],
        "topics": [[1, 2, "Fonetika"], [3, 4, "Adabiyot & nazariya"]]}


def ans(*a, t=1):
    return {"k": "ans", "t": t, "a": list(a)}


async def setup(env, *groups):
    for i, name in enumerate(groups or ("11-A",), 1):
        await env.tap(ADMIN, "gnew")
        await env.say(ADMIN, name)
    await env.tap(ADMIN, "ga:1")
    await env.say(ADMIN, "1. Aliyev Vali\n2. Karimova Malika\n\nSobirov Anvar")
    code = env.db.group(1)["code"]
    for uid, sid in ((10, 1), (11, 2)):
        out = await env.say(uid, f"/start {code}")
        assert "tanlang" in text(out)
        await env.tap(uid, f"me:{sid}:{code}")
    return code


def run(coro):
    asyncio.run(coro)


def test_full_flow(tmp_path):
    async def go():
        env = Env(tmp_path)
        code = await setup(env)
        # band ismni boshqa odam ololmaydi
        await env.tap(12, f"me:1:{code}")
        assert env.db.by_tg(12) is None
        out = await env.say(ADMIN, data=TEST)
        assert "saqlandi" in text(out)
        # ochilmagan testga javob o‘tmaydi
        assert "ochiq emas" in text(await env.say(10, data=ans("A", "B", "F", "x")))
        out = await env.tap(ADMIN, "d:1:1:-1")
        assert "oldindan" in text(out, 10)
        url = [m for m in out if getattr(m, "chat_id", 0) == 10][0].reply_markup.keyboard[0][0].web_app.url
        assert "s=4%2A2%2C6%2A1%2Cw%2A1" in url and "Mehrob" not in url
        out = await env.say(10, data=ans("A", "B", "F", " o'tkan  KUNLAR. "))
        assert "4/4" in text(out) and "Mehrob" not in text(out)
        assert "allaqachon" in text(await env.say(10, data=ans("A", "A", "A", "")))
        out = await env.tap(ADMIN, "d:1:1:1")
        assert "23:59" in text(out, 11) and not text(out, 10)
        out = await env.say(11, data=ans("A", "", "C", "boshqa"))
        assert "1/4" in text(out) and "Belgilanmagan javoblar: 1" in text(out)
        # muddat tugadi
        env.db.x("UPDATE opens SET due=?", time.time() - 5)
        k = len(env.s.sent)
        await env.app.tick()
        await env.app.tick()
        out = env.s.sent[k:]
        rep = text(out, ADMIN)
        assert rep.count("muddat tugadi") == 1
        assert sum(type(m).__name__ == "SendPhoto" for m in out) == 1
        assert "Topshirdi: <b>2/3</b>" in rep and "Sobirov Anvar" in rep and "62%" in rep
        assert "Adabiyot &amp; nazariya 0%" in rep
        assert "to‘g‘ri: <b>F</b>" in text(out, 11)
        # kech qolgan o‘quvchi
        await env.say(13, f"/start {code}")
        await env.tap(13, f"me:3:{code}")
        assert "muddat tugagan" in text(await env.say(13, data=ans("A", "B", "F", "x")))
        # bot o‘chiq turganda muddat ichida kelgan javob qabul qilinadi
        ok = dt.datetime.fromtimestamp(time.time() - 60, dt.timezone.utc)
        assert "qabul qilindi" in text(await env.say(13, data=ans("A", "B", "F", "x"), date=ok))
    run(go())


def test_all_submitted_closes_and_key_hidden(tmp_path):
    async def go():
        env = Env(tmp_path)
        code = await setup(env, "11-A", "11-B")
        await env.say(13, f"/start {code}")
        await env.tap(13, f"new:{code}")
        assert "to‘liq" in text(await env.say(13, "Ali"))
        await env.say(13, "Yangi Bola")
        env.db.x("UPDATE students SET active=0 WHERE id=3")
        await env.say(ADMIN, data=TEST)
        await env.tap(ADMIN, "d:1:1:0")
        await env.tap(ADMIN, "d:1:2:-1")
        await env.say(10, data=ans("A", "B", "F", "x"))
        await env.say(11, data=ans("A", "B", "F", "x"))
        out = await env.say(13, data=ans("B", "B", "F", "x"))
        assert "hamma topshirdi" in text(out, ADMIN)
        assert "Xato savollar: 1, 4" in text(out, 13) and "to‘g‘ri:" not in text(out, 13)
    run(go())


def test_admin_guard_and_key_fix(tmp_path):
    async def go():
        env = Env(tmp_path)
        await setup(env)
        assert not env.db.tests()
        await env.say(10, data=TEST)
        await env.tap(10, "gnew")
        assert await env.say(10, B_GROUPS) == [] and not env.db.tests()
        await env.say(ADMIN, data=TEST)
        await env.tap(ADMIN, "k:1")
        assert "varianti yo‘q" in text(await env.say(ADMIN, "1 F"))
        await env.say(ADMIN, "1 d")
        assert env.db.test(1)["keys"][0] == "D"
        await env.tap(ADMIN, "dd:1:1")
        assert "tushunarsiz" in text(await env.say(ADMIN, "40.12"))
        assert "gacha" in text(await env.say(ADMIN, "28.02 20:00"))
        for d in ("gl", "g:1", "gs:1", "s:1", "tl", "t:1", "o:1:1", "r:1:1", "end:1:1", "td:1", "tdd:1", "t:1", "o:1:1", "su:1", "sd:1"):
            assert await env.tap(ADMIN, d), d
        assert not env.db.tests()
    run(go())


def test_levels_from_file(tmp_path):
    async def go():
        env = Env(tmp_path)
        await setup(env)
        env.s.file = json.dumps([{**TEST, "level": 1}, {**TEST, "level": 2, "types": "w*2", "keys": ["bir", "ikki"], "topics": []}]).encode()
        m = env.msg(ADMIN).model_copy(update={"document": Document(file_id="f", file_unique_id="f", file_name="t.json")})
        out = await env.feed(Update(update_id=env.n, message=m))
        assert text(out).count("✅ Test saqlandi") == 2
        out = await env.feed(Update(update_id=env.n, message=m))
        assert text(out).count("allaqachon bor") == 2 and len(env.db.tests()) == 2
        for sid in (1, 2, 3):       # hammaga 1-daraja
            await env.tap(ADMIN, f"lvs:{sid}")
        env.app.relevel.clear()
        out = await env.tap(ADMIN, "d:1:1:0")
        assert buttons(out, 10) == ["✍️ 1-dars <testi>, 1-daraja"]
        # Malika 2-darajaga o‘tkazildi: tugmasi yangilanadi, eski titul qabul qilinmaydi
        await env.tap(ADMIN, "lv:1")
        await env.tap(ADMIN, "lvs:2")
        k = len(env.s.sent)
        await env.app.flush_levels()
        assert len(env.s.sent) == k
        await env.app.flush_levels(0)
        await env.app.flush_levels(0)
        assert len(env.s.sent) == k + 1 and buttons(env.s.sent[k:], 11) == ["✍️ 1-dars <testi>, 2-daraja"]
        assert "mos emas" in text(await env.say(11, data=ans("A", "B", "F", "x")))
        assert "2/2" in text(await env.say(11, data=ans("bir", "ikki", t=2)))
        assert "allaqachon" in text(await env.say(11, data=ans("bir", "ikki", t=2)))
        out = await env.say(10, data=ans("A", "B", "F", "x"))
        assert "hamma topshirdi" not in text(out)          # Sobirov hali topshirmagan
        env.db.x("UPDATE opens SET due=?", time.time() - 5)
        k = len(env.s.sent)
        await env.app.tick()
        out = env.s.sent[k:]
        rep = text(out, ADMIN)
        assert rep.count("muddat tugadi") == 1 and rep.count("Yubormaganlar (1)") == 1
        assert "Topshirdi: <b>1/2</b>" in rep and "Topshirdi: <b>1/1</b>" in rep
        assert sum(type(x).__name__ == "SendPhoto" for x in out) == 2
        assert "2-daraja</b> yakunlandi" in text(out, 11) and "1-daraja" not in text(out, 11)
        # ro‘yxat orqali daraja
        await env.tap(ADMIN, "ga:1")
        await env.say(ADMIN, "Yangi Bola 2\nAliyev Vali 2")
        assert [x["level"] for x in env.db.students(1)] == [2, 2, 1, 2]
        for d in ("tl", "t:1", "t:2", "o:1:1", "k:2", "r:2:1", "tdd:1", "t:1", "t:2", "tl"):
            assert await env.tap(ADMIN, d), d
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
        assert "Tayyor: 1-dars testi, 1-daraja" in text(out) and "t.me/dars_bot?start=" in text(out)
        assert buttons(out, ADMIN) == both + ["➕ Yangi test"]
        assert out[-1].reply_markup.keyboard[0][1].text == both[1]        # ikkala daraja bir qatorda
        # ustoz sinovi saqlanmaydi
        out = await env.say(ADMIN, data=ans("bir", "IKKI", "x", t=2))
        assert "1,5/2" in text(out) and "2b. siz: x, to‘g‘ri: <b>uch</b>" in text(out)
        assert not env.db.one("SELECT 1 FROM subs")
        code = env.db.groups()[0]["code"]
        # ustoz o‘z havolasini bosib, keyin menyuni bossa, menyu ism deb olinmaydi
        await env.say(ADMIN, f"/start {code}")
        assert "Holat:" in text(await env.say(ADMIN, "⏰ Muddat va natijalar")) and not env.db.by_tg(ADMIN)
        assert "Mening guruhim" in text(await env.say(ADMIN, B_GROUPS)) and not env.db.by_tg(ADMIN)
        assert "Server yuklamasi" in text(await env.say(ADMIN, "/holat"))
        for uid in (10, 11, 12):
            await env.say(uid, f"/start {code}")
            if uid > 10:
                await env.tap(uid, f"new:{code}")
            out = await env.say(uid, f"Familiya Ism{uid}")
            assert buttons(out, uid) == both and "Darajangizni tanlang" in text(out)
        out = await env.say(10, data=ans("bir", "ikki", "uch", t=2))
        assert "2/2" in text(out) and not buttons(out, 10)
        await env.say(11, data=ans("A", "B", "F", "x", t=1))
        out = await env.tap(ADMIN, "tl")
        assert out[-1].reply_markup.inline_keyboard[0][0].callback_data == "o:1:1"
        await env.tap(ADMIN, "d:1:1:1")
        out = await env.tap(ADMIN, "end:1:1")
        rep = text(out, ADMIN)
        assert rep.count("Topshirdi: <b>1 kishi</b>") == 2 and rep.count("Yubormaganlar (1)") == 1 and "Ism12" in rep
        assert sum(type(m).__name__ == "SendPhoto" for m in out) == 2
        # qayta ishga tushish: takror qo‘shilmaydi; kalit tuzatilsa yangilanadi; o‘chirilgan test qaytmaydi
        assert seed.load(env.app) == [] and len(env.db.tests()) == 2
        lesson[0]["keys"][0] = "C"
        (d / "1.enc").write_bytes(Fernet(key).encrypt(json.dumps(lesson).encode()))
        assert seed.load(env.app) == ["1-dars testi, 1-daraja"] and env.db.test(1)["keys"][0] == "C"
        await env.tap(ADMIN, "tdd:2")
        assert seed.load(env.app) == [] and len(env.db.tests()) == 1
        await env.tap(ADMIN, "gnew")
        await env.say(ADMIN, "Ikkinchi")
        assert env.db.open_(1, 2)
    run(go())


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


def test_norm_keeps_spelling():
    assert g.norm("tong") != g.norm("to‘ng") and g.norm("!") == "!"


def test_parse_rejects():
    for bad in ({**TEST, "keys": ["A"]}, {**TEST, "types": "9*4"}, {**TEST, "title": " "},
                {**TEST, "topics": [[3, 9, "x"]]}, {**TEST, "keys": ["A", "E", "F", "x"]}):
        with pytest.raises(ValueError):
            g.parse_test(bad)


def test_split():
    assert all(len(p) <= 4001 for p in report.split("\n".join(["a" * 90] * 200)))
