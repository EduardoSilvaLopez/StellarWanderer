"""Textured OpenGL outpost buildings: flat boxes with a door on one long wall (common/resources/textures/outpost.png).

The atlas layout is described in tools/generate_outpost_texture.py. The door faces the outpost's
orientation (degrees clockwise from north, as for rocks and mines), so local +z is the door wall.

The building is 24 m x 12 m x 6 m (Outpost.WIDTH/DEPTH/HEIGHT), two levels of 3 m with the ledge at 3 m. The texture
is for a world without air or water: lightly weathered composite cladding (dust and micrometeorite pits, no rain or
rust), a red band at the ledge, lit and dark windows, round portholes, a sealed airlock in the middle of the door
wall, docking collars, thermal radiator panels, gold insulation foil, thruster clusters, EVA handrails, a sensor dome,
and solar panels and a dish on the roof. Do not add vents, fans or drain pipes.

A real 3D flagpole stands on the front left corner of the roof and rises POLE_RISE (5 m) above it, past HEIGHT, with
a rigid flag (a flag cannot wave in vacuum) held out by a rod, drawn on both faces from the FLAG region. The pole is
only drawn: the scanner's box, HEIGHT and CLEARED_RADIUS do not include it.

Windows, lamps and indicator lights are painted after the weathering, so they stay bright; at night they dim with the
rest, as the lighting is applied by vertex colour. To regenerate the texture: python tools/generate_outpost_texture.py
(numpy + pygame, seeded, so the result is repeatable; the previous texture is kept as outpost.Backup.png).

From Outpost.PAD_FROM_SIZE the ground under the building is a flat concrete square, with the building in one corner, and
a dark ring painted on it, the landing pad. The concrete is a public domain photo
(common/resources/textures/concrete.png), mirrored over the square, two metres to a tile. The pad is drawn first, on
the ground in the outpost's frame, before the buildings.

From Outpost.ANNEX_FROM_SIZE the ring becomes a lift platform (landing_pad.png: a disc that suggests it can sink with
the ship into installations under the ground; it only suggests it), and the annex, a newer and cleaner block, stands
behind the building (outpost_annex.png, laid out as in tools/generate_annex_texture.py; the pad's texture is made by
tools/generate_landing_pad_texture.py). Its front wall is inside the building, so the part of it below the building's
roof is never seen. A 3D antenna dish stands in the middle of its roof (annex_dish.py), on a round deck painted in the
roof texture.

From Outpost.SECOND_PAD_FROM_SIZE there are two pads side by side on a longer concrete rectangle, and, drawn with the
annex (outpost_yard.py): two groups of small metal crates and cages on the concrete's edges, antenna masts on the old
roof, and a billboard standing at the back of the concrete, behind the pads and facing them: 8 m high, 2 m over the
ground, with a poster of the entity (outpost_poster.py, a texture of its own) or a plain grey board.
From Outpost.REAR_PADS_FROM_SIZE (the haven of size 8) the pads are eight, four behind the building, and the concrete
lies under all of them and the annex; the crates are two groups in the open concrete (haven_yard_faces), and there are
two billboards: the one behind the rear pads, and one standing on its edge beside the annex (_billboards).

From Outpost.NEW_DOCKS_FROM_SIZE the buildings are the ones of Outpost.blocks, a little redder (REDDER): two blocks of
the annex's look, each turned to its own pad row with a door in that wall, the central one with the dish and the other
with the flag, and a link of the old building's look with the masts. The boxes are five sets of their own shapes and
colours (outpost_yard.docks_box_sets), and the big pad (two from size 10, one below the other) is painted on the
concrete, with an iris hatch of metal leaves in its middle (the doors) and a low block at each corner. From
Outpost.LONG_DOCKS_FROM_SIZE the row has a second link and a third big block, and the billboard and the containers move.

Each outpost is built once into GPU buffers (static_mesh.py), in its own frame, and a frame only places and draws
it; the same buffers are drawn into the shadow cascades. Drawing it vertex by vertex every frame, and again for each
cascade, cost about 10 ms of Python a frame from size 4 on.
"""

from __future__ import annotations
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple
import math
import logging
import os

import numpy as np
import pygame
from OpenGL import GL
from common.frame_watch import frame_watch
from common.paths import resource_path
from .static_mesh import Mesh, Quads
from .annex_dish import dish_faces
from .outpost_poster import board_width
from .outpost_yard import (billboard_faces, box_faces, docks_box_sets, haven_yard_faces, mast_faces, poster_quad,
                           yard_faces)

if TYPE_CHECKING:
    from universe.artifacts.settlements.outpost import Outpost
    from presentation.scene.surface_light import SurfaceLight

logger = logging.getLogger(__name__)

ATLAS_WIDTH = 2048
ATLAS_HEIGHT = 1024
TEXTURE_PATH = resource_path('textures', 'outpost.png')
ANNEX_ATLAS = (2048, 2048)
ANNEX_TEXTURE_PATH = resource_path('textures', 'outpost_annex.png')
LIFT_TEXTURE_PATH = resource_path('textures', 'landing_pad.png')

