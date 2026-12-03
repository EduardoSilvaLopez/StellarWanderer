"""The portal base of the fourth size, as triangles in the base's own frame (see portal_base_shape.py for the frame, the
baked light and the groups; the dimensions are in universe/artifacts/settlements/portal_base_solid.py).

The small ring, the hangar and the hub behind it are gone. What is left of the earlier sizes is the two middle rings
(now A and B, six numbers each) with their chamber between them, and behind them: the docking shaft, three times the
chamber, whose two sides have big openings like the hangar's mouth and through which a long octagonal pylon goes, with
rows of small circular pressure doors, for the very large ships that dock outside; then the hub, the eight lifts and
the large ring (C, eight numbers) with its own spin, and its eight engines as fairings on the ring's outer wall (under
the floor, taking "up" toward the axis), each with a round nozzle that looks at the star.

The fifth size (`make_twin_model`) keeps only the docking shaft and the large ring (now A), and puts a second large ring
(E) behind it, on one long hub.

The forms of all the sizes and the rules for the fifth are in common/design/portal_base_exterior.md."""

from __future__ import annotations
import math
import random
from typing import TYPE_CHECKING

from universe.artifacts.settlements.portal_base_solid import (
    DOCK_DOOR_RADIUS, DOCK_OPENING_DEPTH, DOCK_OPENING_HEIGHT, DOCK_OPENING_LENGTH, DOCK_PYLON_CUT, DOCK_PYLON_DOORS,
    BRIDGE_RISE, BRIDGE_SIZE, DOCK_PYLON_HALF_LENGTH, DOCK_PYLON_SIZE, LARGE_RING_THICKNESS, DOCK_SHAFT_CHAMFER,
    DOCK_SHAFT_DEPTH, DOCK_SHAFT_HEIGHT,
    DOCK_SHAFT_WIDTH, LARGE_ENGINE_AHEAD, LARGE_ENGINE_BASE_DEPTH, LARGE_ENGINE_BEHIND, LARGE_ENGINE_NOZZLE_AT,
    LARGE_ENGINE_PROFILE,
    LARGE_NOZZLE_LENGTH, LARGE_NOZZLE_RADIUS, LARGE_RING_RADIUS, LARGE_RING_WIDTH, LARGE_SPOKES, REFERENCE_RADIUS,
    CHAMBER_HEIGHT, CHAMBER_WIDTH, LARGE_HUB_LENGTH, LARGE_HUB_RADIUS, chamber_start, dock_shaft_start, large_centre_z,
    medium_centre_z, twin_centre_z,
)
from .portal_base_shape import (
    AMBIENT_DOOR, AMBIENT_INTERIOR, EMPTY_MESH, HULL_TILE, INTERIOR_TILE, LARGE, MIDDLE, THRUSTER_RADIUS, BaseModel,
    Builder, RingMeshes, Vector, build_chamber, build_hub, build_ring, make_model, oriented_box, thruster,
)

if TYPE_CHECKING:
    from universe.artifacts.settlements.portal_base import PortalBase

NOZZLE_FLARE = 10.0  # m of a large engine's nozzle that widens at the exit
PYLON_TILE = 80.0  # m along the pylon that its texture covers (the texture goes once round it, in eight faces)
DOCK_PLAIN_MARGIN = 14.0  # m of plain plating along the shaft beyond an opening, where the hull's marks stay away
DOOR_OFFSET = 0.3  # m, a pressure door stands off the pylon: nearer, it would flicker
BRIDGE_TILE = 40.0  # m along a bridge that its texture covers
BRIDGE_SEGMENTS = 24  # along a bridge, so that its arch is smooth


def make_base_model(base: PortalBase, sun_colour: tuple[int, int, int]) -> BaseModel:
    """The model of the base as it is now (its `stage`), for the 3D view and the scanner's picture alike."""
    if base.stage == 5:
        return make_twin_model(base.ring_radius, sun_colour, base.seed)
    if base.stage == 4:
        return make_grand_model(base.ring_radius, sun_colour, base.seed)
    return make_model(base.ring_radius, sun_colour, base.stage, base.seed)


