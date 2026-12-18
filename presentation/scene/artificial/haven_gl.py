"""A haven's Vault, drawn in the frame of its pit (as excavation_gl.py draws the trench it grows from): concrete walls, the
buildings of the walls with window textures, the buildings, lawns, trees, obelisks and poster boards of the floor, and
the glass vault over it all.

What stands on the floor is the same in every haven of a size (HAVEN_LAYOUTS) and made once for each size; the posters are each haven's own, the
glass follows each pit's rim. Everything is static GPU buffers, lit on the CPU when the sun moves, like the trench. The
glass is last and blended: ribs are lines (written to the depth buffer), the panes one faint layer (not written).
"""

from __future__ import annotations
import math
import os
import random
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

import numpy as np
import pygame
from OpenGL import GL

from common.paths import resource_path
from presentation.scene.artificial.outpost_poster import aspect_of
from presentation.scene.artificial.outposts import Outposts
from presentation.scene.artificial.static_mesh import Mesh, Quads
from universe.artifacts.settlements.excavation import (
    HAVEN_LAYOUTS, HAVEN_ROOF_RISE, HAVEN_WALLS, HAVEN_WIDTH)

if TYPE_CHECKING:
    from universe.artifacts.settlements.excavation import Excavation
    from universe.bodies.world import World

CONCRETE_TILE = 6.0       # m, one repeat of the concrete photo on the walls
FACADE_TILE = 12.0        # m, one repeat of the window texture (four floors of three windows)
ROOF_TILE = 16.0          # m, one repeat of the rooftop texture
PANE = 20.0               # m, one pane of the glass roof
GLASS_ALPHA = 0.30
RIB_GREY = (0.46, 0.48, 0.52)
GLASS_SHADE = 0.95
LAWN_COLOURS = ((74, 128, 62), (66, 118, 56), (86, 136, 66), (78, 122, 70))
PAVING = (176, 174, 168)
TRUNK = (96, 70, 48)
WATER = (52, 98, 142)
STONE = (222, 216, 200)
STONE_TIP = (238, 232, 214)
STEEL_GREY = (130, 132, 138)
BOARD_PLAIN = (150, 150, 152)
BOARD_HEIGHT = 10.0       # m, of a poster board
BOARD_BASE = 4.0          # m, from the floor to the poster
BOARD_EDGE = 8.0          # m, from the axis
WHITE = np.array([255.0, 255.0, 255.0])
CORNER_UV = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]


def _upload(rgba: np.ndarray, wrap: int = GL.GL_REPEAT) -> int:
    height, width = rgba.shape[:2]
    texture = int(GL.glGenTextures(1))
    GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, wrap)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, wrap)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR)
    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
    GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, width, height, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                    np.ascontiguousarray(rgba, dtype=np.uint8))
    GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
    return texture


def _rgba(surface: pygame.Surface) -> np.ndarray:
    rgb = pygame.surfarray.array3d(surface).swapaxes(0, 1)
    return np.dstack([rgb, np.full(rgb.shape[:2], 255)])


def _concrete_texture() -> int:
    """The outposts' concrete photo, mirrored over its edges (it does not tile)."""
    path = resource_path('textures', 'concrete.png')
    surface = pygame.image.load(path).convert() if os.path.exists(path) else pygame.Surface((8, 8))
    if not os.path.exists(path):
        surface.fill((150, 148, 144))
    return _upload(_rgba(surface), GL.GL_MIRRORED_REPEAT)


def _facade_texture() -> int:
    """FACADE_TILE of facade: four floors of three windows, about one in five lit."""
    size = 256
    generator = random.Random(9)
    surface = pygame.Surface((size, size))
    surface.fill((214, 212, 206))
    unit = size / FACADE_TILE
    for floor in range(4):
        for column in range(3):
            x, y = (column * 4 + 1.0) * unit, (floor * 3 + 0.9) * unit
            lit = generator.random() < 0.18
            top = (255, 222, 150) if lit else (66, 80, 100)
            bottom = (240, 190, 110) if lit else (96, 110, 130)
            for row in range(int(1.4 * unit)):
                fraction = row / (1.4 * unit)
                pygame.draw.line(surface, tuple(int(top[i] + (bottom[i] - top[i]) * fraction) for i in range(3)),
                                 (x, y + row), (x + 2.0 * unit, y + row))
            pygame.draw.rect(surface, (150, 148, 144), (x, y, 2.0 * unit, 1.4 * unit), 2)
        pygame.draw.line(surface, (170, 168, 162), (0, floor * 3 * unit), (size, floor * 3 * unit), 2)
    return _upload(_rgba(surface))


