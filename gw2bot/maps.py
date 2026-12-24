"""Map snippets: where a point of interest is, from the game's map tiles
(https://wiki.guildwars2.com/wiki/API:Tile_service)."""
import asyncio
import io
import time

import aiohttp
from PIL import Image, ImageDraw

TILE_URL = "https://tiles.guildwars2.com/{continent}/{floor}/{zoom}/{x}/{y}.jpg"
TILE_SIZE = 256
# Where a pixel is one unit of the API's coordinates. The same for every
# continent, whatever the API's max_zoom and continent_dims say. Also the
# only zoom with the detailed map: further out, most areas are painted over
# like unexplored ones in the game
ZOOM = 7
# Discord shows it at about half this size, and in full when clicked
SNIPPET_SIZE = (1024, 640)
# The floor with the most tiles. Some points of interest are on floors that
# have none
FALLBACK_FLOOR = 1
TIMEOUT = aiohttp.ClientTimeout(total=10)
# Finished snippets kept in memory, about 200 KB each
CACHE_SIZE = 100
# Seconds. The map's art changes with game updates
CACHE_TTL = 24 * 60 * 60


class MapSnippets:
    """Map snippets by point of interest. The most recently used are kept:
    the same few waypoints (world bosses, meta events) are posted often."""

    def __init__(self):
        # {POI id: (expiry, JPEG bytes)}, the least recently used first
        self._cache = {}

    async def get(self, session, poi):
        """See map_snippet. Areas without a map and errors aren't kept."""
        expiry, snippet = self._cache.pop(poi["_id"], (0, None))
        if time.monotonic() >= expiry:
            snippet = await map_snippet(session, poi)
            if snippet is None:
                return None
            expiry = time.monotonic() + CACHE_TTL
            # Another message's may have been added in the meantime
            self._cache.pop(poi["_id"], None)
        self._cache[poi["_id"]] = expiry, snippet
        while len(self._cache) > CACHE_SIZE:
            del self._cache[next(iter(self._cache))]
        return snippet


async def fetch_tile(session, url):
    """A tile's bytes, or None if there's no such tile."""
    async with session.get(url, timeout=TIMEOUT) as response:
        # The service answers 403 or 404 for areas without a map
        if response.status in (403, 404):
            return None
        response.raise_for_status()
        return await response.read()


async def map_snippet(session, poi):
    """The map around a cached point of interest, which is marked in the
    middle, as JPEG bytes. None if the area has no map."""
    width, height = SNIPPET_SIZE
    center_x, center_y = (round(c) for c in poi["coord"])
    left, top = center_x - width // 2, center_y - height // 2
    center = center_x // TILE_SIZE, center_y // TILE_SIZE
    tiles = [
        (x, y)
        for x in range(left // TILE_SIZE, (left + width - 1) // TILE_SIZE + 1)
        for y in range(top // TILE_SIZE, (top + height - 1) // TILE_SIZE + 1)
        if x >= 0 and y >= 0
    ]
    for floor in dict.fromkeys((poi["floor"], FALLBACK_FLOOR)):
        def fetch(tile, floor=floor):
            return fetch_tile(session, TILE_URL.format(
                continent=poi["continent_id"], floor=floor, zoom=ZOOM, x=tile[0], y=tile[1]))

        center_image = await fetch(center)
        if center_image is None:
            continue
        others = [tile for tile in tiles if tile != center]
        images = dict(zip(others, await asyncio.gather(*map(fetch, others))))
        images[center] = center_image
        # Relative to the snippet
        placed = [((x * TILE_SIZE - left, y * TILE_SIZE - top), image)
                  for (x, y), image in images.items() if image]
        return await asyncio.get_running_loop().run_in_executor(None, _render, placed)
    return None


def _render(tiles):
    snippet = Image.new("RGB", SNIPPET_SIZE)
    for position, tile in tiles:
        snippet.paste(Image.open(io.BytesIO(tile)), position)
    # Drawn larger, then scaled down, for smooth edges
    size, factor = 56, 4
    marker = Image.new("RGBA", (size * factor, size * factor))
    draw = ImageDraw.Draw(marker)
    for radius, color in (28, "black"), (24, "white"), (16, "black"), (12, "#e02020"):
        middle, r = size * factor / 2, radius * factor
        draw.ellipse((middle - r, middle - r, middle + r - 1, middle + r - 1), fill=color)
    marker = marker.resize((size, size), Image.Resampling.LANCZOS)
    snippet.paste(marker, tuple((side - size) // 2 for side in SNIPPET_SIZE), marker)
    output = io.BytesIO()
    snippet.save(output, "jpeg", quality=90)
    return output.getvalue()
