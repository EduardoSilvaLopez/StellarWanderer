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
replays their past), a free job goes first to a jobless resident drawn for it, the likelier the higher their
reputation and the better they fit (any job is better than none), then to a former resident who comes back for it,
and only when nobody here can take it does a newcomer come, whose household moves in and competes at once.
Everybody hired has the role's ages and, where it asks for one, a degree. The
newcomers alone count in N, so the people hired before keep their seeds. A resident who retires stays until their
death; one who is arrested leaves, their household stays.

A retirement or an arrest is told as a tiding of its settlement only (the source at the end of this module).

A haven has a Major where the outposts had a Coordinator, and a Major is elected, not hired (`Role.elected`): on
reaching the size, then every MAJOR_TERM, and at once, with the term starting again, when the post is free
(retirement, death, arrest, a quit). The SHORTLIST residents of highest sociability times reputation stand, one is
drawn by those weights, and the one in office may be drawn again. An elected resident leaves their job, if they had
one; a Major who is not re-elected is Unemployed, with their reputation. The Coordinator leaves, told by nobody.
The Major belongs to the municipality. Each election is of one part of it, drawn by its people: the core or a template
sector, so it costs the same whatever their number. One from a sector is that sector's (`sector_major`): the core then
has no Major until the next election, which comes at the term's end or when that Major retires or is arrested.

Each 1 January, the people working here gain their reputation for the year (Person.yearly_reputation_gain), so the
reputation of a person is their hire's plus what the raises have added since: the replay keeps it in the cache.

From `Settlement.DRAWN_TEAMS_FROM_SIZE` the jobs also grow with time, not only with the size: on the 1st of a month the
settlement opens the new teams it says (Settlement.drawn_teams_on), but not past the population its kind may ceil at
(Settlement.drawn_teams_ceiling, none for most). A haven instead opens on each 1 January the teams that give its long
jobless a post (Settlement.COVERS_UNEMPLOYMENT_FROM_SIZE). On reaching some sizes, as many open at once as bring it to a
population, or as many as a size says (Settlement.DRAWN_TEAMS_ON_REACHING);
the teams open one after the other, toward the settlement's ideal staff, where each role of TEAM_ROLES has the share
of its weight there (Settlement.team_weight). The role is drawn by how many people each role lacks against that share,
so the staff approaches the ideal by a different road in each settlement; the team is filled as any free job. The drawn
teams stay through the enlargements.

