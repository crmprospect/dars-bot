"""Hisobot bo‘limi: o‘quvchining ota-onaga yuboriladigan tahlili va guruh statistikasi (tanlangan davr uchun)."""
import datetime as dt
import html
import io
import time
from dataclasses import dataclass, field

from PIL import Image, ImageDraw

from . import exam as ex
from . import grading as g
from .report import AMBER, BG, GREEN, GREY, INK, LINE, PAD, RED, W, _color, _f, _wrap

DAY = 86400
PERIODS = {7: "7 kun", 30: "30 kun", 0: "Hammasi"}
ROWS = 25           # bitta rasmdagi testlar
TOPICS = 12         # rasmda ko‘rsatiladigan mavzular, eng zaifidan
e = html.escape


@dataclass
class Item:
    title: str
    state: str                      # ok | redo (dars, qayta ishlaydi) | low (muddatli test, 81% ga yetmagan) | missed | locked | exam | wait | matn (bir turdagi matnlar birga)
    pct: int | None = None          # eng yaxshi natija
    history: list = field(default_factory=list)
    late: bool = False
    ball: str = ""                  # sertifikat balli
    n: int = 1                      # nechta test (matnlar turi bitta qator)
    won: int = 0                    # matnlar qatorida: nechtasidan o‘tgan
    total: int = 0                  # matnlar qatorida: foizlar yig‘indisi
    at: float = 0                   # oxirgi urinish vaqti


@dataclass
class Student:
    sid: int
    name: str
    group: str
    period: str
    items: list
    topics: list                    # [(mavzu, foiz)], zaifidan kuchlisiga
    road: list = field(default_factory=list)        # dars testlari: [(daraja, o‘tgani, hammasi)], davrdan qat’i nazar

    texts: list = field(default_factory=list)       # matnlar: [(turi, o‘tgani, hammasi)]

    @property
    def lessons(self):
        return f"{sum(a for _, a, _ in self.road)}/{sum(n for *_, n in self.road)}"

    @property
    def done(self):
        return [i for i in self.items if i.pct is not None]

    @property
    def count(self) -> str:
        """Topshirgani/hammasi; har matn bitta test."""
        n = sum(i.n for i in self.done)
        return f"{n}/{n + len(self.items) - len(self.done)}"

    @property
    def avg(self):
        """Ishlangan testlar o‘rtachasi; matnlar qatorida har matn bitta test bo‘lib sanaladi. Pastga yaxlitlanadi: 80,9% hali 81% emas."""
        return sum(i.total or i.pct * i.n for i in self.done) // sum(i.n for i in self.done) if self.done else None

    @property
    def passed(self):
        return sum(i.won if i.state == "matn" else i.state == "ok" for i in self.items)


def period(days, tz, now=None) -> str:
    end = dt.datetime.fromtimestamp(now or time.time(), tz)
    if not days:
        return f"{end:%d.%m.%Y} gacha, hamma testlar"
    return f"{end - dt.timedelta(days=days - 1):%d.%m.%Y} – {end:%d.%m.%Y}"


