"""deploy/watch.sh: soxta docker, curl va soat bilan."""
import os
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).parent.parent
TOKEN = "123456789:" + "A" * 35
FAKES = {
    "sudo": 'exec "$@"',
    "sleep": 'echo $(( $(cat $W/clock) + ${1%.*} )) > $W/clock',
    "date": 'if [ "$*" = "+%s" ]; then cat $W/clock; else exec /usr/bin/date "$@"; fi',
    "curl": """in=$(cat); echo "$*" >> $W/args
case "$in" in *getMe*) cat $W/net;; *sendMessage*) n=$(cat $W/net); [ $n = 200 ] && for a in "$@"; do case "$a" in text=*) printf '%s\\n--\\n' "${a#text=}" >> $W/told;; chat_id=*) echo "${a#chat_id=}" >> $W/to;; esac; done; cat $W/net;; esac""",
    "docker": """now=$(cat $W/clock); mode=$(cat $W/mode)
case "$1" in
  inspect) [ $mode = daemon ] || [ $mode = gone ] && exit 1; echo "$(cat $W/status) $(cat $W/rest) $(/usr/bin/date -u -d @$(cat $W/started) +%Y-%m-%dT%H:%M:%S.123456789Z)";;
  ps) [ $mode != daemon ];;
  exec) case $mode in ok) echo "$now $now";; hang) cat $W/alive;; deaf) echo "$now $(cat $W/poll)";; *) exit 1;; esac;;
  logs) cat $W/log;;
  restart|start|compose) echo "$*" >> $W/did; echo $now > $W/started; [ -e $W/heals ] && { echo ok > $W/mode; echo running > $W/status; }; true;;
esac""",
}


