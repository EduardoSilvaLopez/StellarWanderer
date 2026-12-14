"""The pit of an outpost of size 5 and up: a pit dug into the ground beside the outpost, its axis running downhill (or
in a seed's direction where the ground is flat). An adit leads from its head wall toward the outpost.

From size 5 (FROM_SIZE) the walls carry boulders; from size 6 (TRENCH_FROM_SIZE) the pit is a trench instead: no
boulders, but buildings carved into its walls and standing on its floor, lamps, a street, and a second tunnel at its far
end. The buildings, the lamps and the boulders are the same in every pit.

From size 7 (HAVEN_FROM_SIZE) the trench is the Vault, the finished habitat of a haven (the words are in
common/design/haven_terms.md), under a glass roof (drawn by excavation_gl; for a ship it is a block, see Pit.roof). It
is twice the trench in length and width, and its head wall is further out, so that the longer adit (the Dock Tunnel)
ends under the Docks.
Sizes 7 to 12 (HAVEN_LAST_SIZE) are six definitions of it, each built without what the smaller ones lack: from size 12
down, no obelisks, fewer free-standing buildings with parks in their place, none of them, half the wall buildings, no
park at all. The layout is the same in every haven of a size; only the posters differ.

The pit is part of the terrain (Terrain.add_pit), like a platform, and it follows from the seed and the size, so
nothing of it is saved. A ship cannot enter the pit (Navigation.ground_lid_at roofs it at the rim). Nothing here is
solid; presentation/scene/artificial/excavation_gl.py draws it.
"""

from __future__ import annotations
import math
import random
from dataclasses import dataclass
from typing import Optional, Tuple

from universe.bodies.terrain import Pit, Terrain
from universe.structure import seeds

FROM_SIZE = 5
TRENCH_FROM_SIZE = 6      # the pit becomes a trench: buildings, street and lamps, no boulders
HAVEN_FROM_SIZE = 7       # the trench is the haven's Vault: finished, roofed with glass
HAVEN_ROOF_RISE = 72.0    # m, the glass vault's height above the rim at the middle of the pit
HAVEN_LAST_SIZE = 12      # the biggest haven; bigger settlements look the same
HAVEN_PARKS_FROM_SIZE = 8           # below it the floor is bare paving
HAVEN_WALLS_FULL_FROM_SIZE = 9      # below it only half of the wall buildings are built
HAVEN_BUILDINGS_FROM_SIZE = 10      # below it no free-standing buildings: parks stand in their place
HAVEN_ALL_BUILDINGS_FROM_SIZE = 11  # below it some free-standing buildings are parks instead
HAVEN_OBELISKS_FROM_SIZE = 12       # below it the plazas are parks
HAVEN_BLOCK = 90.0        # m, the height above the rim of the block a ship may not enter (vault and rim slope)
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
HAVEN_WIDTH = 400.0       # m, the haven's Vault across the axis
HAVEN_LENGTH = 2400.0     # m, along the axis
HAVEN_ADIT_LENGTH = 600.0           # m, a haven's Dock Tunnel
HAVEN_VAULT_TUNNEL_LENGTH = 2000.0  # m, from the far end of the Vault to the city basement
HAVEN_HEAD_FROM_CENTRE = 630.0      # m: the Dock Tunnel ends under the Docks
HAVEN_PATH = 90.0         # m, from the axis, the side path on each side of the street
HAVEN_PATH_HALF = 4.0     # m, half its width
# the two bands of blocks on each side of the path: from and to (m from the axis), and the floors of the near row
HAVEN_BANDS = ((11.0, 85.0, (4, 10)), (95.0, 168.0, (14, 24)))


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
    a side wall or the far wall, set in by a fraction of its radius. The same in every excavation, whatever its seed."""
    generator = random.Random(seeds.of_text('excavation boulders'))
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
        out.append(Boulder(along, across, rise, radius, seeds.of_text(f'excavation boulder {index}')))
    return tuple(out)


BOULDERS = _boulders()


@dataclass(frozen=True)
class TrenchBuilding:
    """A building of a trench, on the wall of its side (`side` 1 or -1, its wall at across = side * half width): standing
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
    embed: float = 0.5   # the part of its depth that is in the rock; the rest stands out of the wall

    @property
    def standing(self) -> float:
        """How far it stands out of the wall, in metres."""
        return self.depth * (1.0 - self.embed)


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


