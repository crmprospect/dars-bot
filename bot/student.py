"""O‘quvchi: guruhga qo‘shilish va titul topshirish."""
import json
import logging
import time

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove

from . import grading as g
from . import health, seed
from .app import B_GROUPS, B_PHONE, B_REFRESH, B_STATS, B_TESTS, App, e, ikb
from .report import split

r = Router()
r.message.filter(F.chat.type == "private")


# Ro‘yxatdan o‘tish: havola → telefon raqam → ism. Holat bazada turadi: bot qayta yonsa ham yo‘qolmaydi.
def join(app, tg):
    v = app.db.get(f"join:{tg}")
    return json.loads(v) if v else None


def set_join(app, tg, code, phone=None):
    app.db.put(f"join:{tg}", json.dumps({"code": code, "phone": phone}))


async def ask_phone(m):
    await m.answer("Ro‘yxatdan o‘tish uchun pastdagi «📱 Telefon raqamimni yuborish» tugmasini bosing.",
                   reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=B_PHONE, request_contact=True)]],
                                                    resize_keyboard=True, is_persistent=True))


@r.message(CommandStart())
async def start(m: Message, command: CommandObject, state: FSMContext, app: App):
    await state.clear()
    st = app.db.by_tg(m.from_user.id)
    grp = app.db.one("SELECT * FROM groups WHERE code=?", command.args) if command.args else None
    if grp and st and st["group_id"] != grp["id"]:
        old = app.db.group(st["group_id"])
        return await m.answer(f"Siz hozir «{e(old['name'])}» guruhidasiz. «{e(grp['name'])}» guruhiga o‘tasizmi?",
                              reply_markup=ikb([("Ha, o‘taman", f"mv:{grp['code']}")]))
    if grp and not st:
        set_join(app, m.from_user.id, grp["code"], (join(app, m.from_user.id) or {}).get("phone"))
        await m.answer(f"Assalomu alaykum! «{e(grp['name'])}» guruhi.")
        return await next_step(m, m.from_user.id, app)
    if command.args and not grp:
        await m.answer("Bu havola eskirgan yoki noto‘g‘ri. Ustozdan yangi havola so‘rang.")
    if not st and not grp and not command.args and join(app, m.from_user.id):
        return await next_step(m, m.from_user.id, app)
    if st:
        return await m.answer(app.pending_text(st), reply_markup=app.menu(m.from_user.id))
    if m.from_user.id in app.cfg.admins:
        return await m.answer(
            admin_help(app),
            reply_markup=app.menu(m.from_user.id))
    await m.answer("Assalomu alaykum! Testlarga qo‘shilish uchun ustoz bergan guruh havolasini oching.")


def admin_help(app):
    if seed.waiting(app):
        return "Assalomu alaykum, ustoz! Tayyor testlarni ochish uchun Claude bergan /kalit xabarini shu yerga yuboring."
    out = ["Assalomu alaykum, ustoz!"]
    if app.db.tests():
        out.append("Testlar tayyor. Ular o‘quvchilarga siz ochganingizdan keyingina ko‘rinadi.")
    grps = app.db.groups()
    if len(grps) == 1:
        out.append(f"O‘quvchilarga shu havolani yuboring:\n{app.link(grps[0])}")
    out.append("Test ochish: <b>⏰ Muddat va natijalar</b> → dars → daraja → «Ertaga 23:59». "
               "Bir nechtasini birdan ochish uchun «☑️ Bir nechtasini tanlash»ni bosing.")
    return "\n\n".join(out)


