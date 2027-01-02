"""Boshqaruv sahifasi (docs/panel.html) uchun jonli ma’lumot. Har so‘rovda Telegram imzosi va ustoz raqami shu yerda tekshiriladi:
sahifa manzilini bilgan begona odam hech narsa ko‘ra olmaydi. PANEL_URL qo‘yilmagan bo‘lsa, bu qism umuman yonmaydi."""
import functools
import json
import logging
import re
import time
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

from aiohttp import web
from aiogram.utils.web_app import safe_parse_webapp_init_data

from . import admin, admins, exam, mypage, parents, progress
from . import grading as g
from .app import WEB_VERSION, App, e
from .mypage import Bad, plain

log = logging.getLogger("dars")
PORT = 8080
AGE = 24 * 3600                 # ochiq turgan sahifa shuncha vaqtdan keyin qayta ochiladi
OPS = {}
APP = web.AppKey("app", object)


def op(f):
    OPS[f.__name__] = f
    return f


def main_op(f):
    """Faqat bosh admin bajaradigan amal: qo‘shimcha admin so‘rovni qo‘lda yasasa ham o‘tmaydi."""
    @functools.wraps(f)
    async def go(app, uid, **kw):
        if not app.is_main(uid):
            raise Bad("Adminlarni faqat bosh admin boshqaradi.")
        return await f(app, uid, **kw)
    return op(go)


def url(app) -> str:
    return f"{app.cfg.web_url}panel.html?" + urlencode({"api": app.cfg.panel_url, "v": WEB_VERSION})


# ---------------- kirish
def who(app, auth) -> int:
    """Imzosi to‘g‘ri, muddati o‘tmagan ustoz yoki o‘quvchining raqami; aks holda 0."""
    try:
        d = safe_parse_webapp_init_data(app.bot.token, auth or "")
        uid = d.user.id if d.user else 0
        fresh = -300 < time.time() - d.auth_date.timestamp() < AGE
    except (ValueError, TypeError, AttributeError):
        return 0
    return uid if fresh and (app.is_admin(uid) or app.db.by_tg(uid)) else 0


async def handle(req: web.Request) -> web.Response:
    app: App = req.app[APP]
    u = urlsplit(app.cfg.web_url)
    head = {"Access-Control-Allow-Origin": f"{u.scheme}://{u.netloc}", "Access-Control-Allow-Headers": "X-Init, Content-Type",
            "Access-Control-Max-Age": "600", "Cache-Control": "no-store", "Vary": "Origin"}
    out = lambda d, status=200: web.json_response(d, status=status, headers=head, dumps=lambda x: json.dumps(x, ensure_ascii=False))  # noqa: E731
    if req.method == "OPTIONS":
        return web.Response(status=204, headers=head)
    uid = who(app, req.headers.get("X-Init"))
    no = {"error": "Sahifani yopib, botdagi tugmadan qayta oching."}
    if not uid:
        return out(no, 403)
    try:
        d = await req.json()
        name = str(d.pop("op", "")) if isinstance(d, dict) else ""
        f = mypage.OPS.get(name) or OPS.get(name)
        if name not in mypage.OPS and not app.is_admin(uid):        # o‘quvchi faqat o‘z sahifasining amallarini bajara oladi
            return out(no, 403)
        if not f:
            raise Bad("Bunday amal yo‘q. Sahifani yangilang.")
        return out({"ok": await f(app, uid, **d)})
    except Bad as ex:
        return out({"error": str(ex)}, 400)
    except web.HTTPException:
        raise
    except (TypeError, ValueError, KeyError):
        log.warning("panel: so‘rov xato", exc_info=True)
        return out({"error": "So‘rov tushunarsiz. Sahifani yangilang."}, 400)
    except Exception:
        log.exception("panelda xato")
        return out({"error": "Xatolik yuz berdi, qayta urinib ko‘ring."}, 500)


async def ping(req):
    return web.Response(text="ok")


