"""The first streets of the city, in the middle of the city basement of a haven of size 11 and up
(city_basement.py): a grid of pedestrian streets of uneven length round an irregular town of about 1 km2, its blocks
still unbuilt, and the metro entrances on them, beside crossings.

From city_basement.DOME_FROM_SIZE the town is round, bigger and complete (round_streets). From size 13 the city is
the blocks of city_blocks.py instead, and only sizes 11 and 12 use this module.

The same town in every haven, as the Vault's layouts are. Places are in the town's frame: metres from the middle of the
basement, x across the Vault's axis and z toward the Vault. The rules of blocks and streets (user's design):
temp/ideas/haven_size11/blocks.md.
"""

from __future__ import annotations
import functools
import math
import random
from typing import List, Optional, Tuple

BLOCK = 80.0              # m, the side of a physical block, the standard
STREET = 12.0             # m, for walkers and bicycles only
PITCH = BLOCK + STREET
REACH = math.sqrt(1.0e6 / math.pi)  # m, of a round town of 1 km2
RAGGED = 1.6 * BLOCK      # m, how far a street may run past the town's border, or stop short of it
ENTRANCES = 8
ENTRANCE_SPACING = 300.0  # m, the least between two
FROM_CROSSING = 20.0      # m, along the street
FROM_MIDDLE = 4.0         # m, off the street's middle line, so that the way stays free
ROUND_RADIUS = 1130.0     # m, of the round town: 4 km2
RING_PARTS = 96           # straight pieces of the street round it
STREETS_SEED = 11
ENTRANCES_SEED = 7

Rect = Tuple[float, float, float, float]    # x0, x1, z0, z1
Entrance = Tuple[float, float, bool]        # x, z, its long side along x


def _border(angle: float) -> float:
    """How far the town reaches from its middle in a direction: a lumpy round."""
    return REACH * (1.0 + 0.18 * math.sin(2.0 * angle + 0.7) + 0.12 * math.sin(3.0 * angle + 2.1)
                    + 0.06 * math.sin(5.0 * angle + 4.0))


def _chord(offset: float, along_z: bool) -> Optional[Tuple[float, float]]:
    """The first and last point inside the border of the line at `offset` from the middle, None if it misses."""
    inside = []
    for step in range(-900, 901):
        x, z = (offset, float(step)) if along_z else (float(step), offset)
        if math.hypot(x, z) <= _border(math.atan2(z, x)):
            inside.append(float(step))
    return (inside[0], inside[-1]) if inside else None


@functools.lru_cache(maxsize=None)
def streets() -> Tuple[Rect, ...]:
    """A street ends where it likes, but always crosses the middle of its chord, so that the town hangs together."""
    generator = random.Random(STREETS_SEED)
    out: List[Rect] = []
    for along_z in (False, True):
        for k in range(-9, 10):
            offset = (k + 0.5) * PITCH
            ends = _chord(offset, along_z)
            if ends is None or ends[1] - ends[0] < PITCH:
                continue
            low = ends[0] + generator.uniform(-RAGGED, RAGGED)
            high = ends[1] + generator.uniform(-RAGGED, RAGGED)
            half = STREET / 2.0
            out.append((offset - half, offset + half, low, high) if along_z
                       else (low, high, offset - half, offset + half))
    return tuple(out)


@functools.lru_cache(maxsize=None)
def round_streets() -> Tuple[Rect, ...]:
    """The grid of the round town, every street from side to side."""
    out: List[Rect] = []
    half = STREET / 2.0
    for k in range(-13, 13):
        offset = (k + 0.5) * PITCH
        if abs(offset) >= ROUND_RADIUS - PITCH / 2.0:
            continue
        end = math.sqrt(ROUND_RADIUS ** 2 - offset ** 2)
        out.append((offset - half, offset + half, -end, end))
        out.append((-end, end, offset - half, offset + half))
    return tuple(out)


@functools.lru_cache(maxsize=None)
def entrances(rounded: bool = False) -> Tuple[Entrance, ...]:
    generator = random.Random(ENTRANCES_SEED)
    listed = round_streets() if rounded else streets()
    ways = [r for r in listed if r[1] - r[0] > r[3] - r[2]]     # along x
    cross = [r for r in listed if r not in ways]                # along z
    crossings = [((c[0] + c[1]) / 2.0, (w[2] + w[3]) / 2.0, w, c) for w in ways for c in cross
                 if w[0] <= c[0] and c[1] <= w[1] and c[2] <= w[2] and w[3] <= c[3]]
    generator.shuffle(crossings)
    out: List[Entrance] = []
    for x, z, way, street in crossings:
        along_x = generator.random() < 0.5
        step, off = generator.choice((-1, 1)) * FROM_CROSSING, generator.choice((-1, 1)) * FROM_MIDDLE
        px, pz = (x + step, z + off) if along_x else (x + off, z + step)
        rect = way if along_x else street
        if not (rect[0] + 3 <= px <= rect[1] - 3 and rect[2] <= pz <= rect[3]):
            continue
        if any(math.hypot(px - ox, pz - oz) < ENTRANCE_SPACING for ox, oz, _ in out):
            continue
        out.append((px, pz, along_x))
        if len(out) == ENTRANCES:
            break
    return tuple(out)
