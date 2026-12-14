"""Publisher tests against a fake Bot that records calls and hands out message ids."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import EditMessageText

from setups_bot.catalog import Catalog
from setups_bot.db.repository import Repository
from setups_bot.domain.models import Media, MediaKind, Setup, Status
from setups_bot.services.publisher import (
    INFO_TOPIC,
    NEW_TOPIC,
    Publisher,
    PublishError,
    map_topic_key,
)
from tests.conftest import FRIEND, OWNER_ID

GROUP_ID = -1001234567890


class FakeBot:
    """Just enough of aiogram.Bot for the publisher."""

    def __init__(self) -> None:
        self._ids = itertools.count(1000)
        self._threads = itertools.count(10)
        self.sent: list[tuple[str, dict[str, Any]]] = []

        def message(*_: Any, **kwargs: Any) -> MagicMock:
            return MagicMock(message_id=next(self._ids))

        async def send_message(chat_id: int, text: str, **kw: Any) -> MagicMock:
            self.sent.append(("message", {"chat_id": chat_id, "text": text, **kw}))
            return message()

        async def send_media_group(chat_id: int, media: list[Any], **kw: Any) -> list[MagicMock]:
            self.sent.append(("album", {"chat_id": chat_id, "media": media, **kw}))
            return [message() for _ in media]

        async def send_photo(chat_id: int, photo: str, **kw: Any) -> MagicMock:
            self.sent.append(("photo", {"chat_id": chat_id, "photo": photo, **kw}))
            return message()

        async def create_forum_topic(chat_id: int, name: str, **kw: Any) -> MagicMock:
            return MagicMock(message_thread_id=next(self._threads))

        self.send_message = AsyncMock(side_effect=send_message)
        self.send_media_group = AsyncMock(side_effect=send_media_group)
        self.send_photo = AsyncMock(side_effect=send_photo)
        self.send_video = AsyncMock(side_effect=send_photo)
        self.create_forum_topic = AsyncMock(side_effect=create_forum_topic)
        self.close_forum_topic = AsyncMock()
        self.pin_chat_message = AsyncMock()
        self.edit_message_text = AsyncMock()
        self.edit_message_caption = AsyncMock()
        self.delete_messages = AsyncMock()


@pytest.fixture
async def publisher(repo: Repository, catalog: Catalog) -> Publisher:
    pub = Publisher(FakeBot(), repo, catalog, group_id=GROUP_ID, owner_id=OWNER_ID)  # type: ignore[arg-type]
    await pub.setup_group(lock_map_topics=True)
    return pub


def _bot(pub: Publisher) -> FakeBot:
    assert isinstance(pub.bot, FakeBot)
    return pub.bot


async def test_setup_group_is_idempotent(publisher: Publisher, catalog: Catalog) -> None:
    bot = _bot(publisher)
    topics_after_first = bot.create_forum_topic.await_count
    assert topics_after_first == len(catalog.maps) + 2
    assert await publisher.repo.get_topic(INFO_TOPIC) is not None
    assert bot.close_forum_topic.await_count == topics_after_first  # everything locked

    assert await publisher.setup_group(lock_map_topics=True) == []
    assert bot.create_forum_topic.await_count == topics_after_first


async def test_publish_posts_album_index_and_announcement(
    publisher: Publisher, make_setup: Callable[..., Setup]
) -> None:
    bot = _bot(publisher)
    bot.sent.clear()
    setup = await publisher.publish(make_setup())

    assert setup.code == "KJ-ASC-B-01" and setup.status is Status.PUBLISHED
    map_thread = await publisher.repo.get_topic(map_topic_key("ASC"))
    kinds = [kind for kind, _ in bot.sent]
    assert kinds == ["album", "message", "message"]  # album, index page, announcement

    album = bot.sent[0][1]
    assert album["message_thread_id"] == map_thread
    assert "KJ-ASC-B-01" in album["media"][0].caption and album["media"][1].caption is None

    index_text = bot.sent[1][1]["text"]
    assert "KJ-ASC-B-01" in index_text and bot.pin_chat_message.await_count >= 1
    assert bot.sent[2][1]["message_thread_id"] == await publisher.repo.get_topic(NEW_TOPIC)

    second = await publisher.publish(make_setup())
    assert second.code == "KJ-ASC-B-02"
    bot.edit_message_text.assert_awaited()  # index edited in place, not re-sent


async def test_single_media_uses_send_photo(
    publisher: Publisher, make_setup: Callable[..., Setup]
) -> None:
    bot = _bot(publisher)
    await publisher.publish(make_setup(media=(Media(MediaKind.PHOTO, "only"),)))
    bot.send_photo.assert_awaited_once()
    bot.send_media_group.assert_not_awaited()


async def test_publish_pending_friend_setup_updates_row(
    publisher: Publisher, make_setup: Callable[..., Setup]
) -> None:
    pending = await publisher.repo.add(make_setup(author=FRIEND, status=Status.PENDING))
    published = await publisher.publish(pending)
    assert published.pk == pending.pk
    assert "@friend" in _bot(publisher).sent[-3][1]["media"][0].caption


async def test_publish_without_topics_fails(
    repo: Repository, catalog: Catalog, make_setup: Callable[..., Setup]
) -> None:
    pub = Publisher(FakeBot(), repo, catalog, group_id=GROUP_ID, owner_id=OWNER_ID)  # type: ignore[arg-type]
    with pytest.raises(PublishError):
        await pub.publish(make_setup())


async def test_outdated_and_delete_refresh_index(
    publisher: Publisher, make_setup: Callable[..., Setup]
) -> None:
    bot = _bot(publisher)
    setup = await publisher.publish(make_setup())
    await publisher.update(setup.with_(status=Status.OUTDATED))
    caption = bot.edit_message_caption.await_args.kwargs["caption"]
    assert "НЕАКТУАЛЬНО" in caption and "#outdated" in caption

    await publisher.delete(setup)
    bot.delete_messages.assert_awaited_with(GROUP_ID, list(setup.message_ids))
    assert await publisher.repo.get_by_code("KJ-ASC-B-01") is None
    last_index = bot.edit_message_text.await_args.args[0]
    assert "Поки порожньо" in last_index


async def test_index_page_recreated_if_deleted_manually(
    publisher: Publisher, make_setup: Callable[..., Setup]
) -> None:
    bot = _bot(publisher)
    await publisher.publish(make_setup())
    old_pages = await publisher.repo.get_index_pages("ASC", "KJ")
    bot.edit_message_text.side_effect = TelegramBadRequest(
        EditMessageText(text="x"), "Bad Request: message to edit not found"
    )
    await publisher.refresh_index("ASC", "KJ")
    new_pages = await publisher.repo.get_index_pages("ASC", "KJ")
    assert new_pages and new_pages != old_pages
