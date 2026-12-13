"""The city basement of a haven of size 10 and up: the first step of the city's dome, a round dig 10 km across and 20 m
deep, beyond the far end of the Vault along its axis, its nearest edge at the end of the Vault's tunnel. Its floor is
concrete, with about twenty entrances to metro stations scattered on it at random (seeded): black patches, not dug.
From STREETS_FROM_SIZE the middle has the first streets (city_streets.py), and the entrances are the ones on them.

It is part of the terrain like the Vault's pit (Terrain.add_pit), so nothing of it is saved. It has no boulders, and
from STREETS_FROM_SIZE no rocks either (Outpost.bare_pits). The far end of the Vault's tunnel runs on under the basement, so it is not
drawn as a tunnel of its own. presentation/scene/artificial/city_basement_gl.py draws it.
"""

from __future__ import annotations
import math
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple, Tuple

from universe.artifacts.settlements import city_streets
from universe.artifacts.settlements.excavation import HAVEN_ADIT_LENGTH
from universe.bodies.terrain import Pit
from universe.structure import seeds

if TYPE_CHECKING:
    from universe.bodies.terrain import Terrain

FROM_SIZE = 10            # the haven size from which the city's basement is dug
RADIUS = 5000.0           # m: 10 km across
DEPTH = 20.0              # m, below the natural ground at the centre of the basement
STREETS_FROM_SIZE = 11
HOLE_COUNT = 20
HOLE_LENGTH = 6.0         # m
HOLE_WIDTH = 3.0          # m
HOLE_SPACING = 400.0      # m between the centres of two holes
HOLE_REACH = 0.8          # the holes lie within this share of the radius


class MetroEntrance(NamedTuple):
    """Where a metro entrance is on the floor, HOLE_LENGTH long in the direction (cos, sin)."""
    x: float
    z: float
    cos: float
    sin: float


class Street(NamedTuple):
    """A street on the floor: a rectangle about (x, z), its length in the direction (cos, sin)."""
    x: float
    z: float
    cos: float
    sin: float
    half_length: float
    half_width: float


@dataclass(frozen=True)
class CityBasement:
    """The basement's round pit, the metro entrances on its floor and the streets, if any yet."""
    pit: Pit
    holes: Tuple[MetroEntrance, ...]
    streets: Tuple[Street, ...] = ()

    @staticmethod
    def place(terrain: Terrain, vault: Pit, seed: int, size: int) -> CityBasement:
        """The basement beyond the far end of the Vault's pit `vault`, along its axis; its entrances from `seed`."""
        far_x = vault.x + vault.cos * vault.half_length
        far_z = vault.z + vault.sin * vault.half_length
        centre_x = far_x + vault.cos * (HAVEN_ADIT_LENGTH + RADIUS)
        centre_z = far_z + vault.sin * (HAVEN_ADIT_LENGTH + RADIUS)
        floor = terrain.natural(centre_x, centre_z) - DEPTH
        pit = Pit(centre_x, centre_z, 1.0, 0.0, RADIUS, RADIUS, floor, round=True, open=True)
        if size < STREETS_FROM_SIZE:
            return CityBasement(pit, _holes(pit, seed, math.atan2(vault.sin, vault.cos)))
        return CityBasement(pit, *_town(pit, vault))


def _town(pit: Pit, vault: Pit) -> Tuple[Tuple[MetroEntrance, ...], Tuple[Street, ...]]:
    """The entrances and streets of city_streets, set in the middle of the basement and turned to the Vault's axis."""
    def place(x: float, z: float) -> Tuple[float, float]:
        return pit.x - x * vault.sin - z * vault.cos, pit.z + x * vault.cos - z * vault.sin

    across, along = (-vault.sin, vault.cos), (vault.cos, vault.sin)     # the town's x and z, either way round
    holes = tuple(MetroEntrance(*place(x, z), *(across if along_x else along))
                  for x, z, along_x in city_streets.entrances())
    streets = []
    for x0, x1, z0, z1 in city_streets.streets():
        along_x = x1 - x0 > z1 - z0
        length, width = (x1 - x0, z1 - z0) if along_x else (z1 - z0, x1 - x0)
        streets.append(Street(*place((x0 + x1) / 2.0, (z0 + z1) / 2.0), *(across if along_x else along),
                              length / 2.0, width / 2.0))
    return holes, tuple(streets)


def _holes(pit: Pit, seed: int, axis: float) -> Tuple[MetroEntrance, ...]:
    """The metro entrances: random places within the basement, each parallel or perpendicular to the Vault's axis
    (the angle `axis`), no two closer than HOLE_SPACING. Made from the seed alone."""
    generator = random.Random(seeds.derive(seed, 'city basement holes'))
    centres: list = []
    holes: list = []
    while len(holes) < HOLE_COUNT:
        reach = HOLE_REACH * RADIUS * math.sqrt(generator.random())
        angle = generator.uniform(0.0, 2.0 * math.pi)
        x = pit.x + reach * math.cos(angle)
        z = pit.z + reach * math.sin(angle)
        if any(math.hypot(x - cx, z - cz) < HOLE_SPACING for cx, cz in centres):
            continue
        direction = axis + (0.5 * math.pi if generator.random() < 0.5 else 0.0)
        centres.append((x, z))
        holes.append(MetroEntrance(x, z, math.cos(direction), math.sin(direction)))
    return tuple(holes)
