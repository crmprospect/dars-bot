"""Yangi o‘quvchi qo‘shilganda adminlarga xabar va «Chiqarish» tugmasi. Botni topgan har kim ro‘yxatdan o‘ta oladi, shuning uchun begonani
ustoz darrov ko‘radi. Birdan ko‘p odam qo‘shilsa (butun sinf), bitta ro‘yxat bo‘lib boradi. Chiqarilib bloklangan odam qayta kira olmaydi."""
import asyncio
import datetime as dt
import json
import time

from aiogram import F, Router
from aiogram.types import CallbackQuery

from .admin import IsAdmin, ints, show
from .app import App, e, ikb
from .remind import deliver

r = Router()
r.callback_query.filter(IsAdmin())
QUIET, MOST = 60, 300           # oxirgi qo‘shilgandan 1 daqiqa o‘tgach yuboriladi, lekin birinchisi 5 daqiqadan ko‘p kutmaydi
PAGE = 20                       # bitta xabardagi o‘quvchilar
NOTES = {"r": "ro‘yxatingizda bor edi", "b": "avval ham shu botda edi, natijalari tiklandi", "x": "⚠️ guruh havolasisiz kirdi"}
NEW, OUT = "joins:new", "joins:out"


def add(app, sid, notes):
    """O‘quvchi ro‘yxatdan o‘tdi. Bazada turadi: bot qayta yonsa ham xabar yo‘qolmaydi."""
    rows = json.loads(app.db.get(NEW) or "[]")
    app.db.put(NEW, json.dumps([x for x in rows if x[0] != sid] + [[sid, time.time(), notes]]))


def text(app, rows):
    """rows: [(o‘quvchi, izohlar)]"""
    def one(s, notes):
        return f"<b>{e(s['name'])}</b>, {e(app.db.group(s['group_id'])['name'])}, {e(s['phone'] or 'raqamsiz')}" + "".join(f"\n   {NOTES[c]}" for c in notes)
    if len(rows) == 1:
        return f"👤 Yangi o‘quvchi qo‘shildi:\n{one(*rows[0])}\n\nTanimasangiz, chiqarib yuboring."
    return f"👥 {len(rows)} ta yangi o‘quvchi qo‘shildi:\n\n" + "\n".join(f"{i}. {one(*x)}" for i, x in enumerate(rows, 1)) + "\n\nTanimaganingiz bo‘lsa, ismini bosib chiqarasiz."


async def flush(app: App, now=None):
    """Yig‘ilganlarni yuboradi. Aloqa uzilsa, qolgan adminlarga keyingi safar boradi, borganlariga qaytarilmaydi."""
    db, now = app.db, now or time.time()
    rows = json.loads(db.get(NEW) or "[]")
    if not db.get(OUT) and rows and (now - rows[-1][1] >= QUIET or now - rows[0][1] >= MOST):
        db.put(OUT, json.dumps({"rows": [[sid, n] for sid, _, n in rows], "to": [[a, i] for a in app.admins() for i in range(0, len(rows), PAGE)]}))
        db.drop(NEW)
    while out := json.loads(db.get(OUT) or "null"):
        if not out["to"]:
            return db.drop(OUT)
        (uid, i), *out["to"] = out["to"]
        part = [(s, n) for sid, n in out["rows"][i:i + PAGE] if (s := db.student(sid)) and s["active"]]      # shu orada chiqarilgani kirmaydi
        hour = dt.datetime.fromtimestamp(now, app.cfg.tz).hour
        if part and app.is_admin(uid) and not await deliver(app, uid, text(app, part), disable_notification=not 7 <= hour < 23, reply_markup=ikb(
                *[[(f"❌ {s['name']}"[:60] if len(part) > 1 else "❌ Chiqarish", f"jn:{s['id']}")] for s, _ in part])):
            return None
        db.put(OUT, json.dumps(out))
        await asyncio.sleep(0.05)


# ---------------- tugmalar
def who(app, sid):
    s = app.db.student(sid)
    return s if s and s["active"] else None


@r.callback_query(F.data.startswith("jn:"))
async def c_ask(c: CallbackQuery, app: App):
    s = who(app, ints(c)[0])
    if not s:
        return await c.answer("Bu o‘quvchi allaqachon chiqarilgan.", show_alert=True)
    n = app.db.one("SELECT COUNT(*) n FROM subs WHERE student_id=?", s["id"])["n"]
    await c.answer()        # yangi xabar: ro‘yxatdagi qolgan tugmalar joyida qoladi
    await c.message.answer(f"{app.out_of(s)} guruhdan chiqarilsinmi?\n\n<b>Begona bo‘lsa</b>, bloklang: shu Telegram va shu raqam bilan qayta kira olmaydi.\n"
                           "<b>O‘quvchingiz bo‘lsa</b>, faqat chiqaring: keyin o‘zi qayta ro‘yxatdan o‘ta oladi." + (f"\n\nNatijalari ({n} ta test) saqlanadi." if n else ""),
                           reply_markup=ikb([("🚫 Chiqarish va bloklash", f"jb:{s['id']}")], [("Faqat chiqarish", f"jk:{s['id']}"), ("Yo‘q, qolsin", "jx")]))


@r.callback_query(F.data == "jx")
async def c_no(c: CallbackQuery):
    await show(c, "O‘quvchi guruhda qoldi.", None)


@r.callback_query(F.data.startswith(("jb:", "jk:")))
async def c_do(c: CallbackQuery, app: App):
    s, block = who(app, ints(c)[0]), c.data.startswith("jb:")
    if not s:
        return await show(c, "Bu o‘quvchi allaqachon chiqarilgan.", None)
    if block:
        app.db.block(s)
    app.db.remove(s["id"])
    app.tell_main(c.from_user.id, f"{app.out_of(s)}ni guruhdan chiqardi" + (" va blokladi." if block else ". Natijalari saqlangan, qaytarish mumkin."))
    await show(c, f"✅ {app.out_of(s)} chiqarildi" + (" va bloklandi. Botga qayta yozsa ham ro‘yxatdan o‘ta olmaydi." if block else "."),
               ikb([("↩️ Qaytarish", f"sr:{s['id']}")]))


def blocked_view(app):
    xs = app.db.blocked_all()
    return ("🚫 <b>Bloklanganlar</b>\nBular ro‘yxatdan o‘ta olmaydi. Xato bloklangan bo‘lsa, ismini bosing: keyin o‘zi qayta ro‘yxatdan o‘tadi." if xs else "Bloklangan odam yo‘q."), ikb(
        *[[(f"{x['name']}, {x['phone'] or 'raqamsiz'}"[:60], f"ju:{x['id']}")] for x in xs[:90]], [("⬅️ Guruhlar", "gl")])


@r.callback_query(F.data == "jl")
async def c_list(c: CallbackQuery, app: App):
    await show(c, *blocked_view(app))


@r.callback_query(F.data.startswith("ju:"))
async def c_unblock(c: CallbackQuery, app: App):
    x = app.db.one("SELECT * FROM blocked WHERE id=?", ints(c)[0])
    if x:
        app.db.x("DELETE FROM blocked WHERE id=?", x["id"])
        app.tell_main(c.from_user.id, f"<b>{e(x['name'])}</b>ni blokdan chiqardi.")
    await show(c, *blocked_view(app), toast="Blokdan chiqarildi")
