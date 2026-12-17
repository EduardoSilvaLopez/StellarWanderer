from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from functools import cache, cached_property
import logging
import math
import os
import random
from statistics import NormalDist
from typing import TYPE_CHECKING, Any, Callable, Optional, Tuple

import pygame

if TYPE_CHECKING:
    from universe.society.people.player import Player
    from universe.society.politics.biggest_places import Biggest, Place
    from universe.artifacts.settlements.settlement import Settlement
    from universe.society.people.household import Heritage, Life

from universe.society.politics import political_entity
from universe.society.people.role import (CHIEF_CAPTAIN, CHILD, CHILD_AGE_MAX, GUNNER, RETIREMENT_AGE_MAX,
                                          RETIREMENT_AGE_MIN, SECURITY, SHIFT_HOURS, STUDENT, STUDENT_AGE_MAX,
                                          UNIVERSITY_FROM, WORKING_ROLES, Role)
import game_environment as gem
from common.paths import resource_path
from universe.structure import seeds

PEOPLE_DIR = resource_path('people')
SECONDS_PER_YEAR = 365.2425 * 24 * 60 * 60
MAX_ICON_ZOOM = 0.10  # of the portrait, see Person._varied
MAX_ICON_DARKENING = 0.15
SOCIAL_FACTOR = 5  # of the staff: scales the reputation

logger = logging.getLogger(__name__)

IMPRISONED = 'imprisoned'  # a kind of status change


@cache
@cache
def _file_names(folder: str) -> Tuple[str, ...]:
    """The files of a resource folder, read once. Sorted, so the same seed picks the same one whatever order the OS
    lists them in."""
    try:
        return tuple(sorted(os.listdir(folder)))
    except OSError:
        return ()


def _read_lines(file_name: str) -> Tuple[Tuple[str, ...], ...]:
    """The non-empty lines of common/resources/people/<file_name>, split at the commas, read once. A missing file gives
    no lines."""
    try:
        with open(os.path.join(PEOPLE_DIR, file_name), encoding='utf-8') as file:
            return tuple(tuple(field.strip() for field in line.split(',')) for line in file if line.strip())
    except OSError as e:
        print(f"Warning: Could not read person names from {file_name}: {e}")
        return ()


@cache
def _read_names(file_name: str) -> Tuple[str, ...]:
    return tuple(fields[0] for fields in _read_lines(file_name))


@cache
def _first_parts() -> dict[str, str]:
    """The first part of each first name (its first syllable, or near it), as the name lists give it after the name:
    the start of the short names made from a first name and another word ("Charsol")."""
    return {fields[0]: fields[1] for file_name in os.listdir(PEOPLE_DIR)
            if file_name.endswith('_names.txt') and not file_name.endswith('_surnames.txt')
            for fields in _read_lines(file_name) if len(fields) > 1}


def first_part(name: str) -> str:
    """The first part of a first name of the lists ("Char" for "Charlie"); the whole name if it has none. The rules are
    in common/design/short_names.md."""
    return _first_parts().get(name, name)


def _pick_name(my_random: random.Random, file_name: str) -> str:
    names = _read_names(file_name)
    return my_random.choice(names) if names else ''


def seeded_first_name(seed: int) -> str:
    """A first name drawn from the seed alone, in a language by its weight. For a name that must not wait for the staff
    replay, which would loop back to the names it is building (a city's name)."""
    my_random = random.Random(seed)
    languages: list[str] = list(LANGUAGE_WEIGHTS)
    language: str = my_random.choices(languages, weights=[LANGUAGE_WEIGHTS[name] for name in languages])[0]
    gender: str = 'male' if my_random.random() < 0.5 else 'female'
    return _pick_name(my_random, f'{language}_{gender}_names.txt')


def _nudged(value: float, change: float) -> float:
    """
    A 'personality' trait (0 to 100) after `change`: if it moves to the extremes, it moves slower the nearer
    it is to them.

    Why a ruler: the rate is dv/dc = 2**(-|v - 50| / 10), so a trait halves its speed for every
    10 points away from 50. A change must not be applied at the rate of the starting value, or a
    big change jumps past the curve (50 + 50 would give 100 at once, and two changes of 25 would
    not give the same as one of 50). Instead the change is walked along the curve: each point v
    has a position c(v) = integral from 50 to v of 2**(|x - 50| / 10) dx, the change is added to
    that position, and the result is the point that has that position. Splitting a change then
    gives the same result as applying it at once, and the rate is exact for any size of change.

    With c(v) = sign(v - 50) * (10 / ln 2) * (2**(|v - 50| / 10) - 1), the inverse is
    v = 50 + sign(c) * 10 * log2(1 + |c| * ln 2 / 10). Near 50 the ruler is almost a straight
    line, so small changes move as before. The ends 0 and 100 lie 447 units away, so the clamp
    to 0..100 only acts for changes beyond that.

    Examples (from 50, the old formula in brackets):
        _nudged(50, 50)  -> 71.6  (100): one big change no longer jumps to the end
        _nudged(50, 25)  -> 64.5, then _nudged(64.5, 25) -> 71.6: same as one change of 50
        _nudged(50, -50) -> 28.4  (0)
        _nudged(90, 10)  -> 90.6  (90.6): near an extreme, both formulas agree
    """

    # First take away the "towards the middle" part:
    apply_directly = 0
    if (value <= 50 and change > 0) or (value > 50 and change <= 0):
        max_apply_now = abs(value - 50)
        apply_directly = min(max_apply_now, change) if change >= 0 else -min(max_apply_now, -change)
        change += -apply_directly if change >= 0 else +apply_directly
    offset: float = value - 50
    ruler: float = math.copysign((10 / math.log(2)) * (2 ** (abs(offset) / 10) - 1), offset)
    ruler += change
    offset = math.copysign(10 * math.log2(1 + abs(ruler) * math.log(2) / 10), ruler)
    return apply_directly + max(0, min(100, 50 + offset))

# The spread of the physiology and attraction of she and he around their pole (see _pole): about 75% of them land on
# their own side of the scale, the bands of physiognomy, which makes about half of all people cis.
POLE_SPREAD = 21.0


def _pole(centre: float, my_random: random.Random) -> float:
    """A value from 0 to 100, a gauss around `centre` (15 or 85), redrawn until it lies within 0 to 100."""
    while True:
        value: float = my_random.gauss(centre, POLE_SPREAD)
        if 0 <= value <= 100:
            return value


