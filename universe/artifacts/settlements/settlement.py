"""A settlement: a place where the pilot can dock, with staff, repairs and a mission board. Outposts are one kind,
and the portal bases another. The logic of what happens there lives here: who is on duty, what is handled for the
ship, what the mission board offers, and what is due at the shift changes. Each kind says where it is and how it is
saved (see Outpost, PortalBase)."""

from __future__ import annotations
from abc import abstractmethod
from enum import Enum
import random
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from common.updating import Updatable, update_queue
from common.vector3 import Vector3

import game_environment as gem
from universe.structure import seeds
from universe.artifacts.settlements.settlement_kind import SettlementKind
from universe.society.people.role import(
        COM_OFFICER,
        COORDINATOR,
        DOCKMASTER,
        GUNNER,
        LIEUTENANT,
        SECURITY,
        SHIFT_HOURS,
        STEVEDORE,
        Role
    )
from universe.society.people.staffing import Staffing

if TYPE_CHECKING:
    from universe.bodies.body import Body
    from universe.society.people.person import Person
    from universe.structure.stellar_system import StellarSystem
    from universe.artifacts.spaceships.ship import Ship

DATE_FORMAT = '%Y-%m-%d %H:%M:%S.%f'  # the dates a settlement saves
FREE_HOURS_AFTER_SHIFT = 6  # after a shift, free for this long, then resting for REST_HOURS (see _is_free)
REST_HOURS = 8


class SettlementFocus(Enum):
    RESOURCE_EXTRACTION = 0
    INDUSTRY = 1
    DEFENCE = 2
    RESEARCH = 4
    ADMINISTRATION = 5
    LIFE_SUPPORT = 6

    @property
    def label(self) -> str:
        return self.name.replace('_', ' ').capitalize()

    @property
    def haven_component(self) -> str:
        """What a haven of this focus adds to its name (see Outpost.name)."""
        return _HAVEN_COMPONENTS[self]


_HAVEN_COMPONENTS: Dict[SettlementFocus, str] = {
    SettlementFocus.RESOURCE_EXTRACTION: "Mines",
    SettlementFocus.INDUSTRY: "Industrial Complex",
    SettlementFocus.DEFENCE: "Protection Base",
    SettlementFocus.RESEARCH: "Research Centre",
    SettlementFocus.ADMINISTRATION: "Collective Nexus",
    SettlementFocus.LIFE_SUPPORT: "Farms",
}


# How many times its frequency a role weighs in the ideal staff of a settlement of a focus (see Settlement.team_weight):
# a Defence settlement is a military base, about two fifths of it security in the end.
FOCUS_TEAM_WEIGHTS: Dict[SettlementFocus, Dict[Role, float]] = {
    SettlementFocus.DEFENCE: {SECURITY: 50.0, LIEUTENANT: 50.0, GUNNER: 10.0},
}


# TEMPORARY test switch (search TEST_SIZE_LIMIT to remove it, with its one use in Settlement.__init__): no settlement
# grows beyond this size, so that the sizes can be tested one by one in a game whose history goes further. None: no
# limit.
TEST_SIZE_LIMIT: Optional[int] = 18


