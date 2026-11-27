"""The people the pilot already knows when the game starts (the Contacts mask of the pilot's creation). Each is a person
made from scratch (Person.contact), with a connection to the pilot, and gets a share of a common sympathy pool when the
pilot finishes.

A contact is saved by its seed and date of birth alone: the person is made again from them, in the game's first date
(the one of a new game), so that nothing generated about them changes as the game goes on. What the pilot decided is
kept next to it: the connection, whether they have the pilot's surname (by the households' rules of inheritance), and
their sympathy.

The connections limit who can have them (`is_allowed`): the age against the pilot's, and for an ex the sexuality and the
attraction. A connection chosen before the person is drawn steers the draw (`draw_contact`), so that the person fits.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import Enum
import random
from typing import TYPE_CHECKING, Optional, Sequence

from universe.society.people.household import SURNAME_OF_MAIN, SURNAME_OF_OTHER, compatible
from universe.society.people.person import Person, SECONDS_PER_YEAR, UNIVERSITY_FROM, lifespan_of, physiognomy
from universe.society.people.role import STUDENT_AGE_MAX
from universe.society.politics import political_entity
from universe.structure.constants import EPOCH

if TYPE_CHECKING:
    from universe.society.people.pilot_identity import PilotIdentity

AGE_GAP = 15  # years: a progenitor, a tutor or a child is at least this far in age from the pilot
FELLOW_SPREAD = 2  # years: a fellow is as old as the pilot, give or take this
MAX_AGE = 120  # the age no draw goes over, whatever the lifespan
MAX_TRIES = 600  # people drawn to find one that fits a connection, before giving up
LOW_BELOW = 100 / 3  # a value (0 to 100) is low below this, medium up to HIGH_ABOVE, high above it
HIGH_ABOVE = 200 / 3
SCHOOL_FROM = 20  # the education (0 to 100) from which a person went to school (see UNIVERSITY_FROM): the thresholds
# the chat uses to talk about it
SYMPATHY_POOL = 200.0  # shared among the contacts that are not enemies, plus the reputation of the enemies


class Connection(Enum):
    """How a contact is connected to the pilot. The value is the label shown."""
    MAIN_PROGENITOR = 'Main Progenitor'
    PROGENITOR = 'Progenitor'
    TUTOR = 'Tutor'
    FELLOW = 'Fellow'
    EX = 'Ex'
    FRIEND = 'Friend'
    ENEMY = 'Enemy'
    MAIN_CHILD = 'Main Child'  # a child whose main parent is the pilot
    CHILD = 'Child'


ENEMY_SYMPATHY = -80.0  # the change of sympathy an enemy gets (through the usual curve), outside the pool

# The weights of the sympathy pool for each connection (an enemy gives sympathy for this).
SYMPATHY_WEIGHTS: dict[Connection, float] = {
    Connection.MAIN_PROGENITOR: 1,
    Connection.PROGENITOR: 0.6,
    Connection.MAIN_CHILD: 1,
    Connection.CHILD: 0.4,
    Connection.TUTOR: 0.6,
    Connection.FRIEND: 0.5,
    Connection.FELLOW: 0.3,
    Connection.EX: 0.2,
}

def level(value: float) -> str:
    """A value from 0 to 100 as 'Low', 'Medium' or 'High'."""
    return 'Low' if value < LOW_BELOW else 'Medium' if value <= HIGH_ABOVE else 'High'


def education_level(education: float) -> str:
    return 'None' if education < SCHOOL_FROM else 'School' if education < UNIVERSITY_FROM else 'University'


class Contact:
    """A person the pilot knows, by their seed and date of birth, with what the pilot decided about them. A draft has no
    connection yet."""

    def __init__(self, seed: int, date_of_birth: datetime, connection: Optional[Connection] = None,
                 surname: Optional[str] = None, sympathy: float = 50.0) -> None:
        self.seed: int = seed
        self.date_of_birth: datetime = date_of_birth
        self.connection: Optional[Connection] = connection
        self.surname: Optional[str] = surname  # the pilot's, when the contact took it
        self.sympathy: float = sympathy
        self.surname_roll: float = random.random()  # decides, once, whether a child has the pilot's surname
        self._person: Optional[Person] = None

    @property
    def person(self) -> Person:
        """The person, made the first time it is asked for."""
        if self._person is None:
            self._person = Person.contact(self.seed, political_entity.THOSE_WHO_SHARE, self.date_of_birth, EPOCH)
            if self.surname is not None:
                self._person.surname = self.surname
            self._person.sympathy100 = self.sympathy
        return self._person

    def choose(self, connection: Optional[Connection], pilot_surname: str, pilot_roll: float,
               added: Sequence[Contact]) -> None:
        """The pilot chooses how this contact is connected to them, and so whether they have the pilot's surname, as a
        household passes it on (household.heritage). The pilot's came from their Main Progenitor or from one other
        progenitor, never two, by `pilot_roll` (drawn once for the pilot); a child has it as the pilot is their Main
        Progenitor or the other one, by the roll made with the draft, so that choosing again does not roll again."""
        self.connection = connection
        match connection:
            case Connection.MAIN_PROGENITOR:
                takes: bool = pilot_roll < SURNAME_OF_MAIN
            case Connection.PROGENITOR:
                takes = SURNAME_OF_MAIN <= pilot_roll < SURNAME_OF_MAIN + SURNAME_OF_OTHER and not any(
                    contact.connection is Connection.PROGENITOR and contact.surname is not None for contact in added)
            case Connection.MAIN_CHILD:
                takes = self.surname_roll < SURNAME_OF_MAIN
            case Connection.CHILD:
                takes = self.surname_roll < SURNAME_OF_OTHER
            case _:
                takes = False
        self.surname = pilot_surname if takes else None
        self._person = None  # made again, with the surname

    def serialize(self) -> dict:
        return {
            'seed': self.seed,
            'date_of_birth': self.date_of_birth.isoformat(),
            'connection': self.connection.name if self.connection is not None else None,
            'surname': self.surname,
            'sympathy': self.sympathy,
        }

    @staticmethod
    def deserialize(loaded: dict) -> Contact:
        return Contact(loaded['seed'], datetime.fromisoformat(loaded['date_of_birth']),
                       Connection[loaded['connection']] if loaded['connection'] else None, loaded['surname'],
                       loaded['sympathy'])


def is_possible(connection: Connection, identity: PilotIdentity, added: Sequence[Contact]) -> bool:
    """Whether the pilot can have another contact of this `connection`, whoever the person is: what the pilot and the
    contacts already added allow (the family, the progenitors, an ex needing an adult with some sexuality)."""
    family: bool = identity.rising is Person.Rising.FAMILY
    mains: int = sum(1 for contact in added if contact.connection is Connection.MAIN_PROGENITOR)
    progenitors: int = sum(1 for contact in added if contact.connection is Connection.PROGENITOR)
    match connection:
        case Connection.MAIN_PROGENITOR:
            return family and mains == 0 and progenitors < 2
        case Connection.PROGENITOR:
            if family:
                return progenitors < 3 and not (mains and progenitors)
            return progenitors == 0  # raised by the Community: one progenitor at most
        case Connection.EX:
            return identity.age_at(EPOCH) >= STUDENT_AGE_MAX and identity.sexuality >= LOW_BELOW
        case _:
            return True


def is_allowed(connection: Connection, person: Person, identity: PilotIdentity, added: Sequence[Contact]) -> bool:
    """Whether `person` can be `connection` of the pilot, given the contacts already added (see the module's docstring).
    Ages are in whole years at the start of the game."""
    if not is_possible(connection, identity, added):
        return False
    gap: int = person.age - identity.age_at(EPOCH)  # how many years older than the pilot
    elder: bool = gap >= AGE_GAP
    match connection:
        case Connection.MAIN_PROGENITOR | Connection.PROGENITOR | Connection.TUTOR:
            return elder
        case Connection.FELLOW:
            return abs(gap) <= FELLOW_SPREAD
        case Connection.EX:
            return min(person.age, identity.age_at(EPOCH)) >= STUDENT_AGE_MAX \
                and min(person.sexuality, identity.sexuality) >= LOW_BELOW \
                and compatible(identity, person)
        case Connection.MAIN_CHILD | Connection.CHILD:
            return gap <= -AGE_GAP
        case _:  # a friend, an enemy
            return True


def _age_window(connection: Optional[Connection], pilot_age: int) -> tuple[int, int]:
    """The whole ages (both included) a person that can be `connection` may have, before their lifespan limits them."""
    match connection:
        case Connection.MAIN_PROGENITOR | Connection.PROGENITOR | Connection.TUTOR:
            return pilot_age + AGE_GAP, MAX_AGE
        case Connection.FELLOW:
            return max(0, pilot_age - FELLOW_SPREAD), pilot_age + FELLOW_SPREAD
        case Connection.EX:
            return STUDENT_AGE_MAX, MAX_AGE
        case Connection.MAIN_CHILD | Connection.CHILD:
            return 0, pilot_age - AGE_GAP
        case _:
            return 0, MAX_AGE


def _draw_date_of_birth(my_random: random.Random, seed: int, low: int, high: int) -> Optional[datetime]:
    """A date of birth that makes a person of the seed an age from `low` to `high` whole years at the start of the
    game, alive (under their lifespan); None when there is no such age."""
    top: float = min(high + 1, lifespan_of(seed) - 0.01)
    if low >= top:
        return None
    return EPOCH - timedelta(seconds=my_random.uniform(low, top) * SECONDS_PER_YEAR)


def draw_contact(identity: PilotIdentity, added: Sequence[Contact], connection: Optional[Connection] = None,
                 my_random: Optional[random.Random] = None) -> Optional[Contact]:
    """A new person for the pilot to know. With a connection, one that fits it (None if none is found in MAX_TRIES
    draws); without, anybody who is alive. The person is a draft: the pilot has not chosen the connection yet."""
    my_random = my_random or random.Random()
    if connection is not None and not is_possible(connection, identity, added):
        return None
    low, high = _age_window(connection, identity.age_at(EPOCH))
    for _ in range(MAX_TRIES):
        seed: int = my_random.getrandbits(63)
        date_of_birth: Optional[datetime] = _draw_date_of_birth(my_random, seed, low, high)
        if date_of_birth is None:
            continue
        contact = Contact(seed, date_of_birth)
        if connection is None or is_allowed(connection, contact.person, identity, added):
            return contact
    return None


def random_pilot(min_age: int, max_age: int, my_random: Optional[random.Random] = None) -> Person:
    """A person from scratch of an age from `min_age` to `max_age` at the start of the game, alive: what the first mask
    takes when the pilot asks to be randomized."""
    my_random = my_random or random.Random()
    while True:
        seed: int = my_random.getrandbits(63)
        date_of_birth: Optional[datetime] = _draw_date_of_birth(my_random, seed, min_age, max_age)
        if date_of_birth is not None:
            return Person.contact(seed, political_entity.THOSE_WHO_SHARE, date_of_birth, EPOCH)


def profile_fields(person: Person) -> list[tuple[str, str]]:
    """What the pilot is shown of a contact, in plain words: the numbers are given as female, androgyne or male, and as
    low, medium or high."""
    import game_environment as gem
    retired: bool = person.retirement_at <= gem.current_environment.date_time
    return [
        ('Name', person.name),
        ('Surname', person.surname),
        ('Pronoun', person.pronoun.name.capitalize()),
        ('Physiology', physiognomy(person.physiology).capitalize()),
        ('Attracted to', physiognomy(person.attracted_to).capitalize()),
        ('Title', person.get_title()),
        ('Empathy', level(person.empathy100)),
        ('Sociability', level(person.sociability100)),
        ('Loyalty', level(person.loyalty100)),
        ('D.O.B.', f"{person.dob.strftime('%Y-%m-%d')} ({person.age})"),
        ('Perception', level(person.perception)),
        ('Education', education_level(person.education)),
        ('Residency', str(person.residency)),
        ('Role', 'Retired' if retired else person.role.name),
    ]


def distribute_sympathy(contacts: Sequence[Contact]) -> None:
    """Shares the sympathy pool among the contacts, by the weight of their connection: SYMPATHY_POOL plus the reputation
    of all the enemies, shared among the others. The share is a change of sympathy, so the usual curve holds it
    within 0 to 100. Each enemy gets ENEMY_SYMPATHY instead."""
    enemies: list[Contact] = [contact for contact in contacts if contact.connection is Connection.ENEMY]
    others: list[Contact] = [contact for contact in contacts if contact.connection is not Connection.ENEMY]
    for enemy in enemies:
        enemy.person.nudge_sympathy(ENEMY_SYMPATHY)
        enemy.sympathy = enemy.person.sympathy100
    if not others:
        return
    pool: float = max(0.0, SYMPATHY_POOL + sum(enemy.person.reputation for enemy in enemies))
    total_weight: float = sum(SYMPATHY_WEIGHTS[contact.connection] for contact in others if contact.connection)
    for contact in others:
        assert contact.connection is not None, "A contact is shared a part of the pool only with a connection"
        contact.person.nudge_sympathy(pool * SYMPATHY_WEIGHTS[contact.connection] / total_weight)
        contact.sympathy = contact.person.sympathy100
