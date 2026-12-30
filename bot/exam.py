"""Milliy sertifikat testi natijalari: hamma guruh birga Rasch (JMLE) bilan hisoblanadi."""
import html
import io
from collections import Counter
from dataclasses import dataclass

from PIL import Image, ImageDraw

from . import grading as g
from . import rasch
from .report import GREEN, GREY, INK, LINE, PAD, RED, AMBER, W, _f, _wrap

PER_PAGE = 25
e = html.escape


@dataclass
class Row:
    sid: int
    name: str
    group: str
    right: int
    theta: float
    t: float | None

    @property
    def grade(self):
        return rasch.grade(self.t)

    @property
    def ball(self):
        return "–" if self.t is None else f"{self.t:.1f}".replace(".", ",")


@dataclass
class Exam:
    title: str
    total: int
    labels: list
    rows: list
    missing: list
    res: rasch.Result | None

    def of(self, sid):
        return next(((i, r) for i, r in enumerate(self.rows, 1) if r.sid == sid), None)


def build(db, test) -> Exam:
    people, marks, missing = [], [], []
    opened = {o["group_id"] for o in db.all("SELECT group_id FROM opens WHERE test_id=?", test["id"])}
    for grp in db.groups():
        for s in db.students(grp["id"]):
            sub = db.sub(test["id"], s["id"])
            if sub:
                people.append((s, grp["name"]))
                marks.append(g.marks(test, sub["answers"]))
            elif grp["id"] in opened:
                missing.append(f"{s['name']} ({grp['name']})")
    res = rasch.analyse(marks) if marks else None
    rows = [Row(s["id"], s["name"], gn, sum(m), res.theta[i], res.t[i]) for i, ((s, gn), m) in enumerate(zip(people, marks))]
    rows.sort(key=lambda r: (-r.theta, r.name.lower()))
    return Exam(g.name(test), len(test["types"]), g.labels(test["types"]), rows, missing, res)


def text(x: Exam) -> str:
    n = len(x.rows)
    out = [f"🎓 <b>{e(x.title)}</b>", f"Topshirdi: <b>{n}/{n + len(x.missing)}</b>"]
    if n:
        ts = [r.t for r in x.rows if r.t is not None]
        out.append(f"O‘rtacha to‘g‘ri javob: <b>{g.num(round(sum(r.right for r in x.rows) / n, 1))}/{x.total}</b>")
        if ts:
            cnt = Counter(r.grade or "darajasiz" for r in x.rows)
            out += [f"Eng yuqori ball: <b>{g.num(max(ts))}</b>, eng past: <b>{g.num(min(ts))}</b>", "",
                    "<b>Darajalar</b>"] + [f"• {k}: {cnt[k]} kishi" for k in [q for _, q in rasch.GRADES] + ["darajasiz"] if cnt[k]]
        else:
            out.append("\n⚠️ Sertifikat balli chiqmadi: kamida ikki kishi har xil natija olgan bo‘lishi kerak.")
        gs = {}
        for r in x.rows:
            gs.setdefault(r.group, []).append(r)
        if len(gs) > 1 and ts:
            avg = sorted(((sum(r.t for r in v) / len(v), k, len(v)) for k, v in gs.items()), reverse=True)
            out += ["", "<b>Guruhlar o‘rtacha balli</b>"] + [f"• {e(k)}: {g.num(round(a, 1))} ({m} kishi)" for a, k, m in avg]
        q = sorted(zip(x.res.b, x.labels, x.res.p))
        out += ["", "<b>Eng qiyin savollar:</b> " + ", ".join(f"{i} ({round(p * 100)}%)" for _, i, p in q[:-8:-1]),
                "<b>Eng oson savollar:</b> " + ", ".join(f"{i} ({round(p * 100)}%)" for _, i, p in q[:7])]
        if n >= 20:
            bad = [i for d, i in sorted((d, i) for i, d in zip(x.labels, x.res.disc) if d is not None and d < -0.1)[:5]]
            if bad:
                out.append("🔎 <b>Kalitini tekshirib ko‘ring:</b> " + ", ".join(bad)
                           + ". Bu savollarni kuchli o‘quvchilar kuchsizlardan ko‘proq xato qilgan.")
            if x.res.alpha is not None:
                a = x.res.alpha
                out.append(f"Test ishonchliligi (KR-20): <b>{g.num(round(a, 2))}</b>, " + ("yaxshi" if a >= .8 else "o‘rtacha" if a >= .6 else "past"))
        out += ["", "Ball Rasch modelida (JMLE) hisoblandi: 50 ball — shu testni ishlaganlarning o‘rtachasi. Esse hisobga kirmaydi."]
        if n < rasch.FEW:
            out.append(f"⚠️ Qatnashchi {n} ta, {rasch.FEW} tadan kam. Ballar taxminiy, haqiqiy imtihon ballidan farq qilishi mumkin.")
    if x.missing:
        out += ["", f"❌ <b>Topshirmaganlar ({len(x.missing)}):</b>"] + [f"• {e(m)}" for m in x.missing]
    return "\n".join(out)


