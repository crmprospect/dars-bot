"""Ustoz: guruhlar, testlar, muddat, hisobot."""
import io
import json
import re
import time

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from . import grading as g
from . import exam, matn, progress, report
from .app import B_GROUPS, B_REPORT, B_TESTS, OLD_TESTS, App, e, ikb


class IsAdmin(BaseFilter):
    async def __call__(self, ev, app: App):
        return app.is_admin(ev.from_user.id)


r = Router()
r.message.filter(F.chat.type == "private", IsAdmin())
r.callback_query.filter(IsAdmin())


class S(StatesGroup):
    group = State()
    rename = State()
    roster = State()
    due = State()
    key = State()


async def show(c: CallbackQuery, text, kb, toast=None):
    await c.answer(toast)       # avval tugma «o‘ylab turishi» to‘xtaydi
    try:
        await c.message.edit_text(text, reply_markup=kb)
    except TelegramBadRequest as ex:
        if "not modified" not in str(ex):
            await c.message.answer(text, reply_markup=kb)


def ints(c):
    return [int(x) for x in c.data.split(":")[1:]]


# ---------------- guruhlar
def groups_view(app):
    rows = [[(f"{x['name']} ({len(app.db.students(x['id']))})", f"g:{x['id']}")] for x in app.db.groups()]
    return ("Guruhni tanlang:" if rows else "Hali guruh yo‘q."), ikb(*rows, [("➕ Yangi guruh", "gnew")], black(app))


def black(app):
    n = len(app.db.blocked_all())
    return [(f"🚫 Bloklanganlar: {n}", "jl")] if n else []


def group_view(app, gid):
    grp, st = app.db.group(gid), app.db.students(gid)
    on = sum(bool(s["tg_id"]) for s in st)
    text = (f"👥 <b>{e(grp['name'])}</b>\nO‘quvchilar: {len(st)}, botga ulangan: {on}\n"
            f"\n"
            f"O‘quvchilar uchun havola:\n{app.link(grp)}")
    return text, ikb([("👤 O‘quvchilar", f"gs:{gid}"), ("➕ Ro‘yxat kiritish", f"ga:{gid}")],
                     [("📝 Shu guruh testlari va natijalari", f"tg:{gid}")],
                     [("👨‍👩‍👧 Ota-onalarni ulash", f"otg:{gid}")] if st else [],
                     [("🎚 Darajalar", f"lv:{gid}"), ("✏️ Guruh nomi", f"gn:{gid}")],
                     [(f"🚩 Yangi o‘quvchi {app.db.newcomer(gid)}-darsdan boshlaydi", f"gf:{gid}")] if app.db.lessons() else [],
                     [] if st else [("🗑 Guruhni o‘chirish", f"gd:{gid}")], [("⬅️ Guruhlar", "gl")], black(app) if len(app.db.groups()) == 1 else [])


@r.message(F.text == B_GROUPS)
async def m_groups(m: Message, state: FSMContext, app: App):
    await state.clear()
    grps = app.db.groups()
    t, kb = group_view(app, grps[0]["id"]) if len(grps) == 1 else groups_view(app)
    await m.answer(t, reply_markup=kb)


@r.callback_query(F.data == "gl")
async def c_groups(c: CallbackQuery, app: App):
    await show(c, *groups_view(app))


@r.callback_query(F.data == "gnew")
async def c_gnew(c: CallbackQuery, state: FSMContext):
    await state.set_state(S.group)
    await c.message.answer("Guruh nomini yozing (masalan: 11-A yoki Dushanba 15:00).")
    await c.answer()


@r.callback_query(F.data.startswith("gn:"))
async def c_rename(c: CallbackQuery, state: FSMContext):
    await c.answer()
    await state.set_state(S.rename)
    await state.update_data(gid=ints(c)[0])
    await c.message.answer("Guruhning yangi nomini yozing. O‘quvchilar guruh tanlashda shu nomni ko‘radi.")


@r.message(S.rename, F.text)
async def t_rename(m: Message, state: FSMContext, app: App):
    gid = (await state.get_data())["gid"]
    await state.clear()
    app.db.x("UPDATE groups SET name=? WHERE id=?", " ".join(m.text.split())[:40], gid)
    t, kb = group_view(app, gid)
    await m.answer("✅ Nomi o‘zgardi.\n\n" + t, reply_markup=kb)


@r.callback_query(F.data.startswith("gd:"))
async def c_hide(c: CallbackQuery, app: App):
    gid = ints(c)[0]
    if app.db.students(gid):
        return await c.answer("Guruhda o‘quvchi bor. Avval ularni boshqa guruhga o‘tkazing.", show_alert=True)
    name = app.db.group(gid)["name"]
    app.db.hide_group(gid)
    app.tell_main(c.from_user.id, f"<b>{e(name)}</b> guruhini o‘chirdi. Unda o‘quvchi yo‘q edi.")
    await show(c, *groups_view(app), toast="Guruh o‘chirildi")


@r.callback_query(F.data.startswith("g:"))
async def c_group(c: CallbackQuery, app: App):
    await show(c, *group_view(app, *ints(c)))


@r.callback_query(F.data.startswith("ga:"))
async def c_roster(c: CallbackQuery, state: FSMContext):
    await state.set_state(S.roster)
    await state.update_data(gid=ints(c)[0])
    await c.message.answer("O‘quvchilar ro‘yxatini yuboring, har qatorda bitta familiya va ism. "
                           ""
                           "Shunda botga umuman kirmaganlar ham «yubormagan»lar ro‘yxatida ko‘rinadi.")
    await c.answer()


@r.callback_query(F.data.startswith("gs:"))
async def c_students(c: CallbackQuery, app: App):
    gid = ints(c)[0]
    rows = [[(("✅ " if s["tg_id"] else "▫️ ") + s["name"], f"s:{s['id']}")] for s in app.db.students(gid)[:95]]
    await show(c, "✅ botga ulangan, ▫️ hali ulanmagan.\nO‘zgartirish uchun ismni bosing.",
               ikb(*rows, [("⬅️ Guruh", f"g:{gid}")]))


def levels_view(app, gid):
    rows = [[((f"{s['level']}-daraja" if s["level"] else "ikkalasi") + f": {s['name']}", f"lvs:{s['id']}")] for s in app.db.students(gid)[:95]]
    return ("Bu bo‘lim shart emas. Odatda o‘quvchi dars testlarining ikkala darajasini alohida navbatda ishlaydi. "
            "Daraja belgilasangiz, unga faqat o‘shasi chiqadi.\n\nIsmni bossangiz, almashadi: ikkalasi → 1-daraja → 2-daraja.",
            ikb(*rows, [("⬅️ Guruh", f"g:{gid}")]))


@r.callback_query(F.data.startswith("lv:"))
async def c_levels(c: CallbackQuery, app: App):
    await show(c, *levels_view(app, *ints(c)))


@r.callback_query(F.data.startswith("lvs:"))
async def c_level(c: CallbackQuery, app: App):
    s = app.db.student(ints(c)[0])
    app.set_level(s, (s["level"] + 1) % 3)
    await show(c, *levels_view(app, s["group_id"]))


@r.callback_query(F.data.startswith("s:"))
async def c_student(c: CallbackQuery, app: App):
    await student_page(c, app, ints(c)[0])


async def student_page(c, app, sid, toast=None):
    s = app.db.student(sid)
    done = [(t, h) for x in reversed(app.lessons()) for t in x if (h := app.db.history(t["id"], s["id"]))]
    res = "".join(f"\n• {e(g.name(t))}: {' → '.join(f'{p}%' for p in h[-8:])}" for t, h in done[-30:])
    await show(c, f"👤 <b>{e(s['name'])}</b>\nGuruhi: {e(app.db.group(s['group_id'])['name'])}\nTelefon: {e(s['phone'] or 'hali yubormagan')}" + (f"\n\nNatijalari:{res}" if res else ""), ikb(
        [("📊 Ota-onasi uchun hisobot", f"ru:{s['id']}")],
        [(f"👨‍👩‍👧 Ota-onasi: {len(app.db.parents(s['id'])) or 'ulanmagan'}", f"ota:{s['id']}")] if s["active"] else [],
        [(f"🚩 {s['start']}-darsdan boshlaydi", f"ss:{s['id']}")] if app.db.lessons() else [],
        [("🔀 Boshqa guruhga o‘tkazish", f"sm:{s['id']}")] if len(app.db.groups()) > 1 else [],
        [("Telegramdan uzish", f"su:{s['id']}")] if s["tg_id"] else [],
        [("Guruhdan chiqarish", f"sd:{s['id']}")], [("⬅️ O‘quvchilar", f"gs:{s['group_id']}")]), toast)


