"""Draws the city basements (universe/artifacts/settlements/city_basement.py).

Near, the ground over the basement is cut out by the stencil (ExcavationGl.mask, through `mask_cap`), and the concrete
floor, the wall ring and the metro entrances are drawn in the basement's frame. The entrances are black patches on the
floor. Far, where the cut ground would otherwise be gone, the floor and the walls are drawn again in the terrain's
far pass (`draw_far`, with the stencil off), curved away with the ground, so that they meet what the near pass draws.
Shadows are neither cast nor received: the floor is lit by the sun as the ground is.
"""

from __future__ import annotations
import math
from typing import TYPE_CHECKING, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from OpenGL import GL

from presentation.constants import SURFACE_STARLIGHT
from presentation.scene.artificial.haven_gl import HavenGl
from presentation.scene.artificial.static_mesh import Mesh, Quads
from universe.artifacts.settlements.city_basement import HOLE_LENGTH, HOLE_WIDTH, RADIUS, CityBasement

if TYPE_CHECKING:
    from universe.bodies.terrain import Pit
    from universe.bodies.world import World
    from presentation.scene.surface_light import SurfaceLight

SEGMENTS = 128            # facets of the rim
TEXTURE_METRES = 100.0    # m of concrete per repeat of the texture (20 m shimmered across 10 km)
CONCRETE = (255, 255, 255)  # the floor and the walls (0..255): white, the concrete photo gives the grey
LIGHT = np.array([255.0, 255.0, 255.0])  # white light, as on the Docks: concrete does not take the soil's colour
CAP_FAR = 1.0e6           # m, the far plane of the cap, past the far pass's reach
FAR_RINGS = 10            # rings of the floor in the far pass
CAP_RINGS = 48            # rings of the stencil cap, which follows the relief
HOLE = (8, 8, 10)         # the metro entrances
HOLE_OFFSET_UNITS = -16.0  # the entrances are pulled toward the eye, as the paint on the pads is


class _Shapes:
    """The meshes of one basement, in its frame: the origin at the floor, under the centre."""

    def __init__(self, floor: Mesh, walls: Mesh, holes: Mesh, cap: Mesh, rim: List[Tuple[float, float]],
                 tops: List[float], inward: List[Tuple[float, float, float]]) -> None:
        self.rim = rim              # the far pass is drawn from these, point by point
        self.tops = tops
        self.inward = inward
        self.floor = floor
        self.walls = walls
        self.holes = holes
        self.cap = cap


