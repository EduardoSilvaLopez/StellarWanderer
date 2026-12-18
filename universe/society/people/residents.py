"""The people who live in a settlement with their families (from `Settlement.FAMILIES_FROM_SIZE`): who lives there,
their couples, children, deaths and departures, on the clock of the staffing replay (staffing.py), which gives the
jobs.

Each event is drawn once, when it happens, from its own seed, and draws the dates of what follows (household.py has
the rules): a single looks for a partner among the singles here, a couple forms with its end and its births, a child
comes of age at 16 and is an adult at 20. From 16, one who does not study and finds no job is Unemployed, as an adult
is. Those who leave: before the settlement has a university, a teen who goes to study; an Unemployed whose reputation
falls to a fifth of their loyalty; a separated partner unhappy with their role (an Unemployed one is); each taking the
minors they are the Main Progenitor of.

An Unemployed whose partner works here and who has a minor here is held by the family: they stay until their
reputation falls below 0, and then leave alone, the couple ended and the minors left with the partner. A couple both
Unemployed leave together, with their minors, when the first of them would leave. Each 1 January, a parent in a couple
who is not happy with their job may quit it (QUIT_CHANCE): Unemployed from then, they may take any job, as the others.

A child raised by the Community is a resident only where there is a collective house
(`Settlement.COLLECTIVE_HOUSE_FROM_SIZE`): it has no Main Progenitor, so it follows nobody and belongs to no household
(the State holds two thirds of its custody; the third of a progenitor is `Birth.main_progenitor`). Elsewhere it is a
relative elsewhere: known (for the names), never a resident.

Who left to study or for want of a job may come back when a job here is free for them (see returner), with the
household they made outside: the longer away, the less willing.

What changes in their lives is kept in `chronicle`, which the settlement tells as its tidings (staffing.py).
"""

from __future__ import annotations

import heapq
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from universe.society.people.role import CHILD, CHILD_AGE_MAX, STUDENT, STUDENT_AGE_MAX, UNEMPLOYED, UNIVERSITY_FROM
from universe.structure import seeds

if TYPE_CHECKING:
    from universe.society.people.household import Birth, Couple, Household, Life
    from universe.society.people.person import Person
    from universe.society.people.role import Role
    from universe.society.people.staffing import Staffing

COMING_OF_AGE = 16  # years: from it a child works, studies or leaves
REPUTATION_LOSS = 2.5  # a year, of an Unemployed adult's reputation, until UNEMPLOYED_UNTIL...
UNEMPLOYED_UNTIL = 65
LEAVES_AT_LOYALTY = 0.2  # ...who leaves when it falls to this share of their loyalty (at least 1): about 6% at once,
# half within 6 years (common/design/population.md)
HELD_UNTIL = 0.0  # the reputation below which one held by their family leaves all the same
WEIGHT_FLOOR = 1e-3  # added to the weights of the draws by reputation, so that nobody's is ever zero
QUIT_CHANCE = 0.1  # a year, of quitting a job at the edge of not happy (CONTENT_MAX_DIST); in proportion beyond it

RETURN_HALF_LIFE = 5.0  # years away after which a former resident is half as willing to come back for a job...
RETURN_UNTIL = 20.0  # ...and after which they never do
RETURNING = ('university', 'no job', 'unemployed')  # the reasons to leave of the ones who may come back
DAYS_PER_YEAR = 365.2425
# The margin of the dates of birth that tell an age for sure without working it out (see _born_between): far wider than
# any rounding of the dates
SURE_MARGIN = timedelta(days=2)
DEATH = 0  # the kinds of the staffing's events that are the residents': a death before anything else at its instant
LIFE = 3  # the rest, after the jobs have changed


@dataclass
class Resident:
    """Somebody who lives here with their family: their Life, their Person once hired here (None while they have no
    job, see Person.from_life), their couple now, and the Main Progenitor they would follow (a minor)."""
    life: Life
    person: Optional[Person] = None
    hire_index: Optional[int] = None  # their index in Staffing.everyone, once hired
    gone: bool = False  # dead, arrested or left
    couple: Optional[Couple] = None
    main_progenitor: Optional[int] = None
    looks: int = 0  # how many times they looked for a partner here: the key of each draw
    jobless_since: Optional[datetime] = None  # an Unemployed (16 or older) with no job here, from when (see after_fill)
    unemployed_from: Optional[float] = None  # their reputation then, which falls REPUTATION_LOSS a year
    left_at: Optional[datetime] = None  # for one who may come back (RETURNING): when they left...
    away_since: Optional[datetime] = None  # ...and from when they count as away (a student: from graduating, at 20)
    graduate: bool = False
    left_with: Tuple[Resident, ...] = ()  # the minors who left with them


