"""Ishga tushirish: python -m bot.main"""
import asyncio
import html
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import ErrorEvent, LinkPreviewOptions

from . import admin, admins, config, health, joins, matn, panel, parents, seed, student
from .app import App
from .db import DB


async def on_error(ev: ErrorEvent, app: App):
    logging.error("xato", exc_info=ev.exception)
    src = ev.update.message or ev.update.callback_query
    if src:
        text = "⚠️ Xatolik yuz berdi, qayta urinib ko‘ring."
        if app.is_admin(src.from_user.id):
            text += f"\nTafsilot: {html.escape(type(ev.exception).__name__)}: {html.escape(str(ev.exception)[:300])}"
        await app.send(src.from_user.id, text)


def dispatcher(app: App) -> Dispatcher:
    dp = Dispatcher(app=app)
    dp.update.outer_middleware(health.Timing())
    dp.errors.register(on_error)
    dp.include_routers(admins.r, joins.r, parents.r, parents.own, matn.r, student.r, admin.r)
    return dp


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("aiogram.dispatcher").addHandler(health.PollLog())
    cfg = config.load()
    bot = Bot(cfg.token, default=DefaultBotProperties(
        parse_mode=ParseMode.HTML, link_preview=LinkPreviewOptions(is_disabled=True)))
    app = App(cfg, DB(cfg.data_dir / "dars.db"), bot)
    bot.session.middleware(health.Polled())
    app.username = (await bot.me()).username
    if not cfg.admins:
        logging.warning("ADMIN_IDS bo‘sh: botga /myid yozing va raqamni .env ga kiriting")
    new = seed.load(app)
    if new:
        for a in app.admins():
            await app.send(a, "📚 Yangi testlar tayyor: " + html.escape(seed.short(new)) + ". Dars testlari navbati yetgan o‘quvchilarga o‘zi ochiladi, qolganini «📝 Testlar» bo‘limida siz ochasiz.", reply_markup=app.menu(a))
    app.spawn(health.beat(cfg.data_dir / "alive"))
    app.spawn(app.scheduler())
    app.spawn(panel.start(app))
    await dispatcher(app).start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
