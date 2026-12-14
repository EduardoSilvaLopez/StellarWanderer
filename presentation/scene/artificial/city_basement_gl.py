"""Draws the city basements (universe/artifacts/settlements/city_basement.py).

The ground over a basement is not drawn: the terrain's shader leaves the circle out (terrain_gl.py). Here are the
concrete floor, the wall ring (thick where it carries a dome), the mouth of the Vault's tunnel, the streets and the
metro entrances; the dome, the lamps and the turrets are city_dome_gl.py's. Near, they are drawn in the basement's frame; far,
floor, walls and streets are drawn again in the terrain's far pass (`draw_far`), curved away with the ground, so that
they meet what the near pass draws. Only the near ones have shadows: received as on the outposts, cast by the wall
(`cast`).
"""

from __future__ import annotations
import math
from typing import TYPE_CHECKING, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from OpenGL import GL

from presentation.constants import BASEMENT_RIM_SEGMENTS
from presentation.scene.artificial.haven_gl import HavenGl
from presentation.scene.artificial.static_mesh import Mesh, Quads
from universe.artifacts.settlements.city_basement import HOLE_LENGTH, HOLE_WIDTH, RADIUS, CityBasement
from universe.artifacts.settlements.excavation import ADIT_HEIGHT, ADIT_WIDTH

if TYPE_CHECKING:
    from universe.bodies.terrain import Pit
    from universe.bodies.world import World
    from presentation.scene.surface_light import SurfaceLight

SEGMENTS = BASEMENT_RIM_SEGMENTS
WALL_PARTS = 8            # pieces of a facet's wall, so that its top follows the relief
WALL_LIP = 0.3            # m above the ground, so that no crack shows where the ground's mesh is coarser
TEXTURE_METRES = 100.0    # m of concrete per repeat of the texture (20 m shimmered across 10 km)
CONCRETE = (255, 255, 255)  # the floor and the walls (0..255): white, the concrete photo gives the grey
LIGHT = np.array([255.0, 255.0, 255.0])  # white light, as on the Docks: concrete does not take the soil's colour
FAR_RINGS = 10            # rings of the floor in the far pass
HOLE = (8, 8, 10)         # the metro entrances
MOUTH_FRAME = (120, 122, 128)   # the frame round the mouth of the tunnel
MOUTH_FRAME_WIDTH = 1.5   # m
MOUTH_OUT = 0.4           # m, the mouth stands this far off the wall
MOUTH_OFFSET_UNITS = -16.0
STREET_TINT = (200, 198, 194)  # the streets' concrete (0..255), a bit darker than the floor's
STREET_SHIFT = (0.37, 0.61)    # repeats of the texture: the streets show other patches of it than the floor does
STREET_OFFSET_UNITS = -8.0  # under the entrances, over the floor
FAR_STREET_STEP = 100.0   # m, the pieces a street is drawn in far away, so that it follows the curve
HOLE_OFFSET_UNITS = -16.0  # the entrances are pulled toward the eye, as the paint on the pads is


class Curved:
    """A mesh of the far pass: its points are moved up and down each frame to where the curved ground shows them."""

    def __init__(self, mesh: Mesh, positions: Sequence[Sequence[float]]) -> None:
        self.points = np.array(positions, dtype=np.float64)   # y is the height above the floor
        self.mesh = mesh

    def follow(self, pit: Pit, shown: Callable[[np.ndarray, np.ndarray], np.ndarray], player_x: float,
               player_z: float) -> None:
        """`shown` is TerrainGl.shown_heights from the camera (heights, distances)."""
        distances = np.hypot(pit.x + self.points[:, 0] - player_x, pit.z + self.points[:, 2] - player_z)
        moved = self.points.copy()
        moved[:, 1] = shown(pit.floor + self.points[:, 1], distances) - pit.floor
        self.mesh.move(moved)


class _Shapes:
    """The meshes of one basement, in its frame: the origin at the floor, under the centre."""

    def __init__(self, floor: Mesh, walls: Mesh, holes: Mesh, streets: Optional[Mesh], far_concrete: Curved,
                 far_streets: Optional[Curved], mouth: Mesh, far_mouth: Curved) -> None:
        self.mouth = mouth
        self.far_mouth = far_mouth
        self.floor = floor
        self.walls = walls
        self.holes = holes
        self.streets = streets      # None where there are none
        self.far_concrete = far_concrete
        self.far_streets = far_streets


