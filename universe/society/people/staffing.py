"""Who works in a settlement, and when: the staffing history, replayed from the seed every time the settlement is made.

A settlement hires people, one at a time, to fill the teams its size asks for; they leave (retirement, or an arrest the
pilot caused) and the same day somebody is hired for their role. The Nth person hired in a settlement, over all roles,
has the seed `derive(settlement.seed, 'person', N)`, so the same history always gives the same people. Only what the
pilot changed is saved (a person's `status_changes`), and the replay applies it at its date.

The replay runs from the settlement's founding (not before STAFFING_START) to the game date, and goes on as the game
date moves. When several things happen at the same instant, the departures come first (by hire order), then the
enlargements, and the hires follow, role by role.

From the size at which people live in a settlement with their families (`Settlement.FAMILIES_FROM_SIZE`), the staff
are residents too (residents.py has their lives): the families of the staff present then move in (household.py
replays their past), a free job goes first to the jobless resident who fits it best (any job is better than none),
then to a former resident who comes back for it, and only when nobody here can take it does a newcomer come, whose
household moves in and competes at once. Everybody hired has the role's ages and, where it asks for one, a degree. The
newcomers alone count in N, so the people hired before keep their seeds. A resident who retires stays until their
death; one who is arrested leaves, their household stays.

A retirement or an arrest is told as a tiding of its settlement only (the source at the end of this module).

The rota is made from the people present: in each role the newest `teams` members are the substitutes and the rest are
cut into teams in order of hire, so any change reshuffles teams and shifts. That is intended.
"""

from __future__ import annotations
import heapq
from datetime import date, datetime
from typing import TYPE_CHECKING, Dict, Iterator, List, Optional, Tuple

import time

from universe.society.people import staffing_cache
from universe.society.people.residents import DEATH, LIFE, Resident, Residents
from universe.society.people.role import ROLES_BY_NAME
from universe.society.politics import tidings
from universe.structure import seeds

if TYPE_CHECKING:
    from universe.society.people.person import Person
    from universe.society.people.role import Role
    from universe.artifacts.settlements.settlement import Settlement
    from universe.structure.stellar_system import StellarSystem

STAFFING_START = datetime(620, 1, 1)  # an older settlement starts with the staff of its size at this date

_DEPARTURE = 1  # the kinds of event, in the order they are handled at the same instant (with residents.DEATH, LIFE)
_ENLARGEMENT = 2


