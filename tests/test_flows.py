"""End-to-end flows through the real Dispatcher with a fake Telegram session.

Updates are fed as Telegram would send them; every outgoing API call is captured.
"""

from __future__ import annotations

import itertools
from collections.abc import AsyncGenerator, AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.methods import (
    CreateForumTopic,
    GetChatMember,
    SendMediaGroup,
    SendMessage,
    TelegramMethod,
)
from aiogram.types import (
    Chat,
    ChatMemberLeft,
    ChatMemberMember,
    ForumTopic,
    Message,
    Update,
    User,
)

from setups_bot.bot.app import build_dispatcher
from setups_bot.catalog import Catalog
from setups_bot.config import Settings
from setups_bot.db.repository import Repository
from setups_bot.domain.models import Status

OWNER = 1
FRIEND = 2
STRANGER = 3
GROUP = -1001234567890


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod[Any]] = []
        self._ids = itertools.count(500)
        self._threads = itertools.count(10)

    def _message(self, chat_id: int | str) -> Message:
        return Message(
            message_id=next(self._ids),
            date=datetime.now(UTC),
            chat=Chat(id=int(chat_id), type="private" if int(chat_id) > 0 else "supergroup"),
        )

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[Any],
        timeout: int | None = None,  # noqa: ASYNC109
    ) -> Any:
        self.calls.append(method)
        match method:
            case SendMediaGroup():
                return [self._message(method.chat_id) for _ in method.media]
            case CreateForumTopic():
                return ForumTopic(
                    message_thread_id=next(self._threads), name=method.name, icon_color=0
                )
            case GetChatMember():
                user = User(id=method.user_id, is_bot=False, first_name="x")
                if method.user_id == STRANGER:
                    return ChatMemberLeft(user=user)
                return ChatMemberMember(user=user)
            case _ if hasattr(method, "chat_id") and type(method).__name__.startswith(
                ("Send", "Edit")
            ):
                return self._message(method.chat_id or OWNER)
            case _:
                return True

    async def close(self) -> None:
        pass

    def stream_content(self, *args: Any, **kwargs: Any) -> AsyncGenerator[bytes, None]:
        raise NotImplementedError

    def sent_texts(self, chat_id: int) -> list[str]:
        return [c.text for c in self.calls if isinstance(c, SendMessage) and c.chat_id == chat_id]


