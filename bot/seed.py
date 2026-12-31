"""Bot bilan birga keladigan tayyor testlar (testlar/*.enc).
Repo ochiq, shuning uchun kalitlar shifrlangan; shifr kaliti ustozdan bir marta /kalit bilan olinadi."""
import hashlib
import json
import logging
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from . import grading as g

DIR = Path(__file__).resolve().parent.parent / "testlar"
log = logging.getLogger("dars")


def files():
    return sorted(DIR.glob("*.enc"), key=lambda p: g.order(p.stem))


def waiting(app) -> bool:
    return bool(files()) and not app.db.get("seed_key")


def set_key(app, key: str) -> bool:
    try:
        f = Fernet(key)
        for p in files():
            f.decrypt(p.read_bytes())
    except (ValueError, InvalidToken):
        return False
    app.db.put("seed_key", key)
    return True


def short(names) -> str:
    """Har darsning darajalari takrorlanmasin."""
    return ", ".join(dict.fromkeys(n.split(" testi")[0] for n in names))


def load(app) -> list[str]:
    """Yangi yoki o‘zgargan testlarni bazaga qo‘shadi. Ustoz o‘chirgan test qayta tiklanmaydi."""
    key, done, new = app.db.get("seed_key"), [], []
    if not key:
        return done
    for p in files():
        try:
            items = json.loads(Fernet(key).decrypt(p.read_bytes()))
        except InvalidToken:
            log.error("%s ochilmadi: kalit mos emas", p.name)
            continue
        for d in items:
            title, types, keys, topics, level = g.parse_test(d)
            mark = f"seed:{title}|{level}"
            digest = hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()
            old_digest = app.db.get(mark)
            if old_digest == digest:
                continue
            old = next((t for t in app.db.tests() if (t["title"], t["level"]) == (title, level)), None)
            name = g.name({"title": title, "level": level})
            if old and old["types"] != types and app.db.one("SELECT 1 FROM subs WHERE test_id=?", old["id"]):
                log.error("%s: javoblar bor, tuzilishi yangilanmadi", name)
                continue
            if old:
                app.db.x("UPDATE tests SET types=?, keys=?, topics=? WHERE id=?", json.dumps(types),
                         json.dumps(keys, ensure_ascii=False), json.dumps(topics, ensure_ascii=False), old["id"])
                app.db.recount(old["id"])
            elif not old_digest:
                tid = app.db.add_test(title, types, keys, topics, level, bool(d.get("exam")))
                new += [tid] if g.section(app.db.test(tid)) == "d" else []
            app.db.put(mark, digest)
            if old or not old_digest:
                done.append(name)
    if done and not app.db.groups():
        app.db.add_group("Mening guruhim")
    if new and app.reachable():
        app.spawn(app.new_lessons(new))
    return done
