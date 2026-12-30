"""Javoblarni tekshirish va tahlil.

Savol turlari: "4" = A–D, "6" = A–F, "w" = yozma javob, "p" = a va b qismli yozma savolning bir qismi.
"p" doim juft keladi: ikki qator bitta savol (12a, 12b), har qismi yarim ball."""
import re
import unicodedata

LETTERS = {"4": "ABCD", "6": "ABCDEF"}
PASS = 90          # shu foizdan past bo‘lsa test qayta ishlanadi, keyingisi ochilmaydi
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
    out, n, half = [], 0, False
    for t in types:
        half = t == "p" and not half
        n += t != "p" or half
        out.append(n)
    return out


def labels(types) -> list[str]:
    nums = numbers(types)
    return [f"{n}{'b' if i and nums[i - 1] == n else 'a'}" if t == "p" else str(n)
            for i, (t, n) in enumerate(zip(types, nums))]


def score(types, m) -> float:
    return sum(ok * (0.5 if t == "p" else 1) for t, ok in zip(types, m))


def total(types) -> int:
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
    return int(100 * a // b) if b else 0       # pastga yaxlitlanadi: 89,9% hali 90% emas


def by_topic(test, m) -> list[tuple[str, int]]:
    """[(mavzu, foiz)] — bir nomli mavzular birlashtiriladi."""
    agg = {}
    rows = list(zip(numbers(test["types"]), test["types"], m))
    for lo, hi, name in test["topics"]:
        r = agg.setdefault(name, [0, 0])
        r[0] += sum(ok * (0.5 if t == "p" else 1) for n, t, ok in rows if lo <= n <= hi)
        r[1] += hi - lo + 1
    return [(n, pct(a, b)) for n, (a, b) in agg.items()]


def weak(topics) -> list[tuple[str, int]]:
    return sorted([t for t in topics if t[1] < WEAK], key=lambda t: t[1])


def tally(test, m) -> tuple:
    """(ball, eng yuqori ball). Milliy sertifikat testida a va b javoblar alohida sanaladi."""
    return (sum(m), len(m)) if test.get("exam") else (score(test["types"], m), total(test["types"]))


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


def series(title) -> tuple:
    """«N-dars» va «N-savol» testlari alohida qator: biridagi qarz ikkinchisini yopmaydi."""
    return order(title)[:2]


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
    return ",".join(f"{t}*{n // 2 if t == 'p' else n}" for t, n in out)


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
    mark = "🔁 Qayta:" if retry else "🎓" if t.get("exam") else "✍️"
    return f"{mark} {t['title'].removesuffix(' testi')}, {t['level']}-daraja" if t["level"] else f"{mark} {t['title']}"


def parse_test(d) -> tuple[str, list, list, list, int]:
    """Ustoz sahifasidan kelgan testni tekshiradi."""
    title = " ".join(str(d.get("title", "")).split())[:60]
    if not title:
        raise ValueError("test nomi yozilmagan")
    level = int(d.get("level") or 0)
    if not 0 <= level <= 2:
        raise ValueError("daraja noto‘g‘ri")
    types = []
    for part in str(d.get("types", "")).split(","):
        t, _, n = part.partition("*")
        if t not in ("4", "6", "w", "p") or not n.isdigit() or len(types) + int(n) * 2 > MAX_Q * 2:
            raise ValueError("savollar tuzilishi noto‘g‘ri")
        types += [t] * int(n) * (2 if t == "p" else 1)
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
