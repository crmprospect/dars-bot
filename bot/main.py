"""Ishga tushirish: python -m bot.main"""
import asyncio
import html
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import LinkPreviewOptions

from . import admin, config, seed, student
from .app import App
from .db import DB


def dispatcher(app: App) -> Dispatcher:
    dp = Dispatcher(app=app)
    dp.include_routers(student.r, admin.r)
    return dp


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = config.load()
    bot = Bot(cfg.token, default=DefaultBotProperties(
        parse_mode=ParseMode.HTML, link_preview=LinkPreviewOptions(is_disabled=True)))
    app = App(cfg, DB(cfg.data_dir / "dars.db"), bot)
    app.username = (await bot.me()).username
    if not cfg.admins:
        logging.warning("ADMIN_IDS bo‘sh: botga /myid yozing va raqamni .env ga kiriting")
    new = seed.load(app)
    if new:
        for a in cfg.admins:
            await app.send(a, "📚 Yangi testlar tayyor: " + ", ".join(map(html.escape, new)) + ".", reply_markup=app.menu(a))
    app.spawn(app.scheduler())
    await dispatcher(app).start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
