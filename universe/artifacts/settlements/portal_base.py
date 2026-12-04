"""The portal base: an artificial station that hangs fixed over its star, on the star's z axis (the bases sit "over the
stars"), `HEAT_RADIUS_MULTIPLE` heat radii from it. It does not orbit, so its position is constant and its velocity zero
(it holds itself there with the ship's sci-fi energy, which the game does not model). It is a body ships navigate to, as
the star is: targetable, with a fixed zone round it, never bound to.

Its form is a ring that spins for 0.1 g, with a hangar on the axis that does not spin; the mouth of the hangar faces the
star. The radius of the small ring is drawn from the seed in steps of 5 m (the engineers' configurations). From the
medium size on (`MEDIUM_FROM_SIZE`) a second, larger ring of fixed dimensions stands behind the small one and carries
the thrusters, and from the third size on (`THIRD_RING_FROM_SIZE`) a third one, equal to it, behind that. From the
fourth (`GRAND_FROM_SIZE`) the small ring and the hangar are gone, a docking shaft with openings and a pylon stands
behind the two middle rings, and a large ring with the engines behind that; the docking is then in the openings of
the shaft. From the fifth (`TWIN_FROM_SIZE`) the middle rings are gone too: the shaft stays where it was, and behind
the large ring a second one, equal to it, on one long hub, with arched bridges between them. The base grows with the
date, so what it is (its radius, its solid) is read when needed. Only what flying to it needs is here for now: where
it is, how big, its name and its entry in the knowledge base."""

from __future__ import annotations
import math
from datetime import datetime
import random
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from common.vector3 import Vector3
from universe.structure import seeds
from universe.bodies.body import Body
from universe.society.people.role import (
    BUILDER, BUREAUCRAT, CHIEF_CAPTAIN, CHIEF_COMMANDER, CHIEF_KOMISAR, COM_OFFICER, DOCKMASTER, ENGINEER, FARMER,
    GUNNER, JANITOR, KOMISAR, LIEUTENANT, RINGMASTER, Role, SECURITY, SHIFT_HOURS, STEVEDORE, STUDENT_AGE_MAX, TEACHER,
)
from universe.artifacts.settlements.portal_base_solid import (
    DOCK_SHAFT_DEPTH, DOCK_SHAFT_WIDTH, FLOOR_RADIUS_FRACTION, GrandPortalBaseSolid, LARGE_RING_RADIUS, LARGE_SPOKES,
    MEDIUM_RING_RADIUS, MEDIUM_SPOKES, SPOKES, PortalBaseSolid, TwinPortalBaseSolid, dock_cavity_contains,
    dock_shaft_start, grand_extent, medium_extent, segment_crosses_twin_cylinder, twin_extent,
)
from universe.artifacts.settlements.settlement import Settlement, SettlementFocus
from universe.artifacts.settlements.settlement_kind import SettlementKind
from universe.bodies.world import World

if TYPE_CHECKING:
    from universe.society.people.person import Person
    from universe.structure.stellar_system import StellarSystem
    from universe.artifacts.spaceships.ship import Ship


WORKPLACE_ADDRESSES = ('A', 'B', 'C')  # the address of the staff, by the size of the base they were hired for
GRAND_RINGS = ('A', 'B', 'C')  # the rings of a base from its grand size on: the two middle ones, then the large one
# From the grand size on, where each person works: the letter of their old ring is now that of another ring, except the
# people of the small ring, who moved to the large one. The people hired since work in the large ring.
GRAND_MOVES: dict[Optional[str], str] = {'A': 'C', 'B': 'A', 'C': 'B', None: 'C'}
TWIN_RINGS = ('A', 'E')  # the two large rings of the fifth size: the large ring of the fourth, and the new one behind it
# From the fifth size on: the people of the large ring stay in it, now A, and those of the middle rings, gone, live in E.
# The people hired since are in either, by their seed.
TWIN_MOVES: dict[str, str] = {'A': 'E', 'B': 'E', 'C': 'A'}
VOWELS = 'aeiouy'  # for the joining of the short name; a "y" ends a part as a vowel (Roy)