class Residents:
    """The residents of one settlement, replayed with its staffing (see staffing.Staffing.advance)."""

    def __init__(self, staffing: Staffing) -> None:
        self.staffing: Staffing = staffing
        self.by_seed: Dict[int, Resident] = {}  # the gone included
        # The ones not gone, and of them the ones without a job here, in the order of by_seed: the draws read them in
        # that order, and a settlement keeps far more of the gone than it has residents (see _reindex)
        self.here: Dict[int, Resident] = {}
        self._unhired: Dict[int, Resident] = {}
        self._unhired_stale: bool = False  # a job was dropped: `unhired` makes the dict again when it is next read
        self.departures: List[Tuple[datetime, Resident, str]] = []  # who left, when, and why
        self.deaths: List[Tuple[datetime, Resident]] = []
        self.returns: List[Tuple[datetime, Resident]] = []  # who came back, when
        # What happened to whom, as (when, kind, seeds, role): a couple, a separation, a birth (the child, then the
        # progenitors), a death, a job, a return or a quit (with the role), a departure to study or for want of a job.
        # (when, kind, the seeds involved, the role's seed_kind for a job, a return and a quit, else a cause or '')
        self.chronicle: List[Tuple[datetime, str, Tuple[int, ...], str]] = []
        self.history: List[Tuple[datetime, str, Tuple[int, ...], str]] = []  # what happened before the arrivals
        self.born_here: set[int] = set()  # the seeds of those born into a household here: it is their birthplace
        self._freed: bool = False  # whether a job was freed since after_fill last looked
        self._may_return: List[Resident] = []
        self._shown: Dict[int, Tuple[Role, bool, Person]] = {}  # the Persons of the residents without a job, as shown
        self._lives: Dict[int, Life] = {}  # every Life the households know of, for the names children take
        self._name_givers: Dict[int, Person] = {}  # people made only to read their names and reputation
        self._happenings: List[Tuple[str, Any]] = []  # what each event of the staffing's heap does, by its order

    def _reindex(self) -> None:
        """`here` and `_unhired` made again from by_seed: after a change that would put somebody back out of order."""
        self.here = {seed: resident for seed, resident in self.by_seed.items() if not resident.gone}
        self._unhired_stale = True

    @property
    def unhired(self) -> Dict[int, Resident]:
        """The residents here without a job, in the order of `here`. Dropped jobs are many in a year (see yearly) and
        each would make the dict again, so it is made when read."""
        if self._unhired_stale:
            self._unhired = {seed: resident for seed, resident in self.here.items() if resident.person is None}
            self._unhired_stale = False
        return self._unhired

    # region Events
    def _schedule(self, when: datetime, what: str, subject: Any) -> None:
        self._happenings.append((what, subject))
        heapq.heappush(self.staffing.events, (when, DEATH if what == 'death' else LIFE, len(self._happenings) - 1))

    def handle(self, order: int, when: datetime) -> None:
        """Carries out the event with this order (see _schedule)."""
        what, subject = self._happenings[order]
        if what == 'death':
            self._die(subject, when)
        elif what == 'look':
            self._look(subject, when)
        elif what == 'couple end':
            self._couple_ends(subject, when)
        elif what == 'birth':
            self._birth(subject[0], subject[1], when)
        elif what == 'coming of age':
            self._come_of_age(subject, when)
        elif what == 'adult':
            self._schedule_look(subject, when, after_couple=False)
        elif what == 'unemployed leaves':
            self._reputation_low(subject, when)
    # endregion

    # region Arrivals
    def move_in(self, household: Household, head: Person, hire_index: int, when: datetime) -> None:
        """A household comes to live here; `head` has a job already."""
        for couple in household.couples:
            self._lives.setdefault(couple.first.seed, couple.first)
            self._lives.setdefault(couple.second.seed, couple.second)
        # What happened before they came: the couples and the children they had outside. Kept for the chart, not told as
        # tidings: the settlement did not see it.
        for couple in household.couples:
            if couple.start <= when:
                self.history.append((couple.start, 'couple', (couple.first.seed, couple.second.seed), ''))
            # How it ends, even after they came: the chart shows it once its date is past (the partner may be elsewhere)
            if couple.separated:
                self.history.append((couple.end, 'separation', (couple.first.seed, couple.second.seed), ''))
            else:  # ended by a death: the first one to die is the dead
                dead, left = (couple.first, couple.second) if couple.first.death == couple.end \
                    else (couple.second, couple.first)
                self.history.append((couple.end, 'widowed', (dead.seed, left.seed), ''))
        for birth in household.births:
            parents = next((couple for couple in household.couples if couple.seed == birth.couple_seed), None)
            if birth.child.dob <= when and parents is not None:
                self.history.append((birth.child.dob, 'birth', (birth.child.seed, parents.first.seed,
                                                                parents.second.seed), ''))
        mains: Dict[int, int] = {birth.child.seed: birth.main_progenitor for birth in household.births}
        for birth in household.births:
            self._lives.setdefault(birth.child.seed, birth.child)
        for life in household.members:
            if life.seed in self.by_seed:  # already here (a former partner hired earlier, say)
                continue
            if life.dob < when:  # born outside: the history has their moving in (not a tiding: the chart shows it)
                self.history.append((when, 'moved in', (life.seed,), ''))
            resident = Resident(life, main_progenitor=mains.get(life.seed))
            if life.seed == head.seed:
                resident.person, resident.hire_index = head, hire_index
            self._arrive(resident, when)
        current: Optional[Couple] = household.couples[-1] if household.couples else None
        if household.partner is not None and current is not None and current.end > when \
                and household.partner.seed in self.by_seed and not self.by_seed[household.partner.seed].gone:
            self._live_together(current, when)
        for life in household.members:
            resident = self.by_seed[life.seed]
            if resident.couple is None and not resident.gone and life.age_at(when) >= STUDENT_AGE_MAX:
                self._schedule_look(resident, when, after_couple=False)

    def _arrive(self, resident: Resident, when: datetime) -> None:
        """A resident from now on: born here, or come with a household."""
        life: Life = resident.life
        assert life.seed not in self.by_seed, "Every resident has a seed of their own"
        self._lives.setdefault(life.seed, life)
        self.by_seed[life.seed] = resident
        if not resident.gone:
            self.here[life.seed] = resident
            if resident.person is None:
                self._unhired[life.seed] = resident
        self._schedule(life.death, 'death', resident)
        age: float = life.age_at(when)
        if age < COMING_OF_AGE:
            self._schedule(life.dob + _years(COMING_OF_AGE), 'coming of age', resident)
        if age < STUDENT_AGE_MAX:
            self._schedule(life.dob + _years(STUDENT_AGE_MAX), 'adult', resident)
    # endregion

    # region Couples
    def _schedule_look(self, resident: Resident, when: datetime, after_couple: bool) -> None:
        """When a single looks for a partner here next, if ever."""
        from universe.society.people.household import wait  # local: the people load the world
        gap: Optional[float] = wait(resident.life.core, after_couple,
                                    random.Random(seeds.derive(resident.life.seed, 'single here', resident.looks)))
        if gap is not None:
            self._schedule(when + _years(gap), 'look', resident)

    def _look(self, resident: Resident, when: datetime) -> None:
        """A single looks for a partner among the singles here both ways compatible, and pairs with one drawn by
        compatibility (not always the best); with nobody, they look again later."""
        from universe.society.people.household import compatibility, form  # local: see _schedule_look
        if resident.gone or resident.couple is not None:
            return
        rng = random.Random(seeds.derive(resident.life.seed, 'meeting here', resident.looks))
        resident.looks += 1
        adult_before: datetime = _born_between(when, STUDENT_AGE_MAX, STUDENT_AGE_MAX)[1]
        physiology, attraction = resident.life.core.appearance
        wanted: Tuple[str, str] = (attraction, physiology)  # both ways compatible (household.compatible)
        met: List[Resident] = [other for other in self.here.values()
                               if other.couple is None and other.life.core.appearance == wanted
                               and other is not resident and other.life.dob <= adult_before
                               and other.life.age_at(when) >= STUDENT_AGE_MAX]
        if not met:
            self._schedule_look(resident, when, after_couple=False)
            return
        partner: Resident = rng.choices(met, weights=[compatibility(resident.life, other.life) for other in met])[0]
        self._live_together(form(resident.life, partner.life, when), when)
        self.chronicle.append((when, 'couple', (resident.life.seed, partner.life.seed), ''))

    def _live_together(self, couple: Couple, when: datetime) -> None:
        """Both partners of `couple` are here: it lasts to its end, with the births still to come."""
        from universe.society.people.household import births  # local: see _schedule_look
        for partner in (couple.first, couple.second):
            self.by_seed[partner.seed].couple = couple
        if couple.separated:
            self._schedule(couple.end, 'couple end', couple)
        for birth in births(couple):
            if birth.child.dob > when:
                self._schedule(birth.child.dob, 'birth', (couple, birth))

    def _together(self, couple: Couple) -> bool:
        """Whether both partners are still here, and still this couple."""
        return all(not self.by_seed[life.seed].gone and self.by_seed[life.seed].couple is couple
                   for life in (couple.first, couple.second))

    def _couple_ends(self, couple: Couple, when: datetime) -> None:
        """A separation: both are single again; a partner unhappy with their role (an Unemployed one is) may leave,
        the less sociable the likelier."""
        if not self._together(couple):
            return
        self.chronicle.append((when, 'separation', (couple.first.seed, couple.second.seed), ''))
        rng = random.Random(seeds.derive(couple.seed, 'after'))
        for life in (couple.first, couple.second):
            resident = self.by_seed[life.seed]
            resident.couple = None
            if rng.random() >= resident.life.core.sociability100 / 100 and self._unhappy(resident, when):
                self._leave(resident, when, 'separation')
            else:
                self._schedule_look(resident, when, after_couple=True)

    @staticmethod
    def _unhappy(resident: Resident, when: datetime) -> bool:
        person: Optional[Person] = resident.person
        if person is None:
            return True
        return person.retirement_at > when and person.how_happy_with_role() == 0

    def _birth(self, couple: Couple, birth: Birth, when: datetime) -> None:
        """A child is born to a couple that is still here: a resident if raised in a Family, or by the Community where
        there is a collective house (it follows nobody), else a relative elsewhere."""
        from universe.society.people.person import Person  # local: see _schedule_look
        if not self._together(couple):
            return
        self._lives[birth.child.seed] = birth.child
        self.chronicle.append((when, 'birth', (birth.child.seed, couple.first.seed, couple.second.seed), ''))
        self.born_here.add(birth.child.seed)
        settlement = self.staffing.settlement
        house: Optional[int] = settlement.COLLECTIVE_HOUSE_FROM_SIZE
        if birth.child.rising is Person.Rising.FAMILY:
            self._arrive(Resident(birth.child, main_progenitor=birth.main_progenitor), when)
        elif house is not None and settlement.size_at(when) >= house:
            self._arrive(Resident(birth.child), when)
    # endregion

    # region Jobs and departures
    def jobless(self, when: datetime, among: Optional[List[Resident]] = None) -> List[Resident]:
        """The residents who could take a job: alive, never hired here, of a working age and not studying (of `among`,
        if given, else of all)."""
        born_after, born_before = _born_between(when, COMING_OF_AGE, UNEMPLOYED_UNTIL)
        return [resident for resident in (self.unhired.values() if among is None else among)
                if born_after <= resident.life.dob <= born_before
                and COMING_OF_AGE <= resident.life.age_at(when) < UNEMPLOYED_UNTIL
                and not self._studying(resident, when)]

    @staticmethod
    def _studying(resident: Resident, when: datetime) -> bool:
        return resident.life.education >= UNIVERSITY_FROM and resident.life.age_at(when) < STUDENT_AGE_MAX

    def _come_of_age(self, resident: Resident, when: datetime) -> None:
        """At 16: one who would go to a university leaves while the settlement has none; the others look for a job
        (the jobs are given after this instant's events, see after_fill)."""
        university: Optional[int] = self.staffing.settlement.UNIVERSITY_FROM_SIZE
        if not resident.gone and self._studying(resident, when) \
                and (university is None or self.staffing.settlement.size_at(when) < university):
            self._leave(resident, when, 'university')

    def after_fill(self, when: datetime) -> bool:
        """Those still without a job once the jobs are given, teens who do not study as adults, become Unemployed (see
        _become_unemployed). Returns whether a job is free again (a teen who worked followed a progenitor who left)."""
        self._freed = False
        never: List[Resident] = [resident for resident in self.unhired.values() if resident.jobless_since is None]
        for resident in self.jobless(when, never):
            self._become_unemployed(resident, when, self.name_giver(resident.life.seed).reputation)
        return self._freed

    def _become_unemployed(self, resident: Resident, when: datetime, reputation: float) -> None:
        """From `reputation`, which falls REPUTATION_LOSS a year, to their limit: then they leave (see
        _reputation_low), never after UNEMPLOYED_UNTIL."""
        resident.jobless_since, resident.unemployed_from = when, reputation
        low: datetime = self._when_reputation(resident, self._limit(resident))
        if low <= when:
            self._reputation_low(resident, when)
        elif low < resident.life.dob + _years(UNEMPLOYED_UNTIL):
            self._schedule(low, 'unemployed leaves', resident)

    def _limit(self, resident: Resident) -> float:
        """The reputation at which an Unemployed leaves: a share of their loyalty."""
        return max(1.0, self.name_giver(resident.life.seed).loyalty100 * LEAVES_AT_LOYALTY)

    def reputation_of(self, resident: Resident, when: datetime) -> float:
        """An Unemployed's reputation at `when`: it stops falling at UNEMPLOYED_UNTIL."""
        assert resident.jobless_since is not None and resident.unemployed_from is not None, "Only the Unemployed"
        until: datetime = min(when, resident.life.dob + _years(UNEMPLOYED_UNTIL))
        # To the second, as _when_reputation: in whole days, a check rescheduled within the day would find the
        # reputation still above its value and schedule itself again at the same instant, forever.
        years_jobless: float = max(0.0, (until - resident.jobless_since).total_seconds() / 86400 / DAYS_PER_YEAR)
        return resident.unemployed_from - REPUTATION_LOSS * years_jobless

    def _when_reputation(self, resident: Resident, value: float) -> datetime:
        """When an Unemployed's reputation falls to `value`."""
        assert resident.jobless_since is not None and resident.unemployed_from is not None, "Only the Unemployed"
        return resident.jobless_since + _years(max(0.0, (resident.unemployed_from - value) / REPUTATION_LOSS))

    def _reputation_low(self, resident: Resident, when: datetime) -> None:
        """An Unemployed's reputation has reached their limit (or HELD_UNTIL): one held by their family stays until
        HELD_UNTIL, then leaves alone; the others leave, with their household if their partner is Unemployed too. An
        event from an earlier time without a job finds them above it, and does nothing."""
        if resident.gone or resident.person is not None or resident.jobless_since is None \
                or resident.life.age_at(when) >= UNEMPLOYED_UNTIL:
            return
        reputation: float = self.reputation_of(resident, when)
        if reputation > self._limit(resident) + 1e-6:
            return
        partner: Optional[Resident] = self._partner(resident)
        if partner is not None and self._held(resident, when):
            if reputation > HELD_UNTIL + 1e-6:
                held: datetime = self._when_reputation(resident, HELD_UNTIL)
                if held < resident.life.dob + _years(UNEMPLOYED_UNTIL):
                    self._schedule(held, 'unemployed leaves', resident)
                return
            for minor in self.by_seed.values():  # they stay with the partner who works
                if minor.main_progenitor == resident.life.seed:
                    minor.main_progenitor = partner.life.seed
            self._leave(resident, when, 'unemployed')
        elif partner is not None and partner.person is None and partner.jobless_since is not None:
            resident.couple = partner.couple = None  # they go together: no separation
            self._leave(resident, when, 'unemployed')
            self._leave(partner, when, 'unemployed')
        else:
            self._leave(resident, when, 'unemployed')

    def _partner(self, resident: Resident) -> Optional[Resident]:
        """The partner of their couple, if they are both here and still in it."""
        couple: Optional[Couple] = resident.couple
        partner: Optional[Resident] = None if couple is None else self.by_seed.get(couple.other(resident.life).seed)
        return partner if partner is not None and not partner.gone and partner.couple is couple else None

    @staticmethod
    def _working(resident: Resident, when: datetime) -> bool:
        return resident.person is not None and resident.person.retirement_at > when

    def _parents(self, when: datetime) -> set[int]:
        """The seeds of the Main Progenitors of the minors here."""
        return {minor.main_progenitor for minor in self.here.values()
                if minor.main_progenitor is not None and minor.life.dob <= when
                and minor.life.age_at(when) < STUDENT_AGE_MAX}

    def _held(self, resident: Resident, when: datetime, parents: Optional[set[int]] = None) -> bool:
        """Whether their partner works here and one of them has a minor here."""
        partner: Optional[Resident] = self._partner(resident)
        if partner is None or not self._working(partner, when):
            return False
        parents = self._parents(when) if parents is None else parents
        return resident.life.seed in parents or partner.life.seed in parents

    def yearly(self, when: datetime) -> None:
        """Each 1 January: the quits (see _quits), then the Unemployed past their limit whom their family no longer
        holds leave."""
        parents: set[int] = self._parents(when)
        for resident in list(self.here.values()):
            self._quits(resident, when, parents)
        for resident in list(self.here.values()):
            if not resident.gone and resident.person is None and resident.jobless_since is not None \
                    and resident.life.age_at(when) < UNEMPLOYED_UNTIL \
                    and self.reputation_of(resident, when) <= self._limit(resident) + 1e-6 \
                    and not self._held(resident, when, parents):
                self._reputation_low(resident, when)

    def _quits(self, resident: Resident, when: datetime, parents: set[int]) -> None:
        """A parent in a couple, not happy with their job, quits it with QUIT_CHANCE a year at the edge of not happy,
        more the further from it, drawn from their seed and the year; they keep their reputation, Unemployed."""
        from universe.society.people.person import CONTENT_MAX_DIST, role_distance  # local: see _schedule_look
        person: Optional[Person] = resident.person
        if resident.gone or person is None or not self._working(resident, when):
            return
        partner: Optional[Resident] = self._partner(resident)
        if partner is None or (resident.life.seed not in parents and partner.life.seed not in parents):
            return
        distance: float = role_distance(person.ideal_role_dimensions, person.role)
        if distance < CONTENT_MAX_DIST:
            return
        draw = random.Random(seeds.derive(resident.life.seed, 'quit', when.year))
        if draw.random() >= QUIT_CHANCE * distance / CONTENT_MAX_DIST:
            return
        self.drop_job(resident)
        self.chronicle.append((when, 'quit', (resident.life.seed,), person.role.seed_kind))
        self._become_unemployed(resident, when, person.reputation)

    def drop_job(self, resident: Resident) -> Person:
        """The resident leaves their job here and stays; returns the Person they were as staff."""
        person: Optional[Person] = resident.person
        assert person is not None, "Only who works here has a job to leave"
        self.staffing.free_job(resident)
        resident.person, resident.hire_index = None, None
        self._shown.pop(resident.life.seed, None)
        self._unhired_stale = True
        return person

    def step_down(self, resident: Resident, when: datetime) -> None:
        """A resident loses their job (the Major, at an election): Unemployed from then, with the reputation they
        had."""
        self._become_unemployed(resident, when, self.drop_job(resident).reputation)

    def reputation_now(self, resident: Resident, when: datetime) -> float:
        """The reputation of a resident at `when`, which a job given to them keeps (see Staffing._hire_resident): the
        one they have as staff, or an Unemployed's after it fell (one who left, as when they left), else the one drawn
        for them when they were made."""
        if resident.person is not None:
            return resident.person.reputation
        if resident.jobless_since is not None:
            return self.reputation_of(resident, resident.left_at if resident.gone and resident.left_at else when)
        return self.name_giver(resident.life.seed).reputation

    def electable(self, role: Role, when: datetime) -> List[Tuple[Resident, float]]:
        """The residents an election for `role` may choose (the ages it hires, a degree if it asks for one; not the
        retired), each with their weight in it: sociability times reputation."""
        electable: List[Tuple[Resident, float]] = []
        for resident in self.here.values():
            if resident.life.dob > when \
                    or not role.accepts(resident.life.age_at(when), resident.life.education):
                continue
            person: Person = self.person_of(resident, when)
            if resident.person is not None and person.retirement_at <= when:
                continue
            electable.append((resident, (person.sociability100 + WEIGHT_FLOOR)
                              * (max(person.reputation, 0.0) + WEIGHT_FLOOR)))
        return electable

    def _leave(self, resident: Resident, when: datetime, why: str) -> None:
        """A resident leaves the settlement, with the minors they are the Main Progenitor of."""
        self.remove(resident, when)
        self.departures.append((when, resident, why))
        if why in RETURNING:
            self.chronicle.append((when, 'university' if why == 'university' else 'unemployed', (resident.life.seed,),
                                   ''))
        followers: List[Resident] = []
        for child in list(self.here.values()):
            if child.main_progenitor == resident.life.seed and not child.gone \
                    and child.life.age_at(when) < STUDENT_AGE_MAX:
                self.remove(child, when)
                self.departures.append((when, child, 'with ' + why))
                followers.append(child)
        if why in RETURNING:
            resident.left_at, resident.left_with, resident.graduate = when, tuple(followers), why == 'university'
            resident.away_since = max(when, resident.life.dob + _years(STUDENT_AGE_MAX)) if resident.graduate else when
            self._may_return.append(resident)

    def returner(self, free: List[Role], when: datetime) -> Optional[Tuple[Resident, Role]]:
        """A former resident who comes back for one of the free jobs: of age for it (and with a degree if it asks for
        one), and willing, the less the longer away (each one's answer drawn once for that job and date); a graduate
        first for a job that asks for a degree, then the best fit."""
        from universe.society.people.person import role_distance  # local: see _schedule_look
        self._may_return = [resident for resident in self._may_return if resident.gone and when < resident.life.death
                            and (resident.away_since is None
                                 or (when - resident.away_since).days / DAYS_PER_YEAR < RETURN_UNTIL)]
        best: Optional[Tuple[Tuple[int, float], Resident, Role]] = None
        for resident in self._may_return:
            assert resident.away_since is not None, "Who may come back has left"
            away: float = (when - resident.away_since).days / DAYS_PER_YEAR
            if not 0 <= away < RETURN_UNTIL:
                continue
            age: float = resident.life.age_at(when)
            for role in free:
                if not role.accepts(age, resident.life.education):
                    continue
                rng = random.Random(seeds.derive(resident.life.seed, 'return', role.seed_kind, when.isoformat()))
                if rng.random() >= 0.5 ** (away / RETURN_HALF_LIFE):
                    continue
                key = (0 if resident.graduate and role.degree_required else 1,
                       role_distance(resident.life.core.ideal_role_dimensions, role))
                if best is None or key < best[0]:
                    best = (key, resident, role)
        return None if best is None else (best[1], best[2])

    def come_back(self, resident: Resident, household: Household, person: Person, hire_index: int,
                  when: datetime) -> None:
        """A former resident is back, hired: with the household they made outside, and the minors who left with them
        and are still minors."""
        resident.gone, resident.jobless_since, resident.away_since = False, None, None
        resident.unemployed_from = None
        self._may_return.remove(resident)
        self.hired(resident, person, hire_index)
        for child in resident.left_with:
            if when < child.life.death and child.life.age_at(when) < STUDENT_AGE_MAX:
                child.gone, child.jobless_since, child.unemployed_from = False, None, None
        self.returns.append((when, resident))
        self.chronicle.append((when, 'return', (resident.life.seed,), person.role.seed_kind))
        self.move_in(household, person, hire_index, when)
        self._reindex()

    def remove(self, resident: Resident, when: datetime, ended: str = 'separation') -> None:
        """A resident is no longer here (dead, arrested, gone): their partner is single again, their job free. Their
        couple ends then, which the chronicle tells as `ended` (a death: 'widowed')."""
        resident.gone = True
        self.here.pop(resident.life.seed, None)
        self._unhired.pop(resident.life.seed, None)
        couple: Optional[Couple] = resident.couple
        if couple is not None:
            resident.couple = None
            other: Resident = self.by_seed[couple.other(resident.life).seed]
            if other.couple is couple:
                other.couple = None
                if not other.gone:
                    self.chronicle.append((when, ended, (resident.life.seed, other.life.seed), ''))
                    self._schedule_look(other, when, after_couple=True)
        if self.staffing.free_job(resident):
            self._freed = True

    def _die(self, resident: Resident, when: datetime) -> None:
        if not resident.gone:
            self.remove(resident, when, ended='widowed')
            self.deaths.append((when, resident))
            self.chronicle.append((when, 'death', (resident.life.seed,), ''))
    # endregion

    def name_giver(self, seed: int) -> Person:
        """The person with this seed as the replay knows them: the Person hired here, or one made with no job, to read
        what their children take from them and an Unemployed's reputation."""
        resident: Optional[Resident] = self.by_seed.get(seed)
        if resident is not None and resident.person is not None:
            return resident.person
        if seed not in self._name_givers:
            from universe.society.people.person import Person  # local: see _schedule_look
            life: Life = self._lives[seed]
            settlement = self.staffing.settlement
            self._name_givers[seed] = Person.from_life(life, settlement, UNEMPLOYED, life.dob, self.name_giver,
                                                       born_here=seed in self.born_here)
        return self._name_givers[seed]

    def name_of(self, seed: int, when: datetime) -> str:
        """The name and surname of anybody the households know of, as the settlement would tell them at `when`."""
        resident: Optional[Resident] = self.by_seed.get(seed)
        person: Person = self.person_of(resident, when) if resident is not None else self.name_giver(seed)
        return f"{person.name} {person.surname}"

    def hired(self, resident: Resident, person: Person, hire_index: int) -> None:
        resident.person, resident.hire_index = person, hire_index
        self._unhired.pop(person.seed, None)
        self._name_givers.pop(person.seed, None)
        self._shown.pop(person.seed, None)

    # region Shown
    def at_home(self, when: datetime) -> List[Resident]:
        """The residents who live here at `when` and do not work: born, not gone, never hired or retired."""
        return [resident for resident in self.here.values()
                if resident.life.dob <= when
                and (resident.person is None or resident.person.retirement_at <= when)]

    def person_of(self, resident: Resident, when: datetime) -> Person:
        """The Person of a resident as the pilot meets them at `when`: the one hired here, or one without a job, a
        Child, a Student (a Dependent under 16) by their age, or Unemployed (see after_fill), made again when that
        changes. One without a job is in the ring of their household (see home_of); an Unemployed's reputation has
        fallen REPUTATION_LOSS a year since they had no job."""
        if resident.person is not None:
            return resident.person
        from universe.society.people.person import DEPENDENT_AGE_MAX, Person  # local: see _schedule_look
        age: float = resident.life.age_at(when)
        role: Role = CHILD if age < CHILD_AGE_MAX \
            else UNEMPLOYED if resident.jobless_since is not None or age >= STUDENT_AGE_MAX else STUDENT
        dependent: bool = age < DEPENDENT_AGE_MAX
        shown = self._shown.get(resident.life.seed)
        if shown is None or shown[:2] != (role, dependent):
            person = Person.from_life(resident.life, self.staffing.settlement, role, when, self.name_giver, dependent,
                                      born_here=resident.life.seed in self.born_here)
            home: Optional[Person] = self.home_of(resident)
            person.workplace_address = home.workplace_address if home is not None else None
            shown = (role, dependent, person)
            self._shown[resident.life.seed] = shown
        person = shown[2]
        if role is UNEMPLOYED and resident.jobless_since is not None:
            person.reputation = self.reputation_of(resident, when)
        return person

    def household_seed(self, seed: int) -> int:
        """The seed that names the household of the resident with `seed`, shared by all of it: a minor's is their Main
        Progenitor's; else the seed of the job at their home (see home_of) when someone there works; else their
        couple's, or their Main Progenitor's."""
        import game_environment as gem  # local: the environment imports the galaxy
        resident = self.by_seed.get(seed)
        if resident is None:
            return seed
        progenitor: Optional[int] = resident.main_progenitor if resident.main_progenitor in self.by_seed else None
        if progenitor is not None and resident.life.age_at(gem.current_environment.date_time) < COMING_OF_AGE:
            return self.household_seed(progenitor)
        home = self.home_of(resident)
        if home is not None:
            return home.seed
        if resident.couple is not None:
            return resident.couple.seed
        if progenitor is not None:
            return self.household_seed(progenitor)
        return seed

    def home_of(self, resident: Resident) -> Optional[Person]:
        """The job whose place is the resident's home. Someone who works does not live with their parents: they live at
        their own job, or, with a partner who also works, at the job of whichever of them was hired first, so a couple
        lives together. Someone who does not work lives with a working partner, else with their Main Progenitor, else
        with a working child they are the Main Progenitor of. None: nobody of theirs works."""
        import game_environment as gem  # local: the environment imports the galaxy
        now: datetime = gem.current_environment.date_time

        def working(member: Optional[Resident]) -> Optional[Person]:
            if member is None or member.person is None or member.person.retirement_at <= now:
                return None
            return member.person

        partner: Optional[Resident] = None if resident.couple is None \
            else self.by_seed.get(resident.couple.other(resident.life).seed)
        own: Optional[Person] = working(resident)
        if own is not None:
            with_partner: Optional[Person] = working(partner)
            if partner is None or with_partner is None:
                return own
            return min((resident, partner), key=lambda member: member.hire_index or 0).person
        candidates: List[Optional[int]] = [partner.life.seed if partner is not None else None, resident.main_progenitor]
        candidates += [other.life.seed for other in self.by_seed.values()
                       if other.main_progenitor == resident.life.seed]
        for seed in candidates:
            home: Optional[Person] = working(self.by_seed.get(seed) if seed is not None else None)
            if home is not None:
                return home
        return None
    # endregion

    # region Cache
    def snapshot(self) -> dict:
        """The state of the replay as plain data (see staffing_cache.py): the people by their seeds, the couples by
        their place in a list."""
        couples: Dict[int, int] = {}
        rows: List[tuple] = []

        def ref(couple: Couple) -> int:
            if id(couple) not in couples:
                couples[id(couple)] = len(rows)
                # the lives are here, not by seed: the same seed can be met at two dates, as two lives
                rows.append((couple.seed, _life_row(couple.first), _life_row(couple.second), couple.start, couple.end,
                             couple.separated))
            return couples[id(couple)]

        happenings: List[Tuple[str, Any]] = []
        for what, subject in self._happenings:
            if what == 'couple end':
                happenings.append((what, ref(subject)))
            elif what == 'birth':  # the child kept whole: drawing the couple's children again is slow
                birth = subject[1]
                happenings.append((what, (ref(subject[0]), _life_row(birth.child), birth.order,
                                          birth.main_progenitor)))
            else:
                happenings.append((what, subject.life.seed))
        residents = [(seed, r.gone, None if r.couple is None else ref(r.couple), r.main_progenitor, r.looks,
                      r.jobless_since, r.left_at, r.away_since, r.graduate, tuple(c.life.seed for c in r.left_with),
                      r.hire_index, r.unemployed_from) for seed, r in self.by_seed.items()]
        return {
            'lives': [_life_row(life) for life in self._lives.values()],
            'couples': rows,
            'happenings': happenings,
            'residents': residents,
            'departures': [(when, r.life.seed, why) for when, r, why in self.departures],
            'deaths': [(when, r.life.seed) for when, r in self.deaths],
            'returns': [(when, r.life.seed) for when, r in self.returns],
            'chronicle': list(self.chronicle),
            'history': list(self.history),
            'may_return': [r.life.seed for r in self._may_return],
        }

    def restore(self, data: dict) -> Dict[int, int]:
        """The state of `snapshot`, but the Persons, which the staffing makes again and gives (see hired). Returns the
        hire index of each resident hired, by seed."""
        from universe.society.people.household import Birth, Couple  # local: see _schedule_look
        self._lives = {row[0]: _life_from(row) for row in data['lives']}
        pool: Dict[Tuple[int, datetime], Life] = {}

        def life_of(row: tuple) -> Life:
            known: Optional[Life] = self._lives.get(row[0])
            return known if known is not None and known.dob == row[1] else pool.setdefault((row[0], row[1]),
                                                                                           _life_from(row))

        couples: List[Couple] = [Couple(seed, life_of(first), life_of(second), start, end, separated)
                                 for seed, first, second, start, end, separated in data['couples']]
        hires: Dict[int, int] = {}
        self.by_seed = {}
        for (seed, gone, couple, main, looks, jobless_since, left_at, away_since, graduate, _, hire_index,
             unemployed_from) in data['residents']:
            self.by_seed[seed] = Resident(self._lives[seed], gone=gone,
                                          couple=None if couple is None else couples[couple], main_progenitor=main,
                                          looks=looks, jobless_since=jobless_since, left_at=left_at,
                                          away_since=away_since, graduate=graduate, unemployed_from=unemployed_from)
            if hire_index is not None:
                hires[seed] = hire_index
        for row in data['residents']:
            self.by_seed[row[0]].left_with = tuple(self.by_seed[seed] for seed in row[9])
        self._happenings = []
        for what, subject in data['happenings']:
            if what == 'couple end':
                self._happenings.append((what, couples[subject]))
            elif what == 'birth':
                index, child, order, main = subject
                couple = couples[index]
                self._happenings.append((what, (couple, Birth(_life_from(child), couple.seed, order, main))))
            else:
                self._happenings.append((what, self.by_seed[subject]))
        self.departures = [(when, self.by_seed[seed], why) for when, seed, why in data['departures']]
        self.deaths = [(when, self.by_seed[seed]) for when, seed in data['deaths']]
        self.returns = [(when, self.by_seed[seed]) for when, seed in data['returns']]
        self.chronicle = list(data['chronicle'])
        self.history = list(data.get('history', []))
        self.born_here = {people[0] for _, kind, people, _ in self.chronicle if kind == 'birth'}
        self._may_return = [self.by_seed[seed] for seed in data['may_return']]
        self._name_givers = {}
        self._reindex()  # nobody is hired yet: the staffing gives the Persons (see hired)
        return hires
    # endregion


def _life_row(life: Life) -> tuple:
    heritage = life.heritage
    inherited = None if heritage is None else (heritage.rising.name, heritage.race_of, heritage.name_language_of,
                                                heritage.surname_of, heritage.surname_language_of, heritage.education)
    return life.seed, life.dob, inherited, life.looks, life.degree, life.core  # the Core kept: drawing it again is slow


def _life_from(row: tuple) -> Life:
    from universe.society.people.household import Heritage, Life  # local: see Residents._schedule_look
    from universe.society.people.person import Person
    _, dob, inherited, looks, degree, core = row
    heritage = None if inherited is None else Heritage(Person.Rising[inherited[0]], *inherited[1:])
    return Life(core, dob, heritage, looks, degree)


def _born_between(when: datetime, youngest: float, oldest: float) -> Tuple[datetime, datetime]:
    """The dates of birth outside which an age at `when` is surely under `youngest` (born after the second) or not
    under `oldest` (born before the first): a cheap test before the exact one."""
    return when - _years(oldest) - SURE_MARGIN, when - _years(youngest) + SURE_MARGIN


def _years(span: float) -> timedelta:
    return timedelta(days=span * DAYS_PER_YEAR)