def make_grand_model(radius: float, sun_colour: tuple[int, int, int] = (255, 255, 255), seed: int = 0) -> BaseModel:
    """The model of a base of the fourth size. The `radius` is the one the small ring had (it is not drawn any more,
    but the rings keep the places they had); the `seed` draws how the patterns of the windows are shuffled."""
    fixed = Builder(sun_colour)
    interior = Builder(sun_colour, AMBIENT_INTERIOR)
    pressure_doors = Builder(sun_colour, AMBIENT_DOOR)
    pylon = Builder(sun_colour)
    pylon_ends = Builder(sun_colour)
    plain = Builder(sun_colour)
    middle = RingMeshes(*(Builder(sun_colour) for _ in range(8)))
    large = RingMeshes(*(Builder(sun_colour) for _ in range(8)))

    chamber = (CHAMBER_WIDTH / 2.0, CHAMBER_HEIGHT / 2.0)
    shaft = (DOCK_SHAFT_WIDTH / 2.0, DOCK_SHAFT_HEIGHT / 2.0)
    build_ring(middle, MIDDLE, medium_centre_z(radius, 0), 'A', random.Random(f'{seed}:a'), [], (None, chamber))
    build_chamber(fixed, chamber_start(radius, 1), HULL_TILE)
    build_ring(middle, MIDDLE, medium_centre_z(radius, 1), 'B', random.Random(f'{seed}:b'), [], (chamber, shaft))
    _dock_shaft(fixed, plain, interior, pressure_doors, pylon, pylon_ends, dock_shaft_start(radius))
    centre_c = large_centre_z(radius)
    build_ring(large, LARGE, centre_c, 'C', random.Random(f'{seed}:c'), [], (shaft, None))  # no engines on the sides
    nozzles: list[Vector] = []
    exit_z = _large_engines(large.hull, centre_c, nozzles)

    back_z = centre_c + LARGE_RING_WIDTH / 2.0
    return BaseModel(
        radius=LARGE_RING_RADIUS, scale=radius / REFERENCE_RADIUS, medium=True,
        plume_scale=LARGE_NOZZLE_RADIUS / THRUSTER_RADIUS, back_z=back_z,
        spinning_hull=EMPTY_MESH, walls=EMPTY_MESH, medium_walls=middle.walls.build(),
        medium_panes=middle.panes.build(), side_plating=EMPTY_MESH, medium_side_plating=middle.side_plating.build(),
        spokes=EMPTY_MESH, medium_hull=middle.hull.build(), medium_spokes=middle.spokes.build(),
        medium_sides=middle.sides.build(), sides=EMPTY_MESH, fixed_hull=fixed.build(), hangar=EMPTY_MESH,
        interior=interior.build(), doors=EMPTY_MESH, spinning_marks=EMPTY_MESH, medium_marks=middle.marks.build(),
        fixed_marks=EMPTY_MESH, nozzles=nozzles, bounding_radius=math.hypot(LARGE_RING_RADIUS, back_z),
        plume_start_z=exit_z,
        large_hull=large.hull.build(), large_walls=large.walls.build(), large_spokes=large.spokes.build(),
        large_sides=large.sides.build(), large_side_plating=large.side_plating.build(),
        large_panes=large.panes.build(), large_marks=large.marks.build(),
        pressure_doors=pressure_doors.build(), pylon=pylon.build(), pylon_ends=pylon_ends.build(),
        plain_plating=plain.build(), medium_hub=middle.hub.build(),
        large_hub=large.hub.build(), plumes_on='large')


