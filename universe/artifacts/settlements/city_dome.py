"""The dome over a city basement (city_basement.py): a spherical cap on the wall, glazed in squares (seen from
above). Unfinished at a haven of size 12, built only partway up; complete from a city on. The same in every one.
presentation/scene/artificial/city_dome_gl.py draws it.
"""

from __future__ import annotations
import functools
import math
import random
from typing import NamedTuple, Tuple

FULL_RISE = 1500.0        # m, the finished dome's height over the ground
BUILT_RISE = 750.0        # m, how high it is built
PANE = 200.0              # m, the side of a square, seen from above
FRAME_AHEAD = 80.0        # m of height the bare frame runs ahead of the glass
SQUARES_SEED = 4


class Square(NamedTuple):
    """One square of the dome: its corners (x, z) from the dome's axis, and whether its glass is in."""
    corners: Tuple[Tuple[float, float], ...]
    glazed: bool


def height(r: float, foot: float) -> float:
    """The dome's height over the ground at `r` metres from its axis; `foot` is the radius it stands on."""
    sphere = (foot ** 2 + FULL_RISE ** 2) / (2.0 * FULL_RISE)
    return math.sqrt(sphere ** 2 - min(r, foot) ** 2) - (sphere - FULL_RISE)


@functools.lru_cache(maxsize=None)
def squares(foot: float, complete: bool) -> Tuple[Square, ...]:
    """What is built of the dome: all of it if `complete`, else whole low down and ragged toward its upper edge."""
    generator = random.Random(SQUARES_SEED)
    out = []
    count = int(foot // PANE) + 1
    for i in range(-count, count):
        for j in range(-count, count):
            nearest = math.hypot(min(abs(i), abs(i + 1)) * PANE, min(abs(j), abs(j + 1)) * PANE)
            if nearest >= foot:
                continue
            rise = height(math.hypot((i + 0.5) * PANE, (j + 0.5) * PANE), foot)
            chance = generator.random()
            if complete:
                share = 1.0
            elif rise > BUILT_RISE + FRAME_AHEAD:
                continue
            else:
                share = 0.99 if rise < 0.82 * BUILT_RISE else 0.7 if rise < BUILT_RISE else 0.15
            corners = tuple((a * PANE, b * PANE) for a, b in ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)))
            out.append(Square(corners, chance < share))
    return tuple(out)
