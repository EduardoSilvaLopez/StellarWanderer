"""The city basement of a haven of size 10 and up: the first step of the city's dome, a round dig 10 km across and 20 m
deep, beyond the far end of the Vault along its axis, its nearest edge at the end of the Vault's tunnel. Its floor is
concrete, with about twenty entrances to metro stations scattered on it at random (seeded): black patches, not dug.
From STREETS_FROM_SIZE the middle has the first streets (city_streets.py), and the entrances are the ones on them.
From DOME_FROM_SIZE the town is round and complete, a street with lamps leads from it to the Vault's tunnel, the wall
is thick, an unfinished dome stands on it (city_dome.py), laser turrets stand round it, and the airspace over it all
is closed (airspace.py).

It is part of the terrain like the Vault's pit (Terrain.add_pit), so nothing of it is saved. It has no boulders, and
from STREETS_FROM_SIZE no rocks either (Outpost.bare_pits). The far end of the Vault's tunnel runs on under the basement, so it is not
drawn as a tunnel of its own. presentation/scene/artificial/city_basement_gl.py draws it.
"""

from __future__ import annotations
import math
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, NamedTuple, Optional, Tuple

from universe.artifacts.settlements import city_streets
from universe.artifacts.settlements.airspace import BAN_MARGIN, Airspace
from universe.artifacts.settlements.excavation import HAVEN_VAULT_TUNNEL_LENGTH
from universe.artifacts.settlements.city_dome import FULL_RISE
from universe.bodies.terrain import Pit
from universe.structure import seeds

if TYPE_CHECKING:
    from universe.bodies.terrain import Terrain

FROM_SIZE = 10            # the haven size from which the city's basement is dug
RADIUS = 5000.0           # m: 10 km across
DEPTH = 20.0              # m, below the natural ground at the centre of the basement
STREETS_FROM_SIZE = 11
DOME_FROM_SIZE = 12
DOME_COMPLETE_FROM_SIZE = 13
WALL_THICKNESS = 10.0     # m, inward from the rim, from DOME_FROM_SIZE
TUNNEL_STREET = 16.0      # m, the width of the street to the tunnel
LAMP_STEP = 40.0          # m between two lamps of a side
LAMP_ASIDE = 10.0         # m from the middle of the street
LASER_COUNT = 12
LASER_LOOKS = 4           # textures of a turret's front
LASER_OUT = 20.0          # m beyond the rim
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


class Laser(NamedTuple):
    """A laser turret on the ground, its lenses facing (cos, sin), wearing the front texture `look`."""
    x: float
    z: float
    cos: float
    sin: float
    look: int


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
    """The basement's round pit, the metro entrances on its floor and the streets, if any yet; `tunnel` is the
    direction (an angle from x) of the Vault's tunnel from the centre."""
    pit: Pit
    holes: Tuple[MetroEntrance, ...]
    tunnel: float
    streets: Tuple[Street, ...] = ()
    domed: bool = False
    complete: bool = False    # the dome, if any
    lamps: Tuple[Tuple[float, float], ...] = ()
    lasers: Tuple[Laser, ...] = ()

    @property
    def wall_thickness(self) -> float:
        return WALL_THICKNESS if self.domed else 0.0

    @property
    def airspace(self) -> Optional[Airspace]:
        """The closed cylinder over a domed one, its top over the finished dome."""
        if not self.domed:
            return None
        top = self.pit.floor + DEPTH + FULL_RISE + BAN_MARGIN
        return Airspace(self.pit.x, self.pit.z, self.pit.half_length + BAN_MARGIN, top)

    @staticmethod
    def place(terrain: Terrain, vault: Pit, seed: int, size: int) -> CityBasement:
        """The basement beyond the far end of the Vault's pit `vault`, along its axis; its entrances from `seed`."""
        far_x = vault.x + vault.cos * vault.half_length
        far_z = vault.z + vault.sin * vault.half_length
        centre_x = far_x + vault.cos * (HAVEN_VAULT_TUNNEL_LENGTH + RADIUS)
        centre_z = far_z + vault.sin * (HAVEN_VAULT_TUNNEL_LENGTH + RADIUS)
        floor = terrain.natural(centre_x, centre_z) - DEPTH
        pit = Pit(centre_x, centre_z, 1.0, 0.0, RADIUS, RADIUS, floor, round=True, open=True)
        tunnel = math.atan2(-vault.sin, -vault.cos)
        if size < STREETS_FROM_SIZE:
            return CityBasement(pit, _holes(pit, seed, math.atan2(vault.sin, vault.cos)), tunnel)
        if size < DOME_FROM_SIZE:
            holes, streets = _town(pit, vault, False)
            return CityBasement(pit, holes, tunnel, streets)
        holes, streets = _town(pit, vault, True)
        road, lamps = _tunnel_street(pit, tunnel)
        return CityBasement(pit, holes, tunnel, streets + road, True, size >= DOME_COMPLETE_FROM_SIZE, lamps,
                            _lasers(pit, seed, tunnel))


