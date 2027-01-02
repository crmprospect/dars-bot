"""O‘quvchining o‘z sahifasi: kirish, faqat o‘z ma’lumoti, javob yuborish va chatdagi «Sahifam» tugmasi."""
import asyncio
import json
import time

import pytest

from bot import grading as g
from bot import mypage, panel
from tests.test_flow import ADMIN, Env, init_data, run, text

T20 = dict(types=["4"] * 20, keys=["A"] * 20, topics=[[1, 10, "Fonetika"], [11, 20, "Imlo"]])


@pytest.fixture(autouse=True)
def hour(monkeypatch):
    monkeypatch.setattr(g, "RETRY_WAIT", 3600)


def make(tmp_path):
    """Guruhda ikki o‘quvchi (10, 11), 3 tadan dars, 2 ta matn, MS va sertifikat."""
    env = Env(tmp_path)
    db = env.db
    env.app.cfg.panel_url = "https://panel.uz"
    gid = db.add_group("11-A")
    for lv in (1, 2):
        for n in (1, 2, 3):
            db.add_test(f"{n}-dars testi", *T20.values(), level=lv)
    db.add_test("1-MS test namunasi", *T20.values())
    db.add_test("1-sertifikat testi", ["4"] * 20, ["A"] * 20, [], exam=True)
    for n in (1, 2):
        db.add_test(f"{n}-ilmiy matn", ["4"] * 5, list("ABCDA"), [[1, 5, "Perifraz"]], body={"nom": "x", "muallif": "", "matn": [["", "y"]], "jadval": None, "lugat": "", "savollar": [], "web": f"fayl{n}.maxfiy{n}"})
    a, b = db.add_student(gid, "Karimova Malika", 10, phone="+998901"), db.add_student(gid, "Aliyev Vali", 11, phone="+998902")
    return env, gid, a, b


def tid(db, title, level=0):
    return next(t["id"] for t in db.tests() if t["title"].startswith(title) and t["level"] == level)


async def settle(app):
    while app.tasks:
        await asyncio.gather(*list(app.tasks))


def right(n):
    return ["A"] * n + ["B"] * (20 - n)


def test_only_own_data_over_http(tmp_path):
    """Haqiqiy HTTP: imzosiz kira olmaydi, o‘quvchi ustozning birorta amalini bajara olmaydi, kalit va begona ism chiqmaydi."""
    async def go():
        from aiohttp import ClientSession
        env, gid, a, b = make(tmp_path)
        r = await panel.start(env.app, "127.0.0.1", 0)
        port = r.addresses[0][1]
        async with ClientSession() as s:
            async def ask(uid, op, auth=None, **kw):
                async with s.post(f"http://127.0.0.1:{port}/api", json={"op": op, **kw}, headers={"X-Init": init_data(uid) if auth is None else auth}) as x:
                    return x.status, await x.json()
            for bad in ("", "user=%7B%22id%22%3A10%7D&hash=00", init_data(10, token="999:" + "B" * 35), init_data(10, age=25 * 3600), init_data(77)):
                assert (await ask(10, "my_home", bad))[0] == 403
            for name in panel.OPS:      # ustozning hamma amali yopiq
                assert (await ask(10, name, sid=b, gid=gid, tid=1))[0] == 403, name
            assert (await ask(10, "yo‘q"))[0] == 403
            st, d = await ask(10, "my_home", sid=b)      # begona raqam qo‘shilsa ham so‘rov o‘tmaydi
            assert st == 400
            st, d = await ask(10, "my_home")
            raw = json.dumps(d, ensure_ascii=False)
            assert st == 200 and d["ok"]["name"] == "Karimova Malika" and "Aliyev" not in raw and "keys" not in raw and "maxfiy" not in raw and "+998" not in raw
            for t in env.db.tests():
                st, d = await ask(10, "my_test", tid=t["id"])
                raw = json.dumps(d)
                assert "keys" not in raw and ("maxfiy" in raw) == (t["title"] == "1-ilmiy matn"), t["title"]       # qulf matnning ochish kaliti berilmaydi
                assert ("types" in raw) == (g.order(t["title"])[2] == 1 and bool(g.line(t))), t["title"]
            assert (await ask(ADMIN, "home"))[0] == 200 and (await ask(ADMIN, "my_home"))[0] == 400       # ustoz o‘quvchi emas
            env.db.remove(a)
            assert (await ask(10, "my_home"))[0] == 403        # chiqarilgan o‘quvchiga shu zahoti yopiladi
        await r.cleanup()
    run(go())


