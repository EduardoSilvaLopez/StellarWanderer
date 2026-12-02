"""What a ship cannot fly through in a portal base: the ring, the hub, the spokes, the thrusters and the hangar, whose
docking place is hollow and closed at its back by the door. The base is described by a signed distance (negative inside
a solid) in its own frame (see presentation/scene/artificial/portal_base_shape.py, whose dimensions these are, scaled by
the ring's radius over `REFERENCE_RADIUS`). How a hull is kept out of a solid is in universe/artifacts/solid.py.

A base that has grown to the medium size (`PortalBase.MEDIUM_FROM_SIZE`) has a second, much larger ring behind the first:
the closed chamber that does not spin, then the medium hub, its six spokes and the ring, with the thrusters that hold
the whole base in place (the small ring has none then). From the third size (`PortalBase.THIRD_RING_FROM_SIZE`) a
third ring follows, equal to the second, after a chamber and a hub equal to the ones before it; it has no thrusters of
its own (its exhaust would hit the ring in front of it). The medium dimensions are fixed, whatever the small ring's
radius; the shape module draws them from here. From the fifth size the two large rings, with all that turns with them,
are one solid cylinder that ships keep out of; only the docking shaft in front of them keeps its shape, as ships dock
in it."""

from __future__ import annotations
import math

from universe.artifacts.solid import Solid, Vec, box_distance, hull_radius

REFERENCE_RADIUS = 100.0  # m, the outer radius of the ring that the dimensions below are for
FLOOR_RADIUS_FRACTION = 0.98  # of a ring's outer radius: its floor, inside the shielding (2 m at 100 m)

RING_THICKNESS = 10.0
RING_WIDTH = 15.0
HUB_RADIUS = 9.0
HUB_LENGTH = 8.0
SPOKE_SIZE = 2.5
SPOKES = 4  # the lifts of the small ring
HANGAR_WIDTH = 12.0
HANGAR_HEIGHT = 10.0
HANGAR_CHAMFER = 1.0
MOUTH_DEPTH = 48.0  # from the ring's centre to the mouth
MOUTH_WIDTH = 10.0
MOUTH_HEIGHT = 8.0
DOCKING_DEPTH = 19.0
THRUSTER_RADIUS = 3.0 * 1.25  # at its flared exit
THRUSTER_LENGTH = 10.0

# The medium ring, in metres (three times the reference small ring, whatever the small ring's own radius).
MEDIUM_RING_RADIUS = 300.0
MEDIUM_RING_THICKNESS = 30.0
MEDIUM_RING_WIDTH = 45.0
MEDIUM_HUB_RADIUS = 27.0
MEDIUM_HUB_LENGTH = 24.0
MEDIUM_SPOKE_SIZE = 5.0  # the lifts of a middle ring are twice as thick as the reference small ring's, not three times
MEDIUM_SPOKES = 6
MEDIUM_THRUSTER_RADIUS = 9.0  # the radius of the housing; its flared exit is 1.25 times that
MEDIUM_THRUSTER_LENGTH = 30.0
CHAMBER_WIDTH = 36.0
CHAMBER_HEIGHT = 30.0
CHAMBER_DEPTH = 132.0
CHAMBER_CHAMFER = 3.0


MIDDLE_PITCH = CHAMBER_DEPTH + MEDIUM_HUB_LENGTH  # m between the mid-planes of two middle rings

