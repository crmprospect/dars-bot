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
from . import admins, health, joins, matn, mypage, parents, seed
from .app import MARK, B_ADMINS, B_GROUPS, B_PHONE, B_REFRESH, B_REPORT, B_STATS, B_TESTS, OLD_TESTS, App, e, ikb
from .report import split

r = Router()
r.message.filter(F.chat.type == "private")


# Ro‘yxatdan o‘tish: telefon raqam → ism-familiya → guruh. Havola bilan kirilsa, guruh havoladan olinadi.
# Holat bazada turadi: bot qayta yonsa ham yo‘qolmaydi.
def join(app, tg):
    v = app.db.get(f"join:{tg}")
    return json.loads(v) if v else {}


def set_join(app, tg, **kw):
    app.db.put(f"join:{tg}", json.dumps({**join(app, tg), **kw}, ensure_ascii=False))


async def ask_phone(m):
    await m.answer("Ro‘yxatdan o‘tish uchun pastdagi «📱 Telefon raqamimni yuborish» tugmasini bosing.",
                   reply_markup=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=B_PHONE, request_contact=True)]],
                                                    resize_keyboard=True, is_persistent=True))


@r.message(CommandStart())
async def start(m: Message, command: CommandObject, state: FSMContext, app: App):
    await state.clear()
    st = app.db.by_tg(m.from_user.id)
    grp = app.db.group_by_code(command.args)
    if (command.args or "").startswith("p_"):
        return await parents.join(m, command.args[2:], app)
    if (command.args or "").startswith("a_"):
        return await admins.join(m, command.args[2:], app)
    if not st and not grp and not app.is_admin(m.from_user.id) and app.db.children(m.from_user.id):
        return await m.answer(parents.about(app, m.from_user.id), reply_markup=parents.WEEK)
    if st:
        note = "Guruhni faqat ustoz o‘zgartiradi.\n\n" if grp and grp["id"] != st["group_id"] else ""
        return await m.answer(note + app.pending_text(st), reply_markup=app.menu(m.from_user.id))
    if grp or not app.is_admin(m.from_user.id):
        if app.db.is_blocked(m.from_user.id) and not app.is_admin(m.from_user.id):
            return await refused(m, app)
        await m.answer("Assalomu alaykum! Testlarni ishlash uchun bir marta ro‘yxatdan o‘ting.")
        set_join(app, m.from_user.id, code=grp and grp["code"], link=bool(grp))
        return await next_step(m, m.from_user.id, app)
    if app.is_admin(m.from_user.id):
        return await m.answer(
            admin_help(app),
            reply_markup=app.menu(m.from_user.id))


def admin_help(app):
    if seed.waiting(app):
        return "Assalomu alaykum, ustoz! Tayyor testlarni ochish uchun Claude bergan /kalit xabarini shu yerga yuboring."
    out = ["Assalomu alaykum, ustoz!"]
    if app.db.tests():
        out.append(f"Dars testlari doim ochiq: o‘quvchi {g.PASS}% olsa, keyingi dars testi o‘zi ochiladi. 1- va 2-daraja alohida navbatda. "
                   "Guruhga keyin qo‘shilgan o‘quvchi guruh turgan darsdan o‘zi boshlaydi.")
    grps = app.db.groups()
    if len(grps) == 1:
        out.append(f"O‘quvchilar shu havola orqali yoki botga start bosib ro‘yxatdan o‘tadi:\n{app.link(grps[0])}")
    if texts := app.db.always("m"):
        out.append(f"Matnlar ham doim ochiq: o‘quvchi kamida {g.enough(texts[0])} ta to‘g‘ri javob bersa, keyingi matn chiqadi.")
    out.append("Milliy sertifikat va MS namunasini o‘zingiz ochasiz: <b>📝 Testlar</b> → bo‘lim → test → muddat → guruh. "
               "Bir nechtasini birdan ochish uchun «☑️ Bir nechtasini tanlash»ni bosing.")
    return "\n\n".join(out)


async def refused(m, app):
    """Ustoz bloklagan odam: savollar boshlanmaydi."""
    app.db.drop(f"join:{m.chat.id}")
    await m.answer("Siz ro‘yxatdan o‘ta olmaysiz. Bu xato bo‘lsa, ustozga ayting.", reply_markup=ReplyKeyboardRemove())


