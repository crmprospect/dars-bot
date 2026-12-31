"""SQLite baza. Bitta jarayon, bitta ulanish."""
import json
import secrets
import sqlite3
import time

from . import grading as g

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
  active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS students(
  id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL REFERENCES groups(id),
  name TEXT NOT NULL, tg_id INTEGER UNIQUE, active INTEGER NOT NULL DEFAULT 1,
  level INTEGER NOT NULL DEFAULT 0,
  phone TEXT, joined REAL NOT NULL DEFAULT 0, was_tg INTEGER);  -- 0: darajani o‘zi tanlaydi; 1, 2: ustoz belgilagan
CREATE TABLE IF NOT EXISTS tests(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, types TEXT NOT NULL,
  keys TEXT NOT NULL, topics TEXT NOT NULL, created REAL NOT NULL,
  level INTEGER NOT NULL DEFAULT 0,   -- 0: darajasiz; 1, 2: bir nomli darsning darajalari
  exam INTEGER NOT NULL DEFAULT 0);   -- 1: milliy sertifikat testi (bir urinish, Rasch, 81% qoidasi yo‘q)
-- test qaysi guruhga ochilgan; due = NULL bo‘lsa muddatsiz
CREATE TABLE IF NOT EXISTS opens(
  test_id INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  group_id INTEGER NOT NULL REFERENCES groups(id),
  due REAL, closed_at REAL, PRIMARY KEY(test_id, group_id));
CREATE TABLE IF NOT EXISTS subs(
  test_id INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id),
  answers TEXT NOT NULL, at REAL NOT NULL,      -- eng yaxshi urinish javoblari; oxirgi urinish vaqti
  tries INTEGER NOT NULL DEFAULT 1, first_pct INTEGER, first_at REAL, PRIMARY KEY(test_id, student_id));
-- har bir urinish: umumiy foiz va mavzular foizi [[mavzu, foiz], ...]
CREATE TABLE IF NOT EXISTS attempts(
  id INTEGER PRIMARY KEY, test_id INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id), at REAL NOT NULL, pct INTEGER NOT NULL, topics TEXT NOT NULL,
  answers TEXT);                       -- kalit tuzatilsa, urinish qayta hisoblanadi; eski urinishlarda NULL
CREATE INDEX IF NOT EXISTS attempts_i ON attempts(test_id, student_id);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


