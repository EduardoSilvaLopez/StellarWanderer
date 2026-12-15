"""Draws what a domed city basement (universe/artifacts/settlements/city_basement.py) has besides its floor, walls and
streets (city_basement_gl.py): the glass dome on the wall, the lamps of the street to the tunnel and the
laser turrets round the rim. Near, in the basement's frame; far, the same again in the terrain's far pass, curved away
with the ground. The glass and its frame go last, as what is behind them shows through. The glass casts no shadow:
the frame does, as beams (`cast`), which are never seen.
"""

from __future__ import annotations
import math
from typing import TYPE_CHECKING, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pygame
from OpenGL import GL

from common.paths import resource_path
from presentation.constants import SURFACE_STARLIGHT
from presentation.scene.artificial.city_basement_gl import CityBasementGl, Curved
from presentation.scene.artificial.static_mesh import Mesh, Quads
from universe.artifacts.settlements import city_dome
from universe.artifacts.settlements.city_basement import DEPTH, RADIUS, CityBasement, Laser

if TYPE_CHECKING:
    from universe.bodies.world import World
    from presentation.scene.surface_light import SurfaceLight

RIM_SAMPLES = 1024        # heights of the wall's top, for the dome's foot
FOOT_BLEND = 4            # how fast the dome's foot gives up following the wall's top, toward the middle
RIB_PARTS = 2             # pieces of a square's edge
GLASS = (0.62, 0.78, 0.90)
GLASS_ALPHA = 0.24
RIB = (0.55, 0.58, 0.64)
RIB_WIDTH = 2.0           # pixels, near
BEAM_WIDTH = 2.0          # m, of the frame, for its shadow
POLE = (52, 52, 58)
LAMP_HEAD = (255, 226, 140)
LAMP_HEIGHT = 9.0         # m
TURRET = 5.0              # m, the side of a turret's box
PLINTH_HEIGHT = 2.0       # m
PLINTH = (132, 109, 74)
WHITE = np.array([255.0, 255.0, 255.0])
CORNER_UV = [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)]     # bottom left, bottom right, top right, top left

Point = Tuple[float, float, float]
Follow = Callable[[np.ndarray, np.ndarray], np.ndarray]


class _Part:
    """A mesh, near and curved, and what it is drawn with: `texture` is a file of the textures, None for none."""

    def __init__(self, positions: List[Point], near: Mesh, far: Mesh, texture: Optional[str] = None) -> None:
        self.near = near
        self.far = Curved(far, positions)
        self.texture = texture


class _Shapes:
    def __init__(self, lit: List[_Part], lamps: _Part, glass: _Part, ribs: _Part, beams: Mesh) -> None:
        self.lit = lit            # the turrets
        self.lamps = lamps
        self.glass = glass
        self.ribs = ribs
        self.beams = beams


