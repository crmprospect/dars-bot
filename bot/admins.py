"""Qo‘shimcha adminlar. Bosh admin (.env dagi ADMIN_IDS) bir kishilik havola beradi, bosgan odam admin bo‘ladi va
adminlarni boshqarishdan tashqari hamma ishni qiladi. Ro‘yxat bazada turadi va har so‘rovda qayta o‘qiladi: olib tashlangan admin shu zahoti to‘xtaydi."""
import logging
import time

from aiogram import F, Router
from aiogram.filters import BaseFilter, Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, MenuButtonDefault, MenuButtonWebApp, Message, ReplyKeyboardRemove, WebAppInfo

from .admin import ints, show
from .app import B_ADMINS, App, e, ikb

log = logging.getLogger("dars")


class IsMain(BaseFilter):
    async def __call__(self, ev, app: App):
        return app.is_main(ev.from_user.id)


r = Router()
r.message.filter(F.chat.type == "private", IsMain())
r.callback_query.filter(IsMain())


async def menu_button(app, uid, on=True):
    """Chatdagi «Boshqaruv» tugmasi."""
    from . import panel         # panel moduli shu faylga tayanadi: aylanma bog‘lanish bo‘lmasin
    try:
        await app.bot.set_chat_menu_button(chat_id=uid, menu_button=MenuButtonWebApp(text="Boshqaruv", web_app=WebAppInfo(url=panel.url(app)))
                                           if on and app.cfg.panel_url else MenuButtonDefault())
    except Exception as ex:         # botga hali start bosmagan
        log.warning("menyu tugmasi qo‘yilmadi: %s", ex)


def invite(app) -> str:
    """Bosh admin yo‘naltiradigan tayyor xabar."""
    return ("Assalomu alaykum! Sizni dars botiga admin qilib qo‘shmoqchiman. Shu havolani bosing, keyin «Start» tugmasini bosing:\n"
            f"https://t.me/{app.username}?start=a_{app.db.admin_code()}\n\nHavola bir kishiga ishlaydi va 2 kun amal qiladi.")


async def join(m, code, app: App):
    """/start a_… : havola bir kishiga ishlaydi."""
    u = m.from_user
    if app.is_main(u.id):       # bosh admin bosib ko‘rsa, havola sarflanmaydi
        return await m.answer("Bu havola yangi admin uchun. Uni o‘sha odamga yuboring, siz bossangiz ishlatilmaydi.")
    if app.db.is_admin(u.id):
        return await m.answer("Siz allaqachon adminsiz.", reply_markup=app.menu(u.id))
    name = u.full_name + (f" (@{u.username})" if u.username else "")
    st = app.db.by_tg(u.id)
    if st:                      # o‘quvchi admin bo‘lib qolsa, javob kalitlarini ko‘radi
        if app.db.admin_open(code):
            for a in app.cfg.admins:
                await app.send(a, f"⚠️ Admin havolasini o‘quvchi <b>{e(st['name'])}</b> bosdi. U admin qilinmadi, havola hali ishlaydi.",
                               reply_markup=ikb([("🔑 Adminlar", "adm")]))
        return await m.answer("Bu havola siz uchun emas.", reply_markup=app.menu(u.id))
    if not app.db.link_admin(code, u.id, name):
        return await m.answer("Bu havola ishlatilgan yoki eskirgan. Bosh admindan yangi havola so‘rang.")
    app.db.drop(f"join:{u.id}")
    await m.answer("✅ Siz endi adminsiz. O‘quvchilar, testlar va hisobotlar pastdagi tugmalarda"
                   + (", hammasi bitta sahifada esa xabar yozish joyining yonidagi «Boshqaruv» tugmasida." if app.cfg.panel_url else "."), reply_markup=app.menu(u.id))
    await menu_button(app, u.id)
    for a in app.cfg.admins:
        await app.send(a, f"🔑 <b>{e(name)}</b> admin bo‘ldi. Tanimasangiz, darrov olib tashlang.",
                       reply_markup=ikb([("❌ Olib tashlash", f"admd:{app.db.admin_by_tg(u.id)['id']}")], [("🔑 Adminlar", "adm")]))


async def drop(app, aid):
    """Olib tashlaydi: yozuvi o‘chishi bilan hamma tekshiruvdan o‘tmay qoladi. Ismi qaytadi, topilmasa None."""
    x = app.db.drop_admin(aid)
    if not x:
        return None
    uid = x["tg_id"]
    app.plan.pop(uid, None)
    for k in [k for k in app.picked if k[0] == uid]:
        del app.picked[k]
    await menu_button(app, uid, False)
    await app.send(uid, "Siz endi admin emassiz.", reply_markup=app.menu(uid) or ReplyKeyboardRemove())
    return x["name"]


def page(app):
    xs, n = app.db.extra_admins(), app.db.admin_waiting()
    text = ("🔑 <b>Adminlar</b>\n\nSiz bosh adminsiz. Qo‘shimcha adminlar hamma ishni qiladi: o‘quvchilar, testlar, kalitlar, hisobotlar, o‘chirish ham. "
            "Admin qo‘shish va olib tashlash, kunlik zaxira nusxa faqat sizda.\n\n"
            + ("Qo‘shimcha adminlar:\n" + "\n".join(f"• {e(x['name'])}, {app.fmt(x['joined'])[:10]} dan" for x in xs) if xs else "Hali qo‘shimcha admin yo‘q.")
            + (f"\n\nHali bosilmagan havolalar: {n} ta." if n else ""))
    return text, ikb([("➕ Admin qo‘shish", "admn")], *[[(f"❌ {x['name']}"[:60], f"admd:{x['id']}")] for x in xs],
                     [("🚫 Bosilmagan havolalarni bekor qilish", "admc")] if n else [])


@r.message(F.text == B_ADMINS)
@r.message(Command("adminlar"))
async def m_page(m: Message, state: FSMContext, app: App):
    await state.clear()
    t, kb = page(app)
    await m.answer(t, reply_markup=kb)


@r.callback_query(F.data == "adm")
async def c_page(c: CallbackQuery, app: App):
    await show(c, *page(app))


@r.callback_query(F.data == "admn")
async def c_new(c: CallbackQuery, app: App):
    await c.answer("Keyingi xabarni yangi adminga yo‘naltiring")
    await c.message.answer(invite(app))


@r.callback_query(F.data == "admc")
async def c_cancel(c: CallbackQuery, app: App):
    app.db.cancel_admin_codes()
    await show(c, *page(app), toast="Havolalar bekor qilindi")


@r.callback_query(F.data.startswith("admd:"))
async def c_del(c: CallbackQuery, app: App):
    x = app.db.admin_row(ints(c)[0])
    if not x:
        return await show(c, *page(app), toast="Bu admin allaqachon olib tashlangan")
    await show(c, f"<b>{e(x['name'])}</b> admin bo‘lmay qoladi: bot menyusi va «Boshqaruv» sahifasi unga shu zahoti yopiladi, u olgan va hali bosilmagan ota-ona havolalari ham bekor bo‘ladi. Olib tashlansinmi?",
               ikb([("Ha, olib tashlansin", f"admdd:{x['id']}"), ("Yo‘q", "adm")]))


@r.callback_query(F.data.startswith("admdd:"))
async def c_del_do(c: CallbackQuery, app: App):
    name = await drop(app, ints(c)[0])
    await show(c, *page(app), toast="✅ Olib tashlandi" if name else "Bu admin allaqachon olib tashlangan")
