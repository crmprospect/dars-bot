"""SQLite baza. Bitta jarayon, bitta ulanish."""
import json
import secrets
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS students(
  id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL REFERENCES groups(id),
  name TEXT NOT NULL, tg_id INTEGER UNIQUE, active INTEGER NOT NULL DEFAULT 1,
  level INTEGER NOT NULL DEFAULT 0);  -- 0: darajani o‘zi tanlaydi; 1, 2: ustoz belgilagan
CREATE TABLE IF NOT EXISTS tests(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, types TEXT NOT NULL,
  keys TEXT NOT NULL, topics TEXT NOT NULL, created REAL NOT NULL,
  level INTEGER NOT NULL DEFAULT 0);  -- 0: darajasiz; 1, 2: bir nomli darsning darajalari
-- test qaysi guruhga ochilgan; due = NULL bo‘lsa muddatsiz
CREATE TABLE IF NOT EXISTS opens(
  test_id INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  group_id INTEGER NOT NULL REFERENCES groups(id),
  due REAL, closed_at REAL, PRIMARY KEY(test_id, group_id));
CREATE TABLE IF NOT EXISTS subs(
  test_id INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id),
  answers TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(test_id, student_id));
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
        for table, default in (("tests", 0), ("students", 0)):
            if "level" not in {r["name"] for r in self.all(f"PRAGMA table_info({table})")}:
                self.x(f"ALTER TABLE {table} ADD COLUMN level INTEGER NOT NULL DEFAULT {default}")
        if self.one("PRAGMA user_version")[0] < 1:      # avval standart daraja 1 edi, endi «o‘zi tanlaydi»
            self.x("UPDATE students SET level=0 WHERE level=1")
            self.x("PRAGMA user_version=1")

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

    def group(self, gid):
        return self.one("SELECT * FROM groups WHERE id=?", gid)

    def groups(self):
        return self.all("SELECT * FROM groups ORDER BY id")

    def students(self, gid):
        rows = self.all("SELECT * FROM students WHERE group_id=? AND active=1", gid)
        return sorted(rows, key=lambda r: r["name"].lower())

    def student(self, sid):
        return self.one("SELECT * FROM students WHERE id=?", sid)

    def by_tg(self, tg):
        return self.one("SELECT * FROM students WHERE tg_id=? AND active=1", tg)

    def add_student(self, gid, name, tg=None, level=0):
        return self.x("INSERT INTO students(group_id,name,tg_id,level) VALUES(?,?,?,?)", gid, name, tg, level).lastrowid

    # ---- testlar
    def add_test(self, title, types, keys, topics, level=0):
        return self.x("INSERT INTO tests(title,types,keys,topics,created,level) VALUES(?,?,?,?,?,?)",
                      title, json.dumps(types), json.dumps(keys, ensure_ascii=False),
                      json.dumps(topics, ensure_ascii=False), time.time(), level).lastrowid

    def set_keys(self, tid, keys):
        self.x("UPDATE tests SET keys=? WHERE id=?", json.dumps(keys, ensure_ascii=False), tid)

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

    def done(self, tests, sid):
        """O‘quvchi shu darsni topshirganmi? (darajasi keyin o‘zgargan bo‘lsa ham)"""
        return any(self.sub(t["id"], sid) for t in tests)

    @staticmethod
    def mine(tests, student):
        """Darsning shu o‘quvchiga ochiladigan testlari: darajasi belgilanmagan bo‘lsa, hammasi."""
        return [t for t in tests if not t["level"] or student["level"] in (0, t["level"])]

    def missing(self, tests, student):
        return bool(self.mine(tests, student)) and not self.done(tests, student["id"])

    @staticmethod
    def _test(r):
        d = dict(r)
        for k in ("types", "keys", "topics"):
            d[k] = json.loads(d[k])
        return d

    def open_(self, tid, gid):
        return self.one("SELECT * FROM opens WHERE test_id=? AND group_id=?", tid, gid)

    def set_open(self, tid, gid, due):
        for t in self.levels(tid):
            self.x("INSERT INTO opens(test_id,group_id,due) VALUES(?,?,?) ON CONFLICT(test_id,group_id) "
                   "DO UPDATE SET due=excluded.due, closed_at=NULL", t["id"], gid, due)

    def due_now(self, now):
        return self.all("SELECT * FROM opens WHERE closed_at IS NULL AND due IS NOT NULL AND due<=?", now)

    def fully_closed(self, tid):
        """Test ochilgan barcha guruhlarda yakunlanganmi? (kalitni ko‘rsatish xavfsizmi)"""
        return not self.one("SELECT 1 FROM opens WHERE test_id=? AND closed_at IS NULL", tid)

    def pending(self, student, now):
        """O‘quvchi hali topshirmagan, ochiq testlar."""
        rows = self.all(
            "SELECT o.*, t.title, t.level FROM opens o JOIN tests t ON t.id=o.test_id "
            "WHERE o.group_id=? AND (t.level=0 OR ? IN (0, t.level)) AND o.closed_at IS NULL AND (o.due IS NULL OR o.due>?) "
            "ORDER BY o.due IS NULL, o.due, t.title, t.level, o.test_id", student["group_id"], student["level"], now)
        return [o for o in rows if not self.done(self.levels(o["test_id"]), student["id"])]

    # ---- javoblar
    def sub(self, tid, sid):
        r = self.one("SELECT * FROM subs WHERE test_id=? AND student_id=?", tid, sid)
        return {**dict(r), "answers": json.loads(r["answers"])} if r else None

    def add_sub(self, tid, sid, answers, at):
        self.x("INSERT INTO subs VALUES(?,?,?,?)", tid, sid, json.dumps(answers, ensure_ascii=False), at)