class PortalBase(Body, Settlement):
    """The portal base of a stellar system: a settlement (what happens inside, see Settlement) and a body the ship
    navigates to (its position and its fixed zone). Its staff at size 1 is `roles`; `SIZE_TEAMS` adds the teams of each
    size from its own on, and no mission offers yet (its frequency is 0 for each kind)."""

    is_world = False
    # the chief (Komisar) and the ring's master (Ringmaster) are on duty all the time; the stevedores work in two teams
    roles = {
        COM_OFFICER: 1,
        DOCKMASTER: 1,
        STEVEDORE: 2,
        GUNNER: 1,
        JANITOR: 1,
        SECURITY: 1,
        CHIEF_KOMISAR: 1,
        RINGMASTER: 1
        }
    offices = (RINGMASTER, CHIEF_KOMISAR)  # the order shown: the chief of the base, then the Komisariat, then the rest
    # The teams a size adds from that size on: a size 2 base has one more team of stevedores, janitors, security and
    # Komisars (the standard team, not the chief), three of builders and one of engineers; a size 3 base one more of
    # builders, bureaucrats, com. officers, dockmasters, farmers, janitors, security and stevedores, and a Captain.
    # Size 4 is the last one set by hand: from it the jobs grow with the people (DRAWN_TEAMS_FROM_SIZE).
    SIZE_TEAMS: Dict[int, Dict[Role, int]] = {
        2: {STEVEDORE: 1, JANITOR: 1, SECURITY: 1, KOMISAR: 1, BUILDER: 3, ENGINEER: 1},
        3: {BUILDER: 2, BUREAUCRAT: 1, COM_OFFICER: 1, DOCKMASTER: 1, FARMER: 1, JANITOR: 1, SECURITY: 1,
            STEVEDORE: 2, CHIEF_CAPTAIN: 1},
        4: {BUILDER: 3, BUREAUCRAT: 1, KOMISAR: 1, SECURITY: 1, GUNNER: 1, JANITOR: 2, FARMER: 4, TEACHER: 2},
    }
    # The offices a size adds, as the outposts' (see Outpost.SIZE_OFFICES): the Captain's, from size 3.
    SIZE_OFFICES: Dict[int, Role] = {3: CHIEF_CAPTAIN}
    # The tiding of each growth (see Settlement.ENLARGED_TEXTS).
    ENLARGED_TEXTS: Dict[int, str] = {
        2: "we got a standard ring now, did you see it? We grow",
        3: "the second standard ring has just opened, with it a captain and more",
        4: "we got new hangars with the new big-ass ring",
        5: "the second ring was opened recently. We are now officially *important*",
        6: "we recently opened the expansions. We are now a fortress",
        7: "the cylinder was completed recently. We lost the stars, but won a sky for our own",
    }
    # The roles a size takes the place of: from size 4 the Commander is the base's chief, where the Ringmaster was.
    SIZE_REPLACES: Dict[int, Dict[Role, Role]] = {4: {RINGMASTER: CHIEF_COMMANDER}}
    # The offices that list the people working in them (see Settlement.people_in_office) instead of one holder: the
    # name of each, the roles listed besides its chief, and the size it starts at.
    LISTING_OFFICES: Dict[Role, Tuple[str, Tuple[Role, ...], int]] = {
        CHIEF_KOMISAR: ('Komisariat', (KOMISAR,), 2),
        CHIEF_CAPTAIN: ('Protection', (SECURITY, GUNNER), 3),
        CHIEF_COMMANDER: ('Officers', (LIEUTENANT,), 4),
    }

    def has_settlements(self) -> bool:
        return True

    def _role_at_size(self, role: Role, size: int) -> Role:
        """The role that `role` is at `size` (see SIZE_REPLACES)."""
        for from_size, replaced in self.SIZE_REPLACES.items():
            if size >= from_size and role in replaced:
                role = replaced[role]
        return role

    @property
    def focus(self) -> SettlementFocus:
        return self.focus_at_size(self.size) if self.is_grand else SettlementFocus.ADMINISTRATION

    def focus_at_size(self, size: int) -> SettlementFocus:
        """Administration, then Defence from the grand size."""
        return SettlementFocus.DEFENCE if size >= self.GRAND_FROM_SIZE else SettlementFocus.ADMINISTRATION

    def drawn_teams_on(self, size: int, when: datetime) -> int:
        if size >= self.TWIN_FROM_SIZE:
            return self.TWIN_TEAMS_A_MONTH
        return super().drawn_teams_on(size, when)

    def roles_leaving_at_size(self, size: int) -> Tuple[Role, ...]:
        return tuple(role for from_size, replaced in self.SIZE_REPLACES.items() if size >= from_size
                     for role in replaced)

    def teams_at_size(self, size: int) -> Dict[Role, int]:
        teams: Dict[Role, int] = {}
        for role, count in self.roles.items():
            teams[self._role_at_size(role, size)] = count
        for from_size, added in self.SIZE_TEAMS.items():
            if size >= from_size:
                for role, count in added.items():
                    teams[role] = teams.get(role, 0) + count
        return teams

    def offices_at_size(self, size: int) -> Tuple[Role, ...]:
        offices = tuple(self._role_at_size(role, size) for role in self.offices)
        return offices + tuple(role for from_size, role in self.SIZE_OFFICES.items() if size >= from_size)

    def _listing(self, role: Role) -> Optional[Tuple[str, Tuple[Role, ...], int]]:
        """The listing of the office of `role` here, if it lists people now (see LISTING_OFFICES)."""
        listing = self.LISTING_OFFICES.get(role)
        return listing if listing is not None and self.size >= listing[2] else None

    def office_name(self, role: Role) -> str:
        listing = self._listing(role)
        return listing[0] if listing is not None else super().office_name(role)

    def office_lists_people(self, role: Role) -> bool:
        return self._listing(role) is not None

    def people_in_office(self, role: Role) -> List[Person]:
        listing = self._listing(role)
        if listing is None:
            return super().people_in_office(role)
        helpers = listing[1]
        working = [person for helper in helpers for person in self.on_duty.get(helper, [])]
        return self.on_duty.get(role, []) + working

    kind = SettlementKind.PORTAL_BASE
    TBD_FROM_SIZE = 6
    FAMILIES_FROM_SIZE = 4
    DRAWN_TEAMS_FROM_SIZE = 4
    TWIN_TEAMS_A_MONTH = 2  # from the fifth size, the new teams on the 1st of every month
    POPULATION_ON_REACHING = {5: 800}
    UNIVERSITY_FROM_SIZE = 7
    MEDIUM_FROM_SIZE = 2  # the size from which the base has the medium ring
    THIRD_RING_FROM_SIZE = 3  # and the third ring, equal to it
    GRAND_FROM_SIZE = 4  # the size of the large ring and the docking shaft: no small ring any more
    TWIN_FROM_SIZE = 5  # the size of the two large rings: no middle rings any more
    SHORT_NAME_FROM_SIZE = 5  # the size from which the base's name is one word (see `name`)
    PROTECTING_FIRST_PART = "Pro"  # the first part of "Protecting", which no name list holds
    WORTHY_TRAITS = 100.0  # sociability plus empathy over this: a Ringmaster worthy to give the base their name
    MOUTH_DEPTH = 48.0  # m, from the ring's centre to the mouth of the hangar, at the reference radius (100 m)
    BERTH_CLEARANCE = 200.0  # m, how far in front of the mouth the ship is put when the pilot leaves
    DOCK_MAX_SPEED = 1.0  # m/s relative to the base: the ship docks only below this, inside the docking place
    # The hangar, at the reference radius (see presentation/scene/artificial/portal_base_shape.py): its outer width and
    # height, and the hub's length, which is where the hangar meets the ring's spokes; the mouth, and the docking place
    # behind it.
    HANGAR_WIDTH = 12.0
    HANGAR_HEIGHT = 10.0
    HUB_LENGTH = 8.0
    MOUTH_WIDTH = 10.0
    MOUTH_HEIGHT = 8.0
    DOCKING_DEPTH = 19.0

    HEAT_RADIUS_MULTIPLE = 10  # how far over the star it hangs, in the star's heat radii
    RING_RADIUS_MIN = 100.0  # m, the outer radius of the small ring, drawn in steps of 5 m
    RING_RADIUS_MAX = 200.0  # m, the largest outer radius of the small ring
    FLOOR_RADIUS_FRACTION = FLOOR_RADIUS_FRACTION  # of the outer radius: 2 m of shielding at 100 m
    FLOOR_GRAVITY = 0.981  # m/s^2, a tenth of the Earth's

    def __init__(self, stellar_system: StellarSystem, enlargement_dates: list[datetime],
                 saved: Optional[dict] = None) -> None:
        self._stellar_system: StellarSystem = stellar_system
        self.seed: int = seeds.derive(stellar_system.seed, 'portal base')
        my_random: random.Random = random.Random(self.seed)

        self.ring_radius: float = float(
            my_random.randrange(int(self.RING_RADIUS_MIN), int(self.RING_RADIUS_MAX) + 1, 5))  # the small ring's
        self.height: float = float(PortalBase.HEAT_RADIUS_MULTIPLE * stellar_system.star.default_heat_radius)  # m
        # what a ship cannot fly through, without and with the medium ring (see `solid`)
        self._solids: tuple[PortalBaseSolid, ...] = tuple(PortalBaseSolid(self.ring_radius, rings)
                                                          for rings in (1, 2, 3))
        self._grand_solid: GrandPortalBaseSolid = GrandPortalBaseSolid(self.ring_radius)
        self._twin_solid: TwinPortalBaseSolid = TwinPortalBaseSolid(self.ring_radius)
        self._virtue: Tuple[str, str] = self._generate_virtue(my_random)  # what its names celebrate, and its first part
        self._protecting_name: str = "Protecting-" + self._virtue[0]  # its name until the fourth size
        self._grand_name: Optional[str] = None  # and from then (see `name`), once worked out
        self._short_name: Optional[str] = None  # and from the fifth size
        Settlement.__init__(self, self.seed, enlargement_dates)
        self.clearance_announced: bool = False  # not saved: the cleared pilot was told of the approach (PortalDefence)
        if saved is not None:  # what the settlement saved in its system (see StellarSystem.get_alterations)
            self._read_alterations(saved)
            self.hidden = bool(saved.get('hidden', False))
            self.is_altered = True

    @property
    def ring_count(self) -> int:
        """How many rings the base has now: the small one, and the middle ones that the size has added."""
        import game_environment as gem  # local: the environment imports the galaxy
        if gem.current_environment is None:
            return 1
        return 1 + (self.size >= self.MEDIUM_FROM_SIZE) + (self.size >= self.THIRD_RING_FROM_SIZE)

    @property
    def is_grand(self) -> bool:
        """Whether the base has grown to the fourth size: the large ring and the docking shaft."""
        import game_environment as gem  # local: the environment imports the galaxy
        return gem.current_environment is not None and self.size >= self.GRAND_FROM_SIZE

    @property
    def is_twin(self) -> bool:
        """Whether the base has grown to the fifth size: the two large rings."""
        return self.is_grand and self.size >= self.TWIN_FROM_SIZE

    @property
    def stage(self) -> int:
        """What the base looks like now, for the model it is drawn with: its number of rings (1 to 3), 4 from the
        fourth size or 5 from the fifth."""
        if self.is_twin:
            return 5
        return 4 if self.is_grand else self.ring_count

    @property
    def radius(self) -> float:  # pyright: ignore[reportIncompatibleVariableOverride] - it grows with the base
        """The radius of a sphere round the base's centre that holds all of it (m): the small ring's, or the medium
        ring's with the structure in front of it."""
        if self.is_twin:
            return twin_extent(self.ring_radius)
        if self.is_grand:
            return grand_extent(self.ring_radius)
        if self.ring_count == 1:
            return self.ring_radius
        return max(self.ring_radius, medium_extent(self.ring_radius, self.ring_count))

    def hides(self, viewer: Vector3, point: Vector3) -> bool:
        """Whether the base is between the stellar-frame position `viewer` and `point`, which then is drawn before it.
        Only from the fifth size on, where the base is too long for its own centre to tell (see
        presentation/scene/artificial/portal_gl.py): its cylinder is what counts."""
        if not self.is_twin:
            return False
        return segment_crosses_twin_cylinder(self.ring_radius, (viewer.x, viewer.y, viewer.z - self.height),
                                             (point.x, point.y, point.z - self.height))

    @property
    def solid(self) -> PortalBaseSolid | GrandPortalBaseSolid:
        """What a ship cannot fly through, as the base is now."""
        if self.is_twin:
            return self._twin_solid
        return self._grand_solid if self.is_grand else self._solids[self.ring_count - 1]

    @property
    def name(self) -> str:  # pyright: ignore[reportIncompatibleVariableOverride] - it changes at the fourth size
        """The base's name: "Protecting-..." until the fourth size. Then the Ringmasters are gone, and the last worthy
        one (sociability plus empathy over `WORTHY_TRAITS`), tried from the last one back, gives the base their first
        name in place of "Protecting-": "Peter's Solicitude", "Thomas' Solicitude". With none worthy it keeps its name.
        From the fifth size the two words have grown into one, made of their first parts: "Charesol", "Prosol".
        Worked out from the staffing history, so the same every time, and nothing saved."""
        if not self.is_grand:
            return self._protecting_name
        if self._grand_name is None or self._short_name is None:
            if self.staffing.advancing:  # a person is being made by the replay: the name is not worked out, nor kept
                return self._protecting_name
            self._work_out_names()
            assert self._grand_name is not None and self._short_name is not None
        return self._short_name if self.size >= self.SHORT_NAME_FROM_SIZE else self._grand_name

    def _work_out_names(self) -> None:
        import game_environment as gem  # local: the environment imports the galaxy
        from universe.society.people.person import first_part  # local: the people import the settlements
        grown = self.enlargement_dates[self.GRAND_FROM_SIZE - 1]
        # The history up to then at least, for the Ringmasters hired before it: up to now, so that the replay is one
        # (and the cache of the staffing serves it), not one to then and another after it.
        self.staffing.advance(max(grown, gem.current_environment.date_time))
        ringmasters = [person for person in self.staffing.everyone
                       if person.role is RINGMASTER and person.hired_at < grown]
        worthy = next((person for person in reversed(ringmasters)
                       if person.sociability100 + person.empathy100 > self.WORTHY_TRAITS), None)
        if worthy is None:
            self._grand_name = self._protecting_name
            start = self.PROTECTING_FIRST_PART
        else:
            first = worthy.name
            possessive = f"{first}'" if first.lower().endswith('s') else f"{first}'s"
            self._grand_name = self._protecting_name.replace("Protecting-", f"{possessive} ", 1)
            start = first_part(first)
        end = self._virtue[1].lower()
        # two consonants clash where the parts meet: an "e" between them
        joint = "e" if start[-1].lower() not in VOWELS and end[0] not in VOWELS else ""
        self._short_name = start + joint + end

    def _generate_virtue(self, rnd: random.Random) -> Tuple[str, str]:
        entity = self._stellar_system.political_entity
        assert entity is not None, "Portal bases exist only in systems with a political entity"
        return rnd.choice(entity.portal_base_names)

    def get_max_maintenance(self) -> float:
        return 0.9

    def calculate_stellar_position(self, current_datetime: datetime) -> Vector3:
        return Vector3(0.0, 0.0, self.height)

    def calculate_stellar_velocity(self, current_datetime: datetime) -> Vector3:
        return Vector3(0.0, 0.0, 0.0)

    @property
    def stellar_system(self) -> StellarSystem:
        return self._stellar_system

    # region Settlement
    def stellar_position(self, current_datetime: datetime) -> Vector3:
        return Vector3(0.0, 0.0, self.height)

    # Missions that need a planet (rock scans) ask for it: the base has none.
    planet = None

    def _parent_altered(self) -> None:
        self._stellar_system.set_altered()

    def get_alterations(self) -> Optional[dict]:
        """What the settlement saves, in its system's alterations (its visits and its handling)."""
        alterations: dict = {}
        self._alterations_of_visits(alterations)
        if self.hidden:
            alterations['hidden'] = True
        return alterations or None

    def inside_key(self) -> str:
        return 'portal_base'

    def full_keys(self) -> str:
        """The key that names this base in the galaxy: its system's, and the base's."""
        return '|'.join((self._stellar_system.get_alterations_key(), self.inside_key()))

    def address(self) -> str:
        return f"{self.name}, portal base, {self._stellar_system.name}"

    def workplace_address_at(self, when: datetime) -> Optional[str]:
        """Staff hired while the base is of size 1, 2 or 3 are at A, B or C: the size they were hired for, which it
        keeps after it grows. Larger sizes give none."""
        size = self.size_at(when)
        return WORKPLACE_ADDRESSES[size - 1] if 1 <= size <= len(WORKPLACE_ADDRESSES) else None

    CHAT_RINGS_FROM_SIZE = 3  # from it the Stroll is by ring: the pilot chooses one, and lists the staff working in it
    RESIDENT_HOURS = (10, 18)  # the chat's hours for the retired and the Unemployed who live here: 10:00 to 18:00...
    YOUNG_HOURS = (8, 20)  # ...and for their children and the teens who study, awake: 8:00 to 20:00, but at school

    def chat_rings(self) -> tuple[tuple[str, float], ...]:
        if self.size >= self.TWIN_FROM_SIZE:
            return tuple((letter, LARGE_RING_RADIUS) for letter in TWIN_RINGS)
        if self.size >= self.GRAND_FROM_SIZE:
            return tuple(zip(GRAND_RINGS, (MEDIUM_RING_RADIUS, MEDIUM_RING_RADIUS, LARGE_RING_RADIUS)))
        if self.size < self.CHAT_RINGS_FROM_SIZE:
            return ()
        return tuple(zip(WORKPLACE_ADDRESSES, (self.ring_radius, MEDIUM_RING_RADIUS, MEDIUM_RING_RADIUS)))

    def chat_plan_seed(self) -> Optional[int]:
        return self.seed if self.size >= self.GRAND_FROM_SIZE else None

    def chat_by_section(self) -> bool:
        return self.size >= self.TWIN_FROM_SIZE

    def chat_place_of(self, person: Person) -> Optional[str]:
        return self.home_section(person) if self.chat_by_section() else self.ring_of(person)

    def ring_of(self, person: Person) -> Optional[str]:
        """The ring a person works in: their hire's, and from the grand size on the letter they now have (see
        GRAND_MOVES, then TWIN_MOVES)."""
        address = person.workplace_address
        if self.size >= self.TWIN_FROM_SIZE:
            if address is None and self.size_at(person.hired_at) >= self.TWIN_FROM_SIZE:
                return TWIN_RINGS[random.Random(seeds.derive(person.seed, 'twin ring')).randrange(len(TWIN_RINGS))]
            return TWIN_MOVES[GRAND_MOVES[address]]
        if self.size >= self.GRAND_FROM_SIZE:
            return GRAND_MOVES[address]
        return address

    def home_section(self, person: Person) -> str:
        """The section of the person's home, as on the ring's ceiling (A3): their household's ring (see
        Residents.home_of), else theirs, and a section of it drawn from the seed of whoever gives the ring."""
        self.generate_staff()
        residents = self.staffing.residents
        resident = residents.by_seed.get(person.seed)
        home: Person = (residents.home_of(resident) if resident is not None else None) or person
        ring: str = self.ring_of(home) or 'A'
        sections: int = LARGE_SPOKES if self.is_twin or (ring == 'C' and self.is_grand) \
            else SPOKES if ring == 'A' and not self.is_grand else MEDIUM_SPOKES
        zone: int = 1 + random.Random(seeds.derive(home.seed, 'zone')).randrange(sections)
        return f"{ring}{zone}"

    def residents_on_duty(self, now: datetime) -> List[Person]:
        """The residents without a job (see residents.py) in the hours of their age: the retired and the Unemployed
        (teens included) in RESIDENT_HOURS, the other minors in YOUNG_HOURS out of school. Half of these, by their seed,
        are taught in the teachers' first shift and are free in the evening, the others in the second and are free in
        the morning."""
        self.generate_staff(now)
        residents = self.staffing.residents
        result: List[Person] = []
        for resident in residents.at_home(now):
            if resident.jobless_since is not None or resident.life.age_at(now) >= STUDENT_AGE_MAX:
                low, high = self.RESIDENT_HOURS
                free: bool = low <= now.hour < high
            else:
                draw = random.Random(seeds.derive(resident.life.seed, 'school shift'))
                school: int = TEACHER.starts[draw.randrange(len(TEACHER.starts))]
                free = self.YOUNG_HOURS[0] <= now.hour < self.YOUNG_HOURS[1] \
                    and not school <= now.hour < school + SHIFT_HOURS
            if free:
                result.append(residents.person_of(resident, now))
        return result

    def residency_line(self, person: Person) -> str:
        """Also the section of the person's home (see home_section)."""
        return f"Portal base {self.name}, {self.home_section(person)}, {self._stellar_system.name}"

    def place_details(self) -> list[str]:
        system = self._stellar_system
        entity = system.political_entity
        assert entity is not None, "Portal bases exist only in systems with a political entity"
        return [system.star.name, entity.name]  # the screen has the name already

    @property
    def body(self) -> Body:
        return self

    def stellar_velocity(self, current_datetime: datetime) -> Vector3:
        return Vector3(0.0, 0.0, 0.0)

    @property
    def plane_distance(self) -> float:
        return 0.0  # over the star: every belt point is the same distance up, so the nearest one is the innermost

    def needs_water(self) -> bool:
        return True  # the ring's people drink: there is no icy world under them

    def approach_position(self, clearance: float = BERTH_CLEARANCE) -> Vector3:
        """The point `clearance` metres in front of the mouth of the hangar, on the axis, toward the star: where the
        ship is put when the pilot leaves (the mouth faces the star, see
        presentation/scene/artificial/portal_base_shape.py). From the fourth size, in front of the opening of the
        docking shaft on its +x side."""
        if self.is_grand:
            middle = dock_shaft_start(self.ring_radius) + DOCK_SHAFT_DEPTH / 2.0
            return Vector3(DOCK_SHAFT_WIDTH / 2.0 + clearance, 0.0, self.height + middle)
        mouth = self.MOUTH_DEPTH * self.ring_radius / self.RING_RADIUS_MIN
        return Vector3(0.0, 0.0, self.height - mouth - clearance)

    def contains_hangar(self, position: Vector3) -> bool:
        """Whether the stellar-frame `position` is inside the hangar, from its mouth to the hub: a ship that has
        flown in through the mouth is at the base, whatever the beam says. From the fourth size, the hollows of the
        docking shaft are the hangars."""
        if self.is_grand:
            return dock_cavity_contains(self.ring_radius, position.x, position.y, position.z - self.height)
        scale = self.ring_radius / self.RING_RADIUS_MIN
        relative_x = position.x
        relative_y = position.y
        relative_z = position.z - self.height  # the ring's centre is at z = 0 in the base's own frame
        mouth_z = -self.MOUTH_DEPTH * scale
        hub_front_z = -self.HUB_LENGTH / 2.0 * scale
        half_width = self.HANGAR_WIDTH / 2.0 * scale
        half_height = self.HANGAR_HEIGHT / 2.0 * scale
        return abs(relative_x) < half_width and abs(relative_y) < half_height and mouth_z <= relative_z <= hub_front_z

    def in_docking_place(self, position: Vector3) -> bool:
        """Whether the stellar-frame `position` is in the docking place: through the mouth, before the door at its back.
        It is where a ship stops to dock. From the fourth size, in a hollow of the docking shaft."""
        if self.is_grand:
            return dock_cavity_contains(self.ring_radius, position.x, position.y, position.z - self.height)
        scale = self.ring_radius / self.RING_RADIUS_MIN
        mouth_z = -self.MOUTH_DEPTH * scale
        relative_z = position.z - self.height
        return (abs(position.x) < self.MOUTH_WIDTH / 2.0 * scale and abs(position.y) < self.MOUTH_HEIGHT / 2.0 * scale
                and mouth_z <= relative_z <= mouth_z + self.DOCKING_DEPTH * scale)

    @property
    def officer_for_leaving(self) -> Optional[Person]:
        """The Komisar, who has the say when a pilot wants to leave (see SettlementOnLeaving)."""
        return self.first_on_duty(CHIEF_KOMISAR)

    def place_after_leaving(self, ship: Ship) -> None:
        """The ship is put in front of the hangar, at rest, facing the star with the base behind it
        (forward along -z, up along +y). From the fourth size, in front of the opening of the docking shaft, looking at
        it (forward along -x)."""
        position = self.approach_position()
        ship.position.set_vector((position.x, position.y, position.z))
        ship.velocity.set_vector((0.0, 0.0, 0.0))
        if self.is_grand:
            ship.attitude.forward = Vector3(-1.0, 0.0, 0.0)
            ship.attitude.right = Vector3(0.0, 0.0, 1.0)
            ship.attitude.up = Vector3(0.0, 1.0, 0.0)
            return
        ship.attitude.forward = Vector3(0.0, 0.0, -1.0)
        ship.attitude.right = Vector3(-1.0, 0.0, 0.0)
        ship.attitude.up = Vector3(0.0, 1.0, 0.0)
    # endregion

    @property
    def spin(self) -> float:
        """The angular speed of the small ring (rad/s) that gives `FLOOR_GRAVITY` at its floor."""
        return math.sqrt(PortalBase.FLOOR_GRAVITY / (PortalBase.FLOOR_RADIUS_FRACTION * self.ring_radius))

    @property
    def large_spin(self) -> float:
        """The same for the large ring of the fourth size, and for both of the fifth, which turn together."""
        return math.sqrt(PortalBase.FLOOR_GRAVITY / (PortalBase.FLOOR_RADIUS_FRACTION * LARGE_RING_RADIUS))

    @property
    def medium_spin(self) -> float:
        """The same for the medium ring: the larger the ring, the slower it turns."""
        return math.sqrt(PortalBase.FLOOR_GRAVITY / (PortalBase.FLOOR_RADIUS_FRACTION * MEDIUM_RING_RADIUS))

    @property
    def pull(self) -> float:
        """The pull of the star at the base (m/s^2), which the thrusters have to answer."""
        return World.GRAVITATIONAL_CONSTANT * self._stellar_system.star.mass / self.height ** 2

    def markdown(self) -> str:
        """Markdown of the base: where it hangs and how big it is."""
        AU: float = 1.496e11  # m. The text is for players, like the planets' entries.
        return (
            f"### Portal base {self.name}\n"
            f"* Fixed over the star, {self.height / AU:.2f} AU along its pole\n"
            f"* Size: {self.size}\n"
            f"* Crew: {len(self.staff)}"
        )
