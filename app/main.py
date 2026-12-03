import logging

from aiogram import BaseMiddleware, Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from . import config, db, handlers


class AccessMiddleware(BaseMiddleware):
    """ALLOWED_USER_IDS সেট থাকলে শুধু তারাই ব্যবহার করতে পারবে।"""

    async def __call__(self, handler, event, data):
        if config.ALLOWED_USER_IDS:
            user = data.get("event_from_user")
            if not user or user.id not in config.ALLOWED_USER_IDS:
                return None
        return await handler(event, data)


async def main():
    logging.basicConfig(level=logging.INFO)
    if not config.BOT_TOKEN:
        raise SystemExit("BOT_TOKEN সেট করুন (.env ফাইলে)")
    await db.init()
    bot = Bot(config.BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())
    dp.update.outer_middleware(AccessMiddleware())
    dp.include_router(handlers.router)
    await bot.delete_webhook(drop_pending_updates=False)
    await dp.start_polling(bot)