def _dense_buildings() -> Tuple[TrenchBuilding, ...]:
    """A haven's buildings on the walls: close together, all built, 8 to 20 floors."""
    generator = random.Random(seeds.of_text('haven wall buildings'))
    out = []
    for side in (1, -1):
        along = 4.0
        while along < HAVEN_LENGTH - 30.0:
            width = generator.uniform(8.0, 30.0)
            out.append(TrenchBuilding(along + width / 2.0, side, width, generator.randint(8, 20) * FLOOR_HEIGHT, True,
                                      generator.uniform(1.0, 3.0), generator.uniform(12.0, 34.0),
                                      generator.choice(FACADE_PALETTE), generator.uniform(0.2, 0.8)))
            along += width + generator.uniform(0.0, 2.5)
    return tuple(out)


@dataclass(frozen=True)
class HavenBuilding:
    """A building standing free on a haven's floor: from `along0` to `along1` and `across0` to `across1`, `height`
    high, its facade tinted `colour` (FACADE_PALETTE)."""
    along0: float
    along1: float
    across0: float
    across1: float
    height: float
    colour: Tuple[int, int, int]


@dataclass(frozen=True)
class HavenGround:
    """A rectangle of a haven's floor laid with paving or lawn (`lawn`), tinted `colour` (an index of LAWNS)."""
    along0: float
    along1: float
    across0: float
    across1: float
    lawn: bool
    colour: int


@dataclass(frozen=True)
class HavenTree:
    """A tree of a haven: its place, height, the crown's half width and the colour of its leaves (an index of LAWNS)."""
    along: float
    across: float
    height: float
    radius: float
    colour: int


@dataclass(frozen=True)
class HavenLake:
    """A small lake in a haven's lawn: an ellipse about (`along`, `across`) with these half axes."""
    along: float
    across: float
    half_along: float
    half_across: float


@dataclass(frozen=True)
class HavenLayout:
    """What stands on a haven's floor besides the street and the wall buildings."""
    buildings: Tuple[HavenBuilding, ...]
    ground: Tuple[HavenGround, ...]
    trees: Tuple[HavenTree, ...]
    obelisks: Tuple[Tuple[float, float], ...]   # (along, across)
    lakes: Tuple[HavenLake, ...]
    boards: Tuple[Tuple[float, int], ...]       # poster boards: (along, side), facing the street
    lamps: Tuple[Tuple[float, float], ...]      # street lamps: (along, across)


LAWNS = 4                  # the number of greens a lawn or crown is tinted with (the drawing has the colours)
STREET_HALF = 6.0          # m, half the width of the street
HAVEN_BOARD_EVERY = 160.0  # m, between the poster boards, along both sides in turn
HAVEN_LAMP_EVERY = 36.0    # m, between the street lamps, alternating sides


@dataclass(frozen=True)
class _Block:
    """A stretch of one band of one side of a haven's street: what it holds at the biggest size (`kind`), and a draw
    (`rank`) that decides, among the blocks of one kind, which change first when the haven is smaller."""
    side: int
    band: int       # an index of HAVEN_BANDS
    along0: float
    along1: float
    kind: str
    rank: float


def _haven_blocks() -> Tuple[_Block, ...]:
    """Each band of each side of the street in blocks 50 to 110 m long, at most two plazas in each (more are lakes)."""
    generator = random.Random(seeds.of_text('haven layout'))
    out = []
    for side in (1, -1):
        for band in range(len(HAVEN_BANDS)):
            along = 8.0
            plazas = 0
            while along < HAVEN_LENGTH - 40.0:
                a0, a1 = along, min(along + generator.uniform(50.0, 110.0), HAVEN_LENGTH - 36.0)
                kind = generator.choices(('buildings', 'park', 'plaza', 'lake'), (4, 3, 1, 2))[0]
                if kind == 'plaza':
                    plazas += 1
                    if plazas > 2:
                        kind = 'lake'
                out.append(_Block(side, band, a0, a1, kind, generator.random()))
                along = a1 + generator.uniform(6.0, 12.0)
    return tuple(out)


def _kind_at(block: _Block, size: int) -> str:
    """What a block holds in a haven of this size: the smaller havens are built without the obelisks (size 11), with
    fewer free-standing buildings, parks in their place (size 10, then none at 9), and without any park (size 7)."""
    if size < HAVEN_PARKS_FROM_SIZE:
        return 'paving'
    kind = block.kind
    if kind == 'plaza' and size < HAVEN_OBELISKS_FROM_SIZE:
        kind = 'park'
    if kind == 'buildings' and (size < HAVEN_BUILDINGS_FROM_SIZE or (size < HAVEN_ALL_BUILDINGS_FROM_SIZE
                                                                    and block.rank < 0.5)):
        kind = 'park'
    return kind


