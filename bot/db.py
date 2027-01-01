"""SQLite baza. Bitta jarayon, bitta ulanish."""
import json
import secrets
import sqlite3
import statistics
import time

from . import grading as g

WARMUP = 7 * 86400          # guruhning birinchi haftasida qo‘shilganlar darsni boshidan boshlaydi
INVITE = 2 * 86400          # admin havolasi shuncha vaqt ishlaydi
IDLE = 30 * 86400           # shuncha vaqt ishlamagan o‘quvchi guruh qaysi darsda ekanini belgilamaydi

SCHEMA = """
CREATE TABLE IF NOT EXISTS groups(
  id INTEGER PRIMARY KEY, name TEXT NOT NULL, code TEXT NOT NULL UNIQUE,
  active INTEGER NOT NULL DEFAULT 1,
  start INTEGER NOT NULL DEFAULT 1);   -- yangi qo‘shilgan o‘quvchi boshlaydigan dars raqami
CREATE TABLE IF NOT EXISTS students(
  id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL REFERENCES groups(id),
  name TEXT NOT NULL, tg_id INTEGER UNIQUE, active INTEGER NOT NULL DEFAULT 1,
  level INTEGER NOT NULL DEFAULT 0,
  phone TEXT, joined REAL NOT NULL DEFAULT 0, was_tg INTEGER,
  start INTEGER NOT NULL DEFAULT 1, own INTEGER NOT NULL DEFAULT 0, linked REAL);
  -- level 0: ikkala daraja; 1, 2: ustoz belgilagan. start: undan oldingi darslar talab qilinmaydi; own: uni ustoz o‘zi tanlagan; linked: ro‘yxatdagi o‘quvchi Telegramini ulagan vaqt
CREATE TABLE IF NOT EXISTS tests(
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, types TEXT NOT NULL,
  keys TEXT NOT NULL, topics TEXT NOT NULL, created REAL NOT NULL,
  level INTEGER NOT NULL DEFAULT 0,   -- 0: darajasiz; 1, 2: bir nomli darsning darajalari
  body TEXT,                          -- matnli test: matn va savollar (JSON), bot o‘zi ko‘rsatadi
  exam INTEGER NOT NULL DEFAULT 0);   -- 1: milliy sertifikat testi (bir urinish, Rasch, 81% qoidasi yo‘q)
-- test qaysi guruhga ochilgan; due = NULL bo‘lsa muddatsiz
CREATE TABLE IF NOT EXISTS opens(
  test_id INTEGER NOT NULL REFERENCES tests(id) ON DELETE CASCADE,
  group_id INTEGER NOT NULL REFERENCES groups(id),
  due REAL, closed_at REAL, opened REAL, warned REAL, PRIMARY KEY(test_id, group_id));   -- warned: muddat eslatmasi yuborilgan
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
-- ota-ona: havola (code) bosilgach tg_id yoziladi va havola boshqa ishlamaydi
CREATE TABLE IF NOT EXISTS parents(
  id INTEGER PRIMARY KEY, student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
  code TEXT NOT NULL UNIQUE, created REAL NOT NULL, tg_id INTEGER, name TEXT, by_tg INTEGER, UNIQUE(student_id, tg_id));      -- by_tg: havolani olgan admin
-- qo‘shimcha adminlar: havola (code) bosilgach tg_id yoziladi va havola boshqa ishlamaydi. Bosh admin bu yerda emas, .env da
CREATE TABLE IF NOT EXISTS admins(
  id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, created REAL NOT NULL, tg_id INTEGER UNIQUE, name TEXT, joined REAL);
-- ro‘yxatdan o‘ta olmaydigan begonalar: Telegrami yoki raqami bo‘yicha
CREATE TABLE IF NOT EXISTS blocked(id INTEGER PRIMARY KEY, tg_id INTEGER, phone TEXT, name TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


COLS = "id, title, types, keys, topics, created, level, exam, body IS NOT NULL AS body"     # matnning o‘zi faqat body() orqali olinadi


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
                                 ("subs", "first_at", "REAL"), ("attempts", "answers", "TEXT"), ("students", "was_tg", "INTEGER"), ("tests", "body", "TEXT"),
                                 ("groups", "start", "INTEGER NOT NULL DEFAULT 1"), ("students", "start", "INTEGER NOT NULL DEFAULT 1"), ("students", "own", "INTEGER NOT NULL DEFAULT 0"), ("parents", "by_tg", "INTEGER"),
                                 ("students", "linked", "REAL"), ("opens", "opened", "REAL"), ("opens", "warned", "REAL")):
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
        self.x("UPDATE students SET group_id=?, joined=?, start=? WHERE id=?", gid, time.time(), self.start_in(gid, self.student(sid)), sid)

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
        return self.x("INSERT INTO students(group_id,name,tg_id,level,phone,joined,start) VALUES(?,?,?,?,?,?,?)",
                      gid, name, tg, level, phone, time.time(), self.newcomer(gid)).lastrowid

    # ---- yangi o‘quvchi qaysi darsdan boshlaydi: ustoz tanlamaydi, guruh hozir turgan darsdan
    def pace(self, gid, now=None):
        """Guruh hozir turgan dars: faol o‘quvchilar navbatining o‘rtasi. Guruh dars testlarini boshlaganiga bir hafta
        bo‘lmagan bo‘lsa None: birinchi bo‘lib ulangan chaqqon o‘quvchi qolganlarga dars o‘tkazib yubormasin."""
        now, nos = now or time.time(), {t["id"]: n for t in self.lessons() if (n := g.lesson_no(t["title"])) is not None}
        rows = [r for r in self.all("SELECT a.student_id AS s, a.test_id AS t, a.at FROM attempts a JOIN students s ON s.id=a.student_id "
                                    "WHERE s.group_id=? AND s.active=1 AND a.at>=s.joined ORDER BY a.at", gid) if r["t"] in nos]
        if not rows or now - rows[0]["at"] < WARMUP:
            return None
        last, ts = {r["s"]: r["at"] for r in rows}, [t for t in self.lessons() if t["id"] in nos]
        here = [s for s in self.students(gid) if s["tg_id"] or s["id"] in last]
        busy = [s for s in here if max(last.get(s["id"], 0), s["joined"]) > now - IDLE] or [s for s in here if s["id"] in last]
        at = []
        for s in busy:
            mine, lines = [t for t in ts if not t["level"] or s["level"] in (0, t["level"])], {}
            for t in mine:          # har darajaning navbati: birinchi o‘tilmagan dars, hammasi o‘tilgan bo‘lsa oxirgisi
                if t["level"] not in lines or lines[t["level"]][1]:
                    lines[t["level"]] = (nos[t["id"]], self.before(t, s) or self.passed(t, s["id"]))
            if lines:
                at.append(max(n for n, _ in lines.values()))
        return statistics.median_low(at) if at else None

    def newcomer(self, gid) -> int:
        """Guruhga hozir qo‘shilgan o‘quvchi boshlaydigan dars: ustoz belgilagan dars yoki guruh undan o‘tib ketgan bo‘lsa, guruh turgan dars."""
        return max(self.group(gid)["start"], self.pace(gid) or 1)

    def start_in(self, gid, st) -> int:
        """Bor o‘quvchi guruhga qo‘shilganda boshlaydigan darsi: guruh turgan dars, lekin orqaga qaytmaydi."""
        return max(st["start"], self.newcomer(gid))

    def fresh(self, sid) -> bool:
        """Yaqinda dars testi ishlamagan (yangi yoki uzoq tanaffusdan keyin qaytgan) o‘quvchi."""
        return not self.one("SELECT 1 FROM attempts WHERE student_id=? AND at>?", sid, time.time() - 14 * 86400)

    def remove(self, sid):
        """Guruhdan chiqaradi. Natijalari saqlanadi, qaytsa tiklanadi."""
        self.x("UPDATE students SET was_tg=COALESCE(tg_id, was_tg), tg_id=NULL, active=0 WHERE id=?", sid)

    def block(self, s):
        """Begona: shu Telegram va shu raqam qayta ro‘yxatdan o‘tmaydi."""
        self.x("DELETE FROM blocked WHERE tg_id=? OR phone=?", s["tg_id"], s["phone"])
        self.x("INSERT INTO blocked(tg_id,phone,name,at) VALUES(?,?,?,?)", s["tg_id"], s["phone"], s["name"], time.time())

    def is_blocked(self, tg, phone=None) -> bool:
        return bool(self.one("SELECT 1 FROM blocked WHERE tg_id=? OR phone=?", tg, phone))

    def blocked_all(self) -> list:
        return self.all("SELECT * FROM blocked ORDER BY id DESC")

    def restore(self, sid) -> bool:
        """Ustoz «Qaytarish»ni bosdi: o‘quvchi avvalgi guruhiga natijalari bilan qaytadi."""
        s = self.student(sid)
        if not s or s["active"] or not self.group(s["group_id"])["active"]:
            return False
        self.x("DELETE FROM blocked WHERE tg_id=? OR phone=?", s["was_tg"], s["phone"])
        tg = s["was_tg"] if s["was_tg"] and not self.by_tg(s["was_tg"]) else None
        self.x("UPDATE students SET active=1, tg_id=?, linked=? WHERE id=?", tg, time.time(), sid)
        return True

    def former(self, tg, phone):
        """Avval chiqarilgan shu o‘quvchi (Telegrami yoki raqami bo‘yicha), natijasi bori birinchi."""
        return self.one("SELECT s.* FROM students s WHERE active=0 AND tg_id IS NULL AND (was_tg=? OR phone=?) "
                        "ORDER BY EXISTS(SELECT 1 FROM subs WHERE student_id=s.id) DESC, id DESC", tg, phone)

    # ---- ota-onalar
    def parent_code(self, sid, by=None) -> str:
        self.x("DELETE FROM parents WHERE tg_id IS NULL AND created<?", time.time() - 30 * 86400)      # bosilmagan havola 30 kun yashaydi
        code = secrets.token_urlsafe(12)
        self.x("INSERT INTO parents(student_id,code,created,by_tg) VALUES(?,?,?,?)", sid, code, time.time(), by)
        return code

    def link_parent(self, code, tg, name):
        """Havolani shu odamga biriktiradi; ishlatilgan yoki eskirgan bo‘lsa None, aks holda o‘quvchi raqami."""
        p = self.one("SELECT p.* FROM parents p JOIN students s ON s.id=p.student_id WHERE p.code=? AND s.active=1", code)
        if not p or p["tg_id"] not in (None, tg) or p["tg_id"] is None and p["created"] < time.time() - 30 * 86400:
            return None
        if not self.one("SELECT 1 FROM parents WHERE student_id=? AND tg_id=?", p["student_id"], tg):
            self.x("UPDATE parents SET tg_id=?, name=? WHERE id=?", tg, name[:80], p["id"])
        return p["student_id"]

    def parents(self, sid=0) -> list:
        """Ulangan ota-onalar: bitta o‘quvchiniki yoki hammasi."""
        return self.all("SELECT p.* FROM parents p JOIN students s ON s.id=p.student_id WHERE p.tg_id IS NOT NULL AND s.active=1 "
                        "AND (?=0 OR s.id=?) ORDER BY p.id", sid, sid)

    def children(self, tg) -> list:
        return self.all("SELECT s.* FROM students s JOIN parents p ON p.student_id=s.id WHERE p.tg_id=? AND s.active=1 ORDER BY s.name", tg)

    # ---- qo‘shimcha adminlar
    def admin_code(self) -> str:
        self.x("DELETE FROM admins WHERE tg_id IS NULL AND created<?", time.time() - INVITE)
        code = secrets.token_urlsafe(18)
        self.x("INSERT INTO admins(code,created) VALUES(?,?)", code, time.time())
        return code

    def admin_open(self, code) -> bool:
        """Havola hali ishlatilmagan va eskirmaganmi?"""
        return bool(self.one("SELECT 1 FROM admins WHERE code=? AND tg_id IS NULL AND created>?", code, time.time() - INVITE))

    def link_admin(self, code, tg, name) -> bool:
        """Bitta buyruqda: ikki kishi birdan bossa ham faqat bittasi admin bo‘ladi."""
        now = time.time()
        return bool(self.x("UPDATE admins SET tg_id=?, name=?, joined=? WHERE code=? AND tg_id IS NULL AND created>?", tg, name[:80], now, code, now - INVITE).rowcount)

    def is_admin(self, tg) -> bool:
        return bool(self.admin_by_tg(tg))

    def admin_by_tg(self, tg):
        return self.one("SELECT * FROM admins WHERE tg_id=?", tg)

    def admin_row(self, aid):
        return self.one("SELECT * FROM admins WHERE id=? AND tg_id IS NOT NULL", aid)

    def extra_admins(self) -> list:
        return self.all("SELECT * FROM admins WHERE tg_id IS NOT NULL ORDER BY joined")

    def admin_waiting(self) -> int:
        return self.one("SELECT COUNT(*) n FROM admins WHERE tg_id IS NULL AND created>?", time.time() - INVITE)["n"]

    def cancel_admin_codes(self):
        self.x("DELETE FROM admins WHERE tg_id IS NULL")

    def drop_admin(self, aid):
        x = self.admin_row(aid)
        if x:
            self.x("DELETE FROM admins WHERE id=?", aid)
            self.x("DELETE FROM parents WHERE tg_id IS NULL AND by_tg=?", x["tg_id"])      # qo‘lida qolgan ota-ona havolasi bilan natija ko‘rib yurmasin
        return x

    def dump(self) -> bytes:
        """Bazaning to‘liq nusxasi (ishlab turgan paytda ham buzilmagan chiqadi)."""
        c = sqlite3.connect(":memory:")
        try:
            self.c.backup(c)
            return c.serialize()
        finally:
            c.close()

    # ---- testlar
    def add_test(self, title, types, keys, topics, level=0, exam=False, body=None):
        return self.x("INSERT INTO tests(title,types,keys,topics,created,level,exam,body) VALUES(?,?,?,?,?,?,?,?)",
                      title, json.dumps(types), json.dumps(keys, ensure_ascii=False),
                      json.dumps(topics, ensure_ascii=False), time.time(), level, int(exam),
                      json.dumps(body, ensure_ascii=False) if body else None).lastrowid

    def body(self, tid) -> dict:
        return json.loads(self.one("SELECT body FROM tests WHERE id=?", tid)["body"])

    def set_body(self, tid, types, keys, topics, body):
        """Matnli testning yangi nusxasi; topshirilgan javoblar yangi kalitda qayta hisoblanadi."""
        self.x("UPDATE tests SET types=?, keys=?, topics=?, body=? WHERE id=?", *(json.dumps(v, ensure_ascii=False) for v in (types, keys, topics, body)), tid)
        self.recount(tid)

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
        r = self.one(f"SELECT {COLS} FROM tests WHERE id=?", tid)
        return self._test(r) if r else None

    def tests(self):
        return [self._test(r) for r in self.all(f"SELECT {COLS} FROM tests ORDER BY id DESC")]

    def levels(self, tid):
        """Shu darsning barcha darajalari (darajasiz test bo‘lsa, faqat o‘zi)."""
        t = self.test(tid)
        if not t or not t["level"]:
            return [t] if t else []
        return [self._test(r) for r in self.all(f"SELECT {COLS} FROM tests WHERE title=? AND level>0 ORDER BY level", t["title"])]

    @staticmethod
    def before(t, st) -> bool:
        """Dars o‘quvchi boshlaydigan darsdan oldinmi? Unday dars chiqmaydi va talab qilinmaydi."""
        n = g.lesson_no(t["title"])
        return g.section(t) == "d" and n is not None and n < st["start"]

    def applies(self, t, st) -> bool:
        """Test shu o‘quvchigami? Ustoz daraja belgilagan o‘quvchiga faqat o‘sha daraja; boshlaydigan darsidan
        oldingi dars faqat uni ishlab bo‘lgan bo‘lsa hisobga olinadi."""
        return (not t["level"] or st["level"] in (0, t["level"])) and not (self.before(t, st) and not self.sub(t["id"], st["id"]))

    def missing(self, t, st):
        return self.applies(t, st) and not self.sub(t["id"], st["id"])

    @staticmethod
    def _test(r):
        d = dict(r)
        for k in ("types", "keys", "topics"):
            d[k] = json.loads(d[k])
        return d

    # Dars testlari doim ochiq, ular opens jadvaliga bog‘liq emas (eski yozuvlari hisobga olinmaydi).
    def opens(self, gid=0, tid=0):
        """Ustoz ochgan testlar (sertifikat va MS namunasi): guruh yoki test bo‘yicha."""
        return [o for o in self.all("SELECT o.*, t.title, t.level, t.exam, t.body IS NOT NULL AS body FROM opens o JOIN tests t ON t.id=o.test_id "
                                    "WHERE (?=0 OR o.group_id=?) AND (?=0 OR o.test_id=?)", gid, gid, tid, tid) if not g.line(o)]

    def open_(self, tid, gid):
        return next(iter(self.opens(gid, tid)), None)

    def set_open(self, tid, gid, due):
        self.x("INSERT INTO opens(test_id,group_id,due,opened) VALUES(?,?,?,?) ON CONFLICT(test_id,group_id) "
               "DO UPDATE SET due=excluded.due, closed_at=NULL, opened=excluded.opened, warned=NULL", tid, gid, due, time.time())

    def due_now(self, now):
        return [o for o in self.opens() if not o["closed_at"] and o["due"] and o["due"] <= now]

    def fully_closed(self, tid):
        """Test ochilgan barcha guruhlarda yakunlanganmi? (kalitni ko‘rsatish xavfsizmi)"""
        return all(o["closed_at"] for o in self.opens(tid=tid))

    def cancel(self, tid, gid):
        """Testni guruhdan qaytarib oladi (javoblar saqlanadi)."""
        self.x("DELETE FROM opens WHERE test_id=? AND group_id=?", tid, gid)

    def best(self, t, sid):
        """O‘quvchining eng yaxshi natijasi: (javob, foiz) yoki None."""
        s = self.sub(t["id"], sid)
        return (s, g.result(t, s["answers"])) if s else None

    def passed(self, t, sid) -> bool:
        b = self.best(t, sid)
        return bool(b) and bool(t["exam"] or b[1] >= g.need(t))

    def attempts(self, tid, sid):
        return [{**dict(r), "topics": json.loads(r["topics"])}
                for r in self.all("SELECT * FROM attempts WHERE test_id=? AND student_id=? ORDER BY id", tid, sid)]

    def history(self, tid, sid) -> list[int]:
        """Har urinish foizi, birinchisidan oxirgisigacha."""
        return [a["pct"] for a in self.attempts(tid, sid)]

    def lessons(self):
        """Dars testlari, dars va daraja tartibida."""
        return self.always("d")

    def always(self, secs="dm"):
        """Doim ochiq testlar navbat tartibida: darslar, keyin matnlar."""
        return sorted((t for t in self.tests() if g.section(t) in secs), key=lambda t: (
            ("m", g.order(t["title"])[2], t["id"]) if t["body"] else ("d", g.order(t["title"]), t["level"], t["id"])))

    def agenda(self, st, now) -> list[dict]:
        """O‘quvchi hozir ishlay oladigan testlar; again — qayta yuborish ochiladigan vaqt.
        Dars testlari doim ochiq va muddatsiz: har darajaning o‘z navbati bor, undan 81% olinmagan birinchi dars chiqadi.
        Qolganini ustoz guruhga ochadi: navbatsiz, muddatigacha. MS namunasi 81% olinguncha, sertifikat bir marta."""
        out, busy = [], set()
        for t in self.always():
            if g.line(t) in busy or self.before(t, st) or not self.applies(t, st) or self.passed(t, st["id"]):
                continue
            busy.add(g.line(t))
            out.append((t, None))
        for o in sorted(self.opens(st["group_id"]), key=lambda o: (g.order(o["title"]), o["test_id"])):
            t, end = self.test(o["test_id"]), o["due"] or o["closed_at"]    # muddatgacha yuborilib, kechikib yetgan javob ham o‘tadi
            if not (end and end <= now or self.passed(t, st["id"])):
                out.append((t, o["due"]))
        return [{"test_id": t["id"], "title": t["title"], "level": t["level"], "exam": t["exam"], "body": t["body"], "due": due,
                 "again": self.retry_at(t["id"], st["id"]), "pct": b[1] if (b := self.best(t, st["id"])) else None} for t, due in out]

    def locked(self, t, st):
        """Doim ochiq testning navbati kelmagan bo‘lsa, uni to‘sib turgan test; aks holda None."""
        if not g.line(t) or self.before(t, st) or not self.applies(t, st) or self.passed(t, st["id"]):
            return None
        now = next(x for x in self.always() if g.line(x) == g.line(t) and not self.before(x, st) and not self.passed(x, st["id"]))
        return None if now["id"] == t["id"] else now

    def progress(self, st) -> list[tuple[int, int, int]]:
        """Dars testlari bo‘yicha yurgan yo‘li: [(daraja, o‘tgan darslari, hamma darslar)]"""
        ts = [t for t in self.lessons() if self.applies(t, st) and not (self.before(t, st) and not self.passed(t, st["id"]))]
        return [(lv, sum(self.passed(t, st["id"]) for t in ts if t["level"] == lv), sum(t["level"] == lv for t in ts))
                for lv in sorted({t["level"] for t in ts}, key=lambda n: n or 9)]

    def texts(self, st) -> list[tuple[str, int, int]]:
        """Matnlar bo‘yicha yo‘li: [(turi, o‘tgani, hammasi)]"""
        ts = self.always("m")
        return [(w, sum(self.passed(t, st["id"]) for t in ts if g.word(t["title"]) == w), sum(g.word(t["title"]) == w for t in ts))
                for w in dict.fromkeys(g.word(t["title"]) for t in ts)]

    def passed_count(self, tid, gid=0) -> int:
        """Testdan yetarli foiz olgan o‘quvchilar soni."""
        return self.one("SELECT COUNT(DISTINCT s.id) n FROM attempts a JOIN students s ON s.id=a.student_id WHERE a.test_id=? AND a.pct>=? "
                        "AND s.active=1 AND (?=0 OR s.group_id=?)", tid, g.need(self.test(tid)), gid, gid)["n"]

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