class Ethnicity(Enum):
    ASIAN = 1
    BLACK = 2
    WHITE = 3
    LATIN = 4
    ARAB = 5
    INDIAN = 6
    SIKH = 7
    INDONESIAN = 8


ETHNICITY_SHARES: dict[Ethnicity, float] = {
    Ethnicity.ASIAN: 0.477, Ethnicity.WHITE: 0.261, Ethnicity.LATIN: 0.099, Ethnicity.BLACK: 0.063,
    Ethnicity.ARAB: 0.04, Ethnicity.INDIAN: 0.04, Ethnicity.INDONESIAN: 0.01, Ethnicity.SIKH: 0.01,
}
# The Sikhs are drawn to the security, the gunners and the captains: for these roles the chance of being a Sikh is
# doubled, and so is the chance of these roles for a Sikh (the two are the same ratio).
SIKH_ROLES: tuple[Role, ...] = (SECURITY, GUNNER, CHIEF_CAPTAIN)


def _ethnicity_shares(role: Optional[Role]) -> dict[Ethnicity, float]:
    """The shares of the ethnicities for a person of `role` (None: born before any role): ETHNICITY_SHARES, with the
    Sikh share doubled for the SIKH_ROLES (the others shrink to keep the total)."""
    shares = dict(ETHNICITY_SHARES)
    if role in SIKH_ROLES:
        total: float = sum(shares.values())
        share: float = shares[Ethnicity.SIKH]
        shares[Ethnicity.SIKH] = 2 * share * (total - share) / (total - 2 * share)  # the chance of it doubles exactly
    return shares


# The languages a name takes after the ethnicity, with their shares; the rest of the time it takes any other.
NATIVE_LANGUAGES: dict[Ethnicity, dict[str, float]] = {
    Ethnicity.ASIAN: {'chinese': 0.8}, Ethnicity.WHITE: {'english': 0.8}, Ethnicity.LATIN: {'spanish': 0.8},
    Ethnicity.BLACK: {'english': 0.4, 'french': 0.2, 'swahili': 0.2}, Ethnicity.ARAB: {'arab': 0.8},
    Ethnicity.INDIAN: {'indian': 0.8}, Ethnicity.SIKH: {'sikh': 0.8}, Ethnicity.INDONESIAN: {'indonesian': 0.8},
}
# Every language of names (files in common/resources/people), with its weight when it is not the native one.
LANGUAGE_WEIGHTS: dict[str, float] = {
    'chinese': 1, 'english': 1, 'spanish': 1, 'arab': 2, 'indian': 2, 'sikh': 1, 'japanese': 1, 'indonesian': 1,
    'swahili': 1, 'german': 2, 'french': 2, 'italian': 1, 'russian': 1, 'ukrainian': 1,
}
BORN_IN_SETTLEMENT_SHARE = 0.8  # of the people: born in one of the biggest settlements, not in a small city or a haven
ETHNICITY_BIRTH_WEIGHT = 5  # how much likelier a settlement of their own ethnicity is, if it has one
DIPLOMA_AGE = 15  # in years after birth: the date of the biggest settlements a diploma is looked for in
RISING_FAMILY_SHARE = 2 / 3  # of the people: raised in a family, the others by the Community
LIFESPAN_MEAN = 80  # years: the longevity of a person (0 to 1) picks their lifespan in a gauss with this mean...
LIFESPAN_SPREAD = 5  # ...and this standard deviation
DEPENDENT_AGE_MAX = 16  # a minor below this age has the reputation of a Dependent, from it a Student's
DEPENDENT_REPUTATION_RANGE = (-30.0, -10.01)  # the range of the 'Dependent' title
STUDENT_REPUTATION_MIN = -10.0  # the range of the 'Student' title goes from here to 0
FEMALE_BELOW = 100 / 3  # the physiology that looks female below this value, androgyne up to MALE_ABOVE, male above it
MALE_ABOVE = 200 / 3


def _name_gender(pronoun: Person.Pronoun, physiology: float) -> str:
    """The lists a person's names come from: the pronoun's, and for a they the side of the physiology (over 50 is
    male)."""
    male: bool = pronoun is Person.Pronoun.HE or (pronoun is Person.Pronoun.THEY and physiology > 50)
    return 'male' if male else 'female'


def _surname_in_form(surname: str, language: str, from_gender: str, to_gender: str) -> str:
    """A surname as a person of `to_gender` bears it: the same line of their list, where the lists of both genders pair
    line by line (Ivanov, Ivanova); else unchanged."""
    if from_gender == to_gender:
        return surname
    source = _read_names(f'{language}_{from_gender}_surnames.txt')
    target = _read_names(f'{language}_{to_gender}_surnames.txt')
    if len(source) != len(target) or surname not in source:
        return surname
    return target[source.index(surname)]


HAPPY_MAX_DIST = 25.0  # the role distance under which a person is really happy with the role...
CONTENT_MAX_DIST = 50.0  # ...and under which content; from it, not happy (see Person.how_happy_with_role)


def role_distance(ideal: tuple, role: Role) -> float:
    """How far a person's ideal (loyalty, empathy, sociability) is from what `role` is ideal for: the smaller, the
    happier they are with it (see Person.how_happy_with_role)."""
    return math.dist(ideal, role.ideal_for)


FIT_SPREAD = 30.0  # the scale, in distance, of how much a better fit gains (see reputation_factor)
FIT_SAMPLE = 50_000  # the people a role's average is taken over, drawn with a fixed seed


@cache
def _fit_sample() -> list[tuple]:
    """The ideals of the population every role's average is taken over: one sample for all of them."""
    rng = random.Random(0)
    return [tuple(rng.random() * 100 + rng.gauss(0, 10) for _ in range(3)) for _ in range(FIT_SAMPLE)]


@cache
def _fit_average(role: Role) -> tuple[float, float]:
    """The mean distance from `role` of a population drawn as the ideals are (see _roll_core), and the mean of the
    unnormalised factor over it."""
    distances = [math.dist(ideal, role.ideal_for) for ideal in _fit_sample()]
    mean = sum(distances) / FIT_SAMPLE
    return mean, sum(math.exp(-(d - mean) / FIT_SPREAD) for d in distances) / FIT_SAMPLE