class CityBasementGl:
    """Draws the city basements of a world."""

    _shapes: Dict[Pit, _Shapes] = {}

    @staticmethod
    def mask_cap(basement: CityBasement, world: World, player_x: float, player_z: float) -> None:
        """The footprint of the basement on the ground, for the stencil (the caller sets its state)."""
        shapes = CityBasementGl._ensure(basement, world)
        # The view's far plane is the near pass's, so the footprint is cut short at 2 km: the far plane is moved out
        # for the cap, or the far pass would draw the ground over the rest of the basement.
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glPushMatrix()
        projection = np.array(GL.glGetDoublev(GL.GL_PROJECTION_MATRIX), dtype=np.float64)
        a, b = projection[2, 2], projection[3, 2]
        near = b / (a - 1.0)
        projection[2, 2] = -(CAP_FAR + near) / (CAP_FAR - near)
        projection[3, 2] = -2.0 * CAP_FAR * near / (CAP_FAR - near)
        GL.glLoadMatrixd(projection)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glPushMatrix()
        GL.glMultMatrixd(CityBasementGl._matrix(basement.pit, player_x, player_z))
        shapes.cap.draw_depth()
        GL.glPopMatrix()
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glPopMatrix()
        GL.glMatrixMode(GL.GL_MODELVIEW)

    @staticmethod
    def draw(basements: Sequence[CityBasement], world: World, player_x: float, player_z: float,
             light: SurfaceLight) -> None:
        """The floor, the walls and the entrances, near the ship (the near pass ends where the far ones begin)."""
        if not basements:
            return
        GL.glEnable(GL.GL_DEPTH_TEST)
        tint = LIGHT
        sun = np.array([light.sun.x, light.sun.y, light.sun.z])
        for basement in basements:
            shapes = CityBasementGl._ensure(basement, world)
            GL.glPushMatrix()
            GL.glMultMatrixd(CityBasementGl._matrix(basement.pit, player_x, player_z))
            shapes.floor.light(sun, tint)
            shapes.floor.draw(HavenGl.concrete())
            shapes.walls.light(sun, tint)
            shapes.walls.draw(HavenGl.concrete())
            shapes.holes.light(sun, tint)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(-2.0, HOLE_OFFSET_UNITS)
            shapes.holes.draw()
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPopMatrix()

    @staticmethod
    def draw_far(basement: CityBasement, world: World, shown: Callable[[float, float], Optional[float]],
                 player_x: float, player_z: float, light: SurfaceLight) -> None:
        """The floor and the walls where the far pass shows them. `shown` is TerrainGl.shown_height from the camera
        (height, distance): the world curves away, so each point of the rim has its own drop. Drawn vertex by vertex
        (a few hundred of them), with the stencil that cuts the ground off, since the ground under them is cut."""
        shapes = CityBasementGl._ensure(basement, world)
        pit = basement.pit
        sun = np.array([light.sun.x, light.sun.y, light.sun.z])

        def height(x: float, z: float, above: float) -> float:
            """The local height at which the far pass shows a point of the basement's frame `above` the floor."""
            distance = math.hypot(pit.x + x - player_x, pit.z + z - player_z)
            level = shown(pit.floor + above, distance)
            return above if level is None else level - pit.floor

        def shade(normal: Tuple[float, float, float]) -> None:
            facing = max(0.0, float(np.dot(normal, sun)))
            brightness = SURFACE_STARLIGHT + (1.0 - SURFACE_STARLIGHT) * facing
            colour = min(255.0, float(CONCRETE[0]) / 255.0 * LIGHT[0] * brightness)
            GL.glColor3ub(int(colour), int(colour), int(colour))

        def vertex(x: float, z: float, above: float, u: float, v: float) -> None:
            GL.glTexCoord2f(u, v)
            GL.glVertex3f(x, height(x, z, above), z)

        stencil = GL.glIsEnabled(GL.GL_STENCIL_TEST)
        GL.glDisable(GL.GL_STENCIL_TEST)
        GL.glEnable(GL.GL_TEXTURE_2D)
        GL.glBindTexture(GL.GL_TEXTURE_2D, HavenGl.concrete())
        GL.glPushMatrix()
        GL.glMultMatrixd(CityBasementGl._matrix(pit, player_x, player_z))
        GL.glBegin(GL.GL_QUADS)
        shade((0.0, 1.0, 0.0))
        for (x0, z0), (x1, z1) in zip(shapes.rim, shapes.rim[1:]):   # in rings, so that the floor follows the curve
            for i in range(FAR_RINGS):
                near, far = i / FAR_RINGS, (i + 1) / FAR_RINGS
                corners = ((x0 * near, z0 * near), (x0 * far, z0 * far), (x1 * far, z1 * far), (x1 * near, z1 * near))
                for x, z in corners:
                    vertex(x, z, 0.0, x / TEXTURE_METRES, z / TEXTURE_METRES)
        for k, ((x0, z0), (x1, z1)) in enumerate(zip(shapes.rim, shapes.rim[1:])):
            shade(shapes.inward[k])
            u0, u1 = (RADIUS * 2.0 * math.pi * n / SEGMENTS / TEXTURE_METRES for n in (k, k + 1))
            vertex(x0, z0, 0.0, u0, 0.0)
            vertex(x1, z1, 0.0, u1, 0.0)
            vertex(x1, z1, shapes.tops[k + 1], u1, shapes.tops[k + 1] / TEXTURE_METRES)
            vertex(x0, z0, shapes.tops[k], u0, shapes.tops[k] / TEXTURE_METRES)
        GL.glEnd()
        GL.glPopMatrix()
        GL.glDisable(GL.GL_TEXTURE_2D)
        if stencil:
            GL.glEnable(GL.GL_STENCIL_TEST)

    # region Helpers
    @staticmethod
    def _matrix(pit: Pit, player_x: float, player_z: float, rise: float = 0.0) -> List[float]:
        """The basement's frame in the view's: the origin under the centre, `rise` above the floor. The camera is
        subtracted in double precision, as for the excavations."""
        return [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0,
                pit.x - player_x, pit.floor + rise, pit.z - player_z, 1.0]

    @staticmethod
    def _ensure(basement: CityBasement, world: World) -> _Shapes:
        if basement.pit not in CityBasementGl._shapes:
            CityBasementGl._shapes[basement.pit] = CityBasementGl._build(basement, world)
        return CityBasementGl._shapes[basement.pit]

    @staticmethod
    def _build(basement: CityBasement, world: World) -> _Shapes:
        """The rim in SEGMENTS facets: the floor is a fan, the walls rise from it to the ground just outside the rim."""
        pit = basement.pit
        angles = [2.0 * math.pi * k / SEGMENTS for k in range(SEGMENTS + 1)]
        rim = [(RADIUS * math.cos(a), RADIUS * math.sin(a)) for a in angles]
        tops = [world.ground_height(pit.x + (RADIUS + 1.0) * math.cos(a), pit.z + (RADIUS + 1.0) * math.sin(a))
                - pit.floor for a in angles]

        inwards: List[Tuple[float, float, float]] = []
        floor = Quads()
        walls = Quads()
        cap = Quads()
        for k in range(SEGMENTS):
            (x0, z0), (x1, z1) = rim[k], rim[k + 1]
            floor.add([(0.0, 0.0, 0.0), (x0, 0.0, z0), (x1, 0.0, z1), (x1, 0.0, z1)], normal=(0.0, 1.0, 0.0),
                      colour=CONCRETE, uvs=[(0.0, 0.0), (x0 / TEXTURE_METRES, z0 / TEXTURE_METRES),
                                            (x1 / TEXTURE_METRES, z1 / TEXTURE_METRES),
                                            (x1 / TEXTURE_METRES, z1 / TEXTURE_METRES)])
            middle = 0.5 * (angles[k] + angles[k + 1])
            inward = (-math.cos(middle), 0.0, -math.sin(middle))
            inwards.append(inward)
            u0, u1 = RADIUS * angles[k] / TEXTURE_METRES, RADIUS * angles[k + 1] / TEXTURE_METRES
            h0, h1 = tops[k] / TEXTURE_METRES, tops[k + 1] / TEXTURE_METRES
            walls.add([(x0, 0.0, z0), (x1, 0.0, z1), (x1, tops[k + 1], z1), (x0, tops[k], z0)], normal=inward,
                      colour=CONCRETE, uvs=[(u0, 0.0), (u1, 0.0), (u1, h1), (u0, h0)])

        # The cap follows the ground: a flat one would let the uncut ground show from below where the ground is higher.
        ring_radii = RADIUS * np.arange(CAP_RINGS + 1) / CAP_RINGS
        cos, sin = np.cos(angles), np.sin(angles)
        xs = pit.x + ring_radii[:, None] * cos[None, :]
        zs = pit.z + ring_radii[:, None] * sin[None, :]
        ys = world.ground_lids(xs, zs) - pit.floor
        for i in range(CAP_RINGS):
            for k in range(SEGMENTS):
                cap.add([(float(ring_radii[i] * cos[k]), float(ys[i, k]), float(ring_radii[i] * sin[k])),
                         (float(ring_radii[i + 1] * cos[k]), float(ys[i + 1, k]), float(ring_radii[i + 1] * sin[k])),
                         (float(ring_radii[i + 1] * cos[k + 1]), float(ys[i + 1, k + 1]),
                          float(ring_radii[i + 1] * sin[k + 1])),
                         (float(ring_radii[i] * cos[k + 1]), float(ys[i, k + 1]), float(ring_radii[i] * sin[k + 1]))])

        holes = Quads()
        for hole in basement.holes:
            along = np.array([hole.cos, hole.sin])
            across = np.array([-hole.sin, hole.cos])
            centre = np.array([hole.x - pit.x, hole.z - pit.z])
            corners = []
            for sa, sx in ((1, 1), (1, -1), (-1, -1), (-1, 1)):
                point = centre + sa * 0.5 * HOLE_LENGTH * along + sx * 0.5 * HOLE_WIDTH * across
                corners.append((float(point[0]), 0.0, float(point[1])))
            holes.add(corners, normal=(0.0, 1.0, 0.0), colour=HOLE)

        return _Shapes(floor.mesh(lit=True), walls.mesh(lit=True), holes.mesh(lit=True), cap.mesh(), rim, tops, inwards)
    # endregion