async def start(app: App, host="0.0.0.0", port=PORT):
    """Bot yonganda: server va ustozning chatidagi «Boshqaruv» tugmasi."""
    for a in app.admins() if app.cfg.panel_url or app.db.get("panel") else ():     # hech qachon yoqilmagan bo‘lsa, menyuga tegilmaydi
        await admins.menu_button(app, a)
    if not app.cfg.panel_url:
        app.db.drop("panel")
        return None
    app.db.put("panel", "1")
    w = web.Application(client_max_size=5_000_000)
    w[APP] = app
    w.add_routes([web.post("/api", handle), web.options("/api", handle), web.get("/ping", ping)])
    run = web.AppRunner(w, access_log=None)
    await run.setup()
    await web.TCPSite(run, host, port).start()
    return run


# ---------------- yordamchi
def group(app, gid):
    x = app.db.group(int(gid))
    if not x or not x["active"]:
        raise Bad("Bu guruh o‘chirilgan.")
    return x


def student(app, sid):
    s = app.db.student(int(sid))
    if not s or not s["active"]:
        raise Bad("Bu o‘quvchi guruhda emas.")
    return s


def test(app, tid):
    t = app.db.test(int(tid))
    if not t:
        raise Bad("Bu test o‘chirilgan.")
    return t


def given(app, tid):
    t = test(app, tid)
    if g.line(t):
        raise Bad("Bu test doim ochiq, muddat qo‘yilmaydi.")
    return t


def due_of(app, days=None, date=None):
    """days: -1 muddatsiz, 0 bugun, 1 ertaga…; date: «2027-01-05T20:00»."""
    if date:
        m = re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)", str(date))
        due = m and app.parse_due(f"{m[3]}.{m[2]}.{m[1]} {m[4]}:{m[5]}")
        if not due or due <= time.time():
            raise Bad("Bu vaqt o‘tib ketgan yoki noto‘g‘ri.")
        return due
    return None if int(days) < 0 else app.day_end(int(days))


class Say:
    """Botning «xabar yuborish»ini sahifaga qaytariladigan matnga aylantiradi."""
    def __init__(self, uid):
        self.from_user, self.out = SimpleNamespace(id=uid), []

    async def answer(self, text, **kw):
        self.out.append(plain(text))


def lessons(app):
    return sorted({n for t in app.db.lessons() if (n := g.lesson_no(t["title"])) is not None})


# ---------------- guruh va o‘quvchilar
@op
async def home(app, uid):
    return {"groups": [{"id": x["id"], "name": x["name"], "start": app.db.newcomer(x["id"]), "pace": app.db.pace(x["id"]) or 0, "n": len(st := app.db.students(x["id"])),
                        "on": sum(bool(s["tg_id"]) for s in st), "link": app.link(x)} for x in app.db.groups()],
            "lessons": lessons(app), "pass": g.PASS, "weak": g.WEAK, "main": app.is_main(uid)}


