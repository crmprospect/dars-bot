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
  name TEXT NOT NULL, tg_id INTEGER UNIQUE, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS tests(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, types TEXT NOT NULL,
  keys TEXT NOT NULL, topics TEXT NOT NULL, created REAL NOT NULL);
-- test qaysi guruhga ochilgan; due = NULL bo‘lsa muddatsiz
CREATE TABLE IF NOT EXISTS opens(
  test_id INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  group_id INTEGER NOT NULL REFERENCES groups(id),
  due REAL, closed_at REAL, PRIMARY KEY(test_id, group_id));
CREATE TABLE IF NOT EXISTS subs(
  test_id INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  student_id INTEGER NOT NULL REFERENCES students(id),
  answers TEXT NOT NULL, at REAL NOT NULL, PRIMARY KEY(test_id, student_id));
"""


class DB:
    def __init__(self, path):
        self.c = sqlite3.connect(path, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.execute("PRAGMA journal_mode=WAL")
        self.c.execute("PRAGMA foreign_keys=ON")
        self.c.executescript(SCHEMA)

    def all(self, q, *a):
        return self.c.execute(q, a).fetchall()

    def one(self, q, *a):
        return self.c.execute(q, a).fetchone()

    def x(self, q, *a):
        return self.c.execute(q, a)

    # ---- guruh va o‘quvchilar
    def add_group(self, name):
        return self.x("INSERT INTO groups(name,code) VALUES(?,?)", name, secrets.token_hex(4)).lastrowid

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

    def add_student(self, gid, name, tg=None):
        return self.x("INSERT INTO students(group_id,name,tg_id) VALUES(?,?,?)", gid, name, tg).lastrowid

    # ---- testlar
    def add_test(self, title, types, keys, topics):
        return self.x("INSERT INTO tests(title,types,keys,topics,created) VALUES(?,?,?,?,?)",
                      title, json.dumps(types), json.dumps(keys, ensure_ascii=False),
                      json.dumps(topics, ensure_ascii=False), time.time()).lastrowid

    def set_keys(self, tid, keys):
        self.x("UPDATE tests SET keys=? WHERE id=?", json.dumps(keys, ensure_ascii=False), tid)

    def test(self, tid):
        r = self.one("SELECT * FROM tests WHERE id=?", tid)
        return self._test(r) if r else None

    def tests(self):
        return [self._test(r) for r in self.all("SELECT * FROM tests ORDER BY id DESC")]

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

    def pending(self, student, now):
        """O‘quvchi hali topshirmagan, ochiq testlar."""
        return self.all(
            "SELECT o.*, t.title FROM opens o JOIN tests t ON t.id=o.test_id "
            "WHERE o.group_id=? AND o.closed_at IS NULL AND (o.due IS NULL OR o.due>?) "
            "AND NOT EXISTS(SELECT 1 FROM subs s WHERE s.test_id=o.test_id AND s.student_id=?) "
            "ORDER BY o.due IS NULL, o.due, o.test_id", student["group_id"], now, student["id"])

    # ---- javoblar
    def sub(self, tid, sid):
        r = self.one("SELECT * FROM subs WHERE test_id=? AND student_id=?", tid, sid)
        return {**dict(r), "answers": json.loads(r["answers"])} if r else None

    def add_sub(self, tid, sid, answers, at):
        self.x("INSERT INTO subs VALUES(?,?,?,?)", tid, sid, json.dumps(answers, ensure_ascii=False), at)