# ---------------- boshlaydigan dars: guruhga keyin qo‘shilgan o‘quvchi oldingi darslarni ishlashi shart emas
def start_rows(app, cb, now, low=0):
    ns = sorted({n for t in app.db.lessons() if (n := g.lesson_no(t["title"])) is not None and n >= low})[:80]
    row = [(f"✅ {n}" if n == now else str(n), f"{cb}:{n}") for n in ns]
    return [row[i:i + 5] for i in range(0, len(row), 5)]


@r.callback_query(F.data.startswith("ss:"))
async def c_start(c: CallbackQuery, app: App):
    s = app.db.student(ints(c)[0])
    await show(c, f"🚩 <b>{e(s['name'])}</b> qaysi darsdan boshlasin?\nUndan oldingi darslar unga chiqmaydi va talab qilinmaydi. "
                  "Tanlasangiz, o‘quvchiga yangi testlari darrov boradi.", ikb(*start_rows(app, f"st:{s['id']}", s["start"]), [("⬅️ Orqaga", f"s:{s['id']}")]))


@r.callback_query(F.data.startswith("st:"))
async def c_start_do(c: CallbackQuery, app: App):
    sid, n = ints(c)
    old = app.db.student(sid)
    app.db.x("UPDATE students SET start=?, own=1 WHERE id=?", n, sid)
    await student_page(c, app, sid, f"✅ {n}-darsdan boshlaydi")
    if old["start"] != n:
        app.spawn(app.send_agendas(None, [app.db.student(sid)]))


@r.callback_query(F.data.startswith("gf:"))
async def c_group_start(c: CallbackQuery, app: App):
    gid = ints(c)[0]
    grp = app.db.group(gid)
    now, n = app.db.pace(gid), app.db.newcomer(gid)
    await show(c, f"🚩 <b>{e(grp['name'])}</b>: endi qo‘shiladigan o‘quvchi <b>{n}-darsdan</b> boshlaydi. Oldingi darslar unga chiqmaydi va talab qilinmaydi.\n\n"
                  + ("Bu guruh hozir turgan dars, u o‘zi yangilanib boradi. Tanlash shart emas. " if n == now else
                     "Guruh oldinga yurgani sari bu dars o‘zi yangilanib boradi. ")
                  + "Keyinroqdan boshlasin desangiz, darsni bosing. Bitta o‘quvchinikini uning kartasida o‘zgartirasiz.",
               ikb(*start_rows(app, f"gt:{gid}", n, now or 0), [("⬅️ Orqaga", f"g:{gid}")]))


@r.callback_query(F.data.startswith("gt:"))
async def c_group_start_do(c: CallbackQuery, app: App):
    gid, n = ints(c)
    app.db.x("UPDATE groups SET start=? WHERE id=?", n, gid)
    k = sum(s["start"] != n for s in app.db.students(gid))
    if not k:
        return await show(c, *group_view(app, gid), toast=f"✅ Yangi o‘quvchi {n}-darsdan boshlaydi")
    await show(c, f"✅ Endi qo‘shiladigan o‘quvchi {n}-darsdan boshlaydi.\n\nGuruhda hozir bor o‘quvchilar-chi? Ulardan {k} tasi boshqa darsdan boshlagan. "
                  f"Hammasini {n}-darsga o‘tkazsangiz, oldingi darslar ulardan talab qilinmaydi va har biriga yangi testlari boradi.",
               ikb([(f"Hamma {n}-darsdan boshlasin", f"gta:{gid}:{n}")], [("Yo‘q, faqat yangilar", f"g:{gid}")]))


@r.callback_query(F.data.startswith("gta:"))
async def c_group_start_all(c: CallbackQuery, app: App):
    gid, n = ints(c)
    app.db.x("UPDATE students SET start=?, own=0 WHERE group_id=? AND active=1", n, gid)
    await show(c, *group_view(app, gid), toast=f"✅ Hamma {n}-darsdan boshlaydi")
    app.spawn(app.send_agendas(c.from_user.id, [s for s in app.db.students(gid) if s["tg_id"]]))


@r.callback_query(F.data.startswith("sm:"))
async def c_move(c: CallbackQuery, app: App):
    s = app.db.student(ints(c)[0])
    await show(c, f"<b>{e(s['name'])}</b> qaysi guruhga o‘tadi?", ikb(
        *[[(x["name"], f"sg:{s['id']}:{x['id']}")] for x in app.db.groups() if x["id"] != s["group_id"]],
        [("⬅️ Orqaga", f"s:{s['id']}")]))


@r.callback_query(F.data.startswith("sg:"))
async def c_move_do(c: CallbackQuery, app: App):
    sid, gid = ints(c)
    s, grp = app.db.student(sid), app.db.group(gid)
    if not s["active"] or not grp["active"] or s["group_id"] == gid:
        return await c.answer("O‘zgarish yo‘q.")
    old = s["group_id"]
    app.db.move(sid, gid)
    await show(c, *group_view(app, old), toast=f"✅ {s['name']} → {grp['name']}"[:190])
    if s["tg_id"]:
        await app.send(s["tg_id"], f"Ustoz sizni «{e(grp['name'])}» guruhiga o‘tkazdi.\n\n" + app.pending_text(app.db.student(sid)),
                       reply_markup=app.menu(s["tg_id"]))


@r.callback_query(F.data.startswith(("su:", "sd:")))
async def c_student_do(c: CallbackQuery, app: App):
    s = app.db.student(ints(c)[0])
    if c.data.startswith("su:"):
        app.db.x("UPDATE students SET tg_id=NULL WHERE id=?", s["id"])
        if s["tg_id"]:
            app.tell_main(c.from_user.id, f"{app.out_of(s)}ni Telegramdan uzdi. Natijalari saqlangan.")
        return await show(c, *group_view(app, s["group_id"]))
    n = app.db.one("SELECT COUNT(*) n FROM subs WHERE student_id=?", s["id"])["n"]
    await show(c, f"<b>{e(s['name'])}</b> «{e(app.db.group(s['group_id'])['name'])}» guruhidan chiqarilsinmi?\n"
                  f"U testlarni ko‘rmay qoladi. Natijalari ({n} ta test) saqlanadi, qaytsa tiklanadi.",
               ikb([("Ha, chiqarilsin", f"sdd:{s['id']}"), ("Yo‘q", f"s:{s['id']}")]))


@r.callback_query(F.data.startswith("sdd:"))
async def c_remove(c: CallbackQuery, app: App):
    s = app.db.student(ints(c)[0])
    if s["active"]:
        app.db.remove(s["id"])
        app.tell_main(c.from_user.id, f"{app.out_of(s)}ni guruhdan chiqardi. Natijalari saqlangan, qaytarish mumkin.")
    await show(c, f"<b>{e(s['name'])}</b> guruhdan chiqarildi. Natijalari saqlab qo‘yildi.",
               ikb([("↩️ Qaytarish", f"sr:{s['id']}")], [("⬅️ O‘quvchilar", f"gs:{s['group_id']}")]))


@r.callback_query(F.data.startswith("sr:"))
async def c_restore(c: CallbackQuery, app: App):
    s = app.db.student(ints(c)[0])
    ok = app.db.restore(s["id"])
    await show(c, *group_view(app, s["group_id"]), toast=f"✅ {s['name']} qaytarildi"[:190] if ok else "O‘quvchi allaqachon guruhda yoki guruh o‘chirilgan.")
    s = app.db.student(s["id"])
    if ok:
        app.tell_main(c.from_user.id, f"{app.out_of(s)}ni guruhga qaytardi.")
    if ok and s["tg_id"]:
        await app.send(s["tg_id"], "Siz yana guruhdasiz.\n\n" + app.pending_text(s), reply_markup=app.menu(s["tg_id"]))