async def next_step(m, tg, app):
    """Yetishmayotgan keyingi ma’lumotni so‘raydi; hammasi bo‘lsa, ro‘yxatga oladi."""
    j = join(app, tg)
    if app.db.is_blocked(tg, j.get("phone")) and not app.is_admin(tg):
        return await refused(m, app)
    if not j.get("phone"):
        return await ask_phone(m)
    if not j.get("name"):
        return await m.answer("Familiya va ismingizni yozing (masalan: Karimova Malika).")
    groups = app.db.groups()
    grp = app.db.group_by_code(j.get("code")) or (groups[0] if len(groups) == 1 else None)
    if not grp:
        if not groups:
            return await m.answer("Hali guruh ochilmagan. Ustoz guruh ochgach, /start ni bosing.")
        return await m.answer("Guruhingizni tanlang:", reply_markup=ikb(*[[(x["name"], f"gr:{x['id']}")] for x in groups[:90]]))
    # avval guruhdan chiqarilgan o‘quvchi qaytdi: natijalari o‘zi bilan tiklanadi
    back = app.db.former(tg, j["phone"])
    # ustoz oldindan kiritgan ro‘yxatda shu ism bo‘lsa, o‘sha o‘quvchiga ulanadi
    key = sorted(g.norm(j["name"]).split())
    same = next((s for s in app.db.students(grp["id"]) if not s["tg_id"] and sorted(g.norm(s["name"]).split()) == key), None)
    if back:
        if same and not app.db.one("SELECT 1 FROM subs WHERE student_id=?", same["id"]):
            app.db.x("UPDATE OR IGNORE parents SET student_id=? WHERE student_id=?", back["id"], same["id"])
            app.db.x("DELETE FROM students WHERE id=?", same["id"])     # ro‘yxatdagi bo‘sh nusxasi ikkilanmasin
        n = app.db.start_in(grp["id"], back) if grp["id"] != back["group_id"] or app.db.fresh(back["id"]) else back["start"]
        app.db.x("UPDATE students SET active=1, tg_id=?, phone=?, name=?, group_id=?, joined=?, start=? WHERE id=?",
                 tg, j["phone"], j["name"], grp["id"], time.time(), n, back["id"])
    elif same:
        n = app.db.start_in(grp["id"], same) if app.db.fresh(same["id"]) and not same["own"] else same["start"]      # ro‘yxat ancha oldin kiritilgan bo‘lishi mumkin
        app.db.x("UPDATE students SET tg_id=?, phone=?, start=?, linked=? WHERE id=?", tg, j["phone"], n, time.time(), same["id"])
    else:
        app.db.add_student(grp["id"], j["name"], tg, phone=j["phone"])
    joins.add(app, app.db.by_tg(tg)["id"], ("b" if back else "r" if same else "") + ("" if j.get("link") else "x"))
    await joined(m, app, tg)


@r.message(F.contact)
async def contact(m: Message, app: App):
    uid, st = m.from_user.id, app.db.by_tg(m.from_user.id)
    if app.is_admin(uid) and not st and not join(app, uid):
        return
    if m.contact.user_id != uid:
        return await m.answer("Bu boshqa odamning raqami. Pastdagi «📱» tugma orqali o‘z raqamingizni yuboring.")
    phone = "+" + m.contact.phone_number.lstrip("+")
    if st:
        app.db.x("UPDATE students SET phone=? WHERE id=?", phone, st["id"])
        return await m.answer("✅ Raqamingiz saqlandi.\n\n" + app.pending_text(st), reply_markup=app.menu(uid))
    set_join(app, uid, phone=phone)
    await m.answer("✅ Raqam qabul qilindi.", reply_markup=app.menu(uid) if app.is_admin(uid) else ReplyKeyboardRemove())
    await next_step(m, uid, app)


@r.callback_query(F.data.startswith("gr:"))
async def cb_group(c: CallbackQuery, app: App):
    await c.answer()
    grp, j = app.db.group(int(c.data[3:])), join(app, c.from_user.id)
    if not j or app.db.by_tg(c.from_user.id):
        return
    if grp and grp["active"]:
        set_join(app, c.from_user.id, code=grp["code"])
    await next_step(c.message, c.from_user.id, app)


@r.callback_query(F.data.startswith(("new:", "me:", "mv:")))
async def cb_old(c: CallbackQuery):
    await c.answer("Bu tugma eskirgan. /start ni bosing.", show_alert=True)


async def joined(m, app, tg):
    app.db.drop(f"join:{tg}")
    st = app.db.by_tg(tg)
    await m.answer(f"✅ {e(st['name'])}, siz «{e(app.db.group(st['group_id'])['name'])}» guruhidasiz.\n\n"
                   + app.pending_text(st) + (f"\n\n📱 Darslaringiz, natijalaringiz va navbatdagi testingiz bitta sahifada: xabar yozish joyining yonidagi «{mypage.BUTTON}» tugmasi."
                                             if app.cfg.panel_url and not app.is_admin(tg) else ""), reply_markup=app.menu(tg))
    if app.cfg.panel_url and not app.is_admin(tg):
        await mypage.button(app, tg)


@r.message(F.text == B_REFRESH)
async def refresh(m: Message, app: App):
    st = app.db.by_tg(m.from_user.id)
    if st:
        await m.answer(app.pending_text(st), reply_markup=app.menu(m.from_user.id))


