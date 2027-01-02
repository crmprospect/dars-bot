"""Matnli testlar (1-ilmiy matn, 1-badiiy matn, ...): matn va savollar botning o‘zida chiqadi, javob tugmalar bilan belgilanadi.
Dars testlari kabi doim ochiq, har turi o‘z navbatida: keyingi matn oldingisidan yetarli to‘g‘ri javob berilgach chiqadi."""
import hashlib
import hmac
import json
import re
import time

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message

from . import grading as g
from .app import App, e, ikb
from .report import split

r = Router()
r.message.filter(F.chat.type == "private")
LIMIT = 3900


# ---------------- fayldan o‘qish
def parse(d):
    """Fayldagi bitta matnli test: (nom, turlar, kalit, mavzular, matn). Shakli xato bo‘lsa ValueError."""
    title, types, keys, topics, level = g.parse_test(d)
    b = d["body"]
    if level or d.get("exam") or not re.match(r"\d+-\S", title):
        raise ValueError(f"«{title}»: nomi «1-ilmiy matn» kabi raqam bilan boshlansin")
    if set(types) != {"4"}:
        raise ValueError(f"«{title}»: savollar faqat A–D bo‘ladi")
    out = {"nom": str(b.get("nom") or ""), "muallif": str(b.get("muallif") or ""), "matn": [[str(n), str(p)] for n, p in b["matn"]],
           "jadval": b.get("jadval") or None, "lugat": str(b.get("lugat") or ""), "savollar": [[str(q), [str(o) for o in os]] for q, os in b["savollar"]]}
    if len(out["savollar"]) != len(types) or any(len(os) != 4 for _, os in out["savollar"]):
        raise ValueError(f"«{title}»: savollar yoki variantlar soni mos emas")
    if any(len(e(x)) > LIMIT for _, x in out["matn"]) or len(questions({"title": title}, out)) > LIMIT:
        raise ValueError(f"«{title}»: bitta qismi yoki savollari Telegram xabariga sig‘maydi")
    web = str(b.get("web") or "")
    if web and web_key({**out, "web": web}):       # sahifadagi nusxasi shu matnning o‘zi; aks holda matn chatda ochiladi
        out["web"] = web
    return title, types, keys, topics, out


def web_data(b) -> bytes:
    """Sahifaga beriladigan qismi: matn va variantlar, to‘g‘ri javobsiz."""
    return json.dumps({k: b[k] for k in ("nom", "muallif", "matn", "jadval", "lugat", "savollar")}, ensure_ascii=False, sort_keys=True).encode()


def web_name(b, key) -> str:
    return hmac.new(key.encode(), web_data(b), hashlib.sha256).hexdigest()[:20]


def web_key(b):
    """Matnning docs/m/ dagi shifrlangan nusxasini ochadigan kalit; nusxa bo‘lmasa yoki matn o‘zgargan bo‘lsa None."""
    name, _, key = b.get("web", "").partition(".")
    return key if re.fullmatch(r"[\w-]{22}", key) and web_name(b, key) == name else None


def load(app, items) -> tuple[list, int, list]:
    """Matnlarni qo‘shadi, bor bo‘lsa yangilaydi: (qo‘shilgan testlar, yangilanganlari soni, xatolar)."""
    new, upd, bad = [], 0, []
    old = {t["title"]: t for t in app.db.tests()}
    for d in items:
        try:
            title, types, keys, topics, body = parse(d)
            t = old.get(title)
            if t and not t["body"]:
                raise ValueError(f"«{title}» nomli boshqa test bor")
            if t and t["types"] != types and app.db.one("SELECT 1 FROM subs WHERE test_id=?", t["id"]):
                raise ValueError(f"«{title}»: javoblar bor, savollar soni o‘zgarmaydi")
        except (ValueError, TypeError, KeyError, AttributeError) as ex:
            bad.append(str(ex))
            continue
        if t:
            app.db.set_body(t["id"], types, keys, topics, body)
            upd += 1
        else:
            new.append(app.db.add_test(title, types, keys, topics, body=body))
            old[title] = app.db.test(new[-1])
    return new, upd, bad


# ---------------- ko‘rsatish
def rich(s) -> str:
    """**qalin** belgisi; juft bo‘lmasa olib tashlanadi."""
    p = e(s).split("**")
    return "".join(f"<b>{x}</b>" if i % 2 and x else x for i, x in enumerate(p)) if len(p) % 2 else "".join(p)