# ---------------- testlar
def status(app, o):
    if not o:
        return "ochilmagan"
    if o["closed_at"]:
        return "yakunlangan"
    return f"{app.fmt(o['due'])} gacha" if o["due"] else "ochiq, muddatsiz"


# Dars testlari doim ochiq (81% → keyingisi). Qolganini ustoz ochadi: bo‘lim → test → muddat → guruh
SECTIONS = {"d": "📘 Dars testlari", "m": "📖 Matnlar", "e": "🎓 Milliy sertifikat testi", "n": "🧩 MS test namunasi"}


ALWAYS = f"Doim ochiq, muddatsiz. O‘quvchi {g.PASS}% olsa, keyingi dars testi o‘zi ochiladi. 1- va 2-daraja alohida navbat."
ALWAYS_M = "Doim ochiq, muddatsiz. Har turi alohida navbat: o‘quvchi 5 ta savoldan kamida 4 tasini topsa, keyingi matn o‘zi chiqadi."
SEND = [("📣 O‘quvchilarga testlarini yuborish", "sn")]


def section_tests(app, sec, level=None):
    ts = [t for t in app.db.tests() if g.section(t) == sec and level in (None, t["level"])]
    return sorted(ts, key=lambda t: (*g.order(t["title"]), t["level"]))


def tests_view(app):
    return ("📝 <b>Testlar</b>\nQaysi bo‘limdagi test kerak?" if app.db.tests() else "Hali test yo‘q. «➕ Yangi test» tugmasi orqali qo‘shing.",
            ikb(*[[(f"{nm} ({len(section_tests(app, s))})", f"sec:{s}")] for s, nm in SECTIONS.items()]))


def text_kinds(app) -> list[str]:
    return list(dict.fromkeys(g.word(t["title"]) for t in app.db.always("m")))


PAGE = 50                   # bir xabarda shuncha matn: Telegram 100 tadan ortiq tugmani qabul qilmaydi


