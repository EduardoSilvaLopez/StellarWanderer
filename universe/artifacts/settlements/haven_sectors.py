"""The sectors of a haven made from a societal template (temp/ideas/megapolis_generation_plan.md): the Docks are the
replayed core, and the template people live in the other sectors, the Vault's and the tunnels' (TEMPLATE_SECTORS). A
sector is founded when the haven first reaches a size that has it. The Stroll asks for the people of a block here
(`people`), which are made on demand and kept for the hour, as the staff's list is. A sector is made from one of its
political entity's templates (common/resources/templates, see template_record.py), taken by the sector's seed.
"""

from __future__ import annotations

import string
import time
from datetime import datetime, timedelta
from functools import cache
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from universe.society.people.role import BUREAUCRAT, KOMISAR, Role
from universe.structure import seeds

if TYPE_CHECKING:
    from universe.artifacts.settlements.outpost import Outpost
    from universe.society.people.person import Person
    from universe.society.people.sector import Sector

# The template sectors at each size set, and the blocks of each (their maps: haven_map.py). A sector keeps its place in
# the order from size to size: its number is what tells its people apart.
LIST_SECONDS = 0.012  # of making a list's people in one call: a block has too many for one frame
TEMPLATE_SECTORS: Dict[int, Tuple[Tuple[str, int], ...]] = {
    7: (('Vault-West', 9), ('Vault-East', 9)),
    8: (('Vault-West', 8), ('Vault-East', 8), ('Dock Tunnel', 10), ('Vault Tunnel', 10)),
    # the Vault is six sectors, in a north and a south row, the old halves N1 and N3; the Dock Tunnel is two, the old
    # one the part next to the Vault
    9: (('Vault-N1', 9), ('Vault-N3', 9), ('Dock Tunnel-2', 8), ('Vault Tunnel', 10), ('Vault-N2', 9),
        ('Vault-S1', 9), ('Vault-S2', 9), ('Vault-S3', 9), ('Dock Tunnel-1', 8)),
    # the Vault is eight sectors a side, the Dock Tunnel four and the Vault Tunnel two (templates left out, not
    # taken away: 13 are added). A size-9 sector keeps its place in the order, so its people stay where the new
    # sector covers its middle, or in the part of its tunnel next to the Vault (the Docks, for the Dock Tunnel's new one)
    10: tuple((name, 10) for name in (
        'Vault-N2', 'Vault-N7', 'Dock Tunnel-4', 'Vault Tunnel-1', 'Vault-N4', 'Vault-S2', 'Vault-S4', 'Vault-S7',
        'Dock Tunnel-1',
        'Dock Tunnel-2', 'Dock Tunnel-3', 'Vault Tunnel-2',
        'Vault-N1', 'Vault-N3', 'Vault-N5', 'Vault-N6', 'Vault-N8', 'Vault-S1', 'Vault-S3', 'Vault-S5', 'Vault-S6',
        'Vault-S8'))}
# The quarters come: each size-10 sector keeps its place in the order, as the Vault's half beside the pit, the part of
# the Dock Tunnel next to the Vault and the start of the Builders Quarter (the Vault Tunnel). The Builders Quarter has
# 11 sectors, not 16: templates not added, 30 are.
TEMPLATE_SECTORS[11] = tuple(
    (name, 10) for name in [
        'Vault-CN2', 'Vault-CN7', 'Dock Tunnel-8', 'Builders-1', 'Vault-CN4', 'Vault-CS2', 'Vault-CS4', 'Vault-CS7',
        'Dock Tunnel-5', 'Dock Tunnel-6', 'Dock Tunnel-7', 'Builders-2', 'Vault-CN1', 'Vault-CN3', 'Vault-CN5',
        'Vault-CN6', 'Vault-CN8', 'Vault-CS1', 'Vault-CS3', 'Vault-CS5', 'Vault-CS6', 'Vault-CS8',
        'Docks-S'] + [f'Vault-{side}{number}' for side in 'NS' for number in range(1, 9)]
    + [f'Dock Tunnel-{number}' for number in range(1, 5)] + [f'Builders-{number}' for number in range(3, 12)])


