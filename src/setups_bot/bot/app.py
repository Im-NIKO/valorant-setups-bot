"""Composition root: wires routers, middlewares and dependencies into the dispatcher."""

from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    ErrorEvent,
)

from setups_bot.bot.access import AccessPolicy
from setups_bot.bot.handlers import common, manage, moderation, wizard
from setups_bot.bot.middlewares.album import AlbumMiddleware
from setups_bot.catalog import Catalog
from setups_bot.config import Settings
from setups_bot.db.repository import Repository
from setups_bot.domain.validation import ValidationError
from setups_bot.services.publisher import Publisher, PublishError

log = logging.getLogger(__name__)


def build_dispatcher(
    *, bot: Bot, settings: Settings, repo: Repository, catalog: Catalog
) -> Dispatcher:
    access = AccessPolicy(bot, owner_id=settings.owner_id, group_id=settings.group_id)
    publisher = Publisher(
        bot, repo, catalog, group_id=settings.group_id, owner_id=settings.owner_id
    )

    # Wizard state lives in memory: a restart mid-wizard just means starting /new again.
    # Persisted data (setups, topics, counters) is in SQLite and survives restarts.
    dp = Dispatcher(
        storage=MemoryStorage(),
        settings=settings,
        repo=repo,
        catalog=catalog,
        access=access,
        publisher=publisher,
    )
    dp.message.outer_middleware(AlbumMiddleware())
    # Order matters: /cancel in `common` must win over the wizard's free-text handlers.
    dp.include_routers(
        common.build_router(),
        manage.build_router(),
        moderation.build_router(),
        wizard.build_router(),
    )
    dp.errors.register(on_error)
    return dp


async def on_error(event: ErrorEvent) -> bool:
    exc = event.exception
    expected = isinstance(exc, ValidationError | PublishError)
    if not expected:
        log.exception("unhandled error", exc_info=exc)

    text = f"⚠️ {exc}" if expected else "⚠️ Щось пішло не так. Деталі в логах."
    update = event.update
    try:
        if update.message:
            await update.message.answer(text)
        elif update.callback_query:
            await update.callback_query.answer(text[:200], show_alert=True)
    except TelegramAPIError:
        # Reporting the error failed too (flood control, blocked bot, deleted message):
        # log it and stop here, so the error handler never raises its own error.
        log.warning("could not report the error to the user")
    return True


async def register_commands(bot: Bot, owner_id: int) -> None:
    # Commands work only in private chat, so show the menu only there.
    await bot.set_my_commands(common.MEMBER_COMMANDS, scope=BotCommandScopeAllPrivateChats())
    try:
        await bot.set_my_commands(
            common.OWNER_COMMANDS, scope=BotCommandScopeChat(chat_id=owner_id)
        )
    except TelegramBadRequest as exc:
        # Owner hasn't pressed Start in the bot's chat yet, or OWNER_ID is wrong.
        log.warning(
            "owner commands not set; press Start in the bot chat",
            extra={"err": exc.message},
        )
