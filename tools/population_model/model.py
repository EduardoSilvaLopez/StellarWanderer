"""The household rules (household.py) run on synthetic populations, without the game's settlements: first to calibrate
their numbers (temp/ideas/families_plan.md), then to see what they make of a people.

    world, calibrate, base: every person a year at a time, the yearly chances standing for the dates the game draws once
    per event. Jobs are not modelled: the base's departures for want of a job are left out (an upper bound).
    isolated: household.py's own functions, event by event as residents.py runs them, on a population nobody leaves or
    joins, every child staying whoever raises it: what the household rules alone make of a people. The constants of
    household.py and person.py can be tried with other values without editing them (only those read when the rules
    run); window.py shows this mode.

See __main__.py for how to run it.
"""

from __future__ import annotations

import argparse
import ast
import heapq
import math
import os
import random
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

import universe.society.people.household as household
import universe.society.people.person as person_module
from universe.society.people.household import (BIRTH_RATE, CANDIDATES, NEVER_LOOKS_BELOW, RECOVERY, Birth,
                                               Couple as GameCouple, Life, births, child_rising, compatibility_of,
                                               duration, fertility, form, wait, wait_mean, years)
from universe.society.people.person import (DEPENDENT_AGE_MAX as STUDY_AGE, RISING_FAMILY_SHARE as FAMILY_SHARE,
                                            SECONDS_PER_YEAR, UNIVERSITY_FROM, Person as GamePerson, core_of,
                                            physiognomy)
from universe.society.people.role import STUDENT_AGE_MAX as ADULT
from universe.structure import seeds

FAMILY = GamePerson.Rising.FAMILY
COMMUNITY = GamePerson.Rising.COMMUNITY
GROWTH = 0.02  # the yearly growth `calibrate` aims at, and that of the age structure the runs start from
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


# region Isolated
ISOLATED_START = datetime(2300, 1, 1)  # any date: only the spans count
ISOLATED_POPULATION = 1000
ISOLATED_YEARS = 300
ISOLATED_CAP = 50_000  # the run stops when the population reaches it (the pairing slows as the singles grow)
ISOLATED_RUNS = 3
REPORT_EVERY = 25  # years
SNAPSHOT_YEARS = (100, 200, 300)  # the age structures shown
COMPLETED_AGE = 50  # nobody has a child from this age on (household.FERTILE): their count of children is final
SMOOTHING = 5  # years: the birth and death rates of the chart are means over this span
PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHART = os.path.join(PROJECT, 'temp', 'population', 'isolated.png')


class Islander:
    """A person of the closed population: their Life, and what the pairing needs of it at hand."""
    __slots__ = ('life', 'dob', 'sexuality', 'empathy', 'look', 'wants', 'couple', 'looks', 'alive', 'children',
                 'native')

    def __init__(self, life: Life, native: bool) -> None:
        core = life.core
        self.life: Life = life
        self.dob: float = (life.dob - ISOLATED_START).total_seconds() / SECONDS_PER_YEAR  # as compatibility() reads it
        self.sexuality: float = core.sexuality
        self.empathy: float = core.empathy100
        self.look: str = physiognomy(core.physiology)
        self.wants: str = physiognomy(core.attracted_to)
        self.couple: Optional[GameCouple] = None
        self.looks: int = 0  # the key of each draw of a look, as Resident.looks
        self.alive: bool = True
        self.children: int = 0
        self.native: bool = native  # born in the run: their whole life is known


