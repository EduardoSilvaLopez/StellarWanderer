"""The sectors of a haven made from a societal template (temp/ideas/megapolis_generation_plan.md), from size 10: the
Docks stay the replayed core, and the template people live in the Vault. When a size is reached, the sectors it adds
are founded at once. The Stroll asks for the people of a block here (`people`), which are made on demand and kept for
the hour, as the staff's list is. A sector is made from one of its political entity's templates (common/resources/
templates, see template_record.py), taken by the sector's seed.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from universe.structure import seeds

if TYPE_CHECKING:
    from universe.artifacts.settlements.outpost import Outpost
    from universe.society.people.person import Person
    from universe.society.people.role import Role
    from universe.society.people.sector import Sector

TEMPLATE_SECTORS: Dict[int, int] = {10: 1}  # the sectors a size adds, made from a template each
VAULT_BLOCKS: Dict[int, int] = {10: 18}  # the blocks of the Vault at each size (its map: haven_map.py)


class HavenSectors:
    """The template sectors of one haven. The first is the Vault."""

    def __init__(self, outpost: Outpost) -> None:
        self.outpost: Outpost = outpost
        self._sectors: List[Sector] = []
        self._lists: Dict[str, Tuple[datetime, List[Person]]] = {}  # by block: when it was made, and who is listed
        self._block_of: Dict[int, str] = {}  # the block of each person listed, by seed
        self._majors: Dict[Tuple[int, int, datetime], Person] = {}  # the Majors made, by sector, person and election

    def _founded(self) -> List[Sector]:
        """The sectors founded by now, made once as their sizes are reached."""
        from universe.society.people.sector import Sector  # local: the people import the settlements
        from universe.society.people.template_record import load_template, template_files
        founding = [size for size in sorted(TEMPLATE_SECTORS) for _ in range(TEMPLATE_SECTORS[size])]
        wanted = sum(size <= self.outpost.size for size in founding)
        while len(self._sectors) < wanted:
            number = len(self._sectors) + 1
            seed = seeds.derive(self.outpost.seed, 'sector', number)
            entity = self.outpost.stellar_system.political_entity
            assert entity is not None, "Outposts exist only in systems with a political entity"
            files = template_files(entity.name)
            record = load_template(files[seeds.derive(seed, 'template') % len(files)])
            founded = self.outpost.enlargement_dates[founding[number - 1] - 1]
            self._sectors.append(Sector(record, seed, self.outpost, founded))
        return self._sectors

    def blocks(self) -> Tuple[str, ...]:
        """The names of the Vault's blocks now, none while the haven has no template sector."""
        blocks = VAULT_BLOCKS.get(self.outpost.size, 0) if self._founded() else 0
        return tuple(f"Vault{number}" for number in range(1, blocks + 1))

    def people(self, place: str, now: datetime) -> Optional[List[Person]]:
        """Who the Stroll lists in `place` at `now`, None if `place` is no block of a template sector."""
        names = self.blocks()
        if place not in names:
            return None
        made = self._lists.get(place)
        hour = now.replace(minute=0, second=0, microsecond=0)
        if made is None or made[0] != hour:
            sector = self._founded()[0]
            major = self.outpost.staffing.sector_major
            sector.major = major[1] if major is not None and major[0] == 1 else None
            listed = sector.available_in_block(now, len(names), names.index(place))
            self._lists[place] = (hour, listed)
            self._block_of.update((person.seed, place) for person in listed)
            made = self._lists[place]
        return made[1]

    def candidates(self, when: datetime, role: Role) -> List[Tuple[int, int, float, float]]:
        """The people of the sectors founded by `when` that an election for `role` may choose: (sector number from 1,
        template person, weight, reputation)."""
        found: List[Tuple[int, int, float, float]] = []
        for number, sector in enumerate(self._founded(), 1):
            found += [(number, index, weight, person.reputation) for index, weight, person in
                      sector.candidates(when, role)]
        return found

    def major(self, number: int, index: int, since: datetime, reputation: float) -> Person:
        """Template person `index` of sector `number`, as the Major elected on `since` with that `reputation`."""
        key = (number, index, since)
        if key not in self._majors:
            self._majors[key] = self._founded()[number - 1].major_person(index, since, reputation)
        return self._majors[key]

    def bureaucrats(self, now: datetime) -> List[Person]:
        """The bureaucrats on duty of the Vault at `now`, none while the haven has no template sector."""
        sectors = self._founded()
        return sectors[0].bureaucrats_on_duty(now) if sectors else []

    def komisars(self, now: datetime) -> List[Person]:
        """The komisars on duty of the Vault's Komisariat at `now`, none while the haven has no template sector."""
        sectors = self._founded()
        return sectors[0].komisars_on_duty(now) if sectors else []

    def block_of(self, person: Person) -> Optional[str]:
        """The block of a person listed from a template sector, None for anybody else."""
        return self._block_of.get(person.seed)
