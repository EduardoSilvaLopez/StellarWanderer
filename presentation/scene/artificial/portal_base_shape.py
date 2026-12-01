"""The shape of a portal base as triangles, in metres, in the base's own frame: z is the axis of the ring (the star
is toward -z), x and y are the width and the height of the hangar.

At a ring radius of 100 m (`REFERENCE_RADIUS`) the parts are, from the outside in:
  * the ring: 10 m thick (radially) and 15 m wide, spinning. Its floor is just inside its outer wall, and "up" is
    toward the axis, so the outer and the inner walls are the floor and the ceiling (dark plating with a few beacons
    for the ships that approach, and the sector numbers on the ceiling), and the two faces at the ends are the sides,
    where the levels of the buildings show as rows of windows, some lit.
  * four spokes, 2.5 x 2.5 m, at 0, 90, 180 and 270 degrees, from the hub to the ring (the lifts go along them).
  * the hub: a cylinder of 9 m of radius and 8 m long, spinning, where the spokes meet. Behind the hangar.
  * the hangar: a box of 12 m wide, 10 high and 44 deep, its four long edges cut (an octagon with four short sides
    in the corners), that does not spin. Its rear end is the hub's front end, so it
    sticks out in front of the ring (toward the star). Its mouth, 10 x 8 m, opens on the docking place, 19 m deep
    (the interior is only drawn from the outside, `interior`), and behind it the hangar is closed: the parking of
    other ships, only suggested.
  * four ion thrusters on the ring's face that looks at the star, at 45 degrees between the spokes.
  * inside the docking place (seen from the mouth): the rails of the arms along the ceiling, and a sliding door at
    its back in two leaves, in a frame.
Every dimension grows in proportion to the ring's radius, but the textures keep their size in metres: a bigger base
has more plating and more windows, not bigger ones (the textures are in tools/generate_portal_base_texture.py).

A base of the medium size (`make_model(..., rings=2)`, dimensions in universe/artifacts/settlements/
portal_base_solid.py, fixed whatever the radius) has, behind the small ring's hub, an octagonal chamber that does not
spin (three times the hangar), then a hub, six spokes and a ring three times those of the small one, spinning on their
own (slower, for the same weight). The thrusters are the medium ring's, larger, and the small ring has none. The
medium ring is the same, with more levels. A base of the third size (`rings=3`) has a third ring equal to it, with
no thrusters, after a chamber and a hub equal to the ones before the second. Each ring has its own letter on its
sector numbers: A for the small one, B and C for the middle ones.

The light is the star's alone and is parallel to the axis, so a face is lit by how much it looks at the star and nothing
changes as the ring spins: the lighting is baked into the colours of the vertices once.

The result is a `BaseModel`: groups of vertices that the renderer (presentation/scene/artificial/portal_base_gl.py)
draws with their own texture, those that spin with the ring and those that do not."""

from __future__ import annotations
import math
import random
from dataclasses import dataclass
from typing import Callable

import numpy as np

from universe.artifacts.settlements.portal_base_solid import (
    CHAMBER_CHAMFER, CHAMBER_DEPTH, CHAMBER_HEIGHT, CHAMBER_WIDTH, MEDIUM_HUB_LENGTH, MEDIUM_HUB_RADIUS,
    MEDIUM_RING_RADIUS, MEDIUM_RING_THICKNESS, MEDIUM_RING_WIDTH, MEDIUM_SPOKES, MEDIUM_SPOKE_SIZE,
    MEDIUM_THRUSTER_LENGTH, MEDIUM_THRUSTER_RADIUS, FLOOR_RADIUS_FRACTION, LARGE_HUB_LENGTH, LARGE_HUB_RADIUS,
    LARGE_RING_RADIUS, LARGE_RING_THICKNESS, LARGE_RING_WIDTH, LARGE_SPOKE_SIZE, LARGE_SPOKES, chamber_start,
    medium_centre_z,
)

REFERENCE_RADIUS = 100.0  # m, the outer radius of the ring that the dimensions below are for

RING_THICKNESS = 10.0
RING_WIDTH = 15.0
HUB_RADIUS = 9.0
HUB_LENGTH = 8.0
SPOKE_SIZE = 2.5
SPOKE_TILE = 8.0  # m that the spoke texture covers
SIDE_TILE = 32.0  # m that the plain plating of the sides covers
LEVELS_TILE = 64.0  # m that the levels texture covers along the wall (across it, 32 m)
HUB_TILE = 48.0  # m that the texture of the ends of the hubs (the cylinders that the lifts meet at) covers
LEVEL_ROWS = 12  # the rows of windows that the levels texture has
LEVEL_STEPS = 16  # the shifts of a tile of the levels texture: whole bands of windows
SIDE_SEGMENTS = 24  # for each tile of the levels texture, so that the plain parts round the engines fit
LEVEL_PITCH = 2.5  # m, about how high a level of the sides is: the rows are whole, so a base gets 2.2 to 3 m
LEVEL_TEXELS = 2.0  # m of the levels texture that a row of windows covers (tools/generate_portal_base_texture.py)
SHIELD_V = 24.0 / SIDE_TILE  # where the shielding band starts in the levels texture (after its twelve rows)
CEILING_CELL = 8.0  # m, a cell of the transparent sections of the medium ring's ceiling
CEILING_CELLS_ACROSS = 4  # of them across the ring
CEILING_PAD = 12.0  # m of plating between a transparent section and a lift or a number
SIDE_MARGIN = 2.0  # m of plain plating on a side, next to the ceiling and next to the floor, before the windows,
SIDE_MARGIN_FRACTION = 0.1  # or this share of the ring's thickness, if that is more: a large ring has wider margins
ENGINE_CLEARANCE = 1.6  # radii of a thruster's housing, round it on the side it sits on, without windows
HANGAR_WIDTH = 12.0
HANGAR_HEIGHT = 10.0
HANGAR_DEPTH = 44.0
HANGAR_CHAMFER = 1.0  # m cut off each of the four long edges of the hangar, along each side of the corner
MOUTH_WIDTH = 10.0
MOUTH_HEIGHT = 8.0
DOCKING_DEPTH = 19.0  # the docking place, from the mouth
THRUSTER_RADIUS = 3.0
THRUSTER_LENGTH = 10.0

HULL_TILE = 32.0  # m that the hull texture covers
PLAIN_PLATING = 0.8  # from here to the end of it (v) nothing shines: the frame of the mouth uses that part
INTERIOR_TILE = 16.0  # m that the interior texture covers
RAIL_SIZE = 0.6  # m, square, of the rails of the arms
DOOR_SEAM = 0.3  # m, the half of the gap between the two leaves of the door, at the middle
DOOR_FRAME = 0.6  # m, the width of the frame round the door, and how far it stands out (DOOR_FRAME_DEPTH)
DOOR_FRAME_DEPTH = 0.4
SEGMENTS_PER_TILE = 6  # round a wall, so that its silhouette is round