class Island:
    """A closed population under the game's household rules, replayed as residents.py replays a settlement's residents,
    with the same seeds: nobody leaves but by death, and every child stays."""

    def __init__(self, seed: int, population: int) -> None:
        rng = random.Random(seed)
        self.now: datetime = ISOLATED_START
        self.events: List[Tuple[datetime, int, str, Any]] = []
        self.order: int = 0  # breaks the ties of the heap
        self.alive: Dict[int, Islander] = {}
        self.singles: Dict[Tuple[str, str], Dict[int, Islander]] = {}  # the adults with no partner, by (look, wants)
        self.births: int = 0  # since the last year's record
        self.deaths: int = 0
        self.completed: List[int] = []  # the lifetime children of the natives who died
        self.couple_children: Dict[int, int] = {}  # of each couple, by its seed
        self.ended_couples: List[int] = []  # the children of each couple that ended
        weights = [math.exp(-GROWTH * age) for age in range(80)]
        while len(self.alive) < population:
            core = core_of(rng.getrandbits(63))
            age = rng.choices(range(80), weights=weights)[0] + rng.random()
            if age < core.lifespan:
                self._arrive(Islander(Life(core, ISOLATED_START - years(age)), native=False))
        for islander in list(self.alive.values()):
            if islander.dob <= -ADULT:
                self._single(islander, after_couple=False)

    def _push(self, when: datetime, kind: str, subject: Any) -> None:
        heapq.heappush(self.events, (when, self.order, kind, subject))
        self.order += 1

    def _arrive(self, islander: Islander) -> None:
        self.alive[islander.life.seed] = islander
        self._push(islander.life.death, 'death', islander)
        if islander.life.age_at(self.now) < ADULT:
            self._push(islander.life.dob + years(ADULT), 'adult', islander)

    def _single(self, islander: Islander, after_couple: bool) -> None:
        islander.couple = None
        self.singles.setdefault((islander.look, islander.wants), {})[islander.life.seed] = islander
        gap: Optional[float] = wait(islander.life.core, after_couple,
                                    random.Random(seeds.derive(islander.life.seed, 'single here', islander.looks)))
        if gap is not None:
            self._push(self.now + years(gap), 'look', islander)

    def _look(self, me: Islander) -> None:
        if not me.alive or me.couple is not None:
            return
        rng = random.Random(seeds.derive(me.life.seed, 'meeting here', me.looks))
        me.looks += 1
        met: List[Islander] = [other for other in self.singles.get((me.wants, me.look), {}).values() if other is not me]
        if not met:
            self._single(me, after_couple=False)
            return
        weights = [compatibility_of(me.dob - other.dob, (me.sexuality, other.sexuality), (me.empathy, other.empathy))
                   for other in met]
        partner: Islander = rng.choices(met, weights=weights)[0]
        couple: GameCouple = form(me.life, partner.life, self.now)
        for islander in (me, partner):
            islander.couple = couple
            del self.singles[(islander.look, islander.wants)][islander.life.seed]
        self.couple_children[couple.seed] = 0
        if couple.separated:
            self._push(couple.end, 'couple end', couple)
        for birth in births(couple):
            if birth.child.dob > self.now:
                self._push(birth.child.dob, 'birth', (couple, birth))

    def _partners(self, couple: GameCouple) -> List[Islander]:
        """The partners still alive and still in this couple."""
        found = (self.alive.get(couple.first.seed), self.alive.get(couple.second.seed))
        return [islander for islander in found if islander is not None and islander.couple is couple]

    def _couple_ends(self, couple: GameCouple) -> None:
        partners = self._partners(couple)
        if len(partners) == 2:
            self.ended_couples.append(self.couple_children.pop(couple.seed))
            for islander in partners:
                self._single(islander, after_couple=True)

    def _birth(self, couple: GameCouple, birth: Birth) -> None:
        partners = self._partners(couple)
        if len(partners) < 2:
            return
        self._arrive(Islander(birth.child, native=True))
        self.births += 1
        self.couple_children[couple.seed] += 1
        for islander in partners:
            islander.children += 1

    def _die(self, me: Islander) -> None:
        me.alive = False
        del self.alive[me.life.seed]
        self.deaths += 1
        self.singles.get((me.look, me.wants), {}).pop(me.life.seed, None)
        if me.native:
            self.completed.append(me.children)
        couple, me.couple = me.couple, None
        if couple is not None:
            self.ended_couples.append(self.couple_children.pop(couple.seed))
            for partner in self._partners(couple):
                self._single(partner, after_couple=True)

    def run_until(self, until: datetime, cap: int) -> bool:
        """Every event before `until`; True if the population reached `cap` (the run stops at that instant)."""
        while self.events and self.events[0][0] < until:
            when, _, kind, subject = heapq.heappop(self.events)
            self.now = when
            if kind == 'death':
                self._die(subject)
            elif kind == 'look':
                self._look(subject)
            elif kind == 'couple end':
                self._couple_ends(subject)
            elif kind == 'birth':
                self._birth(*subject)
            elif kind == 'adult' and subject.alive:
                self._single(subject, after_couple=False)
            if len(self.alive) >= cap:
                return True
        self.now = until
        return False

    def ages(self) -> List[float]:
        return [islander.life.age_at(self.now) for islander in self.alive.values()]

    def coupled_share(self) -> float:
        adults = [islander for islander in self.alive.values() if islander.dob <= self.year() - ADULT]
        return sum(islander.couple is not None for islander in adults) / max(1, len(adults))

    def year(self) -> float:
        return (self.now - ISOLATED_START).total_seconds() / SECONDS_PER_YEAR

    def lifetime_children(self) -> List[int]:
        """The children of each native whose count is final: the dead, and the living past COMPLETED_AGE."""
        return self.completed + [islander.children for islander in self.alive.values()
                                 if islander.native and islander.life.age_at(self.now) >= COMPLETED_AGE]


