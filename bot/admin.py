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
from . import report
from .app import B_GROUPS, B_TESTS, App, e, ikb


class IsAdmin(BaseFilter):
    async def __call__(self, ev, app: App):
        return ev.from_user.id in app.cfg.admins


r = Router()
r.message.filter(F.chat.type == "private", IsAdmin())
r.callback_query.filter(IsAdmin())


class S(StatesGroup):
    group = State()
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
    return ("Guruhni tanlang:" if rows else "Hali guruh yo‘q."), ikb(*rows, [("➕ Yangi guruh", "gnew")])


def group_view(app, gid):
    grp, st = app.db.group(gid), app.db.students(gid)
    on = sum(bool(s["tg_id"]) for s in st)
    text = (f"👥 <b>{e(grp['name'])}</b>\nO‘quvchilar: {len(st)}, botga ulangan: {on}\n"
            f"Darajani o‘zi tanlaydi: {sum(not s['level'] for s in st)}, 1-daraja: {sum(s['level'] == 1 for s in st)}, "
            f"2-daraja: {sum(s['level'] == 2 for s in st)}\n\n"
            f"O‘quvchilar uchun havola:\n{app.link(grp)}")
    return text, ikb([("👤 O‘quvchilar", f"gs:{gid}"), ("➕ Ro‘yxat kiritish", f"ga:{gid}")],
                     [("🎚 Darajalar", f"lv:{gid}")], [("⬅️ Guruhlar", "gl")])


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


@r.callback_query(F.data.startswith("g:"))
async def c_group(c: CallbackQuery, app: App):
    await show(c, *group_view(app, *ints(c)))


@r.callback_query(F.data.startswith("ga:"))
async def c_roster(c: CallbackQuery, state: FSMContext):
    await state.set_state(S.roster)
    await state.update_data(gid=ints(c)[0])
    await c.message.answer("O‘quvchilar ro‘yxatini yuboring, har qatorda bitta familiya va ism. "
                           "2-darajadagi o‘quvchi ismidan keyin 2 yozing (masalan: Karimova Malika 2), 1-darajaga 1. Raqamsizlar o‘zi tanlaydi. "
                           "Shunda botga umuman kirmaganlar ham «yubormagan»lar ro‘yxatida ko‘rinadi.")
    await c.answer()


@r.callback_query(F.data.startswith("gs:"))
async def c_students(c: CallbackQuery, app: App):
    gid = ints(c)[0]
    rows = [[(("✅ " if s["tg_id"] else "▫️ ") + s["name"], f"s:{s['id']}")] for s in app.db.students(gid)[:95]]
    await show(c, "✅ botga ulangan, ▫️ hali ulanmagan.\nO‘zgartirish uchun ismni bosing.",
               ikb(*rows, [("⬅️ Guruh", f"g:{gid}")]))


