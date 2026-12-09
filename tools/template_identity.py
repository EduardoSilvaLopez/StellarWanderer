"""A prototype of the identity step of a societal template (temp/ideas/megapolis_generation_plan.md): the Persons of
one block of a sector, made from the template's compact record (tools/template_format.py) and the sector's seed. Run
from the project root, with a file made by `template_format export`:

    python -m tools.template_identity FILE [--year 40] [--block 3] [--blocks 100] [--sector-seed 12345]

Nobody is stored: each template person gets a seed of the sector (`seeds.derive(sector seed, ..., index)`), and the
game's own `Person.from_life` draws names, looks and the rest from it. The record's traits replace the Core the seed
would draw (they drove the society's choices, so they must stay), and its heritage gives children their parents' names.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
from datetime import timedelta
from typing import Any, Dict, List, Optional

import numpy as np

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import main as game_main  # noqa: E402,F401  (first: it loads the packages in the order the game does)
from tools import societal_template, template_format  # noqa: E402
from tools.population_model import full  # noqa: E402
from universe.artifacts.settlements.outpost import Outpost  # noqa: E402
from universe.society.people import person as person_module  # noqa: E402
from universe.society.people.household import Heritage, Life, years  # noqa: E402
from universe.society.people.person import Core, Person  # noqa: E402
from universe.society.people.residents import STUDENT_AGE_MAX  # noqa: E402
from universe.society.people.role import CHILD, CHILD_AGE_MAX, ROLES_BY_SEED_KIND, STUDENT, UNEMPLOYED  # noqa: E402
from universe.structure import seeds  # noqa: E402


class SectorPeople:
    """The people of one sector, made on demand from a template's record, for a sector seed."""

    def __init__(self, data: Any, sector_seed: int, residency: Outpost) -> None:
        self.data: Any = {name: data[name] for name in data.files}  # read once: an .npz unzips on every access
        self.sector_seed: int = sector_seed
        self.residency: Outpost = residency
        self.cores: Dict[int, Core] = {}  # by the derived seed: what the patched _roll_core gives back
        self.made: Dict[int, Person] = {}
        self.listed: Dict[int, Person] = {}  # the names only (see listing)
        self._index_of: Dict[int, int] = {}  # the derived seeds of the template's people, to find a progenitor
        self._day: int = 0
        original = person_module._roll_core

        def roll_core(seed: int, my_random: Any, looks: Any = None, degree: bool = False) -> Core:
            drawn = original(seed, my_random, looks, degree)  # always drawn, so that the later draws are unchanged
            return self.cores.get(seed, drawn)

        person_module._roll_core = roll_core

    def seed_of(self, index: int) -> int:
        return seeds.derive(self.sector_seed, 'template person', index)

    def life_of(self, index: int) -> Life:
        data = self.data
        seed = self.seed_of(index)
        traits = data['traits'][index]
        core = Core(seed, data['longevity'][index] / 255, float(data['education'][index]),
                    Person.Pronoun(int(data['pronoun'][index])), float(traits[3]), float(traits[4]),
                    float(traits[5]), float(traits[0]), float(traits[1]), float(traits[2]),
                    Person.Rising(int(data['rising'][index])), tuple(float(value) for value in data['ideal'][index]))
        self.cores[seed] = core
        given = data['heritage'][index]
        heritage: Optional[Heritage] = None
        if given[0] >= 0:
            heritage = Heritage(Person.Rising(int(given[4])), self.seed_of(int(given[0])), self.seed_of(int(given[1])),
                                None if given[2] < 0 else self.seed_of(int(given[2])), self.seed_of(int(given[3])),
                                float(data['inherited_education'][index]))
        dob = societal_template.CUT_OFF + timedelta(days=int(data['dob'][index]))
        return Life(core, dob, heritage)

    def _role_at(self, index: int, day: int, life: Life) -> Any:
        """The role of template person `index` on `day`: the job they hold, else by their age (as person_of does)."""
        when = societal_template.CUT_OFF + timedelta(days=day)
        jobs = self.data['jobs']
        rows = jobs[(jobs[:, 0] == index) & (jobs[:, 2] <= day)]
        if len(rows):
            row = rows[np.argmax(rows[:, 2])]
            return ROLES_BY_SEED_KIND[str(self.data['role_kinds'][row[1] - 1])], int(row[2])
        age = life.age_at(when)
        return (CHILD if age < CHILD_AGE_MAX else UNEMPLOYED if age >= STUDENT_AGE_MAX else STUDENT), None

    def listing(self, index: int, day: int) -> Person:
        """Only what a list of people shows (name, surname, age, role), by the draws of `Person.from_life` that make
        them and no more: the same name, without the rest of the person, which is made when they are spoken to."""
        seed = self.seed_of(index)
        if seed in self.listed:
            return self.listed[seed]
        life = self.life_of(index)
        role, hired_day = self._role_at(index, day, life)
        when = societal_template.CUT_OFF + timedelta(days=day)
        stub: Person = Person.__new__(Person)
        my_random = random.Random(seed)
        stub.seed, stub.role, stub.dob = seed, role, life.dob
        stub.hired_at = when if hired_day is None else societal_template.CUT_OFF + timedelta(days=hired_day)
        stub.entity = self.residency.stellar_system.political_entity
        stub._take_core(person_module._roll_core(seed, my_random, life.looks, life.degree))
        stub._roll_identity(my_random, born_before_role=True)
        stub._roll_traits(my_random, dependent=life.age_at(when) < person_module.DEPENDENT_AGE_MAX)
        if life.heritage is not None:
            stub._inherit(life.heritage, lambda parent: self.listing(self._index_of[parent], day), my_random)
        self.listed[seed] = stub
        return stub

    def person(self, index: int, day: int) -> Person:
        """The Person of template person `index` as met on template day `day`, in the role of the job they hold."""
        seed = self.seed_of(index)
        if seed in self.made:
            return self.made[seed]
        life = self.life_of(index)
        when = societal_template.CUT_OFF + timedelta(days=day)
        role, hired_day = self._role_at(index, day, life)
        dependent = life.age_at(when) < person_module.DEPENDENT_AGE_MAX
        hired = when if hired_day is None else societal_template.CUT_OFF + timedelta(days=hired_day)
        made = Person.from_life(life, self.residency, role, hired, self._progenitor, dependent)
        self.made[seed] = made
        return made

    def _progenitor(self, seed: int) -> Person:
        return self.person(self._index_of[seed], self._day)

    def prepare(self, day: int) -> None:
        self._day = day
        self._index_of = {self.seed_of(n): n for n in range(len(self.data['dob']))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('file')
    parser.add_argument('--year', type=float, default=40.0)
    parser.add_argument('--block', type=int, default=3)
    parser.add_argument('--blocks', type=int, default=100)
    parser.add_argument('--sector-seed', type=int, default=12345)
    arguments = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    data = np.load(arguments.file)
    planet = full._world()
    gap = societal_template.EARLIER_GAP
    dates = [societal_template.CUT_OFF - years(gap * (Outpost.HAVEN_FROM_SIZE - 1 - n))
             for n in range(Outpost.HAVEN_FROM_SIZE)]
    residency = societal_template.TemplateQuarter(planet, full.FIRST_NUMBER, None, dates)
    sector = SectorPeople(data, arguments.sector_seed, residency)
    day = int(arguments.year * 365.25)
    started = time.perf_counter()
    here, household = template_format.households_at(sector.data, day)
    mine = here[template_format.block_of(household, arguments.sector_seed, arguments.blocks) == arguments.block]
    sector.prepare(day)
    prepared = time.perf_counter() - started
    listed: List[Person] = [sector.listing(int(index), day) for index in mine]
    spent = time.perf_counter() - started - prepared
    print(f"block {arguments.block} of {arguments.blocks} at year {arguments.year}: {len(listed)} listed in "
          f"{spent * 1000:.0f} ms (record and seeds {prepared * 1000:.0f} ms before)")
    started = time.perf_counter()
    people: List[Person] = [sector.person(int(index), day) for index in mine]
    print(f"the same {len(people)} as full Persons: {(time.perf_counter() - started) * 1000:.0f} ms; names equal: "
          f"{all((a.name, a.surname) == (b.name, b.surname) for a, b in zip(listed, people))}")
    started = time.perf_counter()
    sector.person(int(mine[0]), day + 365)
    people = listed
    for index, person in sorted(zip(mine, people), key=lambda pair: (str(pair[1].surname), pair[1].dob))[:14]:
        age = (societal_template.CUT_OFF + timedelta(days=day) - person.dob).days / 365.25
        print(f"  #{int(index):5d} {person.name} {person.surname}, {age:4.0f}, {person.role.seed_kind}, "
              f"soc {person.sociability100:.0f} emp {person.empathy100:.0f}")


if __name__ == '__main__':
    main()
