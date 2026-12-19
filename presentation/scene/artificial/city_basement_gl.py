"""Draws the city basements (universe/artifacts/settlements/city_basement.py).

The ground over a basement is not drawn: the terrain's shader leaves the circle out (terrain_gl.py). Here are the
concrete floor, the wall ring (thick where it carries a dome), the mouth of the Vault's tunnel, the streets and the
metro entrances; the dome, the lamps and the turrets are city_dome_gl.py's. From city_blocks.FROM_SIZE the city is
drawn too: the open ground of its blocks, its buildings in plain colours, and the woods (a green ground with trees)
over the concrete outside it. Near, they are drawn in the basement's frame; far, floor, walls, streets, lawns and the
woods are drawn again in the terrain's far pass (`draw_far`), curved away with the ground, so that they meet what the
near pass draws. The buildings and the trees are not curved there point by point, as they are too many to move each
frame: each tile is lowered as a whole (`Tiles.drops`). At night the walls are dark, with their windows lit and points
of light on them, which are what the city shows from afar. Only the near ones have shadows: received as on the
outposts, cast by the wall, the buildings and the trees (`cast`), and only by the cities up to CITY_SHADOWS_MAX_SIZE.
The buildings, roofs, lights and trees are too many to draw whole in each pass: they are kept tile by tile (`Tiles`)
and each pass draws the tiles its view reaches. The far pass's points follow the curve of the ground only when the
camera has moved (`Curved`).
"""

from __future__ import annotations
import math
from typing import TYPE_CHECKING, Callable, Dict, List, Optional, Sequence, Tuple

import random
import numpy as np
import pygame
from OpenGL import GL

from presentation.constants import BASEMENT_RIM_SEGMENTS, CITY_AMBIENT
from presentation.scene.artificial.haven_gl import FACADE_TILE, HavenGl, _rgba, _upload
from presentation.scene.artificial.static_mesh import Mesh, Quads
from universe.artifacts.settlements.city_basement import (HOLE_LENGTH, HOLE_WIDTH, OFFICES_COLOUR, PALACE_COLOUR,
                                                          RADIUS, CityBasement)
from universe.artifacts.settlements.city_blocks import Building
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
BUILDING_COLOURS = ((166, 98, 89), (176, 121, 84), (177, 139, 85), (96, 123, 124), (155, 111, 89), (132, 129, 95),
                    (212, 204, 182), (132, 168, 192))  # the last two: the special sectors' palace and offices
LAWN = (56, 98, 50)        # the open ground of the blocks, and the woods' ground
LAKE = (52, 104, 146)
LAKE_OFFSET_UNITS = -14.0  # the lakes over the lawns
SPECIAL_LIGHTS = 60        # the points of light of a special sector's building
TREE = (30, 70, 34)        # the crowns of the trees
TREE_HALF = 8.0            # m, half the side of a crown
TREE_HEIGHT = 9.0          # m, the crowns' height over the floor
WOODS_OFFSET_UNITS = -4.0  # the woods' ground over the concrete
LAWN_OFFSET_UNITS = -12.0  # the lawns over the streets
NIGHT_SUN_HEIGHT = 0.05   # the sun's height (up = 1) under which the walls are drawn as they are at night
NIGHT_WINDOW_SHARE = 0.3  # the windows lit at night
NIGHT_WALL = (26, 27, 32)
NIGHT_LIT = (255, 216, 140)
LIGHTS_PER_BUILDING = 2 / 3  # the points of light at night, on the walls, on average: the windows are too small to show
LIGHT_OUT = 0.3            # m, the points stand this far off the wall, so that the wall hides them from behind
LIGHT_SIZE = 3.0           # px, the size of a point of light
LIGHT_COLOUR = (255, 220, 150)
LIGHT_SEED = 9
FOLLOW_REPEAT = 25.0       # m the camera moves before the far pass's points follow the curve again
TILE = 1104.0              # m, the side of the tiles the city's buildings and trees are drawn in (4 sectors)
FAR_DROP_STEP = 5e-4        # of the distance: the far pass lowers tiles in steps this fine (about half a pixel)
TILE_MARGIN = 100.0        # m, what a tile's sphere reaches beyond its square: a building is of the tile of its middle