def _roof_texture() -> int:
    """ROOF_TILE of rooftop: dark gravel, two rows of solar panels, a few vent boxes and a round skylight."""
    size = 256
    generator = np.random.default_rng(3)
    surface = pygame.Surface((size, size))
    surface.fill((88, 84, 80))
    pixels = pygame.surfarray.pixels3d(surface)
    pixels[:] = np.clip(pixels + generator.integers(-14, 15, (size, size, 1)), 0, 255)
    del pixels
    for row in range(2):
        top = 20 + row * 110
        pygame.draw.rect(surface, (36, 52, 84), (14, top, 228, 84))
        for x in range(14, 242, 38):
            pygame.draw.line(surface, (120, 130, 150), (x, top), (x, top + 84), 2)
        for y in range(top, top + 84, 28):
            pygame.draw.line(surface, (120, 130, 150), (14, y), (242, y), 2)
    pygame.draw.rect(surface, (150, 148, 142), (178, 4, 52, 12))
    pygame.draw.rect(surface, (150, 148, 142), (20, 232, 40, 18))
    pygame.draw.circle(surface, (170, 190, 200), (228, 238), 11)
    pygame.draw.rect(surface, (60, 58, 56), (0, 0, size, size), 3)
    return _upload(_rgba(surface))


def _glass_texture() -> int:
    """One pane: pale blue and fairly clear, with a faint glint across it (the ribs are lines)."""
    size = 256
    rgba = np.zeros((size, size, 4), dtype=np.uint8)
    ys, xs = np.mgrid[0:size, 0:size]
    glint = np.clip(1.0 - np.abs((xs - ys) - 20) / 26.0, 0.0, 1.0)
    rgba[..., 3] = (GLASS_ALPHA * 255 + 50 * glint).astype(np.uint8)
    rgba[..., :3] = (np.array([160, 205, 232]) + 60 * glint[..., None] * np.array([0.6, 0.45, 0.2])).astype(np.uint8)
    return _upload(rgba)


def _box(facades: Quads, roofs: Quads, a0: float, a1: float, z_low: float, z_high: float, height: float,
         colour: Tuple[int, int, int], faces: str = 'fbls') -> None:
    """A building's facades (`faces`: f front toward lower z, b back, l and s the ends) with the window texture, and its
    roof with the rooftop one. A wall building has no back face: the rock holds it."""
    def facade(points: List[Tuple[float, float, float]], normal: Tuple[float, float, float], length: float) -> None:
        facades.add(points, normal=normal, colour=colour,
                    uvs=[(0.0, 0.0), (length / FACADE_TILE, 0.0), (length / FACADE_TILE, height / FACADE_TILE),
                         (0.0, height / FACADE_TILE)])
    if 'f' in faces:
        facade([(a0, 0.0, z_low), (a1, 0.0, z_low), (a1, height, z_low), (a0, height, z_low)], (0.0, 0.0, -1.0),
               a1 - a0)
    if 'b' in faces:
        facade([(a1, 0.0, z_high), (a0, 0.0, z_high), (a0, height, z_high), (a1, height, z_high)], (0.0, 0.0, 1.0),
               a1 - a0)
    if 'l' in faces:
        facade([(a0, 0.0, z_high), (a0, 0.0, z_low), (a0, height, z_low), (a0, height, z_high)], (-1.0, 0.0, 0.0),
               z_high - z_low)
    if 's' in faces:
        facade([(a1, 0.0, z_low), (a1, 0.0, z_high), (a1, height, z_high), (a1, height, z_low)], (1.0, 0.0, 0.0),
               z_high - z_low)
    w, d = (a1 - a0) / ROOF_TILE, (z_high - z_low) / ROOF_TILE
    roofs.add([(a0, height + 0.1, z_low), (a1, height + 0.1, z_low), (a1, height + 0.1, z_high),
               (a0, height + 0.1, z_high)], normal=(0.0, 1.0, 0.0), colour=(255, 255, 255),
              uvs=[(0.0, 0.0), (w, 0.0), (w, d), (0.0, d)])


