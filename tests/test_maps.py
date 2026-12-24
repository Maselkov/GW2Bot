"""The cache of map snippets. What they show: test_chat_links.py."""
import io

import pytest
from PIL import Image

import subject
from gw2bot import maps


def poi(poi_id):
    return {"_id": poi_id, "continent_id": 1, "floor": 1, "coord": [1200, 1000]}


@pytest.fixture
def session():
    tile = io.BytesIO()
    Image.new("RGB", (256, 256), "blue").save(tile, "png")
    return subject.FakeImageSession({"https://tiles.guildwars2.com/1/1/7/4/3.jpg": tile.getvalue()})


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(maps.time, "monotonic", lambda: now[0])
    return now


async def downloads(snippets, session, poi_id):
    """Whether getting a snippet downloaded tiles."""
    before = len(session.requests)
    assert await snippets.get(session, poi(poi_id))
    return len(session.requests) > before


async def test_kept_for_a_day(session, clock):
    snippets = maps.MapSnippets()
    first = await snippets.get(session, poi(1))
    clock[0] += maps.CACHE_TTL - 1
    assert not await downloads(snippets, session, 1)
    assert await snippets.get(session, poi(1)) == first
    # Using it doesn't extend that
    clock[0] += 1
    assert await downloads(snippets, session, 1)
    assert not await downloads(snippets, session, 1)


async def test_least_recently_used_is_dropped(session, clock, monkeypatch):
    monkeypatch.setattr(maps, "CACHE_SIZE", 2)
    snippets = maps.MapSnippets()
    for poi_id in 1, 2, 1, 3:
        await snippets.get(session, poi(poi_id))
    assert not await downloads(snippets, session, 1)
    assert not await downloads(snippets, session, 3)
    assert await downloads(snippets, session, 2)


async def test_failures_are_not_kept(session, clock):
    snippets = maps.MapSnippets()
    with pytest.raises(TimeoutError):
        await snippets.get(subject.FakeSession(TimeoutError()), poi(1))
    assert await snippets.get(subject.FakeImageSession({}), poi(1)) is None
    assert await downloads(snippets, session, 1)
