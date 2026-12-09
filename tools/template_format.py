"""A prototype of the compact record of a societal template (temp/ideas/megapolis_generation_plan.md): what a template
keeps of a replayed society so that it can be read at any date without replaying it, as arrays of numbers. Run from the
project root:

    python -m tools.template_format export FILE [--share 0.015] [--seed 0]   replay one template and write FILE (.npz)
    python -m tools.template_format read FILE                                 sizes, and the time to read a block
    python -m tools.template_format verify FILE                               the record against the replay's answers

The record is a selection: sex, the few traits that drove the society's choices, when each person lived here, their
parents, their couples, their jobs. Names, looks, childhood and the chronicle are not in it: they are made again, from
the sector's seed, for the people looked at. Dates are days from the template's first day.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime
from typing import Any, Dict, List, Tuple

import numpy as np

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import main as game_main  # noqa: E402,F401  (first: it loads the packages in the order the game does)
from tools import societal_template  # noqa: E402
from tools.population_model import full  # noqa: E402
from universe.artifacts.settlements.outpost import Outpost  # noqa: E402
from universe.society.people.household import years  # noqa: E402

NEVER = 2 ** 30  # a day that does not come
MINOR_AGE_DAYS = 16 * 365
CHECK_YEARS = (3, 5, 20, 40, 70, 99)


def _day(when: datetime) -> int:
    return (when - societal_template.CUT_OFF).days


def export(path: str, share: float, seed: int) -> None:
    """Replays a template to its end and writes its compact record."""
    societal_template.TemplateQuarter.SHARE = share
    planet = full._world()
    gap = societal_template.EARLIER_GAP
    dates: List[datetime] = [societal_template.CUT_OFF - years(gap * (Outpost.HAVEN_FROM_SIZE - 1 - n))
                             for n in range(Outpost.HAVEN_FROM_SIZE)]
    template = societal_template.TemplateQuarter(planet, full.FIRST_NUMBER + seed, None, dates)
    staffing = template.staffing
    residents = staffing.residents
    checks: Dict[int, Tuple[List[int], List[int]]] = {}  # the replay's own answer at some dates, to verify against
    for check_year in CHECK_YEARS:
        when = societal_template.CUT_OFF + years(check_year)
        staffing.advance(when)
        here = [seed for seed, resident in residents.here.items() if resident.life.dob <= when]
        working = [seed for seed in here
                   if residents.here[seed].person is not None and residents.here[seed].person.retirement_at > when]
        checks[check_year] = (here, working)
    staffing.advance(societal_template.END)
    people = list(residents.by_seed.values())
    index: Dict[int, int] = {person.life.seed: n for n, person in enumerate(people)}
    count = len(people)
    reason = np.zeros(count, np.uint8)
    parents = np.full((count, 2), -1, np.int32)
    events = residents.history + residents.chronicle
    reasons: Dict[str, int] = {}
    events = [event for event in events if all(seed in index for seed in event[2])]  # others lived elsewhere
    changes: List[Tuple[int, int, int]] = []  # (person, day, +1 comes / -1 goes)
    quits: Dict[int, List[int]] = {}
    births: List[Tuple[int, int]] = []
    for when, kind, seeds, _ in events:
        if kind == 'moved in' or kind == 'return':
            changes.append((index[seeds[0]], _day(when), 1))
        elif kind == 'birth':
            child = index[seeds[0]]
            parents[child] = (index[seeds[1]], index[seeds[2]])
            births.append((child, _day(when)))
        elif kind == 'quit':
            quits.setdefault(index[seeds[0]], []).append(_day(when))
    first_day: Dict[int, int] = {}
    for person, day, _ in sorted(changes, key=lambda change: change[1]):
        first_day.setdefault(person, day)
    for child, day in sorted(births, key=lambda birth: birth[1]):  # a child born before their family came comes with it
        day = max([day] + [first_day[int(parent)] for parent in parents[child] if int(parent) in first_day])
        changes.append((child, day, 1))
        first_day.setdefault(child, day)
    for when, resident, why in residents.departures:
        changes.append((index[resident.life.seed], _day(when), -1))
        reason[index[resident.life.seed]] = reasons.setdefault(why, len(reasons) + 1)
    for when, resident in residents.deaths:
        changes.append((index[resident.life.seed], _day(when), -1))
    for when, person in staffing.arrests:  # an arrested resident is gone without a departure
        if person.seed in index:
            changes.append((index[person.seed], _day(when), -1))
    stays: List[Tuple[int, int, int]] = []
    open_stay: Dict[int, int] = {}
    for person, day, step in sorted(changes, key=lambda change: (change[1], change[2])):
        if step > 0:
            open_stay.setdefault(person, day)
        elif person in open_stay:
            stays.append((person, open_stay.pop(person), day))
    stays.extend((person, day, NEVER) for person, day in open_stay.items())
    cores = [person.life.core for person in people]
    arrays: Dict[str, Any] = {
        'dob': np.array([_day(person.life.dob) for person in people], np.int32),
        'stays': np.array(stays, np.int32).reshape(-1, 3), 'reason': reason, 'parents': parents,
        'pronoun': np.array([core.pronoun.value for core in cores], np.uint8),
        'education': np.array([min(255, round(core.education)) for core in cores], np.uint8),
        'traits': np.array([(core.empathy100, core.sociability100, core.loyalty100, core.physiology,
                             core.attracted_to, core.sexuality) for core in cores],
                           np.float32).clip(0, 100).round().astype(np.uint8),
    }
    open_couples: Dict[frozenset, int] = {}
    couples: List[Tuple[int, int, int, int]] = []
    for when, kind, seeds, _ in sorted(events, key=lambda event: event[0]):
        if kind == 'couple':
            open_couples[frozenset(seeds)] = len(couples)
            couples.append((index[seeds[0]], index[seeds[1]], _day(when), NEVER))
        elif kind in ('separation', 'widowed'):
            found = open_couples.pop(frozenset(seeds), None)
            if found is not None:
                couples[found] = couples[found][:3] + (_day(when),)
    arrays['couples'] = np.array(couples, np.int32).reshape(-1, 4)
    arrays['longevity'] = np.array([round(core.longevity * 255) for core in cores], np.uint8)
    ideal = np.array([core.ideal_role_dimensions for core in cores], np.float32)
    arrays['ideal'] = ideal.clip(0, 100).round().astype(np.uint8)
    arrays['rising'] = np.array([core.rising.value for core in cores], np.uint8)
    heritage = np.full((count, 5), -1, np.int32)  # race_of, name_language_of, surname_of, surname_language_of, rising
    inherited = np.zeros(count, np.uint8)
    for n, person in enumerate(people):
        given = person.life.heritage
        if given is not None and all(seed in index for seed in (given.race_of, given.name_language_of,
                                                                given.surname_language_of)):
            surname = -1 if given.surname_of is None else index.get(given.surname_of, -1)
            heritage[n] = (index[given.race_of], index[given.name_language_of], surname,
                           index[given.surname_language_of], given.rising.value)
            inherited[n] = min(255, round(given.education))
    arrays['heritage'], arrays['inherited_education'] = heritage, inherited
    roles: Dict[str, int] = {}
    jobs: List[Tuple[int, int, int, int]] = []
    for person in staffing.everyone:
        if person.seed in index:
            role = roles.setdefault(person.role.seed_kind, len(roles) + 1)
            who, start = index[person.seed], _day(person.hired_at)
            end = min([_day(person.retirement_at)] + [day for day in quits.get(who, []) if day > start])
            jobs.append((who, role, start, end))
    arrays['jobs'] = np.array(jobs, np.int32).reshape(-1, 4)
    arrays['role_kinds'] = np.array(sorted(roles, key=roles.get))
    for check_year, (here, working) in checks.items():
        arrays[f'check_here_{check_year}'] = np.array(sorted(index[seed] for seed in here), np.int32)
        arrays[f'check_working_{check_year}'] = np.array(sorted(index[seed] for seed in working), np.int32)
    np.savez_compressed(path, **arrays)
    raw = sum(array.nbytes for array in arrays.values())
    print(f"{count} people, {len(couples)} couples, {len(jobs)} jobs: {raw / 1e6:.2f} MB raw, "
          f"{os.path.getsize(path) / 1e6:.2f} MB zipped ({os.path.basename(path)})")


def households_at(data: Any, day: int) -> Tuple[np.ndarray, np.ndarray]:
    """Who is here on `day`, and the household of each: a couple shares one, a minor takes their mother's."""
    stays = data['stays']
    here = np.unique(stays[(stays[:, 1] <= day) & (stays[:, 2] > day), 0])
    household = np.arange(len(data['dob']), dtype=np.int64)
    couples = data['couples']
    active = couples[(couples[:, 2] <= day) & (couples[:, 3] > day)]
    household[active[:, 1]] = household[active[:, 0]]
    minors = here[(day - data['dob'][here]) < MINOR_AGE_DAYS]
    mothers = data['parents'][minors, 0]
    known = mothers >= 0
    household[minors[known]] = household[mothers[known]]
    return here, household[here]


