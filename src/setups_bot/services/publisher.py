"""Everything that writes to the group: albums, captions, indexes, announcements, topics."""

from __future__ import annotations

import logging
from collections.abc import Sequence

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import (
    InlineKeyboardMarkup,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
)

from setups_bot.catalog import Catalog
from setups_bot.db.repository import Repository
from setups_bot.domain import ids, render
from setups_bot.domain.models import MediaKind, Setup, Status
from setups_bot.domain.validation import validate_setup

log = logging.getLogger(__name__)

# Allowed Telegram topic icon colours.
TOPIC_COLORS = (0x6FB9F0, 0xFFD67E, 0xCB86DB, 0x8EEE98, 0xFF93B2, 0xFB6F5F)
NEW_TOPIC = "service:new"
INFO_TOPIC = "service:info"


def map_topic_key(map_code: str) -> str:
    return f"map:{map_code}"


class PublishError(RuntimeError):
    """User-facing error (Ukrainian message)."""


def _is_benign(exc: TelegramBadRequest) -> bool:
    return "message is not modified" in exc.message


def _is_missing(exc: TelegramBadRequest) -> bool:
    text = exc.message.lower()
    return "not found" in text or "message_id_invalid" in text


class Publisher:
    def __init__(
        self, bot: Bot, repo: Repository, catalog: Catalog, *, group_id: int, owner_id: int
    ) -> None:
        self.bot = bot
        self.repo = repo
        self.catalog = catalog
        self.group_id = group_id
        self.owner_id = owner_id

    # ---- albums ----------------------------------------------------------------------------

    async def send_album(
        self, chat_id: int, setup: Setup, *, thread_id: int | None = None
    ) -> list[Message]:
        """Send media with the caption on the first item. Handles the 1-item case, which
        sendMediaGroup does not accept."""
        text = render.caption(setup, self.catalog, owner_id=self.owner_id)
        first, *rest = setup.media
        if not rest:
            if first.kind is MediaKind.PHOTO:
                msg = await self.bot.send_photo(
                    chat_id, first.file_id, caption=text, message_thread_id=thread_id
                )
            else:
                msg = await self.bot.send_video(
                    chat_id, first.file_id, caption=text, message_thread_id=thread_id
                )
            return [msg]

        group: list[InputMediaPhoto | InputMediaVideo] = []
        for i, item in enumerate(setup.media):
            caption = text if i == 0 else None
            if item.kind is MediaKind.PHOTO:
                group.append(
                    InputMediaPhoto(media=item.file_id, caption=caption, parse_mode="HTML")
                )
            else:
                group.append(
                    InputMediaVideo(media=item.file_id, caption=caption, parse_mode="HTML")
                )
        return await self.bot.send_media_group(chat_id, group, message_thread_id=thread_id)  # type: ignore[arg-type]

    async def send_preview(
        self, chat_id: int, setup: Setup, prompt: str, keyboard: InlineKeyboardMarkup
    ) -> None:
        await self.send_album(chat_id, setup)
        await self.bot.send_message(chat_id, prompt, reply_markup=keyboard)

    # ---- lifecycle -------------------------------------------------------------------------

    async def publish(self, setup: Setup) -> Setup:
        """Validate, assign a public ID, post to the map topic, update index, announce."""
        validate_setup(setup, self.catalog)
        thread_id = await self.repo.get_topic(map_topic_key(setup.map))
        if thread_id is None:
            raise PublishError("Тема для цієї карти ще не створена. Виконай /setup у групі.")

        number = await self.repo.next_number(ids.series_key(setup.agent, setup.map, setup.site))
        code = ids.format_code(setup.agent, setup.map, setup.site, number)
        setup = setup.with_(
            code=code, status=Status.PUBLISHED, thread_id=thread_id, reject_reason=None
        )

        messages = await self.send_album(self.group_id, setup, thread_id=thread_id)
        setup = setup.with_(message_ids=tuple(m.message_id for m in messages))
        setup = await self.repo.update(setup) if setup.pk else await self.repo.add(setup)
        log.info("published setup", extra={"code": code, "author": setup.author.user_id})

        await self.refresh_index(setup.map, setup.agent)
        await self._announce(setup)
        return setup

    async def refresh_caption(self, setup: Setup) -> None:
        if not setup.message_ids:
            return
        try:
            await self.bot.edit_message_caption(
                chat_id=self.group_id,
                message_id=setup.message_ids[0],
                caption=render.caption(setup, self.catalog, owner_id=self.owner_id),
            )
        except TelegramBadRequest as exc:
            if not _is_benign(exc):
                raise

    async def update(self, setup: Setup) -> Setup:
        validate_setup(setup, self.catalog)
        setup = await self.repo.update(setup)
        await self.refresh_caption(setup)
        await self.refresh_index(setup.map, setup.agent)
        return setup

    async def delete(self, setup: Setup) -> None:
        assert setup.pk is not None
        if setup.message_ids:
            try:
                await self.bot.delete_messages(self.group_id, list(setup.message_ids))
            except TelegramBadRequest as exc:
                log.warning(
                    "could not delete messages", extra={"code": setup.code, "err": exc.message}
                )
        await self.repo.delete(setup.pk)
        await self.refresh_index(setup.map, setup.agent)

    # ---- index -----------------------------------------------------------------------------

    async def refresh_index(self, map_code: str, agent: str) -> None:
        """Re-render the pinned index for (map, agent), editing pages in place where possible."""
        thread_id = await self.repo.get_topic(map_topic_key(map_code))
        if thread_id is None:
            return
        setups = await self.repo.list_for_index(map_code, agent)
        existing = await self.repo.get_index_pages(map_code, agent)
        if not setups and not existing:
            return

        blocks = render.index_blocks(
            setups, agent_code=agent, map_code=map_code, catalog=self.catalog, chat_id=self.group_id
        )
        pages = render.paginate(blocks)
        page_ids: list[int] = []
        for i, text in enumerate(pages):
            current = existing[i] if i < len(existing) else None
            page_ids.append(await self._upsert_pinned(current, text, thread_id))
        stale = existing[len(pages) :]
        if stale:
            await self._safe_delete(stale)
        await self.repo.set_index_pages(map_code, agent, page_ids)

    async def _upsert_pinned(self, message_id: int | None, text: str, thread_id: int) -> int:
        if message_id is not None:
            try:
                await self.bot.edit_message_text(text, chat_id=self.group_id, message_id=message_id)
                return message_id
            except TelegramBadRequest as exc:
                if _is_benign(exc):
                    return message_id
                if not _is_missing(exc):
                    raise
                log.info("index page vanished, recreating", extra={"message_id": message_id})
        msg = await self.bot.send_message(
            self.group_id, text, message_thread_id=thread_id, disable_notification=True
        )
        await self.bot.pin_chat_message(self.group_id, msg.message_id, disable_notification=True)
        return msg.message_id

    async def _safe_delete(self, message_ids: Sequence[int]) -> None:
        try:
            await self.bot.delete_messages(self.group_id, list(message_ids))
        except TelegramBadRequest as exc:
            log.warning("could not delete stale pages", extra={"err": exc.message})

    async def _announce(self, setup: Setup) -> None:
        thread_id = await self.repo.get_topic(NEW_TOPIC)
        if thread_id is None:
            return
        await self.bot.send_message(
            self.group_id,
            render.announcement(setup, self.catalog, self.group_id),
            message_thread_id=thread_id,
        )

    # ---- group bootstrap -------------------------------------------------------------------

    async def setup_group(self, *, lock_map_topics: bool) -> list[str]:
        """Idempotently create service and per-map topics. Returns names of created topics."""
        created: list[str] = []

        async def ensure(key: str, name: str, color: int, *, close: bool) -> int:
            thread_id = await self.repo.get_topic(key)
            if thread_id is None:
                topic = await self.bot.create_forum_topic(self.group_id, name, icon_color=color)
                thread_id = topic.message_thread_id
                await self.repo.set_topic(key, thread_id)
                created.append(name)
            if close:  # checked on every run, so a half-finished /setup heals itself
                try:
                    await self.bot.close_forum_topic(self.group_id, thread_id)
                except TelegramBadRequest as exc:
                    if "TOPIC_NOT_MODIFIED" not in exc.message:  # already closed is fine
                        raise
            return thread_id

        info_existed = await self.repo.get_topic(INFO_TOPIC) is not None
        info_id = await ensure(INFO_TOPIC, "📌 Інфо", TOPIC_COLORS[0], close=True)
        if not info_existed:
            msg = await self.bot.send_message(
                self.group_id, render.tag_legend(self.catalog), message_thread_id=info_id
            )
            await self.bot.pin_chat_message(
                self.group_id, msg.message_id, disable_notification=True
            )
        await ensure(NEW_TOPIC, "🆕 Нові", TOPIC_COLORS[1], close=True)

        for i, game_map in enumerate(self.catalog.maps):
            color = TOPIC_COLORS[(i + 2) % len(TOPIC_COLORS)]
            await ensure(map_topic_key(game_map.code), game_map.name, color, close=lock_map_topics)
        return created

    async def rebuild_all_indexes(self) -> int:
        count = 0
        for game_map in self.catalog.maps:
            for agent in self.catalog.agents:
                await self.refresh_index(game_map.code, agent.code)
                count += 1
        return count