@op
async def students(app, uid, gid):
    group(app, gid)
    out, now = [], time.time()
    last = {r["student_id"]: r["m"] for r in app.db.all("SELECT student_id, MAX(at) m FROM attempts GROUP BY student_id")}
    par = {}
    for p in app.db.parents():
        par[p["student_id"]] = par.get(p["student_id"], 0) + 1
    for s in app.db.students(gid):
        x = progress.student(app.db, s, 0, app.cfg.tz)
        out.append({"id": s["id"], "name": s["name"], "on": bool(s["tg_id"]), "avg": x.avg, "parents": par.get(s["id"], 0), "last": last.get(s["id"]),
                    "idle": int((now - max(last.get(s["id"]) or 0, s["joined"])) // 86400),
                    "now": [[o["level"], o["title"].removesuffix(" testi")] for o in sorted(app.db.agenda(s, now), key=lambda o: o["level"] or 9) if g.section(o) == "d"]})
    return out


@op
async def card(app, uid, sid):
    s = student(app, sid)
    x = progress.student(app.db, s, 0, app.cfg.tz)
    rec = app.db.all("SELECT test_id, MAX(id) m, MAX(at) at FROM attempts WHERE student_id=? GROUP BY test_id ORDER BY m DESC LIMIT 60", s["id"])
    res = []
    for r in rec:
        t = app.db.test(r["test_id"])
        h = app.db.history(t["id"], s["id"])
        res.append({"tid": t["id"], "name": g.name(t).replace(" testi", ""), "hist": h[-4:], "ok": max(h) >= g.need(t), "exam": bool(t["exam"]), "at": r["at"], "body": bool(t["body"])})
    return {"id": s["id"], "name": s["name"], "gid": s["group_id"], "group": app.db.group(s["group_id"])["name"], "phone": s["phone"], "on": bool(s["tg_id"]),
            "avg": x.avg, "count": sum(i.n for i in x.done), "road": x.road, "texts": x.texts, "topics": x.topics[:12], "results": res,
            "start": s["start"], "level": s["level"], "parents": [{"id": p["id"], "name": p["name"]} for p in app.db.parents(s["id"])]}


@op
async def set_start(app, uid, n, sid=0, gid=0, everyone=False):
    """Boshlaydigan dars: bitta o‘quvchi, guruhga endi qo‘shiladiganlar yoki (everyone) guruhdagi hamma."""
    n = int(n)
    if n not in lessons(app):
        raise Bad("Bunday dars yo‘q.")
    if sid:
        s = student(app, sid)
        app.db.x("UPDATE students SET start=?, own=1 WHERE id=?", n, s["id"])
        if s["start"] != n:
            app.spawn(app.send_agendas(None, [app.db.student(s["id"])]))
        return f"{n}-darsdan boshlaydi"
    group(app, gid)
    app.db.x("UPDATE groups SET start=? WHERE id=?", n, gid)
    if everyone:
        app.db.x("UPDATE students SET start=?, own=0 WHERE group_id=? AND active=1", n, gid)
        app.spawn(app.send_agendas(uid, [s for s in app.db.students(gid) if s["tg_id"]]))
        return f"Hamma {n}-darsdan boshlaydi"
    return f"Yangi o‘quvchi {n}-darsdan boshlaydi"


@op
async def set_level(app, uid, sid, level):
    if level not in (0, 1, 2):
        raise Bad("Bunday daraja yo‘q.")
    app.set_level(student(app, sid), level)
    return f"{level}-daraja" if level else "Ikkala daraja"


@op
async def move(app, uid, sid, gid):
    s, x = student(app, sid), group(app, gid)
    if s["group_id"] == x["id"]:
        return "O‘zgarish yo‘q"
    app.db.move(s["id"], x["id"])
    if s["tg_id"]:
        await app.send(s["tg_id"], f"Ustoz sizni «{e(x['name'])}» guruhiga o‘tkazdi.\n\n" + app.pending_text(app.db.student(s["id"])), reply_markup=app.menu(s["tg_id"]))
    return f"{s['name']} → {x['name']}"


@op
async def unlink(app, uid, sid):
    s = student(app, sid)
    app.db.x("UPDATE students SET tg_id=NULL WHERE id=?", s["id"])
    if s["tg_id"]:
        app.tell_main(uid, f"{app.out_of(s)}ni Telegramdan uzdi. Natijalari saqlangan.")
    return "Telegramdan uzildi"


@op
async def remove(app, uid, sid):
    s = student(app, sid)
    app.db.remove(s["id"])
    app.tell_main(uid, f"{app.out_of(s)}ni guruhdan chiqardi. Natijalari saqlangan, qaytarish mumkin.")
    return f"{s['name']} guruhdan chiqarildi, natijalari saqlandi"


@op
async def restore(app, uid, sid):
    if not app.db.restore(int(sid)):
        raise Bad("O‘quvchi allaqachon guruhda yoki guruh o‘chirilgan.")
    s = app.db.student(int(sid))
    app.tell_main(uid, f"{app.out_of(s)}ni guruhga qaytardi.")
    if s["tg_id"]:
        await app.send(s["tg_id"], "Siz yana guruhdasiz.\n\n" + app.pending_text(s), reply_markup=app.menu(s["tg_id"]))
    return f"{s['name']} qaytarildi"


@op
async def parent_link(app, uid, sid):
    """Havolali tayyor xabar ustozning chatiga ham boradi: u yerdan yo‘naltirish oson."""
    s = student(app, sid)
    text = parents.invite(app, s, uid)
    await app.send(uid, text)
    return "Tayyor xabar botdagi chatga yuborildi, uni ota-onaga yo‘naltiring"


@op
async def parent_del(app, uid, pid):
    if p := app.db.one("SELECT * FROM parents WHERE id=?", int(pid)):
        parents.drop(app, uid, p)
    return "Uzildi"


@op
async def parent_links(app, uid, gid):
    group(app, gid)
    left = [s for s in app.db.students(gid) if not app.db.parents(s["id"])]
    if not left:
        raise Bad("Hamma o‘quvchining ota-onasi ulangan.")
    app.spawn(parents.send_links(app, uid, left))
    return f"{len(left)} ta havolali xabar botdagi chatga yuborilyapti"


@op
async def group_new(app, uid, name):
    name = " ".join(str(name).split())[:40]
    if not name:
        raise Bad("Guruh nomini yozing.")
    return app.db.add_group(name)


@op
async def group_name(app, uid, gid, name):
    group(app, gid)
    name = " ".join(str(name).split())[:40]
    if not name:
        raise Bad("Guruh nomini yozing.")
    app.db.x("UPDATE groups SET name=? WHERE id=?", name, gid)
    return "Nomi o‘zgardi"


@op
async def group_del(app, uid, gid):
    name = group(app, gid)["name"]
    if app.db.students(gid):
        raise Bad("Guruhda o‘quvchi bor. Avval ularni boshqa guruhga o‘tkazing.")
    app.db.hide_group(gid)
    app.tell_main(uid, f"<b>{e(name)}</b> guruhini o‘chirdi. Unda o‘quvchi yo‘q edi.")
    return "Guruh o‘chirildi"


@op
async def roster(app, uid, gid, names):
    group(app, gid)
    n = admin.add_roster(app, gid, str(names))
    return f"{n} ta o‘quvchi qo‘shildi"


# ---------------- testlar
def brief(app, t):
    """Ro‘yxatdagi bitta test."""
    out = {"id": t["id"], "title": t["title"].removesuffix(" testi"), "level": t["level"]}
    if g.line(t):
        return {**out, "passed": app.db.passed_count(t["id"])}
    os = [o for x in app.db.groups() if (o := app.db.open_(t["id"], x["id"]))]
    live = [o for o in os if not o["closed_at"]]
    return {**out, "state": "live" if live else "closed" if os else "new", "due": min((o["due"] for o in live if o["due"]), default=None), "groups": len(live)}


@op
async def tests(app, uid):
    ts = {s: [brief(app, t) for t in admin.section_tests(app, s)] for s in "den"}
    kinds = [{"name": f"{w[0].upper()}{w[1:]}lar", "items": [brief(app, t) for t in app.db.always("m") if g.word(t["title"]) == w]} for w in admin.text_kinds(app)]
    return {**ts, "m": kinds}


@op
async def one_test(app, uid, tid):
    t = test(app, tid)
    line, gs = g.line(t), []
    for x in app.db.groups():
        st = [s for s in app.db.students(x["id"]) if app.db.applies(t, s)]
        o = app.db.open_(t["id"], x["id"])
        gs.append({"id": x["id"], "name": x["name"], "n": len(st), "passed": app.db.passed_count(t["id"], x["id"]), "done": sum(not app.db.missing(t, s) for s in st),
                   "open": o and {"due": o["due"], "closed": bool(o["closed_at"])}})
    return {"id": t["id"], "title": g.name(t), "sec": g.section(t), "always": bool(line), "total": g.total(t["types"]), "topics": list(g.ranges(t).items()),
            "nom": app.db.body(t["id"])["nom"] if t["body"] else None, "keys": [[a, b, k] for a, b, k in zip(g.labels(t["types"]), t["types"], t["keys"])],
            "subs": app.db.one("SELECT COUNT(*) n FROM subs WHERE test_id=?", t["id"])["n"], "groups": gs}


@op
async def test_group(app, uid, tid, gid):
    """Test bitta guruhda: kim qancha oldi, kim topshirmagan."""
    t, x = test(app, tid), group(app, gid)
    rows = []
    for s in app.db.students(x["id"]):
        if not app.db.applies(t, s):
            continue
        b = app.db.best(t, s["id"])
        rows.append({"sid": s["id"], "name": s["name"], "pct": b and b[1], "ok": bool(b) and (bool(t["exam"]) or b[1] >= g.need(t)), "tries": b[0]["tries"] if b else 0,
                     "locked": not b and bool(app.db.locked(t, s))})
    rows.sort(key=lambda r: (-1 if r["pct"] is None else r["pct"], not r["locked"]), reverse=True)
    return {"group": x["name"], "rows": rows}


@op
async def open_tests(app, uid, tids, gids, days=None, date=None):
    due = due_of(app, days, date)
    ids = [given(app, i)["id"] for i in tids]
    gs = [group(app, i)["id"] for i in gids]
    if not ids or not gs:
        raise Bad("Test va guruhni belgilang.")
    if any(test(app, i)["exam"] for i in ids):          # sertifikat hammaga birdan ochiladi: ballar birga hisoblanadi
        gs = [x["id"] for x in app.db.groups()]
    for x in gs:
        admin.apply_due(app, ids, x, due)
    return f"Ochildi: {app.fmt(due)} gacha" if due else "Muddatsiz ochildi"


@op
async def close_test(app, uid, tid, gid=0):
    t, now = given(app, tid), time.time()
    if t["exam"]:
        app.db.x("UPDATE opens SET due=? WHERE test_id=? AND closed_at IS NULL AND (due IS NULL OR due>?)", now, t["id"], now)
        app.spawn(app.finish_exam(t["id"], [x["id"] for x in app.db.groups()], "yakunlandi"))
        return "Yakunlandi, natijalar botdagi chatga keladi"
    o = app.db.open_(t["id"], group(app, gid)["id"])
    if not o or o["closed_at"]:
        raise Bad("Test bu guruhda ochiq emas.")
    if not o["due"] or o["due"] > now:
        app.db.x("UPDATE opens SET due=? WHERE test_id=? AND group_id=?", now, t["id"], gid)
    app.spawn(app.finish(t["id"], gid, "yakunlandi"))
    return "Yakunlandi, hisobot botdagi chatga keladi"


@op
async def cancel_test(app, uid, tid, gid):
    t, x = given(app, tid), group(app, gid)
    if app.db.open_(t["id"], x["id"]):
        app.tell_main(uid, f"<b>{e(g.name(t))}</b> testini {e(x['name'])} guruhidan qaytarib oldi. Javoblar saqlangan.")
    app.db.cancel(t["id"], x["id"])
    return "Guruhdan qaytarib olindi"


@op
async def delete_test(app, uid, tid):
    t = test(app, tid)
    app.gone(uid, t)
    await app.send(uid, f"🗑 {e(g.name(t))} o‘chirildi.", reply_markup=app.menu(uid))
    return "Test o‘chirildi"


@op
async def set_key(app, uid, tid, i, key):
    t, i = test(app, tid), int(i)
    lab = g.labels(t["types"])
    if not 0 <= i < len(lab):
        raise Bad("Bunday savol yo‘q.")
    try:
        key = g.clean_key(t["types"][i], str(key), lab[i])
    except ValueError as ex:
        raise Bad(str(ex)) from None
    n = app.rekey(uid, t, i, key)
    return {"key": t["keys"][i], "text": f"{lab[i]}-savol: {t['keys'][i]}. " + (f"{n} ta o‘quvchining natijasi qayta hisoblandi" if n else "Natijalar o‘zgarmadi")}


@op
async def upload(app, uid, items):
    """Test yoki matnlar fayli, «Yangi test» sahifasidan kelgan test ham shu yerga tushadi."""
    say, items = Say(uid), items if isinstance(items, list) else [items]
    items = [d for d in items if isinstance(d, dict)]
    if not items:
        raise Bad("Faylda test topilmadi.")
    await admin.save_items(say, items, app)
    return [x.split("\n\n")[0] for x in say.out if not x.startswith(("📝", "🎓"))]


@op
async def send_all(app, uid):
    n = len(app.reachable())
    if not n:
        raise Bad("Botga ulangan o‘quvchi yo‘q.")
    app.spawn(app.send_agendas(uid))
    return f"{n} ta o‘quvchiga yuborilyapti"


@op
async def preview(app, uid, tid):
    t = test(app, tid)
    await app.send(uid, f"👁 <b>{e(g.name(t))}</b>ni pastdagi tugmadan oching. Sinov javobi saqlanmaydi.", reply_markup=app.menu(uid, t["id"]))
    return "Botdagi chatda ochish tugmasi chiqdi"


# ---------------- hisobot
@op
async def stats(app, uid, gid, days=30):
    group(app, gid)
    r = progress.group(app.db, gid, days if days in progress.PERIODS else 30, app.cfg.tz)
    return {"period": r.period, "avg": r.avg, "topics": r.topics[:15], "tests": [[t["id"], g.name(t).replace(" testi", "")] for t in progress.tests_of(app.db, gid)],
            "rows": [{"sid": s.sid, "name": s.name, "avg": s.avg, "count": s.count, "lessons": s.lessons if s.road else ""} for s in r.rows]}


@op
async def send_report(app, uid, sid=0, gid=0, tid=0, days=30, everyone=False):
    """Rasmlar botdagi chatga boradi: o‘quvchi varaqasi, guruh statistikasi yoki bitta test."""
    days = days if days in progress.PERIODS else 30
    t = test(app, tid) if tid else None
    if sid:
        s = student(app, sid)
        app.spawn(app.send_one(uid, s, t) if t else app.send_student(uid, s, days))
    elif everyone:
        group(app, gid)
        app.spawn(app.send_students(uid, gid, days, tid))
    elif t and t["exam"]:
        app.spawn(app.send_exam(uid, exam.build(app.db, t)))
    elif t:
        app.spawn(app.send_report(uid, t["id"], group(app, gid)["id"]))
    else:
        app.spawn(app.send_group(uid, group(app, gid)["id"], days))
    return "Rasm botdagi chatga yuborildi"


# ---------------- adminlar
@main_op
async def admin_list(app, uid):
    return {"rows": [{"id": x["id"], "name": x["name"], "joined": x["joined"]} for x in app.db.extra_admins()], "waiting": app.db.admin_waiting()}


@main_op
async def admin_link(app, uid):
    await app.send(uid, admins.invite(app))
    return "Tayyor xabar botdagi chatga yuborildi, uni yangi adminga yo‘naltiring"


@main_op
async def admin_cancel(app, uid):
    app.db.cancel_admin_codes()
    return "Havolalar bekor qilindi"


@main_op
async def admin_del(app, uid, aid):
    name = await admins.drop(app, int(aid))
    if not name:
        raise Bad("Bu admin allaqachon olib tashlangan.")
    return f"{name} endi admin emas"
