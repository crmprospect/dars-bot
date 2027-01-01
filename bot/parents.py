"""Ota-ona: havola orqali farzandiga ulanadi. Har topshirilgan test natijasi va haftalik hisobot o‘zi boradi, faqat o‘z farzandiniki."""
import asyncio
import datetime as dt
import logging

from aiogram import F, Router
from aiogram.types import CallbackQuery

from . import grading as g
from . import progress
from .admin import IsAdmin, ints, show
from .app import App, e, ikb

log = logging.getLogger("dars")
r = Router()                    # ustoz tugmalari
r.callback_query.filter(IsAdmin())
own = Router()                  # ota-onaning o‘zi bosadigan tugma
DAY, HOUR = 6, 19               # yakshanba, 19:00
WEEK = ikb([("📊 7 kunlik hisobot", "week")])


def link(app, sid, by) -> str:
    return f"https://t.me/{app.username}?start=p_{app.db.parent_code(sid, by)}"


def invite(app, s, by) -> str:
    """Ustoz ota-onaga yo‘naltiradigan tayyor xabar."""
    return (f"Assalomu alaykum! <b>{e(s['name'])}</b>ning test natijalari Telegramingizga kelib turishi uchun "
            f"shu havolani bosing, keyin «Start» tugmasini bosing:\n{link(app, s['id'], by)}")


def drop(app, uid, p):
    app.db.x("DELETE FROM parents WHERE id=?", p["id"])
    if p["tg_id"]:
        app.tell_main(uid, f"{app.out_of(app.db.student(p['student_id']))}ning ota-onasini uzdi: {e(p['name'])}. Unga natijalar bormaydi.")


# ---------------- ota-ona tomoni
def about(app, tg) -> str:
    kids = ", ".join(f"<b>{e(s['name'])}</b>" for s in app.db.children(tg))
    return (f"👨‍👩‍👧 Siz {kids}ning natijalarini olasiz: "
            "har test ishlanganda va har yakshanba 19:00 da 7 kunlik hisobot. Boshqa hech narsa qilishingiz shart emas.")


async def join(m, code, app: App):
    """/start p_… : havola bir kishiga ishlaydi."""
    u = m.from_user
    if app.is_admin(u.id):      # ustoz havolani bosib ko‘rsa, u ishlatilib qolmasin
        return await m.answer("Bu havola ota-ona uchun. Uni ota-onaga yuboring, siz bossangiz ishlatilmaydi.")
    sid = app.db.link_parent(code, u.id, u.full_name + (f" (@{u.username})" if u.username else ""))
    if not sid:
        return await m.answer("Bu havola ishlatilgan yoki eskirgan. Ustozdan yangi havola so‘rang.")
    s = app.db.student(sid)
    st = app.db.by_tg(u.id)
    await m.answer("✅ Ulandingiz.\n\n" + about(app, u.id), reply_markup=WEEK)
    for a in app.admins():
        await app.send(a, f"👨‍👩‍👧 {e(u.full_name)}{f' (@{u.username})' if u.username else ''} <b>{e(s['name'])}</b>ga ota-ona bo‘lib ulandi."
                       + (" Bu o‘quvchi ro‘yxatdan o‘tgan Telegramning o‘zi: endi haftalik hisobot ham shu yerga boradi." if st and st["id"] == sid else
                          f" Bu Telegram «{e(st['name'])}» ismli o‘quvchiniki, tekshirib ko‘ring." if st else ""),
                       reply_markup=ikb([("Ulanganlarni ko‘rish", f"ota:{sid}")]))


@own.callback_query(F.data == "week")
async def c_week(c: CallbackQuery, app: App):
    kids = app.db.children(c.from_user.id)
    await c.answer(None if kids else "Siz hech kimga ulanmagansiz. Ustozdan havola so‘rang.", show_alert=not kids)
    for s in kids:
        await app.send_student(c.from_user.id, s, 7)


async def tell(app, st, t, answers, prev=()):
    """Test topshirildi: natija ota-onaga. O‘quvchi bilan bitta Telegramda bo‘lsa, natija u yerga allaqachon borgan."""
    to = [p["tg_id"] for p in app.db.parents(st["id"]) if p["tg_id"] != st["tg_id"]]
    if not to:
        return
    m = g.marks(t, answers)
    (ball, n), p = g.tally(t, m), g.result(t, answers)
    good = p >= g.need(t)
    status = "sertifikat balli test hamma uchun tugagach chiqadi" if t["exam"] else "o‘zlashtirdi" if good else \
        f"kamida {g.enough(t)} ta to‘g‘ri javob kerak, matnni qayta ishlaydi" if t["body"] else f"{g.PASS}% kerak, qayta ishlashi lozim"
    text = f"👤 <b>{e(st['name'])}</b>\n{'📖' if t['body'] else '📝'} {e(g.name(t))}: <b>{g.num(ball)}/{n}</b> ({p}%), {status}."
    img = None
    if not t["body"] and t["topics"]:       # matnda 5 ta savol bor, unga rasm shart emas
        img = await asyncio.to_thread(progress.result, st["name"], t, g.by_topic(t, m), prev, p, f"{g.num(ball)}/{n}",
                                      app.db.history(t["id"], st["id"]), status[0].upper() + status[1:], "Mavzular bo‘yicha natijasi")
    for tg in to:
        await app._sheet(tg, text, img)
        await asyncio.sleep(0.05)