# The fourth size: the small ring, the hangar and its hub are gone, the two middle rings stay, and behind them a
# docking shaft three times the chamber, then a ring three times the middle one with its own spin, eight lifts twice as
# thick as the middle ones and eight engines on its outer wall. All in metres.
LARGE_RING_RADIUS = 900.0
LARGE_RING_THICKNESS = 90.0
LARGE_RING_WIDTH = 135.0
LARGE_HUB_RADIUS = 81.0
LARGE_HUB_LENGTH = 72.0
LARGE_SPOKES = 8
LARGE_SPOKE_SIZE = 10.0
# An engine is a fairing on the ring's outer wall (below the floor, with "up" toward the axis), as in the user's
# sketch: a trapezoid in the plane across the ring, (t along the wall, u out of it), in metres, extruded along the axis,
# with the round nozzle at its front end.
LARGE_ENGINE_PROFILE = ((0.0, 0.0), (27.0, 30.0), (70.0, 30.0), (117.0, 0.0))
LARGE_ENGINE_NOZZLE_AT = (56.0, 11.0)  # the nozzle's axis in the same plane: it touches the ring's wall
LARGE_ENGINE_BEHIND = 89.0  # how far the fairing goes from the ring's front side into the ring's width
LARGE_ENGINE_AHEAD = 1.0  # and how far it stands out in front of it: it is flush, only the nozzle goes beyond
LARGE_NOZZLE_RADIUS = 12.5
LARGE_NOZZLE_LENGTH = 45.0
LARGE_ENGINE_BASE_DEPTH = 2.0  # m, a fairing's base is set into the ring's wall (the wall is round, the base is flat)
DOCK_SHAFT_WIDTH = 108.0  # three times the chamber
DOCK_SHAFT_HEIGHT = 90.0
DOCK_SHAFT_DEPTH = 396.0
DOCK_SHAFT_CHAMFER = 22.5  # deep cuts, as in the user's sketch: the octagon is nearly regular
DOCK_OPENING_LENGTH = 240.0  # the two big openings on the sides, like the hangar's mouth
DOCK_OPENING_HEIGHT = 38.0  # inside the flat side, which is 45 m tall
DOCK_OPENING_DEPTH = 32.0
# The pylon: a long octagonal beam through the shaft's middle, along the y axis, as long as the lifts of the middle
# rings. The very large ships dock alongside it, at its pressure doors, in a row on each of its two flat faces that look
# along the axis, on each side of the shaft.
DOCK_PYLON_SIZE = 24.0  # across
DOCK_PYLON_CUT = 7.0  # a regular octagon
DOCK_PYLON_HALF_LENGTH = 270.0  # from the shaft's axis to either end
DOCK_PYLON_DOORS = 3  # in each row, at regular distances from the shaft's side to the end
DOCK_DOOR_RADIUS = 1.0  # the circular pressure door: 2 m wide
# The fifth size: the docking shaft, then two large rings on one long hub, turning together.
TWIN_GAP = 3.0  # the empty space between the two rings, in ring widths
# The bridges between the two rings, one at each lift: arches, as the spin's gravity pulls them outward, so their
# middle is nearer the axis than their ends, which meet the rings halfway between their ceiling and their outer wall.
BRIDGE_SIZE = 10.0  # m, square, about as thick as the lifts
BRIDGE_RISE = 40.0  # m, how much nearer the axis the middle of a bridge is than its ends
# What ships keep out of round the two rings: their outer wall and the engines' fairings on it.
TWIN_CYLINDER_RADIUS = LARGE_RING_RADIUS - LARGE_ENGINE_BASE_DEPTH + max(out for _, out in LARGE_ENGINE_PROFILE)


def chamber_start(radius: float, ring: int = 0) -> float:
    """The z where the chamber before the middle ring number `ring` (0 the second ring of the base, 1 the third)
    starts, for a small ring of this outer radius: behind the small hub, or behind the hub of the middle ring before."""
    return HUB_LENGTH * radius / REFERENCE_RADIUS / 2.0 + ring * MIDDLE_PITCH


def medium_centre_z(radius: float, ring: int = 0) -> float:
    """The z of the mid-plane of the middle ring number `ring`: its chamber and half its hub after the start."""
    return chamber_start(radius, ring) + CHAMBER_DEPTH + MEDIUM_HUB_LENGTH / 2.0


def dock_shaft_start(radius: float) -> float:
    """The z where the docking shaft of the fourth size starts: behind the hub of the second middle ring."""
    return medium_centre_z(radius, 1) + MEDIUM_HUB_LENGTH / 2.0


def large_centre_z(radius: float) -> float:
    """The z of the mid-plane of the large ring of the fourth size: the docking shaft and half the large hub after the
    start of the shaft."""
    return dock_shaft_start(radius) + DOCK_SHAFT_DEPTH + LARGE_HUB_LENGTH / 2.0


def twin_centre_z(radius: float, ring: int) -> float:
    """The z of the mid-plane of the large ring number `ring` of the fifth size (0 the front one, A, 1 the back one, E).
    A is the large ring of the fourth size, where it was, behind the docking shaft; E stands `TWIN_GAP` ring widths of
    empty space behind it."""
    return large_centre_z(radius) + ring * (TWIN_GAP + 1.0) * LARGE_RING_WIDTH


