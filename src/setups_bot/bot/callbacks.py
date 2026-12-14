"""Typed callback data. Telegram limits callback_data to 64 bytes, so prefixes are short."""

from __future__ import annotations

from enum import StrEnum

from aiogram.filters.callback_data import CallbackData


class Wizard(StrEnum):
    MEDIA_DONE = "md"
    MEDIA_RESET = "mr"
    KEEP_DESCRIPTION = "kd"
    TAGS_DONE = "td"
    PUBLISH = "pb"  # owner: publish immediately
    SUBMIT = "sb"  # friend: send for review
    SAVE = "sv"  # edit mode: save changes
    RETAG = "rt"
    CANCEL = "cx"


class TagKind(StrEnum):
    SITE = "s"
    SIDE = "d"
    PURPOSE = "p"
    UTILITY = "u"


class Moderation(StrEnum):
    APPROVE = "ok"
    REJECT = "no"
    SHOW = "sh"


class AgentCb(CallbackData, prefix="ag"):
    code: str


class MapCb(CallbackData, prefix="mp"):
    code: str


class WizardCb(CallbackData, prefix="wz"):
    action: Wizard


class TagCb(CallbackData, prefix="tg"):
    kind: TagKind
    value: str


class ModerationCb(CallbackData, prefix="mo"):
    action: Moderation
    pk: int


class DeleteCb(CallbackData, prefix="dl"):
    pk: int
    confirm: bool