class CityDomeGl:
    """Draws the domes of a world's city basements, their lamps and turrets."""

    _shapes: Dict[CityBasement, _Shapes] = {}
    _textures: Dict[str, int] = {}

    @staticmethod
    def draw(basements: Sequence[CityBasement], world: World, player_x: float, player_z: float,
             light: SurfaceLight) -> None:
        """Near the ship: call it after what stands on the ground, which the glass shows."""
        for basement in basements:
            if not basement.domed:
                continue
            shapes = CityDomeGl._ensure(basement, world)
            CityDomeGl._push(basement, player_x, player_z)
            CityDomeGl._draw(shapes, light, lambda part: part.near, RIB_WIDTH)
            GL.glPopMatrix()

    @staticmethod
    def draw_far(basement: CityBasement, world: World, shown: Follow, player_x: float, player_z: float,
                 light: SurfaceLight) -> None:
        """The same where the far pass shows it. `shown` is TerrainGl.shown_heights from the camera."""
        if not basement.domed:
            return
        shapes = CityDomeGl._ensure(basement, world)
        for part in shapes.lit + [shapes.lamps, shapes.glass, shapes.ribs]:
            part.far.follow(basement.pit, shown, player_x, player_z)
        CityDomeGl._push(basement, player_x, player_z)
        CityDomeGl._draw(shapes, light, lambda part: part.far.mesh, 1.0)
        GL.glPopMatrix()

    @staticmethod
    def cast(basements: Sequence[CityBasement], world: World, player_x: float, player_z: float) -> None:
        """The turrets, the lamps and the frame into a shadow cascade (its matrices set by the caller)."""
        for basement in basements:
            if not basement.domed:
                continue
            shapes = CityDomeGl._ensure(basement, world)
            CityDomeGl._push(basement, player_x, player_z)
            for part in shapes.lit + [shapes.lamps]:
                part.near.draw_depth()
            shapes.beams.draw_depth()
            GL.glPopMatrix()

    # region Helpers
    @staticmethod
    def _push(basement: CityBasement, player_x: float, player_z: float) -> None:
        pit = basement.pit
        GL.glPushMatrix()
        GL.glTranslated(pit.x - player_x, pit.floor, pit.z - player_z)

    @staticmethod
    def _draw(shapes: _Shapes, light: SurfaceLight, mesh_of: Callable[[_Part], Mesh], rib_width: float) -> None:
        sun = np.array([light.sun.x, light.sun.y, light.sun.z])
        day = SURFACE_STARLIGHT + (1.0 - SURFACE_STARLIGHT) * max(0.0, float(sun[1]))
        GL.glEnable(GL.GL_DEPTH_TEST)
        for part in shapes.lit:
            mesh = mesh_of(part)
            mesh.light(sun, WHITE)
            mesh.draw(CityDomeGl._texture(part.texture) if part.texture else 0)
        mesh_of(shapes.lamps).draw()
        GL.glColor3f(*(c * day for c in RIB))
        GL.glLineWidth(rib_width)
        mesh_of(shapes.ribs).draw()
        GL.glLineWidth(1.0)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(False)
        GL.glColor4f(GLASS[0] * day, GLASS[1] * day, GLASS[2] * day, GLASS_ALPHA)
        mesh_of(shapes.glass).draw()
        GL.glDepthMask(True)
        GL.glDisable(GL.GL_BLEND)
        GL.glColor3f(1.0, 1.0, 1.0)

    @staticmethod
    def _texture(name: str) -> int:
        if name not in CityDomeGl._textures:
            surface = pygame.image.load(resource_path('textures', f'{name}.png'))
            width, height = surface.get_size()
            texture = int(GL.glGenTextures(1))
            GL.glBindTexture(GL.GL_TEXTURE_2D, texture)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR_MIPMAP_LINEAR)
            GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
            GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
            GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGB, width, height, 0, GL.GL_RGB, GL.GL_UNSIGNED_BYTE,
                            pygame.image.tobytes(surface, 'RGB'))
            GL.glGenerateMipmap(GL.GL_TEXTURE_2D)
            CityDomeGl._textures[name] = texture
        return CityDomeGl._textures[name]

    @staticmethod
    def _ensure(basement: CityBasement, world: World) -> _Shapes:
        if basement not in CityDomeGl._shapes:
            glass, ribs, beams = CityDomeGl._dome(basement, world)
            CityDomeGl._shapes[basement] = _Shapes(CityDomeGl._turrets(basement, world), CityDomeGl._lamps(basement),
                                                   glass, ribs, beams)
        return CityDomeGl._shapes[basement]

    @staticmethod
    def _plain(positions: List[Point], primitive: int) -> _Part:
        """Positions only, drawn in the current colour."""
        points = np.array(positions)
        return _Part(positions, Mesh(points, primitive=primitive), Mesh(points, primitive=primitive))

    @staticmethod
    def _dome(basement: CityBasement, world: World) -> Tuple[_Part, _Part, Mesh]:
        """The glass, the frame and its beams. The foot follows the wall's top, which follows the ground."""
        foot = RADIUS - basement.wall_thickness
        angles = np.linspace(0.0, 2.0 * math.pi, RIM_SAMPLES + 1)
        tops = np.array(CityBasementGl.tops(basement, world,
                                            [(RADIUS * math.cos(a), RADIUS * math.sin(a)) for a in angles]))

        def point(x: float, z: float) -> Point:
            r = math.hypot(x, z)
            if r > foot:
                x, z, r = x * foot / r, z * foot / r, foot
            top = float(np.interp(math.atan2(z, x) % (2.0 * math.pi), angles, tops))
            return x, DEPTH + city_dome.height(r, foot) + (top - DEPTH) * (r / foot) ** FOOT_BLEND, z

        glass: List[Point] = []
        ribs: List[Point] = []
        drawn = set()
        for square in city_dome.squares(foot, basement.complete):
            corners = square.corners
            if square.glazed:
                glass += [point(*c) for c in corners]
            for k in range(4):
                a, b = sorted((corners[k], corners[(k + 1) % 4]))
                if (a, b) in drawn:
                    continue
                drawn.add((a, b))
                line = [point(a[0] + (b[0] - a[0]) * n / RIB_PARTS, a[1] + (b[1] - a[1]) * n / RIB_PARTS)
                        for n in range(RIB_PARTS + 1)]
                for start, end in zip(line, line[1:]):
                    ribs += [start, end]
        return (CityDomeGl._plain(glass, GL.GL_QUADS), CityDomeGl._plain(ribs, GL.GL_LINES),
                CityDomeGl._beams(ribs))

    @staticmethod
    def _beams(ribs: List[Point]) -> Mesh:
        """A flat strip along each piece of the frame."""
        ends = np.array(ribs).reshape(-1, 2, 3)
        start, end = ends[:, 0], ends[:, 1]
        along = end - start
        side = np.stack([-along[:, 2], np.zeros(len(along)), along[:, 0]], axis=1)
        side *= 0.5 * BEAM_WIDTH / np.maximum(np.linalg.norm(side, axis=1), 1.0e-9)[:, None]
        return Mesh(np.stack([start - side, end - side, end + side, start + side], axis=1).reshape(-1, 3))

    @staticmethod
    def _lamps(basement: CityBasement) -> _Part:
        pit = basement.pit
        positions: List[Point] = []
        colours: List[Tuple[int, int, int]] = []

        def box(x: float, z: float, half: float, low: float, high: float, colour: Tuple[int, int, int]) -> None:
            corners = ((x - half, z - half), (x + half, z - half), (x + half, z + half), (x - half, z + half))
            for k in range(4):
                (ax, az), (bx, bz) = corners[k], corners[(k + 1) % 4]
                positions.extend([(ax, low, az), (bx, low, bz), (bx, high, bz), (ax, high, az)])
                colours.extend([colour] * 4)
            positions.extend([(cx, high, cz) for cx, cz in corners])
            colours.extend([colour] * 4)

        for lamp_x, lamp_z in basement.lamps:
            x, z = lamp_x - pit.x, lamp_z - pit.z
            box(x, z, 0.15, 0.0, LAMP_HEIGHT, POLE)
            box(x, z, 0.6, LAMP_HEIGHT, LAMP_HEIGHT + 0.5, LAMP_HEAD)
        points, shades = np.array(positions), np.array(colours)
        return _Part(positions, Mesh(points, colours=shades), Mesh(points, colours=shades))

    @staticmethod
    def _turrets(basement: CityBasement, world: World) -> List[_Part]:
        """All the turrets as one mesh for each texture, lit once for all of them."""
        pit = basement.pit
        faces: Dict[Optional[str], Quads] = {}

        def add(texture: Optional[str], corners: List[Point], normal: Point) -> None:
            faces.setdefault(texture, Quads()).add(corners, normal=normal,
                                                   colour=(255, 255, 255) if texture else PLINTH,
                                                   uvs=CORNER_UV if texture else None)

        def turret(laser: Laser) -> None:
            x, z = laser.x - pit.x, laser.z - pit.z
            ground = world.ground_height(laser.x, laser.z) - pit.floor
            ahead, aside = (laser.cos, laser.sin), (laser.sin, -laser.cos)

            def box(half: float, low: float, high: float, textures: Sequence[Optional[str]]) -> None:
                """`textures`: of the front, the right, the back, the left and the top."""
                def at(s: float, o: float, y: float) -> Point:
                    return x + aside[0] * s + ahead[0] * o, y, z + aside[1] * s + ahead[1] * o

                sides = (((-1, 1), (1, 1), ahead), ((1, 1), (1, -1), aside),
                         ((1, -1), (-1, -1), (-ahead[0], -ahead[1])), ((-1, -1), (-1, 1), (-aside[0], -aside[1])))
                for texture, ((s0, o0), (s1, o1), normal) in zip(textures, sides):
                    add(texture, [at(s0 * half, o0 * half, low), at(s1 * half, o1 * half, low),
                                  at(s1 * half, o1 * half, high), at(s0 * half, o0 * half, high)],
                        (normal[0], 0.0, normal[1]))
                add(textures[4], [at(-half, half, high), at(half, half, high), at(half, -half, high),
                                  at(-half, -half, high)], (0.0, 1.0, 0.0))

            box(TURRET * 0.6, ground - 1.0, ground + PLINTH_HEIGHT, (None,) * 5)
            box(TURRET / 2.0, ground + PLINTH_HEIGHT, ground + PLINTH_HEIGHT + TURRET,
                (f'laser_front_{laser.look + 1}', 'laser_side', 'laser_back', 'laser_side', 'laser_top'))

        for laser in basement.lasers:
            turret(laser)
        return [_Part(quads.positions, quads.mesh(lit=True), quads.mesh(lit=True), texture)
                for texture, quads in faces.items()]
    # endregion