# Atlas regions (x, y, w, h) in pixels; must match tools/generate_outpost_texture.py.
FRONT = (0, 0, 960, 240)
BACK = (0, 248, 960, 240)
LEFT = (976, 0, 480, 240)
RIGHT = (976, 248, 480, 240)
ROOF = (0, 496, 960, 480)
FLAG = (1472, 0, 384, 256)  # the flag, 3:2
METAL = (1472, 264, 32, 32)  # plain steel, for the flagpole and its fittings

# The annex's atlas regions; must match tools/generate_annex_texture.py.
ANNEX_FRONT = (0, 0, 960, 480)
ANNEX_BACK = (976, 0, 960, 480)
ANNEX_LEFT = (0, 496, 960, 480)
ANNEX_RIGHT = (976, 496, 960, 480)
ANNEX_ROOF = (0, 992, 960, 960)
ANNEX_DISH = (976, 992, 256, 256)  # the dish in plan
ANNEX_STEEL = (1240, 992, 32, 32)  # plain steel, for the dish's mast, struts and feed
ANNEX_CRATE = (1280, 992, 128, 128)  # a metal crate's side
ANNEX_CAGE = (1416, 992, 128, 128)  # a cage's side
YARD_REGIONS = {'dish': ANNEX_DISH, 'steel': ANNEX_STEEL, 'crate': ANNEX_CRATE, 'cage': ANNEX_CAGE}
BILLBOARD_FROM_BACK = 3.0  # m, from the back edge of the concrete to the billboard

REDDER = 8  # added to the red of the walls and roofs of the new Docks' buildings
DOOR = (423, 128, 114, 112)  # the airlock of the old building's door wall, in its atlas
DOOR_WIDTH = 4.0  # m, on a big block's wall
DOOR_HEIGHT = 3.9
NEW_DOCKS_FLAG = (64.0, -3.0)  # m, (x, z) of the flagpole on the second block's roof
NEW_DOCKS_BILLBOARD = (74.0, -14.0, 90.0)  # between the second block and the containers, facing away from it
LONG_DOCKS_BILLBOARD = (126.0, -14.0, 90.0)  # past the third block
# The big pad's paint, multiplied into the concrete's texture
APRON_TINT = (170, 170, 180)
BORDER_TINT = (255, 200, 50)
IRIS_TINTS = ((118, 120, 126), (100, 102, 110))  # the metal leaves of the iris hatch, alternate
HUB_TINT = (62, 64, 70)
IRIS_BLADES = 8
IRIS_TWIST = 0.35  # the leaves turn a little, as an iris does: the share of each leaf's sector
PAD_LINE_TINT = (45, 45, 48)


def _tile_uv(outpost: Outpost, lx: float, lz: float) -> Tuple[float, float]:
    """The texture coordinates of a point of the concrete: its metres from the square's corner, over the tile."""
    x0, _, z0, _ = outpost.concrete_box()
    return (lx - x0) / CONCRETE_TILE_METRES, (lz - z0) / CONCRETE_TILE_METRES


def _billboards(outpost: Outpost) -> List[Tuple[float, float, float]]:
    """Where the billboards of an outpost with a second pad stand, as (x, z, yaw). Below the haven size, one behind the
    far pad; a haven of size 8 and up has two: one behind the rear pads, and one standing on its edge beside the annex,
    its face (yaw 90) turned away from the building. The new Docks have the second one past their second block."""
    _, _, back, _ = outpost.concrete_box()
    if outpost.size < outpost.REAR_PADS_FROM_SIZE:
        return [(outpost.pad_centres()[-1][0], back + BILLBOARD_FROM_BACK, 0.0)]
    behind = (-56.0, back + BILLBOARD_FROM_BACK, 0.0)
    if outpost.has_long_docks:
        return [behind, LONG_DOCKS_BILLBOARD]
    return [behind, NEW_DOCKS_BILLBOARD if outpost.has_new_docks else (19.0, -22.25, 90.0)]


# The flagpole stands on the front left corner of the roof and rises above it. It is only drawn: the
# outpost's HEIGHT, its box for the scanner and the cleared ground do not include it.
POLE_RISE = 5.0  # metres above the roof
POLE_HALF_WIDTH = 0.07  # the pole is a square 0.14 m across
POLE_INSET = 0.8  # from the corner of the roof
FLAG_WIDTH = 3.0  # a rigid flag, held out by a rod (a flag cannot wave without air)
FLAG_HEIGHT = 2.0

