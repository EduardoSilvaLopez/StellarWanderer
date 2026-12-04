from __future__ import annotations

from datetime import datetime
import math
import random
from typing import List, TYPE_CHECKING, Optional

import logging

from universe.structure import seeds
from universe.bodies.rock import Rock
from universe.artifacts.ore_fields import OreField
from universe.artifacts.ore_mine import ExternalMine
from common.updating import update_queue

if TYPE_CHECKING:
    from universe.artifacts.settlements.outpost import Outpost
    from universe.bodies.rocky_world import RockyWorld

logger = logging.getLogger(__name__)


class Km2:

    SIZE = 1000  # Size of a Km2 in meters (1 km x 1 km)

    def __init__(self, parent_world: RockyWorld, longitude: int, latitude: int,
                 saved_alterations: Optional[dict]) -> None:
        self.parent_world = parent_world
        self.longitude: int = longitude
        self.latitude: int = latitude
        self.seed: int = seeds.derive(self.parent_world.seed, 'km2', self.longitude, self.latitude)

        self.is_altered: bool = False
        own_alterations: Optional[dict] = ((saved_alterations or {}).get('Km2s') or {}).get(self.get_alterations_key())
        if own_alterations is not None:
            self.set_altered()
        own: dict = own_alterations or {}

        # From the world (if it has an outpost there):
        self.outpost: Optional[Outpost] = self.parent_world.get_outpost_for(self)
        if self.outpost:
            self.outpost.prepare()

        my_random: random.Random = random.Random(self.seed)
        rocks_count: int = max(int(parent_world.rocks_prevalence * my_random.gauss(60, 20)), 0)
        self.rocks: List[Rock] = []
        self.molten_rocks: List[str] = []
        self.ore_fields: List[OreField] = []
        self.external_fields: List[OreField] = []  # of other miners: generated, so never saved (see ExternalMine)

        all_rocks_alterations: Optional[dict] = own.get('rocks')
        molten_rocks: Optional[dict] = own.get('molten_rocks')
        clearing = self._outposts_clearing_here()
        trenches = [outpost.excavation.pit for outpost in clearing if outpost.excavation is not None and outpost.excavation.trench]
        rich_ore_count: int = 0
        for _ in range(rocks_count):
            rock_lon = self.longitude + my_random.randint(0, 999)
            rock_lat = self.latitude + my_random.randint(0, 999)
            if any(math.hypot(rock_lon - outpost.longitude, rock_lat - outpost.latitude) < outpost.clearing_radius
                   for outpost in clearing):
                continue
            if any(pit.contains(rock_lon, rock_lat) for pit in trenches):  # a trench has no rocks in it
                continue
            rock_key = f"{rock_lon} {rock_lat}"
            if molten_rocks is not None and rock_key in molten_rocks:
                logger.debug(f"Molten rock detected at ({rock_key})")
                self.molten_rocks.append(rock_key)
                continue
            new_rock = Rock(
                self,
                rock_lon,
                rock_lat,
                all_rocks_alterations
                )
            self.rocks.append(new_rock)
            if new_rock.is_ore_rich():
                rich_ore_count += 1

        # The ground the rocks rest on, for all at once (each alone would cost almost as much as all together)
        for rock, height in zip(self.rocks, Rock.resting_heights(self.rocks, self.parent_world.terrain).tolist()):
            rock.__dict__['ground_height'] = height

        ore_fields: Optional[dict] = own.get('ore_fields')
        if ore_fields:
            self.ore_fields = [OreField.deserialize(self, f) for f in ore_fields]

        self._make_external_fields(all_rocks_alterations)

        if self.is_altered:
            logger.debug(f"Km2 created at {self.longitude}, {self.latitude}. {len(self.rocks)} rocks, {rich_ore_count} "
                         f"ore-rich, {len(self.molten_rocks)} molten, {len(self.ore_fields)} ore fields.")

    def _outposts_clearing_here(self) -> List[Outpost]:
        """The outposts of the world whose cleared ground reaches this Km2, which may be the ones of the Km2s around."""
        found: List[Outpost] = []
        for outpost in self.parent_world.outposts.values():
            centre_longitude, centre_latitude, reach = outpost.longitude, outpost.latitude, outpost.clearing_radius
            if outpost.excavation is not None and outpost.excavation.trench:  # its pit is much longer than the clearing
                pit = outpost.excavation.pit
                centre_longitude, centre_latitude = pit.x, pit.z
                reach = pit.half_length + pit.half_width
            nearest_longitude = min(max(centre_longitude, self.longitude), self.longitude + self.SIZE)
            nearest_latitude = min(max(centre_latitude, self.latitude), self.latitude + self.SIZE)
            if math.hypot(centre_longitude - nearest_longitude, centre_latitude - nearest_latitude) < reach:
                found.append(outpost)
        return found

    def _make_external_fields(self, rocks_alterations: Optional[dict]) -> None:
        """Turns into an external field each ore-rich rock whose conversion date (ExternalMine.conversion_date) has
        come, and clears the other rocks of this Km2 within the field, as around an outpost. A rock with saved
        alterations is neither converted nor cleared."""
        import game_environment as gem  # local: the environment needs the galaxy, which needs this module
        now = gem.current_environment.date_time
        altered_keys = rocks_alterations or {}
        converted: List[Rock] = []
        for rock in self.rocks:
            if not rock.is_ore_rich() or rock.get_alterations_key() in altered_keys:
                continue
            converted_at = ExternalMine.conversion_date(self.seed, rock.longitude, rock.latitude)
            if converted_at is not None and converted_at <= now:
                converted.append(rock)
                self.external_fields.append(OreField.external_from_rock(rock, converted_at))
        if not converted:
            return
        self.rocks = [
            rock for rock in self.rocks
            if rock not in converted and (rock.get_alterations_key() in altered_keys or not any(
                math.hypot(rock.longitude - field.longitude, rock.latitude - field.latitude) < field.radius
                for field in self.external_fields))
        ]

    # region Alterations
    def set_altered(self) -> Km2:
        self.is_altered = True
        if not self.parent_world.is_altered:
            self.parent_world.set_altered()
        return self

    def get_alterations_key(self) -> str:
        return str(self.longitude) + " " + str(self.latitude)

    def get_alterations(self) -> Optional[dict]:
        alterations = {}

        # Rocks - only altered
        rocks = {}
        for rock in self.rocks:
            rock_alterations = rock.get_alterations()
            if rock_alterations is None:
                continue
            rocks[rock.get_alterations_key()] = rock_alterations
        alterations['rocks'] = rocks

        # Molten rocks - all are alterations
        alterations['molten_rocks'] = self.molten_rocks

        # Ore fields - all are alterations
        alterations['ore_fields'] = [f.serialize() for f in self.ore_fields]

        if len(rocks) + len(self.molten_rocks) + len(self.ore_fields) <= 0:
            return None

        return alterations
    # endregion

    # region Updating
    def stop_updating(self) -> None:
        for rock in self.rocks:
            rock.stop_updating()

        for mine in (m for field in self.ore_fields for m in field.mines):
            mine.stop_updating()

    def start_updating(self, update_time: datetime) -> None:
        for rock in self.rocks:
            rock.start_updating(update_time)

        for mine in (m for field in self.ore_fields for m in field.mines):
            if mine not in update_queue:  # a mine already queued keeps its entry (see OreMine.update)
                mine.update(update_time)
    # endregion

    def melt_rock(self, tgt_rock: Rock) -> Km2:
        self.molten_rocks.append(tgt_rock.get_alterations_key())
        self.rocks.remove(tgt_rock)
        self.set_altered()
        if tgt_rock.is_ore_rich():
            self.ore_fields.append(OreField.from_rock(tgt_rock))
        return self
