"""The pit of an outpost of size 5 and up: a pit dug into the ground beside the outpost, its head wall 330 m from the
outpost's centre, its axis running downhill (or in a seed's direction where the ground is flat). An adit leads from its
head wall toward the outpost.

From size 5 (FROM_SIZE) the walls carry boulders; from size 6 (TRENCH_FROM_SIZE) the pit is a trench instead: no
boulders, but buildings carved into its walls and standing on its floor, lamps, a street, and a second tunnel at its far
end. The buildings, the lamps and the boulders are the same in every pit.

The pit is part of the terrain (Terrain.add_pit), like a platform, and it follows from the seed and the size, so
nothing of it is saved. A ship cannot enter the pit (Navigation.ground_lid_at roofs it at the rim). Nothing here is
solid; presentation/scene/artificial/quarry_gl.py draws it.
"""

from __future__ import annotations
import math
import random
from dataclasses import dataclass
from typing import Tuple

from universe.bodies.terrain import Pit, Terrain
from universe.structure import seeds

FROM_SIZE = 5
TRENCH_FROM_SIZE = 6      # the pit becomes a trench: buildings, street and lamps, no boulders
WIDTH = 200.0             # m, across the axis
LENGTH = 1200.0           # m, along the axis, from the head wall
DEPTH = 60.0              # m, below the natural ground at the centre of the pit
HEAD_FROM_CENTRE = 330.0  # m, from the outpost's centre to the head wall: the annex, then 300 m of ground
SLOPE_STEP = 50.0         # m, the distance over which the slope of the natural ground is taken
BOULDER_COUNT = 60        # the rocks left standing in the walls, most of them low down
BOULDER_RADIUS = (25.0, 60.0)  # m
ADIT_LENGTH = 300.0       # m, from the head wall toward the outpost, straight, its far end dark
ADIT_WIDTH = 10.0         # m
ADIT_HEIGHT = 6.0         # m, from the floor of the pit
FLOOR_HEIGHT = 3.0        # m, of a building's floors
LAMP_COUNT = 40           # the lamps of the construction, scattered over the trench


@dataclass(frozen=True)
class Boulder:
    """A rock left standing in a wall, in the frame of the pit: `along` metres from the head wall, `across` the axis,
    `rise` above the floor (negative: sunk into it), its radius and the seed of its shape."""
    along: float
    across: float
    rise: float
    radius: float
    seed: int


def _boulders() -> Tuple[Boulder, ...]:
    """The rocks in the walls of every pit: most sunk partly into the floor, a few standing up to 6 m above it; each on
    a side wall or the far wall, set in by a fraction of its radius. The same in every quarry, whatever its seed."""
    generator = random.Random(seeds.of_text('quarry boulders'))
    out = []
    for index in range(BOULDER_COUNT):
        radius = generator.uniform(*BOULDER_RADIUS)
        if generator.random() < 0.9:
            rise = -radius * generator.uniform(0.1, 0.5)
        else:
            rise = generator.uniform(0.0, 6.0)
        inset = 0.15 * radius
        choice = generator.random()
        if choice < 0.4:
            along, across = generator.uniform(8.0, LENGTH - 8.0), WIDTH / 2.0 - inset
        elif choice < 0.8:
            along, across = generator.uniform(8.0, LENGTH - 8.0), -WIDTH / 2.0 + inset
        else:
            along, across = LENGTH - inset, generator.uniform(-WIDTH / 2.0 + 8.0, WIDTH / 2.0 - 8.0)
        out.append(Boulder(along, across, rise, radius, seeds.of_text(f'quarry boulder {index}')))
    return tuple(out)


BOULDERS = _boulders()


@dataclass(frozen=True)
class TrenchBuilding:
    """A building of a trench, on the wall of its side (`side` 1 or -1, its wall at across = side * WIDTH / 2): standing
    on the floor, half of its `depth` set into the rock, `height` high; `window` is the width of its windows, `built`
    tells whether it is built (its windows unlit, uninhabited) or only the hole in the wall. `colour` is its facade's
    pastel colour (FACADE_PALETTE)."""
    along: float
    side: int
    width: float
    height: float
    built: bool
    window: float
    depth: float
    colour: Tuple[int, int, int]