def medium_extent(radius: float, rings: int = 2) -> float:
    """m from the small ring's centre to the farthest point of the last of a base of `rings` rings (a sphere round the
    centre holds them all)."""
    return math.hypot(MEDIUM_RING_RADIUS, medium_centre_z(radius, rings - 2) + MEDIUM_RING_WIDTH / 2.0)


class PortalBaseSolid(Solid):
    """The solid parts of the portal base of this small ring's outer radius (m), with `rings` rings (1 to 3)."""

    def __init__(self, radius: float, rings: int = 1) -> None:
        self.radius: float = radius
        self.rings: int = rings
        self._a: float = radius / REFERENCE_RADIUS

    def reach(self, half_sizes: Vec) -> float:
        """m from the ring's centre, beyond which nothing of the base is solid for a hull of these half sizes."""
        extent = max(self.radius, medium_extent(self.radius, self.rings)) if self.rings > 1 else self.radius
        return 1.05 * extent + hull_radius(half_sizes)

    def distance(self, x: float, y: float, z: float) -> float:
        """The signed distance from the point to the nearest solid (negative inside), in the base's frame: z along the
        ring's axis, the star toward -z."""
        a = self._a
        radius = self.radius
        inner = radius - RING_THICKNESS * a
        hub_half = HUB_LENGTH * a / 2.0
        ring_distance = math.hypot(x, y)
        ax, ay = abs(x), abs(y)

        ring = _extruded(max(ring_distance - radius, inner - ring_distance), z, 0.0, RING_WIDTH * a / 2.0)
        hub = _extruded(ring_distance - HUB_RADIUS * a, z, 0.0, hub_half)
        spoke_start, spoke_end = HUB_RADIUS * a - 0.5, inner + 0.5
        spoke_centre, spoke_half = (spoke_start + spoke_end) / 2.0, (spoke_end - spoke_start) / 2.0
        size = SPOKE_SIZE * a / 2.0
        spokes = min(box_distance(ax, ay, z, spoke_centre, 0.0, 0.0, spoke_half, size, size),
                     box_distance(ay, ax, z, spoke_centre, 0.0, 0.0, spoke_half, size, size))
        thruster_centre = (radius - RING_THICKNESS * a / 2.0) * math.sqrt(0.5)
        thrusters = _extruded(math.hypot(ax - thruster_centre, ay - thruster_centre) - THRUSTER_RADIUS * a, z,
                              -RING_WIDTH * a / 2.0 - THRUSTER_LENGTH * a / 2.0, THRUSTER_LENGTH * a / 2.0)
        if self.rings > 1:
            nearest = min(ring, hub, spokes, self._hangar(x, y, z), self._middle(x, y, z, 0))
            return min(nearest, self._middle(x, y, z, 1)) if self.rings > 2 else nearest
        return min(ring, hub, spokes, thrusters, self._hangar(x, y, z))

    def _middle(self, x: float, y: float, z: float, number: int) -> float:
        """A middle ring: the chamber before it, then its hub, spokes and ring, and, for the first, the thrusters."""
        centre_z = medium_centre_z(self.radius, number)
        start = chamber_start(self.radius, number)
        half_w, half_h = CHAMBER_WIDTH / 2.0, CHAMBER_HEIGHT / 2.0
        ax, ay = abs(x), abs(y)
        section = max(ax - half_w, ay - half_h, (ax + ay - (half_w + half_h - CHAMBER_CHAMFER)) * math.sqrt(0.5))
        chamber = _extruded(section, z, start + CHAMBER_DEPTH / 2.0, CHAMBER_DEPTH / 2.0)

        ring_distance = math.hypot(x, y)
        inner = MEDIUM_RING_RADIUS - MEDIUM_RING_THICKNESS
        ring = _extruded(max(ring_distance - MEDIUM_RING_RADIUS, inner - ring_distance), z, centre_z,
                         MEDIUM_RING_WIDTH / 2.0)
        hub = _extruded(ring_distance - MEDIUM_HUB_RADIUS, z, centre_z, MEDIUM_HUB_LENGTH / 2.0)

        step = math.tau / MEDIUM_SPOKES
        angle = math.atan2(y, x)
        turn = round(angle / step) * step  # the spoke nearest to the point, whose axis the point is put on
        along = x * math.cos(turn) + y * math.sin(turn)
        across = -x * math.sin(turn) + y * math.cos(turn)
        spoke_start, spoke_end = MEDIUM_HUB_RADIUS - 1.5, inner + 1.5
        size = MEDIUM_SPOKE_SIZE / 2.0
        spoke = box_distance(along, across, z, (spoke_start + spoke_end) / 2.0, 0.0, centre_z,
                             (spoke_end - spoke_start) / 2.0, size, size)

        if number:
            return min(chamber, ring, hub, spoke)
        thruster_angle = round((angle - step / 2.0) / step) * step + step / 2.0  # between the spokes
        thruster_radius = MEDIUM_RING_RADIUS - MEDIUM_RING_THICKNESS / 2.0
        thruster_z = centre_z - MEDIUM_RING_WIDTH / 2.0 - MEDIUM_THRUSTER_LENGTH / 2.0
        thruster = _extruded(math.hypot(x - thruster_radius * math.cos(thruster_angle),
                                        y - thruster_radius * math.sin(thruster_angle))
                             - MEDIUM_THRUSTER_RADIUS * 1.25, z, thruster_z, MEDIUM_THRUSTER_LENGTH / 2.0)
        return min(chamber, ring, hub, spoke, thruster)

    def _hangar(self, x: float, y: float, z: float) -> float:
        """The hangar: an octagonal prism with the docking place cut out of it, open at the mouth."""
        a = self._a
        half_w, half_h = HANGAR_WIDTH * a / 2.0, HANGAR_HEIGHT * a / 2.0
        mouth_z = -MOUTH_DEPTH * a
        hub_front = -HUB_LENGTH * a / 2.0
        ax, ay = abs(x), abs(y)
        section = max(ax - half_w, ay - half_h, (ax + ay - (half_w + half_h - HANGAR_CHAMFER * a)) * math.sqrt(0.5))
        prism = _extruded(section, z, (mouth_z + hub_front) / 2.0, (hub_front - mouth_z) / 2.0)
        open_end = mouth_z - 2.0 * self.radius  # the cavity goes on far out of the mouth, so that it has no lid there
        back = mouth_z + DOCKING_DEPTH * a
        cavity = box_distance(x, y, z, 0.0, 0.0, (open_end + back) / 2.0, MOUTH_WIDTH * a / 2.0, MOUTH_HEIGHT * a / 2.0,
                              (back - open_end) / 2.0)
        return max(prism, -cavity)