def _fill_block(kind: str, block: _Block, index: int) -> HavenLayout:
    """The floor of one block of kind `kind`, from a draw of its own (so a block that turns into a park in a smaller
    haven is the same park every time)."""
    generator = random.Random(seeds.of_text(f'haven block {index} {kind}'))
    side, a0, a1 = block.side, block.along0, block.along1
    inner, outer, (lowest, highest) = HAVEN_BANDS[block.band]
    near, far, middle = side * inner, side * outer, (inner + outer) / 2.0
    buildings, ground, trees, obelisks, lakes = [], [], [], [], []

    def plant(along: float, across: float) -> None:
        if any(((along - lake.along) / (lake.half_along + 2.0)) ** 2
               + ((across - lake.across) / (lake.half_across + 2.0)) ** 2 < 1.0 for lake in lakes):
            return  # not in the water
        trees.append(HavenTree(along, across, generator.uniform(5.0, 9.0), generator.uniform(1.8, 3.2),
                               generator.randrange(LAWNS)))

    if kind == 'buildings':  # two rows of free-standing buildings (the taller behind), a tree strip between
        ground.append(HavenGround(a0, a1, near, far, False, 0))
        for z0, z1, floors in ((inner + 5.0, inner + 23.0, (lowest, highest)),
                               (inner + 48.0, outer - 4.0, (lowest + 3, highest + 3))):
            x = a0 + generator.uniform(0.0, 3.0)
            while x < a1 - 12.0:
                width = min(generator.uniform(11.0, 26.0), a1 - x)
                buildings.append(HavenBuilding(x, x + width, side * z0, side * z1,
                                               generator.randint(*floors) * FLOOR_HEIGHT,
                                               generator.choice(FACADE_PALETTE)))
                x += width + generator.uniform(3.0, 8.0)
        ground.append(HavenGround(a0, a1, side * (inner + 27.0), side * (inner + 44.0), True,
                                  generator.randrange(LAWNS)))
        for _ in range(int((a1 - a0) / 6.0)):
            plant(generator.uniform(a0 + 2.0, a1 - 2.0), side * generator.uniform(inner + 29.0, inner + 42.0))
    elif kind in ('park', 'lake'):  # lawn and trees, the lake with water among them
        if kind == 'lake':
            lakes.append(HavenLake((a0 + a1) / 2.0, side * middle, generator.uniform(14.0, (a1 - a0) / 2.0 - 6.0),
                                   generator.uniform(14.0, 30.0)))
        for k in range(3):
            ground.append(HavenGround(a0, a1, near + (far - near) * k / 3.0, near + (far - near) * (k + 1) / 3.0,
                                      True, generator.randrange(LAWNS)))
        for _ in range(int((a1 - a0) * 70.0 / 60.0)):
            plant(generator.uniform(a0 + 2.0, a1 - 2.0), side * generator.uniform(inner + 3.0, outer - 2.0))
    else:  # a plaza with an obelisk, or bare paving
        ground.append(HavenGround(a0, a1, near, far, False, 0))
        if kind == 'plaza':
            obelisks.append(((a0 + a1) / 2.0, side * middle))
            for _ in range(24):
                spot = generator.choice((generator.uniform(inner + 3.0, inner + 14.0),
                                         generator.uniform(outer - 16.0, outer - 3.0)))
                plant(generator.uniform(a0 + 3.0, a1 - 3.0), side * spot)
    return HavenLayout(tuple(buildings), tuple(ground), tuple(trees), tuple(obelisks), tuple(lakes), (), ())


