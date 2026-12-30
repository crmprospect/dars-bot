"""O‘quvchi: guruhga qo‘shilish va titul topshirish."""
import json
import logging

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message, ReplyKeyboardRemove

from . import grading as g
from . import health, seed
from .app import B_GROUPS, B_REFRESH, B_TESTS, App, e, ikb
from .report import split

r = Router()
r.message.filter(F.chat.type == "private")


class Join(StatesGroup):
    name = State()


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
        free = [s for s in app.db.students(grp["id"]) if not s["tg_id"]]
        if free:
            rows = [[(s["name"], f"me:{s['id']}:{grp['code']}")] for s in free[:90]]
            return await m.answer(f"Assalomu alaykum! «{e(grp['name'])}» guruhi. Ro‘yxatdan o‘zingizni tanlang:",
                                  reply_markup=ikb(*rows, [("Ro‘yxatda yo‘qman", f"new:{grp['code']}")]))
        return await ask_name(m, state, grp, app.cfg.admins)
    if command.args and not grp:
        await m.answer("Bu havola eskirgan yoki noto‘g‘ri. Ustozdan yangi havola so‘rang.")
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
        out.append("Testlar tayyor. Titulni ko‘rish uchun pastdagi ✍️ daraja tugmasini bosing.")
    grps = app.db.groups()
    if len(grps) == 1:
        out.append(f"O‘quvchilarga shu havolani yuboring:\n{app.link(grps[0])}")
    out.append("Dars o‘tgach: <b>⏰ Muddat va natijalar</b> → dars → «Ertaga 23:59».")
    return "\n\n".join(out)


async def ask_name(m, state, grp, admins=()):
    await state.set_state(Join.name)
    await state.update_data(code=grp["code"])
    await m.answer(f"«{e(grp['name'])}» guruhi. Familiya va ismingizni yozing (masalan: Karimova Malika).",
                   reply_markup=None if m.chat.id in admins else ReplyKeyboardRemove())


@r.callback_query(F.data.startswith("new:"))
async def cb_new(c: CallbackQuery, state: FSMContext, app: App):
    await c.answer()
    grp = app.db.one("SELECT * FROM groups WHERE code=?", c.data[4:])
    if grp and not app.db.by_tg(c.from_user.id):
        await ask_name(c.message, state, grp, app.cfg.admins)


@r.callback_query(F.data.startswith("me:"))
async def cb_me(c: CallbackQuery, state: FSMContext, app: App):
    _, sid, code = c.data.split(":")
    s, grp = app.db.student(int(sid)), app.db.one("SELECT * FROM groups WHERE code=?", code)
    if app.db.by_tg(c.from_user.id):
        return await c.answer("Siz allaqachon ro‘yxatdan o‘tgansiz.", show_alert=True)
    if not s or not grp or s["group_id"] != grp["id"] or not s["active"] or s["tg_id"]:
        return await c.answer("Bu ism band. Adashgan bo‘lsa, ustozga ayting.", show_alert=True)
    app.db.x("UPDATE students SET tg_id=? WHERE id=?", c.from_user.id, s["id"])
    await c.answer()
    await joined(c.message, state, app, c.from_user.id)


@r.callback_query(F.data.startswith("mv:"))
async def cb_move(c: CallbackQuery, state: FSMContext, app: App):
    await c.answer()
    grp, st = app.db.one("SELECT * FROM groups WHERE code=?", c.data[3:]), app.db.by_tg(c.from_user.id)
    if grp and st:
        app.db.x("UPDATE students SET group_id=? WHERE id=?", grp["id"], st["id"])
        await joined(c.message, state, app, c.from_user.id)


async def joined(m, state, app, tg):
    await state.clear()
    st = app.db.by_tg(tg)
    await m.answer(f"✅ {e(st['name'])}, siz «{e(app.db.group(st['group_id'])['name'])}» guruhidasiz.\n\n"
                   + app.pending_text(st), reply_markup=app.menu(tg))