# The ground of the pad, lifted a little so it does not fight the terrain nor the ring.
SQUARE_LIFT = 0.02  # metres
RING_LIFT = 0.04
CONCRETE_PATH = resource_path('textures', 'concrete.png')  # a public domain photo of concrete
CONCRETE_TILE_METRES = 2.0  # the photo's width on the ground, repeated over the square
RING_COLOUR = (38, 38, 40)  # very dark grey, painted on the concrete
RING_SEGMENTS = 96
LIFT_LIFT = 0.04  # metres, the lift platform over the square, as the ring
# The flat paint lies a few centimetres over the concrete. At 2 km the depth buffer cannot tell such gaps apart, so each
# layer of paint is drawn with a polygon offset of its own level (the higher, the nearer the camera), as the portal
# base's decals are. The level is the kind's key in DECAL_LEVELS.
DECAL_LEVELS = {'concrete': 1, 'ring': 2, 'lift': 2, 'paint border': 2, 'paint apron': 3, 'paint disc': 4,
                'paint lines': 5, 'poster': 3}
DECAL_OFFSET_UNITS = -8.0


WHITE = np.array([255.0, 255.0, 255.0])


class Outposts:
    """Draws the outposts. Each is built once, in its own frame, into GPU buffers by texture (`_parts_of`), and a frame
    only places it (a matrix: its place and orientation, the camera subtracted in double precision) and draws them: its
    colours are lit by the sun from each face's normal (see SurfaceLight), as before, but on the CPU only when the sun
    moves in its frame. The same buffers are drawn into the shadow cascades (`cast`)."""

    _texture_id: Optional[int] = None
    _concrete_texture_id: Optional[int] = None
    _annex_texture_id: Optional[int] = None
    _lift_texture_id: Optional[int] = None
    _red_texture_id: Optional[int] = None
    _red_annex_texture_id: Optional[int] = None
    _poster_texture_ids: Dict[str, int] = {}
    _parts: Dict[tuple, List[Tuple[Mesh, str, Optional[str]]]] = {}

    @staticmethod
    def draw(outposts: List[Outpost], player_x: float, player_z: float, light: SurfaceLight) -> None:
        sun = np.array([light.sun.x, light.sun.y, light.sun.z])
        for outpost in outposts:
            matrix, local_sun = Outposts._frame(outpost, player_x, player_z, sun)
            GL.glPushMatrix()
            GL.glMultMatrixd(matrix)
            for mesh, kind, path in Outposts._parts_of(outpost):
                mesh.light(local_sun, WHITE)
                level = DECAL_LEVELS.get(kind, 0)
                if level:
                    GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                    GL.glPolygonOffset(-2.0, DECAL_OFFSET_UNITS * level)
                mesh.draw(Outposts._texture_for(kind, path))
                if level:
                    GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPopMatrix()

    @staticmethod
    def cast(outposts: List[Outpost], player_x: float, player_z: float) -> None:
        """Into a shadow cascade (its matrices set by the caller): the outposts' shapes, in depth only."""
        sun = np.zeros(3)
        for outpost in outposts:
            matrix, _ = Outposts._frame(outpost, player_x, player_z, sun)
            GL.glPushMatrix()
            GL.glMultMatrixd(matrix)
            for mesh, _kind, _path in Outposts._parts_of(outpost):
                mesh.draw_depth()
            GL.glPopMatrix()

    @staticmethod
    def _frame(outpost: Outpost, player_x: float, player_z: float,
               sun: np.ndarray) -> Tuple[List[float], np.ndarray]:
        """The outpost's frame in the view's (x along the width, z on the door axis, y up from its ground), and the
        sun's direction in it. The camera is subtracted here, in double precision (see Rocks.draw)."""
        angle = math.radians(outpost.orientation)
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        matrix = [cos_a, 0.0, -sin_a, 0.0, 0.0, 1.0, 0.0, 0.0, sin_a, 0.0, cos_a, 0.0,
                  outpost.longitude - player_x, outpost.ground_height, outpost.latitude - player_z, 1.0]
        return matrix, np.array([sun[0] * cos_a - sun[2] * sin_a, sun[1], sun[0] * sin_a + sun[2] * cos_a])

    @staticmethod
    def _texture_for(kind: str, path: Optional[str]) -> int:
        if kind == 'concrete' or kind == 'ring' or kind.startswith('paint'):
            return Outposts._get_concrete_texture()
        if kind == 'lift':
            return Outposts._get_lift_texture()
        if kind == 'annex':
            return Outposts._get_annex_texture()
        if kind == 'building red':
            return Outposts._get_red_texture()
        if kind == 'annex red':
            return Outposts._get_red_annex_texture()
        if kind == 'poster' and path is not None:
            return Outposts.poster_texture(path)
        return Outposts._get_texture()

    @staticmethod
    def _parts_of(outpost: Outpost) -> List[Tuple[Mesh, str, Optional[str]]]:
        """The meshes of an outpost with the kind of texture each takes, made once for its seed, size and poster (the
        orientation is the matrix's)."""
        key = (outpost.seed, outpost.size, outpost.poster)
        if key not in Outposts._parts:
            with frame_watch.timed('outpost meshes'):
                parts: List[Tuple[Mesh, str, Optional[str]]] = []
                if outpost.has_pad:
                    parts.append((Outposts._pad_mesh(outpost), 'concrete', None))
                    if outpost.has_annex:
                        parts.append((Outposts._lift_mesh(outpost), 'lift', None))
                    else:
                        parts.append((Outposts._ring_mesh(outpost), 'ring', None))
                    if outpost.has_new_docks:
                        parts += [(mesh, kind, None) for mesh, kind in Outposts._big_pad_meshes(outpost)]
                red = ' red' if outpost.has_new_docks else ''
                parts.append((Outposts._building_mesh(outpost), 'building' + red, None))
                if outpost.has_annex:
                    parts.append((Outposts._annex_mesh(outpost), 'annex' + red, None))
                    if outpost.has_second_pad and outpost.poster is not None:
                        parts.append((Outposts._poster_mesh(outpost), 'poster', outpost.poster))
                Outposts._parts[key] = parts
        return Outposts._parts[key]

    @staticmethod
    def _atlas_quad(quads: Quads, region: Tuple[int, int, int, int], atlas: Tuple[int, int],
                    normal: Tuple[float, float, float], points: List[Tuple[float, float, float]],
                    uvs: List[Tuple[float, float]], colour: Tuple[int, int, int] = (255, 255, 255)) -> None:
        """One textured face: `uvs` run over the region of the atlas."""
        u0, v0, u1, v1 = Outposts._uv_rect(region, atlas)
        quads.add(points, normal=normal, colour=colour, uvs=[(u0 + (u1 - u0) * u, v0 + (v1 - v0) * v) for u, v in uvs])

    @staticmethod
    def _pad_mesh(outpost: Outpost) -> Mesh:
        """The concrete square, with the outpost in its corner. The texture coordinates are the metres from the square's
        corner, over the tile."""
        quads = Quads()
        x0, x1, z0, z1 = outpost.concrete_box()
        corners = ((x0, z0), (x1, z0), (x1, z1), (x0, z1))
        quads.add([(lx, SQUARE_LIFT, lz) for lx, lz in corners], normal=(0.0, 1.0, 0.0), colour=(255, 255, 255),
                  uvs=[_tile_uv(outpost, lx, lz) for lx, lz in corners])
        return quads.mesh(lit=True)

    @staticmethod
    def _ring_mesh(outpost: Outpost) -> Mesh:
        """The landing pads' rings, where there are no lift platforms (see _lift_mesh)."""
        quads = Quads()
        inner = outpost.PAD_RADIUS - outpost.PAD_LINE / 2.0
        outer = outpost.PAD_RADIUS + outpost.PAD_LINE / 2.0
        for centre_x, centre_z in outpost.pad_centres():
            for step in range(RING_SEGMENTS):
                ring = []
                for k, radius in ((step, inner), (step, outer), (step + 1, outer), (step + 1, inner)):
                    angle = 2.0 * math.pi * k / RING_SEGMENTS
                    ring.append((centre_x + radius * math.cos(angle), RING_LIFT, centre_z + radius * math.sin(angle)))
                quads.add(ring, normal=(0.0, 1.0, 0.0), colour=RING_COLOUR,
                          uvs=[_tile_uv(outpost, x, z) for x, _, z in ring])
        return quads.mesh(lit=True)

    @staticmethod
    def _big_pad_meshes(outpost: Outpost) -> List[Tuple[Mesh, str]]:
        """The big pads' paint, one mesh a layer (see DECAL_LEVELS): the borders, the aprons, the iris hatches of metal
        leaves that the pads' doors are, and their rims."""
        half, radius = outpost.BIG_PAD_SIDE / 2.0, outpost.BIG_PAD_RADIUS

        def bar(x0: float, x1: float, z0: float, z1: float) -> List[Tuple[float, float]]:
            return [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]

        def circle(cx: float, cz: float, inner: float, outer: float) -> List[List[Tuple[float, float]]]:
            def point(k: int, r: float) -> Tuple[float, float]:
                angle = 2.0 * math.pi * k / RING_SEGMENTS
                return cx + r * math.cos(angle), cz + r * math.sin(angle)

            return [[point(k, r) for k, r in ((step, inner), (step, outer), (step + 1, outer), (step + 1, inner))]
                    for step in range(RING_SEGMENTS)]

        def blade(cx: float, cz: float, k: int) -> List[Tuple[float, float]]:
            """One leaf of the iris: from the hub out to the rim, turned a little."""
            step = 2.0 * math.pi / IRIS_BLADES
            first, second = k * step, (k + 1) * step
            twist = IRIS_TWIST * step
            hub = radius * 0.12

            def at(angle: float, r: float) -> Tuple[float, float]:
                return cx + r * math.cos(angle), cz + r * math.sin(angle)

            return [at(first, hub), at(first + twist, radius), at(second + twist, radius), at(second, hub)]

        def layer(kind: str, lift: float, polygons: List[Tuple[List[Tuple[float, float]], Tuple[int, int, int]]]
                  ) -> Tuple[Mesh, str]:
            quads = Quads()
            for corners, tint in polygons:
                quads.add([(x, lift, z) for x, z in corners], normal=(0.0, 1.0, 0.0), colour=tint,
                          uvs=[_tile_uv(outpost, x, z) for x, z in corners])
            return quads.mesh(lit=True), kind

        borders, aprons, leaves, rims = [], [], [], []
        for cx, cz in outpost.big_pad_centres():
            borders.append((bar(cx - half, cx + half, cz - half, cz + half), BORDER_TINT))
            aprons.append((bar(cx - half + 0.8, cx + half - 0.8, cz - half + 0.8, cz + half - 0.8), APRON_TINT))
            # the metal hatch: alternate leaves in two greys, so that the seams between them show
            leaves += [(blade(cx, cz, k), IRIS_TINTS[k % 2]) for k in range(IRIS_BLADES)]
            rims += [(corners, PAD_LINE_TINT) for corners in circle(cx, cz, radius - 0.5, radius + 0.5)]
            rims += [(corners, HUB_TINT) for corners in circle(cx, cz, 0.0, radius * 0.12)]
        return [
            layer('paint border', 0.05, borders),
            layer('paint apron', 0.07, aprons),
            layer('paint disc', 0.09, leaves),
            layer('paint lines', 0.11, rims),
        ]

    @staticmethod
    def _lift_mesh(outpost: Outpost) -> Mesh:
        """The lift platforms: a disc for each pad, with the image's top towards the building's back."""
        quads = Quads()
        radius = outpost.PAD_RADIUS
        for centre_x, centre_z in outpost.pad_centres():
            def vertex(lx: float, lz: float) -> Tuple[Tuple[float, float, float], Tuple[float, float]]:
                return ((lx, LIFT_LIFT, lz),
                        ((lx - centre_x) / (2.0 * radius) + 0.5, (lz - centre_z) / (2.0 * radius) + 0.5))

            for step in range(RING_SEGMENTS):
                rim = [vertex(centre_x + radius * math.cos(2.0 * math.pi * k / RING_SEGMENTS),
                              centre_z + radius * math.sin(2.0 * math.pi * k / RING_SEGMENTS))
                       for k in (step, step + 1)]
                centre = vertex(centre_x, centre_z)
                points = [centre[0], rim[0][0], rim[1][0], rim[1][0]]  # a triangle: the last two points are one
                quads.add(points, normal=(0.0, 1.0, 0.0), colour=(255, 255, 255),
                          uvs=[centre[1], rim[0][1], rim[1][1], rim[1][1]])
        return quads.mesh(lit=True)

    @staticmethod
    def _building_mesh(outpost: Outpost) -> Mesh:
        """What takes the old building's texture: the building (the link of the new Docks), the flagpole with its flag,
        on the building's front left corner or on the second block of the new Docks, and the doors of the blocks."""
        quads = Quads()
        atlas = (ATLAS_WIDTH, ATLAS_HEIGHT)
        # Outward normals, in the outpost's frame: the door faces +z, the right wall +x.
        door_normal, back_normal = (0.0, 0.0, 1.0), (0.0, 0.0, -1.0)
        right_normal, left_normal = (1.0, 0.0, 0.0), (-1.0, 0.0, 0.0)

        def quad(region: Tuple[int, int, int, int], normal: Tuple[float, float, float],
                 points: List[Tuple[float, float, float]], uvs: List[Tuple[float, float]]) -> None:
            Outposts._atlas_quad(quads, region, atlas, normal, points, uvs)

        wall = [(0, 1), (1, 1), (1, 0), (0, 0)]
        for x0, x1, z0, z1, height in (block for block in outpost.blocks() if block[4] == outpost.HEIGHT):
            # Door wall: long side on local +z (the door faces `orientation`).
            quad(FRONT, door_normal, [(x0, 0, z1), (x1, 0, z1), (x1, height, z1), (x0, height, z1)], wall)
            # Back wall: long side on local -z, seen from outside, so mirrored in u.
            quad(BACK, back_normal, [(x1, 0, z0), (x0, 0, z0), (x0, height, z0), (x1, height, z0)], wall)
            # Short walls.
            quad(LEFT, left_normal, [(x0, 0, z1), (x0, 0, z0), (x0, height, z0), (x0, height, z1)], wall)
            quad(RIGHT, right_normal, [(x1, 0, z0), (x1, 0, z1), (x1, height, z1), (x1, height, z0)], wall)
            # Flat roof.
            quad(ROOF, (0.0, 1.0, 0.0), [(x0, height, z1), (x1, height, z1), (x1, height, z0), (x0, height, z0)],
                 [(0, 0), (1, 0), (1, 1), (0, 1)])

        def box(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> None:
            """A steel box in the outpost's frame: four sides and the top."""
            uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
            quad(METAL, door_normal, [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], uvs)
            quad(METAL, back_normal, [(x1, y0, z0), (x0, y0, z0), (x0, y1, z0), (x1, y1, z0)], uvs)
            quad(METAL, left_normal, [(x0, y0, z0), (x0, y0, z1), (x0, y1, z1), (x0, y1, z0)], uvs)
            quad(METAL, right_normal, [(x1, y0, z1), (x1, y0, z0), (x1, y1, z0), (x1, y1, z1)], uvs)
            quad(METAL, (0.0, 1.0, 0.0), [(x0, y1, z1), (x1, y1, z1), (x1, y1, z0), (x0, y1, z0)], uvs)

        if outpost.has_new_docks:
            height = outpost.ANNEX_HEIGHT
            pole_x, pole_z = NEW_DOCKS_FLAG
            # A door in the wall each big block turns to its pads: the central one's to the rear, the other's to the
            # front. The world is left-handed: u is flipped.
            doors = [(outpost.NEW_DOCKS_CENTRAL_X, -1.0), (outpost.NEW_DOCKS_SECOND_X, 1.0)]
            if outpost.has_long_docks:
                doors.append((outpost.NEW_DOCKS_THIRD_X, -1.0))
            for centre_x, side in doors:
                z = outpost.NEW_DOCKS_Z + side * (outpost.ANNEX_DEPTH / 2.0 + 0.05)
                left, right = centre_x - side * DOOR_WIDTH / 2.0, centre_x + side * DOOR_WIDTH / 2.0
                quad(DOOR, (0.0, 0.0, side), [(left, 0, z), (right, 0, z), (right, DOOR_HEIGHT, z),
                                              (left, DOOR_HEIGHT, z)], [(1, 1), (0, 1), (0, 0), (1, 0)])
        else:
            height = outpost.HEIGHT
            pole_x, pole_z = -outpost.WIDTH / 2.0 + POLE_INSET, outpost.DEPTH / 2.0 - POLE_INSET
        pole_top = height + POLE_RISE
        half = POLE_HALF_WIDTH
        box(pole_x - 0.3, pole_x + 0.3, height, height + 0.12, pole_z - 0.3, pole_z + 0.3)  # base plate
        box(pole_x - half, pole_x + half, height, pole_top, pole_z - half, pole_z + half)  # pole
        box(pole_x - 0.1, pole_x + 0.1, pole_top, pole_top + 0.2, pole_z - 0.1, pole_z + 0.1)  # finial
        flag_top = pole_top - 0.25
        flag_x0, flag_x1 = pole_x + half, pole_x + half + FLAG_WIDTH
        box(flag_x0, flag_x1, flag_top, flag_top + 0.06, pole_z - 0.03, pole_z + 0.03)  # rod
        flag_bottom = flag_top - FLAG_HEIGHT
        # Both faces of the cloth, a hair apart so they do not fight; the back is seen mirrored, as on a real flag.
        for offset, normal, uvs in (
                (0.015, door_normal, [(1, 1), (0, 1), (0, 0), (1, 0)]),
                (-0.015, back_normal, [(0, 1), (1, 1), (1, 0), (0, 0)])):
            quad(FLAG, normal, [(flag_x0, flag_bottom, pole_z + offset), (flag_x1, flag_bottom, pole_z + offset),
                                (flag_x1, flag_top, pole_z + offset), (flag_x0, flag_top, pole_z + offset)], uvs)
        return quads.mesh(lit=True)

    @staticmethod
    def _annex_mesh(outpost: Outpost) -> Mesh:
        """What takes the annex's texture: the annex (the two big blocks of the new Docks), the dish on the first one's
        roof and, from the second pad on, the boxes, masts, billboards' stands and the big pad's corner blocks."""
        quads = Quads()
        # The world is left-handed (x east, z north), so seen from outside the images run the other way than in a
        # right-handed one: u is flipped here, and in outpost_yard.poster_quad.
        uvs = [(1, 1), (0, 1), (0, 0), (1, 0)]
        white = (255, 255, 255)

        def quad(region: Tuple[int, int, int, int], normal: Tuple[float, float, float],
                 points: List[Tuple[float, float, float]], face_uvs: List[Tuple[float, float]],
                 tint: Tuple[int, int, int] = white) -> None:
            Outposts._atlas_quad(quads, region, ANNEX_ATLAS, normal, points, face_uvs, tint)

        def block(x0: float, x1: float, z0: float, z1: float, height: float, turn: float) -> None:
            """One of the annex's blocks; a `turn` of -1 turns it half round."""
            centre_x, centre_z = (x0 + x1) / 2.0, (z0 + z1) / 2.0
            width, depth = (x1 - x0) / 2.0, (z1 - z0) / 2.0

            def face(region: Tuple[int, int, int, int], normal: Tuple[float, float, float],
                     points: List[Tuple[float, float, float]], face_uvs: List[Tuple[float, float]]) -> None:
                quad(region, (turn * normal[0], normal[1], turn * normal[2]),
                     [(centre_x + turn * x, y, centre_z + turn * z) for x, y, z in points], face_uvs)

            face(ANNEX_FRONT, (0.0, 0.0, 1.0), [(-width, 0, depth), (width, 0, depth), (width, height, depth),
                                                (-width, height, depth)], uvs)
            face(ANNEX_BACK, (0.0, 0.0, -1.0), [(width, 0, -depth), (-width, 0, -depth), (-width, height, -depth),
                                                (width, height, -depth)], uvs)
            face(ANNEX_LEFT, (-1.0, 0.0, 0.0), [(-width, 0, -depth), (-width, 0, depth), (-width, height, depth),
                                                (-width, height, -depth)], uvs)
            face(ANNEX_RIGHT, (1.0, 0.0, 0.0), [(width, 0, depth), (width, 0, -depth), (width, height, -depth),
                                                (width, height, depth)], uvs)
            face(ANNEX_ROOF, (0.0, 1.0, 0.0), [(-width, height, depth), (width, height, depth),
                                               (width, height, -depth), (-width, height, -depth)],
                 [(1, 0), (0, 0), (0, 1), (1, 1)])

        big = [each for each in outpost.blocks() if each[4] == outpost.ANNEX_HEIGHT]
        for index, each in enumerate(big):
            # the second of the new Docks is turned, so that its back wall, the one with the emblem, faces the front
            # pads as the first one's faces the rear ones
            block(*each, turn=-1.0 if index == 1 else 1.0)

        def faces(listed: Tuple, lift: float = 0.0, shift_z: float = 0.0, shift_x: float = 0.0,
                  tint: Tuple[int, int, int] = white) -> None:
            """Faces from the geometry modules, in the outpost's frame."""
            for kind, points, face_uvs, normal in listed:
                quad(YARD_REGIONS[kind], normal, [(shift_x + x, lift + y, shift_z + z) for x, y, z in points],
                     face_uvs, tint)

        x0, x1, z0, z1, height = big[0]
        faces(dish_faces(), height, (z0 + z1) / 2.0, (x0 + x1) / 2.0)  # in the middle of the roof (annex_dish.py)
        if outpost.has_second_pad:  # boxes, masts and the billboards' stands (outpost_yard.py)
            if outpost.has_new_docks:
                for tint, listed in docks_box_sets(outpost.seed, outpost.has_long_docks):
                    faces(listed, tint=tint)
                faces(mast_faces(outpost.HEIGHT), shift_z=outpost.NEW_DOCKS_Z, shift_x=outpost.NEW_DOCKS_LINK_X)
                corner = outpost.BIG_PAD_SIDE / 2.0 - 2.0
                for big_x, big_z in outpost.big_pad_centres():
                    for side_x in (-1.0, 1.0):
                        for side_z in (-1.0, 1.0):
                            faces(tuple(box_faces('steel', big_x + side_x * corner, big_z + side_z * corner,
                                                  (3.0, 0.8, 3.0))))
            else:
                if outpost.size >= outpost.REAR_PADS_FROM_SIZE:
                    faces(haven_yard_faces(outpost.seed))
                else:
                    faces(yard_faces(outpost.seed, *outpost.concrete_box()))
                faces(mast_faces(outpost.HEIGHT))
            board = board_width(outpost.poster)
            for board_x, board_z, yaw in _billboards(outpost):
                faces(billboard_faces(board_x, board_z, board, yaw))
                if outpost.poster is None:  # an entity without a poster: a plain grey board
                    points, face_uvs, normal = poster_quad(board_x, board_z, board, yaw)
                    quad(ANNEX_STEEL, normal, list(points), face_uvs)
        return quads.mesh(lit=True)

    @staticmethod
    def _poster_mesh(outpost: Outpost) -> Mesh:
        """The billboards' posters, each with the whole of the texture."""
        quads = Quads()
        for board_x, board_z, yaw in _billboards(outpost):
            points, face_uvs, normal = poster_quad(board_x, board_z, board_width(outpost.poster), yaw)
            Outposts._atlas_quad(quads, (0, 0, 1, 1), (1, 1), normal, list(points), face_uvs)
        return quads.mesh(lit=True)

    @staticmethod
    def _uv_rect(region: Tuple[int, int, int, int],
                 atlas: Tuple[int, int] = (ATLAS_WIDTH, ATLAS_HEIGHT)) -> Tuple[float, float, float, float]:
        """Texture coordinates of an atlas region: (u0, v0, u1, v1), with v = 0 at the first image row."""
        x, y, w, h = region
        return x / atlas[0], y / atlas[1], (x + w) / atlas[0], (y + h) / atlas[1]

    @staticmethod
    def _get_concrete_texture() -> int:
        if Outposts._concrete_texture_id is None:
            with frame_watch.timed('concrete texture'):
                if os.path.exists(CONCRETE_PATH):
                    surface = pygame.image.load(CONCRETE_PATH).convert()
                else:
                    logger.error(f"Concrete texture missing: {CONCRETE_PATH}. Using a plain grey texture.")
                    surface = pygame.Surface((64, 64)).convert()
                    surface.fill((140, 140, 136))
                pixels = pygame.image.tostring(surface, 'RGBA', False)
                width, height = surface.get_size()

                texture = GL.glGenTextures(1)
                GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                # Mirrored, so the photo joins with itself at every edge without being edited.
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_MIRRORED_REPEAT)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_MIRRORED_REPEAT)
                # The mipmaps on the card: GLU makes them on the CPU, and slowly for a size that is no power of two.
                GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, width, height, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                                pixels)
                GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
                Outposts._concrete_texture_id = texture
        return Outposts._concrete_texture_id

    @staticmethod
    def _get_texture() -> int:
        if Outposts._texture_id is None:
            with frame_watch.timed('outpost texture'):
                if os.path.exists(TEXTURE_PATH):
                    surface = pygame.image.load(TEXTURE_PATH).convert_alpha()
                else:
                    logger.error(f"Outpost texture missing: {TEXTURE_PATH}. Using a plain grey texture.")
                    surface = pygame.Surface((ATLAS_WIDTH, ATLAS_HEIGHT)).convert()
                    surface.fill((90, 94, 102))
                width, height = surface.get_size()
                pixels = pygame.image.tostring(surface, 'RGBA', False)

                texture = GL.glGenTextures(1)
                GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
                GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
                # The mipmaps on the card: GLU makes them on the CPU, and slowly for a size that is no power of two.
                GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, width, height, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                                pixels)
                GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
                Outposts._texture_id = texture
        return Outposts._texture_id

    @staticmethod
    def _get_annex_texture() -> int:
        if Outposts._annex_texture_id is None:
            with frame_watch.timed('annex texture'):
                Outposts._annex_texture_id = Outposts._upload(ANNEX_TEXTURE_PATH, 'Annex', ANNEX_ATLAS,
                                                              (200, 204, 208))
        return Outposts._annex_texture_id

    @staticmethod
    def _get_red_texture() -> int:
        if Outposts._red_texture_id is None:
            with frame_watch.timed('red outpost texture'):
                Outposts._red_texture_id = Outposts._upload(TEXTURE_PATH, 'Outpost', (ATLAS_WIDTH, ATLAS_HEIGHT),
                                                            (90, 94, 102), (FRONT, BACK, LEFT, RIGHT, ROOF))
        return Outposts._red_texture_id

    @staticmethod
    def _get_red_annex_texture() -> int:
        if Outposts._red_annex_texture_id is None:
            with frame_watch.timed('red annex texture'):
                Outposts._red_annex_texture_id = Outposts._upload(
                    ANNEX_TEXTURE_PATH, 'Annex', ANNEX_ATLAS, (200, 204, 208),
                    (ANNEX_FRONT, ANNEX_BACK, ANNEX_LEFT, ANNEX_RIGHT, ANNEX_ROOF))
        return Outposts._red_annex_texture_id

    @staticmethod
    def poster_texture(path: str) -> int:
        if path not in Outposts._poster_texture_ids:
            with frame_watch.timed('poster texture'):
                Outposts._poster_texture_ids[path] = Outposts._upload(path, 'Poster', (64, 64), (120, 120, 120))
        return Outposts._poster_texture_ids[path]

    @staticmethod
    def _get_lift_texture() -> int:
        if Outposts._lift_texture_id is None:
            with frame_watch.timed('lift texture'):
                Outposts._lift_texture_id = Outposts._upload(LIFT_TEXTURE_PATH, 'Lift platform', (64, 64),
                                                             (70, 76, 88))
        return Outposts._lift_texture_id

    @staticmethod
    def _upload(path: str, label: str, fallback_size: Tuple[int, int], fallback_colour: Tuple[int, int, int],
                reddened: Tuple[Tuple[int, int, int, int], ...] = ()) -> int:
        """An image as a clamped, mipmapped texture, or a plain colour if the file is missing, with REDDER added to the
        red of the `reddened` regions."""
        if os.path.exists(path):
            surface = pygame.image.load(path).convert_alpha()
        else:
            logger.error(f"{label} texture missing: {path}. Using a plain texture.")
            surface = pygame.Surface(fallback_size).convert()
            surface.fill(fallback_colour)
        for region in reddened:
            surface.fill((REDDER, 0, 0), region, special_flags=pygame.BLEND_RGB_ADD)
        width, height = surface.get_size()
        pixels = pygame.image.tostring(surface, 'RGBA', False)
        texture = GL.glGenTextures(1)
        GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
        # The mipmaps on the card: GLU makes them on the CPU, and slowly for a size that is no power of two.
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, width, height, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                        pixels)
        GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
        return texture