def student(db, st, days, tz, exams=None, end=None) -> Student:
    """days=0: hamma testlar; aks holda bugun bilan birga shuncha kun. end: haftalik hisobot vaqti, shundan oldingi rosa days sutka
    (bitta urinish ikki haftaning hisobotiga tushmaydi). exams: hisoblangan sertifikat natijalari (guruh bo‘yicha takror hisoblamaslik uchun)."""
    now, exams = end or time.time(), {} if exams is None else exams
    today = dt.datetime.fromtimestamp(now, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    since = 0 if not days else now - days * DAY if end else (today - dt.timedelta(days=days - 1)).timestamp()
    opens = {o["test_id"]: o for o in db.opens(st["group_id"])}
    subs = {r["test_id"] for r in db.all("SELECT DISTINCT test_id FROM attempts WHERE student_id=? AND at>? AND at<=?", st["id"], since, end or 1e12)}
    items, agg, texts = [], {}, {}
    for t in sorted(filter(None, map(db.test, subs | set(opens))), key=lambda t: (g.section(t), g.order(t["title"]), t["level"])):
        o, name = opens.get(t["id"]), g.name(t).replace(" testi", "")
        due = o and (o["due"] or o["closed_at"])
        if t["id"] not in subs:
            # muddati shu davrda tugagan va topshirilmagan test; ochiq turgani hali kamchilik emas
            if o and due and since < due <= now and due >= st["joined"] and db.missing(t, st):
                items.append(Item(name, "missed"))
            continue
        sub, p = db.best(t, st["id"])
        if t["body"]:       # 50 ta matn 50 qator bo‘lmasin: har turi bitta qatorda
            texts.setdefault(g.word(t["title"]), []).append((p, p >= g.need(t)))
            for n, v in g.by_topic(t, g.marks(t, sub["answers"])):
                agg.setdefault(n, []).append(v)
            continue
        hist = db.history(t["id"], st["id"])
        it = Item(name, _state(t, p), p, hist, bool(due and (sub["first_at"] or 0) > due), at=sub["at"])
        if t["exam"] and db.fully_closed(t["id"]):
            if t["id"] not in exams:
                exams[t["id"]] = ex.build(db, t)
            r = exams[t["id"]].of(st["id"])
            if r and r[1].t is not None:
                it.ball = f"{r[1].ball} ball" + (f", {r[1].grade}" if r[1].grade else "")
        items.append(it)
        for n, v in g.by_topic(t, g.marks(t, sub["answers"])):
            agg.setdefault(n, []).append(v)
    reading = db.texts(st)
    for w, v in ((w, texts[w]) for w, *_ in reading if w in texts):
        items.append(Item(f"{w[0].upper()}{w[1:]}lar", "matn", sum(p for p, _ in v) // len(v), [], ball=f"{len(v)} ta matn ishladi, {sum(ok for _, ok in v)} tasidan o‘tdi", n=len(v),
                          won=sum(ok for _, ok in v), total=sum(p for p, _ in v)))
    topics = sorted(((n, sum(v) // len(v)) for n, v in agg.items()), key=lambda x: x[1])
    return Student(st["id"], st["name"], db.group(st["group_id"])["name"], period(days, tz, now), items, topics, db.progress(st), reading)


def _state(t, p) -> str:
    return "exam" if t["exam"] else "ok" if p >= g.PASS else "redo" if g.section(t) == "d" else "low"


def word(i: Item) -> str:
    """Testning holati ota-ona tushunadigan so‘z bilan."""
    if i.state == "missed":
        return "topshirmagan"
    if i.state == "locked":
        return f"navbati kelmagan: oldingi darsdan {g.PASS}% olishi kerak"
    out = i.ball or {"ok": "o‘zlashtirdi", "redo": "qayta ishlashi kerak", "low": f"{g.PASS}% ga yetmadi", "exam": "topshirdi"}[i.state]
    if len(i.history) > 1:
        out += f", {len(i.history)} urinishda (birinchisi {i.history[0]}%)"
    return out + (", muddatdan keyin" if i.late else "")


def summary(s: Student) -> str:
    out = [f"👤 <b>{e(s.name)}</b>, {e(s.group)}", f"🗓 {s.period}", ""]
    if s.road:
        out.append("📘 Dars testlari: " + ", ".join(f"{f'{lv}-darajada ' if lv else ''}<b>{a}/{n}</b> tasidan o‘tgan" for lv, a, n in s.road))
    if s.texts:
        out.append("📖 Matnlar: " + ", ".join(f"{e(w)} <b>{a}/{n}</b>" for w, a, n in s.texts))
    if not s.items:
        return "\n".join(out + ["Bu davrda test topshirmagan." if s.road else "Bu davrda test bo‘lmagan."])
    out.append(f"Topshirdi: <b>{s.count}</b>" + (f", o‘rtacha natija: <b>{s.avg}%</b>" if s.done else ""))
    weak = [n for n, p in s.topics if p < g.WEAK][:4]
    good = [n for n, p in reversed(s.topics) if p >= g.PASS][:4]
    if weak:
        out.append("🔴 Takrorlashi kerak: " + e(", ".join(weak)))
    if good:
        out.append("🟢 Yaxshi biladi: " + e(", ".join(good)))
    return "\n".join(out)


# ---------------- rasm
def _cells(d, y, cells):
    for i, (lab, val, col) in enumerate(cells):
        w = (W - 2 * PAD) // len(cells)
        x, size = PAD + i * w, 56
        while size > 24 and d.textlength(val, font=_f(size, True)) > w - 24:       # «296/300» qo‘shni songa tegmasin
            size -= 2
        d.text((x, y + (56 - size)), val, font=_f(size, True), fill=col)
        d.text((x, y + 68), lab, font=_f(24), fill=GREY)
    return y + 128


def _head(d, title, sub):
    y = PAD
    for line in _wrap(d, title, _f(44, True), W - 2 * PAD, 2):
        d.text((PAD, y), line, font=_f(44, True), fill=INK)
        y += 56
    d.text((PAD, y), _wrap(d, sub, _f(28), W - 2 * PAD, 1)[0], font=_f(28), fill=GREY)
    return y + 60


def _more(topics, limit) -> str:
    """Mavzular sig‘masa: ko‘rsatilganlarning hammasi zaif bo‘lsagina «eng zaiflari» deyiladi."""
    return "" if len(topics) <= limit else " (eng zaiflari)" if topics[limit - 1][1] < g.PASS else " (zaifidan boshlab)"


def _title(d, y, text, col=INK):
    d.text((PAD, y + 34), text, font=_f(30, True), fill=col)
    return y + 84


def _bars(d, y, title, topics, notes=None):
    """notes: {mavzu: izoh} — mavzu ostidagi kichik yozuv."""
    y = _title(d, y, title)
    for name, p in topics:
        d.text((PAD, y), _wrap(d, name, _f(26), 470, 1)[0], font=_f(26), fill=INK)
        x0, x1 = PAD + 500, W - PAD - 100
        d.rounded_rectangle((x0, y + 6, x1, y + 26), 10, fill=LINE)
        if p:
            d.rounded_rectangle((x0, y + 6, x0 + max(20, (x1 - x0) * p // 100), y + 26), 10, fill=_color(p))
        d.text((W - PAD, y), f"{p}%", font=_f(26, True), fill=_color(p), anchor="ra")
        y += 46
        if notes and notes.get(name):
            d.text((PAD, y - 10), _wrap(d, notes[name], _f(21), 470, 1)[0], font=_f(21), fill=GREY)
            y += 26
    return y


def _png(img, y):
    buf = io.BytesIO()
    img.crop((0, 0, W, y + PAD)).save(buf, "PNG")
    return buf.getvalue()


def image(s: Student) -> bytes:
    """Bitta o‘quvchining varaqasi: boshqalarning ismi va natijasi yo‘q."""
    items = s.items[-ROWS:]
    img = Image.new("RGB", (W, 900 + 90 * len(items) + 46 * TOPICS), BG)
    d = ImageDraw.Draw(img)
    y = _head(d, s.name, f"{s.group}. {s.period}")
    y = _cells(d, y, [("O‘rtacha natija", "–" if s.avg is None else f"{s.avg}%", GREY if s.avg is None else _color(s.avg)),
                      ("Topshirdi", s.count, INK), ("O‘zlashtirdi", str(s.passed), GREEN)] + ([("O‘tgan darslari", s.lessons, INK)] if s.road else []))
    d.line((PAD, y, W - PAD, y), fill=INK, width=3)
    if len(s.items) > len(items):
        y += 12
        d.text((PAD, y), f"Oxirgi {len(items)} ta test ko‘rsatilgan", font=_f(24), fill=GREY)
        y += 34
    for i in items:
        y += 12
        d.text((PAD, y), _wrap(d, i.title, _f(30, True), 780, 1)[0], font=_f(30, True), fill=INK)
        val, col = (f"{i.pct}%", _color(i.pct)) if i.pct is not None else ("–", RED if i.state == "missed" else GREY)
        d.text((W - PAD, y), val, font=_f(32, True), fill=col, anchor="ra")
        y += 40
        d.text((PAD, y), _wrap(d, word(i), _f(24), W - 2 * PAD, 1)[0], font=_f(24),
               fill=RED if i.state == "missed" else AMBER if i.state in ("redo", "low") else GREY)
        y += 36
        d.line((PAD, y, W - PAD, y), fill=LINE, width=2)
    if s.topics:
        y = _bars(d, y, "Mavzular bo‘yicha bilimi" + _more(s.topics, TOPICS), s.topics[:TOPICS])
    return _png(img, y)


# ---------------- o‘quvchining o‘ziga
def todo(db, st, tz) -> list[tuple[str, str, str]]:
    """Ishlanmagan testlar: [(nomi, soni, izoh)]. Foizga qo‘shilmaydi, rasmda qizil bilan alohida turadi."""
    now, lines, out = time.time(), {}, []
    for t in db.always():
        if db.applies(t, st) and not db.before(t, st):
            lines.setdefault(g.line(t), []).append(t)
    for (kind, x), ts in lines.items():
        left = [t for t in ts if not db.best(t, st["id"])]
        if not left:
            continue
        cur = next(t for t in ts if not db.passed(t, st["id"]))
        name = f"{x[0].upper()}{x[1:]}lar" if kind == "m" else "Dars testlari" + (f", {x}-daraja" if x else "")
        out.append((name, f"{len(left)} ta", ("navbatdagisi: " if cur in left else "avval qayta ishlang: ") + cur["title"]))
    for o in sorted(db.opens(st["group_id"]), key=lambda o: g.order(o["title"])):
        t, end = db.test(o["test_id"]), o["due"] or o["closed_at"]
        if not db.missing(t, st) or end and end < st["joined"]:
            continue
        out.append((g.name(t), "1 ta", "muddati tugagan, topshirilmagan" if end and end <= now else
                    f"{dt.datetime.fromtimestamp(end, tz):%d.%m.%Y %H:%M} gacha ochiq" if end else "ochiq"))
    return out


MINE = 20           # o‘quvchining rasmidagi mavzular


def mine(s: Student, left: list) -> bytes:
    """O‘quvchining bilim tahlili: foizlar faqat ishlagan testlaridan, ishlanmaganlari alohida qizil."""
    tests, texts = [i for i in s.done if i.state != "matn"], [i for i in s.done if i.state == "matn"]
    last = {id(i) for i in sorted(tests, key=lambda i: i.at)[-ROWS:]}
    rows = [i for i in tests if id(i) in last] + texts
    img = Image.new("RGB", (W, 1200 + 90 * (len(rows) + len(left)) + 46 * MINE), BG)
    d = ImageDraw.Draw(img)
    y = _head(d, "Bilim tahlilim", f"{s.name}, {s.group}")
    y = _cells(d, y, [("O‘rtacha natija", "–" if s.avg is None else f"{s.avg}%", GREY if s.avg is None else _color(s.avg)),
                      ("Ishlagan testlari", str(sum(i.n for i in s.done)), INK)] + ([("O‘tgan darslari", s.lessons, INK)] if s.road else []))
    d.line((PAD, y, W - PAD, y), fill=INK, width=3)

    def row(name, val, note, col, dim):
        nonlocal y
        y += 12
        d.text((PAD, y), _wrap(d, name, _f(30, True), 780, 1)[0], font=_f(30, True), fill=dim if dim == RED else INK)
        d.text((W - PAD, y), val, font=_f(32, True), fill=col, anchor="ra")
        d.text((PAD, y + 40), _wrap(d, note, _f(24), W - 2 * PAD, 1)[0], font=_f(24), fill=dim)
        y += 76
        d.line((PAD, y, W - PAD, y), fill=LINE, width=2)

    if rows:
        y = _title(d, y, "Ishlangan testlar" + (f" (oxirgi {ROWS} tasi)" if len(tests) > ROWS else ""), GREEN) - 12
        for i in rows:
            row(i.title, f"{i.pct}%", word(i), _color(i.pct), AMBER if i.state in ("redo", "low") else GREY)
    if left:
        y = _title(d, y, "Ishlanmagan testlar", RED) - 12
        for name, n, note in left:
            row(name, n, note, RED, RED)
    if s.topics:
        y = _bars(d, y, "Ishlagan testlardagi mavzular" + _more(s.topics, MINE), s.topics[:MINE])
    return _png(img, y)


def result(name, t, topics, prev, pct, right, history, status, head="Mavzular bo‘yicha bilimingiz") -> bytes:
    """Bitta urinishning natijasi, o‘quvchining o‘ziga; prev — oldingi urinishdagi mavzular foizi."""
    rng, old = g.ranges(t), {n: p for n, p in prev}
    notes = {n: ", ".join([rng.get(n, "")] + [f"oldin {old.get(n)}%"] * (old.get(n, p) != p)) for n, p in topics}
    img = Image.new("RGB", (W, 900 + 72 * len(topics)), BG)
    d = ImageDraw.Draw(img)
    y = _head(d, g.name(t), name)
    y = _cells(d, y, [("Natija", f"{pct}%", _color(pct)), ("To‘g‘ri javob", right, INK), ("Urinish", str(max(1, len(history))), INK)])
    d.line((PAD, y, W - PAD, y), fill=INK, width=3)
    y += 20
    for line, f, col in [(status, _f(30, True), _color(pct))] + ([(g.path(history), _f(26), GREY)] if len(history) > 1 else []):
        d.text((PAD, y), _wrap(d, line, f, W - 2 * PAD, 1)[0], font=f, fill=col)
        y += 46
    return _png(img, _bars(d, y - 20, head, sorted(topics, key=lambda x: x[1]), notes) if topics else y)


# ---------------- bitta test
def tests_of(db, gid=0, sid=0) -> list:
    """Hisoboti bor testlar: guruhga ochilgan yoki o‘quvchi topshirgan; bo‘lim va dars tartibida."""
    if sid:
        st = db.student(sid)
        gid, rows = st["group_id"], db.all("SELECT test_id FROM subs WHERE student_id=?", sid)
    else:
        rows = db.all("SELECT b.test_id FROM subs b JOIN students s ON s.id=b.student_id WHERE s.group_id=? AND s.active=1", gid)
    ids = {r["test_id"] for r in [*rows, *db.opens(gid)]}
    return sorted((t for t in map(db.test, ids) if t and not t["body"]), key=lambda t: (g.section(t), g.order(t["title"]), t["level"]))


@dataclass
class One:
    name: str
    sub: str                        # guruh va test nomi
    item: Item
    right: str = ""                 # 28/30
    lines: list = field(default_factory=list)
    topics: list = field(default_factory=list)
    mean: int | None = None         # guruh o‘rtachasi, ismlarsiz


def one(db, st, t, tz, exams=None) -> One:
    """Bitta o‘quvchining bitta testdagi natijasi."""
    exams = {} if exams is None else exams
    fmt = lambda ts: dt.datetime.fromtimestamp(ts, tz).strftime("%d.%m.%Y %H:%M")  # noqa: E731
    title, o, now = g.name(t).replace(" testi", ""), db.open_(t["id"], st["group_id"]), time.time()
    out = One(st["name"], f"{db.group(st['group_id'])['name']}. {title}", Item(title, "wait"))
    end = o and (o["due"] or o["closed_at"])
    if end:
        out.lines.append(f"Muddat: {fmt(end)}")
    got = [b[1] for s in db.students(st["group_id"]) if (b := db.best(t, s["id"]))]
    if len(got) > 2:                # ikki kishida o‘rtacha boshqa o‘quvchining bahosini oshkor qiladi
        out.mean = sum(got) // len(got)
    best = db.best(t, st["id"])
    if not best:
        if end and end <= now or db.locked(t, st):
            out.item.state = "missed" if end else "locked"
        return out
    sub, p = best
    m = g.marks(t, sub["answers"])
    ball, n = g.tally(t, m)
    it = out.item = Item(title, _state(t, p), p, db.history(t["id"], st["id"]),
                         bool(end and (sub["first_at"] or 0) > end))
    if t["exam"] and db.fully_closed(t["id"]):
        if t["id"] not in exams:
            exams[t["id"]] = ex.build(db, t)
        r = exams[t["id"]].of(st["id"])
        if r and r[1].t is not None:
            it.ball = f"{r[1].ball} ball" + (f", {r[1].grade}" if r[1].grade else "")
    out.right = f"{g.num(ball)}/{n}"
    out.lines.append(f"Topshirdi: {fmt(sub['first_at'] or sub['at'])}" + (", muddatdan keyin" if it.late else ""))
    if len(it.history) > 1:
        out.lines.append(g.path(it.history))
    out.topics = sorted(g.by_topic(t, m), key=lambda x: x[1])
    return out


def state(i: Item) -> str:
    return "hali topshirmagan" if i.state == "wait" else word(Item(i.title, i.state, i.pct, ball=i.ball))


def one_text(s: One) -> str:
    out = [f"👤 <b>{e(s.name)}</b>", f"📝 {e(s.sub)}", ""]
    if s.item.pct is None:
        return "\n".join(out + [state(s.item).capitalize() + "."])
    out.append(f"Natija: <b>{s.item.pct}%</b> ({s.right}), {state(s.item)}")
    weak = [n for n, p in s.topics if p < g.WEAK][:4]
    if weak:
        out.append("🔴 Takrorlashi kerak: " + e(", ".join(weak)))
    return "\n".join(out)


def one_image(s: One) -> bytes:
    img = Image.new("RGB", (W, 1000 + 46 * TOPICS), BG)
    d = ImageDraw.Draw(img)
    y = _head(d, s.name, s.sub)
    i = s.item
    cells = [("Natija", "–" if i.pct is None else f"{i.pct}%", GREY if i.pct is None else _color(i.pct))]
    if i.pct is not None:
        cells += [("To‘g‘ri javob", s.right, INK), ("Urinish", str(max(1, len(i.history))), INK)]
    if s.mean is not None:
        cells.append(("Guruh o‘rtachasi", f"{s.mean}%", INK))
    y = _cells(d, y, cells)
    d.line((PAD, y, W - PAD, y), fill=INK, width=3)
    y += 20
    col = {"ok": GREEN, "redo": AMBER, "low": AMBER, "missed": RED}.get(i.state, INK)
    d.text((PAD, y), _wrap(d, state(i).capitalize(), _f(30, True), W - 2 * PAD, 1)[0], font=_f(30, True), fill=col)
    y += 50
    for line in s.lines:
        d.text((PAD, y), _wrap(d, line, _f(26), W - 2 * PAD, 1)[0], font=_f(26), fill=GREY)
        y += 38
    if s.topics:
        y = _bars(d, y, "Shu testdagi mavzular" + _more(s.topics, TOPICS), s.topics[:TOPICS])
    return _png(img, y)


# ---------------- guruh
@dataclass
class Group:
    name: str
    period: str
    rows: list                      # o‘quvchilar, o‘rtachasi balanddan
    topics: list

    @property
    def road(self):
        return any(s.road for s in self.rows)

    @property
    def avg(self):
        v = [s.avg for s in self.rows if s.avg is not None]
        return sum(v) // len(v) if v else None


def group(db, gid, days, tz) -> Group:
    cache = {}
    rows = [student(db, s, days, tz, cache) for s in db.students(gid)]
    rows.sort(key=lambda s: (-1 if s.avg is None else s.avg, len(s.done)), reverse=True)
    agg = {}
    for s in rows:
        for n, p in s.topics:
            agg.setdefault(n, []).append(p)
    topics = sorted(((n, sum(v) // len(v)) for n, v in agg.items()), key=lambda x: x[1])
    return Group(db.group(gid)["name"], period(days, tz), rows, topics)


def group_text(r: Group) -> str:
    out = [f"📈 <b>{e(r.name)}</b>, umumiy statistika", f"🗓 {r.period}", ""]
    out.append(f"O‘quvchilar: <b>{len(r.rows)}</b>" + (f", o‘rtacha natija: <b>{r.avg}%</b>" if r.avg is not None else ""))
    out += [f"{i}. <b>{e(s.name)}</b>: " + (f"{s.avg}%, topshirdi {s.count}" if s.done else f"topshirmagan (0/{len(s.items)})" if s.items else "topshirmagan" if s.road else "test bo‘lmagan")
            + (f", o‘tgan darslari {s.lessons}" if s.road else "")
            for i, s in enumerate(r.rows, 1)]
    weak = [f"• {e(n)}: {p}%" for n, p in r.topics if p < g.WEAK][:10]
    if weak:
        out += ["", "📌 <b>Guruh takrorlashi kerak:</b>"] + weak
    return "\n".join(out + ["", "Bu ro‘yxat siz uchun: unda hamma o‘quvchining natijasi bor. Ota-onaga o‘quvchining alohida hisobotini yuboring."])


def group_images(r: Group) -> list[bytes]:
    out, pages = [], [r.rows[i:i + 30] for i in range(0, len(r.rows), 30)] or [[]]
    for k, rows in enumerate(pages):
        img = Image.new("RGB", (W, 1100 + 58 * len(rows) + 46 * TOPICS), BG)
        d = ImageDraw.Draw(img)
        y = _head(d, r.name, r.period + (f", {k + 1}/{len(pages)}-sahifa" if len(pages) > 1 else ""))
        if not k:
            y = _cells(d, y, [("O‘rtacha natija", "–" if r.avg is None else f"{r.avg}%", GREY if r.avg is None else _color(r.avg)),
                              ("O‘quvchilar", str(len(r.rows)), INK), ("Umuman topshirmagan", str(sum(bool(s.items or s.road) and not s.done for s in r.rows)), RED)])
        if r.road:
            d.text((W - PAD - 300, y), "Darslar", font=_f(22), fill=GREY, anchor="ra")
        d.text((W - PAD - 150, y), "Topshirdi", font=_f(22), fill=GREY, anchor="ra")
        d.text((W - PAD, y), "O‘rtacha", font=_f(22), fill=GREY, anchor="ra")
        y += 34
        d.line((PAD, y, W - PAD, y), fill=INK, width=3)
        for i, s in enumerate(rows, k * 30 + 1):
            d.text((PAD, y + 12), str(i), font=_f(26), fill=GREY)
            d.text((PAD + 60, y + 12), _wrap(d, s.name, _f(28), 520, 1)[0], font=_f(28), fill=INK)
            if s.road:
                d.text((W - PAD - 300, y + 12), s.lessons, font=_f(26), fill=INK, anchor="ra")
            d.text((W - PAD - 150, y + 12), s.count, font=_f(26), fill=INK, anchor="ra")
            d.text((W - PAD, y + 12), "–" if s.avg is None else f"{s.avg}%", font=_f(28, True), fill=GREY if s.avg is None else _color(s.avg), anchor="ra")
            y += 58
            d.line((PAD, y, W - PAD, y), fill=LINE, width=2)
        if k == len(pages) - 1 and r.topics:
            y = _bars(d, y, "Mavzular bo‘yicha" + _more(r.topics, TOPICS), r.topics[:TOPICS])
        out.append(_png(img, y))
    return out