def _flat(quads: Quads, a0: float, a1: float, z0: float, z1: float, y: float, colour: Tuple[int, int, int]) -> None:
    quads.add([(a0, y, z0), (a1, y, z0), (a1, y, z1), (a0, y, z1)], normal=(0.0, 1.0, 0.0), colour=colour)


def _tree(quads: Quads, x: float, z: float, height: float, radius: float, colour: Tuple[int, int, int]) -> None:
    """A trunk (four quads) and a four-sided crown that comes to a point."""
    t = 0.25
    for (x0, z0, x1, z1, normal) in ((-t, -t, t, -t, (0, 0, -1)), (t, -t, t, t, (1, 0, 0)), (t, t, -t, t, (0, 0, 1)),
                                     (-t, t, -t, -t, (-1, 0, 0))):
        quads.add([(x + x0, 0, z + z0), (x + x1, 0, z + z1), (x + x1, height * 0.45, z + z1),
                   (x + x0, height * 0.45, z + z0)], normal=normal, colour=TRUNK)
    apex = (x, height, z)
    ring = [(x - radius, height * 0.35, z - radius), (x + radius, height * 0.35, z - radius),
            (x + radius, height * 0.35, z + radius), (x - radius, height * 0.35, z + radius)]
    for i in range(4):
        p0, p1 = ring[i], ring[(i + 1) % 4]
        nx, nz = (p0[0] + p1[0]) / 2.0 - x, (p0[2] + p1[2]) / 2.0 - z
        norm = math.hypot(nx, nz) or 1.0
        quads.add([p0, p1, apex, apex], normal=(nx / norm * 0.8, 0.6, nz / norm * 0.8), colour=colour)


def _obelisk(quads: Quads, x: float, z: float) -> None:
    """A stepped plinth, a four-sided shaft that narrows, and a pointed tip."""
    base, top, shaft, tip = 1.7, 0.85, 26.0, 29.0
    for w, y0, y1 in ((4.4, 0.0, 0.6), (3.4, 0.6, 1.4)):
        for (ax, az, bx, bz, normal) in ((-w, -w, w, -w, (0, 0, -1)), (w, -w, w, w, (1, 0, 0)), (w, w, -w, w, (0, 0, 1)),
                                         (-w, w, -w, -w, (-1, 0, 0))):
            quads.add([(x + ax, y0, z + az), (x + bx, y0, z + bz), (x + bx, y1, z + bz), (x + ax, y1, z + az)],
                      normal=normal, colour=STONE)
        quads.add([(x - w, y1, z - w), (x + w, y1, z - w), (x + w, y1, z + w), (x - w, y1, z + w)],
                  normal=(0, 1, 0), colour=STONE)
    bottom = [(-base, -base), (base, -base), (base, base), (-base, base)]
    narrow = [(-top, -top), (top, -top), (top, top), (-top, top)]
    for i in range(4):
        b0, b1, t0, t1 = bottom[i], bottom[(i + 1) % 4], narrow[i], narrow[(i + 1) % 4]
        mx, mz = (b0[0] + b1[0]) / 2.0, (b0[1] + b1[1]) / 2.0
        norm = math.hypot(mx, mz)
        quads.add([(x + b0[0], 1.4, z + b0[1]), (x + b1[0], 1.4, z + b1[1]), (x + t1[0], shaft, z + t1[1]),
                   (x + t0[0], shaft, z + t0[1])], normal=(mx / norm, 0.05, mz / norm), colour=STONE)
        quads.add([(x + t0[0], shaft, z + t0[1]), (x + t1[0], shaft, z + t1[1]), (x, tip, z), (x, tip, z)],
                  normal=(mx / norm * 0.8, 0.6, mz / norm * 0.8), colour=STONE_TIP)