def reading(t, b) -> list[str]:
    out = [f"📖 <b>{e(t['title'])}</b>", "", f"<b>{e(b['nom'])}</b>"] + ([f"<i>{e(b['muallif'])}</i>"] if b["muallif"] else [])
    for n, p in b["matn"]:
        out += ["", *([f"<b>{e(n)}</b>"] if n else []), *rich(p).split("\n")]
    if b["jadval"]:
        head, *rows = b["jadval"]["qatorlar"]
        out += ["", f"📋 <b>{e(b['jadval']['sarlavha'])}</b>"]
        for name, *cells in rows:
            out.append(f"• <b>{rich(str(name))}</b>: " + "; ".join(
                (f"{rich(str(h))} – " if len(cells) > 1 else "") + rich(str(c)) for h, c in zip(head[1:], cells)))
    if b["lugat"]:
        out += ["", f"<b>Lug‘at:</b> <i>{e(b['lugat'])}</i>"]
    return split("\n".join(out), LIMIT)


def questions(t, b) -> str:
    return f"❓ <b>{e(t['title'])}</b>, savollar\n" + "\n".join(
        f"\n<b>{i}.</b> {rich(q)}\n" + "\n".join(f"{l}) {rich(o)}" for l, o in zip("ABCD", os)) for i, (q, os) in enumerate(b["savollar"], 1))


def grid(app, uid, t, test=False):
    """test: ustoz «👁 Matnni ko‘rish»dan ochgan, natija saqlanmaydi."""
    got, p = draft(app, uid, t, test), ":s" if test else ""
    n = sum(bool(x) for x in got)
    return ikb(*[[(f"✅ {i}{l}" if a == l else f"{i}{l}", f"qa:{t['id']}:{i}:{l}{p}") for l in "ABCD"] for i, a in enumerate(got, 1)],
               [(f"📨 Yuborish ({n}/{len(got)})", f"qs:{t['id']}{p}")])


def key(uid, t, test):
    return f"q:{'s' if test else ''}{uid}:{t['id']}"


def draft(app, uid, t, test=False) -> list[str]:
    a = json.loads(app.db.get(key(uid, t, test)) or "[]")
    return a if len(a) == len(t["types"]) else [""] * len(t["types"])


async def show_text(app, chat_id, t, buttons=True, test=False):
    b = app.db.body(t["id"])
    for p in reading(t, b):
        await app.send(chat_id, p)
    await app.send(chat_id, questions(t, b) + ("\n\nJavobingizni pastdagi tugmalardan belgilang, keyin «📨 Yuborish»ni bosing." if buttons else ""),
                   reply_markup=grid(app, chat_id, t, test) if buttons else None)


def current(app, uid, tid=None, title=None):
    """O‘quvchining hozir ishlaydigan matni: (o‘quvchi, agenda qatori) yoki (o‘quvchi, None)."""
    st = app.db.by_tg(uid)
    return st, next((o for o in app.db.agenda(st, time.time()) if o["body"] and (o["test_id"] == tid or o["title"] == title)), None) if st else None


@r.message(F.text.startswith(("📖 ", "🔁 ")))
async def open_text(m: Message, app: App):
    uid = m.from_user.id
    st, o = current(app, uid, title=m.text[2:].strip())
    if not st:
        return await m.answer("Avval ro‘yxatdan o‘ting: /start ni bosing.")
    if not o:       # eski tugma: shu orada keyingi matnga o‘tgan
        return await m.answer(app.pending_text(st), reply_markup=app.menu(uid))
    if app.db.body(o["test_id"]).get("web"):        # chatdagi eski tugma: yangisi matnni sahifada ochadi
        return await m.answer("Matn endi alohida sahifada ochiladi. Pastdagi 📖 tugmani yana bir marta bosing.", reply_markup=app.menu(uid))
    wait = o["again"] > time.time()
    await show_text(app, uid, app.db.test(o["test_id"]), not wait)
    if wait:
        await m.answer(f"⏳ Natijangiz {o['pct']}%. Matnni yana o‘qib chiqing, javob berish soat {app.hour(o['again'])} dan keyin ochiladi: "
                       "o‘shanda shu tugmani yana bosasiz.", reply_markup=app.menu(uid))


# ---------------- javob
async def markup(c, kb):
    try:
        await c.message.edit_reply_markup(reply_markup=kb)
    except TelegramBadRequest:      # o‘zgarmagan yoki xabar eskirgan
        pass


def allowed(app, uid, tid, test):
    """(test, agenda qatori, rad sababi). Ustoz sinab ko‘rayotganda qator None bo‘ladi, o‘zi o‘quvchi sifatida yozilgan bo‘lsa ham."""
    t = app.db.test(tid)
    if not t or not t["body"]:
        return None, None, "Bu matn o‘chirilgan."
    st, o = current(app, uid, tid)
    if app.is_admin(uid) and (test or not o):
        return t, None, ""
    if o:
        return t, o, ""
    if not st:
        return None, None, "Avval ro‘yxatdan o‘ting: /start ni bosing."
    if app.db.passed(t, st["id"]):
        return None, None, "Siz bu matndan o‘tgansiz. Keyingisini pastdagi 📖 tugmadan oching."
    now = app.db.locked(t, st)
    return None, None, f"Avval «{now['title']}»ni ishlang." if now else "Bu matn sizga ochiq emas."


