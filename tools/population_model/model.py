"""Calibration of the families of the portal bases (temp/ideas/families_plan.md): the household rules run on a synthetic
population, without the game's settlements, to fix their numbers before they are built in.

Run from anywhere:
    python tools/population_model.py world [--birth-rate R]   the whole population: growth, Family share, couples
    python tools/population_model.py calibrate                the birth rate that gives GROWTH
    python tools/population_model.py base [--birth-rate R]    a portal base from size 4 on: its natural population

Every person is simulated, a year at a time: the yearly chances stand for the dates the game draws once per event, with
the same statistics. The people are the game's Cores and the rules and numbers are the game's (household.py), so this
measures what the game does. Jobs are not modelled: the base's departures for want of a job are left out (an upper
bound).
"""

from __future__ import annotations

import argparse
import math
import os
import random
import sys
from typing import Dict, List, Optional, Tuple

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402,F401  (first: it loads the packages in the order the game does)
from universe.society.people.household import (BIRTH_RATE, CANDIDATES, NEVER_LOOKS_BELOW, RECOVERY,  # noqa: E402
                                               child_rising, compatibility_of, duration, fertility, wait_mean)
from universe.society.people.person import (DEPENDENT_AGE_MAX as STUDY_AGE, RISING_FAMILY_SHARE as FAMILY_SHARE,  # noqa
                                            UNIVERSITY_FROM, Person as GamePerson, core_of, physiognomy)
from universe.society.people.role import STUDENT_AGE_MAX as ADULT  # noqa: E402

FAMILY = GamePerson.Rising.FAMILY
COMMUNITY = GamePerson.Rising.COMMUNITY
GROWTH = 0.02  # the wished yearly growth of the whole population
STAFF = 159  # the staff of a size-4 portal base
SCHOOLS_AFTER = 6.5  # years from size 4 to size 5, when the base gets schools (median of the histories)
UNHAPPY_SHARE = 1 / 3  # of the separated partners, the share unhappy with their role (the game will know it)
START_POPULATION = 2000
YEARS = 140
MEASURE_FROM = 90


class Person:
    __slots__ = ('born', 'lifespan', 'rising', 'education', 'sexuality', 'sociability', 'empathy', 'look', 'wants',
                 'couple', 'looks_from', 'parents', 'children', 'here')

    def __init__(self, rng: random.Random, born: float, rising: GamePerson.Rising,
                 parents: Tuple[Person, ...] = ()) -> None:
        core = core_of(rng.getrandbits(63))
        self.born: float = born
        self.lifespan: float = core.lifespan
        self.rising: GamePerson.Rising = rising
        self.education: float = core.education
        self.sexuality: float = core.sexuality
        self.sociability: float = core.sociability100
        self.empathy: float = core.empathy100
        self.look: str = physiognomy(core.physiology)
        self.wants: str = physiognomy(core.attracted_to)
        self.couple: Optional[Couple] = None
        self.looks_from: float = born + ADULT  # not before this year
        self.parents: Tuple[Person, ...] = parents
        self.children: int = 0
        self.here: bool = True  # alive and living in the place simulated

    def age(self, year: float) -> float:
        return year - self.born


class Couple:
    __slots__ = ('a', 'b', 'start', 'end', 'children')

    def __init__(self, a: Person, b: Person, start: float, end: float) -> None:
        self.a, self.b, self.start, self.end = a, b, start, end
        self.children: int = 0


def compatibility(a: Person, b: Person, year: float) -> float:
    return compatibility_of(a.age(year) - b.age(year), (a.sexuality, b.sexuality), (a.empathy, b.empathy))