def grand_extent(radius: float) -> float:
    """m from the centre of the small ring's place to the farthest point of the base of the fourth size."""
    return math.hypot(LARGE_RING_RADIUS, large_centre_z(radius) + LARGE_RING_WIDTH / 2.0)


def dock_cavity_contains(radius: float, x: float, y: float, z: float) -> bool:
    """Whether the point (in the base's frame) is inside one of the two hollows of the docking shaft of the fourth size,
    the hangar-like openings on its sides: where a ship docks there."""
    middle = dock_shaft_start(radius) + DOCK_SHAFT_DEPTH / 2.0
    return (abs(y) < DOCK_OPENING_HEIGHT / 2.0 and abs(z - middle) < DOCK_OPENING_LENGTH / 2.0
            and DOCK_SHAFT_WIDTH / 2.0 - DOCK_OPENING_DEPTH < abs(x) < DOCK_SHAFT_WIDTH / 2.0)


def _octagon_section(ax: float, ay: float, half_w: float, half_h: float, cut: float) -> float:
    """The signed distance (negative inside) to an octagon of these half sizes with its corners cut, at |x|, |y|."""
    return max(ax - half_w, ay - half_h, (ax + ay - (half_w + half_h - cut)) * math.sqrt(0.5))


def _ring_with_hub(x: float, y: float, z: float, centre_z: float, radius: float, thickness: float, width: float,
                   hub_radius: float, hub_length: float, lifts: int, lift_size: float) -> float:
    """The signed distance to a ring, its hub and its lifts, centred at z = `centre_z`."""
    ring_distance = math.hypot(x, y)
    inner = radius - thickness
    ring = _extruded(max(ring_distance - radius, inner - ring_distance), z, centre_z, width / 2.0)
    hub = _extruded(ring_distance - hub_radius, z, centre_z, hub_length / 2.0)
    step = math.tau / lifts
    turn = round(math.atan2(y, x) / step) * step  # the lift nearest to the point, whose axis the point is put on
    along = x * math.cos(turn) + y * math.sin(turn)
    across = -x * math.sin(turn) + y * math.cos(turn)
    start, end = hub_radius - 1.5, inner + 1.5
    lift = box_distance(along, across, z, (start + end) / 2.0, 0.0, centre_z, (end - start) / 2.0, lift_size / 2.0,
                        lift_size / 2.0)
    return min(ring, hub, lift)


