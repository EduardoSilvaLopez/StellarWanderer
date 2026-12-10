"""A sector of a big settlement (temp/ideas/megapolis_generation_plan.md): about 10,000 people read from a societal
template's record (template_record.py) instead of replayed. Nobody is stored: each template person has a seed of the
sector, a list shows names only, and the full Person is made, by the game's own `Person.from_life`, for the one the
pilot speaks to. The sector's own calendar starts at its founding (not before the template's start).
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Dict, List

import numpy as np

from universe.society.people.household import Life
from universe.society.people.person import DEPENDENT_AGE_MAX, Person
from universe.society.people.role import (CHILD, CHILD_AGE_MAX, ROLES_BY_SEED_KIND, STUDENT, STUDENT_AGE_MAX,
                                          UNEMPLOYED, Role)
from universe.society.people.role_mapping import mapped_role
from universe.society.people.template_record import TEMPLATE_START, TemplateRecord
from universe.structure import seeds

if TYPE_CHECKING:
    from universe.artifacts.settlements.settlement import Settlement


class Sector:
    """The people of one sector of `settlement`, founded on `founded`, read from `record`."""

    def __init__(self, record: TemplateRecord, seed: int, settlement: 'Settlement', founded: datetime) -> None:
        self.record: TemplateRecord = record
        self.seed: int = seed
        self.settlement: Settlement = settlement
        self.origin: datetime = max(founded, TEMPLATE_START)
        self._indices: Dict[int, int] = {}  # template person by seed, to find a progenitor
        self._lives: Dict[int, Life] = {}
        self._listed: Dict[int, Person] = {}
        self._made: Dict[int, Person] = {}
        self._cache_day: int = -1  # the people made are kept for one day: their roles change with the date

    def seed_of(self, index: int) -> int:
        seed = seeds.derive(self.seed, 'template person', index)
        self._indices[seed] = index  # a progenitor is found by their seed
        return seed

    def day_of(self, when: datetime) -> int:
        return (when - self.origin).days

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
                                life.age_at(when) < DEPENDENT_AGE_MAX)
        self._made[seed] = made
        return made

    def block_people(self, when: datetime, blocks: int, block: int) -> List[Person]:
        """The names-only list of a block."""
        return [self.listed(int(index), when) for index in self.indices_in_block(when, blocks, block)]

    def available_in_block(self, when: datetime, blocks: int, block: int) -> List[Person]:
        """The people of a block that the Stroll lists at `when`: those who work and are free (see is_available), as
        full Persons, in the order of the record."""
        day = self.day_of(when)
        if day != self._cache_day:
            self._cache_day, self._listed, self._made = day, {}, {}
        working = set(self.record.working_at(day).tolist())
        people = [self.person(int(index), when) for index in self.indices_in_block(when, blocks, block)
                  if int(index) in working]
        return [person for person in people if self.is_available(person, when)]

    def is_available(self, person: Person, when: datetime) -> bool:
        """Whether somebody who works is listed at `when`: the staff's rule (Settlement.is_available) with the shift of
        each person drawn from their seed, since a sector keeps no rota."""
        role = person.role
        if role.always_on_duty:
            return True
        shift = random.Random(seeds.derive(person.seed, 'shift')).randrange(role.shifts)
        return self.settlement.is_free_in_shift(role, shift, when)
