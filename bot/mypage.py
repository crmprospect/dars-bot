"""O‘quvchining o‘z sahifasi (docs/sahifam.html): darslari, matnlari, natijalari va navbatdagi testi. So‘rovlar boshqaruv sahifasi bilan
bitta manzilga keladi, imzoni panel.py tekshiradi. Bu yerdagi har amal faqat so‘ragan o‘quvchining o‘z ma’lumotini beradi: kimniki ekani
so‘rovdan emas, Telegram imzosidan olinadi. To‘g‘ri javoblar sahifaga hech qachon yuborilmaydi."""
import datetime as dt
import html
import json
import logging
import re
import time
from types import SimpleNamespace
from urllib.parse import urlencode

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import MenuButtonDefault, MenuButtonWebApp, WebAppInfo

from . import exam, progress
from . import grading as g
from .app import WEB_VERSION

log = logging.getLogger("dars")
OPS = {}
BUTTON = "Sahifam"
BATCH = 20                  # bir tekshiruvda (15 soniya) shuncha o‘quvchining tugmasi yangilanadi


class Bad(Exception):
    """Sahifada ko‘rsatiladigan izoh."""


def op(f):
    OPS[f.__name__] = f
    return f


# ---------------- chatdagi «Sahifam» tugmasi
def url(app) -> str:
    return f"{app.cfg.web_url}sahifam.html?" + urlencode({"api": app.cfg.panel_url, "v": WEB_VERSION})


async def button(app, uid, on=True) -> bool:
    """Tugmani qo‘yadi yoki oladi. False: Telegram javob bermadi, keyinroq qayta uriniladi."""
    try:
        await app.bot.set_chat_menu_button(chat_id=uid, menu_button=MenuButtonWebApp(text=BUTTON, web_app=WebAppInfo(url=url(app))) if on else MenuButtonDefault())
    except (TelegramBadRequest, TelegramForbiddenError) as ex:      # botni bloklagan: qayta urinish befoyda
        log.warning("«%s» tugmasi qo‘yilmadi %s: %s", BUTTON, uid, ex)
    except Exception as ex:
        log.warning("«%s» tugmasi keyinga qoldi: %s", BUTTON, ex)
        return False
    have = json.loads(app.db.get("sahifam") or "{}")
    have.pop(str(uid), None)
    app.db.put("sahifam", json.dumps({**have, **({str(uid): url(app)} if on else {})}))
    return True


async def sync(app):
    """Botga ulangan har o‘quvchida tugma bo‘lsin, chiqarilganida qolmasin. Ustozning «Boshqaruv» tugmasiga tegilmaydi."""
    have = json.loads(app.db.get("sahifam") or "{}")
    want = {str(r["tg_id"]) for r in app.db.all("SELECT tg_id FROM students WHERE active=1 AND tg_id IS NOT NULL") if not app.is_admin(r["tg_id"])} if app.cfg.panel_url else set()
    for uid in [u for u in want if have.get(u) != url(app)][:BATCH] + [u for u in have if u not in want][:BATCH]:
        if uid not in want and app.is_admin(int(uid)):
            app.db.put("sahifam", json.dumps({k: v for k, v in json.loads(app.db.get("sahifam")).items() if k != uid}))
        elif not await button(app, int(uid), uid in want):
            return


# ---------------- yordamchi
def me(app, uid):
    s = app.db.by_tg(uid)
    if not s:
        raise Bad("Siz guruhda emassiz. Botda /start ni bosing yoki ustozga ayting.")
    return s


def short(t) -> str:
    return g.name(t).replace(" testi", "")


def ball(app, t, sid, exams) -> str:
    """Sertifikat balli: test hamma guruhda tugagandan keyin chiqadi."""
    if not t["exam"] or not app.db.fully_closed(t["id"]):
        return ""
    if t["id"] not in exams:
        exams[t["id"]] = exam.build(app.db, t)
    r = exams[t["id"]].of(sid)
    return f"{r[1].ball} ball" + (f", {r[1].grade} daraja" if r[1].grade else "") if r and r[1].t is not None else ""


def plain(s) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s))