class Society:
    """The people of one place, a year at a time. A base keeps only its own: its couples form inside it, its Community
    children and its students leave, and so may a separated partner."""

    def __init__(self, rng: random.Random, birth_rate: float, base: bool = False) -> None:
        self.rng: random.Random = rng
        self.birth_rate: float = birth_rate
        self.base: bool = base
        self.people: List[Person] = []
        self.couples: List[Couple] = []
        self.ended: List[float] = []  # the durations of the couples that ended
        self.drawn: List[float] = []  # the durations drawn when the couples formed (a death may end them sooner)
        self.year: float = 0.0
        self.base_start: float = 0.0

    def _single(self, person: Person, recovery: bool) -> None:
        person.couple = None
        person.looks_from = max(person.looks_from, self.year + (RECOVERY if recovery else 0.0))

    def _end(self, couple: Couple) -> None:
        self.ended.append(self.year - couple.start)
        self.couples.remove(couple)
        for person in (couple.a, couple.b):
            if person.here:
                self._single(person, recovery=True)

    def _leave(self, person: Person) -> None:
        person.here = False
        if person.couple is not None:
            self._end(person.couple)

    def step(self) -> None:
        rng, year = self.rng, self.year
        for person in self.people:
            if person.here and person.age(year) >= person.lifespan:
                self._leave(person)
        for couple in list(self.couples):
            if year >= couple.end:
                self._end(couple)
                if self.base:  # a partner unhappy with their role may leave: chance 100% - sociability
                    for person in (couple.a, couple.b):
                        if person.here and rng.random() < UNHAPPY_SHARE * (1 - person.sociability / 100):
                            self._leave(person)
        born: List[Person] = []
        for couple in self.couples:
            older = max(couple.a.age(year), couple.b.age(year))
            if rng.random() < self.birth_rate * fertility(older):
                child = Person(rng, year + rng.random(), child_rising(couple.a.rising, couple.b.rising, rng),
                               (couple.a, couple.b))
                couple.children += 1
                couple.a.children += 1
                couple.b.children += 1
                if not self.base or child.rising is FAMILY:  # a base's Community children are raised elsewhere
                    born.append(child)
        self.people += born
        if self.base and year - self.base_start < SCHOOLS_AFTER:
            for person in self.people:
                if person.here and STUDY_AGE <= person.age(year) < STUDY_AGE + 1 \
                        and person.education >= UNIVERSITY_FROM:
                    self._leave(person)
        self._match()
        self.people = [person for person in self.people if person.here]
        self.year += 1

    def _match(self) -> None:
        """Each single who looks this year meets a few compatible singles and pairs with one, drawn by compatibility."""
        rng, year = self.rng, self.year
        singles: Dict[Tuple[str, str], List[Person]] = {}
        lookers: List[Person] = []
        for person in self.people:
            if person.here and person.couple is None and person.age(year) >= ADULT:
                singles.setdefault((person.look, person.wants), []).append(person)
                if person.sexuality >= NEVER_LOOKS_BELOW and year >= person.looks_from:
                    mean = wait_mean(person.sexuality, person.sociability)
                    if rng.random() < 1 / mean:
                        lookers.append(person)
        for person in lookers:
            if person.couple is not None:
                continue
            pool = singles.get((person.wants, person.look), [])
            met = [other for other in rng.sample(pool, min(CANDIDATES, len(pool)))
                   if other is not person and other.couple is None]
            if not met:
                continue
            weights = [compatibility(person, other, year) for other in met]
            other = rng.choices(met, weights=weights)[0]
            compat = compatibility(person, other, year)
            couple = Couple(person, other, year, year + duration(compat, rng))
            person.couple = other.couple = couple
            self.couples.append(couple)
            self.drawn.append(couple.end - year)


def _stable_ages(rng: random.Random, count: int) -> List[float]:
    """Ages drawn from the stable structure of a population growing at GROWTH."""
    weights = [math.exp(-GROWTH * age) for age in range(80)]
    return [rng.choices(range(80), weights=weights)[0] + rng.random() for _ in range(count)]


