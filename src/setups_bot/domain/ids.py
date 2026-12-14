"""Human-friendly setup identifiers: <AGENT>-<MAP>-<SITE>-<NN>, e.g. KJ-ASC-B-03."""

from __future__ import annotations

import re

SETUP_CODE_RE = re.compile(r"^([A-Z0-9]{2,4})-([A-Z0-9]{2,4})-([A-Za-z0-9_]+)-(\d+)$")


def series_key(agent: str, map_code: str, site: str) -> str:
    """Counter namespace. Numbers are never reused, even after deletion."""
    return f"{agent}-{map_code}-{site.upper()}"


def format_code(agent: str, map_code: str, site: str, number: int) -> str:
    if number < 1:
        raise ValueError("setup number must be positive")
    return f"{series_key(agent, map_code, site)}-{number:02d}"


def normalize_code(raw: str) -> str | None:
    """Accepts user input like 'kj-asc-b-3' and returns 'KJ-ASC-B-03', or None if invalid."""
    candidate = raw.strip().upper()
    match = SETUP_CODE_RE.fullmatch(candidate)
    if not match:
        return None
    agent, map_code, site, number = match.groups()
    return format_code(agent, map_code, site, int(number))