class _Shared:
    """What every haven has the same: the textures."""

    def __init__(self) -> None:
        self.concrete = _concrete_texture()
        self.facade = _facade_texture()
        self.roof = _roof_texture()
        self.glass = _glass_texture()


class _Look:
    """The meshes of the layout of one haven size."""

    def __init__(self, size: int) -> None:
        layout = HAVEN_LAYOUTS[size]
        facades, roofs, ground, plants, stone = Quads(), Quads(), Quads(), Quads(), Quads()
        half = HAVEN_WIDTH / 2.0
        for b in HAVEN_WALLS[size]:  # carved into the wall: the front and the ends show, the rock holds the back
            _box(facades, roofs, b.along - b.width / 2.0, b.along + b.width / 2.0,
                 *sorted((b.side * (half - b.standing), b.side * half)), b.height, b.colour,
                 'fls' if b.side > 0 else 'bls')
        for b in layout.buildings:
            _box(facades, roofs, b.along0, b.along1, min(b.across0, b.across1), max(b.across0, b.across1), b.height,
                 b.colour)
        for g in layout.ground:
            if g.lawn:
                _flat(ground, g.along0, g.along1, g.across0, g.across1, 0.1, LAWN_COLOURS[g.colour])
            else:
                _flat(ground, g.along0, g.along1, g.across0, g.across1, 0.08, PAVING)
        for lake in layout.lakes:  # an ellipse as a fan of triangles
            n = 16
            for i in range(n):
                p0, p1 = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
                ground.add([(lake.along, 0.14, lake.across),
                            (lake.along + lake.half_along * math.cos(p0), 0.14, lake.across + lake.half_across * math.sin(p0)),
                            (lake.along + lake.half_along * math.cos(p1), 0.14, lake.across + lake.half_across * math.sin(p1)),
                            (lake.along + lake.half_along * math.cos(p1), 0.14, lake.across + lake.half_across * math.sin(p1))],
                           normal=(0.0, 1.0, 0.0), colour=WATER)
        for t in layout.trees:
            _tree(plants, t.along, t.across, t.height, t.radius, LAWN_COLOURS[t.colour])
        for along, across in layout.obelisks:
            _obelisk(stone, along, across)
        self.facades, self.roofs = facades.mesh(lit=True), roofs.mesh(lit=True)
        self.ground, self.plants = ground.mesh(lit=True), plants.mesh(lit=True)
        self.stone = stone.mesh(lit=True)


def _board_frame(quads: Quads, along: float, side: int, width: float) -> None:
    z = side * BOARD_EDGE
    normal = (0.0, 0.0, -float(side))
    y1 = BOARD_BASE + BOARD_HEIGHT
    left, right = along - width / 2.0, along + width / 2.0
    for edge in (left + 1.0, right - 1.0):
        quads.add([(edge - 0.3, 0.0, z), (edge + 0.3, 0.0, z), (edge + 0.3, y1, z), (edge - 0.3, y1, z)],
                  normal=normal, colour=STEEL_GREY)
    quads.add([(left - 0.4, BOARD_BASE - 0.4, z), (right + 0.4, BOARD_BASE - 0.4, z), (right + 0.4, y1 + 0.4, z),
               (left - 0.4, y1 + 0.4, z)], normal=normal, colour=STEEL_GREY)


class Glass:
    """The glass roof of one pit: panes, ribs, and the boards of its posters."""

    def __init__(self, panes: Mesh, ribs: np.ndarray) -> None:
        self.panes = panes
        self.ribs = ribs