def reputation_factor(ideal: tuple, role: Role) -> float:
    """How much more or less than the average a person with this ideal gains from working in `role`: higher the closer
    their ideal is to the role's. Its average over the population is 1 for each role, so the role's gain is what sets
    the average."""
    mean, average = _fit_average(role)
    return math.exp(-(role_distance(ideal, role) - mean) / FIT_SPREAD) / average


def physiognomy(physiology: float) -> str:
    """How a physiology (0 to 100) looks: 'female', 'androgyne' or 'male'. It chooses the portrait, and it is what the
    profiles show of the physiology and of the attraction."""
    return 'female' if physiology < FEMALE_BELOW else 'androgyne' if physiology <= MALE_ABOVE else 'male'


def _lifespan(longevity: float) -> float:
    """The lifespan, in years, that a longevity (0 to 1) picks in a gauss."""
    return NormalDist(LIFESPAN_MEAN, LIFESPAN_SPREAD).inv_cdf(min(max(longevity, 1e-6), 1 - 1e-6))


def lifespan_of(seed: int) -> float:
    """The lifespan, in years, of the person with this seed, from their longevity, the first draw of the seed. A person
    may be given an age under it before they are generated (see Person.contact)."""
    return _lifespan(random.Random(seed).random())


class Person:

    class Pronoun(Enum):  # chosen by the pilot (PilotIdentityDialog), drawn for the people; not a gender
        SHE = 1
        THEY = 2
        HE = 3

    class Rising(Enum):  # who raised them: a family, or the Community (the collective houses)
        FAMILY = 1
        COMMUNITY = 2

    # The pronoun sets the physiology (the centre of its curve) and the attraction (the mirror one), as for the pilot.
    # A they has no centre: both are uniform (see _roll_core).
    PHYSIOLOGY_CENTRE: dict = {Pronoun.SHE: 15, Pronoun.HE: 85}
    ATTRACTION_CENTRE: dict = {Pronoun.SHE: 85, Pronoun.HE: 15}

    # region Generation
    def __init__(self, seed: int, residency: Settlement, role: Role, hired_at: datetime) -> None:
        """A person as they were when hired for `role` at `hired_at`: the role shapes their age, reputation and traits
        once, here, and they keep them if they change role. They leave at `departure_at`. Every person draws their
        Core first, so that it can be told from the seed alone (see core_of)."""
        my_random = random.Random(seed)
        age_min, age_max = role.hiring_ages
        self.seed: int = seed
        self.role: Role = role
        self.hired_at: datetime = hired_at

        entity: political_entity.PoliticalEntity | None = residency.stellar_system.political_entity
        assert entity is not None, "Settlements, and so their staff, exist only in systems with a political entity"
        self.entity: political_entity.PoliticalEntity = entity

        self._take_core(_roll_core(seed, my_random, degree=role.degree_required))
        self._roll_identity(my_random)
        self._roll_traits(my_random, dependent=False)
        seconds_after_birth: float = (my_random.random() * (age_max - age_min) + age_min) * 365.2425 * 24 * 60 * 60
        self.dob: datetime = hired_at - timedelta(seconds=seconds_after_birth)
        self._roll_life(my_random, residency.stellar_system.name)  # an entity with no world yet: where they work
        self._roll_end(my_random)
        self._init_state(residency)
        self._apply_alterations()

    @classmethod
    def from_life(cls, life: Life, residency: Settlement, role: Role, hired_at: datetime,
                  progenitor: Callable[[int], Person], dependent: bool = False, born_here: bool = False) -> Person:
        """A person who lives in `residency` with their family (household.py), hired there for `role` at `hired_at`, or
        without a job (a pseudo-role: a minor, `dependent` under 16, or UNEMPLOYED). Born before their role, their
        ethnicity does not lean to it; a child born in a household takes what its Heritage says from its progenitors,
        whom `progenitor` gives by their seed. The role's nudges and the retirement come with the hire, as for the
        staff. One `born_here` was born into a household of `residency`, which is their birthplace. The Core is
        the life's own, not drawn again: a societal template's people have the traits that drove their society."""
        person: Person = cls.__new__(cls)
        my_random = random.Random(life.seed)
        person.seed = life.seed
        person.role = role
        person.hired_at = hired_at
        person.dob = life.dob
        entity: political_entity.PoliticalEntity | None = residency.stellar_system.political_entity
        assert entity is not None, "Settlements, and so their people, exist only in systems with a political entity"
        person.entity = entity
        _roll_core(life.seed, my_random, life.looks, life.degree)  # drawn only to leave the later draws unchanged
        person._take_core(life.core)
        person._roll_identity(my_random, born_before_role=True)
        person._roll_traits(my_random, dependent=dependent)
        if life.heritage is not None:
            person._inherit(life.heritage, progenitor, my_random)
        if born_here:
            person._born_in = residency
        person._roll_life(my_random, residency.stellar_system.name)
        person._roll_end(my_random)
        person._init_state(residency)
        person._apply_alterations()
        return person

    @classmethod
    def listed_from_life(cls, life: Life, entity: political_entity.PoliticalEntity, role: Role, hired_at: datetime,
                         progenitor: Callable[[int], Person], dependent: bool = False) -> Person:
        """Only what a list of people shows (name, surname, age, role): the same draws as `from_life` up to the name and
        no more, so that the name is the one the full Person will have when they are spoken to."""
        person: Person = cls.__new__(cls)
        my_random = random.Random(life.seed)
        person.seed, person.role, person.dob = life.seed, role, life.dob
        person.hired_at, person.entity = hired_at, entity
        _roll_core(life.seed, my_random, life.looks, life.degree)  # drawn only to leave the later draws unchanged
        person._take_core(life.core)
        person._roll_identity(my_random, born_before_role=True)
        person._roll_traits(my_random, dependent=dependent)
        if life.heritage is not None:
            person._inherit(life.heritage, progenitor, my_random)
        return person

    @classmethod
    def contact(cls, seed: int, entity: political_entity.PoliticalEntity, dob: datetime, now: datetime) -> Person:
        """A person from scratch, not hired by any settlement: somebody the pilot knows (see contact.py). Their date of
        birth is given, so that the age is chosen before the person is made (under `lifespan_of(seed)`, for them to be
        alive). The age gives the role: a Child, a Student (up to 15, or up to 19 with a university education), or one
        of the roles by their frequencies. Everything else
        is drawn as for the staff, and they live in a place drawn like a birthplace, as of `now`, kept as text."""
        person: Person = cls.__new__(cls)
        my_random = random.Random(seed)
        person.seed = seed
        person.entity = entity
        person.dob = dob
        person.hired_at = now
        person._take_core(_roll_core(seed, my_random))
        age: float = (now - dob).total_seconds() / SECONDS_PER_YEAR
        # The teens who go to university are Students; the others, from 16, work, in a role old enough for them and,
        # if it asks for a degree, with one.
        studying: bool = age < DEPENDENT_AGE_MAX or (age < STUDENT_AGE_MAX and person.education >= UNIVERSITY_FROM)
        roles: list[Role] = [role for role in WORKING_ROLES if role.hiring_ages[0] <= age
                             and (not role.degree_required or person.education >= UNIVERSITY_FROM)]
        roles = roles or list(WORKING_ROLES)
        person.role = CHILD if age < CHILD_AGE_MAX else STUDENT if studying else my_random.choices(
            roles, weights=[role.frequency for role in roles])[0]
        person._roll_identity(my_random)
        person._roll_traits(my_random, dependent=age < DEPENDENT_AGE_MAX)
        person._roll_life(my_random, entity.name)
        person._roll_end(my_random)
        person._init_state(person._generate_place_of_birth(my_random, entity.name, now)[1])
        return person

    def _take_core(self, core: Core) -> None:
        """The Core's draws become the person's; the role nudges some of them afterwards (see _roll_traits)."""
        self.longevity: float = core.longevity  # read later, to work out when they die (see lifespan_of)
        self.education: float = core.education
        self.pronoun: Person.Pronoun = core.pronoun
        self.physiology: float = core.physiology
        self.attracted_to: float = core.attracted_to
        self.sexuality: float = core.sexuality
        self.empathy100: float = core.empathy100
        self.sociability100: float = core.sociability100
        self.loyalty100: float = core.loyalty100
        self.rising: Person.Rising = core.rising
        self.ideal_role_dimensions: tuple = core.ideal_role_dimensions

    def _roll_identity(self, my_random: random.Random, born_before_role: bool = False) -> None:
        """Ethnicity, and each name with its own language. The ethnicity leans to the role (see SIKH_ROLES), unless the
        person was `born_before_role`, as the people living with their families are."""
        shares: dict[Ethnicity, float] = _ethnicity_shares(None if born_before_role else self.role)
        self.race: Ethnicity = my_random.choices(list(shares), weights=list(shares.values()))[0]

        # Each name has its own language, kept for the relatives that will be generated from them.
        gender: str = _name_gender(self.pronoun, self.physiology)
        self.name_language: str = self._roll_language(my_random)
        self.surname_language: str = self._roll_language(my_random)

        self.name: str = _pick_name(my_random, f'{self.name_language}_{gender}_names.txt')
        self.surname: str = _pick_name(my_random, f'{self.surname_language}_{gender}_surnames.txt')

    def _inherit(self, heritage: Heritage, progenitor: Callable[[int], Person], my_random: random.Random) -> None:
        """What a child born in a household takes from its progenitors (household.heritage): its Rising, its
        education, its ethnicity, the languages of its names (the names are drawn again in them) and maybe a surname,
        in its own form."""
        self.rising = heritage.rising
        self.education = heritage.education
        self.race = progenitor(heritage.race_of).race
        gender: str = _name_gender(self.pronoun, self.physiology)
        self.name_language = progenitor(heritage.name_language_of).name_language
        self.name = _pick_name(my_random, f'{self.name_language}_{gender}_names.txt')
        if heritage.surname_of is None:
            self.surname_language = progenitor(heritage.surname_language_of).surname_language
            self.surname = _pick_name(my_random, f'{self.surname_language}_{gender}_surnames.txt')
        else:
            giver: Person = progenitor(heritage.surname_of)
            self.surname_language = giver.surname_language
            self.surname = _surname_in_form(giver.surname, giver.surname_language,
                                            _name_gender(giver.pronoun, giver.physiology), gender)

    def _roll_traits(self, my_random: random.Random, dependent: bool) -> None:
        """Reputation, and the role's nudges on empathy, sociability and loyalty. A minor under DEPENDENT_AGE_MAX is a
        Dependent (`dependent`), whatever their role."""
        role: Role = self.role
        if dependent:
            self.reputation: float = my_random.uniform(*DEPENDENT_REPUTATION_RANGE)
        elif role is STUDENT:
            self.reputation = my_random.uniform(STUDENT_REPUTATION_MIN, 0.0)
        else:
            if role.reputation_bonus >= 0:
                self.reputation = 5 * SOCIAL_FACTOR * my_random.gauss(1.0, 0.3) + role.reputation_bonus
            else:
                self.reputation = 5 * SOCIAL_FACTOR * my_random.gauss(1.0, 0.3) * -role.reputation_bonus
            # Never below 0: a reputation under it (a Student, a Dependent) is not made by chance.
            self.reputation = max(self.reputation, 0.0)

        self.empathy100 = _nudged(self.empathy100, role.personality_bonus[1])
        self.sociability100 = _nudged(self.sociability100, role.personality_bonus[2])
        self.loyalty100 = _nudged(self.loyalty100, math.sqrt(self.reputation)) if self.reputation >= 0 else \
            _nudged(self.loyalty100, self.reputation)
        self.loyalty100 = _nudged(self.loyalty100, role.personality_bonus[0])

        self.sympathy100: float = 50.0

    def _roll_life(self, my_random: random.Random, fallback_world: str) -> None:
        """What is drawn once the date of birth is known: the birthplace (unless they were born here, see from_life),
        childhood, hobby, perception and ideology."""
        if self._born_in is None:
            self.planet_of_birth, self.place_of_birth = self._generate_place_of_birth(my_random, fallback_world,
                                                                                      self.dob)
        self.childhood: str = self._generate_childhood(my_random)
        self.hobby: str = self._generate_hobby(my_random)
        self.perception: float = my_random.uniform(0, 100)
        self.ideology: float = my_random.random()  # a placeholder: the ideologies of the entity will read it
        my_random.random()  # Space for further characteristics.

    def _roll_end(self, my_random: random.Random) -> None:
        """The retirement and the seed of the portrait: the last draws."""
        retirement_age: float = my_random.uniform(RETIREMENT_AGE_MIN, RETIREMENT_AGE_MAX) + max(0, self.role.age_raise)
        self.retirement_at: datetime = self.dob + timedelta(seconds=retirement_age * SECONDS_PER_YEAR)
        self._icon_seed: int = my_random.getrandbits(63)

    def _init_state(self, residency: Any) -> None:
        """What the person starts with in the game: where they live (a settlement, or a text for the ones that are only
        known), no portrait loaded, no talks, no comment."""
        self.residency: Any = residency
        from universe.artifacts.settlements.settlement import Settlement
        # Where in the settlement they work, if it has addresses (see WORKPLACE_ADDRESSES).
        self.workplace_address: Optional[str] = residency.workplace_address_at(self.hired_at) \
            if isinstance(residency, Settlement) else None
        self.last_communication_at: Optional[datetime] = None
        # (sector, template person) of who comes from a template sector (sector.py), who is not among the staff
        self.template_place: Optional[Tuple[int, int]] = None

        self._icon: Optional[pygame.Surface] = None  # stays None if the portrait cannot be loaded
        self._icon_loaded: bool = False
        self.missing_portrait: str = ''  # the portrait prefixes searched and not found, one a line (`_icon` None)

        self.interactions: dict = {}
        # Where the player first talked to this person, e.g. "Consequential Task, planet Iuief, Aqakhaceia System"
        # (see meet). None until then, also for a person already in `persons` (see record).
        self.first_met_at: Optional[str] = None
        self.comment: str = ''  # what the player wrote about this person (see set_comment)
        # What happened to the person because of the pilot, with its date: (date, 'imprisoned'). Retirement is not
        # here: it comes from the seed.
        self.status_changes: list[tuple[datetime, str]] = []

    def _apply_alterations(self) -> None:
        """What the pilot changed about this person, saved in `persons` (see record)."""
        if self.seed in gem.current_environment.persons:
            my_alterations = gem.current_environment.persons[self.seed]
            self.first_met_at = my_alterations['first_met_at']
            self.comment = my_alterations.get('comment', '')
            if my_alterations.get('last_communication_at'):
                self.last_communication_at = datetime.fromisoformat(my_alterations['last_communication_at'])
            self.status_changes = [(datetime.fromisoformat(when), kind)
                                   for when, kind in my_alterations.get('status_changes', [])]
            if 'sympathy' in my_alterations:
                self.sympathy100 = my_alterations['sympathy']
            if 'interactions' in my_alterations:
                for dt_str, lines in my_alterations['interactions'].items():
                    dt = datetime.fromisoformat(dt_str)
                    self.interactions[dt] = lines

    def _roll_language(self, my_random: random.Random) -> str:
        """The language of one name: one of the ethnicity's own by their shares, else any other by its weight."""
        native: dict[str, float] = NATIVE_LANGUAGES[self.race]
        rnd: float = my_random.random()
        for language, share in native.items():
            if rnd < share:
                return language
            rnd -= share
        others: list[str] = [language for language in LANGUAGE_WEIGHTS if language not in native]
        return my_random.choices(others, weights=[LANGUAGE_WEIGHTS[language] for language in others])[0]

    def _generate_place_of_birth(self, my_random: random.Random, fallback_world: str,
                                 when: datetime) -> tuple[str, str]:
        """A place, as (world, place), among the biggest places of their entity in the year of `when` (see
        BiggestPlaces; the birthplace is the one of the year of birth): mostly a settlement, by its size and likelier if
        its ethnicity is theirs; else a small city or a haven on a big world, which is `fallback_world` if the entity
        has none yet. The world is the place's own, so the two never disagree."""
        biggest: Biggest = gem.current_environment.galaxy.biggest_places.at(self.entity, when)
        if biggest.settlements and my_random.random() < BORN_IN_SETTLEMENT_SHARE:
            place: Place = my_random.choices(biggest.settlements, weights=[
                settlement.size * (ETHNICITY_BIRTH_WEIGHT if settlement.ethnicity == self.race else 1)
                for settlement in biggest.settlements])[0]
            return place.world, f"{place.name}, {place.world}"
        world: str = my_random.choices(biggest.worlds, weights=[big.size for big in biggest.worlds])[0].name \
            if biggest.worlds else fallback_world
        return world, ('a small city' if my_random.random() < 2 / 3 else 'a haven') + ", " + world

    _born_in: Any = None  # the settlement of one born into a household there (see from_life), else None

    @property
    def place_of_birth(self) -> str:
        """Where they were born: the settlement they were born in, for one born into a household there (its name as it
        is now), else the place drawn for them."""
        if self._born_in is not None:
            return f"{self._born_in.name}, {self._born_in.stellar_system.name}"
        return self._place_of_birth

    @place_of_birth.setter
    def place_of_birth(self, value: str) -> None:
        self._place_of_birth = value

    @property
    def planet_of_birth(self) -> str:
        return self._born_in.stellar_system.name if self._born_in is not None else self._planet_of_birth

    @planet_of_birth.setter
    def planet_of_birth(self, value: str) -> None:
        self._planet_of_birth = value

    def diploma_place(self) -> str:
        """Where they got their diploma: where they were born, unless that is a haven (it has no college), and then one
        of the biggest settlements when they were about to study, by a seed of its own."""
        if not self.place_of_birth.startswith('a haven'):
            return self.place_of_birth
        studying: datetime = self.dob + timedelta(seconds=DIPLOMA_AGE * SECONDS_PER_YEAR)
        settlements: tuple[Place, ...] = gem.current_environment.galaxy.biggest_places.at(self.entity, studying)\
            .settlements
        if not settlements:
            return self.place_of_birth
        place: Place = random.Random(seeds.derive(self.seed, 'diploma_place')).choice(settlements)
        return f"{place.name}, {place.world}"

    def _generate_childhood(self, my_random: random.Random) -> str:
        return my_random.choice((
            'a happy childhood',
            'a quiet childhood',
            'a lonely childhood',
            'a hard childhood',
            'a problematic childhood',
            'a sheltered childhood',
            'a hard but happy childhood',
            'a turbulent childhood',
            'a carefree childhood',
            'an uneventful childhood',
            'a strict, disciplined childhood',
            'a busy, tiring childhood',
            'a lively, noisy childhood',
            'a restless, curious childhood',
            'a difficult, unstable childhood',
            'a warm, loving childhood',
            'a cold, distant childhood',
            'a privileged, comfortable childhood',
            'a dull childhood',
        ))

    def _generate_hobby(self, my_random: random.Random) -> str:
        """A hobby from the entity's lists: the asocial ones below 20 sociability, else the sociable ones."""
        if self.sociability100 < 20:
            return my_random.choice(self.entity.hobbies_asocial)
        return my_random.choice(self.entity.hobbies_sociable)

    @property
    def icon(self) -> Optional[pygame.Surface]:
        """The portrait, loaded the first time it is asked for: the people of the staff history who are never shown
        cost no picture."""
        if not self._icon_loaded:
            self._icon_loaded = True
            self._load_icon(random.Random(self._icon_seed))
        return self._icon

    def _load_icon(self, my_random: random.Random) -> None:
        """The portrait, into `_icon`: one of the pictures for the person's occupation, race, age and physiognomy, by
        the seed. The occupation is the role's `portrait`, or 'uniform' when the role has none for them."""
        age_group: str = 'child' if self.age < CHILD_AGE_MAX\
            else 'teen' if self.age < STUDENT_AGE_MAX\
            else 'young' if self.age < 30\
            else 'adult' if self.age < 45\
            else 'mature' if self.age < 65\
            else 'old'
        # A teen who works, for having no university education, is shown as young.
        if self.age < STUDENT_AGE_MAX and self.role not in (CHILD, STUDENT):
            age_group = 'young'

        occupations: list[str] = [self.role.portrait, 'uniform']
        portraits_dir = resource_path('portraits')
        names = _file_names(portraits_dir)
        candidates: list[str] = []
        look: str = physiognomy(self.physiology)
        prefixes: list[str] = [f"{occupation}.{self.race.name.lower()}.{age_group}.{look}"
                               for occupation in occupations]
        for prefix in prefixes:
            candidates = [name for name in names if name.startswith(prefix)]
            if candidates:
                break
        if not candidates:
            self.missing_portrait = '\n'.join(dict.fromkeys(prefixes))
            print(f"Warning: No person portrait starting with {prefixes[0]} in {portraits_dir}")
            return
        filename: str = my_random.choice(candidates)

        icon_path = os.path.join(portraits_dir, filename)
        try:
            picture: pygame.Surface = pygame.image.load(icon_path)
        except Exception as e:
            print(f"Warning: Could not load person entity icon {filename}: {e}")
            return
        self._icon = self._varied(picture, my_random)

    @staticmethod
    def _varied(picture: pygame.Surface, my_random: random.Random) -> pygame.Surface:
        """The picture a little zoomed, off-centre and darker, so that people sharing a picture do not look identical.
        The draws come last of the person's, after the choice of the picture, and the size stays the same."""
        zoom: float = 1 + my_random.random() * MAX_ICON_ZOOM
        x_share: float = my_random.random()
        y_share: float = my_random.random()
        brightness: float = 1 - my_random.random() * MAX_ICON_DARKENING

        width, height = picture.get_size()
        crop_width, crop_height = round(width / zoom), round(height / zoom)
        crop = pygame.Rect(round((width - crop_width) * x_share), round((height - crop_height) * y_share),
                           crop_width, crop_height)
        varied: pygame.Surface = pygame.transform.smoothscale(picture.subsurface(crop), (width, height))
        shade: int = round(255 * brightness)
        varied.fill((shade, shade, shade), special_flags=pygame.BLEND_RGB_MULT)
        return varied
    # endregion

    # region Presence
    @property
    def departure_at(self) -> datetime:
        """When they leave the staff: at retirement, or earlier when the pilot had them arrested."""
        return min([self.retirement_at] + [when for when, kind in self.status_changes if kind == IMPRISONED])

    def is_imprisoned(self, when: datetime) -> bool:
        """Whether the pilot had them arrested by `when`."""
        return any(kind == IMPRISONED and date <= when for date, kind in self.status_changes)

    def is_present(self, when: datetime) -> bool:
        """Whether they are working in their settlement at `when`: hired, and not yet retired or arrested."""
        return self.hired_at <= when < self.departure_at
    # endregion

    # region Description
    @property
    def age(self) -> int:
        """Whole years since the date of birth, at the game's date."""
        return int((gem.current_environment.date_time - self.dob).total_seconds() / SECONDS_PER_YEAR)

    def last_time_met_text(self) -> str:
        """When the player last talked to this person: the date, else "Not met yet" or "Don't remember."."""
        last_time_met: Optional[datetime] = next(reversed(self.interactions.keys()), None)
        if last_time_met:
            return last_time_met.strftime('%Y-%m-%d')
        return "Not met yet" if self.first_met_at is None else "Don't remember."

    def work_hours_text(self) -> str:
        """When the person works in their outpost, as a phrase for the chat: "all the time" for the Coordinator,
        "from time to time" for the substitute, else the shift as "from 16 to 24" (the hours of the day)."""
        if self.role.always_on_duty:
            return "24/7, as usual"
        shift: Optional[int] = self.residency.shift_of(self)
        if shift is None:
            return "nowhere anymore"
        if shift == self.role.shifts:
            return "from time to time"
        start: int = self.role.starts[shift]
        return f"from {start} to {start + SHIFT_HOURS}"

    def description_fields(self) -> list[tuple[str, str]]:
        """The person's characteristics as (label, value): what the log and the people dialog show. The label is empty
        for the gender and race, which are shown as a plain line."""
        result: list[tuple[str, str]] = [
            ('ID', f"{self.seed}."),
            ('', f"{self.pronoun.name.capitalize()}, {self.race.name.capitalize()}"),
            ('D.O.B.', f"{self.dob.strftime('%Y-%m-%d')} ({self.age} y.o.)"),
            ('Role', self.role.name),
            ('Last time met', self.last_time_met_text()),
        ]

        from universe.artifacts.settlements.settlement import Settlement
        if isinstance(self.residency, Settlement):
            result.append(('Residency', self.residency.residency_line(self)))
        elif isinstance(self.residency, str):
            result.append(('Residency', self.residency))
        return result

    def yearly_reputation_gain(self, city: bool) -> float:
        """What this person gains of reputation each 1 January while they work (in a city or not): 5% of 20 plus
        the role's reputation bonus (more in a city), times how well they fit the role (see reputation_factor)."""
        bonus: float = self.role.reputation_bonus
        if city:
            bonus *= self.role.city_bonus_multiple
        return 0.05 * (20 + bonus) * reputation_factor(self.ideal_role_dimensions, self.role)

    def how_happy_with_role(self) -> int:
        '''Returns 0, 1 or 2 for not happy, content, really happy.'''
        dist: float = role_distance(self.ideal_role_dimensions, self.role)

        return 2 if dist < HAPPY_MAX_DIST else 1 if dist < CONTENT_MAX_DIST else 0

    def main_problem_with_role(self) -> str:
        '''Return + or - loy, soc or emp: they wish for something with...
        Example: ideal for loy = 0. NPC has loy = 100 (a bit randomly modified). The result will be +loy, "something
        which required more loy".
        '''
        diff_loy: float = self.ideal_role_dimensions[0] - self.role.ideal_for[0]
        diff_emp: float = self.ideal_role_dimensions[1] - self.role.ideal_for[1]
        diff_soc: float = self.ideal_role_dimensions[2] - self.role.ideal_for[2]
        dimension: str = ''
        if abs(diff_loy) > abs(diff_emp) and abs(diff_loy) > abs(diff_soc):
            dimension = "loy"
        elif abs(diff_emp) > abs(diff_soc):
            dimension = "emp"
        else:
            dimension = "soc"
        diff = diff_loy if dimension == "loy" else diff_emp if dimension == "emp" else diff_soc
        return ("+" if diff>= 0 else "-") + dimension

    def matches_search(self, query: str, labels: Optional[Tuple[str, ...]] = None) -> bool:
        """Whether the search text is in the value of one of the person's description fields, in their name or in their
        comment, ignoring case and the spaces at the ends of the text (the labels do not count). `labels` limits the
        fields to those shown with these labels (None: all of them). An empty search matches everyone."""
        query = query.strip().casefold()
        if not query:
            return True
        texts = [value for label, value in self.description_fields() if labels is None or label in labels]
        texts += [self.get_full_name(), self.comment]
        return any(query in text.casefold() for text in texts)

    def log_description(self) -> Person:
        """Logs the person's characteristics, one ' - ' line each."""
        description = ''.join(f" - {label}: {value}\n" if label else f" - {value}\n" for label,
                              value in self.description_fields())
        logger.debug(
            f"PERSON UPDATE: {self.get_full_name()}"
            f"\n{description}"
            f"- Loyalty: {self.loyalty100}" # Not told to player.
            f"\n- Sympathy: {self.sympathy100}" # Not told to player.
            )
        return self

    def get_title(self) -> str:
        # Find out where this person is... as for now, guess Those-Who-Share
        return political_entity.THOSE_WHO_SHARE.title_for(self.reputation)

    def get_player_title(self) -> Optional[str]:
        # Subjective.
        import universe.society.people.player as gpp
        player_rep = gpp.current_player.reputation
        mood_mod = random.gauss(0.5, 0.01)
        final_rep = player_rep * mood_mod * (self.sympathy100 + 50)/100
        return political_entity.THOSE_WHO_SHARE.title_for(final_rep)

    def address(self, player: Player, to_player: bool) -> str:
        """How the pilot and this person address each other once they have met, by their relative reputation: the
        form this person uses for the pilot (`to_player`), or the one the pilot uses for this person.
        Whoever is more than twice above the speaker is addressed with respect ("Pilot Surname", "Role Surname"); then
        the person's sympathy decides: a low one only gets the title, a middle one the title and the name unless the
        addressee is far below the speaker, a high one the name alone."""
        if to_player:
            addressee_reputation, speaker_reputation = player.reputation, self.reputation
            respectful, title, name = f"Pilot {player.surname}", player.get_title(), player.first_name
        else:
            addressee_reputation, speaker_reputation = self.reputation, player.reputation
            respectful, title, name = f"{self.role.name} {self.surname}", self.get_title(), self.name

        if addressee_reputation > 2 * speaker_reputation:
            return respectful
        elif self.sympathy100 < 20:
            return title
        elif self.sympathy100 < 80 and addressee_reputation * 2 > speaker_reputation:
            return f"{title} {name}"
        return name  # Friends, or far below.

    def get_full_name(self) -> str:
        return f"{self.get_title()} {self.name} {self.surname}"  # No Chinese exception. Intentional.
    # endregion

    # region Record
    @property
    def icon_loaded(self) -> bool:
        """Whether asking for `icon` reads nothing from disk any more."""
        return self._icon_loaded

    def serialize(self) -> dict:
        from universe.artifacts.settlements.settlement import Settlement  # local: the settlements load the people
        interactions_dict: dict = {
            int_date_time.strftime("%Y-%m-%d %H:%M:%S"): int_lines for int_date_time,
            int_lines in self.interactions.items()
        }

        # The name is written for whoever reads the savefile: loading generates it again from the seed and ignores it.
        result: dict = {'seed': self.seed, 'name': self.get_full_name(), 'first_met_at': self.first_met_at}
        if isinstance(self.residency, Settlement):  # where to find them again, without asking every settlement
            result['residency'] = self.residency.full_keys()
        if self.template_place is not None:
            result['template_place'] = list(self.template_place)
        if self.comment:
            result['comment'] = self.comment
        if self.last_communication_at:
            result['last_communication_at'] = str(self.last_communication_at)
        result['sympathy'] = self.sympathy100
        if self.status_changes:
            result['status_changes'] = [[str(when), kind] for when, kind in self.status_changes]
        if interactions_dict:
            result['interactions'] = interactions_dict

        return result

    def record(self) -> Person:
        """Writes this person into `persons` as they are now: makes the record, or updates it. Call it after anything
        about the person changes. A person the player has not met is kept too, with `first_met_at` None (`meet` fills it
        in)."""
        gem.current_environment.persons[self.seed] = self.serialize()
        return self

    def set_comment(self, text: str) -> Person:
        """The player's comment on this person, saved with the person (in `persons`) at once."""
        self.comment = text
        return self.record()

    def meet(self) -> Person:
        """The player talks to this person (a Conversation starts): from now on they are in `persons`, with the place
        they were first met at, which is written once. For now the residence is always an outpost (on a planet, or a
        moon with its planet): a person with any other residence has no place yet."""
        if self.first_met_at is None:
            from universe.artifacts.settlements.settlement import Settlement
            self.first_met_at = self.residency.address() if isinstance(self.residency, Settlement) else ''
            self.record()
        return self

    def nudge_sympathy(self, change: float) -> Person:
        """Changes the sympathy, without saving it: for the people who are not among those the pilot talked to."""
        self.sympathy100 = _nudged(self.sympathy100, change)
        return self

    def adjust_sympathy(self, change: float) -> Person:
        """Changes the sympathy and saves it (see record)."""
        self.nudge_sympathy(change)
        logger.debug(f"Sympathy of {self.get_full_name()} changed to {self.sympathy100:.2f}")
        return self.record()
    # endregion


