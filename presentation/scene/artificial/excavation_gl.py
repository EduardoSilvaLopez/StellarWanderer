"""The excavation of an outpost, drawn in the frame of its pit (x along the axis from the head wall, y up from the
floor, z across): the pit itself (floor and layered walls), the boulders left standing in it (size 5), the adit
behind the head wall and its entrance, and in a trench (size 6) the buildings, the street and the lamps. A haven
(size 7 and up) keeps this trench but has concrete walls, and haven_gl.py adds what it holds and its glass roof.

The ground is drawn as if there were no pit, because a height field cannot hold a vertical wall: `mask` cuts the pit's
footprint out of it (the stencil), and the excavation draws everything below the rim itself. For the shadows the same
cut is made in the shadow map (`cast` first erases the ground over the pit, then draws the walls and boulders).

Everything is built once and kept in GPU buffers; only the walls and the cap over the pit, which follow the rim, are
made for each excavation, the rest is shared by every excavation. A frame places each excavation (its head wall,
turned along its axis) and draws a few buffers. The colours are lit on the CPU, as the outposts' are, because the
shadow receiver (ShadowedSurface) works on lit colours: they are made again only when the sun's direction in the
pit's frame moves.
"""

from __future__ import annotations
import math
from typing import TYPE_CHECKING, Dict, List, Optional, Sequence, Tuple

import numpy as np
from OpenGL import GL

from presentation.scene.artificial.haven_gl import CONCRETE_TILE, Glass, HavenGl
from presentation.scene.artificial.static_mesh import Mesh, Quads
from universe.artifacts.settlements.excavation import (
    ADIT_HEIGHT, ADIT_WIDTH, BOULDERS, FLOOR_HEIGHT, HAVEN_PATH, HAVEN_PATH_HALF, STREET_HALF)

if TYPE_CHECKING:
    from presentation.scene.surface_light import SurfaceLight
    from universe.artifacts.settlements.excavation import Excavation
    from universe.bodies.terrain import Pit
    from universe.bodies.world import World

WALL_INSET = 0.4          # m, the walls stand this far inside the rim
TILE = 8.0                # m, one repeat of the rock layers
GRAIN_TILE = 16.0         # m, one repeat of the floor's grain
RIM_SAMPLE = 8.0          # m, between the points where the walls' tops are read
CAP_SAMPLE = 10.0         # m, the grid of the cap over the pit
SLAB = 5.0                # m, the width of a slab of the head wall
HEAD_OPENING = 5.0        # m, half the adit's width
ARCH_LIFT = 1.0           # m, the arch's centre above the floor
COLLAR = 2.6              # m, the concrete collar beyond the adit's half width
BAND = 0.8                # m, the steel band beyond the adit's half width
LAMP_STEPS = (4.0, 14.0, 24.0)  # m into the adit
FACADE_HALF = 20.0        # m, half the width of the concrete face round the entrance
FACADE_HEIGHT = 18.0      # m, its height above the floor
FACADE_ALONG = 0.5        # m, in front of the wall's plane (WALL_INSET): the rings stand further out, then the plate
COLLAR_ALONG = 0.7
BAND_ALONG = 1.0
PLATE_ALONG = 1.2
BEACON = (255, 236, 190)  # the lamps round the entrance, bright at night
BOULDER_GREY = 0.75       # of full white: the rock's tone under the ground's colour
FLOOR_TONE = 0.86         # of the ground's colour: the floor, where the rock was broken
CONCRETE = (196, 196, 190)
STEEL = (150, 152, 158)
ADIT_AMBIENT = 0.22
NAME_PLATE = (40, 60, 90)
LAMP_LIGHT = (255, 228, 160)
LAMP_HEIGHT = 7.2         # m, where a construction lamp's head is
LAMP_HALO = 3.0           # m, half the size of the glow round a head
LAMP_POOL = 12.0          # m, half the size of the pool of light on the ground under it
POOL_HEIGHT = 0.15        # m, over the floor, so that the pool does not fight the street
LAMP_GLOW = (205, 170, 110)         # the halo, added to what is behind it
LAMP_POOL_LIGHT = (120, 92, 52)     # the pool of light, added to the ground
ROOF_SHADE = 0.7            # the roof of a building is its facade's colour, this much darker
DARK_WINDOW = (92, 98, 108)  # windows, unlit: nobody lives in them yet
DOOR = (70, 60, 56)
CAVITY = (58, 48, 38)        # the rock inside a carved hole, in its own shadow
RECESS = (34, 30, 28)
STREET = (168, 166, 160)
LINE = (240, 240, 236)       # the street's white line
POLE = (150, 150, 152)
MASK_BIT = 0x80           # the stencil bit the pits' footprints are marked in: a Portal's window uses the others
WHITE = np.array([255.0, 255.0, 255.0])


def _value_noise(h: int, w: int, cells: int, generator: np.random.Generator) -> np.ndarray:
    """Tileable value noise in [0, 1], shape (h, w), with `cells` lattice cells across."""
    g = generator.random((cells, cells))
    ys = np.arange(h) * cells / h
    xs = np.arange(w) * cells / w
    y0, x0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
    fy, fx = ys - y0, xs - x0
    fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
    y1, x1 = (y0 + 1) % cells, (x0 + 1) % cells
    y0, x0 = y0 % cells, x0 % cells
    a = g[np.ix_(y0, x0)] * (1 - fx) + g[np.ix_(y0, x1)] * fx
    b = g[np.ix_(y1, x0)] * (1 - fx) + g[np.ix_(y1, x1)] * fx
    return a * (1 - fy)[:, None] + b * fy[:, None]