@r.message(F.text == B_STATS)
async def stats(m: Message, app: App):
    st = app.db.by_tg(m.from_user.id)
    if st:
        await app.send_mine(st)


@r.message(Command("myid"))
async def myid(m: Message):
    await m.answer(f"Telegram ID: <code>{m.from_user.id}</code>")


@r.message(Command("holat"))
async def holat(m: Message, app: App):
    if app.is_admin(m.from_user.id):
        await m.answer(await health.text(app.bot))


@r.message(Command("zaxira"))
async def zaxira(m: Message, app: App):
    if app.is_main(m.from_user.id) and not await app.backup(force=True):
        await m.answer("❌ Zaxira nusxa yuborilmadi, keyinroq urinib ko‘ring.")


@r.message(Command("kalit"))
async def kalit(m: Message, command: CommandObject, app: App):
    if not app.is_admin(m.from_user.id):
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
    if kind == "test" and app.is_admin(m.from_user.id):
        from .admin import save_test, tell_new
        return tell_new(app, [await save_test(m, d, app)])
    if kind == "ans":
        return await submit(m, d, app)


async def preview(m: Message, test, d, app: App):
    """Ustoz titulni sinab ko‘rdi: natija ko‘rsatiladi, lekin saqlanmaydi."""
    try:
        answers = g.clean_answers(test, d.get("a"))
    except ValueError:
        return await m.answer("Titul eskirgan. Yangi tugmani bosing.", reply_markup=app.menu(m.from_user.id))
    diag = app.diagnosis(test, g.by_topic(test, g.marks(test, answers)))
    for part in split(app.personal(test, answers, True, "👁 {}: sinov, natija saqlanmadi.").replace(MARK, "\n\n" + diag if diag else "")):
        await m.answer(part, reply_markup=app.menu(m.from_user.id))