class GrandPortalBaseSolid(Solid):
    """The solid parts of the portal base of the fourth size (see presentation/scene/artificial/portal_base_grand.py for
    the shape): the two middle rings and the chamber between them, the docking shaft with the hollows of its openings
    and the pylon through it, the large ring with its hub and lifts, and its eight engines. `radius` is the one that the
    small ring had, which still fixes where the rings are."""

    def __init__(self, radius: float) -> None:
        self.radius: float = radius

    def reach(self, half_sizes: Vec) -> float:
        return 1.05 * grand_extent(self.radius) + hull_radius(half_sizes)

    def distance(self, x: float, y: float, z: float) -> float:
        radius = self.radius
        middle_ring = (MEDIUM_RING_RADIUS, MEDIUM_RING_THICKNESS, MEDIUM_RING_WIDTH, MEDIUM_HUB_RADIUS,
                       MEDIUM_HUB_LENGTH, MEDIUM_SPOKES, MEDIUM_SPOKE_SIZE)
        parts = [_ring_with_hub(x, y, z, medium_centre_z(radius, 0), *middle_ring),
                 _ring_with_hub(x, y, z, medium_centre_z(radius, 1), *middle_ring),
                 _ring_with_hub(x, y, z, large_centre_z(radius), LARGE_RING_RADIUS, LARGE_RING_THICKNESS,
                                LARGE_RING_WIDTH, LARGE_HUB_RADIUS, LARGE_HUB_LENGTH, LARGE_SPOKES,
                                LARGE_SPOKE_SIZE)]
        ax, ay = abs(x), abs(y)
        chamber_at = chamber_start(radius, 1) + CHAMBER_DEPTH / 2.0
        parts.append(_extruded(_octagon_section(ax, ay, CHAMBER_WIDTH / 2.0, CHAMBER_HEIGHT / 2.0, CHAMBER_CHAMFER), z,
                               chamber_at, CHAMBER_DEPTH / 2.0))
        parts.append(self._shaft(x, y, z))
        parts.append(self._engines(x, y, z))
        return min(parts)

    def _shaft(self, x: float, y: float, z: float) -> float:
        """The docking shaft, hollow where it opens on its two sides, and the pylon through its middle."""
        start = dock_shaft_start(self.radius)
        middle = start + DOCK_SHAFT_DEPTH / 2.0
        ax, ay = abs(x), abs(y)
        shaft = _extruded(_octagon_section(ax, ay, DOCK_SHAFT_WIDTH / 2.0, DOCK_SHAFT_HEIGHT / 2.0,
                                           DOCK_SHAFT_CHAMFER), z, middle, DOCK_SHAFT_DEPTH / 2.0)
        outward = 60.0  # the hollow goes on out of the opening, so that it has no lid there
        centre_x = DOCK_SHAFT_WIDTH / 2.0 - DOCK_OPENING_DEPTH / 2.0 + outward / 2.0
        hollow = box_distance(ax, y, z, centre_x, 0.0, middle, (DOCK_OPENING_DEPTH + outward) / 2.0,
                              DOCK_OPENING_HEIGHT / 2.0, DOCK_OPENING_LENGTH / 2.0)
        shaft = max(shaft, -hollow)
        pylon = _extruded(_octagon_section(ax, abs(z - middle), DOCK_PYLON_SIZE / 2.0, DOCK_PYLON_SIZE / 2.0,
                                           DOCK_PYLON_CUT), y, 0.0, DOCK_PYLON_HALF_LENGTH)
        return min(shaft, pylon)

    def _engines(self, x: float, y: float, z: float) -> float:
        """The eight engines on the large ring's outer wall: a fairing with the round nozzle at its end."""
        front = large_centre_z(self.radius) - LARGE_RING_WIDTH / 2.0
        behind, ahead = front + LARGE_ENGINE_BEHIND, front - LARGE_ENGINE_AHEAD
        step = math.tau / LARGE_SPOKES
        angle = (round((math.atan2(y, x) - step / 2.0) / step) + 0.5) * step  # the nearest engine's
        radial = x * math.cos(angle) + y * math.sin(angle)
        tangent = -x * math.sin(angle) + y * math.cos(angle)
        out = radial - (LARGE_RING_RADIUS - LARGE_ENGINE_BASE_DEPTH)
        along = tangent + (LARGE_ENGINE_PROFILE[0][0] + LARGE_ENGINE_PROFILE[-1][0]) / 2.0
        section = -math.inf  # the convex profile: the farthest of its sides
        for index, (t0, u0) in enumerate(LARGE_ENGINE_PROFILE):
            t1, u1 = LARGE_ENGINE_PROFILE[(index + 1) % len(LARGE_ENGINE_PROFILE)]
            length = math.hypot(t1 - t0, u1 - u0)
            section = max(section, (-(u1 - u0) * (along - t0) + (t1 - t0) * (out - u0)) / length)
        fairing = _extruded(section, z, (behind + ahead) / 2.0, (behind - ahead) / 2.0)
        exit_z = ahead - LARGE_NOZZLE_LENGTH
        nozzle = _extruded(math.hypot(along - LARGE_ENGINE_NOZZLE_AT[0], out - LARGE_ENGINE_NOZZLE_AT[1])
                           - LARGE_NOZZLE_RADIUS * 1.25, z, (ahead + exit_z) / 2.0, (ahead - exit_z) / 2.0)
        return min(fairing, nozzle)


