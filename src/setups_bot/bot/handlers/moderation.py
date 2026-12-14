"""Owner-side review queue for setups submitted by friends."""

from __future__ import annotations

import logging
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from setups_bot.bot import keyboards as kb
from setups_bot.bot.access import IsOwner
from setups_bot.bot.callbacks import Moderation, ModerationCb
from setups_bot.bot.states import Rejecting
from setups_bot.catalog import Catalog
from setups_bot.db.repository import Repository
from setups_bot.domain import render
from setups_bot.domain.models import Setup, Status
from setups_bot.services.publisher import Publisher

log = logging.getLogger(__name__)


async def _notify(bot: Bot, user_id: int, text: str) -> None:
    try:
        await bot.send_message(user_id, text)
    except TelegramForbiddenError:  # user blocked the bot or never started it
        log.info("cannot notify user", extra={"user": user_id})


async def _pending(repo: Repository, pk: int, cb: CallbackQuery) -> Setup | None:
    setup = await repo.get(pk)
    if setup is None or setup.status is not Status.PENDING:
        await cb.answer("Цей сетап вже оброблено.", show_alert=True)
        return None
    return setup


async def cmd_queue(message: Message, repo: Repository, catalog: Catalog) -> None:
    pending = await repo.list_by_status(Status.PENDING)
    if not pending:
        await message.answer("Черга порожня 🎉")
        return
    items = [
        (s.pk, f"#{s.pk} {s.agent}·{s.map}·{s.site} — {s.title[:30]} ({s.author.display})")
        for s in pending
        if s.pk is not None
    ]
    await message.answer(f"На перевірці: <b>{len(items)}</b>", reply_markup=kb.queue(items))


async def on_show(
    cb: CallbackQuery, callback_data: ModerationCb, repo: Repository, publisher: Publisher
) -> None:
    setup = await _pending(repo, callback_data.pk, cb)
    if setup is None:
        return
    await cb.answer()
    await publisher.send_preview(
        cb.from_user.id,
        setup,
        f"Сетап #{setup.pk} від {setup.author.display}",
        kb.moderation(callback_data.pk),
    )


async def on_approve(
    cb: CallbackQuery, callback_data: ModerationCb, repo: Repository, publisher: Publisher, bot: Bot
) -> None:
    setup = await _pending(repo, callback_data.pk, cb)
    if setup is None:
        return
    await cb.answer("Публікую…")
    published = await publisher.publish(setup)
    assert published.message_ids
    link = render.message_link(publisher.group_id, published.thread_id, published.message_ids[0])
    if isinstance(cb.message, Message):
        await cb.message.edit_text(f'✅ Опубліковано: <a href="{link}">{published.code}</a>')
    await _notify(
        bot,
        setup.author.user_id,
        f'✅ Твій сетап опубліковано: <a href="{link}">{published.code}</a>',
    )


async def on_reject(
    cb: CallbackQuery, callback_data: ModerationCb, repo: Repository, state: FSMContext
) -> None:
    if await _pending(repo, callback_data.pk, cb) is None:
        return
    await state.set_state(Rejecting.reason)
    await state.update_data(reject_pk=callback_data.pk)
    await cb.answer()
    if isinstance(cb.message, Message):
        await cb.message.answer("Напиши причину відхилення (автор її побачить) або /skip.")


async def on_reject_reason(message: Message, state: FSMContext, repo: Repository, bot: Bot) -> None:
    pk = (await state.get_data()).get("reject_pk")
    await state.clear()
    setup = await repo.get(int(pk)) if pk is not None else None
    if setup is None or setup.status is not Status.PENDING:
        await message.answer("Цей сетап вже оброблено.")
        return
    reason = None if message.text == "/skip" else (message.text or "").strip()[:500]
    await repo.update(setup.with_(status=Status.REJECTED, reject_reason=reason))
    await message.answer(f"❌ Сетап #{setup.pk} відхилено.")
    text = f"❌ Твій сетап «{escape(setup.title)}» не пройшов перевірку."
    if reason:
        text += f"\nПричина: {escape(reason)}"
    await _notify(bot, setup.author.user_id, text)


def build_router() -> Router:
    router = Router(name="moderation")
    router.message.filter(F.chat.type == "private", IsOwner())
    router.callback_query.filter(IsOwner())
    router.message.register(cmd_queue, Command("queue"))
    router.callback_query.register(on_show, ModerationCb.filter(F.action == Moderation.SHOW))
    router.callback_query.register(on_approve, ModerationCb.filter(F.action == Moderation.APPROVE))
    router.callback_query.register(on_reject, ModerationCb.filter(F.action == Moderation.REJECT))
    router.message.register(on_reject_reason, Rejecting.reason, F.text)
    return router