FACADE_PALETTE = ((236, 226, 206), (206, 226, 236), (214, 236, 220), (240, 214, 214), (240, 234, 200),
                  (222, 214, 236), (226, 226, 222), (232, 214, 190))  # pastel: cream, blue, mint, pink, yellow, ...


def _trench_buildings() -> Tuple[TrenchBuilding, ...]:
    generator = random.Random(seeds.of_text('trench buildings'))
    out = []
    for side in (1, -1):
        along = 10.0
        while along < LENGTH - 60.0:
            width = generator.uniform(6.0, 40.0)
            floors = generator.randint(1, 12)
            window = generator.uniform(1.0, 3.0)
            depth = generator.uniform(6.0, 30.0)
            colour = generator.choice(FACADE_PALETTE)
            built = generator.random() < 0.6
            out.append(TrenchBuilding(along, side, width, floors * FLOOR_HEIGHT, built, window, depth, colour))
            along += width + generator.uniform(3.0, 22.0)
    return tuple(out[::2])


def _trench_lamps() -> Tuple[Tuple[float, float], ...]:
    generator = random.Random(seeds.of_text('trench lamps'))
    return tuple((generator.uniform(5.0, LENGTH - 5.0), generator.uniform(-WIDTH / 2.0 + 4.0, WIDTH / 2.0 - 4.0))
                 for _ in range(LAMP_COUNT))


TRENCH_BUILDINGS = _trench_buildings()
TRENCH_LAMPS = _trench_lamps()


@dataclass(frozen=True)
class Quarry:
    """The pit of an outpost, and whether it is a trench (from size TRENCH_FROM_SIZE on)."""
    pit: Pit
    trench: bool = False

    @property
    def boulders(self) -> Tuple[Boulder, ...]:
        return () if self.trench else BOULDERS

    @property
    def buildings(self) -> Tuple[TrenchBuilding, ...]:
        return TRENCH_BUILDINGS if self.trench else ()

    @property
    def lamps(self) -> Tuple[Tuple[float, float], ...]:
        return TRENCH_LAMPS if self.trench else ()

    def point(self, along: float, across: float, height: float) -> Tuple[float, float, float]:
        """A point of the surface frame: `along` metres from the head wall into the pit (negative: out toward the
        outpost), `across` from the axis, `height` above the datum."""
        head_x = self.pit.x - self.pit.cos * self.pit.half_length
        head_z = self.pit.z - self.pit.sin * self.pit.half_length
        return (head_x + self.pit.cos * along - self.pit.sin * across, height,
                head_z + self.pit.sin * along + self.pit.cos * across)

    @staticmethod
    def place(terrain: Terrain, longitude: float, latitude: float, seed: int, trench: bool = False) -> Quarry:
        return Quarry(place_pit(terrain, longitude, latitude, seed), trench)


def place_pit(terrain: Terrain, longitude: float, latitude: float, seed: int) -> Pit:
    """The pit of the outpost at (longitude, latitude) of the terrain: its axis points downhill from the head wall."""
    def natural(x: float, z: float) -> float:
        return terrain.natural(x, z)

    slope_x = (natural(longitude + SLOPE_STEP, latitude) - natural(longitude - SLOPE_STEP, latitude)) / (2 * SLOPE_STEP)
    slope_z = (natural(longitude, latitude + SLOPE_STEP) - natural(longitude, latitude - SLOPE_STEP)) / (2 * SLOPE_STEP)
    norm = math.hypot(slope_x, slope_z)
    if norm > 1e-6:
        cos, sin = -slope_x / norm, -slope_z / norm
    else:
        angle = random.Random(seeds.derive(seed, 'quarry')).uniform(0.0, 2.0 * math.pi)
        cos, sin = math.cos(angle), math.sin(angle)
    centre_x = longitude + cos * (HEAD_FROM_CENTRE + LENGTH / 2.0)
    centre_z = latitude + sin * (HEAD_FROM_CENTRE + LENGTH / 2.0)
    return Pit(centre_x, centre_z, cos, sin, LENGTH / 2.0, WIDTH / 2.0, natural(centre_x, centre_z) - DEPTH)
