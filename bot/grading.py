"""Javoblarni tekshirish va tahlil. Savol turlari: "4" = A–D, "6" = A–F, "w" = yozma javob."""
import re

LETTERS = {"4": "ABCD", "6": "ABCDEF"}
WEAK = 60          # mavzu shu foizdan past bo‘lsa kamchilik hisoblanadi
MAX_Q = 100
_APOS = re.compile("[\u02bb\u02bc\u2018\u2019\u201b`\u00b4\u2032]")
_NEW = str.maketrans({"ö": "o'", "õ": "o'", "ğ": "g'", "ş": "sh", "ç": "ch"})


def norm(s: str) -> str:
    """Yozma javobni solishtirish uchun: harf kattaligi, apostrof turi, tinish belgilari farq qilmaydi."""
    s = _APOS.sub("'", str(s).strip().lower()).translate(_NEW)
    s = re.sub(r"\s*[-–—]\s*", "-", s)
    t = re.sub(r"[.,;:!?\"«»“”()]", " ", s)
    return " ".join(t.split()) or s


def is_right(typ, key, ans) -> bool:
    if not ans:
        return False
    if typ == "w":
        return norm(ans) in {norm(k) for k in key.split("/") if k.strip()}
    return ans == key


def marks(test, answers) -> list[bool]:
    return [is_right(t, k, a) for t, k, a in zip(test["types"], test["keys"], answers)]


def pct(a, b) -> int:
    return round(100 * a / b) if b else 0


def by_topic(test, m) -> list[tuple[str, int]]:
    """[(mavzu, foiz)] — bir nomli mavzular birlashtiriladi."""
    agg = {}
    for lo, hi, name in test["topics"]:
        r = agg.setdefault(name, [0, 0])
        r[0] += sum(m[lo - 1:hi])
        r[1] += hi - lo + 1
    return [(n, pct(a, b)) for n, (a, b) in agg.items()]


def weak(topics) -> list[tuple[str, int]]:
    return sorted([t for t in topics if t[1] < WEAK], key=lambda t: t[1])


def pack_types(types) -> str:
    """["4","4","w"] -> "4*2,w*1" — titul havolasi uchun."""
    out = []
    for t in types:
        if out and out[-1][0] == t:
            out[-1][1] += 1
        else:
            out.append([t, 1])
    return ",".join(f"{t}*{n}" for t, n in out)


def clean_answers(test, raw) -> list[str]:
    """Tituldan kelgan javoblarni tekshiradi; shakli noto‘g‘ri bo‘lsa ValueError."""
    if not isinstance(raw, list) or len(raw) != len(test["types"]):
        raise ValueError("javoblar soni mos emas")
    return [clean_key(t, a, i, allow_empty=True) for i, (t, a) in enumerate(zip(test["types"], raw), 1)]


def clean_key(typ, val, n, allow_empty=False) -> str:
    v = str(val or "").strip()[:200]
    if typ != "w":
        v = v.upper()
        if v and v not in tuple(LETTERS[typ]):
            raise ValueError(f"{n}-savol: «{v}» varianti yo‘q")
    if not v and not allow_empty:
        raise ValueError(f"{n}-savol kaliti kiritilmagan")
    return v


def name(t) -> str:
    return t["title"] + (f", {t['level']}-daraja" if t["level"] else "")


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
        if t not in ("4", "6", "w") or not n.isdigit() or len(types) + int(n) > MAX_Q:
            raise ValueError("savollar tuzilishi noto‘g‘ri")
        types += [t] * int(n)
    raw = d.get("keys")
    if not types or not isinstance(raw, list) or len(raw) != len(types):
        raise ValueError("kalitlar soni savollar soniga mos emas")
    keys = [clean_key(t, k, i) for i, (t, k) in enumerate(zip(types, raw), 1)]
    topics = []
    for lo, hi, nm in d.get("topics") or []:
        lo, hi, nm = int(lo), int(hi), " ".join(str(nm).split())[:60]
        if not nm or not 1 <= lo <= hi <= len(types):
            raise ValueError(f"mavzu oralig‘i noto‘g‘ri: {lo}–{hi} {nm}")
        topics.append([lo, hi, nm])
    return title, types, keys, topics, level
