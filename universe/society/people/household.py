"""The households of the settlements where people live with their families (a portal base from size 4): who forms a
couple with whom, for how long, the children they have and who raises them.

Pure rules over plain data: no Person is made (a person is known by their Core until shown) and nothing is saved. Each
event draws once, from its own seed, the dates of what follows, so that a change in one life shifts no other. The
staffing replay (staffing.py) puts the households on its clock; `past` replays the life of somebody who comes from
outside. tools/population_model runs the same rules on a whole population, to see what the numbers below make of a
people (it set the share raised in a Family to two thirds). The design is in common/design/population.md.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import List, Optional, Protocol, Tuple

from universe.society.people.person import (DEPENDENT_AGE_MAX, SECONDS_PER_YEAR, UNIVERSITY_FROM, Core, Looks, Person,
                                            core_of, physiognomy)
from universe.society.people.role import RETIREMENT_AGE_MIN, STUDENT_AGE_MAX
from universe.structure import seeds

FERTILE = (STUDENT_AGE_MAX, 50)  # years: the ages at which both progenitors can have a child
BIRTH_RATE = 0.27  # births a couple-year at the most fertile ages
PREGNANCY = 1.0  # years: the least time between two births of a couple
SINGLE_WAIT = 5.0  # mean years a single waits before the next couple, at average sexuality and sociability
NEVER_LOOKS_BELOW = 20  # sexuality under which a person never looks for a partner
RECOVERY = 2.0  # years without looking after a couple ends
COUPLE_MEAN = 15.0  # mean years a couple lasts, at typical compatibility
TYPICAL_COMPATIBILITY = 0.44  # the mean compatibility of the couples when they form (measured by the tool)
SAME_RISING_KEEPS = 0.9  # couples of one Rising raise their children their own way...
MIXED_FAMILY = 0.575  # ...and mixed ones raise them in a Family at this rate: together they keep two thirds in Families
CANDIDATES = 12  # compatible singles a looking person meets
PARTNER_AGE_SPREAD = 12.0  # years: the ages of the people met outside, a gauss around one's own
LOWER_PHYSIOLOGY_MAIN = 0.75  # the chance that the progenitor with the lower physiology is the Main Progenitor
SURNAME_OF_MAIN = 0.6  # a child's surname is the Main Progenitor's at this rate, the other's at the next, else new
SURNAME_OF_OTHER = 0.2
LANGUAGE_OF_MAIN = 0.66  # each name's language is the Main Progenitor's at this rate, else the other's
EDUCATION_LEAN = 0.5  # how far a child's education leans to its progenitors' (keeps 30% at university)
PROGENITOR_AGES = (22, 42)  # years: the age of each progenitor of somebody from outside at their birth


def years(span: float) -> timedelta:
    return timedelta(seconds=span * SECONDS_PER_YEAR)


@dataclass(frozen=True)
class Heritage:
    """What a child born in a household takes from its progenitors, each part as the seed of the progenitor it comes
    from: who raises it, its ethnicity, the language of its name, and its surname (None: a new one, in the language of
    `surname_language_of`); and its education, its own leaning to theirs."""
    rising: Person.Rising
    race_of: int
    name_language_of: int
    surname_of: Optional[int]
    surname_language_of: int
    education: float


@dataclass(frozen=True)
class Life:
    """A person as the households know them: their Core, when they were born, for a child born in a household their
    Heritage (None: drawn as for anybody), and the looks or the degree their Core was drawn with (core_of), if any,
    which their Person must repeat."""
    core: Core
    dob: datetime
    heritage: Optional[Heritage] = None
    looks: Optional[Looks] = None
    degree: bool = False

    @property
    def seed(self) -> int:
        return self.core.seed

    @property
    def rising(self) -> Person.Rising:
        return self.heritage.rising if self.heritage else self.core.rising

    @property
    def education(self) -> float:
        return self.heritage.education if self.heritage else self.core.education

    @property
    def death(self) -> datetime:
        return self.dob + years(self.core.lifespan)

    def age_at(self, when: datetime) -> float:
        return (when - self.dob).total_seconds() / SECONDS_PER_YEAR


@dataclass(frozen=True)
class Couple:
    """Two people from `start` to `end`, which is their separation (`separated`) or the first death."""
    seed: int
    first: Life
    second: Life
    start: datetime
    end: datetime
    separated: bool

    def other(self, life: Life) -> Life:
        return self.second if life.seed == self.first.seed else self.first


@dataclass(frozen=True)
class Birth:
    """The `order`th child of a couple, with the seed of its Main Progenitor, who keeps it if the couple separates. A
    child raised by the Community has none: the one drawn holds one third of its custody, the State the other two."""
    child: Life
    couple_seed: int
    order: int
    main_progenitor: int


@dataclass
class Household:
    """Who comes to live in a settlement with `head` at `arrival`: their partner, the children who live with them and
    the retired progenitors who follow them. `couples` and `births` are the whole history behind it (the head's, and the
    partner's before they met), kept for the relatives who live elsewhere."""
    head: Life
    arrival: datetime
    partner: Optional[Life] = None
    children: List[Life] = field(default_factory=list)
    progenitors: List[Life] = field(default_factory=list)
    couples: List[Couple] = field(default_factory=list)
    births: List[Birth] = field(default_factory=list)

    @property
    def members(self) -> List[Life]:
        """Everybody who comes, the head first."""
        return [self.head] + ([self.partner] if self.partner else []) + self.children + self.progenitors


# region Rules
def wait_mean(sexuality: float, sociability: float) -> float:
    """Mean years a single waits before looking for a partner: shorter with more sexuality and sociability."""
    return SINGLE_WAIT * 2 ** ((100 - sexuality - sociability) / 100)


def wait(core: Core, after_couple: bool, rng: random.Random) -> Optional[float]:
    """Years until a single looks for a partner again; None if they never do."""
    if core.sexuality < NEVER_LOOKS_BELOW:
        return None
    return (RECOVERY if after_couple else 0.0) + rng.expovariate(1 / wait_mean(core.sexuality, core.sociability100))


class Looking(Protocol):
    """Anybody with a physiology and an attraction: a Core, a Person, the pilot's identity."""
    @property
    def physiology(self) -> float: ...

    @property
    def attracted_to(self) -> float: ...


def compatible(a: Looking, b: Looking) -> bool:
    """Whether each one is attracted to how the other looks: a couple, the pilot's Ex (contact.py)."""
    return physiognomy(a.attracted_to) == physiognomy(b.physiology) \
        and physiognomy(b.attracted_to) == physiognomy(a.physiology)


def compatibility_of(age_gap: float, sexualities: Tuple[float, float], empathies: Tuple[float, float]) -> float:
    """From about 0 to 1.25: falls with the age gap (a soft limit) and the sexuality difference, rises with empathy."""
    return math.exp(-abs(age_gap) / 10) * (1 - abs(sexualities[0] - sexualities[1]) / 200) \
        * (0.75 + (empathies[0] + empathies[1]) / 400)


def compatibility(a: Life, b: Life) -> float:
    return compatibility_of((a.dob - b.dob).total_seconds() / SECONDS_PER_YEAR,
                            (a.core.sexuality, b.core.sexuality), (a.core.empathy100, b.core.empathy100))


def duration(compatibility_value: float, rng: random.Random) -> float:
    """Years a couple will last if no death ends it first: an exponential law, so that most end early and good ones
    last, with a mean that grows with the compatibility."""
    return rng.expovariate(TYPICAL_COMPATIBILITY / (COUPLE_MEAN * max(compatibility_value, 1e-3)))


def fertility(age: float) -> float:
    """Births a couple-year, relative to BIRTH_RATE, by the age of the older progenitor: most when young, rare after
    40."""
    if not FERTILE[0] <= age < FERTILE[1]:
        return 0.0
    if age < 30:
        return 1.0
    if age < 40:
        return 1.0 - 0.07 * (age - 30)
    return 0.3 - 0.03 * (age - 40)


def child_rising(a: Person.Rising, b: Person.Rising, rng: random.Random) -> Person.Rising:
    """Who raises a child: a couple of one Rising mostly their own way, a mixed one by MIXED_FAMILY."""
    if a is not b:
        return Person.Rising.FAMILY if rng.random() < MIXED_FAMILY else Person.Rising.COMMUNITY
    if rng.random() < SAME_RISING_KEEPS:
        return a
    return Person.Rising.COMMUNITY if a is Person.Rising.FAMILY else Person.Rising.FAMILY


def birth_dates(couple: Couple, rng: random.Random) -> List[datetime]:
    """When the children of a couple are born, while it lasts: a Poisson process thinned by the fertility of the older
    progenitor, with PREGNANCY between two births. Its rate keeps BIRTH_RATE births a year at full fertility."""
    rate: float = 1 / (1 / BIRTH_RATE - PREGNANCY)
    older: Life = min(couple.first, couple.second, key=lambda life: life.dob)
    end: datetime = min(couple.end, older.dob + years(FERTILE[1]))
    when: datetime = max(couple.start, couple.first.dob + years(FERTILE[0]), couple.second.dob + years(FERTILE[0]))
    result: List[datetime] = []
    while True:
        when += years(rng.expovariate(rate))
        if when >= end:
            return result
        if rng.random() < fertility(older.age_at(when)):
            result.append(when)
            when += years(PREGNANCY)


def main_progenitor(couple: Couple, rng: random.Random) -> Life:
    """Leans to the progenitor with the lower physiology (the female side), not always."""
    lower, higher = sorted((couple.first, couple.second), key=lambda life: life.core.physiology)
    return lower if rng.random() < LOWER_PHYSIOLOGY_MAIN else higher


def heritage(main: Life, other: Optional[Life], rising: Person.Rising, own_education: float,
             rng: random.Random) -> Heritage:
    """What a child takes from its progenitors; with no other progenitor, everything from the Main one. Its education
    is its own draw, shifted by EDUCATION_LEAN of how far its progenitors' mean is from the middle."""
    progenitors: List[Life] = [main] if other is None else [main, other]
    mean: float = sum(life.education for life in progenitors) / len(progenitors)
    education: float = min(100.0, max(0.0, own_education + EDUCATION_LEAN * (mean - 50)))
    if other is None:
        return Heritage(rising, main.seed, main.seed, main.seed if rng.random() < SURNAME_OF_MAIN else None, main.seed,
                        education)
    draw: float = rng.random()
    surname_of: Optional[int] = main.seed if draw < SURNAME_OF_MAIN \
        else other.seed if draw < SURNAME_OF_MAIN + SURNAME_OF_OTHER else None
    return Heritage(rising,
                    race_of=rng.choice((main.seed, other.seed)),
                    name_language_of=main.seed if rng.random() < LANGUAGE_OF_MAIN else other.seed,
                    surname_of=surname_of,
                    surname_language_of=surname_of if surname_of is not None
                    else main.seed if rng.random() < LANGUAGE_OF_MAIN else other.seed,
                    education=education)
# endregion


# region Events
def couple_seed(a: Life, b: Life, start: datetime) -> int:
    """The same whoever looked for whom; the start tells apart two couples of the same people (their children too)."""
    return seeds.derive(min(a.seed, b.seed), 'couple', max(a.seed, b.seed), start.isoformat())


def form(a: Life, b: Life, start: datetime) -> Couple:
    """The couple of `a` and `b` from `start`, with its end drawn once."""
    seed: int = couple_seed(a, b, start)
    separation: datetime = start + years(duration(compatibility(a, b), random.Random(seeds.derive(seed, 'duration'))))
    death: datetime = min(a.death, b.death)
    return Couple(seed, a, b, start, min(separation, death), separation < death)


def births(couple: Couple) -> List[Birth]:
    """The children of a couple, each drawn from its own seed."""
    result: List[Birth] = []
    for order, when in enumerate(birth_dates(couple, random.Random(seeds.derive(couple.seed, 'births')))):
        rng = random.Random(seeds.derive(couple.seed, 'birth', order))
        main: Life = main_progenitor(couple, rng)
        rising: Person.Rising = child_rising(couple.first.rising, couple.second.rising, rng)
        child_seed: int = seeds.derive(couple.seed, 'child', order)
        core: Core = core_of(child_seed)
        child = Life(core, when, heritage(main, couple.other(main), rising, core.education, rng))
        result.append(Birth(child, couple.seed, order, main.seed))
    return result
# endregion


# region Past
def _met_outside(life: Life, when: datetime, look: int) -> Optional[Life]:
    """Whom `life` pairs with at `when`, outside any settlement known here: of CANDIDATES compatible people of ages near
    their own, one drawn by compatibility (not always the best); None if they meet nobody of a possible age."""
    rng = random.Random(seeds.derive(life.seed, 'meeting', look))
    looks: Looks = (physiognomy(life.core.attracted_to), physiognomy(life.core.physiology))
    age: float = life.age_at(when)
    met: List[Life] = []
    for index in range(CANDIDATES):
        core: Core = core_of(seeds.derive(life.seed, 'partner', look, index), looks)
        ages = (rng.gauss(age, PARTNER_AGE_SPREAD) for _ in range(100))
        other_age: Optional[float] = next((each for each in ages if STUDENT_AGE_MAX <= each < core.lifespan), None)
        if other_age is not None:
            met.append(Life(core, when - years(other_age), looks=looks))
    if not met:
        return None
    return rng.choices(met, weights=[compatibility(life, other) for other in met])[0]


def _history(life: Life, until: datetime, since: Optional[datetime] = None) -> Tuple[List[Couple], List[Birth]]:
    """The couples and children of `life` from their 20th year (or from `since`, if later) to `until`, with partners
    met outside. A couple that lasts beyond `until` is the last one."""
    couples: List[Couple] = []
    born: List[Birth] = []
    when: datetime = life.dob + years(STUDENT_AGE_MAX)
    if since is not None:
        when = max(when, since)
    end: datetime = min(until, life.death)
    look: int = 0
    while True:
        gap: Optional[float] = wait(life.core, bool(couples), random.Random(seeds.derive(life.seed, 'single', look)))
        if gap is None:
            break
        when += years(gap)
        if when >= end:
            break
        partner: Optional[Life] = _met_outside(life, when, look)
        look += 1
        if partner is None:
            continue
        couple: Couple = form(life, partner, when)
        couples.append(couple)
        born += [birth for birth in births(couple) if birth.child.dob < until]
        if couple.end >= end:
            break
        when = couple.end
    return couples, born


def _lives_at_home(child: Life, when: datetime) -> bool:
    """Whether a child is still at home at `when`: alive, a minor, raised in a Family and not away at a university."""
    age: float = child.age_at(when)
    return 0 <= age < child.core.lifespan and age < STUDENT_AGE_MAX and child.rising is Person.Rising.FAMILY \
        and not (age >= DEPENDENT_AGE_MAX and child.education >= UNIVERSITY_FROM)


def _progenitors(life: Life, when: datetime) -> List[Life]:
    """The progenitors of somebody from outside who follow them at `when`: alive, retired, and by their empathy."""
    result: List[Life] = []
    for index in range(2):
        seed: int = seeds.derive(life.seed, 'progenitor', index)
        rng = random.Random(seeds.derive(seed, 'follows'))
        progenitor = Life(core_of(seed), life.dob - years(rng.uniform(*PROGENITOR_AGES)))
        if progenitor.age_at(when) >= RETIREMENT_AGE_MIN and when < progenitor.death \
                and rng.random() < progenitor.core.empathy100 / 100:
            result.append(progenitor)
    return result


def past(head: Life, arrival: datetime, since: Optional[datetime] = None) -> Household:
    """The household of somebody from outside when they come to live in a settlement at `arrival`: their life replayed
    from their 20th year, and their partner's before they met (one level, no further). Somebody who comes back to a
    settlement they left at `since` brings only what they made outside since then: their progenitors are known."""
    couples, born = _history(head, arrival, since)
    current: Optional[Couple] = couples[-1] if couples and couples[-1].end > arrival else None
    partner_couples: List[Couple] = []
    partner_born: List[Birth] = []
    partner: Optional[Life] = None
    if current is not None:
        partner = current.other(head)
        partner_couples, partner_born = _history(partner, current.start)
        if any(couple.end > current.start for couple in partner_couples):
            # The partner was still in another couple when this one began: it is not one, nor its children.
            couples = couples[:-1]
            born = [birth for birth in born if birth.couple_seed != current.seed]
            current, partner = None, None
    household = Household(head, arrival, couples=partner_couples + couples, births=partner_born + born)
    keepers: set[int] = {head.seed}
    if current is not None and partner is not None:
        household.partner = partner
        keepers.add(partner.seed)
    household.children = [
        birth.child for birth in household.births
        if _lives_at_home(birth.child, arrival)
        and (birth.main_progenitor in keepers or (current is not None and birth.couple_seed == current.seed))]
    if since is None:
        household.progenitors = _progenitors(head, arrival)
    return household
# endregion
