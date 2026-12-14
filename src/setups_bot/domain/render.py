"""Rendering of captions, per-topic indexes and announcements (Telegram HTML)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from html import escape

from setups_bot.catalog import Catalog
from setups_bot.domain.models import Setup, Status

# Telegram limits: 4096 for text messages. Keep a margin for safety.
MESSAGE_LIMIT = 3900
OUTDATED_TAG = "outdated"


def message_link(chat_id: int, thread_id: int | None, message_id: int) -> str:
    """Deep link to a message in a private supergroup (works for members only)."""
    internal = str(chat_id).removeprefix("-100")
    if thread_id:
        return f"https://t.me/c/{internal}/{thread_id}/{message_id}"
    return f"https://t.me/c/{internal}/{message_id}"


def hashtags(setup: Setup, catalog: Catalog) -> list[str]:
    """Tags in a stable, category-ordered sequence regardless of the order they were picked."""
    agent = catalog.agent(setup.agent)
    game_map = catalog.map(setup.map)
    purpose_order = [p.code for p in catalog.purposes]
    tags = [agent.hashtag, game_map.name.replace(" ", ""), setup.site, setup.side]
    tags += sorted(setup.purposes, key=purpose_order.index)
    tags += sorted(setup.utility, key=agent.utility.index)
    if setup.status is Status.OUTDATED:
        tags.append(OUTDATED_TAG)
    return [f"#{t}" for t in tags]


def caption(setup: Setup, catalog: Catalog, *, owner_id: int) -> str:
    agent = catalog.agent(setup.agent)
    game_map = catalog.map(setup.map)
    code = setup.code or "ЧЕРНЕТКА"
    header = f"<b>{escape(code)}</b> · {escape(agent.title)} · {escape(game_map.name)}"
    if setup.status is Status.OUTDATED:
        header = f"⚠️ <b>НЕАКТУАЛЬНО</b>\n<s>{header}</s>"
    parts = [header, escape(setup.description.strip()), " ".join(hashtags(setup, catalog))]
    if setup.author.user_id != owner_id:
        parts.append(f"👤 {escape(setup.author.display)}")
    return "\n\n".join(parts)


def _side_icon(side: str) -> str:
    return {"attack": "⚔️", "defense": "🛡"}.get(side, "•")


def _index_line(setup: Setup, chat_id: int) -> str:
    assert setup.code is not None and setup.message_ids
    link = message_link(chat_id, setup.thread_id, setup.message_ids[0])
    anchor = f'<a href="{link}">{escape(setup.code)}</a>'
    line = f"{_side_icon(setup.side)} {anchor} — {escape(setup.title)}"
    return f"<s>{line}</s>" if setup.status is Status.OUTDATED else line


def index_blocks(
    setups: Iterable[Setup], *, agent_code: str, map_code: str, catalog: Catalog, chat_id: int
) -> list[str]:
    """Logical blocks of the index: a header, one block per site, an outdated block."""
    agent = catalog.agent(agent_code)
    game_map = catalog.map(map_code)
    visible = [s for s in setups if s.is_visible and s.code and s.message_ids]
    active = [s for s in visible if s.status is Status.PUBLISHED]
    outdated = [s for s in visible if s.status is Status.OUTDATED]

    blocks = [f"📚 <b>{escape(agent.title)} — {escape(game_map.name)}</b> · {len(active)} шт."]
    side_order = {"attack": 0, "defense": 1}
    for site in game_map.sites:
        rows = sorted(
            (s for s in active if s.site == site),
            key=lambda s: (side_order.get(s.side, 9), s.code or ""),
        )
        if rows:
            blocks.append(
                f"<b>{escape(site)}</b>\n" + "\n".join(_index_line(s, chat_id) for s in rows)
            )
    if outdated:
        rows_text = "\n".join(
            _index_line(s, chat_id) for s in sorted(outdated, key=lambda s: s.code or "")
        )
        blocks.append("<b>⚠️ Неактуальні</b>\n" + rows_text)
    if not active and not outdated:
        blocks.append("<i>Поки порожньо.</i>")
    return blocks


def paginate(blocks: Sequence[str], limit: int = MESSAGE_LIMIT) -> list[str]:
    """Pack blocks into as few messages as possible without splitting a line."""
    pages: list[str] = []
    current = ""
    for block in blocks:
        for piece in _split_block(block, limit):
            candidate = f"{current}\n\n{piece}" if current else piece
            if len(candidate) <= limit:
                current = candidate
            else:
                pages.append(current)
                current = piece
    if current:
        pages.append(current)
    return pages


def _split_block(block: str, limit: int) -> list[str]:
    if len(block) <= limit:
        return [block]
    chunks: list[str] = []
    current = ""
    for line in block.splitlines():
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) <= limit:
            current = candidate
        else:
            chunks.append(current)
            current = line
    if current:
        chunks.append(current)
    return chunks


def announcement(setup: Setup, catalog: Catalog, chat_id: int) -> str:
    agent = catalog.agent(setup.agent)
    game_map = catalog.map(setup.map)
    assert setup.code is not None and setup.message_ids
    link = message_link(chat_id, setup.thread_id, setup.message_ids[0])
    return (
        f'🆕 <a href="{link}"><b>{escape(setup.code)}</b></a> · {escape(agent.title)} · '
        f"{escape(game_map.name)} {escape(setup.site)} {_side_icon(setup.side)}\n"
        f"{escape(setup.title)}"
    )


def tag_legend(catalog: Catalog) -> str:
    """Pinned help message for the info topic."""
    lines = [
        "📌 <b>Як користуватись</b>",
        "",
        "• Кожна карта — окрема тема. Закріплені повідомлення в темі — індекс по агентах.",
        "• Новий сетап: напиши боту в особисті /new. Сетапи друзів публікуються після перевірки.",
        "• Пошук: /find у боті, напр. <code>/find kj asc b retake</code>.",
        "• Тапни по хештегу в пості — Telegram покаже всі пости з ним.",
        "",
        "<b>Агенти:</b> " + ", ".join(f"#{a.hashtag}" for a in catalog.agents),
        "<b>Сайти:</b> #A #B #C #Mid",
        "<b>Сторона:</b> " + " ".join(f"#{s.code}" for s in catalog.sides),
        "<b>Ціль:</b> " + " ".join(f"#{p.code}" for p in catalog.purposes),
        f"<b>Статус:</b> #{OUTDATED_TAG} — сетап зламаний після патчу",
    ]
    return "\n".join(lines)