AMBIENT = 0.26  # of the light on a face that does not look at the star
AMBIENT_REAR = 0.16  # on a face that looks away from it
AMBIENT_INTERIOR = 0.32  # in the docking place, which is dark, with a few lamps
AMBIENT_DOOR = 0.2  # on the doors and the ramp, which are darker than the walls

MARKS_SIZE = (1024, 2304)  # the marks sheet; its rectangles (x, y, w, h) match tools/generate_portal_base_texture.py
# The sector numbers of each ring, by its letter: A1 to A4 for the small ring, B1 to B6 and C1 to C6 for the middle
# ones; from the fourth size the middle rings are A (six numbers) and B, and the large ring is C (eight numbers); from
# the fifth the two large rings are A and E (eight numbers each).
PLATES = {
    'A': [(0, 0, 256, 256), (256, 0, 256, 256), (512, 0, 256, 256), (768, 0, 256, 256), (0, 1280, 256, 256),
          (256, 1280, 256, 256), (0, 1536, 256, 256), (256, 1536, 256, 256)],
    'B': [(0, 512, 256, 256), (256, 512, 256, 256), (512, 512, 256, 256), (768, 512, 256, 256), (0, 768, 256, 256),
          (256, 768, 256, 256)],
    'C': [(512, 768, 256, 256), (768, 768, 256, 256), (0, 1024, 256, 256), (256, 1024, 256, 256),
          (512, 1024, 256, 256), (768, 1024, 256, 256), (512, 1280, 256, 256), (768, 1280, 256, 256)],
    'E': [(512, 1536, 256, 256), (768, 1536, 256, 256), (0, 1792, 256, 256), (256, 1792, 256, 256),
          (512, 1792, 256, 256), (768, 1792, 256, 256), (0, 2048, 256, 256), (256, 2048, 256, 256)],
}
STRIPES = (0, 272, 768, 64)
HUB_PANELS = {'hatch': (0, 344, 384, 160), 'vent': (384, 344, 384, 160)}  # on the sheet: grey panels for the hubs' ends
PANEL_SIZE = (12.0, 5.0)  # m, of such a panel
PANEL_AREA = 2300.0  # m2 of the end of a hub for each panel: they are few, and each is laid whole or not at all
PANEL_MARGIN = 3.0  # m, from a panel to the edge of the end, to what is attached to it and to another panel
CHEVRON = (784, 272, 224, 224)

# The hangar's own atlas (portal_base_hangar.png, 20 pixels per metre of the faces): the four sides of the box, as
# (x, y, w, h). A side runs from the mouth (u = 0) to the hub (u = 1) and from its top (v = 0) down; the top and
# the bottom run across the width (u) and from the mouth to the hub (v). They must match the generator's layout
# in tools/generate_portal_base_texture.py.
HANGAR_ATLAS = (2048, 1024)
LEFT_SIDE = (0, 0, 880, 200)
RIGHT_SIDE = (0, 208, 880, 200)
TOP = (896, 0, 240, 880)
BOTTOM = (1152, 0, 240, 880)
CHAMFER = (1408, 0, 32, 880)  # a cut corner: across it runs from the side face to the top or bottom one

Vector = tuple[float, float, float]


@dataclass(frozen=True)
class Mesh:
    """Triangles: a position, a texture coordinate and a baked colour for each vertex."""
    positions: np.ndarray  # (n, 3) float32
    uvs: np.ndarray  # (n, 2) float32
    colours: np.ndarray  # (n, 3) uint8


EMPTY_MESH = Mesh(np.zeros((0, 3), np.float32), np.zeros((0, 2), np.float32), np.zeros((0, 3), np.uint8))


@dataclass(frozen=True)
class RingSpec:
    """The dimensions of a middle or a large ring, in metres: the large one is the middle one three times over (its
    lifts, twice as thick as the middle ones, and their number apart)."""
    radius: float
    thickness: float
    width: float
    hub_radius: float
    hub_length: float
    lifts: int
    lift_size: float
    scale: float  # of the details that have a human size: how many times the middle ring's


MIDDLE = RingSpec(MEDIUM_RING_RADIUS, MEDIUM_RING_THICKNESS, MEDIUM_RING_WIDTH, MEDIUM_HUB_RADIUS, MEDIUM_HUB_LENGTH,
                  MEDIUM_SPOKES, MEDIUM_SPOKE_SIZE, 1.0)
LARGE = RingSpec(LARGE_RING_RADIUS, LARGE_RING_THICKNESS, LARGE_RING_WIDTH, LARGE_HUB_RADIUS, LARGE_HUB_LENGTH,
                 LARGE_SPOKES, LARGE_SPOKE_SIZE, 3.0)


@dataclass(frozen=True)
class BaseModel:
    """A portal base ready to draw. `spinning` and `fixed` are what the ring carries and what the hangar is; the
    `medium_` meshes are what the middle rings carry (empty when the base has none; they turn together). `radius` is
    that of the largest ring."""
    radius: float
    scale: float
    medium: bool
    plume_scale: float  # the size of a thruster in the units of the reference small ring's
    back_z: float  # m, the farthest point of the base behind the small ring's centre, away from the star
    spinning_hull: Mesh
    walls: Mesh  # the floor and the ceiling of the small ring
    medium_walls: Mesh  # the floor of the medium ring
    medium_panes: Mesh  # the transparent sections of its ceiling, one between each lift and the next number
    side_plating: Mesh  # the plain parts of the small ring's sides: by the ceiling and the floor, and round engines
    medium_side_plating: Mesh
    spokes: Mesh
    medium_hull: Mesh
    medium_spokes: Mesh
    medium_sides: Mesh
    sides: Mesh  # the two side walls of the ring, with the windows where people stand
    fixed_hull: Mesh  # the frame of the mouth
    hangar: Mesh  # the outer sides of the hangar, with its own atlas
    interior: Mesh
    doors: Mesh  # the ramp and the doors of the docking place: darker, with the interior texture
    spinning_marks: Mesh
    medium_marks: Mesh  # the sector numbers of the middle rings, on their ceilings
    fixed_marks: Mesh
    nozzles: list[Vector]  # where the plume of each thruster begins, in the frame of the ring that carries them
    bounding_radius: float  # m, of a sphere round the origin that holds the base, without the plumes
    plume_start_z: float  # m, the z of the thrusters' exits
    # The fourth size: the large ring turns on its own, and the doors on the docking shaft are pressure doors.
    large_hull: Mesh = EMPTY_MESH
    large_walls: Mesh = EMPTY_MESH
    large_spokes: Mesh = EMPTY_MESH
    large_sides: Mesh = EMPTY_MESH
    large_side_plating: Mesh = EMPTY_MESH
    large_panes: Mesh = EMPTY_MESH
    large_marks: Mesh = EMPTY_MESH
    pressure_doors: Mesh = EMPTY_MESH
    pylon: Mesh = EMPTY_MESH  # the pylon of the docking shaft, with a texture of its own
    plain_plating: Mesh = EMPTY_MESH  # the docking shaft round its openings, plain: the hull's marks stay away
    pylon_ends: Mesh = EMPTY_MESH  # the two ends of the pylon: the flag, big
    hub: Mesh = EMPTY_MESH  # the ends of the hubs (the cylinders that the lifts meet at): a texture of their own
    medium_hub: Mesh = EMPTY_MESH
    large_hub: Mesh = EMPTY_MESH
    bridges: Mesh = EMPTY_MESH  # the fifth size's, between its two large rings, which they turn with
    plumes_on: str = 'small'  # the ring that carries the thrusters: 'small', 'medium' or 'large'

    def reach(self, plume_length: float) -> float:
        """m from the origin to the farthest point of the base with its plumes (a sphere that holds it all)."""
        return math.hypot(self.radius, max(abs(self.plume_start_z) + plume_length, self.back_z))


