"""The sectors of a haven made from a societal template (temp/ideas/megapolis_generation_plan.md): the Docks are the
replayed core, and the template people live in the other sectors, the Vault's and the tunnels' (VAULT_SECTORS). A
sector is founded when the haven first reaches a size that has it. The Stroll asks for the people of a block here
(`people`), which are made on demand and kept for the hour, as the staff's list is. A sector is made from one of its
political entity's templates (common/resources/templates, see template_record.py), taken by the sector's seed.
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

# The template sectors at each size set, and the blocks of each (their maps: haven_map.py). A sector keeps its place in
# the order from size to size: its number is what tells its people apart.
VAULT_SECTORS: Dict[int, Tuple[Tuple[str, int], ...]] = {
    7: (('Vault-West', 9), ('Vault-East', 9)),
    8: (('Vault-West', 8), ('Vault-East', 8), ('Dock Tunnel', 10), ('Vault Tunnel', 10)),
    # each half of the Vault is now four sectors, in a north and a south row; the old halves are N2 and N3
    9: (('Vault-N2', 9), ('Vault-N3', 9), ('Dock Tunnel', 10), ('Vault Tunnel', 10), ('Vault-N1', 9), ('Vault-N4', 9),
        ('Vault-S1', 9), ('Vault-S2', 9), ('Vault-S3', 9), ('Vault-S4', 9)),
    # each Vault sector is halved and each tunnel is four: a size-9 sector keeps its place in the order, so its people
    # stay in the half nearer the middle, or in the part of its tunnel next to the Vault
    10: tuple((name, 10) for name in (
        'Vault-N4', 'Vault-N5', 'Dock Tunnel-4', 'Vault Tunnel-1', 'Vault-N2', 'Vault-N7',
        'Vault-S2', 'Vault-S4', 'Vault-S5', 'Vault-S7',
        'Dock Tunnel-1', 'Dock Tunnel-2', 'Dock Tunnel-3', 'Vault Tunnel-2', 'Vault Tunnel-3', 'Vault Tunnel-4',
        'Vault-N1', 'Vault-N3', 'Vault-N6', 'Vault-N8', 'Vault-S1', 'Vault-S3', 'Vault-S6', 'Vault-S8'))}
VAULT_SECTORS[11] = VAULT_SECTORS[12] = VAULT_SECTORS[10]  # until sizes 11 and 12 are designed
LAST_HAVEN_SIZE = 12


def haven_design(size: int) -> int:
    """The size whose sectors and map a haven of `size` has: the bigger settlements keep those of the last."""
    return min(size, LAST_HAVEN_SIZE)


def block_name(sector: str, number: int) -> str:
    """The name of a sector's block, with a hyphen after a sector's own number."""
    return f"{sector}-{number}" if sector[-1].isdigit() else f"{sector}{number}"


def _sector_blocks(size: int) -> Dict[str, Tuple[str, int]]:
    """Each template block at `size`, sector by sector: its sector's name and its number there."""
    return {block_name(name, number): (name, number)
            for name, blocks in VAULT_SECTORS.get(haven_design(size), ()) for number in range(1, blocks + 1)}


def vault_blocks(size: int) -> Tuple[str, ...]:
    """The names of the template blocks at `size`, sector by sector."""
    return tuple(_sector_blocks(size))


class HavenSectors:
    """The template sectors of one haven, numbered from 1 in the order of VAULT_SECTORS."""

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
        size_now = self.outpost.size
        wanted = max((len(sectors) for size, sectors in VAULT_SECTORS.items() if size <= size_now), default=0)
        while len(self._sectors) < wanted:
            number = len(self._sectors) + 1
            seed = seeds.derive(self.outpost.seed, 'sector', number)
            entity = self.outpost.stellar_system.political_entity
            assert entity is not None, "Outposts exist only in systems with a political entity"
            files = template_files(entity.name)
            record = load_template(files[seeds.derive(seed, 'template') % len(files)])
            first = min(size for size, sectors in VAULT_SECTORS.items() if len(sectors) >= number)
            founded = self.outpost.enlargement_dates[first - 1]
            self._sectors.append(Sector(record, seed, self.outpost, founded))
        return self._sectors

    def names(self) -> Tuple[str, ...]:
        """The template sectors now, none while the haven has none."""
        sectors = VAULT_SECTORS.get(haven_design(self.outpost.size), ())
        return tuple(name for name, _ in sectors) if self._founded() else ()

    def blocks(self) -> Tuple[str, ...]:
        """The names of the template blocks now."""
        return vault_blocks(self.outpost.size) if self._founded() else ()

    def people(self, place: str, now: datetime) -> Optional[List[Person]]:
        """Who the Stroll lists in `place` at `now`, None if `place` is no block of a template sector."""
        if place not in self.blocks():
            return None
        made = self._lists.get(place)
        hour = now.replace(minute=0, second=0, microsecond=0)
        if made is None or made[0] != hour:
            name, block = _sector_blocks(self.outpost.size)[place]
            number = self.names().index(name) + 1
            count = dict(VAULT_SECTORS[haven_design(self.outpost.size)])[name]
            sector = self._founded()[number - 1]
            major = self.outpost.staffing.sector_major
            sector.major = major[1] if major is not None and major[0] == number else None
            listed = sector.available_in_block(now, count, block - 1)
            self._lists[place] = (hour, listed)
            self._block_of.update((person.seed, place) for person in listed)
            made = self._lists[place]
        return [person for person in made[1] if not person.is_imprisoned(now)]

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

    def bureaucrats(self, name: str, now: datetime) -> List[Person]:
        """The bureaucrats on duty of sector `name` at `now`."""
        return self._founded()[self.names().index(name)].bureaucrats_on_duty(now)

    def komisars(self, name: str, now: datetime) -> List[Person]:
        """The komisars on duty of the Komisariat of sector `name` at `now`."""
        return self._founded()[self.names().index(name)].komisars_on_duty(now)

    def block_of(self, person: Person) -> Optional[str]:
        """The block of a person listed from a template sector, None for anybody else."""
        return self._block_of.get(person.seed)