async def next_step(m, tg, app):
    """Raqam yo‘q bo‘lsa raqam, keyin ro‘yxatdan ism tanlash yoki yozish."""
    j = join(app, tg)
    grp = app.db.one("SELECT * FROM groups WHERE code=?", j["code"])
    if not grp:
        app.db.drop(f"join:{tg}")
        return await m.answer("Bu havola eskirgan. Ustozdan yangi havola so‘rang.", reply_markup=ReplyKeyboardRemove())
    if not j["phone"]:
        return await ask_phone(m)
    free = [s for s in app.db.students(grp["id"]) if not s["tg_id"]]
    if not free:
        return await ask_name(m)
    await m.answer("Ro‘yxatdan o‘zingizni tanlang:", reply_markup=ikb(
        *[[(s["name"], f"me:{s['id']}:{grp['code']}")] for s in free[:90]], [("Ro‘yxatda yo‘qman", f"new:{grp['code']}")]))


async def ask_name(m):
    await m.answer("Familiya va ismingizni yozing (masalan: Karimova Malika).")


@r.message(F.contact)
async def contact(m: Message, app: App):
    uid, st, j = m.from_user.id, app.db.by_tg(m.from_user.id), join(app, m.from_user.id)
    if not st and not j:
        return await m.answer("Avval ustoz bergan guruh havolasini oching.")
    if m.contact.user_id != uid:
        return await m.answer("Bu boshqa odamning raqami. Pastdagi «📱» tugma orqali o‘z raqamingizni yuboring.")
    phone = "+" + m.contact.phone_number.lstrip("+")
    if st:
        app.db.x("UPDATE students SET phone=? WHERE id=?", phone, st["id"])
        return await m.answer("✅ Raqamingiz saqlandi.\n\n" + app.pending_text(st), reply_markup=app.menu(uid))
    set_join(app, uid, j["code"], phone)
    await m.answer("✅ Raqam qabul qilindi.", reply_markup=app.menu(uid) if uid in app.cfg.admins else ReplyKeyboardRemove())
    await next_step(m, uid, app)


async def ready(c, code, app):
    """Eski tugma bosilsa ham raqamsiz ro‘yxatdan o‘tib bo‘lmaydi."""
    j = join(app, c.from_user.id)
    if j and j["phone"] and j["code"] == code:
        return j
    set_join(app, c.from_user.id, code, j and j["phone"])
    if j and j["phone"]:
        return join(app, c.from_user.id)
    await c.answer()
    await ask_phone(c.message)


@r.callback_query(F.data.startswith("new:"))
async def cb_new(c: CallbackQuery, app: App):
    code = c.data[4:]
    if app.db.by_tg(c.from_user.id) or not app.db.one("SELECT 1 FROM groups WHERE code=?", code):
        return await c.answer()
    if await ready(c, code, app):
        await c.answer()
        await ask_name(c.message)


@r.callback_query(F.data.startswith("me:"))
async def cb_me(c: CallbackQuery, app: App):
    _, sid, code = c.data.split(":")
    s, grp = app.db.student(int(sid)), app.db.one("SELECT * FROM groups WHERE code=?", code)
    if app.db.by_tg(c.from_user.id):
        return await c.answer("Siz allaqachon ro‘yxatdan o‘tgansiz.", show_alert=True)
    if not s or not grp or s["group_id"] != grp["id"] or not s["active"] or s["tg_id"]:
        return await c.answer("Bu ism band. Adashgan bo‘lsa, ustozga ayting.", show_alert=True)
    j = await ready(c, code, app)
    if j:
        app.db.x("UPDATE students SET tg_id=?, phone=? WHERE id=?", c.from_user.id, j["phone"], s["id"])
        await c.answer()
        await joined(c.message, app, c.from_user.id)


@r.callback_query(F.data.startswith("mv:"))
async def cb_move(c: CallbackQuery, app: App):
    await c.answer()
    grp, st = app.db.one("SELECT * FROM groups WHERE code=?", c.data[3:]), app.db.by_tg(c.from_user.id)
    if grp and st:
        app.db.x("UPDATE students SET group_id=?, joined=? WHERE id=?", grp["id"], time.time(), st["id"])
        await joined(c.message, app, c.from_user.id)


async def joined(m, app, tg):
    app.db.drop(f"join:{tg}")
    st = app.db.by_tg(tg)
    await m.answer(f"✅ {e(st['name'])}, siz «{e(app.db.group(st['group_id'])['name'])}» guruhidasiz.\n\n"
                   + app.pending_text(st), reply_markup=app.menu(tg))