class Builder:
    """Collects the triangles of one group."""

    def __init__(self, sun_colour: tuple[int, int, int], ambient: float = AMBIENT) -> None:
        self._ambient: float = ambient
        self._positions: list[Vector] = []
        self._uvs: list[tuple[float, float]] = []
        self._colours: list[tuple[int, int, int]] = []
        self._sun = np.array(sun_colour, dtype=np.float32) / 255.0

    def shade(self, normal: Vector) -> tuple[int, int, int]:
        """The baked colour of a face with this outward normal: the star's light where it looks at the star (-z)."""
        lit = max(0.0, -normal[2])
        ambient = self._ambient - (self._ambient - AMBIENT_REAR) * max(0.0, normal[2])
        value = ambient + (1.0 - ambient) * lit * self._sun
        return tuple(int(255 * min(1.0, channel)) for channel in value)

    def quad(self, points: list[Vector], uvs: list[tuple[float, float]], normal: Vector) -> None:
        """A quad (corners in order) as two triangles."""
        colour = self.shade(normal)
        for index in (0, 1, 2, 0, 2, 3):
            self._positions.append(points[index])
            self._uvs.append(uvs[index])
            self._colours.append(colour)

    def polygon(self, points: list[Vector], uvs: list[tuple[float, float]], normal: Vector) -> None:
        """A convex polygon (corners in order) as a fan of triangles."""
        colour = self.shade(normal)
        for index in range(1, len(points) - 1):
            for corner in (0, index, index + 1):
                self._positions.append(points[corner])
                self._uvs.append(uvs[corner])
                self._colours.append(colour)

    def build(self) -> Mesh:
        if not self._positions:
            return Mesh(np.zeros((0, 3), np.float32), np.zeros((0, 2), np.float32), np.zeros((0, 3), np.uint8))
        return Mesh(np.array(self._positions, np.float32), np.array(self._uvs, np.float32),
                    np.array(self._colours, np.uint8))


def _add(*terms: tuple[float, Vector]) -> Vector:
    return tuple(sum(factor * vector[axis] for factor, vector in terms) for axis in range(3))


def oriented_box(builder: Builder, axes: tuple[Vector, Vector, Vector], ranges: tuple[tuple[float, float], ...],
                 tile: float, skip: tuple[int, ...] = (), uv_of: Callable | None = None) -> None:
    """A box with a texture of `tile` metres: its sides are the ranges along each of three perpendicular axes. `skip`
    lists the faces not made, as 0 and 1 for the low and high end of the first axis, 2 and 3 of the second, 4 and 5
    of the third. The texture runs along the other two axes of the face, in metres, unless `uv_of(axis, high, a, b)`
    gives the texture coordinates of a corner, where a and b are its coordinates along those two axes."""
    for axis in range(3):
        other_a, other_b = [index for index in range(3) if index != axis]
        for high in (0, 1):
            if 2 * axis + high in skip:
                continue
            fixed = ranges[axis][high]
            (a0, a1), (b0, b1) = ranges[other_a], ranges[other_b]
            corners = [(a0, b0), (a1, b0), (a1, b1), (a0, b1)]
            points = [_add((fixed, axes[axis]), (a, axes[other_a]), (b, axes[other_b])) for a, b in corners]
            sign = 1.0 if high else -1.0
            normal = tuple(sign * component for component in axes[axis])
            if uv_of is None:
                uvs = [(a / tile, b / tile) for a, b in corners]
            else:
                uvs = [uv_of(axis, high, a, b) for a, b in corners]
            builder.quad(points, uvs, normal)


def wall(builder: Builder, radius: float, z0: float, z1: float, outward: bool, tile: float) -> None:
    """The wall of a cylinder round the z axis, with a whole number of tiles round it."""
    tiles = max(1, round(math.tau * radius / tile))
    segments = SEGMENTS_PER_TILE * tiles
    sign = 1.0 if outward else -1.0
    for index in range(segments):
        angles = [math.tau * index / segments, math.tau * (index + 1) / segments]
        us = [tiles * index / segments, tiles * (index + 1) / segments]
        points, uvs = [], []
        for angle, u in zip(angles, us):
            for z in (z0, z1):
                points.append((radius * math.cos(angle), radius * math.sin(angle), z))
                uvs.append((u, (z - z0) / tile))
        middle = 0.5 * (angles[0] + angles[1])
        builder.quad([points[0], points[2], points[3], points[1]], [uvs[0], uvs[2], uvs[3], uvs[1]],
                     (sign * math.cos(middle), sign * math.sin(middle), 0.0))