The rota is made from the people present: in each role the newest `teams` members are the substitutes and the rest are
cut into teams in order of hire, so any change reshuffles teams and shifts. That is intended.
"""

from __future__ import annotations
import heapq
import logging
import random
import threading
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any, Dict, Iterator, List, Optional, Tuple

import time

from universe.society.people import staffing_cache
from universe.society.people.residents import DEATH, LIFE, WEIGHT_FLOOR, Resident, Residents
from universe.society.people.role import MAJOR, ROLES_BY_SEED_KIND, TEAM_ROLES
from universe.society.politics import tidings
from universe.structure import seeds

if TYPE_CHECKING:
    from universe.society.people.person import Person
    from universe.society.people.role import Role
    from universe.artifacts.settlements.settlement import Settlement
    from universe.structure.stellar_system import StellarSystem

logger = logging.getLogger(__name__)

LONG_JOBLESS = timedelta(days=365)  # without a job for this long, a haven opens one for them
STAFFING_START = datetime(620, 1, 1)  # an older settlement starts with the staff of its size at this date

_DEPARTURE = 1  # the kinds of event, in the order they are handled at the same instant (with residents.DEATH, LIFE)
_ENLARGEMENT = 2
_RAISE = 4  # each 1 January: the people working here gain their reputation for the year (see _raise_staff)
_TEAMS = 5  # the 1st of each month: the new teams the settlement opens then (see _monthly_teams)
_ELECTION = 6  # the date the Major's term ends: its order is the number of elections held; a stale one is skipped
_MOVE_IN = 7  # the household of one of the staff moves in, on reaching the size of families: order = the hire index
_GROWTH = 8  # one more team of the growth on reaching a size, at the same instant (see _grow): its order is in _growths
_SECTOR_ELECTED = 'elected from sector'  # the chronicle's kinds for a Major of a template sector: the name is the text
_SECTOR_RE_ELECTED = 're-elected from sector'
_SECTOR_ARRESTED = 'arrested in sector'
_SLICED = (_MOVE_IN, _GROWTH)  # the events a slice may end before, within their instant (see _replay)
MAJOR_TERM = timedelta(days=round(6 * 365.2425))
SHORTLIST = 5  # the candidates of an election: the ones of highest sociability times reputation
TEAMS_GUARD = 6000  # more teams than this at once is a bug: the opening stops, with a warning


class Staffing:
    """The staff history of one settlement, up to the date it was last advanced to (see advance)."""

    def __init__(self, settlement: Settlement) -> None:
        self.settlement: Settlement = settlement
        self._reset()

    def _reset(self) -> None:
        """The state of a replay that has not started: also what a cache that cannot be restored is dropped for."""
        settlement: Settlement = self.settlement
        self.everyone: List[Person] = []  # all hired so far, in order of hire: index N is the Nth person
        self._from_life: List[bool] = []  # for each of everyone: hired here as a resident (Person.from_life), or not
        self._started: bool = False  # whether advance was called: the first call may resume from the cache
        self._advancing: bool = False  # whether a replay is under way (see advance)
        self._reached: Optional[datetime] = None  # the date the replay has been carried to, None before the first
        self._cached_at: Optional[datetime] = None  # the date of the snapshot in the cache that this replay knows of
        self._worked: float = 0.0  # seconds of replay since the cache, to tell whether keeping it is worth it
        self._storing: Optional[threading.Thread] = None  # the snapshot being written, while the replay waits
        self.teams: Dict[Role, int] = {}  # the teams of each role now: the size's, and the drawn ones
        self.drawn: Dict[Role, int] = {}  # the teams opened for the Unemployed (see _draw_teams)
        self._draws: int = 0  # the teams drawn so far: the key of the next draw
        self._present: Dict[Role, List[Person]] = {}
        self._gone: set[int] = set()  # indices of the people who have left
        self.retirements: List[tuple[datetime, Person]] = []  # when each retirement was replayed, in order
        self.arrests: List[tuple[datetime, Person]] = []  # the same for the departures by an arrest
        self.families: bool = False  # from FAMILIES_FROM_SIZE on
        self.residents: Residents = Residents(self)
        self._elections: int = 0  # the elections held so far: the key of the next draw
        self._last_major: Optional[Person] = None  # the last one elected, who may have left since
        # The Major elected from a template sector: its number, the template person, the date elected and their
        # reputation; None while the Major is the core's.
        self.sector_major: Optional[Tuple[int, int, datetime, float]] = None
        self._newcomers: int = 0  # the people hired from outside: N of the seed of the next one
        self._arranged: Dict[Role, List[Person]] = {}  # cache of arranged(), cleared at every change
        # The growths on reaching a size still under way: [population to reach or None, teams still to open, the size
        # they are opened at, teams opened so far]. One team an event, so that a slice can end between two (see advance)
        self._growths: List[List[Any]] = []
        # (date, kind, order): order is the hire index of a departure, the position in the dates of an enlargement, and
        # what the residents' own events say (see Residents.handle)
        self.events: List[tuple[datetime, int, int]] = [
            (max(date, STAFFING_START), _ENLARGEMENT, number)
            for number, date in enumerate(settlement.enlargement_dates)
        ]
        self.events.append((datetime(STAFFING_START.year + 1, 1, 1), _RAISE, 0))
        self.events.append((datetime(STAFFING_START.year + 1, 1, 1), _TEAMS, 0))
        heapq.heapify(self.events)

    @property
    def next_change_at(self) -> Optional[datetime]:
        """When the staff changes next (a departure or an enlargement), None if never."""
        return self.events[0][0] if self.events else None

    @property
    def advancing(self) -> bool:
        """Whether a replay is under way: then a person being made must not replay the staff again."""
        return self._advancing

    def made_to(self, when: datetime) -> bool:
        """Whether the replay has been carried to `when`, or beyond."""
        return self._reached is not None and self._reached >= when

    def advance(self, until: datetime, deadline: Optional[float] = None) -> bool:
        """Brings the replay up to `until`, unless one is under way (then nothing happens: it is the same replay). With
        a `deadline` (of time.perf_counter), it may stop before, between two instants, and go on at the next call with
        the same result (see made_to): the background preparation (staffing_warm_up.py)."""
        if self._advancing:
            return False
        self._advancing = True
        try:
            return self._advance(until, deadline)
        finally:
            self._advancing = False

    def resume(self, until: datetime) -> bool:
        """The first time only: the replay resumed from the cache, if it has it up to a date not after `until`. Asked
        before an advance to an earlier date, so that the cache of a later one still serves (PortalBase.name). Returns
        whether it was resumed."""
        if self._advancing:
            return False
        self._advancing = True  # as in advance: a person made by the restore must not replay the staff
        try:
            return self._resume(until)
        finally:
            self._advancing = False

    def _resume(self, until: datetime) -> bool:
        if self._started:
            return False
        self._started = True
        data: Optional[dict] = staffing_cache.load(self.settlement, until)
        if data is None:
            return False
        restoring_since: float = time.perf_counter()
        try:
            self._restore(data)
        except Exception as error:  # a file the code no longer reads: the replay starts from the founding
            logger.warning(f"Staffing of settlement {self.settlement.seed}: the cache of "
                           f"{data['until']:%Y-%m-%d} could not be restored ({error!r}) and is not used")
            advancing: bool = self._advancing
            self._reset()
            self._started, self._advancing = True, advancing  # the reset cleared them, and the replay goes on
            return False
        logger.debug(f"Staffing of settlement {self.settlement.seed}: resumed from the cache of "
                    f"{data['until']:%Y-%m-%d} in {time.perf_counter() - restoring_since:.1f} s")
        self._reached = self._cached_at = data['until']
        return True

    def _advance(self, until: datetime, deadline: Optional[float]) -> bool:
        """Replays everything that happens up to `until`, resuming the first time from the cache if it has this
        replay up to a date before it. The replay is kept at the 1 January of `until`'s year, if getting there took
        long. Returns whether the staff changed."""
        if self._storing is not None and self._storing.is_alive():
            if deadline is not None:
                return False  # the background preparation waits: the replay must not change what is being stored
            self._storing.join()
        self._storing = None
        changed = self._resume(until)
        started_at: float = time.perf_counter()
        checkpoint: datetime = datetime(until.year, 1, 1)
        if self._reached is None or self._reached <= checkpoint:  # else the replay is past it already
            done, replayed = self._replay(checkpoint, deadline)
            changed = replayed or changed
            self._worked += time.perf_counter() - started_at
            if not done:
                return changed
            newer: bool = self._cached_at is None or self._cached_at < checkpoint
            if self._worked > staffing_cache.WORTH_SECONDS and newer:
                if deadline is None:
                    staffing_cache.store(self.settlement, self._snapshot(checkpoint))
                else:  # in the background, a thread: the pickling would hang a frame for a second
                    self._storing = threading.Thread(target=self._store, args=(checkpoint,), daemon=True)
                    self._storing.start()
                self._cached_at, self._worked = checkpoint, 0.0
                if self._storing is not None:
                    return changed
            started_at = time.perf_counter()
        done, replayed = self._replay(until, deadline)
        changed = replayed or changed
        self._worked += time.perf_counter() - started_at
        if done:
            self._reached = until
        return changed

    def _replay(self, until: datetime, deadline: Optional[float] = None) -> Tuple[bool, bool]:
        """Carries out the events up to `until`, or up to the first instant that ends past the `deadline`. Returns
        whether it got to `until`, and whether the staff changed."""
        changed = False
        done = True
        while self.events and self.events[0][0] <= until:
            if deadline is not None and time.perf_counter() > deadline:
                done = False
                break
            when = self.events[0][0]
            interrupted = False
            while self.events and self.events[0][0] == when:
                if deadline is not None and self.events[0][1] in _SLICED and time.perf_counter() > deadline:
                    interrupted = True  # the rest of the instant, then its _settle, at the next call: the same result
                    break
                _, kind, order = heapq.heappop(self.events)
                if kind in (DEATH, LIFE):
                    self.residents.handle(order, when)
                elif kind == _DEPARTURE:
                    self._leave(order, when)
                elif kind == _RAISE:
                    self._raise_staff(when)
                elif kind == _TEAMS:
                    self._monthly_teams(when)
                elif kind == _ELECTION:
                    if order == self._elections:
                        self._elect(when)
                elif kind == _GROWTH:
                    self._grow(order, when)
                elif kind == _MOVE_IN:
                    self._move_in_household(order, when)
                else:
                    self.teams = dict(self.settlement.teams_at_size(order + 1))
                    for role, count in self.drawn.items():
                        self.teams[role] = self.teams.get(role, 0) + count
                    for role in self.settlement.roles_leaving_at_size(order + 1):
                        self._send_away(role)
                    families_from: Optional[int] = self.settlement.FAMILIES_FROM_SIZE
                    if not self.families and families_from is not None and order + 1 >= families_from:
                        self._families_move_in(when)
                    population: Optional[int] = self.settlement.population_on_reaching(order + 1)
                    extra: int = self.settlement.DRAWN_TEAMS_ON_REACHING.get(order + 1, 0)
                    if self.families and (population is not None or extra):
                        self._growths.append([population, extra, order + 1, 0])
                        heapq.heappush(self.events, (when, _GROWTH, len(self._growths) - 1))
            changed = True
            if interrupted:
                done = False
                break
            self._settle(when)
        if changed:
            self._arranged.clear()
        return done, changed

    def _raise_staff(self, when: datetime) -> None:
        """The reputation of the people working here grows each 1 January (see Person.yearly_reputation_gain), and the
        next raise is booked."""
        city: bool = self.settlement.size_at(when) >= self.settlement.CITY_FROM_SIZE
        for people in self._present.values():
            for person in people:
                person.reputation += person.yearly_reputation_gain(city)
        heapq.heappush(self.events, (when.replace(year=when.year + 1), _RAISE, 0))
        if self.families:
            self.residents.yearly(when)

    def _settle(self, when: datetime) -> None:
        """Every free job given, and what follows for those left without one (see Residents.after_fill). A haven with
        no Major elects one first."""
        if self.families and self.teams.get(MAJOR, 0) and not self._present.get(MAJOR) and self.sector_major is None:
            self._elect(when)
        self._fill(when)
        while self.families and self.residents.after_fill(when):
            self._fill(when)

    def _monthly_teams(self, when: datetime) -> None:
        """The teams the settlement opens on the 1st of this month (Settlement.drawn_teams_on), and the next month
        booked."""
        heapq.heappush(self.events, (when.replace(year=when.year + when.month // 12, month=when.month % 12 + 1),
                                     _TEAMS, 0))
        if not self.families:
            return
        size: int = self.settlement.size_at(when)
        covering_from: Optional[int] = self.settlement.COVERS_UNEMPLOYMENT_FROM_SIZE
        if covering_from is not None and size >= covering_from:
            if when.month == 1:
                self._cover_unemployment(when, size)
            return
        ceiling: Optional[int] = self.settlement.drawn_teams_ceiling(size)
        for _ in range(self.settlement.drawn_teams_on(size, when)):
            if ceiling is not None and self._population(when) >= ceiling:
                return
            if not self._open_team(when, size):
                return

    def _cover_unemployment(self, when: datetime, size: int) -> None:
        """The year's teams: as many as give a post to everyone long jobless, one at least. The newly jobless are
        left to fill the posts that fall free, or each of those would bring a newcomer and their family."""
        def posts() -> int:
            return sum(count * role.team_size for role, count in self.teams.items())

        def long_jobless() -> int:
            since: datetime = when - LONG_JOBLESS
            return sum(1 for resident in self.residents.jobless(when)
                       if resident.jobless_since is not None and resident.jobless_since <= since)

        wanted: int = long_jobless()
        before: int = posts()
        while self._open_team(when, size):
            if posts() - before >= wanted or not long_jobless():
                return

    def _grow(self, order: int, when: datetime) -> None:
        """One team of a growth on reaching a size: first toward about the population the size asks for (see
        Settlement.POPULATION_ON_REACHING), then the teams it opens at once (Settlement.DRAWN_TEAMS_ON_REACHING). The
        next team is booked at the same instant."""
        growth: List[Any] = self._growths[order]
        population, extra, size, opened = growth
        if population is not None:
            if opened >= TEAMS_GUARD:
                logger.warning(f"{self.settlement.address()}: {TEAMS_GUARD} new teams on {when.date()} and still "
                               f"{self._population(when)} people, under {population}")
                growth[0] = None
            elif self._population(when) >= population or not self._open_team(when, self.settlement.size_at(when)):
                growth[0] = None
            else:
                growth[3] += 1
            heapq.heappush(self.events, (when, _GROWTH, order))
        elif extra > 0:
            growth[1] -= 1
            if self._open_team(when, size) and extra > 1:
                heapq.heappush(self.events, (when, _GROWTH, order))

    def _population(self, when: datetime) -> int:
        return sum(1 for resident in self.residents.here.values() if resident.life.dob <= when)

    def _open_team(self, when: datetime, size: int) -> bool:
        """A new team toward the ideal staff (see the module), filled at once. False if no role lacks people."""
        weights: List[float] = [self.settlement.team_weight(role, size) for role in TEAM_ROLES]
        posts: int = sum(count * role.team_size for role, count in self.teams.items())
        lacking: List[float] = [max(0.0, weight / sum(weights) * posts - self.teams.get(role, 0) * role.team_size)
                                for role, weight in zip(TEAM_ROLES, weights)]
        if sum(lacking) <= 0.0:
            return False
        draw = random.Random(seeds.derive(self.settlement.seed, 'team', self._draws))
        self._draws += 1
        role: Role = draw.choices(TEAM_ROLES, weights=lacking)[0]
        self.drawn[role] = self.drawn.get(role, 0) + 1
        self.teams[role] = self.teams.get(role, 0) + 1
        self._settle(when)
        return True

    def _store(self, checkpoint: datetime) -> None:
        """The thread of `_advance`: nothing else changes this replay until it ends."""
        try:
            staffing_cache.store(self.settlement, self._snapshot(checkpoint))
        except Exception:
            logger.exception(f"The staffing of settlement {self.settlement.seed} could not be cached")

    def _snapshot(self, until: datetime) -> dict:
        """The state of the replay at `until` as plain data: the people by their seeds and hire indices, and their
        reputation, which the raises have changed since they were made."""
        index_of: Dict[int, int] = {id(person): index for index, person in enumerate(self.everyone)}
        return {
            'until': until,
            'teams': [(role.seed_kind, count) for role, count in self.teams.items()],
            'drawn': [(role.seed_kind, count) for role, count in self.drawn.items()],
            'draws': self._draws,
            'everyone': [(person.seed, person.role.seed_kind, person.hired_at, from_life, person.reputation)
                         for person, from_life in zip(self.everyone, self._from_life)],
            'present': [(role.seed_kind, [index_of[id(person)] for person in people])
                        for role, people in self._present.items()],
            'gone': sorted(self._gone),
            'retirements': [(when, index_of[id(person)]) for when, person in self.retirements],
            'arrests': [(when, index_of[id(person)]) for when, person in self.arrests],
            'events': [self._event_without_arrest(event, until) for event in self.events],
            'growths': [list(growth) for growth in self._growths],
            'families': self.families,
            'newcomers': self._newcomers,
            'elections': self._elections,
            'sector_major': self.sector_major,
            'residents': self.residents.snapshot(),
        }

    def _sector_major_arrests(self, after: datetime) -> List[datetime]:
        """When the pilot had the sector's Major arrested, after `after`: the election that brings is the pilot's."""
        from universe.society.people.person import IMPRISONED  # local: the people load the world
        if self.sector_major is None:
            return []
        major: Person = self.settlement.sector_major(*self.sector_major)
        return [when for when, kind in major.status_changes if kind == IMPRISONED and when > after]

    def _event_without_arrest(self, event: tuple[datetime, int, int], until: datetime) -> tuple[datetime, int, int]:
        """The event as the snapshot keeps it: the departure of someone the pilot had arrested after `until` is the
        person's retirement, as the cache is of the settlement and not of the pilot (see _restore)."""
        from universe.society.people.person import IMPRISONED  # local: the people load the world
        when, kind, order = event
        if kind == _ELECTION and order == self._elections and when in self._sector_major_arrests(until):
            assert self.sector_major is not None
            term_end: datetime = self.sector_major[2] + MAJOR_TERM
            return min(term_end, self.settlement.sector_major(*self.sector_major).retirement_at), kind, order
        if kind == _DEPARTURE and when > until:
            person: Person = self.everyone[order]
            if any(change == (when, IMPRISONED) for change in person.status_changes):
                return person.retirement_at, kind, order
        return event

    def _restore(self, data: dict) -> None:
        """The state of `_snapshot`: the Persons made again in order of hire, as the replay made them."""
        from universe.society.people.person import IMPRISONED, Person  # local: the people load the world
        hires: Dict[int, int] = self.residents.restore(data['residents'])
        hired_at_index: Dict[int, int] = {index: seed for seed, index in hires.items()}
        self.everyone, self._from_life = [], []
        for index, (seed, role_kind, hired_at, from_life, reputation) in enumerate(data['everyone']):
            role: Role = ROLES_BY_SEED_KIND[role_kind]
            if from_life:
                person = Person.from_life(self.residents.by_seed[seed].life, self.settlement, role, hired_at,
                                          self.residents.name_giver, born_here=seed in self.residents.born_here)
            else:
                person = Person(seed, self.settlement, role, hired_at)
            person.reputation = reputation
            self.everyone.append(person)
            self._from_life.append(from_life)
            if hired_at_index.get(index) == seed:
                self.residents.hired(self.residents.by_seed[seed], person, index)
        self.teams = {ROLES_BY_SEED_KIND[kind]: count for kind, count in data['teams']}
        self.drawn = {ROLES_BY_SEED_KIND[kind]: count for kind, count in data['drawn']}
        self._draws = data['draws']
        self._present = {ROLES_BY_SEED_KIND[kind]: [self.everyone[index] for index in indices]
                         for kind, indices in data['present']}
        self._gone = set(data['gone'])
        self.retirements = [(when, self.everyone[index]) for when, index in data['retirements']]
        self.arrests = [(when, self.everyone[index]) for when, index in data['arrests']]
        self.events = list(data['events'])
        for index, person in enumerate(self.everyone):  # the arrests after the snapshot are of this game
            if index not in self._gone:
                self.events.extend((when, _DEPARTURE, index) for when, kind in person.status_changes
                                   if kind == IMPRISONED and when > data['until'])
        self.sector_major = data['sector_major']
        self._elections = data['elections']
        self.events.extend((when, _ELECTION, self._elections) for when in self._sector_major_arrests(data['until']))
        heapq.heapify(self.events)
        self.families = data['families']
        self._growths = [list(growth) for growth in data['growths']]  # the _GROWTH events index into them
        self._newcomers = data['newcomers']
        self._last_major = next((person for person in reversed(self.everyone) if person.role is MAJOR), None)

    def depart(self, person: Person, when: datetime) -> None:
        """Schedules the departure of `person` at `when` (an arrest); the next `advance` to that date carries it out.
        A template sector's person holds no job of the staff: only the Major among them leaves a post to fill."""
        if person in self.everyone:
            heapq.heappush(self.events, (when, _DEPARTURE, self.everyone.index(person)))
        elif self.sector_major is not None and self.settlement.sector_major(*self.sector_major).seed == person.seed:
            heapq.heappush(self.events, (when, _ELECTION, self._elections))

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

    def _send_away(self, role: Role) -> None:
        """Those of a role the settlement no longer has leave it, neither retired nor arrested; nothing is told."""
        for person in self._present.pop(role, []):
            self._gone.add(self.everyone.index(person))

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
        if person.role is MAJOR:
            self._last_major = person
        heapq.heappush(self.events, (person.departure_at, _DEPARTURE, index))
        return index

    def _families_move_in(self, when: datetime) -> None:
        """The settlement reaches the size of families: the staff present become residents, and their families come,
        one household an event of this instant (see _move_in_household)."""
        self.families = True
        for index in range(len(self.everyone)):
            if index not in self._gone:
                heapq.heappush(self.events, (when, _MOVE_IN, index))

    def _move_in_household(self, index: int, when: datetime) -> None:
        """One of the staff present when families came becomes a resident, and their family comes."""
        from universe.society.people.household import Life, past  # local: the people load the world
        from universe.society.people.person import core_of
        person: Person = self.everyone[index]
        degree: bool = person.role.degree_required
        life = Life(core_of(person.seed, degree=degree), person.dob, degree=degree)
        self.residents.move_in(past(life, when), person, index, when)

    def _applicant(self, role: Role, when: datetime, jobless: List[Resident]) -> Optional[Resident]:
        """The jobless resident who gets the vacancy of `role`, drawn among those the role accepts, each with the
        weight of their reputation times how well they fit it: the better known and the better suited have the better
        chance, and a long Unemployed, whose reputation has fallen, the worst. None if nobody here can take it.
        `jobless` is Residents.jobless at `when`, asked once for all the free jobs of an instant."""
        from universe.society.people.person import reputation_factor  # local: the people load the world
        applicants: List[Resident] = [resident for resident in jobless
                                      if role.accepts(resident.life.age_at(when), resident.life.education)]
        if not applicants:
            return None
        weights: List[float] = [
            (max(self.residents.reputation_now(resident, when), 0.0) + WEIGHT_FLOOR)
            * reputation_factor(resident.life.core.ideal_role_dimensions, role) for resident in applicants]
        draw = random.Random(seeds.derive(self.settlement.seed, 'vacancy', role.seed_kind, when.isoformat(),
                                          len(self._present.get(role, []))))
        return draw.choices(applicants, weights=weights)[0]

    def _elect(self, when: datetime) -> None:
        """The Major is elected, among the SHORTLIST residents of highest sociability times reputation, drawn with
        those weights. Whoever is elected leaves their job, if they had one; the Major in office, if somebody else is
        elected, is Unemployed from then, with their reputation (and may be elected again). The next election is
        MAJOR_TERM from now, whatever date was booked."""
        from universe.society.people.person import Person  # local: the people load the world
        draw = random.Random(seeds.derive(self.settlement.seed, 'election', self._elections))
        pool: List[Tuple[Any, float]] = self._electable(when, draw)
        if not pool:
            return
        sitting: Optional[Person] = next(iter(self._present.get(MAJOR, [])), None)
        shortlist: List[Tuple[Any, float]] = sorted(pool, key=lambda entry: -entry[1])[:SHORTLIST]
        chosen: Any = draw.choices([entry[0] for entry in shortlist], weights=[entry[1] for entry in shortlist])[0]
        self._elections += 1
        heapq.heappush(self.events, (when + MAJOR_TERM, _ELECTION, self._elections))
        if isinstance(chosen, tuple):
            self._elect_from_sector(chosen, when, sitting)
            return
        winner: Resident = chosen
        self._tell_sector_arrest(when)
        had_sector_major, self.sector_major = self.sector_major is not None, None
        seed: int = winner.life.seed
        if sitting is not None and winner.person is sitting:
            self.residents.chronicle.append((when, 'elected', (seed,), 're-elected'))
            return
        left: Optional[Person] = None if sitting is not None or self._last_major is None or had_sector_major \
            or self._last_major.seed == seed else self._last_major
        if sitting is not None:
            self.residents.step_down(self.residents.by_seed[sitting.seed], when)
        reputation: float = self.residents.reputation_now(winner, when)
        if winner.person is not None:
            self.residents.drop_job(winner)
        person = Person.from_life(winner.life, self.settlement, MAJOR, when, self.residents.name_giver,
                                  born_here=seed in self.residents.born_here)
        person.reputation = reputation
        self.residents.hired(winner, person, self._employ(person))
        self.residents.chronicle.append((when, 'elected', (seed,) if left is None else (seed, left.seed),
                                         '' if left is None else self._why_vacant(left, when)))

    def _electable(self, when: datetime, draw: random.Random) -> List[Tuple[Any, float]]:
        """Who may stand for Major at `when`, each with their weight: residents of the core, or (sector number, template
        person, reputation) of one template sector."""
        populations: List[int] = self.settlement.sector_populations(when)
        if any(populations):
            number: int = draw.choices(range(len(populations) + 1), weights=[len(self.residents.here), *populations])[0]
            if number:
                found = self.settlement.sector_candidates(number, when, MAJOR)
                if found:
                    return [((number, index, reputation), weight) for index, weight, reputation in found]
        return list(self.residents.electable(MAJOR, when))

    def _elect_from_sector(self, chosen: Tuple[int, int, float], when: datetime, sitting: Optional[Person]) -> None:
        """The person `chosen` (sector number, template person, reputation) is the Major: the core's, if any, steps
        down. The chronicle tells it by the person's name (a template's people are not among its residents). The next
        election is booked for when they leave (retirement or arrest), if it comes before the term's end."""
        self._tell_sector_arrest(when)
        if self.sector_major is not None and self.sector_major[:2] == chosen[:2]:
            major: Person = self.settlement.sector_major(*self.sector_major)
            self.residents.chronicle.append((when, _SECTOR_RE_ELECTED, (), f"{major.name} {major.surname}"))
            return
        if sitting is not None:
            self.residents.step_down(self.residents.by_seed[sitting.seed], when)
        self.sector_major = (chosen[0], chosen[1], when, chosen[2])
        major = self.settlement.sector_major(*self.sector_major)
        self.residents.chronicle.append((when, _SECTOR_ELECTED, (), f"{major.name} {major.surname}"))
        retires: datetime = major.departure_at  # an arrest the pilot made is replayed as well
        if retires < when + MAJOR_TERM:
            heapq.heappush(self.events, (retires, _ELECTION, self._elections))

    def _tell_sector_arrest(self, when: datetime) -> None:
        """The sitting sector's Major goes to the chronicle as arrested, if the election at `when` follows that."""
        if self.sector_major is None:
            return
        major: Person = self.settlement.sector_major(*self.sector_major)
        if major.is_imprisoned(when):
            self.residents.chronicle.append((when, _SECTOR_ARRESTED, (), f"{major.name} {major.surname}"))

    def _why_vacant(self, major: Person, when: datetime) -> str:
        """Why the Major's post was free at `when`, as the phrase the election's tiding gives."""
        resident: Optional[Resident] = self.residents.by_seed.get(major.seed)
        if resident is not None and resident.life.death <= when:
            return 'died'
        if any(person is major for _, person in self.arrests):
            return 'was arrested'
        if major.retirement_at <= when:
            return 'retired'
        return 'left the haven' if resident is not None and resident.gone else 'quit'

    def _fill_from_residents(self, when: datetime) -> None:
        """Every free job, to the resident who fits it best; when nobody here can take one, to a newcomer, whose
        household moves in and competes for the rest."""
        from universe.society.people.household import Life, past  # local: the people load the world
        from universe.society.people.person import core_of
        while True:
            free: List[Role] = [role for role, teams in self.teams.items() if not role.elected
                                if len(self._present.setdefault(role, [])) < teams * role.team_size]
            if not free:
                return
            pair: Optional[Tuple[Resident, Role]] = None
            jobless: List[Resident] = self.residents.jobless(when)
            for role in free:
                applicant: Optional[Resident] = self._applicant(role, when, jobless)
                if applicant is not None:
                    pair = (applicant, role)
                    break
            pair = pair or self.residents.returner(free, when)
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
        reputation: float = self.residents.reputation_now(resident, when)
        person = Person.from_life(resident.life, self.settlement, role, when, self.residents.name_giver,
                                  born_here=resident.life.seed in self.residents.born_here)
        person.reputation = reputation  # the one they had: the role gives its raises from now on, not a bonus
        index: int = self._employ(person)
        self.residents.hired(resident, person, index)
        self.residents.chronicle.append((when, 'job', (resident.life.seed,), role.seed_kind))

    def _hire_returner(self, resident: Resident, role: Role, when: datetime) -> None:
        from universe.society.people.household import past  # local: the people load the world
        from universe.society.people.person import Person
        reputation: float = self.residents.reputation_now(resident, when)
        person = Person.from_life(resident.life, self.settlement, role, when, self.residents.name_giver,
                                  born_here=resident.life.seed in self.residents.born_here)
        person.reputation = reputation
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
    'unemployed': tidings.Happening.LEFT_JOBLESS, 'quit': tidings.Happening.QUIT_JOB,
    'elected': tidings.Happening.ELECTED_MAJOR, _SECTOR_ELECTED: tidings.Happening.ELECTED_MAJOR,
    _SECTOR_RE_ELECTED: tidings.Happening.ELECTED_MAJOR, _SECTOR_ARRESTED: tidings.Happening.ARREST,
}
_CHRONICLED_ROLE = ('job', 'return', 'quit')  # the kinds whose last field is a role (the others': a cause, or nothing)


@tidings.source
def _lives(system: StellarSystem, first: date, last: date) -> Iterator[tidings.Event]:
    """What happened in the lives of the residents of a settlement of this system is a tiding of that settlement only:
    the names (`facts['names']`, in the order of the chronicle's seeds) and the role, or the cause, if any
    (`facts['role_or_cause']`)."""
    for settlement in system.settlements():
        settlement.generate_staff()
        residents = settlement.staffing.residents
        for when, kind, people, role_or_cause in residents.chronicle:
            if first <= when.date() <= last:
                names = [residents.name_of(seed, when) for seed in people]
                cause = role_or_cause
                # a template's person is told by their name: they are not among the residents
                if kind in (_SECTOR_ELECTED, _SECTOR_RE_ELECTED, _SECTOR_ARRESTED):
                    names, cause = [role_or_cause], 're-elected' if kind == _SECTOR_RE_ELECTED else ''
                if kind in _CHRONICLED_ROLE:  # the chronicle keeps the role's seed_kind: the title is for the screen
                    cause = ROLES_BY_SEED_KIND[role_or_cause].name
                yield tidings.Event(when.date(), _CHRONICLED[kind], system, subject=names[0], settlement=settlement,
                                    facts={'names': names, 'role_or_cause': cause})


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
