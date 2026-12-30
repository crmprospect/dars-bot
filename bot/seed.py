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
    return sorted(DIR.glob("*.enc"))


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


def load(app) -> list[str]:
    """Yangi yoki o‘zgargan testlarni bazaga qo‘shadi. Ustoz o‘chirgan test qayta tiklanmaydi."""
    key, done = app.db.get("seed_key"), []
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
            elif not old_digest:
                app.db.add_test(title, types, keys, topics, level)
            app.db.put(mark, digest)
            if old or not old_digest:
                done.append(name)
    if done and not app.db.groups():
        app.db.add_group("Mening guruhim")
    for x in app.lessons():
        if any(g.name(t) in done for t in x):
            app.open_all(x[0]["id"])
    return done


def open_for(app, gid):
    """Yangi guruhga tayyor darslarni ochadi."""
    for x in app.lessons():
        if any(app.db.get(f"seed:{t['title']}|{t['level']}") for t in x):
            app.db.set_open(x[0]["id"], gid, None)
