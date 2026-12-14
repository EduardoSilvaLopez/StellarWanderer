"""The outposts and havens seen from beyond the near pass (MAX_DEPTH), where the detailed models are not drawn.
Every one has its surface complex (a haven's Docks) as a few flat boxes, only as far as COMPLEX_RANGE. A haven
also has its Vault's roof as a slab arched over the pit, as far as the ground is drawn, grey glass over a plan of
what lies under it, with its own colours whatever the sun. The pits of the smaller outposts have no far model.
Static meshes made once, drawn in the terrain's far pass (TerrainGl.draw's `far_extras`), placed on the ground as
its shader shows it there (TerrainGl.shown_height). Simple on purpose: a few thousand faces a haven, a few dozen an
outpost.
"""

from __future__ import annotations
import math
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

import numpy as np
from OpenGL import GL

from presentation.constants import MAX_DEPTH
from universe.artifacts.settlements.excavation import HAVEN_PATH, HAVEN_PATH_HALF, HAVEN_ROOF_RISE, STREET_HALF
from presentation.scene.planetary.terrain_gl import TerrainGl
from .city_basement_gl import CityBasementGl
from .city_dome_gl import CityDomeGl
from .excavation_gl import ExcavationGl
from .static_mesh import Mesh, Quads
from .outposts import Outposts

if TYPE_CHECKING:
    from universe.artifacts.settlements.outpost import Outpost
    from universe.artifacts.settlements.excavation import Excavation, Pit
    from universe.bodies.world import World
    from universe.artifacts.spaceships.ship import Ship
    from presentation.scene.surface_light import SurfaceLight

COMPLEX_RANGE = 2800.0  # m: the surface complex is drawn this far (the detailed ones end at MAX_DEPTH)
SLAB_CELLS = (200, 48)  # the slab's cells along and across the pit, each with the colour of what lies under it
LIFT = (3.0, 0.001, 60.0)  # m: the far ground is coarse, so what stands on it is lifted: a constant, a share of the
# distance, at most this much.
GLASS = np.array([150.0, 160.0, 178.0])  # the roof's glass: grey with a hint of blue
ARC_SHADE = 0.6  # how much darker the slab is at its sides than at its crest
END_WALL = (120, 120, 126)
GLASS_SHARE = 0.45  # how much of the slab's colour is the glass, the rest being what lies under it
PAVING = (115, 115, 120)
STREET = (65, 65, 70)
WALL_BUILDINGS = (105, 105, 110)
WALL_ZONE = 25.0  # m, from the walls, where the buildings carved into them stand
FREE_BUILDING = (150, 150, 155)
LAKE = (60, 90, 130)
LAWNS = ((70, 120, 55), (85, 130, 60), (60, 105, 50), (95, 135, 70))
CONCRETE = (165, 165, 165)
PAD = (70, 70, 74)
BUILDING = (205, 205, 210)
ANNEX = (225, 225, 228)
PAD_SIDE = 18.0  # m, the square that stands for a landing pad


