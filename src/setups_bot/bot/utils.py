"""Small helpers shared by handlers."""

from __future__ import annotations

from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, User

from setups_bot.domain.models import Author


def author_of(user: User) -> Author:
    display = f"@{user.username}" if user.username else user.full_name
    return Author(user_id=user.id, display=display)


async def edit_or_send(
    cb: CallbackQuery, text: str, keyboard: InlineKeyboardMarkup | None = None
) -> None:
    """Edit the message the button belongs to; fall back to a new message if it is gone."""
    if isinstance(cb.message, Message):
        try:
            await cb.message.edit_text(text, reply_markup=keyboard)
            return
        except TelegramBadRequest:  # e.g. the message has media or is too old to edit
            pass
        await cb.message.answer(text, reply_markup=keyboard)
    elif cb.from_user and cb.bot:
        await cb.bot.send_message(cb.from_user.id, text, reply_markup=keyboard)