@r.message(F.text == B_REFRESH)
async def refresh(m: Message, app: App):
    st = app.db.by_tg(m.from_user.id)
    if st:
        await m.answer(app.pending_text(st), reply_markup=app.menu(m.from_user.id))


@r.message(F.text == B_STATS)
async def stats(m: Message, app: App):
    st = app.db.by_tg(m.from_user.id)
    if st:
        for text in app.stats(st) or ["Hali test topshirmagansiz."]:
            for part in split(text):
                await m.answer(part, reply_markup=app.menu(m.from_user.id))


@r.message(Command("myid"))
async def myid(m: Message):
    await m.answer(f"Telegram ID: <code>{m.from_user.id}</code>")


@r.message(Command("holat"))
async def holat(m: Message, app: App):
    if m.from_user.id in app.cfg.admins:
        await m.answer(await health.text(app.bot))


@r.message(Command("kalit"))
async def kalit(m: Message, command: CommandObject, app: App):
    if m.from_user.id not in app.cfg.admins:
        return
    try:
        await m.delete()
    except TelegramAPIError:
        pass
    if not seed.set_key(app, (command.args or "").strip()):
        return await m.answer("❌ Kalit mos kelmadi. Xabarni to‘liq nusxalab yuboring.")
    done = seed.load(app)
    await m.answer(("✅ Tayyor: " + e(seed.short(done)) + ".\n\n" if done else "") + admin_help(app),
                   reply_markup=app.menu(m.from_user.id))


@r.message(F.web_app_data)
async def web_data(m: Message, state: FSMContext, app: App):
    try:
        d = json.loads(m.web_app_data.data)
        kind = d["k"]
    except (ValueError, KeyError, TypeError):
        return await m.answer("Ma’lumot o‘qilmadi, qayta urinib ko‘ring.")
    if kind == "test" and m.from_user.id in app.cfg.admins:
        from .admin import save_test
        return await save_test(m, d, app)
    if kind == "ans":
        return await submit(m, d, app)


async def preview(m: Message, test, d, app: App):
    """Ustoz titulni sinab ko‘rdi: natija ko‘rsatiladi, lekin saqlanmaydi."""
    try:
        answers = g.clean_answers(test, d.get("a"))
    except ValueError:
        return await m.answer("Titul eskirgan. Yangi tugmani bosing.", reply_markup=app.menu(m.from_user.id))
    for part in split(app.personal(test, answers, True, "👁 {}: sinov, natija saqlanmadi.")):
        await m.answer(part, reply_markup=app.menu(m.from_user.id))


