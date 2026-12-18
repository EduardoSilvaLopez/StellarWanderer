"""The blocks of a city in its basement, from size 13 (city_basement.py): groups of 3 x 3 blocks, one sector each, on
the grid of the blocks, the nearest to the middle first, so that the city is round and ragged at its edge. A block is
80 m, with 12 m streets between the blocks; the buildings stand round the edge of a block (12 of them, a pinwheel).
Some sectors build only some of their blocks, the rest small parks, and those build taller, for variety.

The number of sectors is the table's S's minus the sectors of size 12 (megapolis_generation.md). People are known by
their sector, so a growing city keeps every sector as it is and only adds new ones: there is one order of the cells,
a size is its first ones (a sector's place in the list is its number), and nothing inside a sector depends on the size.
Each sector's floors are scaled so that its usable floor holds the people it looks to hold (PEOPLE_PER_SECTOR,
M2_PER_PERSON, USABLE_SHARE): for the look only, the older sectors (the lower numbers, near the middle) more, with much
noise, so that the middle stands taller. A metro station stands in one sector out of STATION_EVERY each way, once the
sectors all round it are built, and stays. Places are in the city's frame, from the middle of the basement: x across the Vault's axis and z toward
the Vault, as city_streets.py. The same city in every haven of a size. Its map by sector and block, with their names,
is written by tools/city_map.py to common/design/city_maps.
From size 16 sectors are abandoned (ABANDONED, the table's T-): a share of them (SPECIAL_SHARE), mostly near the middle,
is rebuilt as one place as big as the sector (KINDS), where nobody lives, and the city takes as many new sectors more.
"""

from __future__ import annotations
import functools
import math
import random
from typing import Dict, NamedTuple, Tuple

BLOCK = 80.0              # m
DEPTH = 18.0              # m, of a building
STREET = 12.0             # m, between the blocks
OPENING = 6.0             # m, a gap in one side of some blocks
FLOOR = 3.0               # m
PITCH = BLOCK + STREET
SECTOR = 3 * PITCH        # m, a sector's side
FROM_SIZE = 13
OLDER_SECTORS = 124       # the sectors of size 12, outside the city
SECTORS = {13: 221, 14: 260, 15: 328, 16: 406, 17: 494, 18: 589}  # the table's S's
PEOPLE_PER_SECTOR = 4933
OLD_DENSITY = 1.8         # of PEOPLE_PER_SECTOR, how full the first sectors look
YOUNG_DENSITY = 0.75      # and the last ones
AGE_SCALE = 100.0         # sectors, over which the difference fades
DENSITY_NOISE = (0.7, 1.35)
ODD_SHARE = 0.07          # the sectors that ignore the rule
ODD_DENSITY = (0.5, 1.8)  # how much emptier or fuller they are
STATION_EVERY = 3         # one sector in this many, each way, has a metro station
M2_PER_PERSON = 40.0
USABLE_SHARE = 0.75
COLOURS = 6               # the building colours, chosen by the presentation
SPREAD = 0.6              # the edge of the city is ragged: a sector's distance counts up to this much more, at random
SPARSE_SHARE = 0.3        # the sectors with only some blocks built, the others parks, and taller
SPARSE_BLOCKS = (3, 5)    # how many blocks such a sector builds (of its 9)
TOWER_SHARE = 0.008       # of the buildings near the middle
TOWER_REACH = 1100.0      # m from the middle: where towers may stand
CELL_REACH = 40           # cells each way among which the sectors are ordered: far more than any city fills
ABANDONED = {16: 9, 17: 23, 18: 41}   # the sectors left when the city reaches the size (the table's T-)
SPECIAL_SHARE = 0.4                   # of them, rebuilt as a place of its own
SPECIAL_FOCUS = 400.0                 # m: how strongly those are near the middle
KINDS = ('Palace', 'Offices', 'Lake')
SEED = 7


class Building(NamedTuple):
    """A building's footprint, four corners in order, and its height and colour."""
    corners: Tuple[Tuple[float, float], ...]
    height: float
    colour: int


class Sector(NamedTuple):
    """A sector's centre, in metres from the middle of the city."""
    x: float
    z: float