class Staffing:
    """The staff history of one settlement, up to the date it was last advanced to (see advance)."""

    def __init__(self, settlement: Settlement) -> None:
        self.settlement: Settlement = settlement
        self.everyone: List[Person] = []  # all hired so far, in order of hire: index N is the Nth person
        self._from_life: List[bool] = []  # for each of everyone: hired here as a resident (Person.from_life), or not
        self._started: bool = False  # whether advance was called: the first call may resume from the cache
        self._advancing: bool = False  # whether a replay is under way (see advance)
        self.teams: Dict[Role, int] = {}  # the teams of each role now, from the settlement's size
        self._present: Dict[Role, List[Person]] = {}
        self._gone: set[int] = set()  # indices of the people who have left
        self.retirements: List[tuple[datetime, Person]] = []  # when each retirement was replayed, in order
        self.arrests: List[tuple[datetime, Person]] = []  # the same for the departures by an arrest
        self.families: bool = False  # from FAMILIES_FROM_SIZE on
        self.residents: Residents = Residents(self)
        self._newcomers: int = 0  # the people hired from outside: N of the seed of the next one
        self._arranged: Dict[Role, List[Person]] = {}  # cache of arranged(), cleared at every change
        # (date, kind, order): order is the hire index of a departure, the position in the dates of an enlargement, and
        # what the residents' own events say (see Residents.handle)
        self.events: List[tuple[datetime, int, int]] = [
            (max(date, STAFFING_START), _ENLARGEMENT, number)
            for number, date in enumerate(settlement.enlargement_dates)
        ]
        heapq.heapify(self.events)

    @property
    def next_change_at(self) -> Optional[datetime]:
        """When the staff changes next (a departure or an enlargement), None if never."""
        return self.events[0][0] if self.events else None

    @property
    def advancing(self) -> bool:
        """Whether a replay is under way: then a person being made must not replay the staff again."""
        return self._advancing

    def advance(self, until: datetime) -> bool:
        """Brings the replay up to `until`, unless one is under way (then nothing happens: it is the same replay)."""
        if self._advancing:
            return False
        self._advancing = True
        try:
            return self._advance(until)
        finally:
            self._advancing = False

    def _advance(self, until: datetime) -> bool:
        """Replays everything that happens up to `until`, resuming the first time from the cache if it has this
        replay up to a date before it, and keeping it there if it took long. Returns whether the staff changed."""
        changed = False
        if not self._started:
            self._started = True
            data: Optional[dict] = staffing_cache.load(self.settlement, until)
            if data is not None:
                self._restore(data)
                changed = True
        started_at: float = time.perf_counter()
        while self.events and self.events[0][0] <= until:
            when = self.events[0][0]
            while self.events and self.events[0][0] == when:
                _, kind, order = heapq.heappop(self.events)
                if kind in (DEATH, LIFE):
                    self.residents.handle(order, when)
                elif kind == _DEPARTURE:
                    self._leave(order, when)
                else:
                    self.teams = self.settlement.teams_at_size(order + 1)
                    families_from: Optional[int] = self.settlement.FAMILIES_FROM_SIZE
                    if not self.families and families_from is not None and order + 1 >= families_from:
                        self._families_move_in(when)
            self._fill(when)
            while self.families and self.residents.after_fill(when):
                self._fill(when)
            changed = True
        if changed:
            self._arranged.clear()
        if time.perf_counter() - started_at > staffing_cache.WORTH_SECONDS:
            staffing_cache.store(self.settlement, until, self._snapshot(until))
        return changed

    def _snapshot(self, until: datetime) -> dict:
        """The state of the replay at `until` as plain data: the people by their seeds and hire indices."""
        index_of: Dict[int, int] = {id(person): index for index, person in enumerate(self.everyone)}
        return {
            'until': until,
            'teams': [(role.name, count) for role, count in self.teams.items()],
            'everyone': [(person.seed, person.role.name, person.hired_at, from_life)
                         for person, from_life in zip(self.everyone, self._from_life)],
            'present': [(role.name, [index_of[id(person)] for person in people])
                        for role, people in self._present.items()],
            'gone': sorted(self._gone),
            'retirements': [(when, index_of[id(person)]) for when, person in self.retirements],
            'arrests': [(when, index_of[id(person)]) for when, person in self.arrests],
            'events': list(self.events),
            'families': self.families,
            'newcomers': self._newcomers,
            'residents': self.residents.snapshot(),
        }

    def _restore(self, data: dict) -> None:
        """The state of `_snapshot`: the Persons made again in order of hire, as the replay made them."""
        from universe.society.people.person import Person  # local: the people load the world
        hires: Dict[int, int] = self.residents.restore(data['residents'])
        hired_at_index: Dict[int, int] = {index: seed for seed, index in hires.items()}
        self.everyone, self._from_life = [], []
        for index, (seed, role_name, hired_at, from_life) in enumerate(data['everyone']):
            role: Role = ROLES_BY_NAME[role_name]
            if from_life:
                person = Person.from_life(self.residents.by_seed[seed].life, self.settlement, role, hired_at,
                                          self.residents.name_giver, born_here=seed in self.residents.born_here)
            else:
                person = Person(seed, self.settlement, role, hired_at)
            self.everyone.append(person)
            self._from_life.append(from_life)
            if hired_at_index.get(index) == seed:
                self.residents.hired(self.residents.by_seed[seed], person, index)
        self.teams = {ROLES_BY_NAME[name]: count for name, count in data['teams']}
        self._present = {ROLES_BY_NAME[name]: [self.everyone[index] for index in indices]
                         for name, indices in data['present']}
        self._gone = set(data['gone'])
        self.retirements = [(when, self.everyone[index]) for when, index in data['retirements']]
        self.arrests = [(when, self.everyone[index]) for when, index in data['arrests']]
        self.events = list(data['events'])
        self.families = data['families']
        self._newcomers = data['newcomers']

    def depart(self, person: Person, when: datetime) -> None:
        """Schedules the departure of `person` at `when` (an arrest); the next `advance` to that date carries it out."""
        heapq.heappush(self.events, (when, _DEPARTURE, self.everyone.index(person)))

    def _leave(self, index: int, when: datetime) -> None:
        if index not in self._gone:
            self._gone.add(index)
            person = self.everyone[index]
            self._present[person.role].remove(person)
            if person.retirement_at <= when:
                self.retirements.append((when, person))
            else:
                self.arrests.append((when, person))
                resident: Optional[Resident] = self.residents.by_seed.get(person.seed)
                if resident is not None and not resident.gone:
                    self.residents.remove(resident, when)

    def free_job(self, resident: Resident) -> bool:
        """A resident is no longer here: their job, if they still have one, is free. Returns whether it was."""
        index: Optional[int] = resident.hire_index
        if index is None or index in self._gone or resident.person is None:
            return False
        self._gone.add(index)
        self._present[resident.person.role].remove(resident.person)
        return True

    def _fill(self, when: datetime) -> None:
        """Hires, role by role, until every role has the members its teams ask for."""
        if self.families:
            self._fill_from_residents(when)
            return
        for role, teams in self.teams.items():
            present = self._present.setdefault(role, [])
            while len(present) < teams * role.team_size:
                self._hire(role, when)

    def _hire(self, role: Role, when: datetime) -> Person:
        """A newcomer for `role`, from outside."""
        # local: the people load the world, which loads the settlements
        from universe.society.people.person import Person
        person = Person(seeds.derive(self.settlement.seed, 'person', self._newcomers), self.settlement, role, when)
        self._newcomers += 1
        self._employ(person, from_life=False)
        return person

    def _employ(self, person: Person, from_life: bool = True) -> int:
        """Adds a hire to the staff, as the last one, and returns its index. The index is taken here, not before the
        Person is made: making a Person can read the settlement's name, which can replay the staff."""
        index = len(self.everyone)
        self.everyone.append(person)
        self._from_life.append(from_life)
        self._present.setdefault(person.role, []).append(person)
        heapq.heappush(self.events, (person.departure_at, _DEPARTURE, index))
        return index

    def _families_move_in(self, when: datetime) -> None:
        """The settlement reaches the size of families: the staff present become residents, and their families come."""
        from universe.society.people.household import Life, past  # local: the people load the world
        from universe.society.people.person import core_of
        self.families = True
        for index, person in enumerate(self.everyone):
            if index not in self._gone:
                degree: bool = person.role.degree_required
                life = Life(core_of(person.seed, degree=degree), person.dob, degree=degree)
                self.residents.move_in(past(life, when), person, index, when)

    def _best_pair(self, free: List[Role], when: datetime) -> Optional[Tuple[Resident, Role]]:
        """The jobless resident and free role that fit each other best, of the ones the role accepts."""
        from universe.society.people.person import role_distance  # local: the people load the world
        best: Optional[Tuple[float, Resident, Role]] = None
        for resident in self.residents.jobless(when):
            age: float = resident.life.age_at(when)
            for role in free:
                if role.accepts(age, resident.life.education):
                    distance: float = role_distance(resident.life.core.ideal_role_dimensions, role)
                    if best is None or distance < best[0]:
                        best = (distance, resident, role)
        return None if best is None else (best[1], best[2])

    def _fill_from_residents(self, when: datetime) -> None:
        """Every free job, to the resident who fits it best; when nobody here can take one, to a newcomer, whose
        household moves in and competes for the rest."""
        from universe.society.people.household import Life, past  # local: the people load the world
        from universe.society.people.person import core_of
        while True:
            free: List[Role] = [role for role, teams in self.teams.items()
                                if len(self._present.setdefault(role, [])) < teams * role.team_size]
            if not free:
                return
            pair = self._best_pair(free, when) or self.residents.returner(free, when)
            if pair is not None and pair[0].gone:
                self._hire_returner(pair[0], pair[1], when)
            elif pair is not None:
                self._hire_resident(pair[0], pair[1], when)
            else:
                newcomer: Person = self._hire(free[0], when)
                index: int = len(self.everyone) - 1  # the newcomer, hired last
                degree = newcomer.role.degree_required
                life = Life(core_of(newcomer.seed, degree=degree), newcomer.dob, degree=degree)
                self.residents.move_in(past(life, when), newcomer, index, when)

    def _hire_resident(self, resident: Resident, role: Role, when: datetime) -> None:
        from universe.society.people.person import Person  # local: the people load the world
        person = Person.from_life(resident.life, self.settlement, role, when, self.residents.name_giver,
                                  born_here=resident.life.seed in self.residents.born_here)
        index: int = self._employ(person)
        self.residents.hired(resident, person, index)
        self.residents.chronicle.append((when, 'job', (resident.life.seed,), role.name))

    def _hire_returner(self, resident: Resident, role: Role, when: datetime) -> None:
        from universe.society.people.household import past  # local: the people load the world
        from universe.society.people.person import Person
        person = Person.from_life(resident.life, self.settlement, role, when, self.residents.name_giver,
                                  born_here=resident.life.seed in self.residents.born_here)
        index: int = self._employ(person)
        self.residents.come_back(resident, past(resident.life, when, since=resident.left_at), person, index, when)


    def arranged(self, role: Role) -> List[Person]:
        """The present members of `role`, team by team: each team's shift members first, its substitute (if the role has
        any) last. The substitutes are the newest members, the older of them for the first team."""
        if role not in self._arranged:
            members = self._present.get(role, [])
            teams = self.teams.get(role, 0)
            substitutes = members[len(members) - teams:] if role.vacation > 0 and teams else []
            regular = members[:len(members) - len(substitutes)]
            result: List[Person] = []
            for team in range(teams):
                result += regular[team * role.shifts:(team + 1) * role.shifts]
                result += substitutes[team:team + 1]
            self._arranged[role] = result
        return self._arranged[role]

    def person_with_seed(self, seed: int, when: datetime) -> Optional[Person]:
        """The person with that seed, hired here or a resident (as of `when`), one who left included; None if none."""
        person: Optional[Person] = next((person for person in self.everyone if person.seed == seed), None)
        resident: Optional[Resident] = self.residents.by_seed.get(seed)
        if person is None and resident is not None:
            person = self.residents.person_of(resident, when)
        return person

    def staff(self) -> List[Person]:
        """Everyone present, in the order of the roles and then of `arranged`."""
        return [person for role in self.teams for person in self.arranged(role)]


