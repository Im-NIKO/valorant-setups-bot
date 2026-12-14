"""Collects the messages of one Telegram album into a single handler call.

Telegram delivers an album as N separate updates sharing a `media_group_id`. Without
buffering the bot would answer N times. The first message of a group waits briefly,
the rest are attached to it and swallowed.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

Handler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]


class AlbumMiddleware(BaseMiddleware):
    def __init__(self, latency: float = 0.6) -> None:
        self.latency = latency
        self._albums: dict[str, list[Message]] = {}

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        if not isinstance(event, Message) or not event.media_group_id:
            return await handler(event, data)

        key = event.media_group_id
        if key in self._albums:
            self._albums[key].append(event)
            return None

        self._albums[key] = [event]
        await asyncio.sleep(self.latency)
        album = self._albums.pop(key)
        data["album"] = sorted(album, key=lambda m: m.message_id)
        return await handler(event, data)