def _haven_layout(size: int) -> HavenLayout:
    """The floor of a haven of this size: each size is built from its own definition (`_kind_at`), the same in every
    haven of that size."""
    parts = [_fill_block(_kind_at(block, size), block, index) for index, block in enumerate(_haven_blocks())]
    boards = tuple((along, 1 if k % 2 == 0 else -1)
                   for k, along in enumerate(range(110, int(HAVEN_LENGTH - 60.0), int(HAVEN_BOARD_EVERY))))
    lamps = []
    for k in range(int((HAVEN_LENGTH - 30.0) // HAVEN_LAMP_EVERY)):  # both sides of the street, one of the side paths
        along = 5.0 + HAVEN_LAMP_EVERY * k
        lamps += [(along, STREET_HALF + 0.8), (along, -STREET_HALF - 0.8),
                  (along + HAVEN_LAMP_EVERY / 2.0, HAVEN_PATH if k % 2 else -HAVEN_PATH)]
    return HavenLayout(tuple(x for p in parts for x in p.buildings), tuple(x for p in parts for x in p.ground),
                       tuple(x for p in parts for x in p.trees), tuple(x for p in parts for x in p.obelisks),
                       tuple(x for p in parts for x in p.lakes), boards, tuple(lamps))


def _haven_walls(size: int) -> Tuple[TrenchBuilding, ...]:
    """The wall buildings of a haven of this size: all of them, or from the smaller sizes a random half."""
    walls = _dense_buildings()
    if size >= HAVEN_WALLS_FULL_FROM_SIZE:
        return walls
    generator = random.Random(seeds.of_text('haven wall half'))
    return tuple(b for b in walls if generator.random() < 0.5)


HAVEN_LAYOUTS = {size: _haven_layout(size) for size in range(HAVEN_FROM_SIZE, HAVEN_LAST_SIZE + 1)}
HAVEN_WALLS = {size: _haven_walls(size) for size in range(HAVEN_FROM_SIZE, HAVEN_LAST_SIZE + 1)}


@dataclass(frozen=True)
class Excavation:
    """The pit of an outpost, whether it is a trench (from size TRENCH_FROM_SIZE on) and whether that is a haven's
    Vault: `haven` is the haven's size (HAVEN_FROM_SIZE to HAVEN_LAST_SIZE), 0 for none. `posters` are the files of
    the haven's poster boards, in the order of `layout.boards` (None: a plain board)."""
    pit: Pit
    trench: bool = False
    haven: int = 0
    posters: Tuple[Optional[str], ...] = ()
    far_rise: float = 0.0   # m, how much higher (or lower) the far tunnel ends: it slopes to the city basement

    @property
    def length(self) -> float:
        return 2.0 * self.pit.half_length

    @property
    def width(self) -> float:
        return 2.0 * self.pit.half_width

    @property
    def adit_length(self) -> float:
        """How long each of its tunnels is."""
        return HAVEN_ADIT_LENGTH if self.haven else ADIT_LENGTH

    @property
    def far_tunnel_length(self) -> float:
        """Of the tunnel beyond a trench's far wall."""
        return HAVEN_VAULT_TUNNEL_LENGTH if self.haven else ADIT_LENGTH

    @property
    def boulders(self) -> Tuple[Boulder, ...]:
        return () if self.trench else BOULDERS

    @property
    def layout(self) -> HavenLayout:
        """What stands on the floor of this haven (not for a pit that is no haven)."""
        return HAVEN_LAYOUTS[self.haven]

    @property
    def buildings(self) -> Tuple[TrenchBuilding, ...]:
        if self.haven:
            return HAVEN_WALLS[self.haven]
        return TRENCH_BUILDINGS if self.trench else ()

    @property
    def lamps(self) -> Tuple[Tuple[float, float], ...]:
        if self.haven:
            return self.layout.lamps
        return TRENCH_LAMPS if self.trench else ()

    def point(self, along: float, across: float, height: float) -> Tuple[float, float, float]:
        """A point of the surface frame: `along` metres from the head wall into the pit (negative: out toward the
        outpost), `across` from the axis, `height` above the datum."""
        head_x = self.pit.x - self.pit.cos * self.pit.half_length
        head_z = self.pit.z - self.pit.sin * self.pit.half_length
        return (head_x + self.pit.cos * along - self.pit.sin * across, height,
                head_z + self.pit.sin * along + self.pit.cos * across)

    @staticmethod
    def place(terrain: Terrain, longitude: float, latitude: float, seed: int, trench: bool = False,
              haven: int = 0) -> Excavation:
        """`haven` is the settlement's size from HAVEN_FROM_SIZE on, 0 below."""
        haven = min(haven, HAVEN_LAST_SIZE)
        return Excavation(place_pit(terrain, longitude, latitude, seed, bool(haven)), trench, haven)


def place_pit(terrain: Terrain, longitude: float, latitude: float, seed: int, haven: bool = False) -> Pit:
    """The pit of the outpost at (longitude, latitude) of the terrain: its axis points downhill from the head wall.
    A haven's is bigger and has a block over it that a ship may not enter."""
    def natural(x: float, z: float) -> float:
        return terrain.natural(x, z)

    slope_x = (natural(longitude + SLOPE_STEP, latitude) - natural(longitude - SLOPE_STEP, latitude)) / (2 * SLOPE_STEP)
    slope_z = (natural(longitude, latitude + SLOPE_STEP) - natural(longitude, latitude - SLOPE_STEP)) / (2 * SLOPE_STEP)
    norm = math.hypot(slope_x, slope_z)
    if norm > 1e-6:
        cos, sin = -slope_x / norm, -slope_z / norm
    else:
        angle = random.Random(seeds.derive(seed, 'excavation')).uniform(0.0, 2.0 * math.pi)
        cos, sin = math.cos(angle), math.sin(angle)
    head, length, width, roof = ((HAVEN_HEAD_FROM_CENTRE, HAVEN_LENGTH, HAVEN_WIDTH, HAVEN_BLOCK) if haven
                                 else (HEAD_FROM_CENTRE, LENGTH, WIDTH, 0.0))
    centre_x = longitude + cos * (head + length / 2.0)
    centre_z = latitude + sin * (head + length / 2.0)
    return Pit(centre_x, centre_z, cos, sin, length / 2.0, width / 2.0, natural(centre_x, centre_z) - DEPTH, roof)
