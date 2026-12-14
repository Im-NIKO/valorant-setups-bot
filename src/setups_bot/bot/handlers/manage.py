"""Owner maintenance commands: status changes, deletion, reindex, backups, group bootstrap."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message

from setups_bot.bot import keyboards as kb
from setups_bot.bot.access import AccessPolicy, IsOwner
from setups_bot.bot.callbacks import DeleteCb
from setups_bot.bot.utils import edit_or_send
from setups_bot.config import Settings
from setups_bot.db.repository import Repository
from setups_bot.domain.ids import normalize_code
from setups_bot.domain.models import Setup, Status
from setups_bot.services.background import send_backup
from setups_bot.services.publisher import Publisher


async def _resolve(message: Message, command: CommandObject, repo: Repository) -> Setup | None:
    code = normalize_code(command.args or "")
    setup = await repo.get_by_code(code) if code else None
    if setup is None or not setup.is_visible:
        await message.answer(
            f"Сетап не знайдено. Використання: <code>/{command.command} KJ-ASC-B-03</code>"
        )
        return None
    return setup


async def cmd_setup(message: Message, publisher: Publisher, settings: Settings) -> None:
    if message.chat.id != settings.group_id:
        await message.answer(f"GROUP_ID у конфігу не збігається з цим чатом ({message.chat.id}).")
        return
    if not message.chat.is_forum:
        await message.answer("Спочатку увімкни «Теми» (Topics) у налаштуваннях групи.")
        return
    created = await publisher.setup_group(lock_map_topics=settings.lock_map_topics)
    await message.answer(
        "✅ Структура готова."
        + (f"\nСтворено: {', '.join(created)}" if created else "\nНічого нового.")
    )


async def cmd_id(message: Message) -> None:
    """Helper for initial configuration: shows chat and topic IDs."""
    await message.answer(
        f"chat_id: <code>{message.chat.id}</code>\n"
        f"thread_id: <code>{message.message_thread_id}</code>\n"
        f"your user_id: <code>{message.from_user.id if message.from_user else '?'}</code>"
    )


async def cmd_status(
    message: Message, command: CommandObject, repo: Repository, publisher: Publisher
) -> None:
    setup = await _resolve(message, command, repo)
    if setup is None:
        return
    status = Status.OUTDATED if command.command == "outdated" else Status.PUBLISHED
    await publisher.update(setup.with_(status=status))
    label = "позначено неактуальним ⚠️" if status is Status.OUTDATED else "знову актуальний ✅"
    await message.answer(f"<b>{setup.code}</b> {label}")


async def cmd_delete(message: Message, command: CommandObject, repo: Repository) -> None:
    setup = await _resolve(message, command, repo)
    if setup is None or setup.pk is None:
        return
    await message.answer(
        f"Видалити <b>{setup.code}</b> з групи назавжди? Номер не буде використано повторно.",
        reply_markup=kb.delete_confirm(setup.pk),
    )


async def on_delete(
    cb: CallbackQuery, callback_data: DeleteCb, repo: Repository, publisher: Publisher
) -> None:
    await cb.answer()
    if not callback_data.confirm:
        await edit_or_send(cb, "Скасовано.")
        return
    setup = await repo.get(callback_data.pk)
    if setup is None:
        await edit_or_send(cb, "Вже видалено.")
        return
    await publisher.delete(setup)
    await edit_or_send(cb, f"🗑 <b>{setup.code}</b> видалено.")


async def cmd_reindex(message: Message, publisher: Publisher) -> None:
    count = await publisher.rebuild_all_indexes()
    await message.answer(f"🔄 Перевірено індексів: {count}")


async def cmd_backup(message: Message, bot: Bot, repo: Repository, access: AccessPolicy) -> None:
    await send_backup(bot, repo, access.owner_id)


def build_router() -> Router:
    router = Router(name="manage")
    router.message.filter(IsOwner())
    router.callback_query.filter(IsOwner())
    router.message.register(cmd_setup, Command("setup"), F.chat.type == "supergroup")
    router.message.register(cmd_id, Command("id"))
    router.message.register(cmd_status, Command("outdated", "restore"), F.chat.type == "private")
    router.message.register(cmd_delete, Command("delete"), F.chat.type == "private")
    router.callback_query.register(on_delete, DeleteCb.filter())
    router.message.register(cmd_reindex, Command("reindex"), F.chat.type == "private")
    router.message.register(cmd_backup, Command("backup"), F.chat.type == "private")
    return router
