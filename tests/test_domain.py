from __future__ import annotations

from collections.abc import Callable

import pytest

from setups_bot.catalog import Catalog
from setups_bot.domain import ids, render
from setups_bot.domain.models import Media, MediaKind, Setup, Status
from setups_bot.domain.search import parse_query, search
from setups_bot.domain.validation import ValidationError, validate_setup
from tests.conftest import FRIEND, OWNER_ID

CHAT_ID = -1001234567890


# ---- ids -------------------------------------------------------------------------------------


def test_format_code_pads_number() -> None:
    assert ids.format_code("KJ", "ASC", "b", 3) == "KJ-ASC-B-03"
    assert ids.format_code("KJ", "ASC", "Mid", 120) == "KJ-ASC-MID-120"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("kj-asc-b-3", "KJ-ASC-B-03"),
        (" KJ-ASC-B-03 ", "KJ-ASC-B-03"),
        ("nope", None),
        ("KJ-ASC-B", None),
    ],
)
def test_normalize_code(raw: str, expected: str | None) -> None:
    assert ids.normalize_code(raw) == expected


# ---- validation ------------------------------------------------------------------------------


def test_valid_setup_passes(catalog: Catalog, make_setup: Callable[..., Setup]) -> None:
    validate_setup(make_setup(), catalog)


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"media": ()}, "медіа"),
        ({"media": (Media(MediaKind.VIDEO, "v"),)}, "скріншот"),
        ({"site": "C"}, "сайт"),  # Ascent has no C site
        ({"side": "sideways"}, "сторону"),
        ({"utility": ("trapwire",)}, "агенту"),  # Cypher utility on Killjoy
        ({"description": "  "}, "порожнім"),
        ({"description": "x" * 701}, "задовгий"),
    ],
)
def test_invalid_setups_rejected(
    catalog: Catalog, make_setup: Callable[..., Setup], overrides: dict[str, object], fragment: str
) -> None:
    with pytest.raises(ValidationError, match=fragment):
        validate_setup(make_setup(**overrides), catalog)


def test_three_site_map_accepts_c(catalog: Catalog, make_setup: Callable[..., Setup]) -> None:
    validate_setup(make_setup(map="HVN", site="C"), catalog)


# ---- rendering -------------------------------------------------------------------------------


def test_hashtags_are_category_ordered(catalog: Catalog, make_setup: Callable[..., Setup]) -> None:
    setup = make_setup(utility=("turret", "alarmbot"), purposes=("retake", "anchor"))
    assert render.hashtags(setup, catalog) == [
        "#Killjoy",
        "#Ascent",
        "#B",
        "#defense",
        "#retake",
        "#anchor",
        "#turret",
        "#alarmbot",
    ]


def test_caption_escapes_html_and_credits_friends(
    catalog: Catalog, make_setup: Callable[..., Setup]
) -> None:
    setup = make_setup(code="KJ-ASC-B-01", description="<b>hack</b> & co", author=FRIEND)
    text = render.caption(setup, catalog, owner_id=OWNER_ID)
    assert "&lt;b&gt;hack&lt;/b&gt; &amp; co" in text
    assert "👤 @friend" in text
    assert len(text) <= 1024


def test_caption_hides_author_for_owner(catalog: Catalog, make_setup: Callable[..., Setup]) -> None:
    assert "👤" not in render.caption(make_setup(code="X"), catalog, owner_id=OWNER_ID)


def test_outdated_caption_is_marked(catalog: Catalog, make_setup: Callable[..., Setup]) -> None:
    text = render.caption(
        make_setup(code="KJ-ASC-B-01", status=Status.OUTDATED), catalog, owner_id=OWNER_ID
    )
    assert text.startswith("⚠️") and "#outdated" in text


def test_max_length_caption_fits_telegram_limit(
    catalog: Catalog, make_setup: Callable[..., Setup]
) -> None:
    agent = catalog.agent("KJ")
    setup = make_setup(
        code="KJ-ASC-MID-999",
        site="Mid",
        description="ш" * 700,
        purposes=tuple(p.code for p in catalog.purposes),
        utility=agent.utility,
        status=Status.OUTDATED,
        author=FRIEND,
    )
    assert len(render.caption(setup, catalog, owner_id=OWNER_ID)) <= 1024


def test_message_link() -> None:
    assert render.message_link(CHAT_ID, 7, 42) == "https://t.me/c/1234567890/7/42"
    assert render.message_link(CHAT_ID, None, 42) == "https://t.me/c/1234567890/42"


def _published(make_setup: Callable[..., Setup], n: int, **kw: object) -> Setup:
    return make_setup(
        code=f"KJ-ASC-{kw.get('site', 'B')}-{n:02d}",
        status=Status.PUBLISHED,
        thread_id=7,
        message_ids=(100 + n,),
        **kw,
    )


def test_index_groups_by_site_and_lists_outdated_last(
    catalog: Catalog, make_setup: Callable[..., Setup]
) -> None:
    setups = [
        _published(make_setup, 1, site="B"),
        _published(make_setup, 2, site="A", side="attack"),
        _published(make_setup, 3, site="B").with_(status=Status.OUTDATED),
        make_setup(status=Status.PENDING),  # never shown
    ]
    blocks = render.index_blocks(
        setups, agent_code="KJ", map_code="ASC", catalog=catalog, chat_id=CHAT_ID
    )
    assert "2 шт." in blocks[0]
    assert blocks[1].startswith("<b>A</b>") and blocks[2].startswith("<b>B</b>")
    assert "Неактуальні" in blocks[3] and "<s>" in blocks[3]


def test_empty_index(catalog: Catalog) -> None:
    blocks = render.index_blocks(
        [], agent_code="KJ", map_code="ASC", catalog=catalog, chat_id=CHAT_ID
    )
    assert "Поки порожньо" in blocks[-1]


def test_paginate_respects_limit_and_keeps_lines_whole() -> None:
    lines = [f"line {i:04d} " + "x" * 80 for i in range(200)]
    blocks = ["header", "\n".join(lines)]
    pages = render.paginate(blocks, limit=1000)
    assert len(pages) > 1
    assert all(len(p) <= 1000 for p in pages)
    rejoined = "\n".join(pages)
    assert all(line in rejoined for line in lines)


def test_tag_legend_mentions_every_agent(catalog: Catalog) -> None:
    legend = render.tag_legend(catalog)
    assert all(f"#{a.hashtag}" in legend for a in catalog.agents)


# ---- search ----------------------------------------------------------------------------------


def test_parse_query(catalog: Catalog) -> None:
    q = parse_query("kj Ascent b #retake turret def ???", catalog)
    assert q.agents == {"KJ"} and q.maps == {"ASC"} and q.sites == {"B"}
    assert q.sides == {"defense"} and q.tags == {"retake", "turret"}
    assert q.unknown == ["???"]


def test_search_filters(catalog: Catalog, make_setup: Callable[..., Setup]) -> None:
    a = _published(make_setup, 1, site="B")
    b = _published(make_setup, 2, site="A", side="attack", purposes=("execute",))
    hidden = make_setup(status=Status.PENDING)
    assert search([a, b, hidden], parse_query("kj b retake", catalog)) == [a]
    assert search([a, b, hidden], parse_query("attack", catalog)) == [b]
    assert search([a, b, hidden], parse_query("", catalog)) == [a, b]