class IslandRun:
    """What one run measured, a record a year."""

    def __init__(self, seed: int) -> None:
        self.seed: int = seed
        self.sizes: List[int] = []  # at the start of each year, the start included
        self.births: List[int] = []  # during each year
        self.deaths: List[int] = []
        self.coupled: List[float] = []  # the share of adults in a couple, at the end of each year
        self.snapshots: Dict[int, List[float]] = {}  # the ages, at SNAPSHOT_YEARS
        self.stopped: Optional[float] = None  # the year the cap was reached
        self.lifetime: List[int] = []
        self.per_couple: List[int] = []


def run_isolated(seed: int, population: int, span: int, cap: int,
                 progress: Optional[Callable[[int, int], None]] = None) -> IslandRun:
    """One run; `progress` is told each year done and the population."""
    island = Island(seed, population)
    result = IslandRun(seed)
    result.sizes.append(len(island.alive))
    for year in range(1, span + 1):
        capped = island.run_until(ISOLATED_START + years(year), cap)
        result.births.append(island.births)
        result.deaths.append(island.deaths)
        island.births = island.deaths = 0
        result.coupled.append(island.coupled_share())
        result.sizes.append(len(island.alive))
        if progress is not None:
            progress(year, len(island.alive))
        if year in SNAPSHOT_YEARS:
            result.snapshots[year] = island.ages()
        if capped:
            result.stopped = island.year()
            result.snapshots.setdefault(year, island.ages())
            break
    result.lifetime = island.lifetime_children()
    result.per_couple = island.ended_couples
    return result


def _distribution(counts: List[int], top: int = 6) -> str:
    """The shares of 0, 1 ... top+ in `counts`."""
    if not counts:
        return 'none yet'
    shares = [sum(count == n for count in counts) for n in range(top)] + [sum(count >= top for count in counts)]
    labels = [str(n) for n in range(top)] + [f'{top}+']
    return '  '.join(f'{label}: {100 * share / len(counts):4.1f}%' for label, share in zip(labels, shares))


def report_isolated(run: IslandRun) -> str:
    lines: List[str] = []
    lines.append(f"seed {run.seed}")
    lines.append("  year  population  growth/yr  births/1000  deaths/1000  adults in a couple")
    last = len(run.births)
    for year in list(range(0, last + 1, REPORT_EVERY)) + ([last] if last % REPORT_EVERY else []):
        if year == 0:
            lines.append(f"  {0:4d}  {run.sizes[0]:10d}")
            continue
        start = max(0, year - REPORT_EVERY) if year % REPORT_EVERY == 0 else year - year % REPORT_EVERY
        growth = math.log(run.sizes[year] / run.sizes[start]) / (year - start)
        mean_size = sum(run.sizes[start:year]) / (year - start)
        births_rate = 1000 * sum(run.births[start:year]) / (year - start) / mean_size
        deaths_rate = 1000 * sum(run.deaths[start:year]) / (year - start) / mean_size
        lines.append(f"  {year:4d}  {run.sizes[year]:10d}  {100 * growth:8.2f}%  {births_rate:11.1f}  {deaths_rate:11.1f}"
              f"  {100 * run.coupled[year - 1]:17.0f}%")
    if run.stopped is not None:
        lines.append(f"  stopped at year {run.stopped:.1f}: the population reached {run.sizes[-1]} (the cap)")
    lifetime = run.lifetime
    if lifetime:
        lines.append(f"  lifetime children of those born in the run ({len(lifetime)} with a final count): mean "
              f"{sum(lifetime) / len(lifetime):.2f}")
        lines.append(f"    {_distribution(lifetime)}")
    if run.per_couple:
        lines.append(f"  children per couple ({len(run.per_couple)} couples ended): mean "
              f"{sum(run.per_couple) / len(run.per_couple):.2f}")
        lines.append(f"    {_distribution(run.per_couple)}")
    for year, ages in sorted(run.snapshots.items()):
        bins = [sum(10 * n <= age < 10 * (n + 1) for age in ages) for n in range(10)]
        text = ' '.join(f'{10 * n}s {100 * count / len(ages):.0f}%' for n, count in enumerate(bins) if count)
        lines.append(f"  ages at year {year} (median {sorted(ages)[len(ages) // 2]:.0f}): {text}")
    return '\n'.join(lines)


