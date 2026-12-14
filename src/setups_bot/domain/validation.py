"""Business rules a setup must satisfy before it can be submitted."""

from __future__ import annotations

from setups_bot.catalog import Catalog
from setups_bot.domain.models import MediaKind, Setup

MAX_MEDIA = 10  # Telegram media group limit
MAX_DESCRIPTION = 700  # leaves room for header + hashtags within the 1024-char caption limit


class ValidationError(ValueError):
    """Raised with a user-facing (Ukrainian) message."""


def validate_description(text: str) -> str:
    text = text.strip()
    if not text:
        raise ValidationError("Опис не може бути порожнім.")
    if len(text) > MAX_DESCRIPTION:
        raise ValidationError(f"Опис задовгий: {len(text)} символів, максимум {MAX_DESCRIPTION}.")
    return text


def validate_setup(setup: Setup, catalog: Catalog) -> None:
    try:
        agent = catalog.agent(setup.agent)
        game_map = catalog.map(setup.map)
    except KeyError as exc:
        raise ValidationError(f"Невідомий агент або карта: {exc}") from exc

    if not 1 <= len(setup.media) <= MAX_MEDIA:
        raise ValidationError(f"Потрібно від 1 до {MAX_MEDIA} медіа.")
    if not any(m.kind is MediaKind.PHOTO for m in setup.media):
        raise ValidationError("Додай хоча б один скріншот — він показується в прев'ю.")
    if setup.site not in game_map.sites:
        raise ValidationError(f"Обери сайт ({', '.join(game_map.sites)}).")
    if setup.side not in {s.code for s in catalog.sides}:
        raise ValidationError("Обери сторону (атака / захист).")

    unknown_utility = set(setup.utility) - set(agent.utility)
    if unknown_utility:
        raise ValidationError(f"Утиліта не належить агенту: {sorted(unknown_utility)}")
    unknown_purpose = set(setup.purposes) - {p.code for p in catalog.purposes}
    if unknown_purpose:
        raise ValidationError(f"Невідома ціль: {sorted(unknown_purpose)}")

    validate_description(setup.description)