def texts_view(app, k=None, page=0):
    """Matn turlari; k berilsa, shu turdagi matnlar, sahifalab."""
    kinds, ts = text_kinds(app), app.db.always("m")
    if not kinds:
        return f"<b>{SECTIONS['m']}</b>\nHali matn yo‘q. Matnlar faylini (.json) shu yerga yuborsangiz, qo‘shiladi.", ikb([("⬅️ Bo‘limlar", "tl")])
    if k is None or k >= len(kinds):
        return f"<b>{SECTIONS['m']}</b>\n{ALWAYS_M}\n\nTurini tanlang:", ikb(
            *[[(f"{w[0].upper()}{w[1:]}lar ({sum(g.word(t['title']) == w for t in ts)})", f"sl:m:{i}")] for i, w in enumerate(kinds)], SEND, [("⬅️ Bo‘limlar", "tl")])
    mine = [t for t in ts if g.word(t["title"]) == kinds[k]]
    n = -(-len(mine) // PAGE)
    page = min(page, n - 1)
    rows = [(f"{(x := overall(app, t['id']))[0]} {t['title']}: {x[1]}", f"t:{t['id']}") for t in mine[page * PAGE:(page + 1) * PAGE]]
    turn = [(f"{'• ' if i == page else ''}{i * PAGE + 1}–{min((i + 1) * PAGE, len(mine))}", f"sl:m:{k}:{i}") for i in range(n)] if n > 1 else []
    return f"<b>{SECTIONS['m']}</b>\n{ALWAYS_M}\nMatnni tanlang:", ikb(turn, *[[x] for x in rows], turn, [("⬅️ Orqaga", "sec:m")])


def section_view(app, sec):
    if sec == "m":
        return texts_view(app)
    lvs = sorted({t["level"] for t in section_tests(app, sec)}, key=lambda n: n or 9)
    if sec != "d" or len(lvs) < 2:
        return list_view(app, sec, lvs[0] if lvs else 0)
    return f"<b>{SECTIONS[sec]}</b>\n{ALWAYS}\n\nDarajani tanlang:", ikb(
        *[[(f"{n}-daraja" if n else "Darajasiz", f"sl:{sec}:{n}")] for n in lvs], SEND, [("⬅️ Bo‘limlar", "tl")])


def overall(app, tid):
    """Test guruhlarda qay holatda: belgi va qisqa izoh."""
    grps = app.db.groups()
    t = app.db.test(tid)
    if g.line(t):
        n = app.db.passed_count(tid)
        return "✅" if n else "▫️", f"{n} kishi o‘tdi"
    os = [o for x in grps if (o := app.db.open_(tid, x["id"]))]
    live = sum(not o["closed_at"] for o in os)
    where = "" if len(grps) < 2 else f" {live} ta guruhda"
    return ("🟢", f"ochiq{where}") if live else ("🔒", "yakunlangan") if os else ("▫️", "ochilmagan")


def back_of(app, t):
    if t["body"]:
        w = g.word(t["title"])
        at = [x["id"] for x in app.db.always("m") if g.word(x["title"]) == w].index(t["id"])
        return f"sl:m:{text_kinds(app).index(w)}:{at // PAGE}"
    return f"sl:{g.section(t)}:{t['level']}" if g.section(t) == "d" else f"sec:{g.section(t)}"


def list_view(app, sec, level, picked=None, page=0):
    """Bo‘limdagi testlar; picked — bir nechtasi belgilanayotgan bo‘lsa, tanlanganlar."""
    if sec == "m":
        return texts_view(app, level, page)
    ts, rows = section_tests(app, sec, level if sec == "d" else None)[:80], []
    for t in ts:
        nm = t["title"].removesuffix(" testi")
        if picked is None:
            mark, word = overall(app, t["id"])
            rows.append([(f"{mark} {nm}: {word}", f"t:{t['id']}")])
        else:
            rows.append((f"{'✅' if t['id'] in picked else '⬜️'} {nm}", f"mx:{sec}:{level}:{t['id']}"))
    head = f"<b>{SECTIONS[sec]}</b>" + (f", {level}-daraja" if level else "") + "\n"
    by_level = sec == "d" and len({t["level"] for t in section_tests(app, sec)}) > 1
    back = [("⬅️ Orqaga", "sec:d" if by_level else "tl")]
    if sec == "d":
        head += ALWAYS + "\n"
    if sec == "e":
        head += "Yangi test uchun «➕ Yangi test»ni bosib, turini «Milliy sertifikat testi» qiling va javoblarini kiriting. Muddat qo‘yishingiz bilan hamma guruh ishlay oladi.\n"
    if not ts:
        return head + "\nBu bo‘limda hali test yo‘q.", ikb(back)
    if picked is not None:
        return head + f"Testlarni belgilang, keyin muddatni bosing. Belgilandi: <b>{len(picked)}</b> ta", ikb(
            *[rows[i:i + 2] for i in range(0, len(rows), 2)], *(due_rows(f"md:{sec}:{level}", f"mc:{sec}:{level}") if picked else []),
            [("⬅️ Orqaga", f"sl:{sec}:{level}")])
    return head + "Testni tanlang:", ikb([("☑️ Bir nechtasini tanlash", f"mm:{sec}:{level}")] if len(ts) > 1 and sec == "n" else [], *rows,
                                         SEND if sec == "d" and not by_level else [], back)


def due_rows(cb, custom):
    return [[("Bugun 23:59", f"{cb}:0"), ("Ertaga 23:59", f"{cb}:1"), ("Indinga 23:59", f"{cb}:2")],
            [("📅 Boshqa sana", custom), ("Muddatsiz ochish", f"{cb}:-1")]]


def start_plan(app, uid, tids, due):
    """Test va muddat tanlandi, endi guruh. Guruh bitta bo‘lsa, u belgilangan turadi."""
    grps = app.db.groups()
    app.plan[uid] = {"n": int(time.time() * 1000), "tids": tids, "due": due, "gids": {grps[0]["id"]} if len(grps) == 1 else set()}
    return plan_view(app, uid)


def plan_view(app, uid):
    p, grps = app.plan[uid], app.db.groups()
    tests = [t for i in p["tids"] if (t := app.db.test(i))]
    names = [f"• {e(g.name(t))}" for t in tests]
    text = "📝 <b>Ochiladigan test</b>\n" + "\n".join(names[:20]) + (f"\n… va yana {len(names) - 20} ta" if len(names) > 20 else "") \
        + f"\n⏰ Muddat: <b>{app.fmt(p['due']) if p['due'] else 'muddatsiz'}</b>\n\n"
    if not grps:
        return text + "Hali guruh yo‘q. Avval «👥 Guruhlar» bo‘limida guruh oching.", ikb([("⬅️ Testlar", "tl")])
    p["gids"] &= {x["id"] for x in grps}
    rows = []
    for x in grps[:80]:
        o = app.db.open_(tests[0]["id"], x["id"]) if len(tests) == 1 else None
        rows.append([(f"{'✅' if x['id'] in p['gids'] else '⬜️'} {x['name']}" + (f" ({status(app, o)})" if o else ""), f"pg:{p['n']}:{x['id']}")])
    n = len(p["gids"])
    return text + "Guruhni belgilang va «Ochish»ni bosing. Shu zahoti o‘quvchilarga xabar boradi.", ikb(
        *rows, [("Belgilarni olish" if n == len(grps) else "Hamma guruhni belgilash", f"pa:{p['n']}")] if len(grps) > 1 else [],
        [(f"🚀 Ochish ({n} ta guruh)", f"po:{p['n']}")] if n else [], [("⬅️ Bekor qilish", back_of(app, tests[0]) if tests else "tl")])


def group_tests(app, gid):
    """Guruhga ustoz ochadigan testlar; dars testlari alohida sahifada."""
    ts = [t for s in "en" for t in section_tests(app, s)][:80]
    rows = [[(f"{'▫️' if not (o := app.db.open_(t['id'], gid)) else '🔒' if o['closed_at'] else '🟢'} {t['title'].removesuffix(' testi')}: {status(app, o)}",
              f"o:{t['id']}:{gid}")] for t in ts]
    return (f"👥 <b>{e(app.db.group(gid)['name'])}</b>\nDars testlari va matnlar doim ochiq. Qolgan testni bosib, muddat qo‘ying: u faqat shu guruhga ochiladi."
            if app.db.tests() else "Hali test yo‘q."), ikb(
        [("📘 Dars testlari natijalari", f"tb:{gid}")] if app.db.lessons() else [],
        [("📖 Matnlar natijalari", f"tm:{gid}")] if app.db.always("m") else [], *rows,
        [("☑️ Bir nechtasini birdan ochish", "mm:n:0")] if len(section_tests(app, "n")) > 1 else [], [("⬅️ Guruh", f"g:{gid}")])


def group_lessons(app, gid):
    st = app.db.students(gid)
    n = lambda t: sum(app.db.applies(t, s) for s in st)  # noqa: E731
    return f"👥 <b>{e(app.db.group(gid)['name'])}</b>, dars testlari\nNecha kishi {g.PASS}% dan o‘tgani ko‘rsatilgan. Darsni bossangiz, ismlari chiqadi.", ikb(
        *[[(f"{g.name(t).replace(' testi', '')}: {app.db.passed_count(t['id'], gid)}/{n(t)}", f"o:{t['id']}:{gid}")] for t in app.db.lessons()[:90]],
        [("⬅️ Orqaga", f"tg:{gid}")])


@r.callback_query(F.data.startswith("tb:"))
async def c_group_lessons(c: CallbackQuery, app: App):
    await show(c, *group_lessons(app, *ints(c)))


@r.callback_query(F.data.startswith("tm:"))
async def c_group_texts(c: CallbackQuery, app: App):
    gid = ints(c)[0]
    rows = [f"{i}. {e(s['name'])}: " + ", ".join(f"{e(w)} {a}/{n}" for w, a, n in app.db.texts(s)) for i, s in enumerate(app.db.students(gid)[:60], 1)]
    await show(c, f"👥 <b>{e(app.db.group(gid)['name'])}</b>, matnlar\nHar o‘quvchi nechta matndan o‘tgani:\n\n" + ("\n".join(rows) or "Guruhda o‘quvchi yo‘q."),
               ikb([("⬅️ Orqaga", f"tg:{gid}")]))


@r.callback_query(F.data.in_({"sn", "sny"}))
async def c_send_all(c: CallbackQuery, app: App):
    """Har o‘quvchiga o‘z navbatidagi testlari; bosilgach, bir marta so‘raladi."""
    n = len(app.reachable())
    if c.data == "sn":
        return await show(c, f"Botga ulangan {n} ta o‘quvchining har biriga hozirgi testlari va yangi tugmalari yuborilsinmi?" if n else "Botga ulangan o‘quvchi yo‘q.",
                          ikb([("Ha, yuborilsin", "sny"), ("Yo‘q", "sec:d")] if n else [("⬅️ Orqaga", "sec:d")]))
    await show(c, *section_view(app, "d"), toast="Yuborilmoqda…")
    app.spawn(app.send_agendas(c.from_user.id))


def is_lesson(app, tid):
    t = app.db.test(tid)
    return bool(t) and bool(g.line(t))


async def always_open(c, app, tid):
    """Eski xabardagi muddat tugmasi dars testida bosildi."""
    await show(c, *test_view(app, tid), toast="Bu test doim ochiq, muddat qo‘yilmaydi.")


def exam_view(app, tid):
    """Milliy sertifikat testi: hamma guruhga birdan ochiladi."""
    t, grps = app.db.test(tid), app.db.groups()
    opens = [(x, app.db.open_(tid, x["id"])) for x in grps]
    live, some = any(o and not o["closed_at"] for _, o in opens), any(o for _, o in opens)
    subs = app.db.one("SELECT COUNT(*) n FROM subs WHERE test_id=?", tid)["n"]
    text = (f"🎓 <b>{e(t['title'])}</b>\nMilliy sertifikat testi: {g.total(t['types'])} savol, {len(t['types'])} javob. Topshirdi: <b>{subs}</b>\n\n"
            + "\n".join(f"• {e(x['name'])}: {status(app, o)}" for x, o in opens)
            + ("\n\nMuddatni bossangiz, test <b>hamma guruhga</b> birdan ochiladi. O‘quvchi bir marta topshiradi. "
               "Test tugagach, Rasch balli va statistika o‘zi keladi." if grps else "\nAvval «Guruhlar» bo‘limida guruh oching."))
    return text, ikb(
        *([[("Bugun 23:59", f"ea:{tid}:0"), ("Ertaga 23:59", f"ea:{tid}:1"), ("Indinga 23:59", f"ea:{tid}:2")],
           [("📅 Boshqa sana", f"ec:{tid}"), ("Muddatsiz ochish", f"ea:{tid}:-1")]] if grps else []),
        [("🔒 Hammasida yakunlash", f"ee:{tid}")] if live else [],
        [("📊 Rasch natijalari", f"er:{tid}")] if subs else [],
        *([[(f"Faqat {x['name']}", f"o:{tid}:{x['id']}")] for x, _ in opens] if len(grps) > 1 else []),
        [("🔑 Kalit", f"k:{tid}"), ("🗑 O‘chirish", f"td:{tid}")], [("👁 Titulni ko‘rish", f"pv:{tid}")], [("⬅️ Testlar", "sec:e")])


@r.callback_query(F.data.startswith("ea:"))
async def c_exam_open(c: CallbackQuery, app: App):
    tid, days = ints(c)
    if app.db.test(tid):
        apply_due(app, [tid], 0, None if days < 0 else app.day_end(days))
    await show(c, *test_view(app, tid), toast="✅ Hamma guruhga ochildi")


@r.callback_query(F.data.startswith("ec:"))
async def c_exam_custom(c: CallbackQuery, state: FSMContext):
    await state.set_state(S.due)
    await state.update_data(tids=ints(c), gid=0)
    await ask_due(c)


@r.callback_query(F.data.startswith("ee:"))
async def c_exam_end(c: CallbackQuery, app: App):
    tid = ints(c)[0]
    if not app.db.test(tid):
        return await c.answer("Test o‘chirilgan.", show_alert=True)
    now = time.time()
    await c.answer("Yakunlanmoqda…")
    app.db.x("UPDATE opens SET due=? WHERE test_id=? AND closed_at IS NULL AND (due IS NULL OR due>?)", now, tid, now)
    await app.finish_exam(tid, [x["id"] for x in app.db.groups()], "yakunlandi")


@r.callback_query(F.data.startswith("er:"))
async def c_exam_report(c: CallbackQuery, app: App):
    t = app.db.test(ints(c)[0])
    if not t:
        return await c.answer("Test o‘chirilgan.", show_alert=True)
    await c.answer("Hisoblanmoqda…")
    if not app.db.fully_closed(t["id"]):
        await c.message.answer("Test hali tugamagan. Bu shu paytgacha topshirganlar bo‘yicha oraliq hisob, ballar keyin o‘zgaradi.")
    await app.send_exam(c.from_user.id, exam.build(app.db, t))


TOPICS = 20         # test sahifasida har daraja uchun ko‘rsatiladigan mavzular


def test_view(app, tid):
    t = app.db.test(tid)
    if not t:
        return "Bu test o‘chirilgan.", ikb([("⬅️ Testlar", "tl")])
    if t["exam"]:
        return exam_view(app, tid)
    n = {k: t["types"].count(k) for k in "46wpm"}
    n["w"] += n["p"] // 2
    n["m"] //= 3
    kinds = [f"{n[k]} ta {lab}" for k, lab in (("4", "A–D"), ("6", "A–F"), ("m", "moslashtirish: 33, 34, 35"), ("w", "yozma")) if n[k]]
    text = f"📝 <b>{e(g.name(t))}</b>\nSavollar: {g.total(t['types'])} ({', '.join(kinds)})\n"
    if t["topics"]:
        rows = [f"• {e(nm)}: {r}" for nm, r in g.ranges(t).items()]
        more = len(rows) - TOPICS       # xabar Telegram chegarasidan oshsa, sahifa va «O‘chirish» ochilmay qoladi
        text += "\n".join(rows[:TOPICS]) + (f"\n… va yana {more} ta mavzu" if more > 0 else "") + "\n"
    else:
        text += "Mavzular kiritilmagan, tahlil savol raqamlari bo‘yicha chiqadi.\n"
    if t["body"]:
        rows = [[(f"📊 {x['name']}: {app.db.passed_count(tid, x['id'])}/{len(app.db.students(x['id']))} o‘tdi", f"o:{tid}:{x['id']}")] for x in app.db.groups()[:80]]
        return f"📖 <b>{e(t['title'])}</b>\n{e(app.db.body(tid)['nom'])}\nSavollar: {g.total(t['types'])}\n\n{ALWAYS_M}", ikb(
            *rows, [("🔑 Kalit", f"k:{tid}"), ("🗑 O‘chirish", f"td:{tid}")], [("👁 Matnni ko‘rish", f"pv:{tid}")], [("⬅️ Orqaga", back_of(app, t))])
    if g.section(t) == "d":
        rows = [[(f"📊 {x['name']}: {app.db.passed_count(tid, x['id'])}/{sum(app.db.applies(t, s) for s in app.db.students(x['id']))} o‘tdi", f"o:{tid}:{x['id']}")] for x in app.db.groups()[:80]]
        return text + "\n" + ALWAYS + (" Natijani ko‘rish uchun guruhni bosing." if rows else ""), ikb(
            *rows, [("🔑 Kalit", f"k:{tid}"), ("🗑 O‘chirish", f"td:{tid}")], [("👁 Titulni ko‘rish", f"pv:{tid}")], [("⬅️ Orqaga", back_of(app, t))])
    opened = [(x, o) for x in app.db.groups() if (o := app.db.open_(tid, x["id"]))]
    text += "\nOchish uchun muddatni tanlang, keyin guruh so‘raladi." + (" Natijani ko‘rish uchun guruhni bosing." if opened else "")
    return text, ikb(*due_rows(f"td1:{tid}", f"tc:{tid}"), *[[(f"📊 {x['name']}: {status(app, o)}", f"o:{tid}:{x['id']}")] for x, o in opened[:60]],
                     [("🔑 Kalit", f"k:{tid}"), ("🗑 O‘chirish", f"td:{tid}")], [("👁 Titulni ko‘rish", f"pv:{tid}")], [("⬅️ Orqaga", back_of(app, t))])


def open_view(app, tid, gid):
    t, grp, o = app.db.test(tid), app.db.group(gid), app.db.open_(tid, gid)
    if not t:
        return test_view(app, tid)
    st = [s for s in app.db.students(gid) if app.db.applies(t, s)]
    none = [s for s in st if app.db.missing(t, s)]
    lock = [s["name"] for s in none if app.db.locked(t, s)]
    miss = [s["name"] for s in none if s["name"] not in lock]
    best = [(s, b) for s in st if (b := app.db.best(t, s["id"]))]
    redo = [(s, b) for s, b in best if b[1] < g.need(t)]
    lesson = bool(g.line(t))
    text = (f"📝 <b>{e(g.name(t))}</b>, {e(grp['name'])}\nHolat: <b>{'doim ochiq' if lesson else status(app, o)}</b>\n"
            f"Topshirdi: {len(st) - len(none)}/{len(st)}" + ("" if t["exam"] else f", {g.need(t)}% dan o‘tdi: {len(best) - len(redo)}"))
    if redo and not t["exam"]:
        text += f"\n\n🔁 {g.need(t)}% dan past:\n" + "\n".join(
            f"• {e(s['name'])}: {b[1]}% ({b[0]['tries']}-urinish)" for s, b in redo[:40])
    if miss and (o or lesson):
        text += ("\n\nNavbati shu testda, hali yubormagan:\n" if lesson else "\n\nYubormaganlar:\n") + "\n".join(f"• {e(n)}" for n in miss[:40])
    if lock:
        text += "\n\n🔒 Navbati kelmaganlar:\n" + "\n".join(f"• {e(n)}" for n in lock[:20])
    p = f"{tid}:{gid}"
    if t["body"]:
        return text, ikb([("⚙️ Matn sahifasi", f"t:{tid}")], [("⬅️ Orqaga", f"tm:{gid}")])
    if lesson:
        return text, ikb([("📊 Hisobot", f"r:{p}"), ("⚙️ Test tafsiloti", f"t:{tid}")], [("⬅️ Orqaga", f"tb:{gid}")])
    live = o and not o["closed_at"]
    return text, ikb(
        [] if live and not o["due"] else [("Muddatsiz ochish", f"d:{p}:-1")],
        [("Bugun 23:59", f"d:{p}:0"), ("Ertaga 23:59", f"d:{p}:1"), ("Indinga 23:59", f"d:{p}:2")],
        [("📅 Boshqa sana", f"dd:{p}")],
        [("🔒 Hozir yakunlash", f"end:{p}")] if live else [],
        [("📊 Hisobot", f"er:{tid}" if t["exam"] else f"r:{p}"), ("↩️ Ochishni bekor qilish", f"un:{p}")] if o else [],
        [("⚙️ Test tafsiloti", f"t:{tid}"), ("⬅️ Orqaga", f"tg:{gid}")])


@r.message(F.text.in_({B_TESTS, OLD_TESTS}))
async def m_tests(m: Message, state: FSMContext, app: App):
    await state.clear()
    t, kb = tests_view(app)
    await m.answer(t, reply_markup=kb)


@r.callback_query(F.data == "tl")
async def c_tests(c: CallbackQuery, app: App):
    await show(c, *tests_view(app))


def parts(c):
    """sec:n | sl:d:1 | mx:d:1:12 → (bo‘lim, sonlar...)"""
    _, sec, *n = c.data.split(":")
    return (sec if sec in SECTIONS else "d", *map(int, n))


@r.callback_query(F.data.startswith("sec:"))
async def c_section(c: CallbackQuery, app: App):
    await show(c, *section_view(app, *parts(c)))


@r.callback_query(F.data.startswith("sl:"))
async def c_list(c: CallbackQuery, app: App):
    sec, level, *page = parts(c)
    await show(c, *list_view(app, sec, level, page=page[0] if page else 0))


@r.callback_query(F.data.startswith(("mm:", "mx:")))
async def c_many(c: CallbackQuery, app: App):
    sec, level, *tid = parts(c)
    if sec != "n":
        return await show(c, *section_view(app, sec))
    k = (c.from_user.id, sec, level)
    old = app.picked.get(k, set()) if tid else set()        # mm: tanlash boshidan boshlanadi
    app.picked[k] = (old ^ set(tid)) & {t["id"] for t in section_tests(app, sec)}
    await show(c, *list_view(app, sec, level, app.picked[k]))


def many_ids(app, uid, sec, level):
    ids = app.picked.get((uid, sec, level)) or ()
    return [t["id"] for t in section_tests(app, sec) if t["id"] in ids and sec == "n"]


@r.callback_query(F.data.startswith("md:"))
async def c_many_due(c: CallbackQuery, app: App):
    sec, level, days = parts(c)
    tids = many_ids(app, c.from_user.id, sec, level)
    if not tids:
        return await show(c, *list_view(app, sec, level, set()), toast="Avval testlarni belgilang")
    await show(c, *start_plan(app, c.from_user.id, tids, None if days < 0 else app.day_end(days)))


@r.callback_query(F.data.startswith("mc:"))
async def c_many_custom(c: CallbackQuery, state: FSMContext, app: App):
    sec, level = parts(c)
    tids = many_ids(app, c.from_user.id, sec, level)
    if not tids:
        return await show(c, *list_view(app, sec, level, set()), toast="Avval testlarni belgilang")
    await state.set_state(S.due)
    await state.update_data(tids=tids, gid=-1)
    await ask_due(c)


@r.callback_query(F.data.startswith("td1:"))
async def c_test_due(c: CallbackQuery, app: App):
    tid, days = ints(c)
    if not app.db.test(tid):
        return await show(c, *test_view(app, tid))
    if is_lesson(app, tid):
        return await always_open(c, app, tid)
    await show(c, *start_plan(app, c.from_user.id, [tid], None if days < 0 else app.day_end(days)))


@r.callback_query(F.data.startswith("tc:"))
async def c_test_custom(c: CallbackQuery, state: FSMContext, app: App):
    if is_lesson(app, ints(c)[0]):
        return await always_open(c, app, ints(c)[0])
    await state.set_state(S.due)
    await state.update_data(tids=ints(c), gid=-1)
    await ask_due(c)


@r.callback_query(F.data.startswith(("pg:", "pa:", "po:")))
async def c_plan(c: CallbackQuery, app: App):
    uid, (n, *gid) = c.from_user.id, ints(c)
    p = app.plan.get(uid)
    if not p or p["n"] != n:        # eski xabardagi tugma boshqa testni ochib yubormasin
        return await show(c, *tests_view(app), toast="Bu tugma eskirgan. Testni qaytadan tanlang.")
    every = {x["id"] for x in app.db.groups()}
    if c.data.startswith("pg:"):
        p["gids"] ^= set(gid) & every
        return await show(c, *plan_view(app, uid))
    if c.data.startswith("pa:"):
        p["gids"] = set() if p["gids"] >= every else set(every)
        return await show(c, *plan_view(app, uid))
    gids, tids = sorted(p["gids"] & every), [i for i in p["tids"] if app.db.test(i)]
    if not gids or not tids:
        return await show(c, *plan_view(app, uid), toast="Avval guruhni belgilang")
    if p["due"] and p["due"] <= time.time():
        return await show(c, *tests_view(app), toast="Bu muddat o‘tib ketdi. Testni qaytadan tanlang.")
    del app.plan[uid]
    for x in gids:
        apply_due(app, tids, x, p["due"])
    names = ", ".join(e(app.db.group(x)["name"]) for x in gids)
    t = app.db.test(tids[0])
    await show(c, f"✅ Ochildi: <b>{e(g.name(t)) if len(tids) == 1 else f'{len(tids)} ta test'}</b>\n👥 {names}\n⏰ "
                  + (f"{app.fmt(p['due'])} gacha" if p["due"] else "muddatsiz"),
               ikb([("⬅️ Testlar", back_of(app, t))]), toast="✅ Ochildi")


@r.callback_query(F.data.startswith("tg:"))
async def c_group_tests(c: CallbackQuery, app: App):
    await show(c, *group_tests(app, *ints(c)))


@r.callback_query(F.data.startswith(("ms:", "x:", "xa:", "xl:", "xd:", "xc:")))
async def c_old_pick(c: CallbackQuery, app: App):
    await show(c, *group_tests(app, ints(c)[0]), toast="Bu tugma eskirgan.")


@r.callback_query(F.data.startswith("un:"))
async def c_cancel(c: CallbackQuery, app: App):
    tid, gid = ints(c)
    if is_lesson(app, tid):
        return await always_open(c, app, tid)
    if app.db.open_(tid, gid):
        app.tell_main(c.from_user.id, f"<b>{e(g.name(app.db.test(tid)))}</b> testini {e(app.db.group(gid)['name'])} guruhidan qaytarib oldi. Javoblar saqlangan.")
    app.db.cancel(tid, gid)
    await show(c, *open_view(app, tid, gid), toast="Test bu guruhdan qaytarib olindi")


@r.callback_query(F.data.startswith("pv:"))
async def c_preview(c: CallbackQuery, app: App):
    await c.answer()
    t = app.db.test(ints(c)[0])
    if t and t["body"] and app.db.body(t["id"]).get("web"):
        return await c.message.answer("Matnni pastdagi 📖 tugmadan oching. Sinov javobi saqlanmaydi.", reply_markup=app.menu(c.from_user.id, t["id"]))
    if t and t["body"]:
        return await matn.show_text(app, c.from_user.id, t, test=True)
    if t:
        await c.message.answer("Titulni pastdagi ✍️ tugmadan oching. Sinov javobi saqlanmaydi.",
                               reply_markup=app.menu(c.from_user.id, ints(c)[0]))


@r.callback_query(F.data.startswith("t:"))
async def c_test(c: CallbackQuery, app: App):
    await show(c, *test_view(app, *ints(c)))


@r.callback_query(F.data.startswith("l:"))
async def c_lesson(c: CallbackQuery, app: App):
    tid, gid = ints(c)
    await show(c, *(open_view(app, tid, gid) if app.db.test(tid) else group_tests(app, gid)))


@r.callback_query(F.data.startswith("o:"))
async def c_open(c: CallbackQuery, app: App):
    await show(c, *open_view(app, *ints(c)))


@r.callback_query(F.data.startswith("d:"))
async def c_due(c: CallbackQuery, app: App):
    tid, gid, days = ints(c)
    if is_lesson(app, tid):
        return await always_open(c, app, tid)
    if app.db.test(tid):
        apply_due(app, [tid], gid, None if days < 0 else app.day_end(days))
    await show(c, *open_view(app, tid, gid), toast="✅ Muddat qo‘yildi" if days >= 0 else "✅ Muddatsiz ochildi")


def apply_due(app, tids, gid, due):
    tids = sorted((t for t in tids if app.db.test(t) and not is_lesson(app, t)), key=lambda t: g.order(app.db.test(t)["title"]))
    for x in [gid] if gid else [x["id"] for x in app.db.groups()]:      # gid=0: hamma guruh
        for tid in tids:
            app.db.set_open(tid, x, due)
        app.spawn(app.announce(tids, x))


@r.callback_query(F.data.startswith("dd:"))
async def c_due_custom(c: CallbackQuery, state: FSMContext, app: App):
    tid, gid = ints(c)
    if is_lesson(app, tid):
        return await always_open(c, app, tid)
    await state.set_state(S.due)
    await state.update_data(tids=[tid], gid=gid)
    await ask_due(c)


async def ask_due(c):
    await c.message.answer("Muddatni yozing, masalan: <code>31.12 23:59</code> yoki <code>31.12</code>")
    await c.answer()


@r.callback_query(F.data.startswith("end:"))
async def c_end(c: CallbackQuery, app: App):
    tid, gid = ints(c)
    o = app.db.open_(tid, gid)
    if not o or o["closed_at"]:
        return await c.answer("Test bu guruhda ochiq emas.", show_alert=True)
    now = time.time()
    if not o["due"] or o["due"] > now:
        app.db.x("UPDATE opens SET due=? WHERE test_id=? AND group_id=?", now, tid, gid)
    await c.answer("Yakunlanmoqda…")
    await app.finish(tid, gid, "yakunlandi")
    t, kb = open_view(app, tid, gid)
    await c.message.answer(t, reply_markup=kb)


@r.callback_query(F.data.startswith("r:"))
async def c_report(c: CallbackQuery, app: App):
    tid, gid = ints(c)
    if not app.db.test(tid):
        return await c.answer("Test o‘chirilgan.", show_alert=True)
    await c.answer("Hisoblanmoqda…")
    await app.send_report(c.from_user.id, tid, gid)


# ---------------- hisobot bo‘limi: guruh statistikasi va ota-onalar uchun alohida varaqalar
def report_view(app, gid=0, days=30):
    grps = app.db.groups()
    if not gid and len(grps) != 1:
        return ("📊 <b>Hisobot</b>\nGuruhni tanlang:" if grps else "Hali guruh yo‘q."), ikb(*[[(x["name"], f"rp:{x['id']}:{days}")] for x in grps[:90]])
    gid = gid or grps[0]["id"]
    st = app.db.students(gid)
    return (f"📊 <b>{e(app.db.group(gid)['name'])}</b>, hisobot\nButun guruh uchun davrni yoki bitta testni tanlang. Ota-onaga yuborish uchun o‘quvchi ismini bosing: "
            "uning varaqasida boshqa o‘quvchilar ko‘rinmaydi." if st else "Bu guruhda hali o‘quvchi yo‘q."), ikb(
        [((f"✅ {nm}" if d == days else nm), f"rp:{gid}:{d}") for d, nm in progress.PERIODS.items()] if st else [],
        [("📈 Guruh statistikasi (siz uchun)", f"rg:{gid}:{days}")] if st else [],
        [("👨‍👩‍👧 Hamma o‘quvchining varaqasi", f"ra:{gid}:{days}")] if st else [],
        [("📝 Bitta test bo‘yicha", f"rt:{gid}")] if st else [],
        *[[(f"👤 {s['name']}", f"ru:{s['id']}")] for s in st[:90]],
        [("⬅️ Guruhlar", "rp:0:30")] if len(grps) > 1 else [])


def student_report_view(app, sid):
    s = app.db.student(sid)
    rows = []
    for t in progress.tests_of(app.db, sid=sid)[-85:]:
        b = app.db.best(t, sid)
        rows.append([(f"📝 {g.name(t).replace(' testi', '')}: " + (f"{b[1]}%" if b else "topshirmagan"), f"ry:{sid}:{t['id']}")])
    return (f"👤 <b>{e(s['name'])}</b>, {e(app.db.group(s['group_id'])['name'])}\nDavrni bosing: shu davrdagi hamma testlari bir varaqada keladi."
            + ("\nYoki bitta testni bosing: faqat o‘sha test tahlili keladi." if rows else "")), ikb(
        [(f"🗓 {nm}", f"rs:{sid}:{d}") for d, nm in progress.PERIODS.items()], *rows, [("⬅️ Orqaga", f"rp:{s['group_id']}:30")])


def test_report_view(app, gid, tid=0):
    """Guruhning bitta test bo‘yicha hisoboti: avval test, keyin guruh yoki o‘quvchi."""
    name, t = e(app.db.group(gid)["name"]), app.db.test(tid) if tid else None
    if not t:
        ts = progress.tests_of(app.db, gid)[-90:]
        return (f"📝 <b>{name}</b>\nQaysi test hisoboti kerak?" if ts else f"<b>{name}</b> guruhiga hali test ochilmagan."), ikb(
            *[[(g.name(x).replace(" testi", ""), f"rt:{gid}:{x['id']}")] for x in ts], [("⬅️ Orqaga", f"rp:{gid}:30")])
    rows = []
    for s in app.db.students(gid)[:90]:
        if app.db.applies(t, s):
            b = app.db.best(t, s["id"])
            rows.append([(f"👤 {s['name']}: " + (f"{b[1]}%" if b else "topshirmagan"), f"ry:{s['id']}:{tid}")])
    return f"📝 <b>{e(g.name(t))}</b>, {name}\nGuruh hisoboti siz uchun. Ota-onaga o‘quvchi ismini bosib, alohida varaqasini yuboring.", ikb(
        [("📈 Guruh hisoboti (siz uchun)", f"er:{tid}" if t["exam"] else f"r:{tid}:{gid}")],
        [("👨‍👩‍👧 Hamma o‘quvchining varaqasi", f"rz:{gid}:{tid}")] if rows else [], *rows, [("⬅️ Testlar", f"rt:{gid}")])


@r.callback_query(F.data.startswith("ru:"))
async def c_report_student(c: CallbackQuery, app: App):
    await show(c, *student_report_view(app, ints(c)[0]))


@r.callback_query(F.data.startswith("rt:"))
async def c_report_test(c: CallbackQuery, app: App):
    await show(c, *test_report_view(app, *ints(c)))


@r.callback_query(F.data.startswith(("ry:", "rz:")))
async def c_report_one(c: CallbackQuery, app: App):
    n, tid = ints(c)
    t = app.db.test(tid)
    if not t:
        return await c.answer("Test o‘chirilgan.", show_alert=True)
    await c.answer("Tayyorlanmoqda…")
    if c.data.startswith("ry:"):
        await app.send_one(c.from_user.id, app.db.student(n), t)
    else:
        app.spawn(app.send_students(c.from_user.id, n, 0, tid))


@r.message(F.text == B_REPORT)
async def m_report(m: Message, state: FSMContext, app: App):
    await state.clear()
    t, kb = report_view(app)
    await m.answer(t, reply_markup=kb)


@r.callback_query(F.data.startswith("rp:"))
async def c_report_view(c: CallbackQuery, app: App):
    await show(c, *report_view(app, *ints(c)))


@r.callback_query(F.data.startswith(("rg:", "ra:", "rs:")))
async def c_report_send(c: CallbackQuery, app: App):
    n, days = ints(c)
    await c.answer("Tayyorlanmoqda…")
    if c.data.startswith("rs:"):
        await app.send_student(c.from_user.id, app.db.student(n), days)
    elif c.data.startswith("rg:"):
        await app.send_group(c.from_user.id, n, days)
    else:
        app.spawn(app.send_students(c.from_user.id, n, days))


# ---------------- kalit
@r.callback_query(F.data.startswith("k:"))
async def c_key(c: CallbackQuery, state: FSMContext, app: App):
    t = app.db.test(ints(c)[0])
    if not t:
        return await c.answer("Test o‘chirilgan.", show_alert=True)
    await state.set_state(S.key)
    await state.update_data(tid=t["id"])
    for part in report.split(f"🔑 <b>{e(g.name(t))}</b>\n" + "\n".join(
            f"{i}. {e(k)}" for i, k in zip(g.labels(t["types"]), t["keys"]))):
        await c.message.answer(part)
    await c.message.answer("Kalitni tuzatish uchun savol raqami va to‘g‘ri javobni yozing, masalan: "
                           + ("<code>7 34 B</code> (7-savol, 34). " if "m" in t["types"] else "<code>12 B</code>. ") +
                           "Yozma javobda bir nechta to‘g‘ri variantni / bilan ajrating.")
    await c.answer()


@r.callback_query(F.data.startswith("td:"))
async def c_del(c: CallbackQuery, app: App):
    tid = ints(c)[0]
    n = app.db.one("SELECT COUNT(*) n FROM subs WHERE test_id=?", tid)["n"]
    await show(c, f"Test va unga yuborilgan {n} ta javob butunlay o‘chiriladi. Davom etamizmi?",
               ikb([("Ha, o‘chirilsin", f"tdd:{tid}"), ("Yo‘q", f"t:{tid}")]))


@r.callback_query(F.data.startswith("tdd:"))
async def c_del_do(c: CallbackQuery, app: App):
    if t := app.db.test(ints(c)[0]):
        app.gone(c.from_user.id, t)
    await show(c, *tests_view(app))
    await c.message.answer("🗑 Test o‘chirildi.", reply_markup=app.menu(c.from_user.id))     # eski titul tugmasi ham ketadi


async def save_test(m: Message, d, app: App):
    try:
        title, types, keys, topics, level = g.parse_test(d)
        if any(t["title"] == title and (t["level"] == level or not level or not t["level"]) for t in app.db.tests()):
            raise ValueError(f"«{title}» shu daraja bilan allaqachon bor. Boshqa nom yoki daraja tanlang")
    except (ValueError, TypeError, AttributeError) as ex:
        await m.answer(f"❌ Test saqlanmadi: {e(str(ex))}.")
        return None
    tid = app.db.add_test(title, types, keys, topics, level, bool(d.get("exam")))
    await m.answer("✅ Test saqlandi." + (" Navbati yetgan o‘quvchilarga hozir ochiladi." if is_lesson(app, tid) and app.reachable() else ""),
                   reply_markup=app.menu(m.from_user.id))
    t, kb = test_view(app, tid)
    await m.answer(t, reply_markup=kb)
    return tid


def tell_new(app, tids):
    tids = [t for t in tids if t and is_lesson(app, t)]
    if tids:
        app.spawn(app.new_lessons(tids))


@r.message(F.document)
async def t_file(m: Message, app: App):
    """Tayyor test fayli (.json): bitta test yoki testlar ro‘yxati."""
    if not (m.document.file_name or "").lower().endswith(".json") or (m.document.file_size or 0) > 5_000_000:
        return await m.answer("Test yaratish uchun tayyor .json faylni yuboring.")
    buf = io.BytesIO()
    await app.bot.download(m.document, buf)
    try:
        items = json.loads(buf.getvalue().decode("utf-8-sig"))
    except ValueError:
        return await m.answer("❌ Fayl o‘qilmadi.")
    await save_items(m, items if isinstance(items, list) else [items], app)


async def save_items(m, items, app):
    texts = [d for d in items if isinstance(d, dict) and d.get("body")]
    if texts:
        await save_texts(m, texts, app)
    tell_new(app, [await save_test(m, d, app) for d in items if d not in texts])


async def save_texts(m, items, app):
    """Matnlar fayli: o‘nlab matn uchun ustozga bitta xabar."""
    old = {t["id"]: t["keys"] for t in app.db.tests() if t["body"]}
    new, upd, bad = matn.load(app, items)
    diff = [e(t["title"]) for t in app.db.tests() if t["id"] in old and t["keys"] != old[t["id"]]] if upd else []
    if diff:
        app.tell_main(m.from_user.id, f"fayl yuklab, {len(diff)} ta matnning javob kalitini o‘zgartirdi: {', '.join(diff[::-1][:30])}{' va boshqalar' if len(diff) > 30 else ''}. Natijalar qayta hisoblandi.")
    out = (["Qo‘shildi: <b>" + str(len(new)) + "</b> ta matn"] if new else []) + ([f"Yangilandi: <b>{upd}</b> ta"] if upd else []) \
        + ([f"❌ Qo‘shilmadi: {len(bad)} ta\n" + "\n".join(f"• {e(x)}" for x in bad[:10])] if bad else [])
    t, kb = texts_view(app)
    await m.answer(("✅ " if new or upd else "") + "\n".join(out) + "\n\n" + t, reply_markup=kb)
    tell_new(app, new)


# ---------------- matnli javoblar
@r.message(S.group, F.text)
async def t_group(m: Message, state: FSMContext, app: App):
    name = " ".join(m.text.split())[:40]
    await state.clear()
    gid = app.db.add_group(name)
    t, kb = group_view(app, gid)
    await m.answer("✅ Guruh ochildi.\n\n" + t, reply_markup=kb)


@r.message(S.roster, F.text)
async def t_roster(m: Message, state: FSMContext, app: App):
    gid = (await state.get_data())["gid"]
    n = add_roster(app, gid, m.text)
    await state.clear()
    t, kb = group_view(app, gid)
    await m.answer(f"✅ {n} ta o‘quvchi qo‘shildi.\n\n" + t, reply_markup=kb)


def add_roster(app, gid, text) -> int:
    """Har qatorda bitta o‘quvchi; ismdan keyin 1 yoki 2 yozilsa, darajasi. Qo‘shilganlar sonini qaytaradi."""
    have = {s["name"].lower() for s in app.db.students(gid)}
    n = 0
    for line in text.splitlines():
        name = " ".join(re.sub(r"^\s*\d+\s*[.)]\s*", "", line).split())[:60]
        name, _, last = name.rpartition(" ") if re.search(r" [12]$", name) else (name, "", "")
        if name and name.lower() not in have:
            app.db.add_student(gid, name, level=int(last or 0))
            have.add(name.lower())
            n += 1
        elif last:      # ro‘yxatda bor o‘quvchining darajasi yangilanadi
            app.set_level(next(s for s in app.db.students(gid) if s["name"].lower() == name.lower()), int(last))
    return n


@r.message(S.due, F.text)
async def t_due(m: Message, state: FSMContext, app: App):
    due = app.parse_due(m.text)
    if not due or due <= time.time():
        return await m.answer("Sana tushunarsiz yoki o‘tib ketgan. Masalan: <code>31.12 23:59</code>")
    d = await state.get_data()
    await state.clear()
    if d["gid"] < 0:        # yangi tartib: muddatdan keyin guruh tanlanadi
        t, kb = start_plan(app, m.from_user.id, d["tids"], due)
        return await m.answer(t, reply_markup=kb)
    apply_due(app, d["tids"], d["gid"], due)
    t, kb = exam_view(app, d["tids"][0]) if not d["gid"] else open_view(app, d["tids"][0], d["gid"]) if len(d["tids"]) == 1 else group_tests(app, d["gid"])
    await m.answer(f"✅ Muddat qo‘yildi: {app.fmt(due)}\n\n{t}", reply_markup=kb)


@r.message(S.key, F.text)
async def t_key(m: Message, state: FSMContext, app: App):
    t = app.db.test((await state.get_data())["tid"])
    lab = g.labels(t["types"]) if t else []
    mt = re.fullmatch(r"\s*(\d+)\s*\(?\s*(3[345])\s*\)?\s*[.:\-]?\s*([A-Fa-f])", m.text.strip())      # 7 (34) B, 7 34 B
    mt = mt and f"{mt[1]} ({mt[2]})" in lab and (f"{mt[1]} ({mt[2]})", mt[3])
    if not mt:
        mt = re.fullmatch(r"\s*(\d+[ab]?)\s*[.):\-]?\s+(\S.*)", m.text.strip())
        mt = mt and mt.groups()
    if not mt or mt[0] not in lab:
        return await m.answer("Masalan: <code>7 34 B</code> (7-savol, 34)" if t and "m" in t["types"] else "Masalan: <code>12 B</code>")
    i = lab.index(mt[0])
    try:
        key = g.clean_key(t["types"][i], mt[1], lab[i])
    except ValueError as ex:
        return await m.answer(f"❌ {e(str(ex))}")
    n = app.rekey(m.from_user.id, t, i, key)
    await m.answer(f"✅ {lab[i]}-savol kaliti: <b>{e(t['keys'][i])}</b>. "
                   + (f"Hamma urinish qayta hisoblandi, {n} ta o‘quvchining natijasi o‘zgardi." if n else "Topshirilgan natijalar o‘zgarmadi."))
