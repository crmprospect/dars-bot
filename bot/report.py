"""Guruh bo‘yicha umumiy o‘zlashtirish: hisoblash, matn va rasm."""
import html
import io
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

from . import grading as g

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf"
PER_PAGE = 20


@dataclass
class Row:
    name: str
    score: float
    pct: int
    weak: list
    wrong: list
    tries: int = 1
    first: int = 0
    late: bool = False


@dataclass
class Report:
    title: str
    group: str
    total: int
    free: bool = False       # darajani o‘quvchilar o‘zi tanlaydi: «5/12» o‘rniga «5 kishi»
    show_missing: bool = True
    rows: list = field(default_factory=list)      # topshirganlar, yuqoridan pastga
    missing: list = field(default_factory=list)
    topics: list = field(default_factory=list)    # guruh bo‘yicha (mavzu, foiz)
    hard: list = field(default_factory=list)      # (savol, to‘g‘ri yechganlar foizi)
    has_topics: bool = False

    @property
    def ok(self):
        return sum(r.pct >= g.PASS for r in self.rows)

    @property
    def avg(self):
        return round(sum(r.pct for r in self.rows) / len(self.rows)) if self.rows else 0


def build(db, tests, gid) -> list[Report]:
    """Darsning har darajasi uchun alohida hisobot, o‘quvchi o‘z darajasida ko‘rinadi."""
    st = db.students(gid)
    out = [_build(db, t, gid, st) for t in tests]
    for t, r in zip(tests, out):
        r.missing = [s["name"] for s in st if s["level"] and db.missing(tests, s) and t in db.mine(tests, s)]
    free = [s["name"] for s in st if not s["level"]]
    if len(tests) == 1:
        out[0].missing = [s["name"] for s in st if db.missing(tests, s)]
    elif free:      # tanlab topshirmaganlar bitta joyda: natijasi bor oxirgi bo‘limda
        last = next((r for r in reversed(out) if r.rows), out[0])
        last.missing = sorted(last.missing + [s["name"] for s in st if not s["level"] and db.missing(tests, s)], key=str.lower)
        for r in out:
            r.free, r.show_missing = True, bool(r.missing)
    return [r for r in out if r.rows or r.missing] or out[:1]


def _build(db, test, gid, students) -> Report:
    types = test["types"]
    n, lab = g.total(types), g.labels(types)
    r = Report(g.name(test), db.group(gid)["name"], n, has_topics=bool(test["topics"]))
    all_marks = []
    o = db.open_(test["id"], gid)
    due = o and (o["due"] or o["closed_at"])
    for s in students:
        sub = db.sub(test["id"], s["id"])
        if not sub:
            continue
        m = g.marks(test, sub["answers"])
        all_marks.append(m)
        r.rows.append(Row(s["name"], g.score(types, m), g.pct(g.score(types, m), n), g.weak(g.by_topic(test, m)),
                          [i for i, ok in zip(lab, m) if not ok], sub["tries"],
                          sub["first_pct"] or 0, bool(due and (sub["first_at"] or 0) > due)))
    r.rows.sort(key=lambda x: (-x.score, x.name.lower()))
    if all_marks:
        cnt = [sum(c) for c in zip(*all_marks)]
        k = len(all_marks)
        agg = {}
        for m in all_marks:
            for t, p in g.by_topic(test, m):
                agg.setdefault(t, []).append(p)
        r.topics = sorted(((t, round(sum(p) / k)) for t, p in agg.items()), key=lambda t: t[1])
        r.hard = sorted(((i, g.pct(c, k)) for i, c in zip(lab, cnt) if g.pct(c, k) < 50),
                        key=lambda t: t[1])[:7]
    return r


def flaw(row: Row, r: Report) -> str:
    """O‘quvchining kamchiligi: zaif mavzular, mavzu kiritilmagan bo‘lsa xato savollar."""
    if not row.wrong:
        return "Xatosiz"
    if r.has_topics:
        return "Kamchiligi: " + ", ".join(f"{n} {p}%" for n, p in row.weak) if row.weak else "Zaif mavzusi yo‘q"
    return "Xato savollar: " + ", ".join(map(str, row.wrong))


def note(row: Row) -> str:
    out = [f"{row.tries}-urinish, birinchisi {row.first}%"] if row.tries > 1 else []
    return "".join(f", {x}" for x in out + ["muddatdan keyin"] * row.late)


def text(r: Report) -> str:
    e = html.escape
    out = [f"📊 <b>{e(r.title)}</b>, {e(r.group)}",
           f"Topshirdi: <b>{len(r.rows)}{' kishi' if r.free else f'/{len(r.rows) + len(r.missing)}'}</b>. O‘rtacha o‘zlashtirish: <b>{r.avg}%</b>",
           f"{g.PASS}% va undan yuqori: <b>{r.ok}</b>. Qayta ishlashi kerak: <b>{len(r.rows) - r.ok}</b>", ""]
    for i, row in enumerate(r.rows, 1):
        out.append(f"{i}. {'✅' if row.pct >= g.PASS else '🔁'} <b>{e(row.name)}</b>: {g.num(row.score)}/{r.total} ({row.pct}%){note(row)}\n    {e(flaw(row, r))}")
    if r.missing:
        out += ["", f"❌ <b>Yubormaganlar ({len(r.missing)}):</b>"] + [f"• {e(n)}" for n in r.missing]
    low = [t for t in r.topics if t[1] < g.WEAK]
    if low:
        out += ["", "📌 <b>Guruh qayta ko‘rishi kerak:</b>"] + [f"• {e(n)}: {p}%" for n, p in low]
    if r.hard:
        out += ["", "🧩 <b>Eng qiyin savollar:</b> " + ", ".join(f"{q} ({p}%)" for q, p in r.hard)]
    return "\n".join(out)