def make_twin_model(radius: float, sun_colour: tuple[int, int, int] = (255, 255, 255), seed: int = 0) -> BaseModel:
    """The model of a base of the fifth size: the docking shaft of the fourth, where it was, then its large ring (now A,
    with the engines) and a second large ring (E) behind it, on one long hub that turns with them, their lifts in line.
    `radius` and `seed` as for the fourth size."""
    fixed = Builder(sun_colour)
    interior = Builder(sun_colour, AMBIENT_INTERIOR)
    pressure_doors = Builder(sun_colour, AMBIENT_DOOR)
    pylon = Builder(sun_colour)
    pylon_ends = Builder(sun_colour)
    plain = Builder(sun_colour)
    large = RingMeshes(*(Builder(sun_colour) for _ in range(8)))
    front_z, back_z = twin_centre_z(radius, 0), twin_centre_z(radius, 1)
    shaft_start = dock_shaft_start(radius)
    _dock_shaft(fixed, plain, interior, pressure_doors, pylon, pylon_ends, shaft_start)
    build_hub(large, LARGE_HUB_RADIUS, shaft_start + DOCK_SHAFT_DEPTH, back_z + LARGE_HUB_LENGTH / 2.0,
              random.Random(f'{seed}:hub'), ((DOCK_SHAFT_WIDTH / 2.0, DOCK_SHAFT_HEIGHT / 2.0), None))
    build_ring(large, LARGE, front_z, 'A', random.Random(f'{seed}:a'), [], with_hub=False)
    build_ring(large, LARGE, back_z, 'E', random.Random(f'{seed}:e'), [], with_hub=False)
    nozzles: list[Vector] = []
    exit_z = _large_engines(large.hull, front_z, nozzles)
    bridges = Builder(sun_colour)
    _bridges(bridges, front_z + LARGE_RING_WIDTH / 2.0, back_z - LARGE_RING_WIDTH / 2.0)

    end_z = back_z + LARGE_RING_WIDTH / 2.0
    return BaseModel(
        radius=LARGE_RING_RADIUS, scale=radius / REFERENCE_RADIUS, medium=True,
        plume_scale=LARGE_NOZZLE_RADIUS / THRUSTER_RADIUS, back_z=end_z,
        spinning_hull=EMPTY_MESH, walls=EMPTY_MESH, medium_walls=EMPTY_MESH, medium_panes=EMPTY_MESH,
        side_plating=EMPTY_MESH, medium_side_plating=EMPTY_MESH, spokes=EMPTY_MESH, medium_hull=EMPTY_MESH,
        medium_spokes=EMPTY_MESH, medium_sides=EMPTY_MESH, sides=EMPTY_MESH, fixed_hull=fixed.build(),
        hangar=EMPTY_MESH,
        interior=interior.build(), doors=EMPTY_MESH, spinning_marks=EMPTY_MESH, medium_marks=EMPTY_MESH,
        fixed_marks=EMPTY_MESH, nozzles=nozzles, bounding_radius=math.hypot(LARGE_RING_RADIUS, end_z),
        plume_start_z=exit_z,
        large_hull=large.hull.build(), large_walls=large.walls.build(), large_spokes=large.spokes.build(),
        large_sides=large.sides.build(), large_side_plating=large.side_plating.build(),
        large_panes=large.panes.build(), large_marks=large.marks.build(), large_hub=large.hub.build(),
        pressure_doors=pressure_doors.build(), pylon=pylon.build(), pylon_ends=pylon_ends.build(),
        plain_plating=plain.build(), bridges=bridges.build(), plumes_on='large')


def _bridges(builder: Builder, start: float, end: float) -> None:
    """The bridges between the two rings of the fifth size, from the back side of the front ring (z = `start`) to the
    front side of the back one, one at the angle of each lift: square beams that arch toward the axis (see
    `BRIDGE_RISE`). Their texture goes once round them, a quarter for each face: a side, the top (toward the axis), the
    other side and the bottom; the sides, as the spin's gravity makes them, have the windows."""
    half = BRIDGE_SIZE / 2.0
    end_radius = LARGE_RING_RADIUS - LARGE_RING_THICKNESS / 2.0  # level with the middle of the rings
    span = end - start
    steps = BRIDGE_SEGMENTS
    for lift in range(LARGE_SPOKES):
        angle = lift * math.tau / LARGE_SPOKES
        radial = (math.cos(angle), math.sin(angle))
        tangent = (-radial[1], radial[0])
        sections: list[list[Vector]] = []
        lengths: list[float] = []
        for index in range(steps + 1):
            t = index / steps
            radius = end_radius - BRIDGE_RISE * 4.0 * t * (1.0 - t)
            slope = -BRIDGE_RISE * 4.0 * (1.0 - 2.0 * t) / span  # d(radius)/dz
            norm = math.hypot(1.0, slope)
            up = (-1.0 / norm, slope / norm)  # across the beam toward the axis, in the plane of (radial, z)
            z = start + t * span
            corners = []
            for across, height in ((half, half), (half, -half), (-half, -half), (-half, half)):
                r = radius + height * up[0]
                corners.append((r * radial[0] + across * tangent[0], r * radial[1] + across * tangent[1],
                                z + height * up[1]))
            sections.append(corners)
            lengths.append(0.0 if index == 0 else lengths[-1] + span / steps * norm)
        # the faces, in the order of the texture: side (+tangent), top, side (-tangent), bottom
        faces = ((1, 0), (0, 3), (3, 2), (2, 1))
        for face, (first, second) in enumerate(faces):
            u0, u1 = face / 4.0, (face + 1) / 4.0
            for index in range(steps):
                a, b = sections[index], sections[index + 1]
                points = [a[first], b[first], b[second], a[second]]
                middle = [(a[first][k] + a[second][k] + b[first][k] + b[second][k]) / 4.0 for k in range(3)]
                centre = [sum(corner[k] for corner in a + b) / 8.0 for k in range(3)]
                normal = [middle[k] - centre[k] for k in range(3)]
                scale = math.sqrt(sum(value * value for value in normal))
                v0, v1 = lengths[index] / BRIDGE_TILE, lengths[index + 1] / BRIDGE_TILE
                builder.quad(points, [(u0, v0), (u0, v1), (u1, v1), (u1, v0)],
                             (normal[0] / scale, normal[1] / scale, normal[2] / scale))