def block_of(household: np.ndarray, sector_seed: int, blocks: int) -> np.ndarray:
    """A household's block: a hash of its number and the sector's seed, modulo the number of blocks."""
    mixed = (household.astype(np.uint64) + np.uint64(sector_seed)) * np.uint64(0x9E3779B97F4A7C15)
    return ((mixed >> np.uint64(33)) % np.uint64(blocks)).astype(np.int64)


def read(path: str) -> None:
    data = dict(np.load(path))  # read once: an .npz unzips on every access
    print({name: f"{array.nbytes / 1e6:.2f} MB" for name, array in data.items()})
    for years_in in (0, 20, 40, 70, 100):
        day = min(int(years_in * 365.25), _day(societal_template.END))
        started = time.perf_counter()
        here, household = households_at(data, day)
        blocks = max(1, len(here) // 50)
        block = block_of(household, 12345, blocks)
        mine = here[block == 3]
        spent = (time.perf_counter() - started) * 1000
        print(f"year {years_in:3d}: {len(here):6d} people, {len(set(household.tolist())):6d} households, "
              f"{blocks:4d} blocks, block 3 has {len(mine)} people, read in {spent:.1f} ms")


def working_at(data: Any, day: int) -> np.ndarray:
    jobs = data['jobs']
    return np.unique(jobs[(jobs[:, 2] <= day) & (jobs[:, 3] > day), 0])


def verify(path: str) -> None:
    """The record against what the replay said at the dates of CHECK_YEARS."""
    data = dict(np.load(path))
    for check_year in CHECK_YEARS:
        day = _day(societal_template.CUT_OFF + years(check_year))
        here = households_at(data, day)[0]
        working = np.intersect1d(working_at(data, day), here)
        for name, mine, theirs in (('here', here, data[f'check_here_{check_year}']),
                                   ('working', working, data[f'check_working_{check_year}'])):
            missing, extra = len(np.setdiff1d(theirs, mine)), len(np.setdiff1d(mine, theirs))
            print(f"year {check_year:3d} {name:8s}: replay {len(theirs):6d}, record {len(mine):6d}, "
                  f"only in the replay {missing}, only in the record {extra}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('mode', choices=('export', 'read', 'verify'))
    parser.add_argument('file')
    parser.add_argument('--share', type=float, default=0.015)
    parser.add_argument('--seed', type=int, default=0)
    arguments = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    if arguments.mode == 'export':
        export(arguments.file, arguments.share, arguments.seed)
    elif arguments.mode == 'read':
        read(arguments.file)
    else:
        verify(arguments.file)


if __name__ == '__main__':
    main()