class Station(NamedTuple):
    """A metro entrance on a crossing of the streets, in metres from the middle of the city."""
    x: float
    z: float
    along_x: bool    # whether its long side runs along x


class Special(NamedTuple):
    """A sector rebuilt as one place: its centre, in metres from the middle of the city, and its kind (of KINDS)."""
    x: float
    z: float
    kind: str


class Layout(NamedTuple):
    sectors: Tuple[Sector, ...]
    blocks: Tuple[Tuple[float, float], ...]          # the centres of the blocks
    parks: Tuple[Tuple[float, float], ...]           # the centres of the blocks left open, as parks
    buildings: Tuple[Building, ...]
    stations: Tuple[Station, ...]
    specials: Tuple[Special, ...]
    reach: float                                     # m, the farthest corner of the city from its middle


def _buildings_of(cx: float, cz: float, rng: random.Random) -> list:
    """The 12 buildings of a block (x0, z0, x1, z1), three along each side, the corners shared as a pinwheel."""
    half, out = BLOCK / 2.0, []
    opening_side = rng.randrange(4) if rng.random() < 0.6 else -1
    for side in range(4):
        length = BLOCK - DEPTH - (OPENING if side == opening_side else 0.0)
        widths = [rng.uniform(11.0, 26.0) for _ in range(3)]
        widths = [w * length / sum(widths) for w in widths]
        at = -half
        for i, width in enumerate(widths):
            a, b = at, at + width
            at = b + (OPENING if side == opening_side and i == 0 else 0.0)
            x0, z0, x1, z1 = ((a, -half, b, -half + DEPTH), (half - DEPTH, a, half, b),
                              (-b, half - DEPTH, -a, half), (-half, -b, -half + DEPTH, -a))[side]
            out.append((cx + x0, cz + z0, cx + x1, cz + z1))
    return out


@functools.lru_cache(maxsize=None)
def _cells() -> Tuple[Tuple[int, int], ...]:
    """The cells of the sectors' grid, in the order the city takes them."""
    cells = [(i, j) for i in range(-CELL_REACH, CELL_REACH + 1) for j in range(-CELL_REACH, CELL_REACH + 1)]
    cells.sort(key=lambda c: math.hypot(c[0], c[1])
               * (1.0 + SPREAD * random.Random(f'{SEED}:{c[0]}:{c[1]}:order').random()))
    return tuple(cells)


def _density(i: int, j: int, number: int) -> float:
    """How full the sector of a cell looks, as a share of PEOPLE_PER_SECTOR; `number` is its place in the order."""
    draw = random.Random(f'{SEED}:{i}:{j}:density')
    density = YOUNG_DENSITY + (OLD_DENSITY - YOUNG_DENSITY) * math.exp(-(number - 1) / AGE_SCALE)
    density *= draw.uniform(*DENSITY_NOISE)
    if draw.random() < ODD_SHARE:
        density *= draw.choice(ODD_DENSITY)
    return density


@functools.lru_cache(maxsize=None)
def _sector(i: int, j: int, number: int) -> Tuple[tuple, tuple, Tuple[Building, ...]]:
    """What stands in the sector of a cell: its blocks' centres, those left as parks, and its buildings."""
    sector = random.Random(f'{SEED}:{i}:{j}:sector')
    built = {(a, b) for a in (-1, 0, 1) for b in (-1, 0, 1)}
    if sector.random() < SPARSE_SHARE:
        built = set(sector.sample(sorted(built), sector.randint(*SPARSE_BLOCKS)))
    blocks, parks, raw = [], [], []
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            cx, cz = i * SECTOR + a * PITCH, j * SECTOR + b * PITCH
            blocks.append((cx, cz))
            if (a, b) not in built:
                parks.append((cx, cz))
                continue
            own = random.Random(f'{SEED}:{cx}:{cz}:block')
            paint = random.Random(f'{SEED}:{cx}:{cz}:paint')
            block_noise = own.uniform(0.75, 1.25)
            colour = paint.randrange(COLOURS)
            for corners in _buildings_of(cx, cz, own):
                height = block_noise * own.uniform(0.65, 1.4)     # relative: the sector's people set the floors
                if own.random() < TOWER_SHARE and math.hypot(cx, cz) < TOWER_REACH:
                    height *= own.uniform(2.2, 3.2)
                raw.append((corners, height, colour if paint.random() < 0.7 else paint.randrange(COLOURS)))
    target = PEOPLE_PER_SECTOR * _density(i, j, number) * M2_PER_PERSON / USABLE_SHARE

    def floors_of(k: float) -> list:
        return [max(2, round(height * k)) for _, height, _ in raw]

    def gross(k: float) -> float:
        return sum((c[2] - c[0]) * (c[3] - c[1]) * n for (c, _, _), n in zip(raw, floors_of(k)))

    low, high = 0.0, 200.0
    for _ in range(40):
        middle = (low + high) / 2.0
        low, high = (middle, high) if gross(middle) < target else (low, middle)
    buildings = tuple(Building(((x0, z0), (x1, z0), (x1, z1), (x0, z1)), n * FLOOR, colour)
                      for ((x0, z0, x1, z1), _, colour), n in zip(raw, floors_of(low)))
    return tuple(blocks), tuple(parks), buildings