@dataclass(frozen=True)
class Core:
    """What a person is before any place or role: the first draws of their seed. It can be known without making the
    Person, for the households (household.py), which need it of people who may never be shown."""
    seed: int
    longevity: float
    education: float
    pronoun: Person.Pronoun
    physiology: float
    attracted_to: float
    sexuality: float
    empathy100: float
    sociability100: float
    loyalty100: float
    rising: Person.Rising  # drawn: a child born in a known household has it from its parents (household.py)
    ideal_role_dimensions: tuple  # the loyalty, empathy and sociability of the role they would be happiest in

    @cached_property
    def appearance(self) -> Looks:
        """The physiognomies of their physiology and of their attraction (see physiognomy)."""
        return physiognomy(self.physiology), physiognomy(self.attracted_to)

    @property
    def lifespan(self) -> float:
        return _lifespan(self.longevity)


Looks = Tuple[str, str]  # the physiognomies of a physiology and of an attraction (see physiognomy)


PRONOUN_SHARES: tuple = ((Person.Pronoun.SHE, 0.45), (Person.Pronoun.THEY, 0.10), (Person.Pronoun.HE, 0.45))
_BANDS: dict = {'female': (0.0, FEMALE_BELOW), 'androgyne': (FEMALE_BELOW, MALE_ABOVE), 'male': (MALE_ABOVE, 100.0)}