class Box:
    def __init__(self, tmp):
        self.w, self.home = tmp / "w", tmp / "dars-bot"
        (self.w / "bin").mkdir(parents=True)
        (self.home / "deploy").mkdir(parents=True)
        shutil.copy(ROOT / "deploy/watch.sh", self.home / "deploy")
        (self.home / ".env").write_text(f"BOT_TOKEN={TOKEN}\nADMIN_IDS=1, 2\nTIMEZONE=Asia/Tashkent\n")
        for n, body in FAKES.items():
            f = self.w / "bin" / n
            f.write_text("#!/bin/bash\n" + body + "\n")
            f.chmod(0o755)
        self.now = 1_800_000_000
        self.set(clock=self.now, mode="ok", status="running", rest=0, started=self.now - 9000, net=200, log="", heals="")

    def set(self, **kw):
        for k, v in kw.items():
            (self.w / k).write_text(f"{v}\n")

    def get(self, k):
        f = self.w / k
        x = f.read_text() if f.exists() else ""
        f.unlink(missing_ok=True)
        return x

    def run(self, after=180):
        """Keyingi tekshiruv; (adminga yozilgani, dockerga berilgan buyruqlar)"""
        self.set(clock=int((self.w / "clock").read_text()) + after)
        r = subprocess.run(["bash", str(self.home / "deploy/watch.sh")], capture_output=True, text=True, timeout=60,
                           env={**os.environ, "W": str(self.w), "WATCH_DIR": str(self.w / "state"), "PATH": f"{self.w}/bin:{os.environ['PATH']}"})
        assert r.returncode == 0 and not r.stderr, r.stderr
        self.now = int((self.w / "clock").read_text())
        args, to = self.get("args"), self.get("to")
        assert TOKEN not in args
        told = self.get("told")
        assert sorted(set(to.split())) == (["1", "2"] if told else [])
        return told[:len(told) // 2], self.get("did").split("\n")[:-1]


@pytest.fixture
def box(tmp_path):
    b = Box(tmp_path)
    for _ in range(3):
        assert b.run() == ("", [])      # sog‘lom bot: jim
    return b


def test_hanging_bot_is_restarted(box):
    box.set(mode="hang", alive=f"{box.now} {box.now}")
    assert box.run() == ("", [])                        # 3 daqiqa: hali erta
    told, did = box.run()
    assert did == ["restart -t 20 dars-bot"] and told.startswith("⚠️ Bot qotib qolgan edi") and "6 daqiqa" in told and "Hozir ishlayapti" in told
    for _ in range(5):
        assert box.run() == ("", [])


def test_deaf_bot_only_when_telegram_is_reachable(box):
    box.set(mode="deaf", poll=box.now, net="000")
    for _ in range(6):
        assert box.run() == ("", [])                    # serverda internet yo‘q: bot aybdor emas, qayta yoqilmaydi
    box.set(net=200)
    told, did = box.run()
    assert did == ["restart -t 20 dars-bot"] and "⚠️" in told


@pytest.mark.parametrize("mode,status,cmd", [("ok", "exited", "start dars-bot"), ("gone", "running", "compose up -d")])
def test_stopped_or_missing_is_started(box, mode, status, cmd):
    box.set(mode=mode, status=status)
    told, did = box.run()
    assert did == [cmd] and "to‘xtab qolgan edi" in told


def test_not_cured(box):
    """Yordam bermasa: bitta ❌, 30 daqiqada bir urinish, 6 soatda bir eslatish, tuzalgach ✅."""
    (box.w / "heals").unlink()
    box.set(mode="hang", alive=f"{box.now} {box.now}", log=f"Traceback\nsqlite3.OperationalError: disk is full bot{TOKEN}\n")
    box.run()
    told, did = box.run()
    assert told.startswith("❌") and "sqlite3.OperationalError: disk is full" in told and "AAAA" not in told and len(did) == 1
    start = box.now
    all_told, tries = [], 0
    while box.now - start < 7 * 3600:
        told, did = box.run()
        all_told += [told] if told else []
        tries += len(did)
    assert len(all_told) == 1 and "❌" in all_told[0] and 10 <= tries <= 14
    box.set(mode="ok", started=box.now)
    assert box.run() == ("", [])                        # endi yondi, hali ishonch yo‘q
    told, _ = box.run()
    assert told.startswith("✅") and "7 soat" in told and box.run() == ("", [])


def test_hangs_again_soon(box):
    """Qayta yoqish vaqtincha yordam berayotgan bo‘lsa, har safar «ishlayapti» deb yozavermaydi."""
    told = []
    for _ in range(4):
        box.set(mode="hang", alive=f"{box.now} {box.now}")
        for _ in range(4):
            told += [x for x in [box.run()[0]] if x]
    assert [t[0] for t in told][:2] == ["⚠", "❌"] and len(told) <= 3


def test_crash_loop_and_docker_down(box):
    box.set(rest=4, log="ModuleNotFoundError: No module named \'x\'")
    told, did = box.run()
    assert "qayta-qayta o‘chyapti" in told and "ModuleNotFoundError" in told and "o‘zi tuzata olmaydi" in told and not did        # Docker o‘zi qayta yoqyapti
    box.set(rest=8)
    assert box.run() == ("", [])
    box.run()
    assert "Docker" not in box.run()[0]
    box.set(mode="daemon")
    box.run(after=30000)
    assert not box.get("did")                           # boshqa dasturlarga tegilmaydi


def test_server_was_off_and_messages_wait(box):
    told, did = box.run(after=4 * 3600)
    assert told.startswith("ℹ️ Server taxminan") and not did and "Hozir ishlayapti" in told
    # xabar ketmasa, keyin boradi
    box.set(mode="hang", alive=f"{box.now} {box.now}", net="000")
    box.run()
    told, did = box.run()
    assert did and not told
    box.set(net=200)
    assert "qotib qolgan edi" in box.run()[0] and box.run() == ("", [])


def test_pause_old_code_and_fresh_start(box):
    (box.home / ".pauza").touch()
    box.set(status="exited")
    assert box.run() == ("", [])
    (box.home / ".pauza").unlink()
    box.set(status="running", mode="old")               # tiriklik belgisi yo‘q eski kod
    assert box.run() == ("", []) and box.run() == ("", [])
    box.set(mode="hang", alive=f"{box.now - 9999} {box.now - 9999}", started=box.now)      # endi yondi, belgi eskisidan qolgan
    assert box.run() == ("", [])


def test_alive_mark(tmp_path, monkeypatch):
    """Bot belgi qo‘yadi: hozirgi vaqt va Telegramdan oxirgi yangilik; boshqa so‘rovlar yangilik hisoblanmaydi."""
    import asyncio
    import time

    from aiogram import Bot
    from aiogram.methods import GetMe, GetUpdates

    from bot import health
    from tests.test_flow import Fake
    monkeypatch.setattr(health, "polled", 0)

    async def go():
        s = Fake()
        s.middleware(health.Polled())
        bot, f = Bot(TOKEN, session=s), tmp_path / "alive"
        t = asyncio.create_task(health.beat(f, 0.01))
        await bot(GetMe())
        await asyncio.sleep(0.05)
        now, polled = map(int, f.read_text().split())
        assert abs(now - time.time()) < 3 and polled == 0
        await bot(GetUpdates())
        await asyncio.sleep(0.05)
        assert int(f.read_text().split()[1]) >= now
        t.cancel()
    asyncio.run(go())
