"""The quarry of a size-5 outpost: a pit dug into the ground beside the outpost, its head wall 330 m from the outpost's
centre, its axis running downhill (or in a seed's direction where the ground is flat). Its boulders are left in its
walls, and an adit leads from its head wall toward the outpost.

The pit is part of the terrain (Terrain.add_pit), like a platform, and it follows from the seed and the size, so
nothing of it is saved; the boulders and the adit are the same in every quarry. A ship cannot enter the pit (Navigation.ground_lid_at roofs it at the rim). The boulders are
not solid, and the adit is not drawn by the terrain: presentation/scene/artificial/quarry_gl.py draws them.
"""

from __future__ import annotations
import math
import random
from dataclasses import dataclass
from typing import Tuple

from universe.bodies.terrain import Pit, Terrain
from universe.structure import seeds

FROM_SIZE = 5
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
    """The rocks in the walls of every pit: most sunk partly into the floor, a few standing up to 6 m above it; each on a
    side wall or the far wall, set in by a fraction of its radius. The same in every quarry, whatever its seed."""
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
class Quarry:
    """The pit of an outpost. Its boulders (BOULDERS) and its adit are the same for every quarry."""
    pit: Pit

    def point(self, along: float, across: float, height: float) -> Tuple[float, float, float]:
        """A point of the surface frame: `along` metres from the head wall into the pit (negative: out toward the
        outpost), `across` from the axis, `height` above the datum."""
        head_x = self.pit.x - self.pit.cos * self.pit.half_length
        head_z = self.pit.z - self.pit.sin * self.pit.half_length
        return (head_x + self.pit.cos * along - self.pit.sin * across, height,
                head_z + self.pit.sin * along + self.pit.cos * across)

    @staticmethod
    def place(terrain: Terrain, longitude: float, latitude: float, seed: int) -> Quarry:
        return Quarry(place_pit(terrain, longitude, latitude, seed))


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