def _town(pit: Pit, vault: Pit, rounded: bool) -> Tuple[Tuple[MetroEntrance, ...], Tuple[Street, ...]]:
    """The entrances and streets of city_streets, set in the middle of the basement and turned to the Vault's axis."""
    def place(x: float, z: float) -> Tuple[float, float]:
        return pit.x - x * vault.sin - z * vault.cos, pit.z + x * vault.cos - z * vault.sin

    across, along = (-vault.sin, vault.cos), (vault.cos, vault.sin)     # the town's x and z, either way round
    holes = tuple(MetroEntrance(*place(x, z), *(across if along_x else along))
                  for x, z, along_x in city_streets.entrances(rounded))
    streets = []
    for x0, x1, z0, z1 in city_streets.round_streets() if rounded else city_streets.streets():
        along_x = x1 - x0 > z1 - z0
        length, width = (x1 - x0, z1 - z0) if along_x else (z1 - z0, x1 - x0)
        streets.append(Street(*place((x0 + x1) / 2.0, (z0 + z1) / 2.0), *(across if along_x else along),
                              length / 2.0, width / 2.0))
    if rounded:
        streets += _ring(pit, city_streets.ROUND_RADIUS, city_streets.RING_PARTS)
    return holes, tuple(streets)


def _ring(pit: Pit, radius: float, parts: int) -> list:
    """The street round the round town, in straight pieces."""
    step = 2.0 * math.pi / parts
    half = radius * math.sin(step / 2.0) + city_streets.STREET / 2.0
    middle = radius * math.cos(step / 2.0)
    out = []
    for k in range(parts):
        a = (k + 0.5) * step
        out.append(Street(pit.x + middle * math.cos(a), pit.z + middle * math.sin(a), -math.sin(a), math.cos(a),
                          half, city_streets.STREET / 2.0))
    return out


def _tunnel_street(pit: Pit, tunnel: float) -> Tuple[Tuple[Street, ...], Tuple[Tuple[float, float], ...]]:
    """The street from the town to the mouth of the Vault's tunnel, and the lamps along it."""
    cos, sin = math.cos(tunnel), math.sin(tunnel)
    start, end = city_streets.ROUND_RADIUS, pit.half_length - WALL_THICKNESS - 2.0
    middle = 0.5 * (start + end)
    road = Street(pit.x + middle * cos, pit.z + middle * sin, cos, sin, 0.5 * (end - start), TUNNEL_STREET / 2.0)
    lamps = []
    along = start + LAMP_STEP / 2.0
    while along < end - 5.0:
        for side in (-LAMP_ASIDE, LAMP_ASIDE):
            lamps.append((pit.x + along * cos - side * sin, pit.z + along * sin + side * cos))
        along += LAMP_STEP
    return (road,), tuple(lamps)


def _lasers(pit: Pit, seed: int, tunnel: float) -> Tuple[Laser, ...]:
    """The turrets round the wall, none over the tunnel, each front as often as the others, in a seeded order."""
    looks = [k % LASER_LOOKS for k in range(LASER_COUNT)]
    random.Random(seeds.derive(seed, 'city basement lasers')).shuffle(looks)
    step = 2.0 * math.pi / LASER_COUNT
    out = []
    for k, look in enumerate(looks):
        a = tunnel + (k + 0.5) * step
        reach = pit.half_length + LASER_OUT
        out.append(Laser(pit.x + reach * math.cos(a), pit.z + reach * math.sin(a), math.cos(a), math.sin(a), look))
    return tuple(out)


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
