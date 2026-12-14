"""Free-text search over setups: '/find kj asc b retake turret'."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from setups_bot.catalog import Catalog
from setups_bot.domain.models import Setup


@dataclass(slots=True)
class Query:
    agents: set[str] = field(default_factory=set)
    maps: set[str] = field(default_factory=set)
    sites: set[str] = field(default_factory=set)
    sides: set[str] = field(default_factory=set)
    tags: set[str] = field(default_factory=set)  # purposes + utility: all must match
    unknown: list[str] = field(default_factory=list)

    @property
    def is_empty(self) -> bool:
        return not (self.agents or self.maps or self.sites or self.sides or self.tags)


def parse_query(text: str, catalog: Catalog) -> Query:
    agents = {a.code.lower(): a.code for a in catalog.agents}
    agents |= {a.hashtag.lower(): a.code for a in catalog.agents}
    maps = {m.code.lower(): m.code for m in catalog.maps}
    maps |= {m.name.lower(): m.code for m in catalog.maps}
    sites = {s.lower(): s for m in catalog.maps for s in m.sites}
    sides = {s.code.lower(): s.code for s in catalog.sides}
    sides |= {"atk": "attack", "def": "defense"}
    tags = {p.code.lower() for p in catalog.purposes}
    tags |= {u.lower() for a in catalog.agents for u in a.utility}

    query = Query()
    for raw in text.lower().replace("#", " ").replace(",", " ").split():
        if raw in agents:
            query.agents.add(agents[raw])
        elif raw in maps:
            query.maps.add(maps[raw])
        elif raw in sites:
            query.sites.add(sites[raw])
        elif raw in sides:
            query.sides.add(sides[raw])
        elif raw in tags:
            query.tags.add(raw)
        else:
            query.unknown.append(raw)
    return query


def matches(setup: Setup, query: Query) -> bool:
    return (
        (not query.agents or setup.agent in query.agents)
        and (not query.maps or setup.map in query.maps)
        and (not query.sites or setup.site in query.sites)
        and (not query.sides or setup.side in query.sides)
        and query.tags <= {t.lower() for t in (*setup.purposes, *setup.utility)}
    )


def search(setups: Iterable[Setup], query: Query) -> list[Setup]:
    return [s for s in setups if s.is_visible and matches(s, query)]