class Settlement(Updatable):
    """What a settlement does for the pilot's ship, and who works there. Its place (`stellar_position`), its save
    key and the world it is saved with are the subclass's (see Outpost)."""

    TIME_TO_ENTER = 30 * 60  # seconds of game time that going in takes (half an hour)
    TIME_TO_LEAVE = 30 * 60  # seconds of game time that leaving takes (half an hour)
    CHARGE_PER_SECOND = 1e5 # Wh.
    MAINTENANCE_PER_SECOND = 0.00001 # maintenance per second doable here.
    UNLOAD_ORE_PER_SECOND = 0.5 # 20Kg box unloaded in 40 seconds.
    UNLOAD_SCRAPS_PER_SECOND = 0.5  # Same as ore.
    UNLOAD_RAW_WATER_PER_SECOND = 0.5  # Kg a second, a separate rate for caution: the same number for now
    READY_MARGIN = 0.01 # a ship this close to full needs no handling here (see is_ready)

    # What each kind has: each role with the number of teams that work it at once (each team has its shift members and
    # a substitute). Outposts have one team of each role; the portal base has what is listed for it, and more by size.
    # A kind whose teams depend on its size overrides `teams_at_size`.
    roles: Dict[Role, int] = {COM_OFFICER: 1, DOCKMASTER: 1, COORDINATOR: 1}

    # The roles the pilot can call on in their office (the Offices of the settlement screen), in the order shown. A kind
    # whose offices depend on its size overrides `offices_at_size`.
    offices: Tuple[Role, ...] = (COORDINATOR,)
    # The roles a size takes the place of: from that size on the people of the first leave the settlement, and the
    # second has the teams and the office (see the portal base's Commander, the haven's Major).
    SIZE_REPLACES: Dict[int, Dict[Role, Role]] = {}
    # The size from which a kind's effects are not made yet: a visit then shows a message (see prepare).
    TBD_FROM_SIZE: int
    CITY_FROM_SIZE = 13  # the size from which a settlement is a city, not a haven
    # The size from which people live here with their families (see staffing.py); None: never, the staff only.
    FAMILIES_FROM_SIZE: Optional[int] = None
    # The size from which it opens new teams over time, toward its ideal staff (see staffing.py, drawn_teams_on); None:
    # never, its teams grow only by size.
    DRAWN_TEAMS_FROM_SIZE: Optional[int] = None
    DRAWN_TEAMS_A_YEAR: int = 5  # opened each 1 January, unless a kind says otherwise
    # The size from which each 1 January opens the teams that give its long jobless a post, one at least; None: never.
    COVERS_UNEMPLOYMENT_FROM_SIZE: Optional[int] = None
    # The people a size brings it up to on the day it reaches that size, by opening teams at once (see staffing.py).
    POPULATION_ON_REACHING: Dict[int, int] = {}
    # How far each of those may vary from one settlement to the next, as a share of it (see population_on_reaching).
    POPULATION_SPREAD: Dict[int, float] = {}
    # The teams a size opens, drawn, on the day it reaches that size, to give work to the families that moved in.
    DRAWN_TEAMS_ON_REACHING: Dict[int, int] = {}
    # How many times its frequency a role weighs in the ideal staff, by focus: a kind with its own roles for each focus
    # overrides it.
    FOCUS_WEIGHTS: Dict[SettlementFocus, Dict[Role, float]] = FOCUS_TEAM_WEIGHTS
    # What its people tell the pilot in it when it grows to each size; the others in the system hear "X was enlarged."
    # (see tidings.py). Each kind lists its sizes.
    ENLARGED_TEXTS: Dict[int, str] = {}
    # The size from which it has a collective house, where its children raised by the Community live (see residents.py);
    # None: never, they are relatives elsewhere.
    COLLECTIVE_HOUSE_FROM_SIZE: Optional[int] = None
    # The size from which it has a university: before it, its children who would study leave at 16 (residents.py).
    UNIVERSITY_FROM_SIZE: Optional[int] = None
    # The kind of settlement: what the missions' terms are looked up by (see settlement_kind.py).
    kind: SettlementKind
    name: str  # each kind sets its own name

    def __init__(self, seed: int, enlargement_dates: List[datetime]) -> None:
        self.seed: int = seed
        # The date of each enlargement in its system's history, from 0 to 1 (the founding) on; the last ones may be
        # still to come. Not saved: the history gives them again.
        self.enlargement_dates: List[datetime] = list(enlargement_dates)[:TEST_SIZE_LIMIT]
        self.is_altered: bool = False
        self._focus: SettlementFocus = SettlementFocus.RESOURCE_EXTRACTION  # default: a kind sets its own
        self.staffing: Staffing = Staffing(self)  # who works here, hired and retired through the game's history
        self.on_duty: Dict[Role, List[Person]] = {}  # the members on duty of each role, one for each team
        # The people the Stroll lists, as they stand: kept until the staff or the hour changes (see chat_people).
        self._chat_people: Optional[List[Person]] = None
        self._chat_refresh_at: Optional[datetime] = None
        self._covers: Dict[Tuple[str, int, datetime, int], bool] = {}  # the answers of _substitute_covers, kept
        self.last_visited: Optional[datetime] = None
        self.player_reputation_on_entering: Optional[float] = None
        # While the settlement works on the pilot's ship: when it will be ready and last checked. It gets saved / loaded
        # to restart on load if needed.
        self.handling_due_at: Optional[datetime] = None
        self.handling_checked_at: Optional[datetime] = None
        # local: the board needs the player, which needs missions
        from universe.society.missions.mission_board import MissionBoard
        self.mission_board: MissionBoard = MissionBoard(self)  # its offers live as long as this place is in memory

    @property
    def founded_at(self) -> datetime:
        """When it was founded: its first enlargement."""
        return self.enlargement_dates[0]

    @property
    def focus(self) -> SettlementFocus:
        """What the settlement is mainly for, now (a kind whose focus changes with its size overrides it)."""
        return self._focus

    def focus_at_size(self, size: int) -> SettlementFocus:
        """What the settlement is mainly for at `size`: the same at every size, unless a kind says otherwise."""
        return self._focus

    @property
    def size(self) -> int:
        """How big it has grown: the enlargements that are already in the past, as the history may hold some that are
        still to happen."""
        import game_environment as gem  # local: the environment imports the galaxy
        return self.size_at(gem.current_environment.date_time)

    def size_at(self, when: datetime) -> int:
        """How big it was at `when`: the enlargements up to then."""
        return sum(1 for enlarged in self.enlargement_dates if enlarged <= when)

    def workplace_address_at(self, when: datetime) -> Optional[str]:
        """The address of the staff hired here at `when`, within the settlement (None when it has none). The base for
        the people of the settlement's own list (see PortalBase)."""
        return None

    def _read_alterations(self, saved: dict) -> None:
        """Reads what the settlement saved (its own keys, see get_alterations), at the load."""
        # Read here, not in prepare: a save made before the ship goes near the settlement must keep it, and prepare
        # runs again each time ground near the settlement is made, which would put the old value back.
        if 'player_reputation_on_entering' in saved:
            self.player_reputation_on_entering = saved['player_reputation_on_entering']
        if 'last_visited' in saved:
            self.last_visited = datetime.strptime(saved['last_visited'], DATE_FORMAT)
        if 'handling_due_at' in saved:
            self.handling_due_at = datetime.strptime(saved['handling_due_at'], DATE_FORMAT)
            self.handling_checked_at = datetime.strptime(saved['handling_checked_at'], DATE_FORMAT)

    def _alterations_of_visits(self, alterations: dict) -> None:
        """Adds the keys of the visit and the handling to `alterations`, when they are set."""
        if self.player_reputation_on_entering is not None:
            alterations['player_reputation_on_entering'] = self.player_reputation_on_entering
        if self.handling_due_at is not None:
            alterations['handling_due_at'] = self.handling_due_at.strftime(DATE_FORMAT)
            if self.handling_checked_at:
                alterations['handling_checked_at'] = self.handling_checked_at.strftime(DATE_FORMAT)
        if self.last_visited is not None:
            alterations['last_visited'] = self.last_visited.strftime(DATE_FORMAT)

    def set_altered(self) -> Settlement:
        if not self.is_altered:
            self.is_altered = True
            self._parent_altered()
        return self

    def _parent_altered(self) -> None:
        """What the settlement belongs to is altered too (its planet, or its system)."""
        raise NotImplementedError

    def stellar_position(self, current_datetime: datetime) -> Vector3:
        """Where the settlement is, in the stellar frame."""
        raise NotImplementedError

    def inside_key(self) -> str:
        """What the savefile holds for the pilot being inside this settlement (see Player.inside)."""
        raise NotImplementedError

    @property
    def stellar_system(self) -> StellarSystem:
        """The stellar system the settlement is in."""
        raise NotImplementedError

    def full_keys(self) -> str:
        """The keys that find this settlement from the galaxy: each kind has its own (see Outpost, PortalBase)."""
        raise NotImplementedError

    @abstractmethod
    def get_max_maintenance(self) -> float:
        pass

    @property
    def body(self) -> Body:
        """The body the pilot travels to for it: its planet for an outpost, the base itself for a portal base."""
        raise NotImplementedError

    def stellar_velocity(self, current_datetime: datetime) -> Vector3:
        """The velocity of the settlement in the stellar frame."""
        raise NotImplementedError

    @property
    def plane_distance(self) -> float:
        """How far the settlement is from the star's axis, in the plane where the belts lie (m): its planet's orbit
        for an outpost, and 0 for a base, which hangs over the star."""
        raise NotImplementedError

    def needs_water(self) -> bool:
        """Whether the settlement needs water delivered (an outpost on an icy world does not)."""
        raise NotImplementedError

    def address(self) -> str:
        """The user-friendly address of the settlement."""
        raise NotImplementedError

    def residency_line(self, person: Person) -> str:
        """Where `person`, who lives here, is: a line of their record."""
        raise NotImplementedError

    def place_details(self) -> list[str]:
        """The lines that name the settlement's place, under its name on the screen: what it is on, its star, its
        entity. Never its own name again: the screen shows it already."""
        raise NotImplementedError

    # region Staff
    def teams_at_size(self, size: int) -> Dict[Role, int]:
        """The teams of each role working here when the settlement has grown to `size` (see `roles`)."""
        return self.roles

    def drawn_teams_on(self, size: int, when: datetime) -> int:
        """The new teams it opens on the 1st of the month of `when`, at `size` (see DRAWN_TEAMS_FROM_SIZE)."""
        start: Optional[int] = self.DRAWN_TEAMS_FROM_SIZE
        if start is None or size < start:
            return 0
        return self.DRAWN_TEAMS_A_YEAR if when.month == 1 else 0

    def drawn_teams_ceiling(self, size: int) -> Optional[int]:
        """The population past which it opens no drawn team at `size`, None: no ceiling (see staffing.py)."""
        return None

    def population_on_reaching(self, size: int) -> Optional[int]:
        """The people it is brought up to on reaching `size` (see POPULATION_ON_REACHING), varied from its seed."""
        base: Optional[int] = self.POPULATION_ON_REACHING.get(size)
        if base is None:
            return None
        draw = random.Random(seeds.derive(self.seed, 'population', size))
        spread: float = self.POPULATION_SPREAD.get(size, 0.0)
        return round(base * draw.uniform(1.0 - spread, 1.0 + spread))

    def team_weight(self, role: Role, size: int) -> float:
        """The weight of `role` in the ideal staff here at `size`, against the other roles (see DRAWN_TEAMS_FROM_SIZE):
        its frequency, and what the focus at that size makes of it."""
        return role.frequency * self.FOCUS_WEIGHTS.get(self.focus_at_size(size), {}).get(role, 1.0)

    def _role_at_size(self, role: Role, size: int) -> Role:
        """The role that `role` is at `size` (see SIZE_REPLACES)."""
        for from_size, replaced in self.SIZE_REPLACES.items():
            if size >= from_size and role in replaced:
                role = replaced[role]
        return role

    def roles_leaving_at_size(self, size: int) -> Tuple[Role, ...]:
        """The roles whose people leave the settlement, at once, when it has grown to `size` (see SIZE_REPLACES)."""
        return tuple(role for from_size, replaced in self.SIZE_REPLACES.items() if size >= from_size
                     for role in replaced)

    def offices_at_size(self, size: int) -> Tuple[Role, ...]:
        """The roles with an office here when the settlement has grown to `size` (see `offices`)."""
        return self.offices

    def sector_populations(self, when: datetime) -> List[int]:
        """How many live in each template sector at `when`, none where there are no sectors."""
        return []

    def sector_candidates(self, number: int, when: datetime, role: Role) -> List[Tuple[int, float, float]]:
        """The people of template sector `number` that an election for `role` may choose at `when`: (template person,
        weight, reputation)."""
        return []

    def sector_major(self, number: int, index: int, since: datetime, reputation: float) -> Person:
        """The Major who is template person `index` of sector `number`, elected on `since` (see Staffing._elect)."""
        raise NotImplementedError("Only a settlement with sectors has a Major from one")

    def major_sector(self) -> Optional[str]:
        """Where of office_sectors the Major is, None where there is none to tell."""
        return None

    def office_sectors(self) -> Tuple[str, ...]:
        """The sectors whose offices the Offices ask to choose from first, none for a settlement with one set of offices
        (see offices_in)."""
        return ()

    def offices_in(self, sector: Optional[str]) -> Tuple[Role, ...]:
        """The roles with an office in `sector` (None: the settlement's only one) now."""
        return self.offices_at_size(self.size)

    def office_name(self, role: Role, sector: Optional[str] = None) -> str:
        """The name of the office of `role` here (in `sector`), as the Offices of the settlement screen shows it."""
        return role.name

    def chat_rings(self) -> Tuple[Tuple[str, float], ...]:
        """The rings the Stroll asks the pilot to choose from before listing anyone (none for most settlements), as
        (letter, outer radius in m), and whose people it then lists (see chat_place_of)."""
        return ()

    def chat_sections(self) -> Tuple[str, ...]:
        """The sections of the map the Stroll shows instead of its rings, when the settlement has one (see Outpost)."""
        return ()

    def chat_by_section(self) -> bool:
        """Whether the pilot chooses a section of a ring (A1, E3...) on the chat's map, rather than a whole ring."""
        return False

    def place_kind(self) -> Optional[str]:
        """What a place of chat_place_of is called where the chat names it, None where it names none."""
        return 'Block' if self.chat_sections() else 'Sector' if self.chat_by_section() else None

    def chat_place_of(self, person: Person) -> Optional[str]:
        """Where the chat's map has a person: their ring, or their section where the map asks for one."""
        return self.ring_of(person)

    def chat_plan_seed(self) -> Optional[int]:
        """The seed of the plans drawn inside the rings of the chat's map, or None to draw the rings as they are."""
        return None

    def ring_of(self, person: Person) -> Optional[str]:
        """The ring a person works in, among those of chat_rings (None for none)."""
        return person.workplace_address

    def residents_on_duty(self, now: datetime) -> List[Person]:
        """The people who live here without working and are listed in its chat now, as on duty, besides the staff: none
        where only the staff live (see FAMILIES_FROM_SIZE)."""
        return []

    def office_lists_people(self, role: Role, sector: Optional[str] = None) -> bool:
        """Whether the office of `role` (in `sector`) lists the people to chat with (see people_in_office) instead of
        one holder on duty (see first_on_duty)."""
        return False

    def people_in_office(self, role: Role, sector: Optional[str] = None) -> List[Person]:
        """The people the office of `role` lists, when it lists them: those working now, the chief among them."""
        return []

    def teams_now(self) -> Dict[Role, int]:
        """The teams of each role working here now."""
        self.generate_staff()
        return dict(self.staffing.teams)

    def generate_staff(self, now: Optional[datetime] = None, deadline: Optional[float] = None) -> Settlement:
        """Brings the staff up to `now` (the game date by default): hires and retirements since the last time. When the
        staff changed, the rota is made again. With a `deadline`, it may stop before (see Staffing.advance)."""
        now = now or gem.current_environment.date_time
        if self.staffing.advance(now, deadline):
            self._chat_people = None  # the staff changed: the Stroll's list is made again
            if self.on_duty:
                self._pick_all_on_duty(now)
        return self

    @property
    def staff(self) -> List[Person]:
        """The people working here now, in the order of the roles."""
        self.generate_staff()
        return self.staffing.staff()

    @property
    def everyone(self) -> List[Person]:
        """Everyone hired here so far, those who left included, in order of hire."""
        self.generate_staff()
        return self.staffing.everyone

    def roster(self, role: Role) -> List[Person]:
        """The members of `role` here: team by team, each team's shift members first, its substitute (if any) last."""
        self.generate_staff()
        return self.staffing.arranged(role)

    def on_duty_list(self) -> List[Person]:
        """Everyone on duty now, in the order of the roles."""
        return [person for role in self.teams_now() for person in self.on_duty.get(role, [])]

    def first_on_duty(self, role: Role) -> Optional[Person]:
        people = self.on_duty.get(role)
        return people[0] if people else None

    @property
    def com_officer(self) -> Optional[Person]:
        return self.first_on_duty(COM_OFFICER)

    @property
    def dockmaster(self) -> Optional[Person]:
        return self.first_on_duty(DOCKMASTER)

    @property
    def coordinator(self) -> Optional[Person]:
        return self.first_on_duty(COORDINATOR)

    @property
    def officer_for_leaving(self) -> Optional[Person]:
        """The one who has the say when a pilot wants to leave (see SettlementOnLeaving): the coordinator, or whoever
        replaced them at this size."""
        return self.first_on_duty(self._role_at_size(COORDINATOR, self.size))

    def person_with_seed(self, seed: int) -> Optional[Person]:
        """The person of this settlement with that seed, hired here or a resident, one who left included, or None if
        the seed is not one of theirs."""
        self.generate_staff()
        return self.staffing.person_with_seed(seed, gem.current_environment.date_time)

    def imprison(self, person: Person) -> Settlement:
        """The pilot had `person` arrested: they leave the staff now, for good, and somebody is hired in their role."""
        from universe.society.people.person import IMPRISONED
        now = gem.current_environment.date_time
        person.status_changes.append((now, IMPRISONED))
        person.record()
        self.staffing.depart(person, now)
        return self.generate_staff(now)

    def shift_of(self, person: Person) -> Optional[int]:
        """The shift of `person` in their team: 0 to shifts - 1 for a shift member, `shifts` for the substitute. None
        if they do not work here (anymore)."""
        members = self.roster(person.role)
        if person not in members:
            return None
        return members.index(person) % person.role.team_size
    # endregion

    # region Rota
    @staticmethod
    def _shift_start(now: datetime, hour: int) -> datetime:
        """The latest start, at or before `now`, of a shift that starts at `hour` of the day."""
        start = now.replace(hour=hour, minute=0, second=0, microsecond=0)
        return start if start <= now else start - timedelta(days=1)

    @staticmethod
    def _active_shifts(role: Role, now: datetime) -> List[Tuple[int, datetime]]:
        """The shifts of `role` that are on at `now`, as (shift, start). The shifts of a role may overlap or leave a gap
        (the day of a teacher); the role that is on duty all the time is always on its only shift."""
        if role.always_on_duty:
            return [(0, now.replace(hour=0, minute=0, second=0, microsecond=0))]
        shifts = [(shift, Settlement._shift_start(now, hour)) for shift, hour in enumerate(role.starts)]
        return [(shift, start) for shift, start in shifts if now - start < timedelta(hours=SHIFT_HOURS)]

    def _substitute_covers(self, role: Role, shift: int, shift_start: datetime, team: int = 0) -> bool:
        """Whether the substitute of `team` of `role` is on duty in the `shift` that starts at `shift_start` (see
        _draw_substitute_covers). The answer never changes, so it is kept."""
        key = (role.seed_kind, shift, shift_start, team)
        if key not in self._covers:
            self._covers[key] = self._draw_substitute_covers(role, shift, shift_start, team)
        return self._covers[key]

    def _draw_substitute_covers(self, role: Role, shift: int, shift_start: datetime, team: int = 0) -> bool:
        """Whether the substitute of `team` of `role` is on duty in the `shift` that starts at `shift_start`. It is a
        draw from the settlement's seed and that start, so a shift always has the same answer, whatever the visits. The
        substitute is one: when a shift that started earlier and is still on is covered, the member of this one is not
        on leave, so a team never has two members on leave at once."""
        if role.vacation <= 0:
            return False
        keys = (role.seed_kind, shift_start.isoformat()) + ((team,) if team else ())
        if random.Random(seeds.derive(self.seed, 'vacation', *keys)).random() >= role.vacation:
            return False
        for other, hour in enumerate(role.starts):
            earlier = self._shift_start(shift_start, hour)
            if other != shift and earlier < shift_start and shift_start - earlier < timedelta(hours=SHIFT_HOURS) \
                    and self._substitute_covers(role, other, earlier, team):
                return False
        return True

    def _pick_on_duty(self, role: Role, now: datetime) -> None:
        """The members of `role` on duty at `now`: for each team and each shift that is on, its member or the substitute
        when the substitute covers that shift (see _substitute_covers). Nobody, when no shift is on."""
        members = self.roster(role)
        size = role.team_size
        on_duty: List[Person] = []
        for team in range(self.teams_now()[role]):
            team_members = members[team * size:(team + 1) * size]
            for shift, start in self._active_shifts(role, now):
                covered = self._substitute_covers(role, shift, start, team)
                member = role.shifts if covered else shift
                if member < len(team_members):  # a free post (the Major of a sector) has nobody
                    on_duty.append(team_members[member])
        self.on_duty[role] = on_duty

    def _pick_all_on_duty(self, now: datetime) -> None:
        for role in self.teams_now():
            self._pick_on_duty(role, now)

    def _next_change(self, after: datetime) -> datetime:
        """The next time after `after` at which somebody may start or stop working: the starts and ends of the shifts of
        the roles here (and the three shifts of the day, as the roles that are on duty all the time have no hours)."""
        hours: set[int] = {0, 8, 16}
        for role in self.teams_now():
            for hour in role.starts:
                hours.update((hour, (hour + SHIFT_HOURS) % 24))
        midnight = after.replace(hour=0, minute=0, second=0, microsecond=0)
        moments = [midnight + timedelta(days=day, hours=hour) for day in (0, 1) for hour in hours]
        return min(moment for moment in moments if moment > after)

    @staticmethod
    def _is_free(elapsed: timedelta) -> bool:
        """Whether someone is free `elapsed` after the start of their last shift: not working in its 8 hours, and not
        resting in the REST_HOURS after the FREE_HOURS_AFTER_SHIFT that follow it. Free again after that."""
        hours = elapsed.total_seconds() / 3600
        rest_start = SHIFT_HOURS + FREE_HOURS_AFTER_SHIFT
        return hours >= SHIFT_HOURS and not rest_start <= hours < rest_start + REST_HOURS

    def _substitute_available(self, role: Role, now: datetime, team: int) -> bool:
        """The substitute is not listed while covering a shift; otherwise the rest after the latest shift they covered
        in the last days (none: they are free)."""
        latest: Optional[datetime] = None
        for shift, hour in enumerate(role.starts):
            for back in range(3):
                start = self._shift_start(now, hour) - timedelta(days=back)
                if self._substitute_covers(role, shift, start, team):
                    latest = start if latest is None else max(latest, start)
                    break
        return latest is None or self._is_free(now - latest)

    def is_free_in_shift(self, role: Role, shift: int, now: datetime) -> bool:
        """Whether somebody of `role` on its `shift` (an index of `role.starts`) is free to be listed at `now`: not
        working, not resting (see _is_free). For the people whose rota is not kept (see sector.py)."""
        return self._is_free(now - self._shift_start(now, role.starts[shift]))

    def chat_sector_people(self, place: str) -> Optional[List[Person]]:
        """The people the Stroll lists in `place` when it belongs to a sector made from a template (see
        haven_sectors.py); None when the place is the ordinary staff's."""
        return None

    def is_available(self, person: Person, now: datetime) -> bool:
        """Whether `person` is listed for a chat at `now`: not on vacation (the substitute covers their shift), not
        working, and not resting (see _is_free). The one-shift role, on duty all the time, is always listed.
        Dependents and Students are listed like anybody else. TODO: nobody sent to the polischool (a soft prison for
        adults whose reputation fell) is listed; that status does not exist yet. Will be made with 'city'."""
        role = person.role
        if role.always_on_duty:
            return True
        members = self.roster(role)
        if person not in members:
            return False
        team, shift = divmod(members.index(person), role.team_size)
        if shift == role.shifts:
            return self._substitute_available(role, now, team)
        start = self._shift_start(now, role.starts[shift])
        if self._substitute_covers(role, shift, start, team):
            return False
        return self._is_free(now - start)

    def available_staff(self, now: datetime) -> List[Person]:
        """The staff listed for a chat at `now`, in the order of `staff`."""
        return [person for person in self.staff if self.is_available(person, now)]

    def chat_people(self) -> List[Person]:
        """The people the Stroll lists: the staff listed, except the offices' holders, and the residents without a job
        on
        duty. Made by `prepare` and kept until the staff changes or the hour does (see update), so the screen reads it
        at no cost."""
        if self._chat_people is None:
            return self._refresh_chat_people()
        return self._chat_people

    def _refresh_chat_people(self, now: Optional[datetime] = None) -> List[Person]:
        """Makes the Stroll's list again for `now`, to hold until the next whole hour."""
        now = now or gem.current_environment.date_time
        offices = self.offices_at_size(self.size)
        staff = [person for person in self.available_staff(now) if person.role not in offices]
        self._chat_people = staff + self.residents_on_duty(now)
        self._chat_refresh_at = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        return self._chat_people
    # endregion

    # region Visits
    def prepare(self) -> Settlement:
        ''' Prepare for visit. Also called when the Km2 with the settlement is built and when a save loads.'''
        if self.size >= self.TBD_FROM_SIZE:
            from common.messages import Message, show_message
            show_message(Message(
                title='TBD',
                text=f"{self.address()} is size {self.size}. Its effects from size {self.TBD_FROM_SIZE} on are not"
                     " made yet.",
            ))
        self.generate_staff()
        self._pick_all_on_duty(gem.current_environment.date_time)
        self.next_update_at: datetime = self._next_change(gem.current_environment.date_time)
        self._refresh_chat_people()
        if self not in update_queue:  # prepare runs each time ground near the settlement is made: one entry only
            update_queue.add(self)

        return self

    def _set_last_visited(self, new_value: datetime) -> Settlement:
        self.last_visited = new_value
        self.set_altered()
        return self

    def get_time_to_handle(self, ship: Ship) -> int:
        time_to_charge = (ship.energy_max - ship.energy) / Settlement.CHARGE_PER_SECOND
        time_to_repair = (self.get_max_maintenance() - ship.maintenance) / Settlement.MAINTENANCE_PER_SECOND
        if time_to_repair < 0:
            time_to_repair = 0.0

        return int(max(time_to_charge, time_to_repair))

    def stevedores_on_duty(self) -> int:
        """How many stevedores are on duty now."""
        return len([p for p in self.on_duty_list() if p.role == STEVEDORE])

    def shared_seconds(self, seconds: float) -> float:
        """Game seconds that `seconds` of one person's work takes here: the pilot and the stevedores on duty share
        it."""
        return seconds / (self.stevedores_on_duty() + 1)

    def unloading_seconds(self, key: str, kilograms: float) -> float:
        """Game seconds for the pilot to hand `kilograms` of ore, raw water or scraps (`key`) to or from the outpost, at
        the rate of UNLOAD_*_PER_SECOND, shared with the stevedores on duty (see shared_seconds)."""
        per_second = {'ore': self.UNLOAD_ORE_PER_SECOND, 'raw_water': self.UNLOAD_RAW_WATER_PER_SECOND,
                      'scraps': self.UNLOAD_SCRAPS_PER_SECOND}[key]
        return self.shared_seconds(kilograms / per_second)

    def is_ready(self, ship: Ship) -> bool:
        """Whether the Dockmaster has nothing to offer `ship`: no handling is going on, and its energy and maintenance
        are within READY_MARGIN of full (energy_max, MAX_MAINTENANCE). A handling going on is not judged: it still
        brings the ship to full."""
        full = 1 - self.READY_MARGIN
        return (self.handling_due_at is None
                and ship.energy >= ship.energy_max * full and ship.maintenance >= self.get_max_maintenance() * full)

    def start_handle(self, ship: Ship) -> Settlement:
        """The settlement starts working on the pilot's `ship`, from the state it is in now: it will be ready after
        get_time_to_handle. A handle already going is first brought up to date, then restarted. The ship
        is near, so `prepare` has put the settlement in the update queue, which wakes it when the handle is due. The
        dates are saved with the settlement."""
        now = gem.current_environment.date_time
        self.update_handle(ship, now)
        self.handling_due_at = now + timedelta(seconds=self.get_time_to_handle(ship))
        self.handling_checked_at = now
        return self.set_altered()

    def update_handle(self, ship: Ship, now: datetime) -> Settlement:
        """Gives `ship` what the handling has done up to `now`. Call it before showing the ship's levels."""
        if self.handling_due_at is None:
            return self
        import universe.society.people.player as gpp  # local: the player loads the world, which loads this module
        until = min(now, self.handling_due_at)
        seconds = (until - self.handling_checked_at).total_seconds() if self.handling_checked_at else 0
        if seconds > 0:
            energy_change = min(ship.energy_max - ship.energy, self.CHARGE_PER_SECOND * seconds)
            ship.energy += energy_change
            gpp.current_player.adjust_reputation_by_supply("energy", -energy_change)

            if ship.maintenance < self.get_max_maintenance():
                if self.get_max_maintenance() - ship.maintenance < self.MAINTENANCE_PER_SECOND * seconds:
                    # Avoid epsilon changes.
                    maintenance_change = self.get_max_maintenance() - ship.maintenance
                    ship.maintenance = self.get_max_maintenance()
                else:
                    maintenance_change = self.MAINTENANCE_PER_SECOND * seconds
                    ship.maintenance += maintenance_change
                gpp.current_player.adjust_reputation_by_supply("maintenance", -maintenance_change)

            self.handling_checked_at = until
        return self

    def stop_handle(self, ship: Ship, now: datetime) -> Settlement:
        self.update_handle(ship, now)
        self.handling_due_at = None
        self.handling_checked_at = None
        return self

    def leave(self, ship: Ship, now: datetime) -> int:
        """The pilot leaves the settlement, after its question if a handling is going on (see SettlementScreenDialog):
        the
        handling stops with what it has done so far. Returns the seconds leaving takes (TIME_TO_LEAVE), which the caller
        adds to the game time."""
        self.stop_handle(ship, now)
        self._set_last_visited(now + timedelta(seconds=self.TIME_TO_LEAVE))
        self.player_reputation_on_entering = None
        return self.TIME_TO_LEAVE

    def place_after_leaving(self, ship: Ship) -> None:
        """Where the ship is put when the pilot leaves: nothing for a settlement the ship stays where it was."""

    def _finish_handling(self, ship: Ship, now: datetime) -> Settlement:
        """The handling is done: whatever had to be done, is done."""
        if self.dockmaster is None:
            raise Exception("Dockmaster is none.")
        from common.messages import Message, show_message
        self.stop_handle(ship, now)
        ship.owner.time_scale = 1
        show_message(Message(
            title=f'MESSAGE FROM DOCKMASTER {self.dockmaster.surname}',
            text=f"{self.dockmaster.get_player_title()}, your ship is ready.",
        ))
        return self
    # endregion

    # region Updating
    def get_next_update(self) -> datetime:
        """The next shift change, or the end of handling or the next change of staff if it comes before."""
        due = [self.next_update_at, self.handling_due_at, self.staffing.next_change_at, self._chat_refresh_at]
        return min(when for when in due if when is not None)

    def update(self, game_date_time: datetime) -> None:
        """What is due: the end of the handling, the next employee on duty (the change of shift), and the Stroll's list
        when the hour turns or the staff has changed."""
        if self.handling_due_at is not None and self.handling_due_at <= game_date_time:
            import universe.society.people.player as gpp  # local: the player loads the world, which loads this module
            self._finish_handling(gpp.current_player.ship, game_date_time)
        self.generate_staff(game_date_time)
        if self.next_update_at <= game_date_time:
            self._pick_all_on_duty(game_date_time)
            self.next_update_at = self._next_change(game_date_time)
        due_chat = self._chat_refresh_at
        if self._chat_people is None or due_chat is None or due_chat <= game_date_time:
            self._refresh_chat_people(game_date_time)
        update_queue.add(self)
    # endregion