def test_send_from_page(tmp_path):
    """Javob sahifadan: chatdagi qoidalar, natija saqlanadi, chatga ham boradi, navbat siljiydi."""
    async def go():
        env, gid, a, b = make(tmp_path)
        app, db = env.app, env.db
        one, two = tid(db, "1-dars", 1), tid(db, "2-dars", 1)
        h = await mypage.my_home(app, 10)
        ln = next(x for x in h["lines"] if x["sec"] == "d" and x["level"] == 1)
        assert [i[1:] for i in ln["items"]] == [[1, None, False], [2, None, False], [3, None, False]] and ln["cur"] == one and h["avg"] is None and not h["done"]
        assert [o["title"] for o in h["open"]] == ["1-dars, 1-daraja", "1-dars, 2-daraja", "1-ilmiy matn"]
        with pytest.raises(mypage.Bad, match="Avval «1-dars testi, 1-daraja»"):
            await mypage.my_send(app, 10, two, right(20))
        with pytest.raises(mypage.Bad, match="o‘qilmadi"):
            await mypage.my_send(app, 10, one, ["A"] * 3)
        assert not db.attempts(one, a) and not env.s.sent
        r = await mypage.my_send(app, 10, one, right(12))
        assert r["hist"][-1][1] == 60 and not r["ok"] and r["state"] == "open" and r["again"] > time.time() + 3500 and r["hist"][-1][2] == "13, 14, 15, 16, 17, 18, 19, 20"      # o‘tmasa ham raqami aytiladi
        assert r["last"] == [["Fonetika", 100, "1–10-savollar"], ["Imlo", 20, "11–20-savollar"]]
        await settle(app)
        assert "60%" in text(env.s.sent, 10) and "Xato savollar: 13, 14" in text(env.s.sent, 10) and any(type(m).__name__ == "SendPhoto" and m.chat_id == 10 for m in env.s.sent)
        with pytest.raises(mypage.Bad, match="Qayta yuborish soat"):       # ikki marta bosilgan yoki erta
            await mypage.my_send(app, 10, one, right(20))
        assert len(db.attempts(one, a)) == 1
        db.x("UPDATE attempts SET at=at-3700")
        r = await mypage.my_send(app, 10, one, right(18))
        await settle(app)
        assert r["ok"] and r["state"] == "done" and [x[1:] for x in r["hist"]] == [[60, "13, 14, 15, 16, 17, 18, 19, 20"], [90, "19, 20"]] and ["Imlo", 20] in r["prev"]
        h = await mypage.my_home(app, 10)
        assert h["avg"] == 90 and h["done"][0]["tries"] == 2 and next(x for x in h["lines"] if x["level"] == 1)["cur"] == two
        with pytest.raises(mypage.Bad, match="qayta topshirish shart emas"):
            await mypage.my_send(app, 10, one, right(20))
        assert (await mypage.my_home(app, 11))["avg"] is None and not db.attempts(one, b)
    run(go())


def test_text_from_page(tmp_path):
    async def go():
        env, gid, a, b = make(tmp_path)
        app, db = env.app, env.db
        t, t2 = tid(db, "1-ilmiy"), tid(db, "2-ilmiy")
        with pytest.raises(mypage.Bad, match="o‘qilmadi"):
            await mypage.my_send(app, 10, t, ["A", "B", "C", "D", ""])
        with pytest.raises(mypage.Bad, match="Avval «1-ilmiy matn»"):
            await mypage.my_send(app, 10, t2, list("ABCDA"))
        r = await mypage.my_send(app, 11, t, list("BBCDB"))
        await settle(app)
        assert not r["ok"] and r["hist"][0][2] == "1, 5" and "Xato savollar: 1, 5" in text(env.s.sent, 11)
        r = await mypage.my_send(app, 10, t, list("ABCDB"))
        await settle(app)
        assert r["pct"] == 80 and r["ok"] and r["hist"][0][2] == "5"
        m = env.s.sent[-1]
        assert m.chat_id == 10 and m.disable_notification and "4/5" in m.text and "2-ilmiy matn" in json.dumps([b.text for r in m.reply_markup.keyboard for b in r])
        db.x("UPDATE attempts SET at=at-3700")
        r = await mypage.my_send(app, 11, t, list("ABCDA"))        # hammasi to‘g‘ri: oldingi urinishdagi xatolar ham ko‘rinib turadi
        assert r["ok"] and [x[1:] for x in r["hist"]] == [[60, "1, 5"], [100, ""]]
    run(go())


