"""Long-running background jobs: liveness heartbeat and nightly backups."""

from __future__ import annotations

import asyncio
import logging
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.types import BufferedInputFile, FSInputFile

from setups_bot.db.repository import Repository

log = logging.getLogger(__name__)


async def heartbeat(path: Path, interval: int) -> None:
    """Touch a file periodically. The Docker HEALTHCHECK fails if it goes stale,
    which catches a hung event loop, not just a dead process."""
    await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
    while True:
        await asyncio.to_thread(path.touch)
        await asyncio.sleep(interval)


def seconds_until(hour: int, tz: ZoneInfo, now: datetime | None = None) -> float:
    now = now or datetime.now(tz)
    target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


async def send_backup(bot: Bot, repo: Repository, owner_id: int) -> None:
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    with tempfile.TemporaryDirectory() as tmp:
        db_copy = Path(tmp) / f"setups_{stamp}.db"
        await repo.backup_to(db_copy)
        await bot.send_document(owner_id, FSInputFile(db_copy), caption=f"🗄 Бекап бази {stamp}")
    export = (await repo.export_json()).encode()
    await bot.send_document(
        owner_id,
        BufferedInputFile(export, filename=f"setups_{stamp}.json"),
        disable_notification=True,
    )
    log.info("backup sent", extra={"bytes_json": len(export)})


async def nightly_backups(
    bot: Bot, repo: Repository, owner_id: int, hour: int, tz_name: str
) -> None:
    tz = ZoneInfo(tz_name)
    while True:
        await asyncio.sleep(seconds_until(hour, tz))
        try:
            await send_backup(bot, repo, owner_id)
        except Exception:  # never let a failed backup kill the loop
            log.exception("backup failed")
