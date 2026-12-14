"""Unit tests for bot-layer pieces that do not need Telegram: draft, keyboards, album, access."""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock
from zoneinfo import ZoneInfo

import pytest
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import GetChatMember
from aiogram.types import InlineKeyboardMarkup

from setups_bot.bot import keyboards as kb
from setups_bot.bot.access import AccessPolicy
from setups_bot.bot.draft import Draft
from setups_bot.bot.middlewares.album import AlbumMiddleware
from setups_bot.catalog import Catalog
from setups_bot.domain.models import Author, MediaKind
from setups_bot.domain.validation import MAX_MEDIA
from setups_bot.services.background import seconds_until


def _all_callback_data(markup: InlineKeyboardMarkup) -> list[str]:
    return [b.callback_data or "" for row in markup.inline_keyboard for b in row]


# ---- draft -----------------------------------------------------------------------------------


def test_draft_roundtrips_through_fsm_storage() -> None:
    draft = Draft(agent="KJ", map="ASC", site="B", side="defense", purposes=["retake"])
    draft.add_media(MediaKind.PHOTO, "p1")
    restored = Draft.load(draft.dump())
    assert restored == draft
    setup = restored.to_setup(Author(1, "@me"))
    assert setup.media[0].kind is MediaKind.PHOTO and setup.purposes == ("retake",)


def test_draft_media_limit_and_toggle() -> None:
    draft = Draft()
    assert all(draft.add_media(MediaKind.PHOTO, str(i)) for i in range(MAX_MEDIA))
    assert not draft.add_media(MediaKind.PHOTO, "overflow")
    draft.toggle(draft.utility, "turret")
    draft.toggle(draft.utility, "turret")
    assert draft.utility == []


# ---- keyboards -------------------------------------------------------------------------------


def test_every_callback_fits_telegram_limit(catalog: Catalog) -> None:
    """Telegram rejects callback_data longer than 64 bytes."""
    markups = [kb.agents(catalog), kb.maps(catalog), kb.moderation(10**9), kb.delete_confirm(10**9)]
    for agent in catalog.agents:
        for game_map in catalog.maps:
            markups.append(kb.tags(catalog, Draft(agent=agent.code, map=game_map.code)))
    for markup in markups:
        for data in _all_callback_data(markup):
            assert len(data.encode()) <= 64, data


def test_tag_keyboard_marks_selection_and_hides_site_when_editing(catalog: Catalog) -> None:
    draft = Draft(agent="KJ", map="HVN", site="C", side="attack", utility=["turret"])
    texts = [b.text for row in kb.tags(catalog, draft).inline_keyboard for b in row]
    assert "✅ C" in texts and "✅ turret" in texts and "✅ ⚔️ Атака" in texts

    draft.edit_pk = 5
    data = _all_callback_data(kb.tags(catalog, draft))
    assert not any(d.startswith("tg:s:") for d in data)


def test_confirm_keyboard_depends_on_role(catalog: Catalog) -> None:
    assert "wz:pb" in _all_callback_data(kb.confirm(is_owner=True, is_edit=False))
    assert "wz:sb" in _all_callback_data(kb.confirm(is_owner=False, is_edit=False))
    assert "wz:sv" in _all_callback_data(kb.confirm(is_owner=True, is_edit=True))


# ---- album middleware ------------------------------------------------------------------------


def _msg(message_id: int, group: str | None) -> Any:
    from aiogram.types import Message

    msg = MagicMock(spec=Message)
    msg.message_id = message_id
    msg.media_group_id = group
    return msg


async def test_album_middleware_merges_media_group() -> None:
    middleware = AlbumMiddleware(latency=0.05)
    calls: list[dict[str, Any]] = []

    async def handler(event: Any, data: dict[str, Any]) -> None:
        calls.append(data)

    await asyncio.gather(*(middleware(handler, _msg(i, "g1"), {}) for i in (3, 1, 2)))
    assert len(calls) == 1
    assert [m.message_id for m in calls[0]["album"]] == [1, 2, 3]


async def test_album_middleware_passes_single_messages() -> None:
    middleware = AlbumMiddleware(latency=0.05)
    handler = AsyncMock()
    await middleware(handler, _msg(1, None), {})
    handler.assert_awaited_once()
    assert "album" not in handler.await_args.args[1]


# ---- access ----------------------------------------------------------------------------------


async def test_access_policy_checks_membership_and_caches() -> None:
    bot = MagicMock()
    bot.get_chat_member = AsyncMock(return_value=MagicMock(status=ChatMemberStatus.MEMBER))
    access = AccessPolicy(bot, owner_id=1, group_id=-100)
    assert await access.is_member(1)  # owner: no API call
    assert await access.is_member(2)
    assert await access.is_member(2)
    assert bot.get_chat_member.await_count == 1


async def test_access_policy_denies_on_left_or_error() -> None:
    bot = MagicMock()
    bot.get_chat_member = AsyncMock(return_value=MagicMock(status=ChatMemberStatus.LEFT))
    access = AccessPolicy(bot, owner_id=1, group_id=-100)
    assert not await access.is_member(3)

    bot.get_chat_member = AsyncMock(
        side_effect=TelegramBadRequest(GetChatMember(chat_id=-100, user_id=4), "user not found")
    )
    assert not await access.is_member(4)


# ---- scheduling ------------------------------------------------------------------------------


@pytest.mark.parametrize(("now_hour", "expected_hours"), [(2, 2), (4, 24), (5, 23)])
def test_seconds_until_next_backup(now_hour: int, expected_hours: int) -> None:
    tz = ZoneInfo("Europe/Kyiv")
    now = datetime(2026, 12, 14, now_hour, 0, tzinfo=tz)
    assert seconds_until(4, tz, now) == expected_hours * 3600