@r.callback_query(F.data.startswith("qa:"))
async def pick(c: CallbackQuery, app: App):
    _, tid, i, l, *s = c.data.split(":")
    uid = c.from_user.id
    t, o, why = allowed(app, uid, int(tid), bool(s))
    if not t:       # tugmalar joyida qoladi, sababi aytiladi
        return await c.answer(why, show_alert=True)
    test = not o
    a = draft(app, uid, t, test)
    if not 1 <= int(i) <= len(a) or l not in "ABCD":
        return await c.answer()
    same = a[int(i) - 1] == l
    a[int(i) - 1] = l
    app.db.put(key(uid, t, test), json.dumps(a))
    await c.answer(f"{i}-savol: {l}")
    if not same:
        await markup(c, grid(app, uid, t, test))


@r.callback_query(F.data.startswith("qs:"))
async def submit(c: CallbackQuery, app: App):
    uid, now = c.from_user.id, time.time()
    _, tid, *s = c.data.split(":")
    t, o, why = allowed(app, uid, int(tid), bool(s))
    if not t:
        return await c.answer(why, show_alert=True)
    a = draft(app, uid, t, not o)
    if not all(a):
        return await c.answer("Belgilanmagan savol: " + ", ".join(str(i) for i, x in enumerate(a, 1) if not x), show_alert=True)
    if not o:       # ustoz sinovi
        await c.answer()
        app.db.drop(key(uid, t, True))
        await markup(c, grid(app, uid, t, True))
        return await c.message.answer(trial(t, a))
    if now < o["again"]:
        return await c.answer(f"Qayta javob berish soat {app.hour(o['again'])} dan keyin ochiladi.", show_alert=True)
    app.db.drop(key(uid, t, False))
    await c.answer()
    await markup(c, None)
    await c.message.answer(accept(app, app.db.by_tg(uid), t, a, now), reply_markup=app.menu(uid))


def score(t, a) -> tuple[int, str]:
    marks = g.marks(t, a)
    return sum(marks), g.join(i for i, ok in enumerate(marks, 1) if not ok)


def trial(t, a) -> str:
    """Ustoz sinab ko‘rdi: natija saqlanmaydi."""
    n, wrong = score(t, a)
    return f"👁 <b>{e(t['title'])}</b>: sinov, natija saqlanmadi. To‘g‘ri: {n}/{len(a)}" + (f"\nXato savollar: {wrong}" if wrong else "")


def accept(app, st, t, a, at) -> str:
    """Javobni saqlaydi va o‘quvchiga aytiladigan natijani qaytaradi."""
    from . import parents       # admin moduli shu faylga tayanadi: aylanma bog‘lanish bo‘lmasin
    app.db.add_sub(t, st["id"], a, at)
    app.spawn(parents.tell(app, st, t, a))
    n, wrong = score(t, a)
    head = f"<b>{e(t['title'])}</b>: {n}/{len(a)} to‘g‘ri"
    if app.db.passed(t, st["id"]):
        return f"✅ {head}." + (f"\n❌ Xato savollar: {wrong}" if wrong else "") + "\n\n" + app.pending_text(st)
    return (f"⚠️ {head}. Keyingi matn ochilishi uchun kamida {g.enough(t)} ta to‘g‘ri javob kerak.\n❌ Xato savollar: {wrong}\n\n"
            f"Matnni yana bir marta o‘qib chiqing. Soat {app.hour(app.db.retry_at(t['id'], st['id']))} dan keyin pastdagi 🔁 tugma orqali qayta ishlaysiz.")


async def web_submit(m: Message, t, d, app: App):
    """Sahifadan kelgan javob. p: ustoz «👁 Matnni ko‘rish»dan ochgan, natija saqlanmaydi."""
    uid, at = m.from_user.id, m.date.timestamp()
    t, o, why = allowed(app, uid, t["id"], bool(d.get("p")))
    say = lambda x: m.answer(x, reply_markup=app.menu(uid))  # noqa: E731
    if not t:
        return await say(why)
    a = d.get("a")
    if not isinstance(a, list) or len(a) != len(t["types"]) or any(x not in ("A", "B", "C", "D") for x in a):
        return await say("Javoblar o‘qilmadi. Matnni qayta ochib, hamma savolni belgilang.")
    if not o:
        return await say(trial(t, a))
    if at < o["again"]:
        return await say(f"⏳ Qayta javob berish soat {app.hour(o['again'])} dan keyin ochiladi. Bu urinish hisoblanmadi, javoblaringiz sahifada turibdi.")
    await say(accept(app, app.db.by_tg(uid), t, a, at))