def personal(x: Exam, sid) -> str:
    """O‘quvchining o‘z balli; boshqalarning ismi aytilmaydi."""
    pos, r = x.of(sid)
    out = f"To‘g‘ri javoblar: <b>{r.right}/{x.total}</b>\nO‘rningiz: <b>{pos}/{len(x.rows)}</b>"
    if r.t is not None:
        out = f"Sertifikat balli: <b>{r.ball}</b>, " + (f"daraja <b>{r.grade}</b>" if r.grade else "daraja olish uchun 46 ball kerak") + "\n" + out
        if len(x.rows) < rasch.FEW:
            out += "\nQatnashchi kam bo‘lgani uchun ball taxminiy."
    return out


# ---------------- rasm
def _tcolor(t):
    return GREY if t is None else GREEN if t >= 60 else AMBER if t >= 46 else RED


def _cut(d, s, font, width):
    if d.textlength(s, font=font) <= width:
        return s
    while s and d.textlength(s + "…", font=font) > width:
        s = s[:-1]
    return s.rstrip() + "…"


def _sheet(title, sub, cols, rows, colors, height=54):
    """cols: [(nom, x, tekislash)]; rows: matnlar; colors: {ustun: rang} har qatorga."""
    img = Image.new("RGB", (W, 320 + height * len(rows)), "#ffffff")
    d = ImageDraw.Draw(img)
    y = PAD
    for line in _wrap(d, title, _f(40, True), W - 2 * PAD, 2):
        d.text((PAD, y), line, font=_f(40, True), fill=INK)
        y += 52
    d.text((PAD, y), sub, font=_f(26), fill=GREY)
    y += 54
    for name, x, an in cols:
        d.text((x, y), name, font=_f(22), fill=GREY, anchor=an)
    y += 36
    d.line((PAD, y, W - PAD, y), fill=INK, width=3)
    for row, col in zip(rows, colors):
        for j, ((_, x, an), v) in enumerate(zip(cols, row)):
            f = _f(26, col.get(j, GREY) != GREY)
            if an == "la" and j:
                nx, na = cols[j + 1][1:]
                v = _cut(d, v, f, nx - x - (16 if na == "la" else 110))
            d.text((x, y + 12), v, font=f, fill=col.get(j, INK), anchor=an)
        y += height
        d.line((PAD, y, W - PAD, y), fill=LINE, width=2)
    buf = io.BytesIO()
    img.crop((0, 0, W, y + PAD)).save(buf, "PNG")
    return buf.getvalue()


def images(x: Exam) -> list[bytes]:
    if not x.rows:
        return []
    out, k = [], (len(x.rows) - 1) // PER_PAGE + 1
    cols = [("", PAD, "la"), ("O‘quvchi", PAD + 56, "la"), ("Guruh", 560, "la"), ("To‘g‘ri", 830, "ra"), ("Ball", 940, "ra"), ("Daraja", W - PAD, "ra")]
    for p in range(k):
        part = list(enumerate(x.rows, 1))[p * PER_PAGE:(p + 1) * PER_PAGE]
        out.append(_sheet(x.title, "Rasch modeli bo‘yicha natijalar" + (f", {p + 1}/{k}-sahifa" if k > 1 else ""), cols,
                          [(str(i), r.name, r.group, f"{r.right}/{x.total}", r.ball, r.grade or "–") for i, r in part],
                          [{4: _tcolor(r.t), 5: _tcolor(r.t), 0: GREY, 2: GREY} for _, r in part]))
    cols = [("Savol", PAD, "la"), ("To‘g‘ri topganlar", 430, "ra"), ("Qiyinligi (logit)", 700, "ra"), ("Bahosi", W - PAD, "ra")]
    rows, colors = [], []
    for lab, b, p in zip(x.labels, x.res.b, x.res.p):
        word, c = ("juda qiyin", RED) if b > 2 else ("qiyin", RED) if b > .7 else ("o‘rtacha", AMBER) if b > -.7 else ("oson", GREEN) if b > -2 else ("juda oson", GREEN)
        rows.append((lab, f"{round(p * 100)}%", f"{b:+.2f}".replace(".", ",").replace("-", "−"), word))
        colors.append({3: c})
    for i in range(0, len(rows), 50):
        out.append(_sheet(x.title, "Savollar qiyinligi", cols, rows[i:i + 50], colors[i:i + 50], 46))
    return out
