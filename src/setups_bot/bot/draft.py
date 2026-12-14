"""Wizard draft: the setup being built, serialised into FSM storage between steps."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from setups_bot.domain.models import Author, Media, MediaKind, Setup, Status
from setups_bot.domain.validation import MAX_MEDIA


@dataclass(slots=True)
class Draft:
    agent: str = ""
    map: str = ""
    media: list[tuple[str, str]] = field(default_factory=list)  # (kind, file_id)
    description: str = ""
    site: str = ""
    side: str = ""
    purposes: list[str] = field(default_factory=list)
    utility: list[str] = field(default_factory=list)
    edit_pk: int | None = None  # set when editing an existing setup

    @property
    def is_edit(self) -> bool:
        return self.edit_pk is not None

    def add_media(self, kind: MediaKind, file_id: str) -> bool:
        if len(self.media) >= MAX_MEDIA:
            return False
        self.media.append((kind.value, file_id))
        return True

    def toggle(self, bucket: list[str], value: str) -> None:
        if value in bucket:
            bucket.remove(value)
        else:
            bucket.append(value)

    def to_setup(self, author: Author) -> Setup:
        return Setup(
            agent=self.agent,
            map=self.map,
            site=self.site,
            side=self.side,
            description=self.description,
            media=tuple(Media(MediaKind(k), fid) for k, fid in self.media),
            author=author,
            purposes=tuple(self.purposes),
            utility=tuple(self.utility),
            status=Status.DRAFT,
        )

    @classmethod
    def from_setup(cls, setup: Setup) -> Draft:
        return cls(
            agent=setup.agent,
            map=setup.map,
            media=[(m.kind.value, m.file_id) for m in setup.media],
            description=setup.description,
            site=setup.site,
            side=setup.side,
            purposes=list(setup.purposes),
            utility=list(setup.utility),
            edit_pk=setup.pk,
        )

    def dump(self) -> dict[str, Any]:
        return {"draft": asdict(self)}

    @classmethod
    def load(cls, data: dict[str, Any]) -> Draft:
        raw = dict(data.get("draft") or {})
        raw["media"] = [tuple(m) for m in raw.get("media", [])]
        return cls(**raw)
