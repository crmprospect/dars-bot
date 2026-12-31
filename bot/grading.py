"""Javoblarni tekshirish va tahlil.

Savol turlari: "4" = A–D, "6" = A–F, "w" = yozma javob, "p" = a va b qismli yozma savolning bir qismi.
"p" doim juft keladi: ikki qator bitta savol (12a, 12b), har qismi yarim ball.
"m" doim uchtadan keladi: bitta moslashtirish savoli ichida 33, 34, 35 (A–F), har biri bir ball."""
import re
import unicodedata

LETTERS = {"4": "ABCD", "6": "ABCDEF", "m": "ABCDEF"}
PARTS = {"p": ("a", "b"), "m": (" (33)", " (34)", " (35)")}      # bitta savol ichidagi qatorlar
PASS = 81          # shu foizdan past bo‘lsa test qayta ishlanadi; dars testida keyingi dars ochilmaydi
RETRY_WAIT = 3600   # qayta urinishlar orasidagi eng kam vaqt, soniya: foizga qarab taxmin qilib bo‘lmasin
WEAK = 60          # mavzu shu foizdan past bo‘lsa kamchilik hisoblanadi
MAX_Q = 400
# telefon klaviaturalaridagi apostrofga o‘xshash hamma belgilar: ʻ ʼ ʽ ʹ ˈ ˊ ˋ ‘ ’ ‛ ‚ ′ ‵ ` ´ ꞌ ＇ va h.k.
_APOS = re.compile("[\u02b9\u02bb\u02bc\u02bd\u02be\u02bf\u02c8\u02ca\u02cb\u055a\u05f3\u07f4\u2018\u2019\u201a\u201b\u2032\u2035`\u00b4\ua78b\ua78c\uff07\uff40]")
_NEW = str.maketrans({**dict.fromkeys("öõóòôŏōőўў", "o'"), **dict.fromkeys("ğǵĝġǧģḡғ", "g'"), "ş": "sh", "ș": "sh", "ç": "ch", "ı": "i"})
_HID = re.compile("[\u200b-\u200f\u2060\ufeff\u00ad]")


def norm(s: str) -> str:
    """Yozma javobni solishtirish uchun: harf kattaligi, apostrof turi, tinish belgilari farq qilmaydi."""
    s = unicodedata.normalize("NFC", _HID.sub("", str(s)).strip().lower()).replace("i\u0307", "i")
    s = _APOS.sub("'", s).translate(_NEW)
    s = re.sub(r"(?<=[og])\s+'(?=\w)|(?<=[og])'\s*'+|(?<=[og])[\"“”″](?=\w)", "'", s)     # «o ʻzbek», «o''zbek», «o"zbek»
    s = re.sub(r"\s*[-–—]\s*", "-", s)
    t = re.sub(r"[.,;:!?\"«»“”()]", " ", s)
    return " ".join(t.split()) or s


def numbers(types) -> list[int]:
    """Har javob qatorining savol raqami: 12a va 12b ikkalasi 12."""
    return [n for n, _ in _rows(types)]


def _rows(types) -> list[tuple[int, int]]:
    """[(savol raqami, savol ichidagi qator tartibi)]"""
    out, n, k, prev = [], 0, 0, None
    for t in types:
        k = k + 1 if t == prev and k + 1 < len(PARTS.get(t, " ")) else 0
        n += k == 0
        out.append((n, k))
        prev = t
    return out


def labels(types) -> list[str]:
    return [f"{n}{PARTS[t][k] if t in PARTS else ''}" for t, (n, k) in zip(types, _rows(types))]


def join(labs) -> str:
    """Savollar ro‘yxati; bitta moslashtirish savolining qatorlari birga: "1 (33, 35), 2 (34), 7"."""
    out = []
    for x in map(str, labs):
        n, _, part = x.rstrip(")").partition(" (")
        if part and out and out[-1][0] == n:
            out[-1][1].append(part)
        else:
            out.append((n, [part] if part else []))
    return ", ".join(n + (f" ({', '.join(p)})" if p else "") for n, p in out)


def _weight(t) -> float:
    return 0.5 if t == "p" else 1


def score(types, m) -> float:
    return sum(ok * _weight(t) for t, ok in zip(types, m))


def full(types) -> int:
    """Eng yuqori ball."""
    return round(sum(map(_weight, types)))


def total(types) -> int:
    """Savollar soni."""
    return numbers(types)[-1]


