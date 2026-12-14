from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Callable
from pathlib import Path

from setups_bot.db.repository import Repository
from setups_bot.domain.models import Setup, Status


async def test_roundtrip(repo: Repository, make_setup: Callable[..., Setup]) -> None:
    stored = await repo.add(make_setup(status=Status.PENDING))
    assert stored.pk is not None and stored.created_at is not None
    loaded = await repo.get(stored.pk)
    assert loaded == stored
    assert loaded.media == make_setup().media


async def test_update_and_lookup_by_code(
    repo: Repository, make_setup: Callable[..., Setup]
) -> None:
    stored = await repo.add(make_setup(status=Status.PENDING))
    await repo.update(stored.with_(code="KJ-ASC-B-01", status=Status.PUBLISHED, message_ids=(5, 6)))
    loaded = await repo.get_by_code("KJ-ASC-B-01")
    assert loaded is not None and loaded.message_ids == (5, 6)
    assert [s.pk for s in await repo.list_for_index("ASC", "KJ")] == [stored.pk]
    assert await repo.list_by_status(Status.PENDING) == []


async def test_counters_are_monotonic_and_concurrency_safe(repo: Repository) -> None:
    numbers = await asyncio.gather(*(repo.next_number("KJ-ASC-B") for _ in range(20)))
    assert sorted(numbers) == list(range(1, 21))
    assert await repo.next_number("KJ-ASC-A") == 1


async def test_topics_and_index_pages(repo: Repository) -> None:
    assert await repo.get_topic("map:ASC") is None
    await repo.set_topic("map:ASC", 10)
    await repo.set_topic("map:ASC", 11)
    assert await repo.get_topic("map:ASC") == 11

    await repo.set_index_pages("ASC", "KJ", [100, 101])
    assert await repo.get_index_pages("ASC", "KJ") == [100, 101]
    await repo.set_index_pages("ASC", "KJ", [100])
    assert await repo.get_index_pages("ASC", "KJ") == [100]


async def test_migrations_are_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "db.sqlite"
    for _ in range(2):  # second open must be a no-op, not a "table already exists" error
        repo = await Repository.open(path)
        await repo.close()
    with sqlite3.connect(path) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 1


async def test_backup_and_export(
    repo: Repository, make_setup: Callable[..., Setup], tmp_path: Path
) -> None:
    await repo.add(make_setup(status=Status.PENDING))
    dest = tmp_path / "backup" / "copy.db"
    await repo.backup_to(dest)
    with sqlite3.connect(dest) as conn:
        assert conn.execute("SELECT count(*) FROM setups").fetchone()[0] == 1
    exported = json.loads(await repo.export_json())
    assert exported[0]["media"][0]["file_id"] == "photo-1"