async def tell_exam(app, t, sids):
    """Sertifikat balli chiqdi."""
    cache = {}
    for sid in sids:
        s = app.db.student(sid)
        for p in app.db.parents(sid):
            if p["tg_id"] != s["tg_id"]:
                await app.send_one(p["tg_id"], s, t, cache)
                await asyncio.sleep(0.05)


async def weekly(app, now=None):
    """Yakshanba 19:00: har ota-onaga farzandining 7 kunlik hisoboti, haftasiga bir marta."""
    now = now or dt.datetime.now(app.cfg.tz)
    day = now.date().isoformat()
    if now.weekday() != DAY or now.hour < HOUR or app.db.get("weekly") == day:
        return False
    app.db.put("weekly", day)       # bot o‘rtada o‘chib yonsa ham ikki marta bormasin
    n, cache, end = 0, {}, now.replace(hour=HOUR, minute=0, second=0, microsecond=0).timestamp()
    for p in app.db.parents():
        n += bool(await app.send_student(p["tg_id"], app.db.student(p["student_id"]), 7, cache, end))
        await asyncio.sleep(0.3)
    if n:
        for a in app.admins():
            await app.send(a, f"👨‍👩‍👧 7 kunlik hisobot {n} ta ota-onaga yuborildi.")
    return True


# ---------------- ustoz tomoni
def page(app, sid):
    s, ps = app.db.student(sid), app.db.parents(sid)
    text = (f"👨‍👩‍👧 <b>{e(s['name'])}</b>ning ota-onasi\n\n"
            + ("Ulangan:\n" + "\n".join(f"• {e(p['name'])}" for p in ps) if ps else "Hali hech kim ulanmagan.")
            + "\n\nHavola bir kishiga ishlaydi, ikkinchi ota-onaga yangisini oling. Natija va haftalik hisobot faqat ulanganlarga boradi.")
    return text, ikb([("🔗 Yangi havola", f"otn:{sid}")], *[[(f"❌ {p['name']}"[:60], f"otd:{p['id']}")] for p in ps], [("⬅️ Orqaga", f"s:{sid}")])


@r.callback_query(F.data.startswith("ota:"))
async def c_page(c: CallbackQuery, app: App):
    await show(c, *page(app, ints(c)[0]))


@r.callback_query(F.data.startswith("otn:"))
async def c_new(c: CallbackQuery, app: App):
    await c.answer("Keyingi xabarni ota-onaga yo‘naltiring")
    await c.message.answer(invite(app, app.db.student(ints(c)[0]), c.from_user.id))


@r.callback_query(F.data.startswith("otd:"))
async def c_del(c: CallbackQuery, app: App):
    p = app.db.one("SELECT * FROM parents WHERE id=?", ints(c)[0])
    if not p:
        return await c.answer("Bu ota-ona allaqachon uzilgan.")
    await show(c, f"{e(p['name'])} <b>{e(app.db.student(p['student_id'])['name'])}</b>ning natijalarini olmay qo‘yadi. Uzilsinmi?",
               ikb([("Ha, uzilsin", f"otdd:{p['id']}"), ("Yo‘q", f"ota:{p['student_id']}")]))


@r.callback_query(F.data.startswith("otdd:"))
async def c_del_do(c: CallbackQuery, app: App):
    p = app.db.one("SELECT * FROM parents WHERE id=?", ints(c)[0])
    if not p:
        return await c.answer("Bu ota-ona allaqachon uzilgan.")
    drop(app, c.from_user.id, p)
    await show(c, *page(app, p["student_id"]), toast="✅ Uzildi")


@r.callback_query(F.data.startswith("otg:"))
async def c_group(c: CallbackQuery, app: App):
    gid = ints(c)[0]
    sts = app.db.students(gid)
    left = [s for s in sts if not app.db.parents(s["id"])]
    await show(c, f"👨‍👩‍👧 <b>{e(app.db.group(gid)['name'])}</b>, ota-onalar\n\nUlangan: {len(sts) - len(left)}/{len(sts)} ta o‘quvchining ota-onasi.\n\n"
                  + ("Ulanmaganlar uchun har biriga alohida havolali xabar tayyorlayman. Har birini o‘z ota-onasiga yo‘naltirasiz." if left else "Hammasi ulangan."),
               ikb([(f"🔗 {len(left)} ta havolani tayyorlash", f"otga:{gid}")] if left else [], [("⬅️ Guruh", f"g:{gid}")]))


@r.callback_query(F.data.startswith("otga:"))
async def c_group_all(c: CallbackQuery, app: App):
    left = [s for s in app.db.students(ints(c)[0]) if not app.db.parents(s["id"])]
    await c.answer("Tayyorlanyapti")
    app.spawn(send_links(app, c.from_user.id, left))


async def send_links(app, uid, left):
    for s in left:
        if not app.is_admin(uid):       # shu orada olib tashlandi
            return
        await app.send(uid, invite(app, s, uid))
        await asyncio.sleep(0.3)
    await app.send(uid, f"✅ {len(left)} ta havola tayyor. Har birini o‘z ota-onasiga yo‘naltiring, havola bir kishiga ishlaydi.")