async def submit(m: Message, d, app: App):
    uid = m.from_user.id
    st = app.db.by_tg(uid)
    try:
        test = app.db.test(int(d.get("t")))
    except (TypeError, ValueError):
        test = None
    at = m.date.timestamp()     # xabar Telegramga yetib kelgan vaqt: bot kechiksa ham o‘quvchi zarar ko‘rmaydi
    items, debt = app.db.agenda(st, min(at, time.time())) if st else ([], None)
    item = next((o for o in items if test and o["test_id"] == test["id"]), None)
    if uid in app.cfg.admins and test and not item:
        return await preview(m, test, d, app)
    if not st:
        return await m.answer("Avval ustoz bergan guruh havolasi orqali ro‘yxatdan o‘ting.")

    async def refuse(text):
        await m.answer(text, reply_markup=app.menu(uid))

    if not item:
        if test and app.db.passed(test, st["id"]):
            return await refuse(f"Siz bu testdan {g.PASS}% dan yuqori olgansiz, qayta topshirish shart emas.")
        if test and not app.db.open_(test["id"], st["group_id"]):
            return await refuse("Bu test sizning guruhingiz uchun ochiq emas.")
        if test and debt and debt["test_id"] != test["id"]:
            return await refuse(f"🔒 Avval «{e(g.name(debt))}»dan kamida {g.PASS}% oling, keyin bu test ochiladi.")
        return await refuse("Bu titul sizga mos emas. Pastdagi tugmani bosing.")
    try:
        answers = g.clean_answers(test, d.get("a"))
    except ValueError as ex:
        logging.warning("titul xato: %s", ex)
        return await refuse("Titul o‘qilmadi. «🔄 Yangilash»ni bosib, titulni qayta oching.")
    app.db.add_sub(test, st["id"], answers, at)
    ball, n, p = g.score(test["types"], g.marks(test, answers)), g.total(test["types"]), g.result(test, answers)
    empty = sum(not a for a in answers)
    at_ = app.db.attempts(test["id"], st["id"])
    tries = len(at_)
    out = (f"<b>{e(g.name(test))}</b> tekshirildi" + (f" ({tries}-urinish)" if tries > 1 else "")
           + f".\nNatija: <b>{g.num(ball)}/{n}</b> ({p}%)" + (f"\n{g.path([a['pct'] for a in at_])}" if tries > 1 else "")
           + (f"\nBelgilanmagan javoblar: {empty}" if empty else ""))
    diag = app.diagnosis(test, at_[-1]["topics"], at_[-2]["topics"] if tries > 1 else ())
    if p >= g.PASS:
        out = "✅ " + out + (f"\n\n{diag}" if diag else "") + "\n\n🎉 Test siz uchun tugadi."
        items, _ = app.db.agenda(app.db.student(st["id"]), time.time())
        if items:
            out += "\n\n" + app.pending_text(st)
    else:
        out = (f"⚠️ <b>Diqqat! Natijangiz {g.PASS}% dan past.</b>\nTestni qayta ishlashingiz shart. "
               f"{g.PASS}% olmaguningizcha keyingi test siz uchun ochilmaydi.\n\n{out}"
               + (f"\n\n{diag}" if diag else "")
               + "\n\nShu mavzularni takrorlang va pastdagi 🔁 tugma orqali qayta ishlang. Oldingi javoblaringiz titulda turadi.")
    for part in split(out):
        await m.answer(part, reply_markup=app.menu(uid))
    o = app.db.open_(test["id"], st["group_id"])
    group = [s for s in app.db.students(st["group_id"]) if app.db.applies(test, s)]
    if p >= g.PASS and not o["closed_at"] and all(app.db.passed(test, s["id"]) for s in group):
        for a in app.cfg.admins:
            await app.send(a, f"🎉 <b>{e(g.name(test))}</b>: «{e(app.db.group(st['group_id'])['name'])}» guruhida "
                              f"hamma {g.PASS}% dan o‘tdi ({len(group)} kishi).",
                           reply_markup=ikb([("Yakunlash va hisobot", f"end:{test['id']}:{st['group_id']}")]))


@r.message(StateFilter(None), F.text, ~F.text.startswith("/"))
async def join_name(m: Message, app: App):
    uid, j = m.from_user.id, join(app, m.from_user.id)
    if not j or app.db.by_tg(uid):
        raise SkipHandler
    if uid in app.cfg.admins and m.text in (B_TESTS, B_GROUPS, "📝 Testlar"):
        app.db.drop(f"join:{uid}")
        raise SkipHandler       # ustoz menyuni bosdi: ism emas
    if not j["phone"]:
        return await ask_phone(m)
    name = " ".join(m.text.split())
    if name in (B_TESTS, B_GROUPS, B_STATS, "📝 Testlar") or not name[0].isalpha() or len(name.split()) < 2 or len(name) > 60:
        return await m.answer("Familiya va ismingizni to‘liq yozing (masalan: Karimova Malika).")
    grp = app.db.one("SELECT * FROM groups WHERE code=?", j["code"])
    if not grp:
        return await next_step(m, uid, app)
    app.db.add_student(grp["id"], name, uid, phone=j["phone"])
    await joined(m, app, uid)
