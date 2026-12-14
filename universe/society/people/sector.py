"""A sector of a big settlement (temp/ideas/megapolis_generation_plan.md): about 10,000 people read from a societal
template's record (template_record.py) instead of replayed. Nobody is stored: each template person has a seed of the
sector, a list shows names only, and the full Person is made, by the game's own `Person.from_life`, for the one the
pilot speaks to. The sector opens at its founding (not before the template's start), already some years into its
template, so that two sectors on the same one are no twins.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

import numpy as np

from universe.society.people.household import Life
from universe.society.people.person import DEPENDENT_AGE_MAX, Person
from universe.society.people.role import (BUREAUCRAT, CHILD, CHILD_AGE_MAX, CHIEF_KOMISAR, KOMISAR, MAJOR, ROLES_BY_SEED_KIND,
                                          STUDENT, STUDENT_AGE_MAX, UNEMPLOYED, Role)
from universe.society.people.role_mapping import GROUPS, mapped_role
from universe.society.people.template_record import TEMPLATE_START, TemplateRecord
from universe.structure import seeds

if TYPE_CHECKING:
    from universe.artifacts.settlements.settlement import Settlement


OFFSET_YEARS = 10  # a sector opens 0 to 9 years into its template


class Sector:
    """The people of one sector of `settlement`, founded on `founded`, read from `record`."""

    def __init__(self, record: TemplateRecord, seed: int, settlement: 'Settlement', founded: datetime,
                 number: int = 0) -> None:
        self.number: int = number  # the sector's in its haven: with a person's index, where to find them again
        self.record: TemplateRecord = record
        self.seed: int = seed
        self.settlement: Settlement = settlement
        self.founded: datetime = founded
        self.opened: datetime = max(founded, TEMPLATE_START)
        offset = seeds.derive(seed, 'offset') % OFFSET_YEARS
        self.origin: datetime = self.opened - timedelta(days=round(offset * 365.25))  # the template's first day
        self._indices: Dict[int, int] = {}  # template person by seed, to find a progenitor
        self._lives: Dict[int, Life] = {}
        self._listed: Dict[int, Person] = {}
        self._made: Dict[int, Person] = {}
        self._cache_day: int = -1  # the people made are kept for one day: their roles change with the date
        self.major: Optional[int] = None  # the template person who is the municipality's Major: not on the lists

    def _start_day(self, when: datetime) -> int:
        """The template's day of `when`; the people made on another day are dropped."""
        day = self.day_of(when)
        if day != self._cache_day:
            self._cache_day, self._listed, self._made = day, {}, {}
        return day

    def seed_of(self, index: int) -> int:
        seed = seeds.derive(self.seed, 'template person', index)
        self._indices[seed] = index  # a progenitor is found by their seed
        return seed

    def day_of(self, when: datetime) -> int:
        return (when - self.origin).days

    def population(self, when: datetime) -> int:
        return self.record.population_at(self.day_of(when)) if when >= self.opened else 0

    def _life_of(self, index: int) -> Life:
        life = self._lives.get(index)
        if life is None:
            life = Life(self.record.core_of(index, self.seed_of(index)), self.record.birth(index, self.origin),
                        self.record.heritage_of(index, self.seed_of))
            self._lives[index] = life
        return life

    def _role_at(self, index: int, day: int, life: Life, when: datetime) -> tuple[Role, datetime]:
        """The role of template person `index` on `day`: the job they hold, else by their age; and since when."""
        job = self.record.job_at(index, day)
        if job is not None:
            hired = self.origin + timedelta(days=job[1])
            settlement = self.settlement
            role = mapped_role(ROLES_BY_SEED_KIND[job[0]], lambda each: settlement.team_weight(each, settlement.size),
                               seeds.derive(self.seed, 'role', index, job[1]), life.age_at(hired))
            return role, hired
        age = life.age_at(when)
        return (CHILD if age < CHILD_AGE_MAX else UNEMPLOYED if age >= STUDENT_AGE_MAX else STUDENT), when

    def _born_here(self, index: int, life: Life) -> bool:
        """Born in the sector, so the settlement is their birthplace: the template's births before it opened are not."""
        return life.dob >= self.founded and self.record.born_into(index)

    def indices_in_block(self, when: datetime, blocks: int, block: int) -> np.ndarray:
        """The template people who live in `block` (of `blocks`) on `when`."""
        here, household = self.record.households_at(self.day_of(when))
        return here[self.record.block_of(household, self.seed, blocks) == block]

    def listed(self, index: int, when: datetime) -> Person:
        """What a list shows of template person `index`: their name, age and role."""
        seed = self.seed_of(index)
        if seed in self._listed:
            return self._listed[seed]
        life = self._life_of(index)
        role, hired = self._role_at(index, self.day_of(when), life, when)
        person = Person.listed_from_life(life, self.settlement.stellar_system.political_entity, role, hired,
                                         lambda parent: self.listed(self._indices[parent], when),
                                         life.age_at(when) < DEPENDENT_AGE_MAX)
        self._listed[seed] = person
        return person

    def person(self, index: int, when: datetime) -> Person:
        """The full Person of template person `index`, as met on `when`."""
        seed = self.seed_of(index)
        if seed in self._made:
            return self._made[seed]
        life = self._life_of(index)
        role, hired = self._role_at(index, self.day_of(when), life, when)
        made = Person.from_life(life, self.settlement, role, hired,
                                lambda parent: self.person(self._indices[parent], when),
                                life.age_at(when) < DEPENDENT_AGE_MAX, self._born_here(index, life))
        made.template_place = (self.number, index)
        self._made[seed] = made
        return made

    def person_again(self, index: int, when: datetime) -> Person:
        """The full Person of template person `index`, for whoever looks for someone already known."""
        self._start_day(when)
        return self.person(index, when)

    def block_of_index(self, index: int, when: datetime, blocks: int) -> Optional[int]:
        """The block (of `blocks`) where template person `index` lives on `when`, None if they are not here."""
        here, household = self.record.households_at(self.day_of(when))
        found = household[here == index]
        return int(self.record.block_of(found, self.seed, blocks)[0]) if len(found) else None

    def block_people(self, when: datetime, blocks: int, block: int) -> List[Person]:
        """The names-only list of a block."""
        return [self.listed(int(index), when) for index in self.indices_in_block(when, blocks, block)]

    def working_in_block(self, when: datetime, blocks: int, block: int) -> List[int]:
        """The template people of a block who work at `when` and may be listed (see is_available), in the order of the
        record."""
        day = self._start_day(when)
        working = set(self.record.working_at(day).tolist()) - set(self._komisars(day).tolist()) - {self.major}
        return [int(index) for index in self.indices_in_block(when, blocks, block) if int(index) in working]

    def _komisars(self, day: int) -> np.ndarray:
        """The sector's komisars on `day`: its Komisariat, the template's chief komisars among them."""
        return self.record.holding_at(day, (KOMISAR.seed_kind, CHIEF_KOMISAR.seed_kind))

    def komisars_on_duty(self, when: datetime) -> List[Person]:
        """The komisars of the sector's Komisariat who are on duty at `when`, as full Persons."""
        day = self._start_day(when)
        people = [self.person(int(index), when) for index in self._komisars(day)]
        return [person for person in people if self.is_available(person, when)]

    def bureaucrats_on_duty(self, when: datetime) -> List[Person]:
        """The bureaucrats of the sector on duty at `when`: the Municipality's staff when its Major lives here. The
        role mapping may have made a template's engineer or researcher a bureaucrat, so those are looked at too."""
        day = self._start_day(when)
        candidates = self.record.holding_at(day, tuple(role.seed_kind for role in GROUPS[0]) + (MAJOR.seed_kind,))
        people = [self.person(int(index), when) for index in candidates
                  if int(index) != self.major and self._role_at(int(index), day, self._life_of(int(index)), when)[0]
                  is BUREAUCRAT]
        return [person for person in people if self.is_available(person, when)]

    def _fresh(self, index: int, role: Role, hired: datetime, when: datetime) -> Person:
        """The full Person of template person `index` in `role` since `hired`, made now and not kept (an election at a
        past date must not leave its people in the day's lists)."""
        life = self._life_of(index)
        person = Person.from_life(life, self.settlement, role, hired,
                                  lambda parent: self._as_they_were(self._indices[parent], when),
                                  life.age_at(when) < DEPENDENT_AGE_MAX, self._born_here(index, life))
        person.template_place = (self.number, index)
        return person

    def _as_they_were(self, index: int, when: datetime) -> Person:
        life = self._life_of(index)
        role, hired = self._role_at(index, self.day_of(when), life, when)
        return self._fresh(index, role, hired, when)

    def reputation_at(self, person: Person, when: datetime) -> float:
        """The reputation of a template person who works: what their hire gave them and the raises of each 1 January
        since (as the staff's, see Staffing._raise_staff). A template keeps no more history of it: the fall of a
        jobless person's is not followed, they have the one of the role they hold."""
        settlement = self.settlement
        years_worked = max(0, when.year - person.hired_at.year) if person.role not in (CHILD, STUDENT, UNEMPLOYED) \
            else 0
        city = settlement.size_at(when) >= settlement.CITY_FROM_SIZE
        return person.reputation + years_worked * (person.yearly_reputation_gain(city) if years_worked else 0.0)

    def candidates(self, when: datetime, role: Role, pool: int = 60) -> List[Tuple[int, float, Person]]:
        """The people of the sector an election for `role` may choose at `when` (not retired): each with the weight
        they have in it, sociability times reputation (see Residents.electable), among the `pool` most sociable who
        the role accepts."""
        from universe.society.people.residents import WEIGHT_FLOOR  # local: the residents load the staffing
        day = self.day_of(when)
        if day < 0:
            return []
        data = self.record.data
        here, _ = self.record.households_at(day)
        order = here[np.argsort(-data['traits'][here, 1], kind='stable')]
        found: List[Tuple[int, float, Person]] = []
        for index in order.tolist():
            age = (day - int(data['dob'][index])) / 365.2425
            if not role.accepts(age, float(data['education'][index])):
                continue
            person = self._as_they_were(index, when)
            if person.departure_at <= when:  # retired, or arrested by the pilot
                continue
            person.reputation = self.reputation_at(person, when)
            found.append((index, (person.sociability100 + WEIGHT_FLOOR) * (max(person.reputation, 0.0) + WEIGHT_FLOOR),
                          person))
            if len(found) >= pool:
                break
        return found

    def major_person(self, index: int, since: datetime, reputation: float) -> Person:
        """Template person `index` as the municipality's Major, elected on `since`."""
        person = self._fresh(index, MAJOR, since, since)
        person.reputation = reputation
        return person

    def is_available(self, person: Person, when: datetime) -> bool:
        """Whether somebody who works is listed at `when`: the staff's rule (Settlement.is_available) with the shift of
        each person drawn from their seed, since a sector keeps no rota."""
        if person.is_imprisoned(when):
            return False
        role = person.role
        if role.always_on_duty:
            return True
        shift = random.Random(seeds.derive(person.seed, 'shift')).randrange(role.shifts)
        return self.settlement.is_free_in_shift(role, shift, when)
