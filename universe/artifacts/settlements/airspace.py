"""The closed airspace over a domed city basement (city_basement.py): a cylinder a bound ship may not enter.
Navigation holds a ship at its boundary; a ship that comes too fast to brake is told by the city to slow down. A ship
already inside is left to leave.
"""

from __future__ import annotations
import logging
import math
from typing import TYPE_CHECKING, NamedTuple, Optional, Tuple


if TYPE_CHECKING:
    from universe.society.people.player import Player
    from game_environment import GameEnvironment

logger = logging.getLogger(__name__)

BAN_MARGIN = 500.0        # m, round the wall and over the finished dome
WARNING_DISTANCES = (10_000.0, 5_000.0, 2_000.0, 1_000.0)    # m from the dome
REARM_DISTANCE = 12_000.0 # m from the dome: beyond it the warnings start again
FAR_AHEAD = 40_000.0      # m, how far along its course a ship is followed: much longer would go round the world
WARNING_SPEED = 100.0     # m/s: slower ships are never told to slow down, they are only held
ON_THE_EDGE = 0.5         # m: a ship this little inside counts as at the boundary, not as in

Vector = Tuple[float, float, float]


class Airspace(NamedTuple):
    """A cylinder about (x, z) of the surface frame, up to the height `top` above the datum."""
    x: float
    z: float
    radius: float
    top: float

    def offset(self, x: float, z: float, world_radius: float) -> Tuple[float, float]:
        """From the axis to (x, z), the longitude taken round the world."""
        half_turn = math.pi * world_radius
        return (x - self.x + half_turn) % (2.0 * half_turn) - half_turn, z - self.z

    def gap(self, position: Vector, world_radius: float) -> float:
        """Metres to the boundary from outside; 0 or less inside."""
        dx, dz = self.offset(position[0], position[2], world_radius)
        side, above = math.hypot(dx, dz) - self.radius, position[1] - self.top
        if side <= 0.0 and above <= 0.0:
            return max(side, above)
        return math.hypot(max(side, 0.0), max(above, 0.0))

    def entry(self, start: Vector, end: Vector, world_radius: float) -> Optional[Tuple[Vector, Vector]]:
        """Where a straight motion from outside first goes in: the point, just outside, and the boundary's outward
        direction there; None if it does not."""
        if self.gap(start, world_radius) < -ON_THE_EDGE:
            return None
        ax, az = self.offset(start[0], start[2], world_radius)
        bx, bz = self.offset(end[0], end[2], world_radius)
        dx, dy, dz = bx - ax, end[1] - start[1], bz - az
        hits = []
        length = math.sqrt(dx * dx + dy * dy + dz * dz)
        early = -ON_THE_EDGE / length if length > 0.0 else 0.0    # a start on the boundary still meets it
        a, b, c = dx * dx + dz * dz, 2.0 * (ax * dx + az * dz), ax * ax + az * az - self.radius ** 2
        if a > 0.0 and b * b - 4.0 * a * c > 0.0:
            t = (-b - math.sqrt(b * b - 4.0 * a * c)) / (2.0 * a)
            if early <= t <= 1.0 and start[1] + dy * t <= self.top:
                t = max(t, 0.0)
                nx, nz = ax + dx * t, az + dz * t
                hits.append((t, (nx / self.radius, 0.0, nz / self.radius)))
        if dy < 0.0 and start[1] >= self.top - ON_THE_EDGE and end[1] <= self.top:
            t = max((start[1] - self.top) / -dy, 0.0)
            if math.hypot(ax + dx * t, az + dz * t) <= self.radius:
                hits.append((t, (0.0, 1.0, 0.0)))
        if not hits:
            return None
        t, normal = min(hits)
        point = (start[0] + (end[0] - start[0]) * t + normal[0], start[1] + dy * t + normal[1],
                 start[2] + dz * t + normal[2])
        return point, normal


class AirspaceDefence:
    """What the city says to a ship that comes at it too fast: once at each of WARNING_DISTANCES on an approach."""

    @staticmethod
    def update(player: Player, environment: GameEnvironment) -> None:
        """Every frame."""
        ship, world = player.ship, environment.fixed_world
        if not ship.is_bound or world is None or player.inside is not None or player.is_gone:
            return
        position = (ship.position.x, ship.position.y, ship.position.z)
        for outpost in getattr(world, 'outposts', {}).values():
            basement = outpost.city_basement
            airspace = None if basement is None else basement.airspace
            if airspace is None:
                continue
            distance = airspace.gap(position, world.radius) + BAN_MARGIN    # from the dome
            if distance > REARM_DISTANCE:
                outpost.airspace_warnings = 0
            reached = sum(1 for limit in WARNING_DISTANCES if distance <= limit)
            if reached <= outpost.airspace_warnings or not AirspaceDefence._cannot_brake(player, airspace,
                                                                                        world.radius):
                continue
            outpost.airspace_warnings = reached
            logger.info(f"Airspace of {outpost.name}: too fast {distance:.0f} m from the dome.")
            ship.notification.set(f"CRITICAL: {outpost.name} here. Reduce your speed, {player.get_title()}.")

    @staticmethod
    def _cannot_brake(player: Player, airspace: Airspace, world_radius: float) -> bool:
        """Whether the ship's course leads into the airspace before it can stop, judged as the collision warning is."""
        ship = player.ship
        velocity = (ship.velocity.x, ship.velocity.y, ship.velocity.z)
        speed = math.hypot(*velocity)
        if speed < WARNING_SPEED:
            return False
        start = (ship.position.x, ship.position.y, ship.position.z)
        end = (start[0] + velocity[0] / speed * FAR_AHEAD, start[1] + velocity[1] / speed * FAR_AHEAD,
               start[2] + velocity[2] / speed * FAR_AHEAD)
        hit = airspace.entry(start, end, world_radius)
        if hit is None:
            return False
        stopping = speed ** 2 / (2.0 * ship.BRAKE_ACC * ship.navigation.COLLISION_BRAKE_FRACTION)
        return math.dist(start, hit[0]) <= stopping
