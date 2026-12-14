"""Domain entities. Pure data — no Telegram or database dependencies."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum


class MediaKind(StrEnum):
    PHOTO = "photo"
    VIDEO = "video"


class Status(StrEnum):
    DRAFT = "draft"  # being built in the wizard, never persisted
    PENDING = "pending"  # waiting for moderator approval
    PUBLISHED = "published"
    OUTDATED = "outdated"  # still visible, but flagged as broken after a patch
    REJECTED = "rejected"


VISIBLE_STATUSES = frozenset({Status.PUBLISHED, Status.OUTDATED})


@dataclass(frozen=True, slots=True)
class Media:
    kind: MediaKind
    file_id: str


@dataclass(frozen=True, slots=True)
class Author:
    user_id: int
    display: str  # "@username" or first name


@dataclass(frozen=True, slots=True)
class Setup:
    agent: str
    map: str
    site: str
    side: str
    description: str
    media: tuple[Media, ...]
    author: Author
    purposes: tuple[str, ...] = ()
    utility: tuple[str, ...] = ()
    status: Status = Status.DRAFT
    pk: int | None = None
    code: str | None = None  # public ID, assigned on publish: KJ-ASC-B-03
    thread_id: int | None = None
    message_ids: tuple[int, ...] = ()
    reject_reason: str | None = None
    created_at: datetime | None = None

    @property
    def title(self) -> str:
        """First line of the description, used as a short name in indexes."""
        first = self.description.strip().splitlines()[0] if self.description.strip() else ""
        return first[:60] + ("…" if len(first) > 60 else "")

    @property
    def is_visible(self) -> bool:
        return self.status in VISIBLE_STATUSES

    def with_(self, **changes: object) -> Setup:
        return replace(self, **changes)  # type: ignore[arg-type]