class DB:
    def __init__(self, path):
        self.c = sqlite3.connect(path, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA synchronous=NORMAL")
        self.c.execute("PRAGMA foreign_keys=ON")
        self.c.executescript(SCHEMA)
        for table, col, kind in (("groups", "active", "INTEGER NOT NULL DEFAULT 1"), ("tests", "level", "INTEGER NOT NULL DEFAULT 0"), ("students", "level", "INTEGER NOT NULL DEFAULT 0"),
                                 ("tests", "exam", "INTEGER NOT NULL DEFAULT 0"), ("students", "phone", "TEXT"), ("students", "joined", "REAL NOT NULL DEFAULT 0"),
                                 ("subs", "tries", "INTEGER NOT NULL DEFAULT 1"), ("subs", "first_pct", "INTEGER"),
                                 ("subs", "first_at", "REAL"), ("attempts", "answers", "TEXT"), ("students", "was_tg", "INTEGER")):
            if col not in {r["name"] for r in self.all(f"PRAGMA table_info({table})")}:
                self.x(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")
        for r in self.all("SELECT s.test_id, s.student_id, s.at FROM subs s WHERE NOT EXISTS "
                          "(SELECT 1 FROM attempts a WHERE a.test_id=s.test_id AND a.student_id=s.student_id)"):
            t, s = self.test(r["test_id"]), self.sub(r["test_id"], r["student_id"])     # eski javoblar birinchi urinish bo‘ladi
            self._attempt(t, r["student_id"], s["answers"], r["at"])
        if self.one("PRAGMA user_version")[0] < 2:
            self._fill_answers()
        if self.one("PRAGMA user_version")[0] < 1:      # avval standart daraja 1 edi, endi «o‘zi tanlaydi»
            self.x("UPDATE students SET level=0 WHERE level=1")
        self.x("PRAGMA user_version=2")

    def _fill_answers(self):
        """Eski urinishlarda javoblar saqlanmagan. Eng yaxshisiniki subs jadvalida bor, shu urinishga yoziladi."""
        for r in self.all("SELECT test_id, student_id FROM subs"):
            t, s = self.test(r["test_id"]), self.sub(r["test_id"], r["student_id"])
            p = g.result(t, s["answers"])
            a = self.one("SELECT id FROM attempts WHERE test_id=? AND student_id=? AND pct=? AND answers IS NULL ORDER BY id DESC",
                         t["id"], r["student_id"], p)
            if a:
                self.x("UPDATE attempts SET answers=? WHERE id=?", json.dumps(s["answers"], ensure_ascii=False), a["id"])

    def all(self, q, *a):
        return self.c.execute(q, a).fetchall()

    def one(self, q, *a):
        return self.c.execute(q, a).fetchone()

    def x(self, q, *a):
        return self.c.execute(q, a)

    # ---- guruh va o‘quvchilar
    def add_group(self, name):
        return self.x("INSERT INTO groups(name,code) VALUES(?,?)", name, secrets.token_hex(4)).lastrowid

    def get(self, k):
        r = self.one("SELECT v FROM kv WHERE k=?", k)
        return r and r["v"]

    def put(self, k, v):
        self.x("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, v)

    def drop(self, k):
        self.x("DELETE FROM kv WHERE k=?", k)

    def group(self, gid):
        return self.one("SELECT * FROM groups WHERE id=?", gid)

    def groups(self):
        return self.all("SELECT * FROM groups WHERE active=1 ORDER BY id")

    def group_by_code(self, code):
        return self.one("SELECT * FROM groups WHERE code=? AND active=1", code) if code else None

    def move(self, sid, gid):
        """Boshqa guruhga o‘tkazadi: eski guruh testlari ko‘rinmaydi, yangisining tugagan testlari qarz bo‘lmaydi."""
        self.x("UPDATE students SET group_id=?, joined=? WHERE id=?", gid, time.time(), sid)

    def hide_group(self, gid):
        self.x("DELETE FROM opens WHERE group_id=?", gid)
        self.x("UPDATE groups SET active=0 WHERE id=?", gid)

    def students(self, gid):
        rows = self.all("SELECT * FROM students WHERE group_id=? AND active=1", gid)
        return sorted(rows, key=lambda r: r["name"].lower())

    def student(self, sid):
        return self.one("SELECT * FROM students WHERE id=?", sid)

    def by_tg(self, tg):
        return self.one("SELECT * FROM students WHERE tg_id=? AND active=1", tg)

    def add_student(self, gid, name, tg=None, level=0, phone=None):
        return self.x("INSERT INTO students(group_id,name,tg_id,level,phone,joined) VALUES(?,?,?,?,?,?)",
                      gid, name, tg, level, phone, time.time()).lastrowid

    def remove(self, sid):
        """Guruhdan chiqaradi. Natijalari saqlanadi, qaytsa tiklanadi."""
        self.x("UPDATE students SET was_tg=COALESCE(tg_id, was_tg), tg_id=NULL, active=0 WHERE id=?", sid)

    def restore(self, sid) -> bool:
        """Ustoz «Qaytarish»ni bosdi: o‘quvchi avvalgi guruhiga natijalari bilan qaytadi."""
        s = self.student(sid)
        if not s or s["active"] or not self.group(s["group_id"])["active"]:
            return False
        tg = s["was_tg"] if s["was_tg"] and not self.by_tg(s["was_tg"]) else None
        self.x("UPDATE students SET active=1, tg_id=? WHERE id=?", tg, sid)
        return True

    def former(self, tg, phone):
        """Avval chiqarilgan shu o‘quvchi (Telegrami yoki raqami bo‘yicha), natijasi bori birinchi."""
        return self.one("SELECT s.* FROM students s WHERE active=0 AND tg_id IS NULL AND (was_tg=? OR phone=?) "
                        "ORDER BY EXISTS(SELECT 1 FROM subs WHERE student_id=s.id) DESC, id DESC", tg, phone)

    def dump(self) -> bytes:
        """Bazaning to‘liq nusxasi (ishlab turgan paytda ham buzilmagan chiqadi)."""
        c = sqlite3.connect(":memory:")
        try:
            self.c.backup(c)
            return c.serialize()
        finally:
            c.close()

    # ---- testlar
    def add_test(self, title, types, keys, topics, level=0, exam=False):
        return self.x("INSERT INTO tests(title,types,keys,topics,created,level,exam) VALUES(?,?,?,?,?,?,?)",
                      title, json.dumps(types), json.dumps(keys, ensure_ascii=False),
                      json.dumps(topics, ensure_ascii=False), time.time(), level, int(exam)).lastrowid

    def set_keys(self, tid, keys) -> int:
        """Kalitni almashtiradi va hamma urinishni qayta hisoblaydi. Natijasi o‘zgargan o‘quvchilar soni qaytadi."""
        self.x("UPDATE tests SET keys=? WHERE id=?", json.dumps(keys, ensure_ascii=False), tid)
        return self.recount(tid)

    def recount(self, tid) -> int:
        """Har urinish foizi yangi kalitda hisoblanadi, eng yaxshi urinish qayta tanlanadi."""
        t, changed = self.test(tid), 0
        self.x("BEGIN")
        try:
            for r in self.all("SELECT student_id, answers FROM subs WHERE test_id=?", tid):
                best, diff = json.loads(r["answers"]), False
                if len(best) != len(t["types"]):
                    continue
                for a in self.all("SELECT * FROM attempts WHERE test_id=? AND student_id=? AND answers IS NOT NULL ORDER BY id",
                                  tid, r["student_id"]):
                    ans = json.loads(a["answers"])
                    p, tops = g.result(t, ans), json.dumps(g.by_topic(t, g.marks(t, ans)), ensure_ascii=False)
                    diff |= p != a["pct"]
                    self.x("UPDATE attempts SET pct=?, topics=? WHERE id=?", p, tops, a["id"])
                    if p >= g.result(t, best):
                        best = ans
                self.x("UPDATE subs SET answers=? WHERE test_id=? AND student_id=?",
                       json.dumps(best, ensure_ascii=False), tid, r["student_id"])
                changed += diff
            self.x("COMMIT")
        except BaseException:
            self.x("ROLLBACK")
            raise
        return changed

    def test(self, tid):
        r = self.one("SELECT * FROM tests WHERE id=?", tid)
        return self._test(r) if r else None

    def tests(self):
        return [self._test(r) for r in self.all("SELECT * FROM tests ORDER BY id DESC")]

    def levels(self, tid):
        """Shu darsning barcha darajalari (darajasiz test bo‘lsa, faqat o‘zi)."""
        t = self.test(tid)
        if not t or not t["level"]:
            return [t] if t else []
        return [self._test(r) for r in self.all("SELECT * FROM tests WHERE title=? AND level>0 ORDER BY level", t["title"])]

    def applies(self, t, st):
        """Test shu o‘quvchigami? Odatda guruhga ochilgan daraja hammaga. Ikkala daraja ham ochilgan bo‘lsa,
        ustoz daraja belgilab qo‘ygan o‘quvchiga faqat o‘shasi."""
        if not t["level"] or st["level"] in (0, t["level"]):
            return True
        return not any(x["level"] == st["level"] and self.open_(x["id"], st["group_id"]) for x in self.levels(t["id"]))

    def missing(self, t, st):
        return self.applies(t, st) and not self.sub(t["id"], st["id"])

    @staticmethod
    def _test(r):
        d = dict(r)
        for k in ("types", "keys", "topics"):
            d[k] = json.loads(d[k])
        return d

    def open_(self, tid, gid):
        return self.one("SELECT * FROM opens WHERE test_id=? AND group_id=?", tid, gid)

    def set_open(self, tid, gid, due):
        self.x("INSERT INTO opens(test_id,group_id,due) VALUES(?,?,?) ON CONFLICT(test_id,group_id) "
               "DO UPDATE SET due=excluded.due, closed_at=NULL", tid, gid, due)

    def due_now(self, now):
        return self.all("SELECT * FROM opens WHERE closed_at IS NULL AND due IS NOT NULL AND due<=?", now)

    def fully_closed(self, tid):
        """Test ochilgan barcha guruhlarda yakunlanganmi? (kalitni ko‘rsatish xavfsizmi)"""
        return not self.one("SELECT 1 FROM opens WHERE test_id=? AND closed_at IS NULL", tid)

    def cancel(self, tid, gid):
        """Testni guruhdan qaytarib oladi (javoblar saqlanadi)."""
        self.x("DELETE FROM opens WHERE test_id=? AND group_id=?", tid, gid)

    def best(self, t, sid):
        """O‘quvchining eng yaxshi natijasi: (javob, foiz) yoki None."""
        s = self.sub(t["id"], sid)
        return (s, g.result(t, s["answers"])) if s else None

    def passed(self, t, sid) -> bool:
        b = self.best(t, sid)
        return bool(b) and bool(t["exam"] or b[1] >= g.PASS)

    def attempts(self, tid, sid):
        return [{**dict(r), "topics": json.loads(r["topics"])}
                for r in self.all("SELECT * FROM attempts WHERE test_id=? AND student_id=? ORDER BY id", tid, sid)]

    def history(self, tid, sid) -> list[int]:
        """Har urinish foizi, birinchisidan oxirgisigacha."""
        return [a["pct"] for a in self.attempts(tid, sid)]

    def agenda(self, st, now):
        """(o‘quvchi hozir ishlay oladigan testlar, qarzlar). Testlar dars va daraja tartibida ko‘riladi: 81% olinmagan
        yoki muddatida topshirilmagan birinchi test qarz bo‘ladi, o‘sha qatordagi (darslar yoki savollar)
        keyingi testlar shu o‘quvchiga ochilmaydi."""
        rows = self.all("SELECT o.*, t.title, t.level FROM opens o JOIN tests t ON t.id=o.test_id WHERE o.group_id=?",
                        st["group_id"])
        out, debts = [], {}
        for o in sorted(rows, key=lambda o: (g.order(o["title"]), o["level"], o["test_id"])):
            t, ser = self.test(o["test_id"]), g.series(o["title"])
            if t["exam"]:       # bir marta, muddatida; qarz bo‘lmaydi va qarz sabab yopilmaydi
                end = o["due"] or o["closed_at"]        # muddatgacha yuborilib, kechikib yetgan javob ham qabul qilinadi
                if not (end and end <= now or self.sub(t["id"], st["id"])):
                    out.append({**dict(o), "over": False, "pct": None})
                continue
            if ser in debts or not self.applies(t, st):
                continue
            best = self.best(t, st["id"])
            if best and best[1] >= g.PASS:
                continue
            end = o["closed_at"] or o["due"]
            over = bool(end and end <= now)
            if not best and over and end < st["joined"]:
                continue                # o‘quvchi qo‘shilishidan oldin tugagan test
            out.append({**dict(o), "over": over, "pct": best[1] if best else None})
            if best or over:
                debts[ser] = out[-1]
        return out, list(debts.values())

    def locked(self, t, st, now=None):
        """Test shu o‘quvchiga hali ochilmaganmi? Uni to‘sib turgan qarz (test) yoki None."""
        if t["exam"] or self.sub(t["id"], st["id"]) or not self.open_(t["id"], st["group_id"]):
            return None
        items, debts = self.agenda(st, now or time.time())
        if any(o["test_id"] == t["id"] for o in items):
            return None
        return next((d for d in debts if g.series(d["title"]) == g.series(t["title"])), None)

    # ---- javoblar
    def sub(self, tid, sid):
        r = self.one("SELECT * FROM subs WHERE test_id=? AND student_id=?", tid, sid)
        return {**dict(r), "answers": json.loads(r["answers"])} if r else None

    def retry_at(self, tid, sid) -> float:
        """Qayta urinish shu vaqtdan ochiladi; hali topshirmagan bo‘lsa 0."""
        last = self.one("SELECT MAX(at) a FROM attempts WHERE test_id=? AND student_id=?", tid, sid)["a"]
        return last + g.RETRY_WAIT if last else 0

    def _attempt(self, test, sid, answers, at):
        self.x("INSERT INTO attempts(test_id,student_id,at,pct,topics,answers) VALUES(?,?,?,?,?,?)", test["id"], sid, at,
               g.result(test, answers), json.dumps(g.by_topic(test, g.marks(test, answers)), ensure_ascii=False),
               json.dumps(answers, ensure_ascii=False))

    def add_sub(self, test, sid, answers, at):
        """Birinchi yoki qayta urinish. Eng yaxshi natija saqlanadi."""
        self._attempt(test, sid, answers, at)
        js, p = json.dumps(answers, ensure_ascii=False), g.result(test, answers)
        old = self.sub(test["id"], sid)
        if not old:
            return self.x("INSERT INTO subs(test_id,student_id,answers,at,tries,first_pct,first_at) VALUES(?,?,?,?,1,?,?)",
                          test["id"], sid, js, at, p, at)
        if p < g.result(test, old["answers"]):
            js = json.dumps(old["answers"], ensure_ascii=False)
        self.x("UPDATE subs SET answers=?, at=?, tries=tries+1 WHERE test_id=? AND student_id=?", js, at, test["id"], sid)
