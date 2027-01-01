"""Bot tirikligi belgisi (data/alive, deploy/watch.sh o‘qiydi) va /holat: javob nega sekin ekanini ko‘rsatadi (Telegram aloqasi, kutilish, server yuklamasi)."""
import asyncio
import logging
import os
import re
import time
from collections import deque

from aiogram import BaseMiddleware
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.methods import GetUpdates

START = time.time()
waits = deque(maxlen=30)        # xabar yuborilganidan bot olguncha o‘tgan soniya
works = deque(maxlen=30)        # bot ichida ishlangan soniya
fails = deque(maxlen=200)       # Telegramdan yangilik olishdagi uzilishlar: (vaqt, matn)


polled = 0                      # Telegramdan oxirgi marta yangilik olingan vaqt; 0: yongandan beri hali olinmagan


class Polled(BaseRequestMiddleware):
    async def __call__(self, make_request, bot, method):
        global polled
        res = await make_request(bot, method)
        if isinstance(method, GetUpdates):
            polled = time.time()
        return res


async def beat(path, every=20):
    """«hozir oxirgi_yangilik»: bot qotib qolsa, yangilanmay qoladi."""
    while True:
        try:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(f"{int(time.time())} {int(polled)}\n")
            tmp.replace(path)
        except OSError as ex:
            logging.getLogger("dars").warning("tiriklik belgisi yozilmadi: %s", ex)
        await asyncio.sleep(every)


class Timing(BaseMiddleware):
    async def __call__(self, handler, event, data):
        t = time.time()
        if event.message and t - START > 60:    # yangi yonganda yig‘ilib qolgan xabarlar hisobga kirmaydi
            waits.append(max(0, t - event.message.date.timestamp()))
        try:
            return await handler(event, data)
        finally:
            works.append(time.time() - t)


class PollLog(logging.Handler):
    def emit(self, rec):
        if rec.levelno >= logging.WARNING and "fetch updates" in rec.getMessage():
            fails.append((time.time(), rec.getMessage()))


def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


async def text(bot) -> str:
    ping = []
    for _ in range(4):
        t = time.time()
        await bot.get_me()
        ping.append(time.time() - t)
    mem = {k: int(v) // 1024 for k, v in re.findall(r"(\w+):\s+(\d+) kB", _read("/proc/meminfo"))}
    load = _read("/proc/loadavg").split()[:3]
    hour = [m for ts, m in fails if ts > time.time() - 3600]
    clash = sum("Conflict" in m for m in hour)
    avg = lambda x: f"{sum(x) / len(x):.1f}" if x else "–"  # noqa: E731
    return (
        "🩺 <b>Bot holati</b>\n"
        f"Telegram bilan aloqa: {ping[0]:.2f} / {sorted(ping[1:])[1]:.2f} s\n"
        f"Xabarni kutish: o‘rtacha {avg(waits)} s, eng ko‘pi {max(waits, default=0):.0f} s ({len(waits)} ta)\n"
        f"Bot ichida ishlash: o‘rtacha {avg(works)} s, eng ko‘pi {max(works, default=0):.1f} s\n"
        f"Uzilishlar (1 soat): {len(hour)}, shundan ikki nusxa to‘qnashuvi: {clash}\n"
        f"Server yuklamasi: {' / '.join(load)} ({os.cpu_count()} yadro)\n"
        f"Bo‘sh xotira: {mem.get('MemAvailable', 0)} / {mem.get('MemTotal', 0)} MB, "
        f"swap band: {mem.get('SwapTotal', 0) - mem.get('SwapFree', 0)} MB\n"
        f"Bot yonganiga: {(time.time() - START) / 60:.0f} daqiqa")