def _stations(chosen: Tuple[Tuple[int, int], ...]) -> Tuple[Station, ...]:
    """The metro stations of a city of these cells."""
    cells = set(chosen)
    stations = []
    for i, j in chosen:
        if i % STATION_EVERY or j % STATION_EVERY:
            continue
        if not all((i + a, j + b) in cells for a in (-1, 0, 1) for b in (-1, 0, 1)):
            continue
        draw = random.Random(f'{SEED}:{i}:{j}:station')
        stations.append(Station(i * SECTOR + draw.choice((-0.5, 0.5)) * PITCH,
                                j * SECTOR + draw.choice((-0.5, 0.5)) * PITCH, draw.random() < 0.5))
    return tuple(stations)


def _count(size: int) -> int:
    """How many sectors the city of a size has: the table's, and as many more as it has special places."""
    return SECTORS[size] - OLDER_SECTORS + _special_count(size)


def _special_count(size: int) -> int:
    return round(SPECIAL_SHARE * sum(left for step, left in ABANDONED.items() if step <= size))


@functools.lru_cache(maxsize=None)
def _specials(size: int) -> Dict[Tuple[int, int], str]:
    """The cells of a city's special places and their kinds. Each size adds its own to those of the size before, among
    the sectors that size had, never next to another one nor where a station stands."""
    taken: Dict[Tuple[int, int], str] = {}

    def likelihood(cell: Tuple[int, int]) -> float:     # the key of a weighted draw: the higher, the sooner
        draw = random.Random(f'{SEED}:{cell[0]}:{cell[1]}:abandoned').random()
        return math.log(1.0 - draw) * math.exp(math.hypot(*cell) * SECTOR / SPECIAL_FOCUS)

    for step in sorted(ABANDONED):
        if step > size:
            break
        for i, j in sorted(_cells()[:_count(step - 1)], key=likelihood, reverse=True):
            if len(taken) == _special_count(step):
                break
            if i % STATION_EVERY == 0 and j % STATION_EVERY == 0:
                continue
            if any((i + a, j + b) in taken for a in (-1, 0, 1) for b in (-1, 0, 1)):
                continue
            taken[i, j] = KINDS[len(taken) % len(KINDS)]
    return taken


@functools.lru_cache(maxsize=None)
def layout(size: int) -> Layout:
    """The city of a size (FROM_SIZE and up): its sectors, in the order of their numbers, blocks and buildings."""
    chosen = _cells()[:_count(size)]
    specials = _specials(size)
    contents = []
    for number, (i, j) in enumerate(chosen, 1):
        blocks, parks, buildings = _sector(i, j, number)
        contents.append((blocks, blocks, ()) if (i, j) in specials else (blocks, parks, buildings))
    far = max(math.hypot(i, j) * SECTOR for i, j in chosen)
    return Layout(tuple(Sector(i * SECTOR, j * SECTOR) for i, j in chosen),
                  tuple(block for blocks, _, _ in contents for block in blocks),
                  tuple(park for _, parks, _ in contents for park in parks),
                  tuple(building for _, _, buildings in contents for building in buildings),
                  _stations(chosen),
                  tuple(Special(i * SECTOR, j * SECTOR, kind) for (i, j), kind in specials.items()),
                  far + SECTOR * math.sqrt(2) / 2)