def _dock_shaft(fixed: Builder, plain: Builder, interior: Builder, doors: Builder, pylon: Builder, ends: Builder,
                start: float) -> None:
    """The docking shaft from z = `start`: an octagonal prism whose two sides at the x axis have a big opening each,
    over a hollow (the interior of a hangar, dark, with the lamps of its texture), and with the pylon through its
    middle. The plating is the hull's, except round the openings (`DOCK_PLAIN_MARGIN` m beyond them along the shaft:
    the sides they are in and the corners by them), where it is `plain`, because the hull's yellow and black marks do
    not go by the entrance of a hangar."""
    end = start + DOCK_SHAFT_DEPTH
    middle = (start + end) / 2.0
    half_w, half_h = DOCK_SHAFT_WIDTH / 2.0, DOCK_SHAFT_HEIGHT / 2.0
    flat = half_h - DOCK_SHAFT_CHAMFER  # half of the height of the flat side
    open_h, open_z = DOCK_OPENING_HEIGHT / 2.0, DOCK_OPENING_LENGTH / 2.0
    near = (middle - open_z - DOCK_PLAIN_MARGIN, middle + open_z + DOCK_PLAIN_MARGIN)  # where the plating is plain
    for first, last, builder in ((start, near[0], fixed), (near[0], near[1], plain), (near[1], end, fixed)):
        build_chamber(builder, first, HULL_TILE, DOCK_SHAFT_WIDTH, DOCK_SHAFT_HEIGHT, last - first,
                      DOCK_SHAFT_CHAMFER, skip_sides=True, cap=first == start, flats=fixed)
    axes = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
    for sign in (-1.0, 1.0):
        x = sign * half_w
        for y0, y1, z0, z1 in ((open_h, flat, start, end), (-flat, -open_h, start, end),
                               (-open_h, open_h, start, middle - open_z), (-open_h, open_h, middle + open_z, end)):
            for first, last, builder in ((z0, min(z1, near[0]), fixed), (max(z0, near[0]), min(z1, near[1]), plain),
                                         (max(z0, near[1]), z1, fixed)):
                if last <= first:
                    continue
                points = [(x, y0, first), (x, y1, first), (x, y1, last), (x, y0, last)]  # round the opening
                builder.quad(points, [(z / HULL_TILE, y / HULL_TILE) for _, y, z in points], (sign, 0.0, 0.0))
        deep = sorted((x - sign * DOCK_OPENING_DEPTH, x))
        oriented_box(interior, axes, ((deep[0], deep[1]), (-open_h, open_h), (middle - open_z, middle + open_z)),
                     INTERIOR_TILE, skip=(1,) if sign > 0.0 else (0,))
    _pylon(pylon, ends, doors, middle)


def _octagon(half: float, cut: float) -> list[tuple[float, float]]:
    """The corners of an octagon of this half width, each corner cut by `cut`, in order."""
    return [(half, half - cut), (half - cut, half), (-half + cut, half), (-half, half - cut),
            (-half, -half + cut), (-half + cut, -half), (half - cut, -half), (half, -half + cut)]


