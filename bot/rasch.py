"""Milliy sertifikat testi: Rasch modeli, JMLE usuli.

P(to‘g‘ri) = 1 / (1 + exp(-(θ - b))): θ — o‘quvchining bilim darajasi, b — savolning qiyinligi (logit).
JMLE: θ va b navbat bilan, kutilgan ball haqiqiy ballga tenglashguncha yangilanadi (Nyuton usuli).
Hammasi topgan yoki hech kim topmagan savol, 0 yoki to‘liq ball olgan o‘quvchi baholashga kirmaydi
(ularda yechim cheksiz); ularga keyin 0,3 ballik tuzatish bilan baho beriladi.
Ball: T = 50 + 10·(θ - o‘rtacha) / standart og‘ish, 0–75 oralig‘ida."""
from dataclasses import dataclass, field
from math import exp, sqrt

GRADES = ((70, "A+"), (65, "A"), (60, "B+"), (55, "B"), (50, "C+"), (46, "C"))
MAX_T = 75
EXTREME = 0.3
LIMIT = 6.0         # juda kichik guruhda baho cheksizga ketmasin
FEW = 30            # shundan kam qatnashchida natija taxminiy


@dataclass
class Result:
    theta: list
    b: list
    t: list = field(default_factory=list)       # sertifikat balli; hisoblab bo‘lmasa None
    p: list = field(default_factory=list)       # savolni topganlar ulushi
    disc: list = field(default_factory=list)    # savol va qolgan ball bog‘liqligi; None — aniqlab bo‘lmaydi
    alpha: float | None = None                  # KR-20 ishonchlilik


def grade(t) -> str:
    return next((n for lo, n in GRADES if t is not None and t >= lo), "")


def _p(th, b):
    return 1 / (1 + exp(b - th))


def _solve(x, others, target, sign):
    """Bitta parametr: kutilgan ball `target`ga teng bo‘lgan nuqta. sign=1 — θ, -1 — b."""
    for _ in range(100):
        ps = [(_p(x, o) if sign > 0 else _p(o, x), n) for o, n in others]
        step = sign * (target - sum(p * n for p, n in ps)) / max(sum(p * (1 - p) * n for p, n in ps), 1e-9)
        new = max(-LIMIT, min(LIMIT, x + max(-1.0, min(1.0, step))))
        if abs(new - x) < 1e-7:
            return new
        x = new
    return x


def _inside(score, top):
    """0 va to‘liq ballda yechim cheksiz: 0,3 ga ichkariga suriladi."""
    return min(max(score, EXTREME), top - EXTREME)


def _mean(v):
    return sum(v) / len(v)


def _corr(x, y):
    mx, my = _mean(x), _mean(y)
    sx, sy = sum((i - mx) ** 2 for i in x), sum((i - my) ** 2 for i in y)
    return sum((i - mx) * (j - my) for i, j in zip(x, y)) / sqrt(sx * sy) if sx and sy else None


def jmle(rows) -> tuple[list, list]:
    """rows: har o‘quvchining 0/1 javoblari. (θ lar, b lar) qaytadi."""
    n, k = len(rows), len(rows[0])
    people, items = list(range(n)), list(range(k))
    while True:         # chekka ballar olib tashlangach yangilari paydo bo‘lishi mumkin
        i2 = [i for i in items if 0 < sum(rows[s][i] for s in people) < len(people)]
        p2 = [s for s in people if 0 < sum(rows[s][i] for i in i2) < len(i2)]
        done = i2 == items and p2 == people
        items, people = i2, p2
        if done:
            break
        if not items or not people:     # juda kichik guruh: hamma chekka bo‘lib qoldi, tuzatish bilan hammasi olinadi
            items, people = list(range(k)), list(range(n))
            break
    b = dict.fromkeys(items, 0.0)
    if items and people:
        raw = {s: sum(rows[s][i] for i in items) for s in people}
        size = {r: list(raw.values()).count(r) for r in raw.values()}      # θ faqat ballga bog‘liq
        right = {i: _inside(sum(rows[s][i] for s in people), len(people)) for i in items}
        th = dict.fromkeys(size, 0.0)
        for _ in range(1000):
            th = {r: _solve(x, [(v, 1) for v in b.values()], _inside(r, len(items)), 1) for r, x in th.items()}
            new = {i: _solve(b[i], [(th[r], m) for r, m in size.items()], right[i], -1) for i in items}
            c = _mean(list(new.values()))      # o‘rtacha qiyinlik = 0
            new = {i: v - c for i, v in new.items()}
            move = max(abs(new[i] - b[i]) for i in items)
            b = new
            if move < 1e-5:
                break
    m = len(b)
    others = [(v, 1) for v in b.values()]
    theta = [_solve(0.0, others, _inside(sum(r[i] for i in b), m), 1) if m else 0.0 for r in rows]
    ppl = [(t, 1) for t in theta]
    out = [b[i] if i in b else _solve(0.0, ppl, _inside(sum(r[i] for r in rows), n), -1) for i in range(k)]
    return theta, out


def analyse(rows) -> Result:
    rows = [[int(bool(x)) for x in r] for r in rows]
    n, k = len(rows), len(rows[0])
    theta, b = jmle(rows)
    res = Result(theta, b, [None] * n, [_mean([r[i] for r in rows]) for i in range(k)])
    tot = [sum(r) for r in rows]
    if n > 1:
        mt = _mean(theta)
        sd = sqrt(sum((t - mt) ** 2 for t in theta) / (n - 1))
        if sd > 1e-6:
            res.t = [max(0.0, min(float(MAX_T), round(50 + 10 * (t - mt) / sd, 1))) for t in theta]
        var = sum((x - _mean(tot)) ** 2 for x in tot) / n
        if var and k > 1:
            res.alpha = k / (k - 1) * (1 - sum(p * (1 - p) for p in res.p) / var)
    res.disc = [_corr([r[i] for r in rows], [t - r[i] for t, r in zip(tot, rows)]) if n > 2 else None for i in range(k)]
    return res
