from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest

from setups_bot.catalog import Catalog
from setups_bot.db.repository import Repository
from setups_bot.domain.models import Author, Media, MediaKind, Setup

ROOT = Path(__file__).resolve().parent.parent
OWNER_ID = 1
FRIEND = Author(user_id=2, display="@friend")


@pytest.fixture(scope="session")
def catalog() -> Catalog:
    return Catalog.load(ROOT / "config" / "catalog.yaml")


@pytest.fixture
def make_setup() -> Callable[..., Setup]:
    def factory(**overrides: Any) -> Setup:
        base: dict[str, Any] = {
            "agent": "KJ",
            "map": "ASC",
            "site": "B",
            "side": "defense",
            "description": "Ретейк B через маркет\nТурель на дверях, алармбот під ящиком",
            "media": (Media(MediaKind.PHOTO, "photo-1"), Media(MediaKind.VIDEO, "video-1")),
            "author": Author(OWNER_ID, "@owner"),
            "purposes": ("retake",),
            "utility": ("alarmbot", "turret"),
        }
        base.update(overrides)
        return Setup(**base)

    return factory


@pytest.fixture
async def repo(tmp_path: Path) -> AsyncIterator[Repository]:
    repository = await Repository.open(tmp_path / "test.db")
    yield repository
    await repository.close()
