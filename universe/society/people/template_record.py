"""The compact record of a societal template (temp/ideas/megapolis_generation_plan.md): a society replayed once, by a
tool, and kept as arrays of numbers so that it can be read at any date without replaying it. It holds what drove the
society's choices (sex, a few traits, parents, couples, jobs, when each person lived here), not names or looks: the
people are made again from a sector's seed (sector.py). Dates are days from the template's first day.

The templates ship in common/resources/templates, named `<entity>_<n>.npz` (tools/template_format.py makes them): each
political entity has its own, and a sector takes one by its seed.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from functools import cache, cached_property
from typing import Any, Dict, List, Tuple

import numpy as np

from common.paths import resource_path
from universe.society.people.household import Heritage
from universe.society.people.person import Core, Person

TEMPLATE_START = datetime(660, 1, 2)  # the families come: the template's first day
TEMPLATE_END = datetime(760, 1, 1)
MINOR_AGE_DAYS = 16 * 365  # a minor lives in their mother's household


def template_slug(entity_name: str) -> str:
    """How a political entity's name is written in the names of its templates."""
    return entity_name.lower().replace(' ', '_').replace('-', '_')


@cache
def template_files(entity_name: str) -> List[str]:
    """The templates of a political entity, as the paths of their records, in a fixed order. An entity with none
    (a new one, until its templates are made) borrows all of them."""
    folder = resource_path('templates')
    names = sorted(name for name in os.listdir(folder) if name.endswith('.npz'))
    own = [name for name in names if name.startswith(template_slug(entity_name) + '_')]
    return [os.path.join(folder, name) for name in own or names]


@cache
def load_template(path: str) -> 'TemplateRecord':
    """The record of a template, read once for all the sectors made from it."""
    return TemplateRecord(path)


class TemplateRecord:
    """One template's arrays, read into memory once (an `.npz` unzips on every access)."""

    def __init__(self, path: str) -> None:
        with np.load(path) as loaded:
            self.data: Dict[str, Any] = {name: loaded[name] for name in loaded.files}

    @property
    def people(self) -> int:
        return len(self.data['dob'])

    def households_at(self, day: int) -> Tuple[np.ndarray, np.ndarray]:
        """Who is here on `day` (indices), and the household of each: a couple shares one, a minor their mother's."""
        data = self.data
        stays = data['stays']
        here = np.unique(stays[(stays[:, 1] <= day) & (stays[:, 2] > day), 0])
        household = np.arange(self.people, dtype=np.int64)
        couples = data['couples']
        active = couples[(couples[:, 2] <= day) & (couples[:, 3] > day)]
        household[active[:, 1]] = household[active[:, 0]]
        minors = here[(day - data['dob'][here]) < MINOR_AGE_DAYS]
        mothers = data['parents'][minors, 0]
        known = mothers >= 0
        household[minors[known]] = household[mothers[known]]
        return here, household[here]

    def population_at(self, day: int) -> int:
        stays = self.data['stays']
        return int(np.count_nonzero((stays[:, 1] <= day) & (stays[:, 2] > day)))

    def working_at(self, day: int) -> np.ndarray:
        jobs = self.data['jobs']
        return np.unique(jobs[(jobs[:, 2] <= day) & (jobs[:, 3] > day), 0])

    def holding_at(self, day: int, kinds: Tuple[str, ...]) -> np.ndarray:
        """The template people whose job on `day` is one of `kinds` (role kinds, as job_at gives them)."""
        jobs = self.data['jobs']
        wanted = [number + 1 for number, kind in enumerate(self.data['role_kinds']) if str(kind) in kinds]
        rows = jobs[(jobs[:, 2] <= day) & (jobs[:, 3] > day) & np.isin(jobs[:, 1], wanted), 0]
        return np.array([index for index in np.unique(rows)
                         if (job := self.job_at(int(index), day)) is not None and job[0] in kinds], dtype=np.int64)

    @staticmethod
    def block_of(household: np.ndarray, sector_seed: int, blocks: int) -> np.ndarray:
        """A household's block: a hash of its number and the sector's seed, modulo the number of blocks."""
        mixed = (household.astype(np.uint64) + np.uint64(sector_seed)) * np.uint64(0x9E3779B97F4A7C15)
        return ((mixed >> np.uint64(33)) % np.uint64(blocks)).astype(np.int64)

    @cached_property
    def _jobs_by_person(self) -> Tuple[np.ndarray, np.ndarray]:
        """The jobs sorted by who holds them, and that column: a list asks for hundreds of people at once."""
        jobs = self.data['jobs']
        ordered = jobs[np.argsort(jobs[:, 0], kind='stable')]
        return ordered, ordered[:, 0].copy()

    def job_at(self, index: int, day: int) -> Tuple[str, int] | None:
        """The kind of the role of the job that template person `index` holds on `day`, and its first day; else None."""
        jobs, owners = self._jobs_by_person
        rows = jobs[np.searchsorted(owners, index, 'left'):np.searchsorted(owners, index, 'right')]
        rows = rows[(rows[:, 2] <= day) & (rows[:, 3] > day)]
        if not len(rows):
            return None
        row = rows[np.argmax(rows[:, 2])]
        return str(self.data['role_kinds'][row[1] - 1]), int(row[2])

    def core_of(self, index: int, seed: int) -> Core:
        data = self.data
        traits = data['traits'][index]
        return Core(seed, data['longevity'][index] / 255, float(data['education'][index]),
                    Person.Pronoun(int(data['pronoun'][index])), float(traits[3]), float(traits[4]), float(traits[5]),
                    float(traits[0]), float(traits[1]), float(traits[2]), Person.Rising(int(data['rising'][index])),
                    tuple(float(value) for value in data['ideal'][index]))

    def heritage_of(self, index: int, seed_of: Any) -> Heritage | None:
        """What a child takes from its progenitors, who are told by their seeds (`seed_of` maps an index to one)."""
        given = self.data['heritage'][index]
        if given[0] < 0:
            return None
        return Heritage(Person.Rising(int(given[4])), seed_of(int(given[0])), seed_of(int(given[1])),
                        None if given[2] < 0 else seed_of(int(given[2])), seed_of(int(given[3])),
                        float(self.data['inherited_education'][index]))

    def born_into(self, index: int) -> bool:
        """Whether they were born in the template's society: the others came to it, whatever their age."""
        stays = self.data['stays']
        return bool(np.any((stays[:, 0] == index) & (stays[:, 1] == self.data['dob'][index])))

    def birth(self, index: int, origin: datetime) -> datetime:
        return origin + timedelta(days=int(self.data['dob'][index]))