class FarOutposts:
    """Draws the far models of the outposts and havens of a world."""

    _slabs: Dict[Pit, Mesh] = {}
    _plans: Dict[int, np.ndarray] = {}  # by the haven's size: the colour of each cell of the slab
    _complexes: Dict[int, Mesh] = {}  # by the outpost's size

    @staticmethod
    def draw(world: World, ship: Ship, light: SurfaceLight) -> None:
        """In the far pass, what the ground of `world` shows of its outposts. The near ones are drawn in detail by the
        near pass, over this."""
        if not world.outposts:
            return
        x, z = ship.position.x, ship.position.z
        ground: float = ship.navigation.ground_height_at(x, z)
        sun = np.array([light.sun.x, light.sun.y, light.sun.z])
        tint = np.array(light.tint, dtype=np.float64)
        GL.glEnable(GL.GL_DEPTH_TEST)
        for outpost in world.outposts.values():
            basement = outpost.city_basement
            if basement is not None:
                CityBasementGl.draw_far(
                    basement, world, lambda h, d: TerrainGl.shown_heights(world, h, d, ground), x, z, light)
            excavation = outpost.excavation
            if excavation is not None and excavation.haven:
                pit = excavation.pit
                offset = FarOutposts._offset(world, pit.floor, math.hypot(pit.x - x, pit.z - z), ground)
                if offset is not None:
                    matrix = ExcavationGl._matrix(excavation, x, z)
                    matrix[13] += offset
                    GL.glPushMatrix()
                    GL.glMultMatrixd(matrix)
                    FarOutposts._slab(excavation, world).draw()
                    GL.glPopMatrix()
            distance = math.hypot(outpost.longitude - x, outpost.latitude - z)
            if MAX_DEPTH - 20.0 < distance < COMPLEX_RANGE:
                offset = FarOutposts._offset(world, outpost.ground_height, distance, ground)
                if offset is not None:
                    matrix, local_sun = Outposts._frame(outpost, x, z, sun)
                    matrix[13] += offset
                    FarOutposts._place(FarOutposts._complex(outpost), matrix, local_sun, tint)
        for outpost in world.outposts.values():  # last: the glass of a dome shows what is behind it
            if outpost.city_basement is not None:
                CityDomeGl.draw_far(outpost.city_basement, world,
                                    lambda h, d: TerrainGl.shown_heights(world, h, d, ground), x, z, light)

    @staticmethod
    def _offset(world: World, height: float, distance: float, ground: float) -> Optional[float]:
        """How far above `height` what stands there is drawn, to meet the far ground as it is shown; None if it is
        gone."""
        shown = TerrainGl.shown_height(world, height, distance, ground)
        if shown is None:
            return None
        return shown - height + min(LIFT[0] + LIFT[1] * distance, LIFT[2])

    @staticmethod
    def _place(mesh: Mesh, matrix: List[float], local_sun: np.ndarray, tint: np.ndarray) -> None:
        mesh.light(local_sun, tint)
        GL.glPushMatrix()
        GL.glMultMatrixd(matrix)
        mesh.draw()
        GL.glPopMatrix()

    @staticmethod
    def _slab(excavation: Excavation, world: World) -> Mesh:
        """The roof over a pit's footprint, in the pit's frame, following the ground as the Vault's cap does, each cell
        coloured by the plan under it."""
        pit = excavation.pit
        if pit not in FarOutposts._slabs:
            length, half = 2.0 * pit.half_length, pit.half_width
            along = np.linspace(0.0, length, SLAB_CELLS[0] + 1)
            across = np.linspace(-half, half, SLAB_CELLS[1] + 1)
            grid_along, grid_across = np.meshgrid(along, across, indexing='ij')
            xs = pit.x - pit.cos * pit.half_length + pit.cos * grid_along - pit.sin * grid_across
            zs = pit.z - pit.sin * pit.half_length + pit.sin * grid_along + pit.cos * grid_across
            radius = (half ** 2 + HAVEN_ROOF_RISE ** 2) / (2.0 * HAVEN_ROOF_RISE)
            arc = np.sqrt(np.maximum(radius ** 2 - grid_across ** 2, 0.0)) - (radius - HAVEN_ROOF_RISE)
            heights = world.ground_lids(xs.ravel(), zs.ravel()).reshape(xs.shape) - pit.floor + arc
            grid = np.stack([grid_along, heights, grid_across], axis=-1)
            quads = np.stack([grid[:-1, :-1], grid[1:, :-1], grid[1:, 1:], grid[:-1, 1:]], axis=2).reshape(-1, 3)
            centres = -half + (np.arange(SLAB_CELLS[1]) + 0.5) * 2.0 * half / SLAB_CELLS[1]
            slope = 1.0 - ARC_SHADE * np.abs(centres) / radius  # the sides of the arc face away from the light
            plan = FarOutposts._plan(excavation, pit) * slope[None, :, None]
            colours = np.repeat(plan.reshape(-1, 3), 4, axis=0)
            ends = []  # the two ends, from the rim up to the roof, drawn from both sides
            for row in (0, -1):
                top, foot = grid[row, :], grid[row, :].copy()
                foot[:, 1] -= arc[row, :]
                for i in range(SLAB_CELLS[1]):
                    quad = [foot[i], foot[i + 1], top[i + 1], top[i]]
                    ends += quad + quad[::-1]
            quads = np.concatenate([quads, np.array(ends)])
            colours = np.concatenate([colours, np.tile(np.array(END_WALL, dtype=np.float64), (len(ends), 1))])
            FarOutposts._slabs[pit] = Mesh(quads, colours=colours)
        return FarOutposts._slabs[pit]

    @staticmethod
    def _plan(excavation: Excavation, pit: Pit) -> np.ndarray:
        """The colour of each cell of the slab: the glass over what lies under it, from the haven's layout."""
        if excavation.haven not in FarOutposts._plans:
            length, half = 2.0 * pit.half_length, pit.half_width
            along_centres = (np.arange(SLAB_CELLS[0]) + 0.5) * length / SLAB_CELLS[0]
            across_centres = -half + (np.arange(SLAB_CELLS[1]) + 0.5) * 2.0 * half / SLAB_CELLS[1]
            along, across = np.meshgrid(along_centres, across_centres, indexing='ij')
            under = np.empty(along.shape + (3,))
            under[:] = PAVING
            under[np.abs(across) > half - WALL_ZONE] = WALL_BUILDINGS
            layout = excavation.layout
            for ground in layout.ground:
                inside = (along >= ground.along0) & (along <= ground.along1) & (across >= ground.across0) \
                    & (across <= ground.across1)
                under[inside] = LAWNS[ground.colour % len(LAWNS)] if ground.lawn else PAVING
            for building in layout.buildings:
                inside = (along >= building.along0) & (along <= building.along1) & (across >= building.across0) \
                    & (across <= building.across1)
                under[inside] = FREE_BUILDING
            for lake in layout.lakes:
                under[((along - lake.along) / lake.half_along) ** 2 + ((across - lake.across) / lake.half_across) ** 2
                      < 1.0] = LAKE
            under[(np.abs(across) < STREET_HALF) | (np.abs(np.abs(across) - HAVEN_PATH) < HAVEN_PATH_HALF)] = STREET
            FarOutposts._plans[excavation.haven] = GLASS_SHARE * GLASS + (1.0 - GLASS_SHARE) * under
        return FarOutposts._plans[excavation.haven]

    @staticmethod
    def _complex(outpost: Outpost) -> Mesh:
        """The surface complex as boxes, in the outpost's frame: what it has of concrete, pads and buildings."""
        if outpost.size not in FarOutposts._complexes:
            quads = Quads()
            if outpost.has_pad:
                x0, x1, z0, z1 = outpost.concrete_box()
                FarOutposts._box(quads, x0, x1, z0, z1, 0.05, CONCRETE)
                half = PAD_SIDE / 2.0
                for pad_x, pad_z in outpost.pad_centres():
                    FarOutposts._box(quads, pad_x - half, pad_x + half, pad_z - half, pad_z + half, 0.1, PAD)
            if outpost.has_new_docks:
                side = outpost.BIG_PAD_SIDE / 2.0
                for big_x, big_z in outpost.big_pad_centres():
                    FarOutposts._box(quads, big_x - side, big_x + side, big_z - side, big_z + side, 0.1, PAD)
            for x0, x1, z0, z1, height in outpost.blocks():
                FarOutposts._box(quads, x0, x1, z0, z1, height, ANNEX if height > outpost.HEIGHT else BUILDING)
            FarOutposts._complexes[outpost.size] = quads.mesh(lit=True)
        return FarOutposts._complexes[outpost.size]

    @staticmethod
    def _box(quads: Quads, x0: float, x1: float, z0: float, z1: float, height: float,
             colour: Tuple[int, int, int]) -> None:
        """A box from the ground up to `height`: its top and four sides."""
        quads.add([(x0, height, z1), (x1, height, z1), (x1, height, z0), (x0, height, z0)], (0.0, 1.0, 0.0), colour)
        quads.add([(x0, 0.0, z1), (x1, 0.0, z1), (x1, height, z1), (x0, height, z1)], (0.0, 0.0, 1.0), colour)
        quads.add([(x1, 0.0, z0), (x0, 0.0, z0), (x0, height, z0), (x1, height, z0)], (0.0, 0.0, -1.0), colour)
        quads.add([(x0, 0.0, z0), (x0, 0.0, z1), (x0, height, z1), (x0, height, z0)], (-1.0, 0.0, 0.0), colour)
        quads.add([(x1, 0.0, z1), (x1, 0.0, z0), (x1, height, z0), (x1, height, z1)], (1.0, 0.0, 0.0), colour)