def _band_share(centre: Optional[float], band: Tuple[float, float]) -> float:
    """The share of the values of a pole (see _pole; no centre: uniform, a they's) that fall in `band`."""
    if centre is None:
        return (band[1] - band[0]) / 100
    curve = NormalDist(centre, POLE_SPREAD)
    return (curve.cdf(band[1]) - curve.cdf(band[0])) / (curve.cdf(100.0) - curve.cdf(0.0))


def _in_band(centre: Optional[float], band: Tuple[float, float], my_random: random.Random) -> float:
    """A value of a pole drawn within `band` at once, by the inverse of its curve: what draws of _pole kept only when
    they fall there would give."""
    if centre is None:
        return my_random.uniform(*band)
    curve = NormalDist(centre, POLE_SPREAD)
    low, high = curve.cdf(band[0]), curve.cdf(band[1])
    return min(max(curve.inv_cdf(low + (high - low) * my_random.random()), band[0]), band[1])


@cache
def _pronoun_weights(looks: Looks) -> Tuple[float, ...]:
    """How likely each pronoun (PRONOUN_SHARES) is among the people who have `looks`."""
    return tuple(share * _band_share(Person.PHYSIOLOGY_CENTRE.get(pronoun), _BANDS[looks[0]])
                 * _band_share(Person.ATTRACTION_CENTRE.get(pronoun), _BANDS[looks[1]])
                 for pronoun, share in PRONOUN_SHARES)


