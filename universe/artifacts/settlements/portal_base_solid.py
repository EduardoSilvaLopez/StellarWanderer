"""What a ship cannot fly through in a portal base: the ring, the hub, the spokes, the thrusters and the hangar, whose
docking place is hollow and closed at its back by the door. The base is described by a signed distance (negative inside
a solid) in its own frame (see presentation/scene/artificial/portal_base_shape.py, whose dimensions these are, scaled by
the ring's radius over `REFERENCE_RADIUS`). How a hull is kept out of a solid is in universe/artifacts/solid.py.

A base that has grown to the medium size (`PortalBase.MEDIUM_FROM_SIZE`) has a second, much larger ring behind the first:
the closed chamber that does not spin, then the medium hub, its six spokes and the ring, with the thrusters that hold
the whole base in place (the small ring has none then). The medium dimensions are fixed, whatever the small ring's
radius; the shape module draws them from here."""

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
MEDIUM_SPOKE_SIZE = 7.5
MEDIUM_SPOKES = 6
MEDIUM_THRUSTER_RADIUS = 9.0  # the radius of the housing; its flared exit is 1.25 times that
MEDIUM_THRUSTER_LENGTH = 30.0
CHAMBER_WIDTH = 36.0
CHAMBER_HEIGHT = 30.0
CHAMBER_DEPTH = 132.0
CHAMBER_CHAMFER = 3.0


def medium_centre_z(radius: float) -> float:
    """The z of the medium ring's mid-plane for a small ring of this outer radius: behind the small hub, the chamber
    and half the medium hub."""
    return HUB_LENGTH * radius / REFERENCE_RADIUS / 2.0 + CHAMBER_DEPTH + MEDIUM_HUB_LENGTH / 2.0


def medium_extent(radius: float) -> float:
    """m from the small ring's centre to the farthest point of the medium ring (a sphere round it holds the medium
    ring)."""
    return math.hypot(MEDIUM_RING_RADIUS, medium_centre_z(radius) + MEDIUM_RING_WIDTH / 2.0)


class PortalBaseSolid(Solid):
    """The solid parts of the portal base of this outer ring radius (m), with the medium ring if `medium`."""

    def __init__(self, radius: float, medium: bool = False) -> None:
        self.radius: float = radius
        self.medium: bool = medium
        self._a: float = radius / REFERENCE_RADIUS

    def reach(self, half_sizes: Vec) -> float:
        """m from the ring's centre, beyond which nothing of the base is solid for a hull of these half sizes."""
        extent = max(self.radius, medium_extent(self.radius)) if self.medium else self.radius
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
        if self.medium:
            return min(ring, hub, spokes, self._hangar(x, y, z), self._medium(x, y, z))
        return min(ring, hub, spokes, thrusters, self._hangar(x, y, z))

    def _medium(self, x: float, y: float, z: float) -> float:
        """The medium part: the chamber, then the hub, the spokes, the ring and the thrusters of the medium ring."""
        a = self._a
        centre_z = medium_centre_z(self.radius)
        chamber_start = HUB_LENGTH * a / 2.0
        half_w, half_h = CHAMBER_WIDTH / 2.0, CHAMBER_HEIGHT / 2.0
        ax, ay = abs(x), abs(y)
        section = max(ax - half_w, ay - half_h, (ax + ay - (half_w + half_h - CHAMBER_CHAMFER)) * math.sqrt(0.5))
        chamber = _extruded(section, z, chamber_start + CHAMBER_DEPTH / 2.0, CHAMBER_DEPTH / 2.0)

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


def _extruded(section: float, z: float, centre: float, half: float) -> float:
    """The distance to a prism along z whose section has the signed distance `section` at the point."""
    along = abs(z - centre) - half
    return math.hypot(max(section, 0.0), max(along, 0.0)) + min(max(section, along), 0.0)
