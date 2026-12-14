"""SQLite persistence (aiosqlite) with a tiny forward-only migration runner."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path
from typing import Any, Self

import aiosqlite

from setups_bot.domain.models import Author, Media, MediaKind, Setup, Status

log = logging.getLogger(__name__)

_SETUP_COLUMNS = (
    "pk, code, agent, map, site, side, purposes, utility, description, media, "
    "author_id, author_display, status, thread_id, message_ids, reject_reason, created_at"
)


def _load_migrations() -> list[tuple[int, str]]:
    folder = resources.files("setups_bot.db").joinpath("migrations")
    migrations = []
    for entry in folder.iterdir():
        if entry.name.endswith(".sql"):
            version = int(entry.name.split("_", 1)[0])
            migrations.append((version, entry.read_text(encoding="utf-8")))
    return sorted(migrations)


def _row_to_setup(row: aiosqlite.Row) -> Setup:
    return Setup(
        pk=row["pk"],
        code=row["code"],
        agent=row["agent"],
        map=row["map"],
        site=row["site"],
        side=row["side"],
        purposes=tuple(json.loads(row["purposes"])),
        utility=tuple(json.loads(row["utility"])),
        description=row["description"],
        media=tuple(Media(MediaKind(m["kind"]), m["file_id"]) for m in json.loads(row["media"])),
        author=Author(row["author_id"], row["author_display"]),
        status=Status(row["status"]),
        thread_id=row["thread_id"],
        message_ids=tuple(json.loads(row["message_ids"])),
        reject_reason=row["reject_reason"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _setup_params(s: Setup) -> dict[str, Any]:
    return {
        "code": s.code,
        "agent": s.agent,
        "map": s.map,
        "site": s.site,
        "side": s.side,
        "purposes": json.dumps(list(s.purposes)),
        "utility": json.dumps(list(s.utility)),
        "description": s.description,
        "media": json.dumps([{"kind": m.kind.value, "file_id": m.file_id} for m in s.media]),
        "author_id": s.author.user_id,
        "author_display": s.author.display,
        "status": s.status.value,
        "thread_id": s.thread_id,
        "message_ids": json.dumps(list(s.message_ids)),
        "reject_reason": s.reject_reason,
    }


class Repository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn
        self._write_lock = asyncio.Lock()

    # ---- lifecycle -------------------------------------------------------------------------

    @classmethod
    async def open(cls, path: Path | str) -> Self:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(path)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL")
        await conn.execute("PRAGMA foreign_keys=ON")
        repo = cls(conn)
        await repo.migrate()
        return repo

    async def close(self) -> None:
        await self._conn.close()

    async def migrate(self) -> None:
        async with self._conn.execute("PRAGMA user_version") as cur:
            row = await cur.fetchone()
        current = row[0] if row else 0
        for version, sql in _load_migrations():
            if version <= current:
                continue
            log.info("applying migration", extra={"version": version})
            await self._conn.executescript(
                f"BEGIN;\n{sql}\nPRAGMA user_version = {version};\nCOMMIT;"
            )

    # ---- setups ----------------------------------------------------------------------------

    async def add(self, setup: Setup) -> Setup:
        params = _setup_params(setup)
        cols = ", ".join(params)
        placeholders = ", ".join(f":{k}" for k in params)
        async with self._write_lock:
            cur = await self._conn.execute(
                f"INSERT INTO setups ({cols}) VALUES ({placeholders})", params
            )
            await self._conn.commit()
        pk = cur.lastrowid
        assert pk is not None
        stored = await self.get(pk)
        assert stored is not None
        return stored

    async def update(self, setup: Setup) -> Setup:
        if setup.pk is None:
            raise ValueError("cannot update a setup without pk")
        params = _setup_params(setup)
        assignments = ", ".join(f"{k} = :{k}" for k in params)
        params["pk"] = setup.pk
        params["now"] = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        async with self._write_lock:
            await self._conn.execute(
                f"UPDATE setups SET {assignments}, updated_at = :now WHERE pk = :pk", params
            )
            await self._conn.commit()
        return setup

    async def delete(self, pk: int) -> None:
        async with self._write_lock:
            await self._conn.execute("DELETE FROM setups WHERE pk = ?", (pk,))
            await self._conn.commit()

    async def get(self, pk: int) -> Setup | None:
        return await self._one(f"SELECT {_SETUP_COLUMNS} FROM setups WHERE pk = ?", (pk,))

    async def get_by_code(self, code: str) -> Setup | None:
        return await self._one(f"SELECT {_SETUP_COLUMNS} FROM setups WHERE code = ?", (code,))

    async def list_by_status(self, *statuses: Status) -> list[Setup]:
        marks = ", ".join("?" for _ in statuses)
        return await self._many(
            f"SELECT {_SETUP_COLUMNS} FROM setups WHERE status IN ({marks}) ORDER BY pk",
            [s.value for s in statuses],
        )

    async def list_for_index(self, map_code: str, agent: str) -> list[Setup]:
        return await self._many(
            f"SELECT {_SETUP_COLUMNS} FROM setups "
            "WHERE map = ? AND agent = ? AND status IN (?, ?) ORDER BY code",
            (map_code, agent, Status.PUBLISHED.value, Status.OUTDATED.value),
        )

    async def next_number(self, series: str) -> int:
        """Atomically reserve the next number in a series."""
        async with self._write_lock:
            async with self._conn.execute(
                "INSERT INTO counters (series, last) VALUES (?, 1) "
                "ON CONFLICT(series) DO UPDATE SET last = last + 1 RETURNING last",
                (series,),
            ) as cur:
                row = await cur.fetchone()
            await self._conn.commit()
        assert row is not None
        return int(row[0])

    # ---- topics & index pages --------------------------------------------------------------

    async def set_topic(self, key: str, thread_id: int) -> None:
        async with self._write_lock:
            await self._conn.execute(
                "INSERT INTO topics (key, thread_id) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET thread_id = excluded.thread_id",
                (key, thread_id),
            )
            await self._conn.commit()

    async def get_topic(self, key: str) -> int | None:
        async with self._conn.execute("SELECT thread_id FROM topics WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else None

    async def get_index_pages(self, map_code: str, agent: str) -> list[int]:
        async with self._conn.execute(
            "SELECT message_id FROM index_pages WHERE map = ? AND agent = ? ORDER BY page",
            (map_code, agent),
        ) as cur:
            rows = await cur.fetchall()
        return [int(r[0]) for r in rows]

    async def set_index_pages(self, map_code: str, agent: str, message_ids: Sequence[int]) -> None:
        async with self._write_lock:
            await self._conn.execute(
                "DELETE FROM index_pages WHERE map = ? AND agent = ?", (map_code, agent)
            )
            await self._conn.executemany(
                "INSERT INTO index_pages (map, agent, page, message_id) VALUES (?, ?, ?, ?)",
                [(map_code, agent, i, mid) for i, mid in enumerate(message_ids)],
            )
            await self._conn.commit()

    # ---- backup ----------------------------------------------------------------------------

    async def backup_to(self, dest: Path) -> None:
        """Consistent online snapshot using SQLite's backup API."""
        await asyncio.to_thread(dest.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(dest.unlink, missing_ok=True)
        async with aiosqlite.connect(dest) as target:
            await self._conn.backup(target)

    async def export_json(self) -> str:
        setups = await self._many(f"SELECT {_SETUP_COLUMNS} FROM setups ORDER BY pk", ())
        payload = [
            {
                **_setup_params(s),
                "pk": s.pk,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in setups
        ]
        for item in payload:  # decode nested JSON for a readable export
            for key in ("purposes", "utility", "media", "message_ids"):
                item[key] = json.loads(item[key])
        return json.dumps(payload, ensure_ascii=False, indent=2)

    # ---- helpers ---------------------------------------------------------------------------

    async def _one(self, sql: str, params: Sequence[Any]) -> Setup | None:
        async with self._conn.execute(sql, params) as cur:
            row = await cur.fetchone()
        return _row_to_setup(row) if row else None

    async def _many(self, sql: str, params: Sequence[Any]) -> list[Setup]:
        async with self._conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [_row_to_setup(r) for r in rows]