class CityBasementGl:
    """Draws the city basements of a world."""

    _shapes: Dict[CityBasement, _Shapes] = {}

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
            if shapes.streets is not None:
                shapes.streets.light(sun, tint)
                GL.glPolygonOffset(-1.0, STREET_OFFSET_UNITS)
                shapes.streets.draw(HavenGl.concrete())
            GL.glPolygonOffset(-2.0, HOLE_OFFSET_UNITS)
            shapes.holes.draw()
            shapes.mouth.light(sun, tint)
            shapes.mouth.draw()
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPopMatrix()

    @staticmethod
    def draw_far(basement: CityBasement, world: World, shown: Callable[[np.ndarray, np.ndarray], np.ndarray],
                 player_x: float, player_z: float, light: SurfaceLight) -> None:
        """The floor, the walls and the streets where the far pass shows them. `shown` is TerrainGl.shown_heights from
        the camera (heights, distances): the world curves away, so each point has its own drop."""
        shapes = CityBasementGl._ensure(basement, world)
        pit = basement.pit
        sun = np.array([light.sun.x, light.sun.y, light.sun.z])
        GL.glPushMatrix()
        GL.glMultMatrixd(CityBasementGl._matrix(pit, player_x, player_z))
        shapes.far_mouth.follow(pit, shown, player_x, player_z)
        shapes.far_mouth.mesh.light(sun, LIGHT)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(-2.0, MOUTH_OFFSET_UNITS)
        shapes.far_mouth.mesh.draw()
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        shapes.far_concrete.follow(pit, shown, player_x, player_z)
        shapes.far_concrete.mesh.light(sun, LIGHT)
        shapes.far_concrete.mesh.draw(HavenGl.concrete())
        if shapes.far_streets is not None:
            shapes.far_streets.follow(pit, shown, player_x, player_z)
            shapes.far_streets.mesh.light(sun, LIGHT)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(-1.0, STREET_OFFSET_UNITS)
            shapes.far_streets.mesh.draw(HavenGl.concrete())
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPopMatrix()

    @staticmethod
    def cast(basements: Sequence[CityBasement], world: World, player_x: float, player_z: float) -> None:
        """The walls into a shadow cascade (its matrices set by the caller), in depth only."""
        for basement in basements:
            shapes = CityBasementGl._ensure(basement, world)
            GL.glPushMatrix()
            GL.glMultMatrixd(CityBasementGl._matrix(basement.pit, player_x, player_z))
            shapes.walls.draw_depth()
            GL.glPopMatrix()

    # region Helpers
    @staticmethod
    def _matrix(pit: Pit, player_x: float, player_z: float, rise: float = 0.0) -> List[float]:
        """The basement's frame in the view's: the origin under the centre, `rise` above the floor. The camera is
        subtracted in double precision, as for the excavations."""
        return [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0,
                pit.x - player_x, pit.floor + rise, pit.z - player_z, 1.0]

    @staticmethod
    def _ensure(basement: CityBasement, world: World) -> _Shapes:
        if basement not in CityBasementGl._shapes:
            CityBasementGl._shapes[basement] = CityBasementGl._build(basement, world)
        return CityBasementGl._shapes[basement]

    @staticmethod
    def _build(basement: CityBasement, world: World) -> _Shapes:
        """The rim in SEGMENTS facets, as the terrain's shader cuts it: the floor is a fan, the walls rise from it to the
        ground just outside the rim. The far pass's floor is in rings, so that it follows the curve."""
        pit = basement.pit
        angles = [2.0 * math.pi * k / SEGMENTS for k in range(SEGMENTS + 1)]
        rim = [(RADIUS * math.cos(a), RADIUS * math.sin(a)) for a in angles]
        face = 1.0 - basement.wall_thickness / RADIUS   # of the rim, where the wall's inner face stands
        floor = Quads()
        walls = Quads()
        far = Quads()

        def flat(quads: Quads, corners: Sequence[Tuple[float, float]]) -> None:
            quads.add([(x, 0.0, z) for x, z in corners], normal=(0.0, 1.0, 0.0), colour=CONCRETE,
                      uvs=[(x / TEXTURE_METRES, z / TEXTURE_METRES) for x, z in corners])

        for k in range(SEGMENTS):
            (x0, z0), (x1, z1) = rim[k], rim[k + 1]
            flat(floor, [(0.0, 0.0), (x0, z0), (x1, z1), (x1, z1)])
            for i in range(FAR_RINGS):
                a, b = i / FAR_RINGS, (i + 1) / FAR_RINGS
                flat(far, [(x0 * a, z0 * a), (x0 * b, z0 * b), (x1 * b, z1 * b), (x1 * a, z1 * a)])
            middle = 0.5 * (angles[k] + angles[k + 1])
            inward = (-math.cos(middle), 0.0, -math.sin(middle))
            points = [(x0 + (x1 - x0) * n / WALL_PARTS, z0 + (z1 - z0) * n / WALL_PARTS) for n in range(WALL_PARTS + 1)]
            tops = CityBasementGl.tops(basement, world, points)
            for n in range(WALL_PARTS):
                (ax, az), (bx, bz) = points[n], points[n + 1]
                u0, u1 = (RADIUS * 2.0 * math.pi * (k + m / WALL_PARTS) / SEGMENTS / TEXTURE_METRES
                          for m in (n, n + 1))
                for quads in (walls, far):
                    quads.add([(ax * face, 0.0, az * face), (bx * face, 0.0, bz * face),
                               (bx * face, tops[n + 1], bz * face), (ax * face, tops[n], az * face)], normal=inward,
                              colour=CONCRETE, uvs=[(u0, 0.0), (u1, 0.0), (u1, tops[n + 1] / TEXTURE_METRES),
                                                    (u0, tops[n] / TEXTURE_METRES)])
                    if basement.wall_thickness:
                        top = [(ax * face, tops[n], az * face), (bx * face, tops[n + 1], bz * face),
                               (bx, tops[n + 1], bz), (ax, tops[n], az)]
                        quads.add(top, normal=(0.0, 1.0, 0.0), colour=CONCRETE,
                                  uvs=[(x / TEXTURE_METRES, z / TEXTURE_METRES) for x, _, z in top])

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

        streets = CityBasementGl._streets(basement)
        mouth = CityBasementGl._mouth(basement)
        return _Shapes(floor.mesh(lit=True), walls.mesh(lit=True), holes.mesh(lit=True),
                       streets.mesh(lit=True) if streets.positions else None, Curved(far.mesh(lit=True), far.positions),
                       Curved(streets.mesh(lit=True), streets.positions) if streets.positions else None,
                       mouth.mesh(lit=True), Curved(mouth.mesh(lit=True), mouth.positions))

    @staticmethod
    def tops(basement: CityBasement, world: World, points: Sequence[Tuple[float, float]]) -> List[float]:
        """The height over the floor of the wall's top at points of the rim (from the centre), following the ground
        just outside it."""
        pit = basement.pit
        # sampled 1 m outside the circle: a point of the chord is inside it, where the ground is the floor
        out = [(RADIUS + 1.0) / math.hypot(x, z) for x, z in points]
        return [world.ground_height(pit.x + x * f, pit.z + z * f) - pit.floor + WALL_LIP
                for (x, z), f in zip(points, out)]

    @staticmethod
    def _mouth(basement: CityBasement) -> Quads:
        """Where the Vault's tunnel comes out, on the facet of the wall it meets: black, in a frame."""
        facet = 2.0 * math.pi / SEGMENTS
        middle = (math.floor((basement.tunnel % (2.0 * math.pi)) / facet) + 0.5) * facet
        reach = ((RADIUS - basement.wall_thickness) * math.cos(facet / 2.0)
                 / math.cos(basement.tunnel - middle) - MOUTH_OUT)
        cx, cz = reach * math.cos(basement.tunnel), reach * math.sin(basement.tunnel)
        ax, az = -math.sin(middle), math.cos(middle)
        quads = Quads()

        def panel(left: float, right: float, low: float, high: float, colour: Tuple[int, int, int]) -> None:
            quads.add([(cx + ax * left, low, cz + az * left), (cx + ax * right, low, cz + az * right),
                       (cx + ax * right, high, cz + az * right), (cx + ax * left, high, cz + az * left)],
                      normal=(0.0, 1.0, 0.0), colour=colour)

        half, edge = ADIT_WIDTH / 2.0, MOUTH_FRAME_WIDTH
        panel(-half, half, 0.0, ADIT_HEIGHT, HOLE)
        panel(-half - edge, -half, 0.0, ADIT_HEIGHT + edge, MOUTH_FRAME)
        panel(half, half + edge, 0.0, ADIT_HEIGHT + edge, MOUTH_FRAME)
        panel(-half, half, ADIT_HEIGHT, ADIT_HEIGHT + edge, MOUTH_FRAME)
        return quads

    @staticmethod
    def _streets(basement: CityBasement) -> Quads:
        """The streets, in pieces short enough for the far pass. The concrete is laid from the basement's centre, the
        same for every street, so that two of them do not fight where they cross."""
        pit = basement.pit
        quads = Quads()
        for street in basement.streets:
            along = np.array([street.cos, street.sin])
            across = np.array([-street.sin, street.cos]) * street.half_width
            start = np.array([street.x - pit.x, street.z - pit.z]) - along * street.half_length
            count = max(1, math.ceil(2.0 * street.half_length / FAR_STREET_STEP))
            step = along * (2.0 * street.half_length / count)
            for k in range(count):
                a, b = start + step * k, start + step * (k + 1)
                corners = [a - across, b - across, b + across, a + across]
                quads.add([(float(x), 0.0, float(z)) for x, z in corners], normal=(0.0, 1.0, 0.0), colour=STREET_TINT,
                          uvs=[(float(z) / TEXTURE_METRES + STREET_SHIFT[0], float(x) / TEXTURE_METRES + STREET_SHIFT[1])
                               for x, z in corners])
        return quads
    # endregion