class Harness:
    def __init__(self, dp: Dispatcher, bot: Bot, session: FakeSession, repo: Repository) -> None:
        self.dp, self.bot, self.session, self.repo = dp, bot, session, repo
        self._update_ids = itertools.count(1)
        self._msg_ids = itertools.count(1)

    def _user(self, uid: int) -> dict[str, Any]:
        return {"id": uid, "is_bot": False, "first_name": f"u{uid}", "username": f"user{uid}"}

    def _chat(self, uid: int) -> dict[str, Any]:
        return {"id": uid, "type": "private"}

    def _message(self, uid: int, **content: Any) -> dict[str, Any]:
        return {
            "message_id": next(self._msg_ids),
            "date": int(datetime.now(UTC).timestamp()),
            "chat": self._chat(uid),
            "from": self._user(uid),
            **content,
        }

    async def feed(self, payload: dict[str, Any]) -> None:
        update = Update.model_validate(
            {"update_id": next(self._update_ids), **payload}, context={"bot": self.bot}
        )
        await self.dp.feed_update(self.bot, update)

    async def text(self, uid: int, text: str) -> None:
        entities = (
            [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
            if text.startswith("/")
            else None
        )
        await self.feed({"message": self._message(uid, text=text, entities=entities)})

    async def photo(self, uid: int, file_id: str) -> None:
        size = {"file_id": file_id, "file_unique_id": file_id, "width": 1920, "height": 1080}
        await self.feed({"message": self._message(uid, photo=[size])})

    async def click(self, uid: int, data: str) -> None:
        await self.feed(
            {
                "callback_query": {
                    "id": str(next(self._update_ids)),
                    "from": self._user(uid),
                    "chat_instance": "ci",
                    "data": data,
                    "message": self._message(uid, text="kb"),
                }
            }
        )


@pytest.fixture
async def harness(tmp_path: Path, catalog: Catalog) -> AsyncIterator[Harness]:
    settings = Settings(
        bot_token="123:abc",  # type: ignore[arg-type]
        owner_id=OWNER,
        group_id=GROUP,
        db_path=tmp_path / "db.sqlite",
        _env_file=None,  # type: ignore[call-arg]
    )
    repo = await Repository.open(settings.db_path)
    session = FakeSession()
    bot = Bot("123:abc", session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = build_dispatcher(bot=bot, settings=settings, repo=repo, catalog=catalog)
    harness = Harness(dp, bot, session, repo)
    await dp.workflow_data["publisher"].setup_group(lock_map_topics=True)
    yield harness
    await repo.close()


async def _walk_wizard(h: Harness, uid: int) -> None:
    await h.text(uid, "/new")
    await h.click(uid, "ag:KJ")
    await h.click(uid, "mp:ASC")
    await h.photo(uid, "shot-1")
    await h.photo(uid, "shot-2")
    await h.click(uid, "wz:md")
    await h.text(uid, "Ретейк B через маркет\nТурель на дверях")
    await h.click(uid, "tg:s:B")
    await h.click(uid, "tg:d:defense")
    await h.click(uid, "tg:u:turret")
    await h.click(uid, "wz:td")


async def test_owner_creates_and_publishes(harness: Harness) -> None:
    await _walk_wizard(harness, OWNER)
    await harness.click(OWNER, "wz:pb")

    setup = await harness.repo.get_by_code("KJ-ASC-B-01")
    assert setup is not None and setup.status is Status.PUBLISHED
    assert setup.utility == ("turret",) and len(setup.media) == 2
    group_albums = [
        c for c in harness.session.calls if isinstance(c, SendMediaGroup) and c.chat_id == GROUP
    ]
    assert len(group_albums) == 1


async def test_friend_submission_goes_through_moderation(harness: Harness) -> None:
    await _walk_wizard(harness, FRIEND)
    await harness.click(FRIEND, "wz:sb")

    pending = await harness.repo.list_by_status(Status.PENDING)
    assert len(pending) == 1 and pending[0].author.user_id == FRIEND
    assert any("на перевірку" in t for t in harness.session.sent_texts(OWNER))

    await harness.click(FRIEND, f"mo:ok:{pending[0].pk}")  # friends cannot approve
    assert (await harness.repo.get(pending[0].pk or 0)).status is Status.PENDING  # type: ignore[union-attr]

    await harness.click(OWNER, f"mo:ok:{pending[0].pk}")
    published = await harness.repo.get(pending[0].pk or 0)
    assert published is not None and published.code == "KJ-ASC-B-01"
    assert any("опубліковано" in t for t in harness.session.sent_texts(FRIEND))


async def test_friend_rejection_with_reason(harness: Harness) -> None:
    await _walk_wizard(harness, FRIEND)
    await harness.click(FRIEND, "wz:sb")
    pk = (await harness.repo.list_by_status(Status.PENDING))[0].pk
    await harness.click(OWNER, f"mo:no:{pk}")
    await harness.text(OWNER, "Турель видно з мідла")
    rejected = await harness.repo.get(pk or 0)
    assert rejected is not None and rejected.status is Status.REJECTED
    assert any("Турель видно з мідла" in t for t in harness.session.sent_texts(FRIEND))


async def test_validation_blocks_missing_side(harness: Harness) -> None:
    await harness.text(OWNER, "/new")
    await harness.click(OWNER, "ag:KJ")
    await harness.click(OWNER, "mp:ASC")
    await harness.photo(OWNER, "shot")
    await harness.click(OWNER, "wz:md")
    await harness.text(OWNER, "Опис")
    await harness.click(OWNER, "tg:s:A")
    await harness.click(OWNER, "wz:td")  # no side selected → alert, stays in tags step
    await harness.click(OWNER, "wz:pb")  # publish button is not reachable from this state
    assert await harness.repo.list_by_status(Status.PUBLISHED) == []


async def test_stranger_is_ignored(harness: Harness) -> None:
    await harness.text(STRANGER, "/new")
    await harness.text(STRANGER, "/start")
    assert any("лише для учасників" in t for t in harness.session.sent_texts(STRANGER))
    assert not any("Новий сетап" in t for t in harness.session.sent_texts(STRANGER))


async def test_find_and_outdated(harness: Harness) -> None:
    await _walk_wizard(harness, OWNER)
    await harness.click(OWNER, "wz:pb")
    await harness.text(OWNER, "/outdated kj-asc-b-1")
    setup = await harness.repo.get_by_code("KJ-ASC-B-01")
    assert setup is not None and setup.status is Status.OUTDATED

    await harness.text(FRIEND, "/find kj b turret")
    assert any("Знайдено: <b>1</b>" in t for t in harness.session.sent_texts(FRIEND))