def _pylon(builder: Builder, ends: Builder, doors: Builder, centre_z: float) -> None:
    """The pylon: an octagonal beam along the y axis through the shaft at z = `centre_z`, closed at both ends
    (`ends`), with a row of `DOCK_PYLON_DOORS` pressure doors on each of its two flat faces that look along the axis,
    on each side of the shaft, at regular distances between the shaft's side and the end."""
    half = DOCK_PYLON_SIZE / 2.0
    length = DOCK_PYLON_HALF_LENGTH
    corners = _octagon(half, DOCK_PYLON_CUT)
    for index, (x0, z0) in enumerate(corners):  # each face has its eighth of the texture
        x1, z1 = corners[(index + 1) % len(corners)]
        normal = (z1 - z0, 0.0, -(x1 - x0))
        scale = math.hypot(normal[0], normal[2])
        u0, u1 = index / 8.0, (index + 1) / 8.0
        builder.quad([(x0, -length, centre_z + z0), (x0, length, centre_z + z0), (x1, length, centre_z + z1),
                      (x1, -length, centre_z + z1)],
                     [(u0, -length / PYLON_TILE), (u0, length / PYLON_TILE), (u1, length / PYLON_TILE),
                      (u1, -length / PYLON_TILE)], (normal[0] / scale, 0.0, normal[2] / scale))
    for end in (-length, length):  # the ends: the flag, with its top toward the star, as seen from outside
        mirror = -1.0 if end > 0.0 else 1.0
        ends.polygon([(x, end, centre_z + z) for x, z in corners],
                     [((mirror * x + half) / (2.0 * half), (z + half) / (2.0 * half)) for x, z in corners],
                     (0.0, math.copysign(1.0, end), 0.0))
    shaft_side = DOCK_SHAFT_HEIGHT / 2.0
    r = DOCK_DOOR_RADIUS
    for side in (-1.0, 1.0):  # the two ends of the pylon
        for number in range(1, DOCK_PYLON_DOORS + 1):
            y = side * (shaft_side + (length - shaft_side) * number / (DOCK_PYLON_DOORS + 1))
            for face in (-1.0, 1.0):  # the face that looks at the star, and the one that looks away from it
                z = centre_z + face * (half + DOOR_OFFSET)
                doors.quad([(-r, y - r, z), (r, y - r, z), (r, y + r, z), (-r, y + r, z)],
                           [(0.0, 1.0), (1.0, 1.0), (1.0, 0.0), (0.0, 0.0)], (0.0, 0.0, face))


def _large_engines(builder: Builder, centre_z: float, nozzles: list[Vector]) -> float:
    """The eight engines of the large ring, between its lifts: each a fairing on the ring's outer wall (under the
    floor), whose profile is `LARGE_ENGINE_PROFILE`, going from inside the ring's width to a little in front of its
    side that looks at the star, where its end has the round nozzle that goes on toward the star. Adds the start of each
    plume to `nozzles` and returns the z of the nozzles' exits."""
    front = centre_z - LARGE_RING_WIDTH / 2.0
    behind, ahead = front + LARGE_ENGINE_BEHIND, front - LARGE_ENGINE_AHEAD
    exit_z = ahead - LARGE_NOZZLE_LENGTH
    middle = (LARGE_ENGINE_PROFILE[0][0] + LARGE_ENGINE_PROFILE[-1][0]) / 2.0
    for step in range(LARGE_SPOKES):
        angle = (step + 0.5) * math.tau / LARGE_SPOKES
        radial, tangent = (math.cos(angle), math.sin(angle)), (-math.sin(angle), math.cos(angle))

        def place(along: float, out: float) -> tuple[float, float]:
            radius = LARGE_RING_RADIUS - LARGE_ENGINE_BASE_DEPTH + out
            return (radius * radial[0] + (along - middle) * tangent[0],
                    radius * radial[1] + (along - middle) * tangent[1])

        points = [place(along, out) for along, out in LARGE_ENGINE_PROFILE]
        centroid = (sum(x for x, _ in points) / len(points), sum(y for _, y in points) / len(points))
        run = 0.0
        for index in range(len(points) - 1):  # the sloping and the flat faces, not the base on the ring
            (x0, y0), (x1, y1) = points[index], points[index + 1]
            length = math.hypot(x1 - x0, y1 - y0)
            normal = (y1 - y0, -(x1 - x0))
            if normal[0] * ((x0 + x1) / 2.0 - centroid[0]) + normal[1] * ((y0 + y1) / 2.0 - centroid[1]) < 0.0:
                normal = (-normal[0], -normal[1])
            scale = math.hypot(*normal)
            builder.quad([(x0, y0, behind), (x0, y0, ahead), (x1, y1, ahead), (x1, y1, behind)],
                         [(run / HULL_TILE, behind / HULL_TILE), (run / HULL_TILE, ahead / HULL_TILE),
                          ((run + length) / HULL_TILE, ahead / HULL_TILE),
                          ((run + length) / HULL_TILE, behind / HULL_TILE)],
                         (normal[0] / scale, normal[1] / scale, 0.0))
            run += length
        for z, normal_z in ((ahead, -1.0), (behind, 1.0)):
            builder.polygon([(x, y, z) for x, y in points], [(x / HULL_TILE, y / HULL_TILE) for x, y in points],
                            (0.0, 0.0, normal_z))
        centre = place(*LARGE_ENGINE_NOZZLE_AT)
        thruster(builder, centre, ahead, exit_z, LARGE_NOZZLE_RADIUS, NOZZLE_FLARE)
        nozzles.append((centre[0], centre[1], exit_z))
    return exit_z