def _heir(name: str) -> str:
    """What a size-11 sector is called at size 12: the Vault's slab nearer the middle, a tunnel's north side."""
    if name == 'Docks-S':
        return 'Docks-SW'
    if name.startswith('Vault-'):
        side = name.rstrip(string.digits)
        number = int(name[len(side):])
        return f"{side}{2 * number if number <= 4 else 2 * number - 1}"
    tunnel, number_text = name.split('-')
    return f"{tunnel}-N{number_text}"


# The Docks grow deeper (the Middle and the Lower Layer are each two sectors), the Vault's sectors are cut into slabs and
# both tunnels get a south side. The Builders are 18 sectors a side (10 in the Western Quarter, 8 in the Eastern), 71
# templates are added in all, not 77. The sectors of size 11 come first, in their order, then the new ones.
_HEIRS = [_heir(name) for name, _ in TEMPLATE_SECTORS[11]]
_NEW = (['Docks-NE', 'Docks-SE', 'Docks Middle-N', 'Docks Middle-S', 'Docks Lower-N', 'Docks Lower-S']
        + [f'Dock Tunnel-S{number}' for number in range(1, 9)]
        + [name for side in ('N', 'CN', 'CS', 'S') for number in range(1, 17)
           if (name := f'Vault-{side}{number}') not in _HEIRS]
        + [f'Builders-N{number}' for number in range(12, 19)] + [f'Builders-S{number}' for number in range(1, 19)])
_SQUARE_DOCKS = ('Docks-NE', 'Docks-SW', 'Docks-SE')  # 3 x 3 blocks
TEMPLATE_SECTORS[12] = tuple((name, 9 if name in _SQUARE_DOCKS else 10) for name in _HEIRS + _NEW)
LAST_HAVEN_SIZE = 12


def haven_design(size: int) -> int:
    """The size whose sectors and map a haven of `size` has: the bigger settlements keep those of the last."""
    return min(size, LAST_HAVEN_SIZE)


def block_name(sector: str, number: int) -> str:
    """The name of a sector's block, with a hyphen where the sector's name ends in its own number or is one of the
    Docks'."""
    return f"{sector}-{number}" if sector[-1].isdigit() or sector.startswith('Docks') else f"{sector}{number}"


@cache
def _sector_blocks(size: int) -> Dict[str, Tuple[str, int]]:
    """Each template block at `size`, sector by sector: its sector's name and its number there."""
    return {block_name(name, number): (name, number)
            for name, blocks in TEMPLATE_SECTORS.get(haven_design(size), ()) for number in range(1, blocks + 1)}


def template_blocks(size: int) -> Tuple[str, ...]:
    """The names of the template blocks at `size`, sector by sector."""
    return tuple(_sector_blocks(size))