def twin_cylinder_range(radius: float) -> tuple[float, float]:
    """The z where the cylinder of the fifth size starts (the exits of the engines' nozzles) and where it ends (the
    back of the second ring)."""
    front = large_centre_z(radius) - LARGE_RING_WIDTH / 2.0 - LARGE_ENGINE_AHEAD - LARGE_NOZZLE_LENGTH
    return front, twin_centre_z(radius, 1) + LARGE_RING_WIDTH / 2.0


def segment_crosses_twin_cylinder(radius: float, start: Vec, end: Vec) -> bool:
    """Whether the straight line from `start` to `end` (in the base's frame) goes through the cylinder of the fifth
    size: what tells that something at `end` is behind the base, for the one who looks from `start`."""
    front, back = twin_cylinder_range(radius)
    lo, hi = 0.0, 1.0
    delta = tuple(e - b for b, e in zip(start, end))
    if abs(delta[2]) < 1e-12:
        if not front <= start[2] <= back:
            return False
    else:
        first, second = (front - start[2]) / delta[2], (back - start[2]) / delta[2]
        lo, hi = max(lo, min(first, second)), min(hi, max(first, second))
    a = delta[0] ** 2 + delta[1] ** 2
    b = 2.0 * (start[0] * delta[0] + start[1] * delta[1])
    c = start[0] ** 2 + start[1] ** 2 - TWIN_CYLINDER_RADIUS ** 2
    if a < 1e-12:
        return lo <= hi and c <= 0.0
    discriminant = b * b - 4.0 * a * c
    if discriminant < 0.0:
        return False
    root = math.sqrt(discriminant)
    lo, hi = max(lo, (-b - root) / (2.0 * a)), min(hi, (-b + root) / (2.0 * a))
    return lo <= hi


def twin_extent(radius: float) -> float:
    """m from the centre of the small ring's place to the farthest point of the base of the fifth size."""
    return math.hypot(TWIN_CYLINDER_RADIUS, twin_centre_z(radius, 1) + LARGE_RING_WIDTH / 2.0)


class TwinPortalBaseSolid(GrandPortalBaseSolid):
    """The solid parts of the portal base of the fifth size (see presentation/scene/artificial/portal_base_grand.py
    for the shape): the docking shaft and its pylon as at the fourth size, where they were, and behind them one cylinder
    for the two large rings and all between them (the hub, the lifts, the bridges and the engines' fairings), from the
    exits of the engines' nozzles to the back of the second ring."""

    def reach(self, half_sizes: Vec) -> float:
        return 1.05 * twin_extent(self.radius) + hull_radius(half_sizes)

    def distance(self, x: float, y: float, z: float) -> float:
        front, back = twin_cylinder_range(self.radius)
        rings = _extruded(math.hypot(x, y) - TWIN_CYLINDER_RADIUS, z, (front + back) / 2.0, (back - front) / 2.0)
        return min(rings, self._shaft(x, y, z))


def _extruded(section: float, z: float, centre: float, half: float) -> float:
    """The distance to a prism along z whose section has the signed distance `section` at the point."""
    along = abs(z - centre) - half
    return math.hypot(max(section, 0.0), max(along, 0.0)) + min(max(section, along), 0.0)