# ---------------- sahifa
@op
async def my_home(app, uid):
    st, now, db, exams = me(app, uid), time.time(), app.db, {}
    x = progress.student(db, st, 0, app.cfg.tz, exams)
    last = {r["test_id"]: (r["m"], r["n"]) for r in db.all("SELECT test_id, MAX(at) m, COUNT(*) n FROM attempts WHERE student_id=? GROUP BY test_id", st["id"])}
    agenda = [(o, db.test(o["test_id"])) for o in db.agenda(st, now)]
    best = {i: b[1] for i in last if (t := db.test(i)) and (b := db.best(t, st["id"]))}
    lines = {}
    for t in db.always():
        p = best.get(t["id"])
        if not db.applies(t, st) or db.before(t, st) and (p is None or p < g.need(t)):
            continue
        ln = lines.setdefault(g.line(t), {"sec": g.section(t), "level": t["level"], "items": [], "cur": None,
                                          "name": f"{(w := g.word(t['title']))[0].upper()}{w[1:]}lar" if t["body"] else f"{t['level']}-daraja" if t["level"] else "Darslar"})
        ln["items"].append([t["id"], g.order(t["title"])[2] or len(ln["items"]) + 1, p, p is not None and p >= g.need(t)])
    for o, t in agenda:
        if g.line(t) in lines:
            lines[g.line(t)]["cur"] = t["id"]
    opens = {o["test_id"]: o for o in db.opens(st["group_id"])}
    given = []
    for i in sorted(opens.keys() | {i for i in best if not g.line(db.test(i))}, key=lambda i: g.order(db.test(i)["title"])):
        t, o = db.test(i), opens.get(i)
        end = o and (o["due"] or o["closed_at"])
        if i not in best and (not o or end and end < st["joined"]):
            continue
        given.append({"id": i, "title": short(t), "sec": g.section(t), "due": o and o["due"], "ended": not o or bool(o["closed_at"]) or bool(end and end <= now),
                      "pct": best.get(i), "ok": i in best and (bool(t["exam"]) or best[i] >= g.need(t)), "ball": ball(app, t, st["id"], exams)})
    done = [{"id": i, "title": short(t), "sec": g.section(t), "pct": best[i], "ok": bool(t["exam"]) or best[i] >= g.need(t), "at": last[i][0], "tries": last[i][1],
             "ball": ball(app, t, st["id"], exams)} for i in sorted(best, key=lambda i: -last[i][0]) if (t := db.test(i))]
    return {"now": now, "sid": st["id"], "name": st["name"], "group": db.group(st["group_id"])["name"], "start": st["start"], "pass": g.PASS, "weak": g.WEAK, "avg": x.avg, "topics": x.topics,
            "lines": list(lines.values()), "given": given, "done": done,
            "open": [{"id": t["id"], "title": short(t), "sec": g.section(t), "level": t["level"], "due": o["due"], "again": o["again"], "pct": o["pct"], "n": g.total(t["types"]), "line": bool(g.line(t))} for o, t in agenda]}


def result(app, st, t) -> dict:
    """Testning shu o‘quvchidagi natijasi: eng yaxshi urinish, oxirgisi va har urinishdagi xato savollar raqami (hali aytilmaydigan bo‘lsa None)."""
    db, at = app.db, app.db.attempts(t["id"], st["id"])
    if not at:
        return {"hist": []}
    sub, p = db.best(t, st["id"])
    m, rng = g.marks(t, sub["answers"]), g.ranges(t)
    right, n = g.tally(t, m)
    ok = bool(t["exam"]) or p >= g.need(t)
    tell = not t["exam"] or db.fully_closed(t["id"])        # sertifikatda hamma guruh tugatgachgina: bir marta topshiriladi, raqamlar boshqalarga o‘tmasin
    bad = lambda a: app.wrong(t, a) if tell and len(a) == len(t["types"]) else None  # noqa: E731
    rows = lambda ts: [[a, b, rng.get(a, "")] for a, b in ts]  # noqa: E731
    return {"hist": [[a["at"], a["pct"], bad(json.loads(a["answers"] or "[]"))] for a in at], "pct": p, "right": g.num(right), "all": n, "ok": ok, "topics": rows(g.by_topic(t, m)),
            "last": rows(at[-1]["topics"]), "prev": at[-2]["topics"] if len(at) > 1 else [], "ball": ball(app, t, st["id"], {})}


@op
async def my_test(app, uid, tid):
    st, t, db = me(app, uid), app.db.test(int(tid)), app.db
    o = t and next((o for o in db.agenda(st, time.time()) if o["test_id"] == t["id"]), None)
    out = t and {"id": t["id"], "title": short(t), "sec": g.section(t), "level": t["level"], "n": g.total(t["types"]), "line": bool(g.line(t)), "enough": g.enough(t) if t["body"] else 0,
                 "names": [n for n, _ in g.ranges(t).items()][:8], "now": time.time(), **result(app, st, t)}
    if o:       # savollar tuzilishi va matn kaliti faqat hozir ishlay oladigan testda beriladi
        return {**out, "state": "open", "due": o["due"], "again": o["again"], "types": g.pack_types(t["types"]), "web": db.body(t["id"]).get("web") if t["body"] else None}
    if t and out["hist"]:
        return {**out, "state": "done" if out["ok"] else "ended"}
    if t and (now := db.locked(t, st)):
        return {**out, "state": "locked", "by": {"id": now["id"], "title": short(now)}}
    if t and db.open_(t["id"], st["group_id"]):
        return {**out, "state": "ended"}
    raise Bad("Bu test sizga ochiq emas.")


@op
async def my_send(app, uid, tid, a):
    """Javob sahifadan keldi. Qoidalar chatdagi bilan bitta joyda (student.submit, matn.web_submit); natija chatga ham boradi."""
    from . import matn, student      # ular App orqali shu faylga bog‘lanadi
    st, t = me(app, uid), app.db.test(int(tid))
    if not t:
        raise Bad("Bu test o‘chirilgan.")
    if t["body"] and not app.db.body(t["id"]).get("web"):
        raise Bad("Bu matnni botdagi 📖 tugmadan oching.")
    said, n = [], len(app.db.attempts(t["id"], st["id"]))

    async def answer(text, **kw):
        said.append(text)

    m = SimpleNamespace(from_user=SimpleNamespace(id=uid), date=dt.datetime.now(dt.timezone.utc), answer=answer)
    d = {"t": t["id"], "a": a}
    await (matn.web_submit(m, t, d, app) if t["body"] else student.submit(m, d, app, quick=True))
    if len(app.db.attempts(t["id"], st["id"])) == n:        # qabul qilinmadi: sababi
        raise Bad(plain(said[-1]) if said else "Javob qabul qilinmadi. Sahifani yangilang.")
    if t["body"]:       # test natijasini submit o‘zi yuboradi; chatdagi tugmalar ham yangilanadi
        app.spawn(app.send(uid, said[-1], reply_markup=app.menu(uid), disable_notification=True))
    return await my_test(app, uid, t["id"])
