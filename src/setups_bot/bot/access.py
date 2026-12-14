"""Access control: the owner moderates; members of the group may submit and search."""

from __future__ import annotations

import logging
import time

from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Filter
from aiogram.types import CallbackQuery, ChatMemberRestricted, Message, TelegramObject

log = logging.getLogger(__name__)

_MEMBER_STATUSES = {
    ChatMemberStatus.CREATOR,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.MEMBER,
}


class AccessPolicy:
    """Membership is checked against the group and cached to avoid an API call per update."""

    def __init__(self, bot: Bot, *, owner_id: int, group_id: int, ttl: float = 600) -> None:
        self._bot = bot
        self.owner_id = owner_id
        self.group_id = group_id
        self._ttl = ttl
        self._cache: dict[int, tuple[bool, float]] = {}

    def is_owner(self, user_id: int) -> bool:
        return user_id == self.owner_id

    async def is_member(self, user_id: int) -> bool:
        if self.is_owner(user_id):
            return True
        cached = self._cache.get(user_id)
        now = time.monotonic()
        if cached and now - cached[1] < self._ttl:
            return cached[0]
        try:
            member = await self._bot.get_chat_member(self.group_id, user_id)
            allowed = member.status in _MEMBER_STATUSES or (
                isinstance(member, ChatMemberRestricted) and member.is_member
            )
        except TelegramAPIError as exc:
            log.warning("membership check failed", extra={"user": user_id, "err": str(exc)})
            allowed = False
        self._cache[user_id] = (allowed, now)
        return allowed


def _user_id(event: TelegramObject) -> int | None:
    if isinstance(event, Message | CallbackQuery) and event.from_user:
        return event.from_user.id
    return None


class IsOwner(Filter):
    async def __call__(self, event: TelegramObject, access: AccessPolicy) -> bool:
        uid = _user_id(event)
        return uid is not None and access.is_owner(uid)


class IsMember(Filter):
    async def __call__(self, event: TelegramObject, access: AccessPolicy) -> bool:
        uid = _user_id(event)
        return uid is not None and await access.is_member(uid)
