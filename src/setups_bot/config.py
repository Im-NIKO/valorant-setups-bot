"""Runtime configuration, read from environment variables (12-factor style)."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class LogFormat(StrEnum):
    TEXT = "text"
    JSON = "json"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    bot_token: SecretStr
    owner_id: int = Field(description="Telegram user id of the moderator/owner")
    group_id: int = Field(description="Forum supergroup id, e.g. -1001234567890")

    db_path: Path = Path("data/setups.db")
    catalog_path: Path = Path("config/catalog.yaml")

    lock_map_topics: bool = Field(
        default=True, description="Close map topics so only admins and the bot can post there"
    )
    backup_hour: int = Field(default=4, ge=0, le=23, description="Local hour for nightly backup")
    timezone: str = "Europe/Kyiv"

    heartbeat_path: Path = Path("/tmp/setups-bot.heartbeat")
    heartbeat_interval: int = Field(default=30, ge=5)

    log_level: str = "INFO"
    log_format: LogFormat = LogFormat.TEXT