def run_world(birth_rate: float, seed: int = 1, years: int = YEARS, verbose: bool = True) -> Tuple[float, Society]:
    """The whole population from a stable start: returns the yearly growth measured from MEASURE_FROM on."""
    rng = random.Random(seed)
    world = Society(rng, birth_rate)
    world.people = [Person(rng, -age, FAMILY if rng.random() < FAMILY_SHARE else COMMUNITY)
                    for age in _stable_ages(rng, START_POPULATION)]
    sizes: List[int] = []
    for _ in range(years):
        world.step()
        sizes.append(len(world.people))
    growth = math.log(sizes[-1] / sizes[MEASURE_FROM]) / (years - 1 - MEASURE_FROM)
    if verbose:
        year = world.year
        young = [p for p in world.people if p.age(year) < ADULT]
        adults = [p for p in world.people if ADULT <= p.age(year) < 65]
        print(f"birth rate {birth_rate:.3f}: growth {100 * growth:.2f}% a year, population {sizes[MEASURE_FROM]} -> "
              f"{sizes[-1]}")
        print(f"  Family share: children {sum(p.rising is FAMILY for p in young) / len(young):.3f}, "
              f"all {sum(p.rising is FAMILY for p in world.people) / len(world.people):.3f} (aim {FAMILY_SHARE:.3f})")
        print(f"  adults in a couple: {sum(p.couple is not None for p in adults) / len(adults):.2f}; couples ended: "
              f"{len(world.ended)}, mean duration drawn {sum(world.drawn) / max(1, len(world.drawn)):.1f} years, lived "
              f"{sum(world.ended) / max(1, len(world.ended)):.1f} (the long ones still last)")
    return growth, world


def calibrate() -> float:
    """The birth rate that gives GROWTH, by bisection (each step a whole run)."""
    low, high = 0.1, 0.8
    for _ in range(8):
        middle = (low + high) / 2
        growth, _ = run_world(middle, verbose=False)
        print(f"  birth rate {middle:.3f}: growth {100 * growth:.2f}%")
        low, high = (middle, high) if growth < GROWTH else (low, middle)
    return (low + high) / 2


def run_base(birth_rate: float, seed: int = 1) -> None:
    """A size-4 portal base: STAFF adults of 25 to 60 taken from a world at its stable state, with their partners,
    their Family children not away to study, and the retired progenitors who come (chance: their empathy). Then the
    base alone, nobody moving in."""
    _, world = run_world(birth_rate, seed, years=100, verbose=False)
    rng = random.Random(seed + 1)
    year = world.year
    adults = [p for p in world.people if 25 <= p.age(year) < 60]
    staff = rng.sample(adults, STAFF)
    members: set[Person] = set(staff)
    members |= {p.couple.b if p.couple.a is p else p.couple.a for p in staff if p.couple is not None}
    for person in world.people:
        age = person.age(year)
        if age < ADULT and person.rising is FAMILY and any(parent in members for parent in person.parents) \
                and not (age >= STUDY_AGE and person.education >= UNIVERSITY_FROM):
            members.add(person)
    for person in list(members):
        for parent in person.parents:
            if parent.here and parent.age(year) >= 65 and rng.random() < parent.empathy / 100:
                members.add(parent)
    base = Society(rng, birth_rate, base=True)
    base.year = base.base_start = year
    base.people = list(members)
    for couple in world.couples:  # the couples of the base are those with both partners here
        if couple.a in members and couple.b in members:
            base.couples.append(couple)
    for person in members:
        if person.couple is not None and person.couple not in base.couples:
            person.couple = None
    marks = {0: 'size 4', 7: 'size 5 (median 6.5 years)', 47: 'size 6 (median 47 years)', 100: ''}
    for elapsed in range(101):
        if elapsed in marks:
            people = base.people
            children = sum(p.age(base.year) < ADULT for p in people)
            retirees = sum(p.age(base.year) >= 65 for p in people)
            adults = len(people) - children - retirees
            print(f"year {elapsed:3d}: {len(people):5d} people ({children} children, {adults}"
                  f" adults, {retirees} retirees)  {marks[elapsed]}")
        base.step()


def main_command() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('mode', choices=('world', 'calibrate', 'base'))
    parser.add_argument('--birth-rate', type=float, default=BIRTH_RATE)
    parser.add_argument('--seed', type=int, default=1)
    arguments = parser.parse_args()
    if arguments.mode == 'world':
        run_world(arguments.birth_rate, arguments.seed)
    elif arguments.mode == 'calibrate':
        rate = calibrate()
        print(f"birth rate for {100 * GROWTH:.1f}%: {rate:.3f}")
        run_world(rate, arguments.seed)
    else:
        run_base(arguments.birth_rate, arguments.seed)


if __name__ == '__main__':
    main_command()