def test_given_tests_and_exam(tmp_path):
    """Ustoz ochgan testlar: muddat, bir marta topshirish, ball test tugagach."""
    async def go():
        env, gid, a, b = make(tmp_path)
        app, db = env.app, env.db
        ms, ex = tid(db, "1-MS"), tid(db, "1-sertifikat")
        with pytest.raises(mypage.Bad, match="ochiq emas"):
            await mypage.my_test(app, 10, ms)
        db.set_open(ms, gid, time.time() + 7200)
        db.set_open(ex, gid, time.time() + 7200)
        h = await mypage.my_home(app, 10)
        assert [(x["title"], x["ended"], x["pct"]) for x in h["given"]] == [("1-MS test namunasi", False, None), ("1-sertifikat", False, None)]
        r = await mypage.my_send(app, 10, ex, right(5))
        await mypage.my_send(app, 11, ex, right(15))
        assert r["ok"] and r["ball"] == "" and r["hist"][0][2] is None        # xato raqamlari va ball test tugagunicha aytilmaydi
        with pytest.raises(mypage.Bad, match="bir marta"):
            await mypage.my_send(app, 10, ex, right(20))
        await app.finish_exam(ex, [gid], "tugadi")
        assert (await mypage.my_test(app, 11, ex))["hist"][0][2] == "16, 17, 18, 19, 20"
        assert "ball" in next(x for x in (await mypage.my_home(app, 11))["given"] if x["id"] == ex)["ball"]
        db.x("UPDATE students SET joined=joined-86400")
        db.x("UPDATE opens SET due=? WHERE test_id=?", time.time() - 5, ms)
        with pytest.raises(mypage.Bad, match="vaqti tugagan"):
            await mypage.my_send(app, 10, ms, right(20))
        await app.finish(ms, gid, "tugadi")
        assert (await mypage.my_test(app, 10, ms))["state"] == "ended" and next(x for x in (await mypage.my_home(app, 10))["given"] if x["id"] == ms)["ended"]
        await settle(app)
    run(go())


def test_newcomer_level_and_start(tmp_path):
    async def go():
        env, gid, a, b = make(tmp_path)
        env.db.x("UPDATE students SET start=2, level=1 WHERE id=?", a)
        h = await mypage.my_home(env.app, 10)
        assert h["start"] == 2 and [[i[1] for i in x["items"]] for x in h["lines"] if x["sec"] == "d"] == [[2, 3]]
        for t in env.db.tests():
            env.db.x("DELETE FROM tests WHERE id=?", t["id"])
        h = await mypage.my_home(env.app, 10)
        assert h["lines"] == h["open"] == h["given"] == h["done"] == []
    run(go())


def test_menu_button(tmp_path):
    """Tugma: ulangan o‘quvchida bor, chiqarilganida yo‘q, ustoznikiga tegilmaydi, ikki marta qo‘yilmaydi, sahifa o‘chsa qaytadi."""
    async def go():
        env, gid, a, b = make(tmp_path)
        app, db = env.app, env.db
        db.add_student(gid, "Ustoz O‘zi", ADMIN)
        db.add_student(gid, "Ulanmagan Bola")
        got = lambda: {m.chat_id: getattr(m.menu_button.web_app, "url", None) if m.menu_button.type == "web_app" else None for m in env.s.sent if type(m).__name__ == "SetChatMenuButton"}  # noqa: E731
        await mypage.sync(app)
        assert set(got()) == {10, 11} and "sahifam.html?api=https%3A%2F%2Fpanel.uz" in got()[10]
        env.s.sent.clear()
        await mypage.sync(app)
        assert not env.s.sent
        db.remove(b)
        await mypage.sync(app)
        assert got() == {11: None}
        env.s.sent.clear()
        await env.say(12, "/start")
        await env.phone(12)
        ms = await env.say(12, "Yangi Bola")
        assert "«Sahifam»" in text(ms, 12) and 12 in got() and got()[12]
        app.cfg.panel_url = ""
        env.s.sent.clear()
        await mypage.sync(app)
        assert got() == {10: None, 12: None} and db.get("sahifam") == "{}"
        env.s.sent.clear()
        await env.say(13, "/start")
        await env.phone(13)
        assert "Sahifam" not in text(await env.say(13, "Boshqa Bola"), 13) and not got()
    run(go())


def test_menu_button_when_telegram_is_down(tmp_path, monkeypatch):
    async def go():
        env, gid, a, b = make(tmp_path)
        real = env.s.make_request

        async def down(*x, **k):
            raise OSError("tarmoq yo‘q")
        env.s.make_request = down
        await mypage.sync(env.app)
        assert not env.db.get("sahifam")
        env.s.make_request = real
        await mypage.sync(env.app)
        assert set(json.loads(env.db.get("sahifam"))) == {"10", "11"}
    run(go())