# The kinds of the residents' chronicle (residents.py) that are tidings, as which happening.
_CHRONICLED: dict[str, tidings.Happening] = {
    'couple': tidings.Happening.COUPLE, 'separation': tidings.Happening.SEPARATION,
    'birth': tidings.Happening.BIRTH, 'death': tidings.Happening.DEATH, 'widowed': tidings.Happening.WIDOWED,
    'job': tidings.Happening.NEW_JOB,
    'return': tidings.Happening.RETURN, 'university': tidings.Happening.LEFT_TO_STUDY,
    'unemployed': tidings.Happening.LEFT_JOBLESS,
}


@tidings.source
def _lives(system: StellarSystem, first: date, last: date) -> Iterator[tidings.Event]:
    """What happened in the lives of the residents of a settlement of this system is a tiding of that settlement only:
    the names (`facts['names']`, in the order of the chronicle's seeds) and the role, if any (`facts['role']`)."""
    for settlement in system.settlements():
        settlement.generate_staff()
        residents = settlement.staffing.residents
        for when, kind, people, role in residents.chronicle:
            if first <= when.date() <= last:
                names = [residents.name_of(seed, when) for seed in people]
                yield tidings.Event(when.date(), _CHRONICLED[kind], system, subject=names[0], settlement=settlement,
                                    facts={'names': names, 'role': role})


@tidings.source
def _retirements(system: StellarSystem, first: date, last: date) -> Iterator[tidings.Event]:
    """Each retirement and arrest in a settlement of this system is a tiding of that settlement only."""
    for settlement in system.settlements():
        settlement.generate_staff()
        for kind, departures in ((tidings.Happening.RETIREMENT, settlement.staffing.retirements),
                                 (tidings.Happening.ARREST, settlement.staffing.arrests)):
            for when, person in departures:
                if first <= when.date() <= last:
                    subject: str = f"{person.role.name} {person.name} {person.surname}"
                    yield tidings.Event(when.date(), kind, system, subject=subject, settlement=settlement)