def _texture(grey: np.ndarray) -> int:
    h, w = grey.shape
    rgb = np.ascontiguousarray(np.repeat((np.clip(grey, 0.0, 1.0) * 255).astype(np.uint8)[:, :, None], 3, axis=2))
    texture = int(GL.glGenTextures(1))
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGB, w, h, 0, GL.GL_RGB, GL.GL_UNSIGNED_BYTE, rgb)
    GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
    return texture


def _lump(centre: np.ndarray, radius: float, generator: np.random.Generator
          ) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One rounded lump of rock: its quads (Q, 4, 3), their outward normals (Q, 3) and tones (Q,). The radius varies by
    a few low waves, fine noise and one or two flat fracture faces."""
    nlat, nlon = 10, 14
    waves = [(generator.normal(size=3), generator.uniform(2.0, 6.0), generator.uniform(0.08, 0.18),
              generator.uniform(0, 2 * math.pi)) for _ in range(4)]
    cuts = []
    for _ in range(int(generator.integers(1, 3))):
        normal = generator.normal(size=3)
        cuts.append((normal / np.linalg.norm(normal), generator.uniform(0.7, 0.95)))
    stretch = generator.uniform(0.75, 1.3, 3)
    fine = 0.9 + 0.2 * generator.random((nlat + 1, nlon))
    theta = np.linspace(0.0, math.pi, nlat + 1)[:, None]
    phi = np.linspace(0.0, 2 * math.pi, nlon, endpoint=False)[None, :]
    d = np.stack([np.sin(theta) * np.cos(phi), np.cos(theta) * np.ones_like(phi), np.sin(theta) * np.sin(phi)], axis=-1)
    r = 1.0 + sum(a * np.cos(f * (d @ k) + ph) for k, f, a, ph in waves)
    r = r * fine
    for normal, c in cuts:
        facing = d @ normal
        r = np.where(facing > 0, np.minimum(r, c / np.maximum(facing, 1e-9)), r)
    verts = centre + radius * np.maximum(r, 0.2)[..., None] * d * stretch
    following = np.roll(np.arange(nlon), -1)
    quads = np.stack([verts[:-1, :], verts[1:, :], verts[1:, following], verts[:-1, following]],
                     axis=2).reshape(-1, 4, 3)
    normals = np.cross(quads[:, 2] - quads[:, 0], quads[:, 3] - quads[:, 1])
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.where(lengths > 1e-9, normals / np.maximum(lengths, 1e-9), np.array([0.0, 1.0, 0.0]))
    inward = np.sum((quads.mean(axis=1) - centre) * normals, axis=1) < 0
    normals[inward] *= -1
    return quads, normals, 0.8 + 0.4 * generator.random(len(quads))


def _build_lamps(excavation: Excavation) -> Tuple[Mesh, Mesh]:
    """The construction lamps' heads (bright lanterns, unlit) and their glow: two crossed halos round each head and a
    soft pool of light on the ground under it, both drawn added to what is behind them (see ExcavationGl.draw_unlit)."""
    heads = Quads()
    glow = Quads()
    uvs = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    for along, across in excavation.lamps:
        low, high, half = LAMP_HEIGHT, LAMP_HEIGHT + 0.4, 0.5
        corners = [(along - half, across - half), (along + half, across - half), (along + half, across + half),
                   (along - half, across + half)]
        heads.add([(x, low, z) for x, z in corners], colour=LAMP_LIGHT)
        heads.add([(x, high, z) for x, z in corners], colour=LAMP_LIGHT)
        for (x0, z0), (x1, z1) in zip(corners, corners[1:] + corners[:1]):
            heads.add([(x0, low, z0), (x1, low, z1), (x1, high, z1), (x0, high, z0)], colour=LAMP_LIGHT)
        centre = LAMP_HEIGHT + 0.2
        halo = LAMP_HALO
        glow.add([(along - halo, centre - halo, across), (along + halo, centre - halo, across),
                  (along + halo, centre + halo, across), (along - halo, centre + halo, across)],
                 colour=LAMP_GLOW, uvs=uvs)
        glow.add([(along, centre - halo, across - halo), (along, centre - halo, across + halo),
                  (along, centre + halo, across + halo), (along, centre + halo, across - halo)],
                 colour=LAMP_GLOW, uvs=uvs)
        pool = LAMP_POOL
        glow.add([(along - pool, POOL_HEIGHT, across - pool), (along + pool, POOL_HEIGHT, across - pool),
                  (along + pool, POOL_HEIGHT, across + pool), (along - pool, POOL_HEIGHT, across + pool)],
                 colour=LAMP_POOL_LIGHT, uvs=uvs)
    return heads.mesh(), glow.mesh()


def _far_tunnel(geometry: Quads, length: float, adit_length: float, rise: float) -> None:
    """The tunnel beyond the trench's far wall: dark concrete (lit only by its lamps), and black at its far end, which
    is `rise` higher than its mouth."""
    half = ADIT_WIDTH / 2.0
    end = length + adit_length
    dark = tuple(c * ADIT_AMBIENT for c in CONCRETE)
    floor, roof = 0.0, ADIT_HEIGHT
    low, high = floor + rise, roof + rise
    geometry.add([(length, floor, -half), (end, low, -half), (end, low, half), (length, floor, half)],
                 normal=(0.0, 1.0, 0.0), colour=dark)
    geometry.add([(length, roof, -half), (length, roof, half), (end, high, half), (end, high, -half)],
                 normal=(0.0, -1.0, 0.0), colour=dark)
    geometry.add([(length, floor, -half), (length, roof, -half), (end, high, -half), (end, low, -half)],
                 normal=(0.0, 0.0, 1.0), colour=dark)
    geometry.add([(length, floor, half), (end, low, half), (end, high, half), (length, roof, half)],
                 normal=(0.0, 0.0, -1.0), colour=dark)
    geometry.add([(end, low, -half), (end, low, half), (end, high, half), (end, high, -half)],
                 normal=(-1.0, 0.0, 0.0), colour=(4, 4, 4))
    for step in LAMP_STEPS:
        along = length + step
        under = roof + rise * step / adit_length - 0.05
        geometry.add([(along + 0.5, under, -0.6), (along + 0.5, under, 0.6),
                      (along - 0.5, under, 0.6), (along - 0.5, under, -0.6)],
                     normal=(0.0, -1.0, 0.0), colour=LAMP_LIGHT)


def _build_trench(excavation: Excavation) -> Mesh:
    """The trench's own geometry, in the pit's frame: the street and its white line, the lamps, the buildings (each in
    carved hole, half of it in the rock, the hole's inside drawn here) and the far tunnel's mouth."""
    geometry = Quads()
    length, half = excavation.length, excavation.width / 2.0
    ways = [(0.0, STREET_HALF)]
    if excavation.haven:
        ways += [(HAVEN_PATH, HAVEN_PATH_HALF), (-HAVEN_PATH, HAVEN_PATH_HALF)]
    for across, wide in ways:
        geometry.add([(0.0, 0.05, across - wide), (length, 0.05, across - wide), (length, 0.05, across + wide),
                      (0.0, 0.05, across + wide)], normal=(0.0, 1.0, 0.0), colour=STREET)
    along = 4.0
    while along < length - 4.0:  # the white line: 3 m dashes, 9 m apart, 0.12 m wide
        geometry.add([(along, 0.07, -0.06), (along + 3.0, 0.07, -0.06), (along + 3.0, 0.07, 0.06), (along, 0.07, 0.06)],
                     normal=(0.0, 1.0, 0.0), colour=LINE)
        along += 12.0
    for along, across in excavation.lamps:  # the construction lamps' poles (the heads glow: see _build_lamps)
        geometry.add([(along - 0.15, 0.0, across), (along + 0.15, 0.0, across), (along + 0.15, 7.0, across),
                      (along - 0.15, 7.0, across)], normal=(0.0, 0.0, 1.0), colour=POLE)
        geometry.add([(along, 0.0, across - 0.15), (along, 0.0, across + 0.15), (along, 7.0, across + 0.15),
                      (along, 7.0, across - 0.15)], normal=(1.0, 0.0, 0.0), colour=POLE)
    for building in excavation.buildings:
        a0, a1 = building.along - building.width / 2.0, building.along + building.width / 2.0
        wall = building.side * half
        front = building.side * (half - building.standing)
        back = building.side * (half + building.depth * building.embed)
        face = building.side * (half - 0.7)  # the hole's opening, just in front of the wall's surface
        h = building.height
        geometry.add([(a0, 0.0, face), (a1, 0.0, face), (a1, 0.0, back), (a0, 0.0, back)], normal=(0.0, 1.0, 0.0),
                     colour=CAVITY)
        geometry.add([(a0, h, face), (a0, h, back), (a1, h, back), (a1, h, face)], normal=(0.0, -1.0, 0.0),
                     colour=CAVITY)
        geometry.add([(a0, 0.0, face), (a0, 0.0, back), (a0, h, back), (a0, h, face)], normal=(1.0, 0.0, 0.0),
                     colour=CAVITY)
        geometry.add([(a1, 0.0, face), (a1, h, face), (a1, h, back), (a1, 0.0, back)], normal=(-1.0, 0.0, 0.0),
                     colour=CAVITY)
        geometry.add([(a0, 0.0, back), (a1, 0.0, back), (a1, h, back), (a0, h, back)],
                     normal=(0.0, 0.0, -float(building.side)), colour=CAVITY)
        if not building.built or excavation.haven:  # a haven's are drawn by HavenGl, with windows
            continue
        floors = int(h // FLOOR_HEIGHT)
        front_normal = (0.0, 0.0, -float(building.side))
        for floor in range(floors):
            y = FLOOR_HEIGHT * floor
            geometry.add([(a0, y, front), (a1, y, front), (a1, y + FLOOR_HEIGHT, front), (a0, y + FLOOR_HEIGHT, front)],
                         normal=front_normal, colour=building.colour)
        roof = tuple(int(c * ROOF_SHADE) for c in building.colour)
        geometry.add([(a0, h, front), (a1, h, front), (a1, h, wall), (a0, h, wall)], normal=(0.0, 1.0, 0.0),
                     colour=roof)
        geometry.add([(a0, 0.0, front), (a0, 0.0, wall), (a0, h, wall), (a0, h, front)], normal=(-1.0, 0.0, 0.0),
                     colour=building.colour)
        geometry.add([(a1, 0.0, front), (a1, h, front), (a1, h, wall), (a1, 0.0, wall)], normal=(1.0, 0.0, 0.0),
                     colour=building.colour)
        doors = max(1, round(building.width / 14.0))
        door_width = 1.8 if building.width >= 20.0 else 0.9  # a double door for a wide front, a single one otherwise
        centres = [a0 + (k + 0.5) * building.width / doors for k in range(doors)]
        off = front - building.side * 0.05
        for floor in range(floors):
            if floor == floors - 1:  # the top floor: no windows
                continue
            sill = FLOOR_HEIGHT * floor + 1.0
            if floor == 0:  # the ground floor: doors, and windows between them
                for c in centres:
                    geometry.add([(c - door_width / 2, 0.0, off), (c + door_width / 2, 0.0, off),
                                  (c + door_width / 2, 2.1, off), (c - door_width / 2, 2.1, off)],
                                 normal=front_normal, colour=DOOR)
            a = a0 + 1.5
            while a + building.window < a1 - 1.5:
                clear = floor == 0 and any(abs(a + building.window / 2 - c) < door_width / 2 + 1.2 for c in centres)
                if not clear:
                    geometry.add([(a, sill, off), (a + building.window, sill, off),
                                  (a + building.window, sill + 1.2, off), (a, sill + 1.2, off)],
                                 normal=front_normal, colour=DARK_WINDOW)
                a += building.window + 2.0
            for end, normal in ((a0 - 0.05, (-1.0, 0.0, 0.0)), (a1 + 0.05, (1.0, 0.0, 0.0))):
                c = front + building.side * 1.0
                while c * building.side < wall * building.side - 1.5:
                    geometry.add([(end, sill, c), (end, sill, c + building.side * building.window),
                                  (end, sill + 1.2, c + building.side * building.window), (end, sill + 1.2, c)],
                                 normal=normal, colour=DARK_WINDOW)
                    c += building.side * (building.window + 2.5)
    return geometry.mesh(lit=True)


class _Shared:
    """What every excavation has the same: the floor, the boulders, the adit, the entrance and its details, and the
    textures."""

    def __init__(self) -> None:
        generator = np.random.default_rng(5)
        rows = np.arange(256)[:, None]
        disp = (20.0 * (_value_noise(256, 256, 40, generator) - 0.5)
                + 8.0 * (_value_noise(256, 256, 8, generator) - 0.5)
                + 6.0 * (_value_noise(256, 256, 128, generator) - 0.5))
        pos = (rows + disp) * TILE / 256.0
        band = np.floor(pos).astype(int) % 8
        tone = 0.7 + 0.3 * generator.random(8)
        seam = np.abs(pos - np.round(pos)) < 0.05
        mottle = 0.5 * _value_noise(256, 256, 10, generator) + 0.5 * _value_noise(256, 256, 64, generator)
        pits = generator.random((256, 256)) < 0.05
        self.strata = _texture(tone[band] * (0.5 + 0.9 * mottle) * np.where(seam, 0.6, 1.0)
                               * np.where(pits, 0.4, 1.0) * 0.85)
        steel_rows = 0.85 + 0.15 * _value_noise(256, 1, 64, generator)[:, 0]
        self.steel = _texture(np.repeat(steel_rows[:, None], 128, axis=1))
        self.grain = _texture(0.8 + 0.2 * (0.6 * _value_noise(256, 256, 8, generator)
                                           + 0.4 * _value_noise(256, 256, 32, generator)))
        axis = (np.arange(64) - 31.5) / 31.5
        self.glow = _texture(np.clip(1.0 - np.hypot(axis[:, None], axis[None, :]), 0.0, 1.0) ** 2)
        self._floors: Dict[Tuple[float, float], Mesh] = {}
        self._boulders_mesh: Optional[Mesh] = None
        self._adits: Dict[float, Mesh] = {}
        self.collar = self._ring(ADIT_WIDTH / 2.0 + BAND, ADIT_WIDTH / 2.0 + BAND + COLLAR, COLLAR_ALONG, CONCRETE,
                                 False)
        self.band = self._ring(ADIT_WIDTH / 2.0, ADIT_WIDTH / 2.0 + BAND, BAND_ALONG, STEEL, True)
        self.facade = self._facade()
        self.details = self._details()
        self.beacons = self._beacons()

    def floor(self, length: float, width: float) -> Mesh:
        """A pit's floor: the ground's grain, a little darker."""
        if (length, width) not in self._floors:
            half = width / 2.0
            quads = Quads()
            quads.add([(0.0, 0.0, -half), (length, 0.0, -half), (length, 0.0, half), (0.0, 0.0, half)],
                      normal=(0.0, 1.0, 0.0), colour=(255 * FLOOR_TONE,) * 3,
                      uvs=[(0.0, -half / GRAIN_TILE), (length / GRAIN_TILE, -half / GRAIN_TILE),
                           (length / GRAIN_TILE, half / GRAIN_TILE), (0.0, half / GRAIN_TILE)])
            self._floors[(length, width)] = quads.mesh(lit=True)
        return self._floors[(length, width)]

    @property
    def boulders(self) -> Mesh:
        """The boulders, made when an excavation of size 5 first needs them (a trench has none)."""
        if self._boulders_mesh is None:
            self._boulders_mesh = self._make_boulders()
        return self._boulders_mesh

    @staticmethod
    def _make_boulders() -> Mesh:
        """Every boulder of BOULDERS: two to four lumps fused together, each seeded by its boulder."""
        positions, normals, tones = [], [], []
        for boulder in BOULDERS:
            generator = np.random.default_rng(boulder.seed)
            centre = np.array([boulder.along, boulder.rise, boulder.across])
            for _ in range(int(generator.integers(2, 5))):
                offset = generator.normal(size=3)
                offset = offset / np.linalg.norm(offset) * boulder.radius * generator.uniform(0.0, 0.5)
                quads, quad_normals, quad_tones = _lump(centre + offset, boulder.radius * generator.uniform(0.55, 0.85),
                                                        generator)
                positions.append(quads.reshape(-1, 3))
                normals.append(np.repeat(quad_normals, 4, axis=0))
                tones.append(np.repeat(quad_tones, 4))
        grey = np.clip(np.concatenate(tones) * BOULDER_GREY * 255.0, 0, 255)
        return Mesh(np.concatenate(positions), np.concatenate(normals), np.repeat(grey[:, None], 3, axis=1), lit=True)

    def adit(self, length: float) -> Mesh:
        """The adit of this length, made once."""
        if length not in self._adits:
            self._adits[length] = self._adit(length)
        return self._adits[length]

    @staticmethod
    def _adit(length: float) -> Mesh:
        """The adit: dark concrete (baked, unlit) with the lamps by the entrance; its far end is black, out of sight."""
        half = ADIT_WIDTH / 2.0
        end = -length
        dark = tuple(c * ADIT_AMBIENT for c in CONCRETE)
        quads = Quads()
        for points in (
                [(0, 0, -half), (end, 0, -half), (end, 0, half), (0, 0, half)],
                [(0, ADIT_HEIGHT, -half), (0, ADIT_HEIGHT, half), (end, ADIT_HEIGHT, half), (end, ADIT_HEIGHT, -half)],
                [(0, 0, -half), (0, ADIT_HEIGHT, -half), (end, ADIT_HEIGHT, -half), (end, 0, -half)],
                [(0, 0, half), (end, 0, half), (end, ADIT_HEIGHT, half), (0, ADIT_HEIGHT, half)]):
            quads.add(points, colour=dark)
        quads.add([(end, 0, -half), (end, 0, half), (end, ADIT_HEIGHT, half), (end, ADIT_HEIGHT, -half)],
                  colour=(4, 4, 4))
        for step in LAMP_STEPS:
            along = -step
            quads.add([(along + 0.5, ADIT_HEIGHT - 0.05, -0.6), (along + 0.5, ADIT_HEIGHT - 0.05, 0.6),
                       (along - 0.5, ADIT_HEIGHT - 0.05, 0.6), (along - 0.5, ADIT_HEIGHT - 0.05, -0.6)],
                      colour=LAMP_LIGHT)
        return quads.mesh()

    @staticmethod
    def _arch(radius: float, along: float) -> List[Tuple[float, float, float]]:
        """The outline of an arch on the head wall at `along`, out to `radius`, with its legs down to the floor."""
        points = [(along, 0.0, -radius), (along, ARCH_LIFT, -radius)]
        steps = 40
        for i in range(1, steps):
            angle = math.pi - math.pi * i / steps
            points.append((along, ARCH_LIFT + radius * math.sin(angle), radius * math.cos(angle)))
        return points + [(along, ARCH_LIFT, radius), (along, 0.0, radius)]

    @staticmethod
    def _sheen(index: int) -> float:
        """The metal's reflection of the sky round the arch: a bright band on the upper side, dull elsewhere."""
        if index < 2:
            angle = math.pi
        elif index > 40:
            angle = 0.0
        else:
            angle = math.pi - math.pi * (index - 1) / 40
        return 0.7 + 0.55 * max(0.0, math.cos(angle - 1.9)) ** 6

    @staticmethod
    def _ring(r0: float, r1: float, along: float, colour: Tuple[int, int, int], metal: bool) -> Mesh:
        """A ring of the entrance between two radii: its normal is the pit's, u runs round it, v across it."""
        outer, inner = _Shared._arch(r1, along), _Shared._arch(r0, along)
        quads = Quads()
        arc = 0.0
        for i in range(len(outer) - 1):
            seg = math.dist(outer[i], outer[i + 1])
            corners = [(outer[i], arc, 1.0), (outer[i + 1], arc + seg, 1.0),
                       (inner[i + 1], arc + seg, 0.0), (inner[i], arc, 0.0)]
            shade = _Shared._sheen(i) if metal else 1.0
            quads.add([c[0] for c in corners], normal=(1.0, 0.0, 0.0),
                      colour=tuple(min(255.0, v * shade) for v in colour),
                      uvs=[(c[1] / TILE, c[2]) for c in corners])
            arc += seg
        return quads.mesh(lit=True)

    @staticmethod
    def _facade() -> Mesh:
        """The concrete face round the entrance, which makes it read as a structure from afar: slabs across, the opening
        left out of the lower middle."""
        quads = Quads()
        edges = np.arange(-FACADE_HALF, FACADE_HALF + 1e-6, 2.0)
        for z0, z1 in zip(edges[:-1], edges[1:]):
            bottom = ADIT_HEIGHT if abs(0.5 * (z0 + z1)) < ADIT_WIDTH / 2.0 else 0.0
            quads.add([(FACADE_ALONG, bottom, z0), (FACADE_ALONG, bottom, z1), (FACADE_ALONG, FACADE_HEIGHT, z1),
                       (FACADE_ALONG, FACADE_HEIGHT, z0)], normal=(1.0, 0.0, 0.0), colour=CONCRETE,
                      uvs=[(z0 / GRAIN_TILE, bottom / GRAIN_TILE), (z1 / GRAIN_TILE, bottom / GRAIN_TILE),
                           (z1 / GRAIN_TILE, FACADE_HEIGHT / GRAIN_TILE),
                           (z0 / GRAIN_TILE, FACADE_HEIGHT / GRAIN_TILE)])
        return quads.mesh(lit=True)

    @staticmethod
    def _beacons() -> Mesh:
        """The lamps of the entrance, unlit so that they show in the dark: a floodlight on each top corner of the face
        and a row of lamps round the arch."""
        quads = Quads()
        along = PLATE_ALONG + 0.1
        spots = [(FACADE_HEIGHT - 1.0, -FACADE_HALF + 3.0, 0.7), (FACADE_HEIGHT - 1.0, FACADE_HALF - 3.0, 0.7)]
        radius = ADIT_WIDTH / 2.0 + BAND + COLLAR + 0.9
        for degrees in (30, 60, 90, 120, 150):
            angle = math.radians(degrees)
            spots.append((ARCH_LIFT + radius * math.sin(angle), radius * math.cos(angle), 0.35))
        for y, z, half in spots:
            quads.add([(along, y - half, z - half), (along, y - half, z + half), (along, y + half, z + half),
                       (along, y + half, z - half)], colour=BEACON)
        return quads.mesh()

    @staticmethod
    def _details() -> Mesh:
        """The name plate above the entrance."""
        half = ADIT_WIDTH / 2.0
        top = ARCH_LIFT + half + BAND + COLLAR + 1.4
        quads = Quads()
        quads.add([(PLATE_ALONG, top, -3.5), (PLATE_ALONG, top, 3.5), (PLATE_ALONG, top + 1.4, 3.5),
                   (PLATE_ALONG, top + 1.4, -3.5)],
                  normal=(1.0, 0.0, 0.0), colour=NAME_PLATE)
        return quads.mesh(lit=True)


class _Rim:
    """What follows the height of a pit's rim, made for each excavation: its walls, and the cap over it."""

    def __init__(self, walls: Mesh, cap: Mesh, glass: Optional[Glass] = None) -> None:
        self.walls = walls
        self.cap = cap
        self.glass = glass  # a haven's roof


class ExcavationGl:
    """Draws the excavations of the outposts."""

    _shared: Optional[_Shared] = None
    _rims: Dict[Pit, _Rim] = {}
    _tunnels: Dict[Pit, Mesh] = {}             # the one beyond a trench's far wall
    _trench_meshes: Dict[int, Mesh] = {}       # by the haven's size (0: a trench)
    _lamp_meshes: Dict[int, Tuple[Mesh, Mesh]] = {}
    _masked: bool = False

    @staticmethod
    def preload() -> None:
        """What every excavation shares, ahead of the first one seen: built there, it was a hang."""
        ExcavationGl._ensure()
        HavenGl.preload()

    # region The ground's cut
    @staticmethod
    def mask(excavations: List[Excavation], world: World, player_x: float, player_z: float) -> None:
        """Before the ground is drawn: marks the pits' footprints in the stencil and leaves the stencil test on, so
        that the ground is not drawn there. `unmask` after. Nothing happens if there is no stencil buffer or a Portal's
        window is using it (then the pits are not cut out, and the ground covers them)."""
        ExcavationGl._masked = False
        if not excavations or GL.glGetIntegerv(GL.GL_STENCIL_BITS) == 0 \
                or GL.glIsEnabled(GL.GL_STENCIL_TEST):
            return
        ExcavationGl._ensure()
        GL.glEnable(GL.GL_STENCIL_TEST)
        GL.glStencilMask(MASK_BIT)
        GL.glClearStencil(0)
        GL.glClear(GL.GL_STENCIL_BUFFER_BIT)
        GL.glStencilFunc(GL.GL_ALWAYS, MASK_BIT, MASK_BIT)
        GL.glStencilOp(GL.GL_KEEP, GL.GL_KEEP, GL.GL_REPLACE)
        GL.glColorMask(False, False, False, False)
        GL.glDepthMask(False)
        depth_test = GL.glIsEnabled(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_DEPTH_TEST)
        for excavation in excavations:
            GL.glPushMatrix()
            GL.glMultMatrixd(ExcavationGl._matrix(excavation, player_x, player_z))
            ExcavationGl._rim(excavation, world).cap.draw_depth()
            GL.glPopMatrix()
        if depth_test:
            GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glColorMask(True, True, True, True)
        GL.glDepthMask(True)
        GL.glStencilFunc(GL.GL_NOTEQUAL, MASK_BIT, MASK_BIT)
        GL.glStencilOp(GL.GL_KEEP, GL.GL_KEEP, GL.GL_KEEP)
        ExcavationGl._masked = True

    @staticmethod
    def unmask() -> None:
        """After the ground is drawn."""
        if ExcavationGl._masked:
            GL.glDisable(GL.GL_STENCIL_TEST)
            GL.glStencilMask(0xFF)
            ExcavationGl._masked = False
    # endregion

    # region Drawing
    @staticmethod
    def draw(excavations: List[Excavation], world: World, player_x: float, player_z: float,
             light: SurfaceLight) -> None:
        """What the sun lights: the floor, walls, boulders and the entrance. Call it where the shadows are received."""
        if not excavations:
            return
        shared = ExcavationGl._ensure()
        GL.glEnable(GL.GL_DEPTH_TEST)
        tint = np.array(light.tint, dtype=np.float64)
        sun = np.array([light.sun.x, light.sun.y, light.sun.z])
        for excavation in excavations:
            local_sun = ExcavationGl._local(excavation, sun)
            rim = ExcavationGl._rim(excavation, world)
            GL.glPushMatrix()
            GL.glMultMatrixd(ExcavationGl._matrix(excavation, player_x, player_z))
            floor = shared.floor(excavation.length, excavation.width)
            floor.light(local_sun, tint)
            floor.draw(shared.grain)
            if excavation.trench:
                geometry = ExcavationGl._trench(excavation)
                rim.walls.light(local_sun, tint)
                rim.walls.draw(HavenGl.concrete() if excavation.haven else shared.strata)
                geometry.light(local_sun, WHITE)
                geometry.draw()
                tunnel = ExcavationGl._tunnel(excavation)
                tunnel.light(local_sun, WHITE)
                tunnel.draw()
                if excavation.haven:
                    HavenGl.draw(excavation, local_sun, tint)
            else:
                rim.walls.light(local_sun, tint)
                rim.walls.draw(shared.strata)
                shared.boulders.light(local_sun, tint)
                shared.boulders.draw()
            for mesh, texture, colour in ((shared.collar, shared.strata, WHITE), (shared.band, shared.steel, WHITE),
                                          (shared.facade, shared.grain, WHITE), (shared.details, 0, WHITE)):
                mesh.light(local_sun, colour)
                mesh.draw(texture)
            GL.glPopMatrix()

    @staticmethod
    def draw_unlit(excavations: List[Excavation], player_x: float, player_z: float) -> None:
        """The adits and the trench's lamps, whose light is their own: draw them outside the shadows."""
        if not excavations:
            return
        shared = ExcavationGl._ensure()
        GL.glEnable(GL.GL_DEPTH_TEST)
        for excavation in excavations:
            GL.glPushMatrix()
            GL.glMultMatrixd(ExcavationGl._matrix(excavation, player_x, player_z))
            shared.adit(excavation.adit_length).draw()
            shared.beacons.draw()
            if excavation.trench:
                ExcavationGl._draw_lamps(excavation, shared.glow)
            glass = ExcavationGl._rims[excavation.pit].glass if excavation.pit in ExcavationGl._rims else None
            if glass is not None:
                HavenGl.draw_glass(glass)
            GL.glPopMatrix()

    @staticmethod
    def _draw_lamps(excavation: Excavation, glow_texture: int) -> None:
        """The trench's lamps: the lanterns, then their halos and pools added over the scene (no depth writes)."""
        if excavation.haven not in ExcavationGl._lamp_meshes:
            ExcavationGl._lamp_meshes[excavation.haven] = _build_lamps(excavation)
        heads, glow = ExcavationGl._lamp_meshes[excavation.haven]
        heads.draw()
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_ONE, GL.GL_ONE)
        GL.glDepthMask(False)
        glow.draw(glow_texture)
        GL.glDepthMask(True)
        GL.glDisable(GL.GL_BLEND)

    @staticmethod
    def cast(excavations: List[Excavation], world: World, player_x: float, player_z: float) -> None:
        """Into a shadow cascade (its matrices set by the caller, the ground drawn): the ground over each pit erased
            from
        its depth, then the walls and the boulders drawn in, which cast the pit's shadows."""
        shared = ExcavationGl._ensure()
        for excavation in excavations:
            rim = ExcavationGl._rim(excavation, world)
            GL.glPushMatrix()
            GL.glMultMatrixd(ExcavationGl._matrix(excavation, player_x, player_z))
            GL.glDepthFunc(GL.GL_ALWAYS)
            GL.glDepthRange(1.0, 1.0)
            rim.cap.draw_depth()
            GL.glDepthRange(0.0, 1.0)
            GL.glDepthFunc(GL.GL_LESS)
            rim.walls.draw_depth()
            if excavation.trench:
                ExcavationGl._trench(excavation).draw_depth()
            else:
                shared.boulders.draw_depth()
            GL.glPopMatrix()
    # endregion

    # region Helpers
    @staticmethod
    def _ensure() -> _Shared:
        if ExcavationGl._shared is None:
            ExcavationGl._shared = _Shared()
        return ExcavationGl._shared

    @staticmethod
    def _matrix(excavation: Excavation, player_x: float, player_z: float) -> List[float]:
        """The pit's frame in the view's: x along the axis, z across, origin at the foot of the head wall's middle. The
        camera is subtracted here, in double precision, as for the outposts."""
        pit = excavation.pit
        head_x, head_z = pit.x - pit.cos * pit.half_length, pit.z - pit.sin * pit.half_length
        return [pit.cos, 0.0, pit.sin, 0.0, 0.0, 1.0, 0.0, 0.0, -pit.sin, 0.0, pit.cos, 0.0,
                head_x - player_x, pit.floor, head_z - player_z, 1.0]

    @staticmethod
    def _local(excavation: Excavation, vector: np.ndarray) -> np.ndarray:
        """A direction of the surface frame in the pit's frame."""
        pit = excavation.pit
        return np.array([vector[0] * pit.cos + vector[2] * pit.sin, vector[1],
                         -vector[0] * pit.sin + vector[2] * pit.cos])

    @staticmethod
    def _trench(excavation: Excavation) -> Mesh:
        """The trench's geometry, the same for every trench (and for every haven), in the pit's frame, made once."""
        if excavation.haven not in ExcavationGl._trench_meshes:
            ExcavationGl._ensure()
            ExcavationGl._trench_meshes[excavation.haven] = _build_trench(excavation)
        return ExcavationGl._trench_meshes[excavation.haven]

    @staticmethod
    def _tunnel(excavation: Excavation) -> Mesh:
        """The tunnel beyond a trench's far wall: each pit's own, as its slope is."""
        if excavation.pit not in ExcavationGl._tunnels:
            geometry = Quads()
            _far_tunnel(geometry, excavation.length, excavation.far_tunnel_length, excavation.far_rise)
            ExcavationGl._tunnels[excavation.pit] = geometry.mesh(lit=True)
        return ExcavationGl._tunnels[excavation.pit]

    @staticmethod
    def _rim(excavation: Excavation, world: World) -> _Rim:
        """The walls and the cap of a pit, made once from the heights of the rim."""
        if excavation.pit not in ExcavationGl._rims:
            ExcavationGl._ensure()
            ExcavationGl._rims[excavation.pit] = ExcavationGl._build_rim(excavation, world)
        return ExcavationGl._rims[excavation.pit]

    @staticmethod
    def _build_rim(excavation: Excavation, world: World) -> _Rim:
        pit = excavation.pit
        tile = CONCRETE_TILE if excavation.haven else TILE  # the haven's walls are concrete
        length, half = 2 * pit.half_length, pit.half_width - WALL_INSET

        def tops(along: np.ndarray, across: np.ndarray) -> np.ndarray:
            """The ground's height over the floor at points `along` and `across` (arrays of one shape), as it would be
            without the pit."""
            xs = pit.x - pit.cos * pit.half_length + pit.cos * along - pit.sin * across
            zs = pit.z - pit.sin * pit.half_length + pit.sin * along + pit.cos * across
            return world.ground_lids(xs.ravel(), zs.ravel()).reshape(np.shape(xs)) - pit.floor

        quads = Quads()
        steps = max(2, int(length // RIM_SAMPLE))
        holes = [(b.along - b.width / 2.0, b.along + b.width / 2.0, float(b.side), b.height)
                 for b in excavation.buildings]
        for side in (1.0, -1.0):
            # the wall is split where the carved holes are, and has no part below each hole's top
            cuts = sorted({float(x) for x in np.linspace(0.0, length, steps + 1)}
                          | {min(max(x, 0.0), length) for a0, a1, s_side, _ in holes if s_side == side
                             for x in (a0, a1)})
            along = np.array(cuts)
            top = tops(along, np.full_like(along, side * (half + 1.0)))
            normal = (0.0, 0.0, -side)
            for k in range(len(along) - 1):
                a0, a1 = along[k], along[k + 1]
                middle = 0.5 * (a0 + a1)
                bottom = next((h for h0, h1, s_side, h in holes if s_side == side and h0 <= middle <= h1), 0.0)
                if top[k] <= bottom and top[k + 1] <= bottom:
                    continue
                quads.add([(a0, bottom, side * half), (a1, bottom, side * half), (a1, top[k + 1], side * half),
                           (a0, top[k], side * half)], normal=normal, colour=(255, 255, 255),
                          uvs=[(a0 / tile, bottom / tile), (a1 / tile, bottom / tile), (a1 / tile, top[k + 1] / tile),
                               (a0 / tile, top[k] / tile)])
        strips = np.linspace(-half, half, int(2 * half // SLAB) + 1)
        far = tops(np.full_like(strips, length + 1.0), strips)
        for k in range(len(strips) - 1):
            z0, z1 = strips[k], strips[k + 1]
            # a trench's far wall has the tunnel's mouth in it, from the floor to the tunnel's roof
            bottom = ADIT_HEIGHT if excavation.trench and abs(0.5 * (z0 + z1)) < ADIT_WIDTH / 2.0 else 0.0
            if far[k] <= bottom and far[k + 1] <= bottom:
                continue
            quads.add([(length - WALL_INSET, bottom, z0), (length - WALL_INSET, bottom, z1),
                       (length - WALL_INSET, far[k + 1], z1), (length - WALL_INSET, far[k], z0)],
                      normal=(-1.0, 0.0, 0.0), colour=(255, 255, 255),
                      uvs=[(z0 / tile, bottom / tile), (z1 / tile, bottom / tile), (z1 / tile, far[k + 1] / tile),
                           (z0 / tile, far[k] / tile)])
        slabs = np.linspace(-pit.half_width, pit.half_width, int(2 * pit.half_width // SLAB) + 1)
        middle = 0.5 * (slabs[:-1] + slabs[1:])
        head = tops(np.full_like(middle, -2.0), middle)
        for k in range(len(slabs) - 1):
            z0, z1 = slabs[k], slabs[k + 1]
            bottom = ADIT_HEIGHT if abs(middle[k]) < HEAD_OPENING else 0.0
            if head[k] > bottom:
                quads.add([(WALL_INSET, bottom, z0), (WALL_INSET, bottom, z1), (WALL_INSET, head[k], z1),
                           (WALL_INSET, head[k], z0)], normal=(1.0, 0.0, 0.0), colour=(255, 255, 255),
                          uvs=[(z0 / tile, bottom / tile), (z1 / tile, bottom / tile), (z1 / tile, head[k] / tile),
                               (z0 / tile, head[k] / tile)])
        # the cap: the ground over the whole footprint, as the terrain draws it, to cut out and to erase
        cap_along = np.linspace(0.0, length, int(length // CAP_SAMPLE) + 1)
        cap_across = np.linspace(-pit.half_width, pit.half_width, int(2 * pit.half_width // CAP_SAMPLE) + 1)
        grid_a, grid_z = np.meshgrid(cap_along, cap_across, indexing='ij')
        grid = np.stack([grid_a, tops(grid_a, grid_z), grid_z], axis=-1)
        cap_quads = np.stack([grid[:-1, :-1], grid[1:, :-1], grid[1:, 1:], grid[:-1, 1:]], axis=2).reshape(-1, 3)
        glass = HavenGl.build_glass(excavation, world) if excavation.haven else None
        return _Rim(quads.mesh(lit=True), Mesh(cap_quads), glass)
    # endregion