def split(s: str, limit=4000) -> list[str]:
    """Telegram xabari 4096 belgidan oshmasin; qator o‘rtasidan bo‘linmaydi."""
    parts, cur = [], ""
    for line in s.split("\n"):
        if len(cur) + len(line) + 1 > limit:
            parts.append(cur)
            cur = ""
        cur += line + "\n"
    return parts + [cur] if cur.strip() else parts


# ---------------- rasm
INK, GREY, LINE, BG = "#1c2430", "#667080", "#dfe3e8", "#ffffff"
GREEN, AMBER, RED = "#1f8a4c", "#b7791f", "#c0322b"
W, PAD = 1080, 48


def _f(size, bold=False):
    return ImageFont.truetype(FONT % ("-Bold" if bold else ""), size)


def _color(p):
    return GREEN if p >= 80 else AMBER if p >= g.WEAK else RED


def _wrap(d, s, font, width, lines):
    out, cur = [], ""
    for w in s.split():
        t = f"{cur} {w}".strip()
        if cur and d.textlength(t, font=font) > width:
            out.append(cur)
            cur = w
        else:
            cur = t
    out.append(cur)
    cut = len(out) > lines
    out = out[:lines]
    for i, line in enumerate(out):
        dots = cut and i == lines - 1
        while line and d.textlength(line + ("…" if dots else ""), font=font) > width:
            line, dots = line[:-1], True
        out[i] = line + ("…" if dots else "")
    return out


def images(r: Report) -> list[bytes]:
    pages = [r.rows[i:i + PER_PAGE] for i in range(0, len(r.rows), PER_PAGE)] or [[]]
    return [_page(r, rows, i, len(pages)) for i, rows in enumerate(pages)]


def _page(r, rows, idx, count) -> bytes:
    img = Image.new("RGB", (W, 9000), BG)
    d = ImageDraw.Draw(img)
    y = PAD
    for line in _wrap(d, r.title, _f(44, True), W - 2 * PAD, 2):
        d.text((PAD, y), line, font=_f(44, True), fill=INK)
        y += 56
    sub = r.group + (f", {idx + 1}/{count}-sahifa" if count > 1 else "")
    d.text((PAD, y), _wrap(d, sub, _f(28), W - 2 * PAD, 1)[0], font=_f(28), fill=GREY)
    y += 60
    if idx == 0:
        cells = [("O‘rtacha", f"{r.avg}%", _color(r.avg)), ("Topshirdi", str(len(r.rows)), INK), (f"{g.PASS}% dan o‘tdi", str(r.ok), GREEN),
                 ("Yubormadi", str(len(r.missing)), RED if r.missing else INK)][:4 if r.show_missing else 3]
        for i, (lab, val, col) in enumerate(cells):
            x = PAD + i * (W - 2 * PAD) // 4
            d.text((x, y), val, font=_f(56, True), fill=col)
            d.text((x, y + 68), lab, font=_f(24), fill=GREY)
        y += 128
    d.line((PAD, y, W - PAD, y), fill=INK, width=3)
    for i, row in enumerate(rows, idx * PER_PAGE + 1):
        y += 16
        d.text((PAD, y), str(i), font=_f(28), fill=GREY)
        d.text((PAD + 64, y), _wrap(d, row.name, _f(30, True), 640, 1)[0], font=_f(30, True), fill=INK)
        d.text((W - PAD - 130, y), f"{g.num(row.score)}/{r.total}", font=_f(28), fill=INK, anchor="ra")
        d.text((W - PAD, y), f"{row.pct}%", font=_f(30, True), fill=_color(row.pct), anchor="ra")
        y += 42
        for line in _wrap(d, flaw(row, r) + note(row), _f(24), W - 2 * PAD - 64, 3):
            d.text((PAD + 64, y), line, font=_f(24), fill=GREY)
            y += 32
        y += 14
        d.line((PAD, y, W - PAD, y), fill=LINE, width=2)
    if idx == count - 1:
        if r.missing:
            y += 34
            d.text((PAD, y), f"Yubormaganlar ({len(r.missing)})", font=_f(30, True), fill=RED)
            y += 46
            for line in _wrap(d, ", ".join(r.missing), _f(27), W - 2 * PAD, 40):
                d.text((PAD, y), line, font=_f(27), fill=INK)
                y += 38
        if r.topics:
            y += 34
            d.text((PAD, y), "Mavzular bo‘yicha o‘zlashtirish", font=_f(30, True), fill=INK)
            y += 50
            for name, p in r.topics:
                d.text((PAD, y), _wrap(d, name, _f(26), 470, 1)[0], font=_f(26), fill=INK)
                x0, x1 = PAD + 500, W - PAD - 100
                d.rounded_rectangle((x0, y + 6, x1, y + 26), 10, fill=LINE)
                if p:
                    d.rounded_rectangle((x0, y + 6, x0 + max(20, (x1 - x0) * p // 100), y + 26), 10, fill=_color(p))
                d.text((W - PAD, y), f"{p}%", font=_f(26, True), fill=_color(p), anchor="ra")
                y += 46
        if r.hard:
            y += 30
            d.text((PAD, y), "Eng qiyin savollar", font=_f(30, True), fill=INK)
            y += 44
            s = ", ".join(f"{q}-savol {p}%" for q, p in r.hard)
            for line in _wrap(d, s, _f(26), W - 2 * PAD, 3):
                d.text((PAD, y), line, font=_f(26), fill=INK)
                y += 36
    buf = io.BytesIO()
    img.crop((0, 0, W, y + PAD)).save(buf, "PNG")
    return buf.getvalue()
