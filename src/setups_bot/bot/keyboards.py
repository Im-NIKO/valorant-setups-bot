"""Inline keyboards. Pure functions of catalog + draft state, so they are easy to test."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from setups_bot.bot.callbacks import (
    AgentCb,
    DeleteCb,
    MapCb,
    Moderation,
    ModerationCb,
    TagCb,
    TagKind,
    Wizard,
    WizardCb,
)
from setups_bot.bot.draft import Draft
from setups_bot.catalog import Catalog

CHECK = "✅ "


def _mark(selected: bool, label: str) -> str:
    return f"{CHECK}{label}" if selected else label


def agents(catalog: Catalog) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for a in catalog.agents:
        kb.button(text=a.title, callback_data=AgentCb(code=a.code))
    kb.button(text="✖️ Скасувати", callback_data=WizardCb(action=Wizard.CANCEL))
    kb.adjust(3)
    return kb.as_markup()


def maps(catalog: Catalog) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for m in catalog.maps:
        kb.button(text=m.name, callback_data=MapCb(code=m.code))
    kb.button(text="✖️ Скасувати", callback_data=WizardCb(action=Wizard.CANCEL))
    kb.adjust(3)
    return kb.as_markup()


def media_controls(count: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if count:
        kb.button(text=f"Далі ➡️ ({count})", callback_data=WizardCb(action=Wizard.MEDIA_DONE))
        kb.button(text="🗑 Почати заново", callback_data=WizardCb(action=Wizard.MEDIA_RESET))
    kb.button(text="✖️ Скасувати", callback_data=WizardCb(action=Wizard.CANCEL))
    kb.adjust(1)
    return kb.as_markup()


def keep_description() -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="Залишити як є ➡️", callback_data=WizardCb(action=Wizard.KEEP_DESCRIPTION))
    return kb.as_markup()


def tags(catalog: Catalog, draft: Draft) -> InlineKeyboardMarkup:
    """One screen with every tag category. Site/side are radio buttons, the rest toggles."""
    agent = catalog.agent(draft.agent)
    game_map = catalog.map(draft.map)
    kb = InlineKeyboardBuilder()
    sizes: list[int] = []

    def row(items: list[tuple[str, TagCb]], width: int) -> None:
        for text, cb in items:
            kb.button(text=text, callback_data=cb)
        while items:
            sizes.append(min(width, len(items)))
            items = items[width:]

    if not draft.is_edit:  # site is part of the public ID, so it is immutable after publishing
        row(
            [
                (_mark(s == draft.site, s), TagCb(kind=TagKind.SITE, value=s))
                for s in game_map.sites
            ],
            4,
        )
    row(
        [
            (_mark(s.code == draft.side, s.label), TagCb(kind=TagKind.SIDE, value=s.code))
            for s in catalog.sides
        ],
        2,
    )
    row(
        [
            (_mark(p.code in draft.purposes, p.label), TagCb(kind=TagKind.PURPOSE, value=p.code))
            for p in catalog.purposes
        ],
        2,
    )
    row(
        [
            (_mark(u in draft.utility, u), TagCb(kind=TagKind.UTILITY, value=u))
            for u in agent.utility
        ],
        3,
    )

    kb.button(text="Готово ➡️", callback_data=WizardCb(action=Wizard.TAGS_DONE))
    kb.button(text="✖️ Скасувати", callback_data=WizardCb(action=Wizard.CANCEL))
    sizes.append(2)
    kb.adjust(*sizes)
    return kb.as_markup()


def confirm(*, is_owner: bool, is_edit: bool) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if is_edit:
        kb.button(text="💾 Зберегти", callback_data=WizardCb(action=Wizard.SAVE))
    elif is_owner:
        kb.button(text="🚀 Опублікувати", callback_data=WizardCb(action=Wizard.PUBLISH))
    else:
        kb.button(text="📨 Надіслати на перевірку", callback_data=WizardCb(action=Wizard.SUBMIT))
    kb.button(text="🏷 Змінити теги", callback_data=WizardCb(action=Wizard.RETAG))
    kb.button(text="✖️ Скасувати", callback_data=WizardCb(action=Wizard.CANCEL))
    kb.adjust(1)
    return kb.as_markup()


def moderation(pk: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="✅ Опублікувати", callback_data=ModerationCb(action=Moderation.APPROVE, pk=pk))
    kb.button(text="❌ Відхилити", callback_data=ModerationCb(action=Moderation.REJECT, pk=pk))
    kb.adjust(2)
    return kb.as_markup()


def queue(items: list[tuple[int, str]]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for pk, label in items:
        kb.button(text=label, callback_data=ModerationCb(action=Moderation.SHOW, pk=pk))
    kb.adjust(1)
    return kb.as_markup()


def delete_confirm(pk: int) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    kb.button(text="🗑 Так, видалити", callback_data=DeleteCb(pk=pk, confirm=True))
    kb.button(text="Ні", callback_data=DeleteCb(pk=pk, confirm=False))
    kb.adjust(2)
    return kb.as_markup()