def annulus(builder: Builder, z: float, inner: float, outer: float, normal_z: float, tile: float,
            v_start: float = 0.0, v_end: float | None = None, keep: Callable[[float], bool] | None = None,
            segments: int | None = None, shuffle: random.Random | None = None) -> None:
    """A flat ring round the z axis: its texture runs along the angle, and across it from the inner edge, from
    `v_start` to `v_end` (by default as many tiles as it is wide). `keep` tells, for the angle of the middle of a
    segment, whether it is made; `segments` is how many it has (to fit another ring's partition). With `shuffle`
    each tile of the texture round the ring is shifted by whole `LEVEL_STEPS`ths and mirrored or not, drawn from it,
    so that the same pattern does not come round and round."""
    if v_end is None:
        v_end = v_start + (outer - inner) / tile
    tiles = max(1, round(math.tau * outer / tile))
    segments = segments or SEGMENTS_PER_TILE * tiles
    per_tile = segments / tiles
    variants: dict[int, tuple[float, bool]] = {}
    for index in range(segments):
        angles = [math.tau * index / segments, math.tau * (index + 1) / segments]
        if keep is not None and not keep(0.5 * (angles[0] + angles[1])):
            continue
        us = [tiles * index / segments, tiles * (index + 1) / segments]
        if normal_z < 0.0:  # seen from the star's side, the angle runs the other way: the text must not be mirrored
            us = [tiles - u for u in us]
        if shuffle is not None:
            tile_number = min(tiles - 1, int(index / per_tile))
            if tile_number not in variants:
                variants[tile_number] = (shuffle.randrange(LEVEL_STEPS) / LEVEL_STEPS, shuffle.random() < 0.5)
            shift, mirrored = variants[tile_number]
            first = math.floor(min(us) + 1e-6)
            us = [(1.0 - (u - first) if mirrored else u - first) + shift for u in us]
        points = [(inner * math.cos(angles[0]), inner * math.sin(angles[0]), z),
                  (outer * math.cos(angles[0]), outer * math.sin(angles[0]), z),
                  (outer * math.cos(angles[1]), outer * math.sin(angles[1]), z),
                  (inner * math.cos(angles[1]), inner * math.sin(angles[1]), z)]
        uvs = [(us[0], v_start), (us[0], v_end), (us[1], v_end), (us[1], v_start)]
        builder.quad(points, uvs, (0.0, 0.0, normal_z))


def disc(builder: Builder, z: float, radius: float, normal_z: float, tile: float, segments: int = 32) -> None:
    for index in range(segments):
        a0, a1 = math.tau * index / segments, math.tau * (index + 1) / segments
        points = [(0.0, 0.0, z), (radius * math.cos(a0), radius * math.sin(a0), z),
                  (radius * math.cos(a1), radius * math.sin(a1), z), (0.0, 0.0, z)]
        uvs = [(0.0, 0.0), (radius * math.cos(a0) / tile, radius * math.sin(a0) / tile),
               (radius * math.cos(a1) / tile, radius * math.sin(a1) / tile), (0.0, 0.0)]
        builder.quad(points, uvs, (0.0, 0.0, normal_z))


def thruster(builder: Builder, centre: tuple[float, float], z0: float, z1: float, radius: float,
             flare: float) -> None:
    """A thruster: a round housing from the face of the ring (z0) to its exit (z1, farther from the star), widening
    over the last `flare` metres."""
    segments = 20
    flare_start = z1 + flare
    for index in range(segments):
        angles = [math.tau * index / segments, math.tau * (index + 1) / segments]
        middle = 0.5 * (angles[0] + angles[1])
        for z_a, z_b, r_a, r_b in ((z0, flare_start, radius, radius), (flare_start, z1, radius, radius * 1.25)):
            points = [(centre[0] + r * math.cos(angle), centre[1] + r * math.sin(angle), z)
                      for angle in angles for r, z in ((r_a, z_a), (r_b, z_b))]
            uvs = [(radius * angle / HULL_TILE, (z - z0) / HULL_TILE) for angle in angles for z in (z_a, z_b)]
            builder.quad([points[0], points[2], points[3], points[1]], [uvs[0], uvs[2], uvs[3], uvs[1]],
                         (math.cos(middle), math.sin(middle), 0.0))
        rim = [(centre[0] + radius * 1.25 * math.cos(angle), centre[1] + radius * 1.25 * math.sin(angle), z1)
               for angle in angles]
        inner = [(centre[0] + radius * 0.9 * math.cos(angle), centre[1] + radius * 0.9 * math.sin(angle), z1)
                 for angle in angles]
        builder.quad([inner[0], rim[0], rim[1], inner[1]], [(0.0, 0.0)] * 4, (0.0, 0.0, -1.0))


def _atlas_uv(region: tuple[int, int, int, int], u: float, v: float) -> tuple[float, float]:
    """The texture coordinates of the point (u, v) of a region of the hangar atlas, with v = 0 at its top."""
    x, y, w, h = region
    return (x + u * w) / HANGAR_ATLAS[0], (y + v * h) / HANGAR_ATLAS[1]


def marks_rect(region: tuple[int, int, int, int]) -> tuple[float, float, float, float]:
    """(u0, v0, u1, v1) of a rectangle of the marks sheet."""
    x, y, w, h = region
    return x / MARKS_SIZE[0], y / MARKS_SIZE[1], (x + w) / MARKS_SIZE[0], (y + h) / MARKS_SIZE[1]


def _level_sides(windows: Builder, plating: Builder, z_low: float, z_high: float, inner: float, outer: float,
                 engines: list[tuple[float, float]], shuffle: random.Random) -> None:
    """The two sides of a ring, with the levels of its buildings. From the ceiling to the floor there is a margin of
    plain plating (`SIDE_MARGIN`), an even number of rows of windows (about `LEVEL_PITCH` high) and another margin; the
    shielding is beyond the floor. The texture has twelve rows, so a ring with more (a large one) gets them in chunks.
    The tiles of the pattern are shifted at random (`shuffle`). `engines` are the (angle, radius of the housing) of the
    engines, on the low side (the one that looks at the star): round each of them the plain plating goes all the way."""
    floor = FLOOR_RADIUS_FRACTION * outer
    margin = max(SIDE_MARGIN, SIDE_MARGIN_FRACTION * (outer - inner))
    top, bottom = inner + margin, floor - margin
    levels = 2 * max(1, round((bottom - top) / (2.0 * LEVEL_PITCH)))  # in pairs: the big windows are two rows tall
    segments = SIDE_SEGMENTS * max(1, round(math.tau * bottom / LEVELS_TILE)) if engines else None  # only for gaps
    gaps = [(angle, ENGINE_CLEARANCE * housing / (0.5 * (inner + outer))) for angle, housing in engines]

    def in_gap(angle: float) -> bool:
        return any(abs((angle - centre + math.pi) % math.tau - math.pi) < half for centre, half in gaps)

    for z, normal in ((z_low, -1.0), (z_high, 1.0)):
        annulus(plating, z, inner, top, normal, SIDE_TILE)
        annulus(plating, z, bottom, floor, normal, SIDE_TILE)
        for first in range(0, levels, LEVEL_ROWS):
            rows = min(LEVEL_ROWS, levels - first)
            annulus(windows, z, top + (bottom - top) * first / levels, top + (bottom - top) * (first + rows) / levels,
                    normal, LEVELS_TILE, 0.0, rows * LEVEL_TEXELS / SIDE_TILE,
                    keep=(lambda angle: not in_gap(angle)) if normal < 0.0 else None, segments=segments,
                    shuffle=shuffle)
        if normal < 0.0 and gaps:
            annulus(plating, z, top, bottom, normal, SIDE_TILE, keep=in_gap, segments=segments)
        annulus(windows, z, floor, outer, normal, LEVELS_TILE, SHIELD_V,
                min(1.0, SHIELD_V + (outer - floor) / SIDE_TILE))  # a thick shielding is stretched, never wrapped


