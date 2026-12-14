"""Entry point: `python -m setups_bot`."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import LinkPreviewOptions

from setups_bot import __version__
from setups_bot.bot.app import build_dispatcher, register_commands
from setups_bot.bot.middlewares.retry import RetryAfterMiddleware
from setups_bot.catalog import Catalog
from setups_bot.config import Settings
from setups_bot.db.repository import Repository
from setups_bot.logging_setup import setup_logging
from setups_bot.services.background import heartbeat, nightly_backups

log = logging.getLogger("setups_bot")


async def run() -> None:
    settings = Settings()  # values come from the environment
    setup_logging(settings.log_level, settings.log_format)
    catalog = Catalog.load(settings.catalog_path)
    repo = await Repository.open(settings.db_path)

    bot = Bot(
        settings.bot_token.get_secret_value(),
        default=DefaultBotProperties(
            parse_mode=ParseMode.HTML,
            link_preview=LinkPreviewOptions(is_disabled=True),
        ),
    )
    bot.session.middleware(RetryAfterMiddleware())
    dp = build_dispatcher(bot=bot, settings=settings, repo=repo, catalog=catalog)

    tasks = [
        asyncio.create_task(heartbeat(settings.heartbeat_path, settings.heartbeat_interval)),
        asyncio.create_task(
            nightly_backups(bot, repo, settings.owner_id, settings.backup_hour, settings.timezone)
        ),
    ]
    try:
        me = await bot.get_me()  # fails fast on a wrong token
        log.info(
            "starting",
            extra={"version": __version__, "bot": me.username, "agents": len(catalog.agents)},
        )
        await register_commands(bot, settings.owner_id)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        for task in tasks:
            task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.gather(*tasks)
        await repo.close()
        await bot.session.close()
        log.info("stopped")


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