def _roll_core(seed: int, my_random: random.Random, looks: Optional[Looks] = None, degree: bool = False) -> Core:
    """The first draws of every person. Longevity first, so that lifespan_of reads it alone; education second, which the
    contacts' role depends on, and a university's with `degree` (somebody hired from outside for a role that requires
    one). With `looks`, the pronoun, physiology and attraction are drawn among those who have them, as common as they
    are among everybody: a person drawn to be compatible with somebody (household.py), without drawing and rejecting."""
    longevity: float = my_random.random()
    education: float = my_random.uniform(UNIVERSITY_FROM if degree else 0, 100)
    if looks is not None:
        pronoun: Person.Pronoun = my_random.choices([each for each, _ in PRONOUN_SHARES],
                                                    weights=_pronoun_weights(looks))[0]
        physiology: float = _in_band(Person.PHYSIOLOGY_CENTRE.get(pronoun), _BANDS[looks[0]], my_random)
        attracted_to: float = _in_band(Person.ATTRACTION_CENTRE.get(pronoun), _BANDS[looks[1]], my_random)
    else:
        rnd: float = my_random.random()
        pronoun = Person.Pronoun.SHE if rnd < 0.45 else Person.Pronoun.THEY if rnd < 0.55 else Person.Pronoun.HE
        if pronoun is Person.Pronoun.THEY:  # no centre: physiology and attraction are each uniform, independent
            physiology = my_random.uniform(0.0, 100.0)
            attracted_to = my_random.uniform(0.0, 100.0)
        else:
            physiology = _pole(Person.PHYSIOLOGY_CENTRE[pronoun], my_random)
            attracted_to = _pole(Person.ATTRACTION_CENTRE[pronoun], my_random)
    sexuality: float = my_random.uniform(0, 100)
    empathy: float = my_random.random() * 100
    sociability: float = my_random.random() * 100
    loyalty: float = my_random.random() * 100
    rising = Person.Rising.FAMILY if my_random.random() < RISING_FAMILY_SHARE else Person.Rising.COMMUNITY
    ideal: tuple = (loyalty + my_random.gauss(0, 10), empathy + my_random.gauss(0, 10),
                    sociability + my_random.gauss(0, 10))
    return Core(seed, longevity, education, pronoun, physiology, attracted_to, sexuality, empathy, sociability, loyalty,
                rising, ideal)


def core_of(seed: int, looks: Optional[Looks] = None, degree: bool = False) -> Core:
    """The Core of the person with this seed (drawn with `looks` or `degree`, if they were), without making them."""
    return _roll_core(seed, random.Random(seed), looks, degree)