def _ceiling_panes(builder: Builder, inner: float, z: float, spec: RingSpec) -> None:
    """The transparent sections of a middle or large ring's ceiling (its inner wall, of radius `inner`, centred at
    `z`): in each of the spaces between a lift and a number, one, of a whole number of cells of `CEILING_CELL` m (times
    the ring's scale), as long as the space allows with `CEILING_PAD` m of plating to the lift and to the number,
    centred in it, and `CEILING_CELLS_ACROSS` cells wide."""
    cell, pad = CEILING_CELL * spec.scale, CEILING_PAD * spec.scale
    plate_half = spec.width * 0.4  # the half size of a number (see `_ring`)
    start = (spec.lift_size / 2.0 + pad) / inner  # angle from the lift's axis to the pane
    end = (plate_half + pad) / inner  # and from the number's axis
    gap = math.tau / spec.lifts / 2.0  # angle from a lift to the number after it
    cells = max(1, int((gap - start - end) * inner / cell))
    half_angle = cells * cell / inner / 2.0
    half_width = CEILING_CELLS_ACROSS * cell / 2.0
    middle = (start + gap - end) / 2.0  # from the lift, for the pane on this side of the number
    for step in range(spec.lifts):
        lift = step * math.tau / spec.lifts
        for centre in (lift + middle, lift + 2.0 * gap - middle):
            parts = cells * 2
            for part in range(parts):
                angles = [centre - half_angle + 2.0 * half_angle * (part + extra) / parts for extra in (0, 1)]
                us = [cells * (part + extra) / parts for extra in (0, 1)]
                points = [(inner * math.cos(angle), inner * math.sin(angle), z + side * half_width)
                          for angle, side in ((angles[0], -1), (angles[0], 1), (angles[1], 1), (angles[1], -1))]
                v = CEILING_CELLS_ACROSS
                builder.quad(points, [(us[0], 0.0), (us[0], v), (us[1], v), (us[1], 0.0)],
                             (-math.cos(0.5 * sum(angles)), -math.sin(0.5 * sum(angles)), 0.0))


def _ceiling_plate(builder: Builder, region: tuple[int, int, int, int], inner: float, z: float, size: float,
                   angle: float, offset: float) -> None:
    """A sector number on the ceiling of a ring (its inner wall, which faces the axis), `offset` m off it, at this angle
    and z: a square of `size` m, its text reading along the angle with its top away from the star."""
    radius = inner - offset
    centre = (radius * math.cos(angle), radius * math.sin(angle))
    around = (-math.sin(angle), math.cos(angle))
    u0, v0, u1, v1 = marks_rect(region)
    corners = [(-size, -size), (size, -size), (size, size), (-size, size)]  # (around, z)
    points = [(centre[0] + p * around[0], centre[1] + p * around[1], z + q) for p, q in corners]
    builder.quad(points, [(u0, v1), (u1, v1), (u1, v0), (u0, v0)], (-math.cos(angle), -math.sin(angle), 0.0))


def build_chamber(builder: Builder, start: float, tile: float, width: float = CHAMBER_WIDTH,
                  height: float = CHAMBER_HEIGHT, depth: float = CHAMBER_DEPTH, cut: float = CHAMBER_CHAMFER,
                  skip_sides: bool = False, cap: bool = True, flats: Builder | None = None) -> None:
    """The octagonal chamber that does not spin, from z = `start` for `depth`: the four long sides (the two at the
    sides of the x axis are left out with `skip_sides`), the four cut corners and, with `cap`, the front end, plated
    like the hull (the two flat sides at the y axis go to `flats` if it is given). Its rear end is hidden by the hub
    behind it."""
    end = start + depth
    half_w, half_h = width / 2.0, height / 2.0
    axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    oriented_box(builder, axes, ((-half_w, half_w), (-(half_h - cut), half_h - cut), (start, end)), tile,
                 skip=(0, 1, 2, 3, 4, 5) if skip_sides else (2, 3, 4, 5))
    oriented_box(flats or builder, axes, ((-(half_w - cut), half_w - cut), (-half_h, half_h), (start, end)), tile,
                 skip=(0, 1, 4, 5))
    for sx, sy in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)):
        corners = [(sx * half_w, sy * (half_h - cut), start), (sx * (half_w - cut), sy * half_h, start),
                   (sx * (half_w - cut), sy * half_h, end), (sx * half_w, sy * (half_h - cut), end)]
        builder.quad(corners, [(x / tile, z / tile) for x, _, z in corners],
                     (sx * math.sqrt(0.5), sy * math.sqrt(0.5), 0.0))
    outline = [(half_w, half_h - cut), (half_w - cut, half_h), (-half_w + cut, half_h), (-half_w, half_h - cut),
               (-half_w, -half_h + cut), (-half_w + cut, -half_h), (half_w - cut, -half_h), (half_w, -half_h + cut)]
    if cap:
        builder.polygon([(x, y, start) for x, y in outline], [(x / tile, y / tile) for x, y in outline],
                        (0.0, 0.0, -1.0))


@dataclass
class RingMeshes:
    """What the middle rings are built of, as the groups of `BaseModel`."""
    hull: Builder
    walls: Builder
    spokes: Builder
    sides: Builder
    side_plating: Builder
    panes: Builder
    marks: Builder
    hub: Builder