def levels_view(app, gid):
    rows = [[((f"{s['level']}-daraja" if s["level"] else "o‘zi tanlaydi") + f": {s['name']}", f"lvs:{s['id']}")] for s in app.db.students(gid)[:95]]
    return ("Ismni bossangiz, almashadi: o‘zi tanlaydi → 1-daraja → 2-daraja. Daraja belgilansa, faqat o‘sha titul ochiladi.",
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
    s = app.db.student(ints(c)[0])
    await show(c, f"👤 <b>{e(s['name'])}</b>\nTelefon: {e(s['phone'] or 'hali yubormagan')}", ikb(
        [("Telegramdan uzish", f"su:{s['id']}")] if s["tg_id"] else [],
        [("Guruhdan chiqarish", f"sd:{s['id']}")], [("⬅️ O‘quvchilar", f"gs:{s['group_id']}")]))


@r.callback_query(F.data.startswith(("su:", "sd:")))
async def c_student_do(c: CallbackQuery, app: App):
    s = app.db.student(ints(c)[0])
    app.db.x("UPDATE students SET tg_id=NULL, active=? WHERE id=?", int(c.data.startswith("su:")), s["id"])
    await show(c, *group_view(app, s["group_id"]))


# ---------------- testlar
def status(app, o):
    if not o:
        return "ochilmagan"
    if o["closed_at"]:
        return "yakunlangan"
    return f"{app.fmt(o['due'])} gacha" if o["due"] else "ochiq, muddatsiz"


def tests_view(app):
    grps = app.db.groups()
    if len(grps) == 1:
        return group_tests(app, grps[0]["id"])
    if grps:
        return "Qaysi guruh uchun?", ikb(*[[(x["name"], f"tg:{x['id']}")] for x in grps])
    rows = [[(x[0]["title"], f"t:{x[0]['id']}")] for x in reversed(app.lessons()[:80])]
    return ("Darsni tanlang:" if rows else "Hali test yo‘q."), ikb(*rows)


def group_tests(app, gid):
    grp, rows = app.db.group(gid), []
    for x in reversed(app.lessons()[:80]):
        o = app.db.open_(x[0]["id"], gid)
        mark = "▫️" if not o else "🔒" if o["closed_at"] else "🟢"
        rows.append([(f"{mark} {x[0]['title'].removesuffix(' testi')}: {status(app, o)}", f"o:{x[0]['id']}:{gid}")])
    many = [("☑️ Bir nechtasini tanlash", f"ms:{gid}")] if len(rows) > 1 else []
    return (f"👥 <b>{e(grp['name'])}</b>\nDarsni bosib, muddat qo‘ying. Ochmaguningizcha test o‘quvchilarga ko‘rinmaydi."
            if rows else "Hali test yo‘q."), ikb(many, *rows, [("⬅️ Guruhlar", "tl")] if len(app.db.groups()) > 1 else [])


def pick_view(app, uid, gid):
    sel, ids, rows = app.picked.setdefault((uid, gid), set()), [], []
    for x in reversed(app.lessons()[:80]):
        tid = x[0]["id"]
        ids.append(tid)
        rows.append((f"{'✅' if tid in sel else '⬜️'} {x[0]['title'].removesuffix(' testi')}", f"x:{gid}:{tid}"))
    sel &= set(ids)
    due = [[("Bugun 23:59", f"xd:{gid}:0"), ("Ertaga 23:59", f"xd:{gid}:1"), ("Indinga 23:59", f"xd:{gid}:2")],
           [("📅 Boshqa sana", f"xc:{gid}"), ("Muddatsiz ochish", f"xd:{gid}:-1")]] if sel else []
    return (f"👥 <b>{e(app.db.group(gid)['name'])}</b>\nKerakli darslarni belgilang, keyin muddatni bosing. Belgilandi: {len(sel)}",
            ikb(*[rows[i:i + 2] for i in range(0, len(rows), 2)],
                [("Hammasini belgilash" if len(sel) < len(ids) else "Belgilarni olish", f"xa:{gid}")], *due, [("⬅️ Orqaga", f"tg:{gid}")]))


def test_view(app, tid):
    t = app.db.test(tid)
    if not t:
        return "Bu test o‘chirilgan.", ikb([("⬅️ Testlar", "tl")])
    tests = app.db.levels(tid)
    text = f"📝 <b>{e(t['title'])}</b>\n"
    for x in tests:
        n = {k: x["types"].count(k) for k in "46wp"}
        n["w"] += n["p"] // 2
        kinds = [f"{n[k]} ta {lab}" for k, lab in (("4", "A–D"), ("6", "A–F"), ("w", "yozma")) if n[k]]
        text += (f"\n<b>{x['level']}-daraja</b>\n" if x["level"] else "") + f"Savollar: {g.total(x['types'])} ({', '.join(kinds)})\n"
        if x["topics"]:
            text += "\n".join(f"• {a}–{b}: {e(nm)}" for a, b, nm in x["topics"]) + "\n"
        else:
            text += "Mavzular kiritilmagan, tahlil savol raqamlari bo‘yicha chiqadi.\n"
    rows = []
    for x in app.db.groups():
        st = app.db.students(x["id"])
        need = sum(bool(app.db.mine(tests, s)) for s in st)
        done = need - sum(app.db.missing(tests, s) for s in st)
        rows.append([(f"{x['name']}: {status(app, app.db.open_(tid, x['id']))} ({done}/{need})", f"o:{tid}:{x['id']}")])
    text += "\nGuruhni tanlab, testni oching yoki muddat qo‘ying." if rows else "\nAvval «Guruhlar» bo‘limida guruh oching."
    return text, ikb(*rows, *[[("🔑 Kalit" + lab, f"k:{x['id']}"), ("🗑 O‘chirish" + lab, f"td:{x['id']}")]
                              for x in tests for lab in [f" ({x['level']}-daraja)" if x["level"] else ""]], [("👁 Titulni ko‘rish", f"pv:{tid}")], [("⬅️ Testlar", "tl")])


def open_view(app, tid, gid):
    t, grp, o = app.db.test(tid), app.db.group(gid), app.db.open_(tid, gid)
    if not t:
        return test_view(app, tid)
    tests = app.db.levels(tid)
    st = [s for s in app.db.students(gid) if app.db.mine(tests, s)]
    miss = [s["name"] for s in st if app.db.missing(tests, s)]
    best = [(s["name"], b) for s in st if (b := app.db.best(tests, s["id"]))]
    redo = [(n, b) for n, b in best if b[2] < g.PASS]
    text = (f"📝 <b>{e(t['title'])}</b>, {e(grp['name'])}\nHolat: <b>{status(app, o)}</b>\n"
            f"Topshirdi: {len(st) - len(miss)}/{len(st)}, {g.PASS}% dan o‘tdi: {len(best) - len(redo)}")
    if redo:
        text += "\n\n🔁 Qayta ishlashi kerak:\n" + "\n".join(
            f"• {e(n)}: {b[2]}% ({b[1]['tries']}-urinish)" for n, b in redo[:40])
    if miss and o:
        text += "\n\nYubormaganlar:\n" + "\n".join(f"• {e(n)}" for n in miss[:40])
    p = f"{tid}:{gid}"
    live = o and not o["closed_at"]
    return text, ikb(
        [] if live and not o["due"] else [("Muddatsiz ochish", f"d:{p}:-1")],
        [("Bugun 23:59", f"d:{p}:0"), ("Ertaga 23:59", f"d:{p}:1"), ("Indinga 23:59", f"d:{p}:2")],
        [("📅 Boshqa sana", f"dd:{p}")],
        [("🔒 Hozir yakunlash", f"end:{p}")] if live else [],
        [("📊 Hisobot", f"r:{p}"), ("↩️ Ochishni bekor qilish", f"un:{p}")] if o else [],
        [("⚙️ Test tafsiloti", f"t:{tid}"), ("⬅️ Darslar", f"tg:{gid}")])


@r.message(F.text.in_({B_TESTS, "📝 Testlar"}))
async def m_tests(m: Message, state: FSMContext, app: App):
    await state.clear()
    ls, grps = app.lessons(), app.db.groups()
    # dars ham, guruh ham bitta bo‘lsa, ortiqcha bosqichsiz
    t, kb = open_view(app, ls[0][0]["id"], grps[0]["id"]) if len(ls) == len(grps) == 1 else tests_view(app)
    await m.answer(t, reply_markup=kb)


@r.callback_query(F.data == "tl")
async def c_tests(c: CallbackQuery, app: App):
    await show(c, *tests_view(app))


@r.callback_query(F.data.startswith("tg:"))
async def c_group_tests(c: CallbackQuery, app: App):
    app.picked.pop((c.from_user.id, ints(c)[0]), None)
    await show(c, *group_tests(app, *ints(c)))


@r.callback_query(F.data.startswith(("ms:", "x:", "xa:")))
async def c_pick(c: CallbackQuery, app: App):
    gid, *tid = ints(c)
    sel = app.picked.setdefault((c.from_user.id, gid), set())
    if tid:
        sel ^= {tid[0]}
    elif c.data.startswith("xa:"):
        ids = {x[0]["id"] for x in app.lessons()[:80]}
        app.picked[c.from_user.id, gid] = set() if sel >= ids else ids
    await show(c, *pick_view(app, c.from_user.id, gid))


@r.callback_query(F.data.startswith("xd:"))
async def c_pick_due(c: CallbackQuery, app: App):
    gid, days = ints(c)
    tids = app.picked.pop((c.from_user.id, gid), None)
    if not tids:
        return await show(c, *pick_view(app, c.from_user.id, gid), toast="Avval darslarni belgilang")
    apply_due(app, tids, gid, None if days < 0 else app.day_end(days))
    await show(c, *group_tests(app, gid), toast=f"✅ {len(tids)} ta test ochildi")


@r.callback_query(F.data.startswith("un:"))
async def c_cancel(c: CallbackQuery, app: App):
    tid, gid = ints(c)
    app.db.cancel(tid, gid)
    await show(c, *open_view(app, tid, gid), toast="Test bu guruhdan qaytarib olindi")


@r.callback_query(F.data.startswith("pv:"))
async def c_preview(c: CallbackQuery, app: App):
    await c.answer()
    if app.db.test(ints(c)[0]):
        await c.message.answer("Titulni pastdagi ✍️ tugmadan oching. Sinov javobi saqlanmaydi.",
                               reply_markup=app.menu(c.from_user.id, ints(c)[0]))


@r.callback_query(F.data.startswith("t:"))
async def c_test(c: CallbackQuery, app: App):
    await show(c, *test_view(app, *ints(c)))


@r.callback_query(F.data.startswith("o:"))
async def c_open(c: CallbackQuery, app: App):
    await show(c, *open_view(app, *ints(c)))


@r.callback_query(F.data.startswith("d:"))
async def c_due(c: CallbackQuery, app: App):
    tid, gid, days = ints(c)
    if app.db.test(tid):
        apply_due(app, [tid], gid, None if days < 0 else app.day_end(days))
    await show(c, *open_view(app, tid, gid), toast="✅ Muddat qo‘yildi" if days >= 0 else "✅ Muddatsiz ochildi")


def apply_due(app, tids, gid, due):
    tids = sorted((t for t in tids if app.db.test(t)), key=lambda t: g.order(app.db.test(t)["title"]))
    for tid in tids:
        app.db.set_open(tid, gid, due)
    app.spawn(app.announce(tids, gid))


@r.callback_query(F.data.startswith("dd:"))
async def c_due_custom(c: CallbackQuery, state: FSMContext):
    tid, gid = ints(c)
    await state.set_state(S.due)
    await state.update_data(tids=[tid], gid=gid)
    await ask_due(c)


@r.callback_query(F.data.startswith("xc:"))
async def c_pick_custom(c: CallbackQuery, state: FSMContext, app: App):
    gid = ints(c)[0]
    tids = app.picked.get((c.from_user.id, gid))
    if not tids:
        return await show(c, *pick_view(app, c.from_user.id, gid), toast="Avval darslarni belgilang")
    await state.set_state(S.due)
    await state.update_data(tids=sorted(tids), gid=gid)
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
        for t in app.db.levels(tid):
            app.db.x("UPDATE opens SET due=? WHERE test_id=? AND group_id=?", now, t["id"], gid)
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
    await c.message.answer("Kalitni tuzatish uchun savol raqami va to‘g‘ri javobni yozing, masalan: <code>12 B</code>. "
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
    app.db.x("DELETE FROM tests WHERE id=?", ints(c)[0])
    await show(c, *tests_view(app))


async def save_test(m: Message, d, app: App):
    try:
        title, types, keys, topics, level = g.parse_test(d)
        if any(t["title"] == title and (t["level"] == level or not level or not t["level"]) for t in app.db.tests()):
            raise ValueError(f"«{title}» shu daraja bilan allaqachon bor. Boshqa nom yoki daraja tanlang")
    except (ValueError, TypeError, AttributeError) as ex:
        return await m.answer(f"❌ Test saqlanmadi: {e(str(ex))}.")
    tid = app.db.add_test(title, types, keys, topics, level)
    # darsning boshqa darajasi ochiq bo‘lsa, yangisi ham o‘sha muddat bilan ochiladi
    for t in app.db.levels(tid):
        for o in app.db.all("SELECT * FROM opens WHERE test_id=? AND closed_at IS NULL", t["id"]):
            app.db.x("INSERT OR IGNORE INTO opens(test_id,group_id,due) VALUES(?,?,?)", tid, o["group_id"], o["due"])
    await m.answer("✅ Test saqlandi.", reply_markup=app.menu(m.from_user.id))
    t, kb = test_view(app, tid)
    await m.answer(t, reply_markup=kb)


@r.message(F.document)
async def t_file(m: Message, app: App):
    """Tayyor test fayli (.json): bitta test yoki testlar ro‘yxati."""
    if not (m.document.file_name or "").lower().endswith(".json") or (m.document.file_size or 0) > 500_000:
        return await m.answer("Test yaratish uchun tayyor .json faylni yuboring.")
    buf = io.BytesIO()
    await app.bot.download(m.document, buf)
    try:
        items = json.loads(buf.getvalue().decode("utf-8-sig"))
    except ValueError:
        return await m.answer("❌ Fayl o‘qilmadi.")
    for d in items if isinstance(items, list) else [items]:
        await save_test(m, d, app)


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
    have = {s["name"].lower() for s in app.db.students(gid)}
    n = 0
    for line in m.text.splitlines():
        name = " ".join(re.sub(r"^\s*\d+\s*[.)]\s*", "", line).split())[:60]
        name, _, last = name.rpartition(" ") if re.search(r" [12]$", name) else (name, "", "")
        if name and name.lower() not in have:
            app.db.add_student(gid, name, level=int(last or 0))
            have.add(name.lower())
            n += 1
        elif last:      # ro‘yxatda bor o‘quvchining darajasi yangilanadi
            app.set_level(next(s for s in app.db.students(gid) if s["name"].lower() == name.lower()), int(last))
    await state.clear()
    t, kb = group_view(app, gid)
    await m.answer(f"✅ {n} ta o‘quvchi qo‘shildi.\n\n" + t, reply_markup=kb)


@r.message(S.due, F.text)
async def t_due(m: Message, state: FSMContext, app: App):
    due = app.parse_due(m.text)
    if not due or due <= time.time():
        return await m.answer("Sana tushunarsiz yoki o‘tib ketgan. Masalan: <code>31.12 23:59</code>")
    d = await state.get_data()
    await state.clear()
    app.picked.pop((m.from_user.id, d["gid"]), None)
    apply_due(app, d["tids"], d["gid"], due)
    t, kb = open_view(app, d["tids"][0], d["gid"]) if len(d["tids"]) == 1 else group_tests(app, d["gid"])
    await m.answer(f"✅ Muddat qo‘yildi: {app.fmt(due)}\n\n{t}", reply_markup=kb)


@r.message(S.key, F.text)
async def t_key(m: Message, state: FSMContext, app: App):
    t = app.db.test((await state.get_data())["tid"])
    mt = re.fullmatch(r"\s*(\d+[ab]?)\s*[.):\-]?\s+(\S.*)", m.text.strip())
    lab = g.labels(t["types"]) if t else []
    if not mt or mt[1] not in lab:
        return await m.answer("Masalan: <code>12 B</code>")
    i = lab.index(mt[1])
    try:
        t["keys"][i] = g.clean_key(t["types"][i], mt[2], lab[i])
    except ValueError as ex:
        return await m.answer(f"❌ {e(str(ex))}")
    app.db.set_keys(t["id"], t["keys"])
    await m.answer(f"✅ {lab[i]}-savol kaliti: <b>{e(t['keys'][i])}</b>. Natijalar yangi kalit bilan hisoblanadi.")