@r.message(F.text == B_REFRESH)
async def refresh(m: Message, app: App):
    st = app.db.by_tg(m.from_user.id)
    if st:
        await m.answer(app.pending_text(st), reply_markup=app.menu(m.from_user.id))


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
    await m.answer(("✅ Tayyor: " + ", ".join(e(x) for x in done) + ".\n\n" if done else "") + admin_help(app),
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
    o = app.db.open_(test["id"], st["group_id"]) if test and st else None
    at = m.date.timestamp()     # xabar Telegramga yetib kelgan vaqt: bot kechiksa ham o‘quvchi zarar ko‘rmaydi
    if uid in app.cfg.admins and test and not (
            o and not o["closed_at"] and (not o["due"] or at <= o["due"]) and not app.db.done(app.db.levels(test["id"]), st["id"])):
        return await preview(m, test, d, app)
    if not st:
        return await m.answer("Avval ustoz bergan guruh havolasi orqali ro‘yxatdan o‘ting.")

    async def refuse(text):
        await m.answer(text, reply_markup=app.menu(uid))

    if not o:
        return await refuse("Bu test sizning guruhingiz uchun ochiq emas.")
    tests = app.db.levels(test["id"])
    if app.db.done(tests, st["id"]):
        return await refuse("Siz bu testni allaqachon topshirgansiz. Birinchi yuborgan javobingiz hisobga olingan.")
    if test not in app.db.mine(tests, st):
        return await refuse("Bu titul sizning darajangizga mos emas. Pastdagi yangi tugmani bosing.")
    if (o["due"] and at > o["due"]) or (o["closed_at"] and not o["due"]):
        return await refuse(f"⛔ «{e(g.name(test))}» uchun muddat tugagan, javob qabul qilinmadi.")
    try:
        answers = g.clean_answers(test, d.get("a"))
    except ValueError as ex:
        logging.warning("titul xato: %s", ex)
        return await refuse("Titul o‘qilmadi. «🔄 Yangilash»ni bosib, titulni qayta oching.")
    app.db.add_sub(test["id"], st["id"], answers, at)
    ball, n = g.score(test["types"], g.marks(test, answers)), g.total(test["types"])
    empty = sum(not a for a in answers)
    await m.answer(
        f"✅ <b>{e(g.name(test))}</b> qabul qilindi.\nNatija: <b>{g.num(ball)}/{n}</b> ({g.pct(ball, n)}%)"
        + (f"\nBelgilanmagan javoblar: {empty}" if empty else "")
        + "\n\nXatolar tahlili test yakunlangach keladi.", reply_markup=app.menu(uid))
    group = app.db.students(st["group_id"])
    if not o["closed_at"] and not any(app.db.missing(tests, s) for s in group):
        if o["due"]:
            app.spawn(app.finish(test["id"], st["group_id"], "hamma topshirdi"))
        else:
            for a in app.cfg.admins:
                await app.send(a, f"ℹ️ <b>{e(g.name(test))}</b>: «{e(app.db.group(st['group_id'])['name'])}» guruhida "
                                  f"hamma topshirdi ({len(group)} kishi).",
                               reply_markup=ikb([("Yakunlash va hisobot", f"end:{test['id']}:{st['group_id']}")]))


@r.message(Join.name, F.text)
async def join_name(m: Message, state: FSMContext, app: App):
    if m.from_user.id in app.cfg.admins and m.text in (B_TESTS, B_GROUPS, "📝 Testlar"):
        await state.clear()
        raise SkipHandler       # ustoz menyuni bosdi: ism emas
    name = " ".join(m.text.split())
    if name in (B_TESTS, B_GROUPS, "📝 Testlar") or not name[0].isalpha() or len(name.split()) < 2 or len(name) > 60:
        return await m.answer("Familiya va ismingizni to‘liq yozing (masalan: Karimova Malika).")
    grp = app.db.one("SELECT * FROM groups WHERE code=?", (await state.get_data())["code"])
    if grp and not app.db.by_tg(m.from_user.id):
        app.db.add_student(grp["id"], name, m.from_user.id)
        await joined(m, state, app, m.from_user.id)