def _hub_panels(builder: Builder, radius: float, z: float, normal_z: float,
                attached: tuple[float, float] | None, shuffle: random.Random) -> None:
    """Grey panels (the hatch and the vent of the marks sheet) laid on the end of a hub of this radius, at `z`, facing
    `normal_z`: few (one for each `PANEL_AREA` m2 that is free), each only where it fits whole, inside the end, away
    from what is attached to the end (an octagon of these half sizes round the axis) and from the other panels."""
    free = math.pi * radius ** 2 - (3.6 * attached[0] * attached[1] if attached else 0.0)
    wanted = round(free / PANEL_AREA)
    placed: list[tuple[float, float, float, float]] = []
    for _ in range(120):
        if len(placed) >= wanted:
            break
        width, height = PANEL_SIZE if shuffle.random() < 0.5 else PANEL_SIZE[::-1]
        x, y = shuffle.uniform(-radius, radius), shuffle.uniform(-radius, radius)
        if math.hypot(abs(x) + width / 2.0, abs(y) + height / 2.0) > radius - PANEL_MARGIN:
            continue
        if attached and (abs(x) < attached[0] + PANEL_MARGIN + width / 2.0
                         and abs(y) < attached[1] + PANEL_MARGIN + height / 2.0):
            continue
        if any(abs(x - other_x) < (width + other_w) / 2.0 + PANEL_MARGIN
               and abs(y - other_y) < (height + other_h) / 2.0 + PANEL_MARGIN for other_x, other_y, other_w, other_h
               in placed):
            continue
        placed.append((x, y, width, height))
        u0, v0, u1, v1 = marks_rect(HUB_PANELS['hatch' if shuffle.random() < 0.5 else 'vent'])
        uvs = [(u0, v1), (u1, v1), (u1, v0), (u0, v0)] if width > height else [(u1, v1), (u1, v0), (u0, v0), (u0, v1)]
        builder.quad([(x + dx * width / 2.0, y + dy * height / 2.0, z)
                      for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))], uvs, (0.0, 0.0, normal_z))


def build_hub(into: RingMeshes, radius: float, start: float, end: float, shuffle: random.Random,
              attached: tuple[tuple[float, float] | None, tuple[float, float] | None] = (None, None)) -> None:
    """A hub from z = `start` to `end`: the cylinder that the lifts meet at, with grey panels on its two ends."""
    wall(into.hull, radius, start, end, True, HULL_TILE)
    disc(into.hub, start, radius, -1.0, HUB_TILE)
    disc(into.hub, end, radius, 1.0, HUB_TILE)
    _hub_panels(into.marks, radius, start - 0.2, -1.0, attached[0], shuffle)
    _hub_panels(into.marks, radius, end + 0.2, 1.0, attached[1], shuffle)


def build_ring(into: RingMeshes, spec: RingSpec, centre_z: float, letter: str, shuffle: random.Random,
               engines: list[tuple[float, float]],
               attached: tuple[tuple[float, float] | None, tuple[float, float] | None] = (None, None),
               with_hub: bool = True) -> None:
    """A middle or large ring (its hub, its lifts, its numbers: the sector plates of this letter), centred at
    z = `centre_z`. `engines` are the (angle, housing radius) of the engines on its front side, which the windows
    leave room for; the engines themselves are not here. `attached` are the half sizes of what is attached to the
    front and to the back end of the hub (a chamber or a shaft), which the grey panels there keep away from. Without
    its hub, the lifts meet one that the caller builds (the fifth size's, which two rings share)."""
    half_width = spec.width / 2.0
    inner = spec.radius - spec.thickness
    front, back = centre_z - half_width, centre_z + half_width
    wall(into.walls, spec.radius, front, back, True, HULL_TILE)
    wall(into.walls, inner, front, back, False, HULL_TILE)
    _ceiling_panes(into.panes, inner, centre_z, spec)
    if with_hub:
        build_hub(into, spec.hub_radius, centre_z - spec.hub_length / 2.0, centre_z + spec.hub_length / 2.0,
                  shuffle, attached)
    _level_sides(into.sides, into.side_plating, front, back, inner, spec.radius, engines, shuffle)
    lift_half = spec.lift_size / 2.0
    for step in range(spec.lifts):
        angle = step * math.tau / spec.lifts
        along = (math.cos(angle), math.sin(angle), 0.0)
        across = (-math.sin(angle), math.cos(angle), 0.0)
        oriented_box(into.spokes, (along, across, (0.0, 0.0, 1.0)),
                     ((spec.hub_radius - 1.5 * spec.scale, inner + 1.5 * spec.scale), (-lift_half, lift_half),
                      (centre_z - lift_half, centre_z + lift_half)), SPOKE_TILE, skip=(0, 1))
    for step, region in enumerate(PLATES[letter][:spec.lifts]):  # on the ceiling, between the lifts
        _ceiling_plate(into.marks, region, inner, centre_z, spec.width * 0.4, (step + 0.5) * math.tau / spec.lifts,
                       4.5 * spec.scale)


def _middle_ring(into: RingMeshes, centre_z: float, letter: str, nozzles: list[Vector] | None,
                 shuffle: random.Random, attached: tuple[tuple[float, float] | None,
                                                         tuple[float, float] | None] = (None, None)) -> None:
    """A middle ring (see `_ring`). With `nozzles` it has the thrusters, whose plumes' starts it adds to the list."""
    engines = [] if nozzles is None else [((step + 0.5) * math.tau / MEDIUM_SPOKES, MEDIUM_THRUSTER_RADIUS * 1.25)
                                          for step in range(MEDIUM_SPOKES)]
    build_ring(into, MIDDLE, centre_z, letter, shuffle, engines, attached)
    if nozzles is not None:
        exit_z = centre_z - MEDIUM_RING_WIDTH / 2.0 - MEDIUM_THRUSTER_LENGTH
        thruster_ring = MEDIUM_RING_RADIUS - MEDIUM_RING_THICKNESS / 2.0
        for step in range(MEDIUM_SPOKES):  # between the lifts
            angle = (step + 0.5) * math.tau / MEDIUM_SPOKES
            centre = (thruster_ring * math.cos(angle), thruster_ring * math.sin(angle))
            thruster(into.hull, centre, centre_z - MEDIUM_RING_WIDTH / 2.0, exit_z, MEDIUM_THRUSTER_RADIUS,
                     2.0 * MEDIUM_THRUSTER_RADIUS / THRUSTER_RADIUS)
            nozzles.append((centre[0], centre[1], exit_z))


