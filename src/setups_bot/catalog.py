"""Static catalog of agents, maps and tag vocabulary, loaded from YAML."""

from __future__ import annotations

import re
from functools import cached_property
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TAG_RE = re.compile(r"^[A-Za-z0-9_]+$")
CODE_RE = re.compile(r"^[A-Z0-9]{2,4}$")
MID = "Mid"


def _check_tag(value: str) -> str:
    if not TAG_RE.fullmatch(value):
        raise ValueError(f"tag {value!r} may contain only letters, digits and '_'")
    return value


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Agent(_Frozen):
    code: str
    name: str
    emoji: str = ""
    utility: tuple[str, ...] = ()

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        if not CODE_RE.fullmatch(v):
            raise ValueError(f"agent code {v!r} must be 2-4 uppercase letters/digits")
        return v

    @field_validator("utility")
    @classmethod
    def _utility(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(_check_tag(t) for t in v)

    @property
    def hashtag(self) -> str:
        return re.sub(r"[^A-Za-z0-9_]", "", self.name)

    @property
    def title(self) -> str:
        return f"{self.emoji} {self.name}".strip()


class Map(_Frozen):
    code: str
    name: str
    sites: tuple[str, ...]

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        if not CODE_RE.fullmatch(v):
            raise ValueError(f"map code {v!r} must be 2-4 uppercase letters/digits")
        return v

    @field_validator("sites")
    @classmethod
    def _sites(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        sites = tuple(_check_tag(s) for s in v)
        return sites if MID in sites else (*sites, MID)


class Choice(_Frozen):
    code: str
    label: str

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        return _check_tag(v)


class Catalog(_Frozen):
    agents: tuple[Agent, ...] = Field(min_length=1)
    maps: tuple[Map, ...] = Field(min_length=1)
    sides: tuple[Choice, ...] = Field(min_length=1)
    purposes: tuple[Choice, ...] = ()

    @model_validator(mode="after")
    def _unique_codes(self) -> Catalog:
        for name, items in (("agent", self.agents), ("map", self.maps)):
            codes = [i.code for i in items]
            dupes = {c for c in codes if codes.count(c) > 1}
            if dupes:
                raise ValueError(f"duplicate {name} codes: {sorted(dupes)}")
        return self

    @cached_property
    def _agents_by_code(self) -> dict[str, Agent]:
        return {a.code: a for a in self.agents}

    @cached_property
    def _maps_by_code(self) -> dict[str, Map]:
        return {m.code: m for m in self.maps}

    def agent(self, code: str) -> Agent:
        try:
            return self._agents_by_code[code]
        except KeyError:
            raise KeyError(f"unknown agent {code!r}") from None

    def map(self, code: str) -> Map:
        try:
            return self._maps_by_code[code]
        except KeyError:
            raise KeyError(f"unknown map {code!r}") from None

    def side_label(self, code: str) -> str:
        return next((s.label for s in self.sides if s.code == code), code)

    @classmethod
    def load(cls, path: Path) -> Catalog:
        with path.open(encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
        return cls.model_validate(raw)
