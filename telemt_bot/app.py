import logging

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.fsm.storage.memory import MemoryStorage

from . import config
from .api import close_http_session
from .handlers import register_handlers


def create_bot() -> Bot:
    session = AiohttpSession(timeout=60, proxy=config.PROXY_URL or None)
    return Bot(token=config.BOT_TOKEN, session=session)


def create_dispatcher() -> Dispatcher:
    dispatcher = Dispatcher(storage=MemoryStorage())
    register_handlers(dispatcher)
    return dispatcher


bot = create_bot()
dp = create_dispatcher()


async def main():
    logging.info("🚀 Telemt Bot started (Inline cancel only)")
    logging.info(f"📋 Admin IDs: {config.ADMIN_IDS}")
    logging.info(f"🌐 API Base: {config.TELEMT_API_BASE}")

    try:
        await dp.start_polling(bot)
    finally:
        logging.info("🧹 Cleaning up...")
        await close_http_session()
        await bot.session.close()
        logging.info("✅ Shutdown complete")