def chart_isolated(runs: List[IslandRun], cap: int, path: str) -> None:
    """Three panels on a PNG: the population of every run (a log scale), the birth and death rates of the first, and its
    lifetime children."""
    import pygame
    pygame.font.init()
    surface_colour, ink, ink_soft, grid = (255, 255, 255), (25, 25, 25), (102, 102, 102), (230, 230, 230)
    series = [(37, 125, 224), (244, 114, 48), (0, 184, 148), (242, 166, 0), (238, 127, 172), (0, 138, 23)]
    width, height = 1600, 1000
    image = pygame.Surface((width, height))
    image.fill(surface_colour)
    title_font = pygame.font.SysFont('segoeui', 24, bold=True)
    font = pygame.font.SysFont('segoeui', 17)

    def text(content: str, x: float, y: float, colour: Tuple[int, int, int] = ink, anchor: str = 'topleft',
             which: Any = font) -> None:
        rendered = which.render(content, True, colour)
        rect = rendered.get_rect(**{anchor: (int(x), int(y))})
        image.blit(rendered, rect)

    def frame(left: int, top: int, right: int, bottom: int, title: str, x_label: str) -> None:
        text(title, left, top - 46, which=title_font)
        pygame.draw.line(image, ink_soft, (left, bottom), (right, bottom), 1)
        text(x_label, (left + right) / 2, bottom + 30, ink_soft, 'midtop')

    span = max(len(run.births) for run in runs)
    span_years = max(span, 1)

    # Population, log scale.
    left, top, right, bottom = 110, 80, width - 60, 470
    frame(left, top, right, bottom, f"Population of a closed people, {len(runs)} runs (log scale)", "years")
    low = min(min(run.sizes) for run in runs)
    high = max(max(run.sizes) for run in runs)
    floor, ceiling = math.log10(max(1, low) * 0.8), math.log10(max(high, cap if any(run.stopped for run in runs)
                                                                    else high) * 1.2)

    def ly(value: float) -> float:
        return bottom - (math.log10(max(value, 1)) - floor) / (ceiling - floor) * (bottom - top)

    def lx(year: float) -> float:
        return left + year / span_years * (right - left)

    for decade in range(int(floor), int(ceiling) + 1):
        for factor in (1, 2, 5):
            value = factor * 10 ** decade
            if floor <= math.log10(value) <= ceiling:
                y = ly(value)
                pygame.draw.line(image, grid, (left, y), (right, y), 1)
                text(f"{value:,}", left - 10, y, ink_soft, 'midright')
    for year in range(0, span + 1, REPORT_EVERY):
        text(str(year), lx(year), bottom + 6, ink_soft, 'midtop')
    for index, run in enumerate(runs):
        colour = series[index % len(series)]
        points = [(lx(year), ly(size)) for year, size in enumerate(run.sizes)]
        if len(points) > 1:
            pygame.draw.lines(image, colour, False, points, 2)
        end = points[-1]
        pygame.draw.circle(image, colour, end, 5)
        stop = f" (cap at year {run.stopped:.0f})" if run.stopped is not None else ""
        text(f"seed {run.seed}: {run.sizes[-1]:,}{stop}", end[0] - 10, end[1] - 8 - 20 * index, ink, 'bottomright')
    for index, run in enumerate(runs):  # the legend
        x = left + 20 + 170 * index
        pygame.draw.line(image, series[index % len(series)], (x, top + 14), (x + 24, top + 14), 2)
        text(f"seed {run.seed}", x + 32, top + 14, ink, 'midleft')

    # Birth and death rates of the first run.
    first = runs[0]
    left, top, right, bottom = 110, 600, 820, 920
    frame(left, top, right, bottom, f"Births and deaths per 1000 a year, seed {first.seed} ({SMOOTHING}-year means)",
          "years")
    rates: List[List[Tuple[int, float]]] = [[], []]
    for start in range(0, len(first.births) - SMOOTHING + 1, SMOOTHING):
        size = sum(first.sizes[start:start + SMOOTHING]) / SMOOTHING
        for which, counts in enumerate((first.births, first.deaths)):
            rates[which].append((start + SMOOTHING // 2, 1000 * sum(counts[start:start + SMOOTHING]) / SMOOTHING / size))
    peak = max([rate for line in rates for _, rate in line] + [1.0]) * 1.1
    for tick in range(0, int(peak) + 1, 10):
        y = bottom - tick / peak * (bottom - top)
        pygame.draw.line(image, grid, (left, y), (right, y), 1)
        text(str(tick), left - 10, y, ink_soft, 'midright')
    for year in range(0, len(first.births) + 1, 50):
        text(str(year), left + year / max(1, len(first.births)) * (right - left), bottom + 6, ink_soft, 'midtop')
    for which, (line, name) in enumerate(zip(rates, ('births', 'deaths'))):
        points = [(left + year / max(1, len(first.births)) * (right - left), bottom - rate / peak * (bottom - top))
                  for year, rate in line]
        if len(points) > 1:
            pygame.draw.lines(image, series[which], False, points, 2)
        if points:
            text(name, points[-1][0] + 8, points[-1][1], ink, 'midleft')
        x = left + 20 + 120 * which
        pygame.draw.line(image, series[which], (x, top + 14), (x + 24, top + 14), 2)
        text(name, x + 32, top + 14, ink, 'midleft')

    # Lifetime children of the first run.
    left, top, right, bottom = 920, 600, width - 60, 920
    counts = first.lifetime
    frame(left, top, right, bottom, f"Lifetime children of those born in the run, seed {first.seed}",
          f"children ({len(counts)} people with a final count)")
    labels = [str(n) for n in range(6)] + ['6+']
    shares = [sum(count == n for count in counts) for n in range(6)] + [sum(count >= 6 for count in counts)]
    total = max(1, len(counts))
    top_share = max([share / total for share in shares] + [0.01]) * 1.15
    slot = (right - left) / len(labels)
    for index, (label, share) in enumerate(zip(labels, shares)):
        bar_height = share / total / top_share * (bottom - top)
        x = left + index * slot + slot * 0.2
        pygame.draw.rect(image, series[0], (x, bottom - bar_height, slot * 0.6, bar_height),
                         border_top_left_radius=4, border_top_right_radius=4)
        text(f"{100 * share / total:.0f}%", x + slot * 0.3, bottom - bar_height - 4, ink, 'midbottom')
        text(label, x + slot * 0.3, bottom + 6, ink_soft, 'midtop')
    if counts:
        text(f"mean {sum(counts) / len(counts):.2f}", right, top - 14, ink, 'topright')

    os.makedirs(os.path.dirname(path), exist_ok=True)
    pygame.image.save(image, path)


# The constants the rules read while they run, which can be tried with other values: (module, name).
TUNABLE: List[Tuple[Any, str]] = [(household, name) for name in (
    'BIRTH_RATE', 'FERTILE', 'PREGNANCY', 'SINGLE_WAIT', 'NEVER_LOOKS_BELOW', 'RECOVERY', 'COUPLE_MEAN',
    'TYPICAL_COMPATIBILITY')] + [(person_module, name) for name in ('LIFESPAN_MEAN', 'LIFESPAN_SPREAD')]
GAME_VALUES: Dict[str, Any] = {name: getattr(module, name) for module, name in TUNABLE}  # as the game has them
# What each one means, for the window's tooltips. Keep them true when the rules of household.py or person.py change.
EXPLANATIONS: Dict[str, str] = {
    'BIRTH_RATE': "Births a year of a couple at full fertility, when the older partner is 20 to 29: 1 / this is the "
                  "mean years between two children. Fertility then falls: to 30% of this at 40, to almost nothing at 50 (that curve "
                  "is fixed). It must stay under 1 / PREGNANCY.",
    'FERTILE': "(first, last) ages, in years: a couple has children from when both partners are at least the first "
               "age until the older one reaches the last.",
    'PREGNANCY': "The least time, in years, between two births of the same couple. The births are drawn so that, at "
                 "full fertility, the mean stays BIRTH_RATE: this spaces the children out rather than lowering "
                 "their number.",
    'SINGLE_WAIT': "Mean years a single waits before looking for a partner, for somebody of average sexuality and "
                   "sociability (50 each). Both at 100 halve it, both at 0 double it. Each wait is drawn at random "
                   "around the mean, so many are short and some very long.",
    'NEVER_LOOKS_BELOW': "Sexuality (0 to 100, spread evenly among people) under which a person never looks for a partner: "
                         "20 means 20% of people. They can still be chosen by somebody who looks.",
    'RECOVERY': "Years after a couple ends (a separation or the partner's death) before the person starts waiting "
                "to look again (SINGLE_WAIT).",
    'COUPLE_MEAN': "Mean years a couple lasts before separating, for a couple of typical compatibility. Durations "
                   "are drawn at random around it: most couples end early, a few last a lifetime. A death may end a "
                   "couple sooner.",
    'TYPICAL_COMPATIBILITY': "The compatibility at which couples last COUPLE_MEAN on average; a couple's mean is "
                             "COUPLE_MEAN x its compatibility / this. Compatibility (about 0 to 1.25) falls with the "
                             "age gap and the difference of sexuality, and rises with both partners' empathy. "
                             "Raising this shortens every couple.",
    'LIFESPAN_MEAN': "The mean lifespan, in years. Lifespans follow a bell curve around it.",
    'LIFESPAN_SPREAD': "The spread (standard deviation) of the lifespans, in years: about two thirds of people die "
                       "within this many years of LIFESPAN_MEAN.",
}


def set_constant(name: str, value: Any) -> None:
    """Gives a constant of household.py or person.py another value, in this process only."""
    module = next((each for each in (household, person_module) if name.isupper() and hasattr(each, name)), None)
    if module is None:
        raise ValueError(f"no constant {name} in household.py or person.py")
    setattr(module, name, value)


def header(population: int, span: int, cap: int, runs: int) -> str:
    changed = [f"{name} {getattr(module, name)!r} (game {GAME_VALUES[name]!r})" for module, name in TUNABLE
               if getattr(module, name) != GAME_VALUES[name]]
    return (f"a closed population of {population}, {span} years, cap {cap:,}, {runs} runs; "
            + (f"changed: {', '.join(changed)}" if changed else "the game's constants"))


def isolated(population: int, span: int, cap: int, runs: int, seed: int, chart: str) -> None:
    print(header(population, span, cap, runs))
    results: List[IslandRun] = []
    for index in range(runs):
        result = run_isolated(seed + index, population, span, cap)
        print('\n' + report_isolated(result))
        results.append(result)
    chart_isolated(results, cap, chart)
    print(f"\nchart: {chart}")
# endregion


def main_command() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('mode', choices=('world', 'calibrate', 'base', 'isolated'))
    parser.add_argument('--birth-rate', type=float, default=BIRTH_RATE)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--population', type=int, default=ISOLATED_POPULATION)
    parser.add_argument('--years', type=int, default=ISOLATED_YEARS)
    parser.add_argument('--cap', type=int, default=ISOLATED_CAP)
    parser.add_argument('--runs', type=int, default=ISOLATED_RUNS)
    parser.add_argument('--chart', default=CHART)
    parser.add_argument('--set', action='append', default=[], metavar='NAME=VALUE',
                        help='isolated: a constant of household.py or person.py, e.g. --set BIRTH_RATE=0.3')
    arguments = parser.parse_args()
    if arguments.mode == 'isolated':
        for setting in arguments.set:
            name, _, literal = setting.partition('=')
            set_constant(name, ast.literal_eval(literal))
        isolated(arguments.population, arguments.years, arguments.cap, arguments.runs, arguments.seed, arguments.chart)
    elif arguments.mode == 'world':
        run_world(arguments.birth_rate, arguments.seed)
    elif arguments.mode == 'calibrate':
        rate = calibrate()
        print(f"birth rate for {100 * GROWTH:.1f}%: {rate:.3f}")
        run_world(rate, arguments.seed)
    else:
        run_base(arguments.birth_rate, arguments.seed)