def make_model(radius: float, sun_colour: tuple[int, int, int] = (255, 255, 255), rings: int = 1,
               seed: int = 0) -> BaseModel:
    """The model of a base of this small ring's outer radius (m), lit by a star of this colour, with `rings` rings (the
    small one, then the middle ones). The `seed` of the base draws how the patterns of its windows are shuffled."""
    medium = rings > 1
    a = radius / REFERENCE_RADIUS
    half_width = RING_WIDTH * a / 2.0
    inner_radius = radius - RING_THICKNESS * a
    hub_front = -HUB_LENGTH * a / 2.0
    mouth_z = hub_front - HANGAR_DEPTH * a
    x_axis, y_axis, z_axis = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    hull_tile, inner_tile = HULL_TILE, INTERIOR_TILE

    spinning = Builder(sun_colour)
    walls = Builder(sun_colour)
    wall(walls, radius, -half_width, half_width, True, hull_tile)
    wall(walls, inner_radius, -half_width, half_width, False, hull_tile)
    sides, side_plating = Builder(sun_colour), Builder(sun_colour)
    small_engines = [] if medium else [(math.pi / 4.0 + step * math.pi / 2.0, THRUSTER_RADIUS * a)
                                       for step in range(4)]
    _level_sides(sides, side_plating, -half_width, half_width, inner_radius, radius, small_engines,
                 random.Random(f'{seed}:small'))
    small_hub = Builder(sun_colour)
    wall(spinning, HUB_RADIUS * a, hub_front, -hub_front, True, hull_tile)
    disc(small_hub, hub_front, HUB_RADIUS * a, -1.0, HUB_TILE)
    disc(small_hub, -hub_front, HUB_RADIUS * a, 1.0, HUB_TILE)
    spokes = Builder(sun_colour)
    for step in range(4):
        angle = step * math.pi / 2.0
        along = (math.cos(angle), math.sin(angle), 0.0)
        across = (-math.sin(angle), math.cos(angle), 0.0)
        half = SPOKE_SIZE * a / 2.0
        oriented_box(spokes, (along, across, z_axis),
                     ((HUB_RADIUS * a - 0.5, inner_radius + 0.5), (-half, half), (-half, half)), SPOKE_TILE,
                     skip=(0, 1))
    nozzles: list[Vector] = []
    thruster_z = -half_width - THRUSTER_LENGTH * a
    plume_scale = a
    if not medium:  # the medium ring has the engines, instead
        for step in range(4):
            angle = math.pi / 4.0 + step * math.pi / 2.0
            centre = ((radius - RING_THICKNESS * a / 2.0) * math.cos(angle),
                      (radius - RING_THICKNESS * a / 2.0) * math.sin(angle))
            thruster(spinning, centre, -half_width, thruster_z, THRUSTER_RADIUS * a, 2.0 * a)
            nozzles.append((centre[0], centre[1], thruster_z))

    fixed = Builder(sun_colour)
    middle = RingMeshes(*(Builder(sun_colour) for _ in range(8)))
    rear_z = half_width
    largest_radius = radius
    if rings > 1:
        build_chamber(fixed, chamber_start(radius), hull_tile)
        chamber = (CHAMBER_WIDTH / 2.0, CHAMBER_HEIGHT / 2.0)
        _middle_ring(middle, medium_centre_z(radius), 'B', nozzles, random.Random(f'{seed}:medium'),
                     (chamber, chamber if rings > 2 else None))
        thruster_z = medium_centre_z(radius) - MEDIUM_RING_WIDTH / 2.0 - MEDIUM_THRUSTER_LENGTH
        plume_scale = MEDIUM_THRUSTER_RADIUS / THRUSTER_RADIUS
        rear_z = medium_centre_z(radius) + MEDIUM_RING_WIDTH / 2.0
        largest_radius = MEDIUM_RING_RADIUS
    if rings > 2:  # the third ring, equal to the second, with no thrusters: its exhaust would hit the second
        build_chamber(fixed, chamber_start(radius, 1), hull_tile)
        _middle_ring(middle, medium_centre_z(radius, 1), 'C', None, random.Random(f'{seed}:third'),
                     (chamber, None))
        rear_z = medium_centre_z(radius, 1) + MEDIUM_RING_WIDTH / 2.0
    half_w, half_h = HANGAR_WIDTH * a / 2.0, HANGAR_HEIGHT * a / 2.0
    hangar = Builder(sun_colour)
    length = hub_front - mouth_z

    def hangar_uv(axis: int, high: bool, a_coord: float, b_coord: float) -> tuple[float, float]:
        if axis == 0:  # a side: a is the height, b the depth
            return _atlas_uv(RIGHT_SIDE if high else LEFT_SIDE, (b_coord - mouth_z) / length,
                             (half_h - a_coord) / (2.0 * half_h))
        return _atlas_uv(TOP if high else BOTTOM, (a_coord + half_w) / (2.0 * half_w), (b_coord - mouth_z) / length)

    cut = HANGAR_CHAMFER * a
    oriented_box(hangar, (x_axis, y_axis, z_axis), ((-half_w, half_w), (-(half_h - cut), half_h - cut),
                                                    (mouth_z, hub_front)), hull_tile, skip=(2, 3, 4, 5), uv_of=hangar_uv)
    oriented_box(hangar, (x_axis, y_axis, z_axis), ((-(half_w - cut), half_w - cut), (-half_h, half_h),
                                                    (mouth_z, hub_front)), hull_tile, skip=(0, 1, 4, 5), uv_of=hangar_uv)
    for sx, sy in ((-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)):  # the cut corners, with their lights
        ends = [(sx * half_w, sy * (half_h - cut), mouth_z), (sx * (half_w - cut), sy * half_h, mouth_z),
                (sx * (half_w - cut), sy * half_h, hub_front), (sx * half_w, sy * (half_h - cut), hub_front)]
        hangar.quad(ends, [_atlas_uv(CHAMFER, across, (z - mouth_z) / length)
                           for across, z in ((0.0, mouth_z), (1.0, mouth_z), (1.0, hub_front), (0.0, hub_front))],
                    (sx * math.sqrt(0.5), sy * math.sqrt(0.5), 0.0))
    mouth_w, mouth_h = MOUTH_WIDTH * a / 2.0, MOUTH_HEIGHT * a / 2.0
    for outline, y0, y1 in (
            ([(-half_w, mouth_h), (half_w, mouth_h), (half_w, half_h - cut), (half_w - cut, half_h),
              (-half_w + cut, half_h), (-half_w, half_h - cut)], mouth_h, half_h),
            ([(-half_w, -mouth_h), (-half_w, -half_h + cut), (-half_w + cut, -half_h), (half_w - cut, -half_h),
              (half_w, -half_h + cut), (half_w, -mouth_h)], -half_h, -mouth_h),
            ([(-half_w, -mouth_h), (-mouth_w, -mouth_h), (-mouth_w, mouth_h), (-half_w, mouth_h)], -mouth_h, mouth_h),
            ([(mouth_w, -mouth_h), (half_w, -mouth_h), (half_w, mouth_h), (mouth_w, mouth_h)], -mouth_h, mouth_h)):
        fixed.polygon([(x, y, mouth_z) for x, y in outline],
                      [(x / hull_tile, PLAIN_PLATING + (1.0 - PLAIN_PLATING) * (y - y0) / (y1 - y0))
                       for x, y in outline], (0.0, 0.0, -1.0))

    # The docking place seen from the mouth: a box whose faces look inward, with the light of the lamps baked in.
    interior = Builder(sun_colour, AMBIENT_INTERIOR)
    doors = Builder(sun_colour, AMBIENT_DOOR)
    back_z = mouth_z + DOCKING_DEPTH * a
    oriented_box(interior, (x_axis, y_axis, z_axis), ((-mouth_w, mouth_w), (-mouth_h, mouth_h), (mouth_z, back_z)),
                 inner_tile, skip=(4, 5))
    interior.quad([(-mouth_w, -mouth_h, back_z), (mouth_w, -mouth_h, back_z), (mouth_w, mouth_h, back_z),
                   (-mouth_w, mouth_h, back_z)],
                  [(-mouth_w / inner_tile, -mouth_h / inner_tile), (mouth_w / inner_tile, -mouth_h / inner_tile),
                   (mouth_w / inner_tile, mouth_h / inner_tile), (-mouth_w / inner_tile, mouth_h / inner_tile)],
                  (0.0, 0.0, -1.0))
    # The rails of the arms along the ceiling, one each side of the docking place.
    rail = RAIL_SIZE * a
    for side in (-1.0, 1.0):
        centre = side * mouth_w * 0.5
        oriented_box(interior, (x_axis, y_axis, z_axis),
                     ((centre - rail / 2, centre + rail / 2), (mouth_h - 2 * rail, mouth_h - rail),
                      (mouth_z, back_z)), inner_tile)
    # The sliding door at the back of the docking place, in two leaves with a seam between them.
    door_z = back_z - 0.2 * a
    seam = DOOR_SEAM * a
    for x0, x1 in ((-mouth_w, -seam), (seam, mouth_w)):
        leaf = [(x0, -mouth_h, door_z), (x1, -mouth_h, door_z), (x1, mouth_h, door_z), (x0, mouth_h, door_z)]
        doors.quad(leaf, [(x / inner_tile, y / inner_tile) for x, y, _ in leaf], (0.0, 0.0, -1.0))
    # The frame round the door: four bars along the inner edges of the back wall, standing out toward the mouth.
    frame = DOOR_FRAME * a
    depth_range = (door_z - DOOR_FRAME_DEPTH * a, door_z)
    for ranges in (
            ((-mouth_w, mouth_w), (mouth_h - frame, mouth_h), depth_range),
            ((-mouth_w, mouth_w), (-mouth_h, -mouth_h + frame), depth_range),
            ((-mouth_w, -mouth_w + frame), (-mouth_h, mouth_h), depth_range),
            ((mouth_w - frame, mouth_w), (-mouth_h, mouth_h), depth_range)):
        oriented_box(doors, (x_axis, y_axis, z_axis), ranges, inner_tile)

    spinning_marks = Builder(sun_colour)
    offset = 1.5  # m, the marks stand off the walls: nearer, they flicker (depth fighting) as the ring turns
    for step, region in enumerate(PLATES['A'][:4]):  # on the ceiling, between the spokes
        _ceiling_plate(spinning_marks, region, inner_radius, 0.0, RING_WIDTH * a * 0.4, (step + 0.5) * math.pi / 2.0,
                       offset)

    fixed_marks = Builder(sun_colour)
    stripe_u0, stripe_v0, stripe_u1, stripe_v1 = marks_rect(STRIPES)
    for x0, x1, y0, y1, length in ((cut - half_w, half_w - cut, mouth_h, half_h, HANGAR_WIDTH * a),
                                   (cut - half_w, half_w - cut, -half_h, -mouth_h, HANGAR_WIDTH * a),
                                   (-half_w, -mouth_w, -mouth_h, mouth_h, MOUTH_HEIGHT * a),
                                   (mouth_w, half_w, -mouth_h, mouth_h, MOUTH_HEIGHT * a)):
        long_side_is_x = (x1 - x0) > (y1 - y0)
        end_u = stripe_u0 + (stripe_u1 - stripe_u0) * min(1.0, length / (HANGAR_WIDTH * a))
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        uvs = ([(stripe_u0, stripe_v0), (end_u, stripe_v0), (end_u, stripe_v1), (stripe_u0, stripe_v1)]
               if long_side_is_x else
               [(stripe_u0, stripe_v0), (stripe_u0, stripe_v1), (end_u, stripe_v1), (end_u, stripe_v0)])
        fixed_marks.quad([(x, y, mouth_z - offset) for x, y in corners], uvs, (0.0, 0.0, -1.0))
    chevron_u0, chevron_v0, chevron_u1, chevron_v1 = marks_rect(CHEVRON)
    chevron_half = mouth_w * 0.35
    for z in (mouth_z + 6.0 * a, mouth_z + 11.0 * a, mouth_z + 16.0 * a):
        points = [(-chevron_half, -mouth_h + offset, z - chevron_half), (chevron_half, -mouth_h + offset,
                                                                       z - chevron_half),
                  (chevron_half, -mouth_h + offset, z + chevron_half), (-chevron_half, -mouth_h + offset,
                                                                      z + chevron_half)]
        fixed_marks.quad(points, [(chevron_u0, chevron_v1), (chevron_u1, chevron_v1), (chevron_u1, chevron_v0),
                                  (chevron_u0, chevron_v0)], (0.0, 1.0, 0.0))

    far_corner = math.hypot(math.hypot(half_w, half_h), mouth_z)
    return BaseModel(
        radius=largest_radius, scale=a, medium=medium, plume_scale=plume_scale, back_z=rear_z,
        spinning_hull=spinning.build(), walls=walls.build(), medium_walls=middle.walls.build(),
        medium_panes=middle.panes.build(), sides=sides.build(),
        side_plating=side_plating.build(), medium_side_plating=middle.side_plating.build(), spokes=spokes.build(),
        plumes_on='medium' if medium else 'small', hub=small_hub.build(), medium_hub=middle.hub.build(),
        medium_hull=middle.hull.build(), medium_spokes=middle.spokes.build(), medium_sides=middle.sides.build(),
        fixed_hull=fixed.build(),
        hangar=hangar.build(), interior=interior.build(), doors=doors.build(),
        spinning_marks=spinning_marks.build(), medium_marks=middle.marks.build(), fixed_marks=fixed_marks.build(),
        nozzles=nozzles,
        bounding_radius=max(math.hypot(largest_radius, rear_z), far_corner),
        plume_start_z=thruster_z)