class Curved:
    """A mesh of the far pass: its points are moved up and down each frame to where the curved ground shows them."""

    def __init__(self, mesh: Mesh, positions: Sequence[Sequence[float]]) -> None:
        self.points = np.array(positions, dtype=np.float64)   # y is the height above the floor
        self.mesh = mesh
        self._from: Optional[Tuple[float, float]] = None   # where the camera was when the points were last moved

    def follow(self, pit: Pit, shown: Callable[[np.ndarray, np.ndarray], np.ndarray], player_x: float,
               player_z: float) -> None:
        """`shown` is TerrainGl.shown_heights from the camera (heights, distances). Moving this many points costs
        milliseconds, and the curve changes by centimetres while the camera moves a few metres: they are moved again
        only once it has gone FOLLOW_REPEAT from where it was."""
        if self._from is not None and math.hypot(player_x - self._from[0], player_z - self._from[1]) < FOLLOW_REPEAT:
            return
        self._from = (player_x, player_z)
        distances = np.hypot(pit.x + self.points[:, 0] - player_x, pit.z + self.points[:, 2] - player_z)
        moved = self.points.copy()
        moved[:, 1] = shown(pit.floor + self.points[:, 1], distances) - pit.floor
        self.mesh.move(moved)


class Tiles:
    """The city's buildings, roofs, lights and treetops are one mesh each, whose quads are in the order of square tiles
    of the city: a view draws only the runs of the tiles it reaches (`seen`, `runs`), as most of the city is behind
    the pilot or beyond the far plane. Where each run is, for each mesh, is kept here, by the mesh's name."""

    def __init__(self) -> None:
        self._centres: List[Tuple[float, float, float]] = []
        self._radii: List[float] = []
        self._runs: Dict[str, Tuple[List[int], List[int]]] = {}
        self._arrays: Dict[str, Tuple[np.ndarray, np.ndarray]] = {}
        self._centres_array: np.ndarray = np.zeros((0, 3))
        self._radii_array: np.ndarray = np.zeros(0)

    @staticmethod
    def key(x: float, z: float) -> Tuple[int, int]:
        """The tile of a point of the basement's frame."""
        return math.floor(x / TILE), math.floor(z / TILE)

    def add(self, key: Tuple[int, int], height: float, runs: Dict[str, Tuple[int, int]]) -> None:
        """A tile, whose tallest building is `height` high, with its run (first vertex, count) in each mesh."""
        self._centres.append(((key[0] + 0.5) * TILE, 0.5 * height, (key[1] + 0.5) * TILE))
        self._radii.append(math.sqrt(0.5 * TILE * TILE + 0.25 * height * height) + TILE_MARGIN)
        for name, (first, count) in runs.items():
            firsts, counts = self._runs.setdefault(name, ([], []))
            firsts.append(first)
            counts.append(count)

    def seal(self) -> None:
        """No more tiles: the runs are made arrays."""
        self._centres_array = np.array(self._centres)
        self._radii_array = np.array(self._radii)
        self._arrays = {name: (np.array(firsts, dtype=np.int32), np.array(counts, dtype=np.int32))
                        for name, (firsts, counts) in self._runs.items()}

    def drops(self, pit: Pit, shown: Callable[[np.ndarray, np.ndarray], np.ndarray], player_x: float,
              player_z: float) -> Tuple[np.ndarray, float]:
        """How far below its place on the flat floor each tile is shown in the far pass, as the world curves away
        (`shown` is TerrainGl.shown_heights from the camera, as for Curved), and the step to round the drops to:
        FAR_DROP_STEP of the distance, so that a tile is never more than about half a pixel off."""
        distances = np.hypot(pit.x + self._centres_array[:, 0] - player_x, pit.z + self._centres_array[:, 2] - player_z)
        drops = shown(pit.floor + np.zeros(len(distances)), distances) - pit.floor
        return drops, max(1.0, FAR_DROP_STEP * float(np.median(distances)))

    def seen(self, sides_only: bool = False, drops: Optional[np.ndarray] = None) -> np.ndarray:
        """Which tiles the view now set in OpenGL (the projection and the modelview, in the basement's frame) reaches,
        each lowered by its drop if given. A shadow cascade is drawn with its depth clamped, so that the tiles beyond
        its near and far planes still cast: `sides_only` leaves those two out."""
        projection = np.array(GL.glGetDoublev(GL.GL_PROJECTION_MATRIX), dtype=np.float64)
        modelview = np.array(GL.glGetDoublev(GL.GL_MODELVIEW_MATRIX), dtype=np.float64)
        clip = projection.T @ modelview.T
        planes = np.array([clip[3] + clip[0], clip[3] - clip[0], clip[3] + clip[1], clip[3] - clip[1],
                           clip[3] + clip[2], clip[3] - clip[2]])[:4 if sides_only else 6]
        planes /= np.linalg.norm(planes[:, :3], axis=1)[:, None]
        centres = self._centres_array if drops is None else self._centres_array + np.outer(drops, (0.0, 1.0, 0.0))
        points = np.hstack([centres, np.ones((len(self._radii_array), 1))])
        return np.all(points @ planes.T + self._radii_array[:, None] >= 0.0, axis=1)

    def runs(self, name: str, seen: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """The runs of the mesh `name` that are in the tiles `seen`."""
        firsts, counts = self._arrays[name]
        keep = seen & (counts > 0)
        return firsts[keep], counts[keep]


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
        self.woods: Optional[Mesh] = None           # None without a city
        self.far_woods: Optional[Curved] = None
        self.lawns: Optional[Mesh] = None
        self.far_lawns: Optional[Curved] = None
        self.buildings: Optional[Mesh] = None       # the walls, with the window texture
        self.night_walls: Optional[Mesh] = None     # the same walls, unlit, for the night's texture
        self.lights: Optional[Mesh] = None          # the night's points of light on the walls
        self.roofs: Optional[Mesh] = None
        self.crowns: Optional[Mesh] = None
        self.lakes: Optional[Mesh] = None
        self.far_lakes: Optional[Curved] = None
        self.tiles: Optional[Tiles] = None         # where the buildings, roofs, lights and crowns are, tile by tile


class CityBasementGl:
    """Draws the city basements of a world."""

    _shapes: Dict[CityBasement, _Shapes] = {}
    _night_facade: Optional[int] = None

    @staticmethod
    def prepare(world: Optional[World]) -> bool:
        """Builds the meshes of the first basement of `world` that has none yet; whether it did (a frame to skip)."""
        if world is None:
            return False
        for outpost in getattr(world, 'outposts', {}).values():
            basement = outpost.city_basement
            if basement is not None and basement not in CityBasementGl._shapes:
                CityBasementGl._ensure(basement, world)
                return True
        return False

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
            CityBasementGl._draw_tiled(shapes, sun, tint)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            if shapes.woods is not None:
                shapes.woods.light(sun, tint)
                GL.glPolygonOffset(-1.0, WOODS_OFFSET_UNITS)
                shapes.woods.draw()
            if shapes.streets is not None:
                shapes.streets.light(sun, tint)
                GL.glPolygonOffset(-1.0, STREET_OFFSET_UNITS)
                shapes.streets.draw(HavenGl.concrete())
            if shapes.lawns is not None:
                shapes.lawns.light(sun, tint)
                GL.glPolygonOffset(-1.0, LAWN_OFFSET_UNITS)
                shapes.lawns.draw()
            if shapes.lakes is not None:
                shapes.lakes.light(sun, tint)
                GL.glPolygonOffset(-1.0, LAKE_OFFSET_UNITS)
                shapes.lakes.draw()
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
        if shapes.far_woods is not None:
            shapes.far_woods.follow(pit, shown, player_x, player_z)
            shapes.far_woods.mesh.light(sun, LIGHT)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(-1.0, WOODS_OFFSET_UNITS)
            shapes.far_woods.mesh.draw()
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        if shapes.far_lawns is not None:
            shapes.far_lawns.follow(pit, shown, player_x, player_z)
            shapes.far_lawns.mesh.light(sun, LIGHT)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(-1.0, LAWN_OFFSET_UNITS)
            shapes.far_lawns.mesh.draw()
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        if shapes.far_lakes is not None:
            shapes.far_lakes.follow(pit, shown, player_x, player_z)
            shapes.far_lakes.mesh.light(sun, LIGHT)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(-1.0, LAKE_OFFSET_UNITS)
            shapes.far_lakes.mesh.draw()
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        if shapes.tiles is not None:   # not bent point by point, too many: lowered tile by tile
            CityBasementGl._draw_tiled(shapes, sun, LIGHT, shapes.tiles.drops(pit, shown, player_x, player_z))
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
        """The walls, the buildings and the trees into a shadow cascade (its matrices set by the caller), in depth
        only."""
        for basement in basements:
            shapes = CityBasementGl._ensure(basement, world)
            GL.glPushMatrix()
            GL.glMultMatrixd(CityBasementGl._matrix(basement.pit, player_x, player_z))
            shapes.walls.draw_depth()
            if shapes.tiles is not None:
                seen = shapes.tiles.seen(sides_only=True)
                for mesh, name in ((shapes.buildings, 'buildings'), (shapes.roofs, 'roofs'), (shapes.crowns, 'crowns')):
                    if mesh is not None:
                        mesh.draw_depth(shapes.tiles.runs(name, seen))
            GL.glPopMatrix()

    # region Helpers
    @staticmethod
    def _night(sun: np.ndarray) -> bool:
        """Whether the sun is down: the walls are then drawn lit from within, their windows showing."""
        return bool(sun[1] < NIGHT_SUN_HEIGHT)

    @staticmethod
    def _draw_tiled(shapes: _Shapes, sun: np.ndarray, tint: np.ndarray,
                    drops: Optional[Tuple[np.ndarray, float]] = None) -> None:
        """The buildings, roofs and crowns of the tiles the view reaches. In the far pass, with the tiles' `drops` (see
        Tiles.drops), the tiles are lowered to the curved ground in groups of the same rounded drop, a draw for each."""
        tiles = shapes.tiles
        if tiles is None:
            return
        seen = tiles.seen(drops=None if drops is None else drops[0])
        night = CityBasementGl._night(sun)
        for mesh in (shapes.roofs, shapes.crowns, None if night else shapes.buildings):
            if mesh is not None:
                mesh.light(sun, tint)
        groups: List[Tuple[float, np.ndarray]] = [(0.0, seen)]
        if drops is not None and seen.any():
            levels = np.round(drops[0] / drops[1])
            groups = [(float(level) * drops[1], seen & (levels == level)) for level in np.unique(levels[seen])]
        for drop, group in groups:
            GL.glPushMatrix()
            GL.glTranslated(0.0, drop, 0.0)
            if shapes.buildings is not None:
                if night:
                    CityBasementGl._draw_glowing(shapes, group)
                else:
                    shapes.buildings.draw(HavenGl.facade(), tiles.runs('buildings', group))
                shapes.roofs.draw(0, tiles.runs('roofs', group))
            if shapes.crowns is not None:
                shapes.crowns.draw(0, tiles.runs('crowns', group))
            GL.glPopMatrix()

    @staticmethod
    def _draw_glowing(shapes: _Shapes, seen: np.ndarray) -> None:
        """What shines at night: the walls with their windows and the points of light, of the tiles `seen`. Outside the
        shadows' program, if one is running, as no shadow darkens them."""
        if shapes.tiles is None:
            return
        program = int(GL.glGetIntegerv(GL.GL_CURRENT_PROGRAM))
        GL.glUseProgram(0)
        shapes.night_walls.draw(CityBasementGl.night_facade(), shapes.tiles.runs('buildings', seen))
        if shapes.lights is not None:
            GL.glPointSize(LIGHT_SIZE)
            shapes.lights.draw(0, shapes.tiles.runs('lights', seen))
            GL.glPointSize(1.0)
        GL.glUseProgram(program)

    @staticmethod
    def night_facade() -> int:
        """The window texture of the night: dark walls, and some windows lit, in the day texture's pattern (FACADE_TILE)."""
        if CityBasementGl._night_facade is None:
            size = 256
            unit = size / FACADE_TILE
            generator = random.Random(9)
            surface = pygame.Surface((size, size))
            surface.fill(NIGHT_WALL)
            for floor in range(4):
                for column in range(3):
                    if generator.random() < NIGHT_WINDOW_SHARE:
                        pygame.draw.rect(surface, NIGHT_LIT, ((column * 4 + 1.0) * unit, (floor * 3 + 0.9) * unit,
                                                              2.0 * unit, 1.4 * unit))
            CityBasementGl._night_facade = _upload(_rgba(surface))
        return CityBasementGl._night_facade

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
        shapes = _Shapes(floor.mesh(lit=True), walls.mesh(lit=True), holes.mesh(lit=True),
                         streets.mesh(lit=True) if streets.positions else None, Curved(far.mesh(lit=True), far.positions),
                         Curved(streets.mesh(lit=True), streets.positions) if streets.positions else None,
                         mouth.mesh(lit=True), Curved(mouth.mesh(lit=True), mouth.positions))
        if basement.blocks:
            CityBasementGl._city(basement, shapes)
        return shapes

    @staticmethod
    def _city(basement: CityBasement, shapes: _Shapes) -> None:
        """The city's ground: the woods (in rings, so that the far pass curves them), the lawns of the blocks, the
        buildings and the crowns of the trees."""
        pit = basement.pit
        face = 1.0 - basement.wall_thickness / RADIUS
        woods = Quads()
        for k in range(SEGMENTS):
            a0, a1 = 2.0 * math.pi * k / SEGMENTS, 2.0 * math.pi * (k + 1) / SEGMENTS
            (x0, z0), (x1, z1) = ((RADIUS * face * math.cos(a), RADIUS * face * math.sin(a)) for a in (a0, a1))
            for i in range(FAR_RINGS):
                p, q = i / FAR_RINGS, (i + 1) / FAR_RINGS
                corners = [(x0 * p, z0 * p), (x0 * q, z0 * q), (x1 * q, z1 * q), (x1 * p, z1 * p)]
                woods.add([(x, 0.0, z) for x, z in corners], normal=(0.0, 1.0, 0.0), colour=LAWN)
        shapes.woods = woods.mesh(lit=True)
        shapes.far_woods = Curved(woods.mesh(lit=True), woods.positions)
        lawns = Quads()
        for corners in basement.lawns:
            lawns.add([(x - pit.x, 0.0, z - pit.z) for x, z in corners], normal=(0.0, 1.0, 0.0), colour=LAWN)
        shapes.lawns = lawns.mesh(lit=True) if lawns.positions else None
        shapes.far_lawns = Curved(lawns.mesh(lit=True), lawns.positions) if lawns.positions else None
        lakes = Quads()
        for shore in basement.lakes:
            points = [(x - pit.x, z - pit.z) for x, z in shore]
            mx, mz = sum(x for x, _ in points) / len(points), sum(z for _, z in points) / len(points)
            for (ax, az), (bx, bz) in zip(points, points[1:] + points[:1]):
                lakes.add([(mx, 0.0, mz), (ax, 0.0, az), (bx, 0.0, bz), (bx, 0.0, bz)], normal=(0.0, 1.0, 0.0),
                          colour=LAKE)
        if lakes.positions:
            shapes.lakes = lakes.mesh(lit=True)
            shapes.far_lakes = Curved(lakes.mesh(lit=True), lakes.positions)
        walls = Quads()
        night = Quads()
        roofs = Quads()
        crowns = Quads()
        lights_rng = random.Random(LIGHT_SEED)
        light_points: List[Tuple[float, float, float]] = []
        by_tile: Dict[Tuple[int, int], Tuple[List[Building], List[Tuple[float, float]]]] = {}
        for building in basement.blocks:
            x = sum(corner[0] for corner in building.corners) / len(building.corners) - pit.x
            z = sum(corner[1] for corner in building.corners) / len(building.corners) - pit.z
            by_tile.setdefault(Tiles.key(x, z), ([], []))[0].append(building)
        for x, z in basement.woods:
            by_tile.setdefault(Tiles.key(x - pit.x, z - pit.z), ([], []))[1].append((x, z))
        tiles = Tiles()
        for key in sorted(by_tile):
            houses, trees = by_tile[key]
            began = {'buildings': len(walls.positions), 'roofs': len(roofs.positions),
                     'crowns': len(crowns.positions), 'lights': len(light_points)}
            tallest = 0.0
            for building in houses:
                tallest = max(tallest, building.height)
                CityBasementGl._add_building(building, pit, walls, night, roofs, light_points, lights_rng)
            for x, z in trees:
                cx, cz = x - pit.x, z - pit.z
                low, high = cx - TREE_HALF, cx + TREE_HALF
                crowns.add([(low, TREE_HEIGHT, cz - TREE_HALF), (high, TREE_HEIGHT, cz - TREE_HALF),
                            (high, TREE_HEIGHT, cz + TREE_HALF), (low, TREE_HEIGHT, cz + TREE_HALF)],
                           normal=(0.0, 1.0, 0.0), colour=TREE)
            ended = {'buildings': len(walls.positions), 'roofs': len(roofs.positions),
                     'crowns': len(crowns.positions), 'lights': len(light_points)}
            tiles.add(key, max(tallest, TREE_HEIGHT),
                      {name: (began[name], ended[name] - began[name]) for name in began})
        tiles.seal()
        shapes.tiles = tiles
        shapes.buildings = walls.mesh(lit=True) if walls.positions else None
        shapes.night_walls = night.mesh() if night.positions else None
        shapes.roofs = roofs.mesh(lit=True) if roofs.positions else None
        if light_points:
            shapes.lights = Mesh(np.array(light_points), colours=np.array([LIGHT_COLOUR] * len(light_points)),
                                 primitive=GL.GL_POINTS)
        shapes.crowns = crowns.mesh(lit=True) if crowns.positions else None
        for mesh in (shapes.buildings, shapes.roofs, shapes.crowns):
            if mesh is not None:
                mesh.ambient = CITY_AMBIENT

    @staticmethod
    def _add_building(building: Building, pit: Pit, walls: Quads, night: Quads, roofs: Quads,
                      light_points: List[Tuple[float, float, float]], lights_rng: random.Random) -> None:
        """The walls (and the night's, unlit), the roof and the points of light of one building."""
        corners = [(x - pit.x, z - pit.z) for x, z in building.corners]
        colour = BUILDING_COLOURS[building.colour]
        top = building.height
        centre = (sum(x for x, _ in corners) / len(corners), sum(z for _, z in corners) / len(corners))
        sides: List[Tuple[float, float, float, float, float, float]] = []
        for (ax, az), (bx, bz) in zip(corners, corners[1:] + corners[:1]):
            nx, nz = bz - az, ax - bx                       # the side's normal, turned out of the building
            mx, mz = (ax + bx) / 2.0 - centre[0], (az + bz) / 2.0 - centre[1]
            if nx * mx + nz * mz < 0.0:
                nx, nz = -nx, -nz
            length = math.hypot(nx, nz)
            run = math.hypot(bx - ax, bz - az)
            uvs = [(0.0, 0.0), (run / FACADE_TILE, 0.0), (run / FACADE_TILE, top / FACADE_TILE),
                   (0.0, top / FACADE_TILE)]
            corners_3d = [(ax, 0.0, az), (bx, 0.0, bz), (bx, top, bz), (ax, top, az)]
            walls.add(corners_3d, normal=(nx / length, 0.0, nz / length), colour=colour, uvs=uvs)
            night.add(corners_3d, normal=(nx / length, 0.0, nz / length), colour=(255, 255, 255), uvs=uvs)
            sides.append((ax, az, bx, bz, nx / length, nz / length))
        lights = (SPECIAL_LIGHTS if building.colour in (PALACE_COLOUR, OFFICES_COLOUR)
                  else int(LIGHTS_PER_BUILDING) + (lights_rng.random() < LIGHTS_PER_BUILDING % 1.0))
        for _ in range(lights):
            ax, az, bx, bz, ux, uz = sides[lights_rng.randrange(len(sides))]
            along = lights_rng.random()
            light_points.append((ax + (bx - ax) * along + ux * LIGHT_OUT, lights_rng.uniform(1.0, max(1.0, top)),
                                 az + (bz - az) * along + uz * LIGHT_OUT))
        if len(corners) == 4:
            roofs.add([(x, top, z) for x, z in corners], normal=(0.0, 1.0, 0.0), colour=colour)
        else:    # a round one: a fan from the middle
            for (ax, az), (bx, bz) in zip(corners, corners[1:] + corners[:1]):
                roofs.add([(centre[0], top, centre[1]), (ax, top, az), (bx, top, bz), (bx, top, bz)],
                          normal=(0.0, 1.0, 0.0), colour=colour)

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