class HavenGl:
    """Draws the havens' Vaults: `draw` where the shadows are received, `draw_glass` last."""

    _shared: Optional[_Shared] = None
    _looks: Dict[int, _Look] = {}
    _boards: Dict[Tuple[int, Tuple[Optional[str], ...]], Tuple[Mesh, List[Tuple[Optional[str], Mesh]]]] = {}

    @staticmethod
    def preload() -> None:
        """The textures, ahead of the first haven seen."""
        HavenGl._ensure()

    @staticmethod
    def concrete() -> int:
        """The texture of the walls of a haven."""
        return HavenGl._ensure().concrete

    @staticmethod
    def facade() -> int:
        """The window texture of the facades (FACADE_TILE of wall; its lit windows are the ones of the night)."""
        return HavenGl._ensure().facade

    @staticmethod
    def _ensure() -> _Shared:
        if HavenGl._shared is None:
            HavenGl._shared = _Shared()
        return HavenGl._shared

    @staticmethod
    def draw(excavation: Excavation, local_sun: np.ndarray, tint: np.ndarray) -> None:
        """The buildings, the floor's coverings, plants, obelisks and boards, in the pit's frame (matrix set)."""
        shared = HavenGl._ensure()
        if excavation.haven not in HavenGl._looks:
            HavenGl._looks[excavation.haven] = _Look(excavation.haven)
        look = HavenGl._looks[excavation.haven]
        for mesh, texture, colour in ((look.facades, shared.facade, WHITE), (look.roofs, shared.roof, WHITE),
                                      (look.ground, 0, tint), (look.plants, 0, tint), (look.stone, 0, WHITE)):
            mesh.light(local_sun, colour)
            mesh.draw(texture)
        frames, posters = HavenGl._board_meshes(excavation)
        frames.light(local_sun, WHITE)
        frames.draw()
        for path, mesh in posters:
            mesh.draw(Outposts.poster_texture(path) if path else 0)

    @staticmethod
    def _board_meshes(excavation: Excavation) -> Tuple[Mesh, List[Tuple[Optional[str], Mesh]]]:
        """The stands of a haven's boards, and their posters, one mesh for each distinct poster (None: plain boards)."""
        key = (excavation.haven, excavation.posters)
        if key not in HavenGl._boards:
            by_path: Dict[Optional[str], Quads] = {}
            stands = Quads()
            for index, (along, side) in enumerate(excavation.layout.boards):
                path = excavation.posters[index] if index < len(excavation.posters) else None
                width = BOARD_HEIGHT * (aspect_of(path) if path else 1.25)
                quads = by_path.setdefault(path, Quads())
                _board_frame(stands, along, side, width)
                z = side * BOARD_EDGE - side * 0.3
                us = (1.0, 0.0, 0.0, 1.0) if side > 0 else (0.0, 1.0, 1.0, 0.0)  # the world is left-handed
                quads.add([(along - width / 2.0, BOARD_BASE, z), (along + width / 2.0, BOARD_BASE, z),
                           (along + width / 2.0, BOARD_BASE + BOARD_HEIGHT, z),
                           (along - width / 2.0, BOARD_BASE + BOARD_HEIGHT, z)],
                          colour=(240, 240, 240) if path else BOARD_PLAIN,
                          uvs=[(us[0], 1.0), (us[1], 1.0), (us[2], 0.0), (us[3], 0.0)])
            HavenGl._boards[key] = (stands.mesh(lit=True), [(path, quads.mesh()) for path, quads in by_path.items()])
        return HavenGl._boards[key]

    @staticmethod
    def build_glass(excavation: Excavation, world: World) -> Glass:
        """The glass vault of a haven's pit, made once from the heights of its rim."""
        HavenGl._ensure()
        return _build_glass(excavation, world)

    @staticmethod
    def draw_glass(glass: _Glass, shade: float = GLASS_SHADE) -> None:
        """The glass vault: ribs, then the panes blended over what is behind them (in the pit's frame, matrix set)."""
        shared = HavenGl._ensure()
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glColor3f(*(c * shade for c in RIB_GREY))
        GL.glLineWidth(1.0)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, glass.ribs)
        GL.glDrawArrays(GL.GL_LINES, 0, len(glass.ribs))
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glColor4f(shade, shade, shade, 1.0)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(False)
        glass.panes.draw(shared.glass)
        GL.glDepthMask(True)
        GL.glDisable(GL.GL_BLEND)
        GL.glColor4f(1.0, 1.0, 1.0, 1.0)