def num(x) -> str:
    return f"{x:g}".replace(".", ",")


def _bag(s):
    """Ikki va undan ortiq qismli javob: tartib va ajratish belgisi ahamiyatsiz."""
    return sorted(w for w in re.split(r"[\s-]+", norm(s)) if w not in ("va", "bilan"))


def same(key, ans) -> bool:
    return norm(key) == norm(ans) or ("," in key and _bag(key) == _bag(ans))


def is_right(typ, key, ans) -> bool:
    if not ans:
        return False
    if typ in "wp":
        return any(same(k, ans) for k in key.split("/") if k.strip())
    return ans == key


def marks(test, answers) -> list[bool]:
    return [is_right(t, k, a) for t, k, a in zip(test["types"], test["keys"], answers)]


def pct(a, b) -> int:
    return int(100 * a // b) if b else 0       # pastga yaxlitlanadi: 80,9% hali 81% emas


def by_topic(test, m) -> list[tuple[str, int]]:
    """[(mavzu, foiz)] — bir nomli mavzular birlashtiriladi."""
    agg = {}
    rows = list(zip(numbers(test["types"]), test["types"], m))
    for lo, hi, name in test["topics"]:
        r = agg.setdefault(name, [0, 0])
        r[0] += sum(ok * _weight(t) for n, t, ok in rows if lo <= n <= hi)
        r[1] += sum(_weight(t) for n, t, _ in rows if lo <= n <= hi)
    return [(n, pct(a, b)) for n, (a, b) in agg.items()]


def weak(topics) -> list[tuple[str, int]]:
    return sorted([t for t in topics if t[1] < WEAK], key=lambda t: t[1])


def tally(test, m) -> tuple:
    """(ball, eng yuqori ball). Milliy sertifikat testida a va b javoblar alohida sanaladi."""
    return (sum(m), len(m)) if test.get("exam") else (score(test["types"], m), full(test["types"]))


def result(test, answers) -> int:
    return pct(*tally(test, marks(test, answers)))


def path(history) -> str:
    """Urinishlar: 58% → 72% → 95%"""
    h = history if len(history) < 9 else [history[0], None, *history[-7:]]
    return "Urinishlar: " + " → ".join("…" if p is None else f"{p}%" for p in h)


def order(title) -> tuple:
    """Avval darslar, keyin savollar; «2-dars» «10-dars»dan oldin turadi."""
    m = re.match(r"\s*(\d+)\s*-\s*(\w+)", title)
    return (0 if m[2] == "dars" else 1, m[2], int(m[1]), title) if m else (2, "", 0, title)


def word(title) -> str:
    """«1-ilmiy matn» → «ilmiy matn»: matnli testning turi."""
    return re.sub(r"^\s*\d+\s*-\s*", "", title)


def line(t):
    """Doim ochiq testning navbati (dars darajasi yoki matn turi); ustoz ochadigan testda None."""
    return {"d": ("d", t["level"]), "m": ("m", word(t["title"]))}.get(section(t))


def need(t) -> int:
    """O‘tish foizi. Matnda 5 ta savol bor: 81% bittasiga ham xato qoldirmaydi, shuning uchun 5 tadan 4 tasi yetarli."""
    return 80 if t["body"] else PASS


def enough(t) -> int:
    n = full(t["types"])
    return next(k for k in range(n + 1) if pct(k, n) >= need(t))


def lesson_no(title):
    """«10-dars testi» → 10; raqamli dars bo‘lmasa None."""
    o = order(title)
    return o[2] if o[0] == 0 else None


def section(t) -> str:
    """Testlar bo‘limi: d — dars testlari, e — milliy sertifikat testi, n — MS test namunasi (savol shakllari bo‘yicha),
    m — matni botda chiqadigan testlar."""
    return "e" if t["exam"] else "m" if t["body"] else "d" if t["level"] or order(t["title"])[0] == 0 else "n"


def ranges(test) -> dict:
    """{mavzu: "1–5, 9-savollar"}; savollari sochilgan mavzuda faqat soni: "28 ta savol"."""
    out, n = {}, {}
    for lo, hi, nm in test["topics"]:
        out.setdefault(nm, []).append(f"{lo}–{hi}" if hi > lo else str(lo))
        n[nm] = n.get(nm, 0) + hi - lo + 1
    return {k: ", ".join(v) + "-savollar" if len(v) < 5 else f"{n[k]} ta savol" for k, v in out.items()}


def pack_types(types) -> str:
    """["4","4","w"] -> "4*2,w*1" — titul havolasi uchun."""
    out = []
    for t in types:
        if out and out[-1][0] == t:
            out[-1][1] += 1
        else:
            out.append([t, 1])
    return ",".join(f"{t}*{n // len(PARTS.get(t, ' '))}" for t, n in out)


def clean_answers(test, raw) -> list[str]:
    """Tituldan kelgan javoblarni tekshiradi; shakli noto‘g‘ri bo‘lsa ValueError."""
    if not isinstance(raw, list) or len(raw) != len(test["types"]):
        raise ValueError("javoblar soni mos emas")
    return [clean_key(t, a, i, allow_empty=True) for t, a, i in zip(test["types"], raw, labels(test["types"]))]


def clean_key(typ, val, n, allow_empty=False) -> str:
    v = str(val or "").strip()[:300]
    v = v.upper()       # yozma javob ham doim katta harfda saqlanadi
    if typ not in "wp" and v and v not in tuple(LETTERS[typ]):
        raise ValueError(f"{n}-savol: «{v}» varianti yo‘q")
    if not v and not allow_empty:
        raise ValueError(f"{n}-savol kaliti kiritilmagan")
    return v


def name(t) -> str:
    return t["title"] + (f", {t['level']}-daraja" if t["level"] else "")


def button(t, retry=False) -> str:
    if t.get("body"):
        return f"{'🔁' if retry else '📖'} {t['title']}"
    mark = "🔁 Qayta:" if retry else "🎓" if t.get("exam") else "✍️"
    return f"{mark} {t['title'].removesuffix(' testi')}, {t['level']}-daraja" if t["level"] else f"{mark} {t['title']}"


_TRIPLE = re.compile(r"\s*(\d+)-savol\s*\(33,\s*34,\s*35\)\s*:\s*(\S.*)", re.S)


def triples(d):
    """Eski ko‘rinishdagi moslashtirish fayli: "6*300" va har uch qatorga «N-savol (33, 34, 35): mavzu».
    Uni "m*100" ga aylantiradi: titulda har savol ichida 33, 34, 35 turadi, bir nomli mavzular birlashadi."""
    m, tops = re.fullmatch(r"6\*(\d+)", str(d.get("types", "")).strip()), d.get("topics") or []
    if not m or not tops or int(m[1]) != 3 * len(tops):
        return d
    out = []
    for i, (lo, hi, nm) in enumerate(tops, 1):
        x = _TRIPLE.fullmatch(str(nm))
        if not x or int(x[1]) != i or (int(lo), int(hi)) != (3 * i - 2, 3 * i):
            return d
        if out and out[-1][2] == x[2]:
            out[-1][1] = i
        else:
            out.append([i, i, x[2]])
    return {**d, "types": f"m*{len(tops)}", "topics": out}


def parse_test(d) -> tuple[str, list, list, list, int]:
    """Ustoz sahifasidan kelgan testni tekshiradi."""
    d = triples(d)
    title = " ".join(str(d.get("title", "")).split())[:60]
    if not title:
        raise ValueError("test nomi yozilmagan")
    level = int(d.get("level") or 0)
    if not 0 <= level <= 2:
        raise ValueError("daraja noto‘g‘ri")
    types = []
    for part in str(d.get("types", "")).split(","):
        t, _, n = part.partition("*")
        if t not in ("4", "6", "w", "p", "m") or not n.isdigit() or len(types) + int(n) > MAX_Q:
            raise ValueError("savollar tuzilishi noto‘g‘ri")
        types += [t] * int(n) * len(PARTS.get(t, " "))
    if len(types) > MAX_Q:
        raise ValueError(f"savollar ko‘p, chegara {MAX_Q}")
    raw = d.get("keys")
    if not types or not isinstance(raw, list) or len(raw) != len(types):
        raise ValueError("kalitlar soni savollar soniga mos emas")
    keys = [clean_key(t, k, i) for t, k, i in zip(types, raw, labels(types))]
    topics = []
    for lo, hi, nm in d.get("topics") or []:
        lo, hi, nm = int(lo), int(hi), " ".join(str(nm).split())[:60]
        if not nm or not 1 <= lo <= hi <= total(types):
            raise ValueError(f"mavzu oralig‘i noto‘g‘ri: {lo}–{hi} {nm}")
        topics.append([lo, hi, nm])
    return title, types, keys, topics, level
