"""Commands available to every group member: help, search, problem reports."""

from __future__ import annotations

from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import BotCommand, Message

from setups_bot.bot.access import AccessPolicy, IsMember
from setups_bot.bot.utils import author_of
from setups_bot.catalog import Catalog
from setups_bot.db.repository import Repository
from setups_bot.domain import render
from setups_bot.domain.ids import normalize_code
from setups_bot.domain.models import VISIBLE_STATUSES, Status
from setups_bot.domain.search import parse_query, search

MAX_RESULTS = 25

MEMBER_COMMANDS = [
    BotCommand(command="new", description="Додати сетап"),
    BotCommand(command="find", description="Пошук: /find kj asc b retake"),
    BotCommand(command="broken", description="Повідомити, що сетап не працює"),
    BotCommand(command="cancel", description="Скасувати поточну дію"),
    BotCommand(command="help", description="Довідка"),
]
OWNER_COMMANDS = [
    *MEMBER_COMMANDS,
    BotCommand(command="queue", description="Черга на перевірку"),
    BotCommand(command="edit", description="Редагувати сетап"),
    BotCommand(command="outdated", description="Позначити неактуальним"),
    BotCommand(command="restore", description="Повернути в актуальні"),
    BotCommand(command="delete", description="Видалити сетап"),
    BotCommand(command="reindex", description="Перебудувати індекси"),
    BotCommand(command="backup", description="Бекап зараз"),
]

HELP = (
    "🤖 <b>Бот сетапів</b>\n\n"
    "/new — додати сетап (агент → карта → медіа → опис → теги)\n"
    "/find — пошук, напр. <code>/find kj asc b retake</code>\n"
    "/broken <code>ID</code> — сетап не працює після патчу\n"
    "/cancel — скасувати поточну дію\n\n"
    "Сетапи друзів публікуються після перевірки."
)


async def cmd_help(message: Message, access: AccessPolicy) -> None:
    if message.from_user and not await access.is_member(message.from_user.id):
        await message.answer("Цей бот працює лише для учасників приватної групи.")
        return
    await message.answer(HELP)


async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Скасовано.")


async def cmd_find(
    message: Message,
    command: CommandObject,
    repo: Repository,
    catalog: Catalog,
    access: AccessPolicy,
) -> None:
    query = parse_query(command.args or "", catalog)
    if query.is_empty:
        await message.answer("Приклад: <code>/find kj asc b retake turret</code>")
        return
    found = search(await repo.list_by_status(*VISIBLE_STATUSES), query)
    lines = []
    for s in found[:MAX_RESULTS]:
        assert s.message_ids
        link = render.message_link(access.group_id, s.thread_id, s.message_ids[0])
        mark = "⚠️ " if s.status is Status.OUTDATED else ""
        lines.append(f'{mark}<a href="{link}">{s.code}</a> — {escape(s.title)}')
    header = f"🔎 Знайдено: <b>{len(found)}</b>"
    if len(found) > MAX_RESULTS:
        header += f" (показано {MAX_RESULTS}, уточни запит)"
    if query.unknown:
        header += f"\n<i>Не розпізнано: {escape(' '.join(query.unknown))}</i>"
    await message.answer("\n".join([header, *lines]))


async def cmd_broken(
    message: Message, command: CommandObject, repo: Repository, access: AccessPolicy, bot: Bot
) -> None:
    code = normalize_code(command.args or "")
    setup = await repo.get_by_code(code) if code else None
    if setup is None or message.from_user is None:
        await message.answer("Використання: <code>/broken KJ-ASC-B-03</code>")
        return
    reporter = author_of(message.from_user)
    await bot.send_message(
        access.owner_id,
        f"🛠 {escape(reporter.display)} пише, що <b>{setup.code}</b> не працює.\n"
        f"Позначити: <code>/outdated {setup.code}</code>",
    )
    await message.answer("Дякую! Передав власнику.")


def build_router() -> Router:
    router = Router(name="common")
    router.message.filter(F.chat.type == "private")
    router.message.register(cmd_help, CommandStart())
    router.message.register(cmd_help, Command("help"))
    router.message.register(cmd_cancel, Command("cancel"))
    router.message.register(cmd_find, Command("find"), IsMember())
    router.message.register(cmd_broken, Command("broken"), IsMember())
    return router