class HavenSectors:
    """The template sectors of one haven, numbered from 1 in the order of TEMPLATE_SECTORS."""

    def __init__(self, outpost: Outpost) -> None:
        self.outpost: Outpost = outpost
        self._sectors: List[Sector] = []
        # by block: when it was begun, who is listed so far, and the template people still to make (last first)
        self._lists: Dict[str, Tuple[datetime, List[Person], List[int]]] = {}
        # by office and sector, as _lists: the screen asks every frame
        self._duty: Dict[Tuple[Role, str], Tuple[datetime, List[Person]]] = {}
        self._majors: Dict[Tuple[int, int, datetime], Person] = {}  # the Majors made, by sector, person and election

    def _founded(self) -> List[Sector]:
        """The sectors founded by now, made once as their sizes are reached."""
        from universe.society.people.sector import Sector  # local: the people import the settlements
        from universe.society.people.template_record import load_template, template_files
        size_now = self.outpost.size
        wanted = max((len(sectors) for size, sectors in TEMPLATE_SECTORS.items() if size <= size_now), default=0)
        while len(self._sectors) < wanted:
            number = len(self._sectors) + 1
            seed = seeds.derive(self.outpost.seed, 'sector', number)
            entity = self.outpost.stellar_system.political_entity
            assert entity is not None, "Outposts exist only in systems with a political entity"
            files = template_files(entity.name)
            record = load_template(files[seeds.derive(seed, 'template') % len(files)])
            first = min(size for size, sectors in TEMPLATE_SECTORS.items() if len(sectors) >= number)
            founded = self.outpost.enlargement_dates[first - 1]
            self._sectors.append(Sector(record, seed, self.outpost, founded, number))
        return self._sectors

    def names(self) -> Tuple[str, ...]:
        """The template sectors now, none while the haven has none."""
        sectors = TEMPLATE_SECTORS.get(haven_design(self.outpost.size), ())
        return tuple(name for name, _ in sectors) if self._founded() else ()

    def blocks(self) -> Tuple[str, ...]:
        """The names of the template blocks now."""
        return template_blocks(self.outpost.size) if self._founded() else ()

    def people(self, place: str, now: datetime) -> Optional[List[Person]]:
        """Who the Stroll lists in `place` at `now`, None if `place` is no block of a template sector. A new list is made
        over several calls: ask again each frame."""
        if place not in self.blocks():
            return None
        made = self._lists.get(place)
        hour = now.replace(minute=0, second=0, microsecond=0)
        name, block = _sector_blocks(self.outpost.size)[place]
        sector = self._founded()[self.names().index(name)]
        if made is None or made[0] != hour:
            count = dict(TEMPLATE_SECTORS[haven_design(self.outpost.size)])[name]
            major = self.outpost.staffing.sector_major
            sector.major = major[1] if major is not None and major[0] == sector.number else None
            made = self._lists[place] = (hour, [], sector.working_in_block(now, count, block - 1)[::-1])
        _, listed, pending = made
        deadline = time.perf_counter() + LIST_SECONDS
        first = len(listed)
        while pending and (len(listed) == first or time.perf_counter() < deadline):
            person = sector.person_again(pending.pop(), now)
            if sector.is_available(person, now):
                listed.append(person)
        return [person for person in listed if not person.is_imprisoned(now)]

    def populations(self, when: datetime) -> List[int]:
        """How many live in each sector at `when`, in their order."""
        return [sector.population(when) for sector in self._founded()]

    def candidates(self, number: int, when: datetime, role: Role) -> List[Tuple[int, float, float]]:
        """The people of sector `number` that an election for `role` may choose at `when`: (template person, weight,
        reputation)."""
        return [(index, weight, person.reputation)
                for index, weight, person in self._founded()[number - 1].candidates(when, role)]

    def major(self, number: int, index: int, since: datetime, reputation: float) -> Person:
        """Template person `index` of sector `number`, as the Major elected on `since` with that `reputation`."""
        key = (number, index, since)
        if key not in self._majors:
            self._majors[key] = self._founded()[number - 1].major_person(index, since, reputation)
        return self._majors[key]

    def bureaucrats(self, name: str, now: datetime) -> List[Person]:
        """The bureaucrats on duty of sector `name` at `now`."""
        return self._on_duty(BUREAUCRAT, name, now)

    def komisars(self, name: str, now: datetime) -> List[Person]:
        """The komisars on duty of the Komisariat of sector `name` at `now`."""
        return self._on_duty(KOMISAR, name, now)

    def _on_duty(self, role: Role, name: str, now: datetime) -> List[Person]:
        """Who of `role` (bureaucrats or komisars) is on duty in sector `name`, worked out once an hour."""
        hour = now.replace(minute=0, second=0, microsecond=0)
        made = self._duty.get((role, name))
        if made is None or made[0] != hour:
            sector = self._founded()[self.names().index(name)]
            find = sector.bureaucrats_on_duty if role is BUREAUCRAT else sector.komisars_on_duty
            made = self._duty[(role, name)] = (hour, find(now))
        return [person for person in made[1] if not person.is_imprisoned(now)]

    def person_at(self, number: int, index: int, now: datetime) -> Optional[Person]:
        """Template person `index` of sector `number`, None while the haven has no such sector."""
        founded = self._founded()
        return founded[number - 1].person_again(index, now) if number <= len(founded) else None

    def block_of(self, person: Person, now: datetime) -> Optional[str]:
        """The block where a person of a template sector lives at `now`, None for anybody else."""
        if person.template_place is None:
            return None
        number, index = person.template_place
        founded = self._founded()
        if number > len(founded):
            return None
        name, blocks = TEMPLATE_SECTORS[haven_design(self.outpost.size)][number - 1]
        block = founded[number - 1].block_of_index(index, now, blocks)
        return None if block is None else block_name(name, block + 1)