async def submit(m: Message, d, app: App, quick=False):
    """quick: o‘quvchining sahifasidan kelgan, sahifa rasm chizilib yuborilishini kutmaydi."""
    async def show(*a):
        app.spawn(app.send_result(*a)) if quick else await app.send_result(*a)

    uid = m.from_user.id
    st = app.db.by_tg(uid)
    try:
        test = app.db.test(int(d.get("t")))
    except (TypeError, ValueError):
        test = None
    if test and test["body"]:
        return await matn.web_submit(m, test, d, app)
    at = m.date.timestamp()     # xabar Telegramga yetib kelgan vaqt: bot kechiksa ham o‘quvchi zarar ko‘rmaydi
    items = app.db.agenda(st, min(at, time.time())) if st else []
    item = next((o for o in items if test and o["test_id"] == test["id"]), None)
    if app.is_admin(uid) and test and not item:
        return await preview(m, test, d, app)
    if not st:
        return await m.answer("Avval ro‘yxatdan o‘ting: /start ni bosing.")

    async def refuse(text):
        await m.answer(text, reply_markup=app.menu(uid))

    if not item:
        if test and test["exam"] and app.db.sub(test["id"], st["id"]):
            return await refuse("Siz bu testni topshirgansiz. Milliy sertifikat testi bir marta topshiriladi.")
        if test and app.db.passed(test, st["id"]):
            return await refuse(f"Siz bu testdan {g.PASS}% yoki undan yuqori olgansiz, qayta topshirish shart emas.")
        if test and (now := app.db.locked(test, st)):
            return await refuse(f"🔒 Avval «{e(g.name(now))}»dan kamida {g.PASS}% oling, keyin bu test ochiladi.")
        if test and g.section(test) != "d":
            return await refuse("Bu testning vaqti tugagan." if app.db.open_(test["id"], st["group_id"])
                                else "Bu test sizning guruhingiz uchun ochiq emas.")
        return await refuse("Bu titul sizga mos emas. Pastdagi tugmani bosing.")
    try:
        answers = g.clean_answers(test, d.get("a"))
    except ValueError as ex:
        logging.warning("titul xato: %s", ex)
        return await refuse("Titul o‘qilmadi. «🔄 Yangilash»ni bosib, titulni qayta oching.")
    again = item["again"]
    if at < again and item["due"] and again >= item["due"]:
        return await refuse("⏳ Qayta yuborishga vaqt qolmadi: muddat 1 soat o‘tmasdan tugaydi. Bu urinish hisoblanmadi.")
    if at < again:
        return await refuse(f"⏳ Qayta yuborish soat {app.hour(again)} dan keyin ochiladi. Bu urinish hisoblanmadi, javoblaringiz titulda turibdi.\n"
                            "Shu vaqtda xato mavzularni takrorlang: «📊 Bilim tahlilim».")
    app.db.add_sub(test, st["id"], answers, at)
    (ball, n), p = g.tally(test, g.marks(test, answers)), g.result(test, answers)
    empty = sum(not a for a in answers)
    at_ = app.db.attempts(test["id"], st["id"])
    tries = len(at_)
    out = (f"<b>{e(g.name(test))}</b> tekshirildi" + (f" ({tries}-urinish)" if tries > 1 else "")
           + f".\nNatija: <b>{g.num(ball)}/{n}</b> ({p}%)" + (f"\n{g.path([a['pct'] for a in at_])}" if tries > 1 else "")
           + (f"\nBelgilanmagan javoblar: {empty}" if empty else ""))
    prev = at_[-2]["topics"] if tries > 1 else ()
    sec, due, ok = g.section(test), item["due"], p >= g.PASS
    if test["exam"]:
        if app.db.fully_closed(test["id"]):         # natijalar hisoblanib bo‘lgan edi
            app.late[test["id"]] = (time.time(), [*app.late.get(test["id"], (0, []))[1], st["id"]])
            return await refuse("✅ Javobingiz muddatida yuborilgan, kechikib yetgan bo‘lsa ham qabul qilindi.\n"
                                f"Natija: <b>{g.num(ball)}/{n}</b> ({p}%). Sertifikat balli bir necha daqiqada keladi.")
        out = "✅ " + out + MARK + "\n\n🎓 Sertifikat balli va daraja test hamma uchun tugagach chiqadi" \
            + (f" (sizning guruhingizda {app.fmt(due)})." if due else ".")
        app.spawn(parents.tell(app, st, test, answers, prev))
        return await show(st, test, answers, out, prev)
    again = app.db.retry_at(test["id"], st["id"])
    if ok:
        wrong = [x for x, r_ in zip(g.labels(test["types"]), g.marks(test, answers)) if not r_]
        out = "✅ " + out + MARK
        if sec == "d" and wrong:        # dars testi yakunlanmaydi, xato raqamlari shu yerda aytiladi
            out += "\n\n❌ Xato savollar: " + g.join(wrong)
    else:
        retry = "Muddat 1 soat o‘tmasdan tugaydi, shuning uchun qayta ishlashga vaqt qolmadi." if due and again >= due else \
            f"Shu mavzularni takrorlang. Soat {app.hour(again)} dan keyin pastdagi 🔁 tugma orqali qayta yuborasiz. Oldingi javoblaringiz titulda turadi."
        out = (f"⚠️ <b>Diqqat! Natijangiz {g.PASS}% dan past.</b>\n"
               + (f"{g.PASS}% olmaguningizcha keyingi dars testi ochilmaydi.\n\n" if sec == "d" else "\n") + out
               + MARK + "\n\n" + retry)
    if ok:
        out += "\n\n🎉 Test siz uchun tugadi.\n\n" + app.pending_text(st)
    await show(st, test, answers, out, prev)
    app.spawn(parents.tell(app, st, test, answers, prev))
    group, o = [s for s in app.db.students(st["group_id"]) if app.db.applies(test, s)], app.db.open_(test["id"], st["group_id"])
    if ok and not (o and o["closed_at"]) and all(app.db.passed(test, s["id"]) for s in group):
        k = f"{test['id']}:{st['group_id']}"
        for a in app.admins():
            await app.send(a, f"🎉 <b>{e(g.name(test))}</b>: «{e(app.db.group(st['group_id'])['name'])}» guruhida "
                              f"hamma {g.PASS}% dan o‘tdi ({len(group)} kishi).",
                           reply_markup=ikb([("Yakunlash va hisobot", f"end:{k}") if o else ("📊 Hisobot", f"r:{k}")]))


@r.message(StateFilter(None), F.text, ~F.text.startswith("/"))
async def join_name(m: Message, app: App):
    uid, j = m.from_user.id, join(app, m.from_user.id)
    admin = app.is_admin(uid)
    if app.db.by_tg(uid) or (admin and not j):
        raise SkipHandler
    if admin and m.text in (B_TESTS, B_GROUPS, B_REPORT, B_ADMINS, OLD_TESTS):
        app.db.drop(f"join:{uid}")
        raise SkipHandler       # ustoz menyuni bosdi: ism emas
    if not j and app.db.children(uid):      # ota-ona yozdi: undan ro‘yxatdan o‘tish so‘ralmaydi
        return await m.answer(parents.about(app, uid), reply_markup=parents.WEEK)
    if j.get("phone") and not j.get("name"):
        name = " ".join(m.text.split())
        if name in (B_TESTS, B_GROUPS, B_STATS, B_REPORT, B_ADMINS, OLD_TESTS) or not name[0].isalpha() or len(name.split()) < 2 or len(name) > 60:
            return await m.answer("Familiya va ismingizni to‘liq yozing (masalan: Karimova Malika).")
        set_join(app, uid, name=name)
    await next_step(m, uid, app)