def _build_glass(excavation: Excavation, world: World) -> Glass:
    """The vault of one pit: a shallow arc over its width whose eaves follow the rim along both sides, closed at both
    ends down to the rim, in panes of about PANE metres."""
    pit = excavation.pit
    half, length = pit.half_width, 2.0 * pit.half_length

    def rim(along: np.ndarray, across: np.ndarray) -> np.ndarray:
        """The natural ground's height over the floor at these points (arrays)."""
        along, across = np.asarray(along, dtype=float), np.asarray(across, dtype=float)
        xs = pit.x - pit.cos * pit.half_length + pit.cos * along - pit.sin * across
        zs = pit.z - pit.sin * pit.half_length + pit.sin * along + pit.cos * across
        return world.ground_lids(xs.ravel(), zs.ravel()).reshape(np.shape(xs)) - pit.floor

    radius = (half ** 2 + HAVEN_ROOF_RISE ** 2) / (2 * HAVEN_ROOF_RISE)
    points = []
    for i in range(23):
        x = -half + 2 * half * i / 22
        points.append((x, math.sqrt(max(radius ** 2 - x ** 2, 0.0)) - (radius - HAVEN_ROOF_RISE)))
    steps = int(length // PANE)
    along = np.linspace(0.0, length, steps + 1)
    left, right = rim(along, np.full_like(along, -half)), rim(along, np.full_like(along, half))

    def roof(i: int, across: float, rise: float) -> tuple:
        t = (across + half) / (2 * half)
        return (along[i], left[i] + (right[i] - left[i]) * t + rise, across)

    sections = []
    for (c0, r0), (c1, r1) in zip(points[:-1], points[1:]):
        n = max(1, round(math.hypot(c1 - c0, r1 - r0) / PANE))
        sections += [(c0 + (c1 - c0) * k / n, r0 + (r1 - r0) * k / n, c0 + (c1 - c0) * (k + 1) / n,
                      r0 + (r1 - r0) * (k + 1) / n) for k in range(n)]
    panes, ribs = [], []
    uvs = []
    for i in range(steps):
        for c0, r0, c1, r1 in sections:
            panes += [roof(i, c0, r0), roof(i + 1, c0, r0), roof(i + 1, c1, r1), roof(i, c1, r1)]
            uvs += CORNER_UV
            ribs += [roof(i, c0, r0), roof(i + 1, c0, r0), roof(i, c0, r0), roof(i, c1, r1)]
    c0, r0, c1, r1 = sections[-1]
    ribs += [roof(i, c1, r1) for i in range(steps) for i in (i, i + 1)]
    for c0, r0, c1, r1 in sections:
        ribs += [roof(steps, c0, r0), roof(steps, c1, r1)]
    for end, i in ((0.0, 0), (length, steps)):  # the ends, from the rim up to the roof
        # all the points of an end at once: asking the ground one at a time took a third of a second
        low = rim(np.full(len(sections), end), np.array([section[0] for section in sections]))
        high = rim(np.full(len(sections), end), np.array([section[2] for section in sections]))
        for (c0, r0, c1, r1), lo0, lo1 in zip(sections, low.tolist(), high.tolist()):
            top0, top1 = roof(i, c0, r0)[1], roof(i, c1, r1)[1]
            lo0, lo1 = min(lo0, top0), min(lo1, top1)
            n = max(1, math.ceil(max(top0 - lo0, top1 - lo1) / PANE))
            for k in range(n):
                f0, f1 = k / n, (k + 1) / n
                panes += [(end, lo0 + (top0 - lo0) * f0, c0), (end, lo1 + (top1 - lo1) * f0, c1),
                          (end, lo1 + (top1 - lo1) * f1, c1), (end, lo0 + (top0 - lo0) * f1, c0)]
                uvs += CORNER_UV
                ribs += [(end, lo0 + (top0 - lo0) * f1, c0), (end, lo1 + (top1 - lo1) * f1, c1)]
            ribs += [(end, lo0, c0), (end, top0, c0)]
    return Glass(Mesh(np.array(panes), uvs=np.array(uvs)), np.array(ribs, dtype=np.float32))
