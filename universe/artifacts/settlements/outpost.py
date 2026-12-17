from __future__ import annotations
import copy
import dataclasses
import random
import math
from datetime import datetime, timedelta
from functools import cached_property
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from common.vector3 import Vector3

from universe.structure import seeds
from universe.artifacts.settlements.focus_weights import FocusReason, focus_reasons, focus_weights
from universe.artifacts.settlements.haven_sectors import HavenSectors, haven_design, template_blocks
from universe.artifacts.settlements.outpost_solid import OutpostSolid, Part
from universe.society.people.role import \
    BUILDER, BUREAUCRAT, CHIEF_CAPTAIN, COORDINATOR, ENGINEER, FARMER, CHIEF_KOMISAR, \
    JANITOR, KOMISAR, MAJOR, RESEARCHER, SECURITY, SMITH, STEVEDORE, TEACHER, Role
from universe.bodies.rocky_world import RockyWorld
from universe.artifacts.settlements import city_basement, poster, excavation
from universe.artifacts.settlements.settlement_kind import SettlementKind
from universe.bodies.world_surface import SurfaceType
# re-exported: the outposts' staff rota (SHIFT_HOURS) is read from here too
from universe.artifacts.settlements.settlement import (
    DATE_FORMAT, SHIFT_HOURS, Settlement, SettlementFocus,
)

if TYPE_CHECKING:
    from datetime import datetime

    from universe.bodies.body import Body
    from universe.bodies.terrain import Pit
    from universe.society.people.person import Person
    from universe.structure.stellar_system import StellarSystem

__all__ = ['Outpost', 'DATE_FORMAT', 'SHIFT_HOURS']

# The blocks of a haven's map (presentation/dialogs/haven_map.py): the Docks, one block, and those of the template
# sectors (haven_sectors.template_blocks).
HAVEN_BLOCKS: Dict[int, Tuple[str, ...]] = {size: ('Docks',) + template_blocks(size) for size in range(7, 13)}
FOCUS_INTENSITY = 10.0  # a haven's specialists of its focus weigh this many times their frequency in its ideal staff


class Outpost(Settlement):
    """A two-level building on a planet's surface (24 m x 12 m x 6 m, two levels of 3 m).

    Outposts belong to rocky worlds (`RockyWorld.outposts`, keyed by "lon lat"). They are the settlements of the history
    of their system (universe/society/politics) after the portal base; `StellarSystem._place_settlements` makes them, so
    only the initial system has any so far.
    `surface_point_stellar` on the planet gives their surface position, and `stellar_position(t)` moves them with
    the planet. Rocks are not generated within `clearing_radius` of an outpost's centre (Km2), which grows with the
    size. From PAD_FROM_SIZE the outpost has a concrete square and a landing pad on the ground (drawn by
    presentation/scene/artificial/outposts.py). From ANNEX_FROM_SIZE the pad is a lift platform (the same place and
    radius) and a newer, bigger block, the annex, stands behind the building and reaches ANNEX_OVERLAP into it, on bare
    ground: the pad's square does not extend under it, and the annex has no door of its own. From SECOND_PAD_FROM_SIZE
    there is a second pad beside the first (the concrete grows to hold it), on the same side of the building and at the
    same distance from its door, and the clearing grows again. Every outpost has a `focus`, drawn from its seed: it
    matters (it shows in the almanack, `Outpost.known_focus`) from FOCUS_FROM_SIZE, and from size 4 it brings a team of
    its own (SIZE_FOCUS_TEAMS). From HAVEN_FROM_SIZE the name changes (see `name`).

    From REAR_PADS_FROM_SIZE (the haven of size 8) there are four more pads behind the building, the mirror of the front
    row across `rear_axis`, and the concrete (`concrete_box`) lies under all of them, the building and the annex.
    From NEW_DOCKS_FROM_SIZE the Docks are rebuilt between the two rows (`blocks`), and a big pad is added.
    From LONG_DOCKS_FROM_SIZE the row of buildings is longer, with one pad more at its far end in each pad row.

    Labels, the sky dot and the world map show outposts (see ObjectLabels, OutpostMarkers, WorldMap). The scanner
    can target them (`Scanner._outpost_entry`, the building box with the door on local +z, so `orientation`
    is the heading the door faces), but the beam does nothing to them yet, and neither the laser nor the ground
    affects them yet. A ship cannot fly through the building (`solid`).

    What happens inside (the staff, the repairs, the mission board) is the settlement's
    (universe/artifacts/settlements/settlement.py).
    """

    kind = SettlementKind.OUTPOST
    TBD_FROM_SIZE = 13
    HAVEN_FROM_SIZE = excavation.HAVEN_FROM_SIZE  # the size from which it is a haven, and its name changes
    CITY_FROM_SIZE = 13  # the size from which it is a city, named after its first Major and a virtue
    FAMILIES_FROM_SIZE = HAVEN_FROM_SIZE  # the staff's families move in, and need work
    COLLECTIVE_HOUSE_FROM_SIZE = HAVEN_FROM_SIZE  # a haven has one from the start
    DRAWN_TEAMS_ON_REACHING = {HAVEN_FROM_SIZE: 3}  # work for a few of the Unemployed families (178 people)
    COVERS_UNEMPLOYMENT_FROM_SIZE = HAVEN_FROM_SIZE  # its jobs then grow with its people (common/design/population.md)
    HEIGHT = 6.0
    WIDTH = 24.0
    DEPTH = 12.0
    CLEARED_RADIUS = max(HEIGHT, WIDTH, DEPTH)  # the clearing of size 1
    CLEARED_RADIUS_WITH_PAD = 100.0  # m, the clearing from PAD_FROM_SIZE on
    CLEARED_RADIUS_WITH_ANNEX = 150.0  # m, the clearing from ANNEX_FROM_SIZE on
    CLEARED_RADIUS_WITH_SECOND_PAD = 200.0  # m, the clearing from SECOND_PAD_FROM_SIZE on
    PAD_FROM_SIZE = 2
    PAD_SQUARE = 50.0  # m, the side of the square; the building stands in one of its corners, PAD_MARGIN from each edge
    PAD_MARGIN = 5.0  # m
    PAD_CENTRE = (35.0, 35.0)  # m, the pad's centre from the square's corner, along the width and the door axis
    PAD_RADIUS = 10.0  # m, to the middle of the painted ring
    PAD_LINE = 0.5  # m, the ring's thickness
    PAD_SPACING = 24.0  # m, between the centres of two pads, along the width
    SECOND_PAD_FROM_SIZE = 4
    REAR_PADS_FROM_SIZE = 8  # four more pads behind the building, the mirror of the front row, and the haven's yard
    FOCUS_FROM_SIZE = 4
    # The Docks rebuilt: two big blocks like the annex, joined by a small one like the old building, in a row between
    # the pad rows; the old building and annex are gone.
    NEW_DOCKS_FROM_SIZE = 9
    NEW_DOCKS_Z = -14.0  # m, the middle of the row: halfway between the pad rows (rear_axis)
    NEW_DOCKS_CENTRAL_X = 0.0
    NEW_DOCKS_LINK_X = 27.0
    NEW_DOCKS_SECOND_X = 54.0
    LONG_DOCKS_FROM_SIZE = 11  # a second link and a third big block, past the second
    NEW_DOCKS_SECOND_LINK_X = 81.0
    NEW_DOCKS_THIRD_X = 108.0
    BIG_PADS_FROM_SIZE = 10
    BIG_PAD_CENTRES = ((-60.0, -40.0), (-60.0, 12.0))  # m, (x, z): the second one, below the first, from size 10
    BIG_PAD_SIDE = 44.0  # m, the square apron
    BIG_PAD_RADIUS = 20.0  # m, to the middle of the outer ring
    ANNEX_FROM_SIZE = 3
    ANNEX_WIDTH = 30.0  # m, along local x, centred on the building
    ANNEX_DEPTH = 30.0  # m, behind the building (local -z), sharing its back wall's plane
    ANNEX_HEIGHT = 15.0  # m, half the side
    ANNEX_OVERLAP = 2.0  # m, how far the annex reaches into the building from its back wall
    ANNEX_CENTRE_Z = -DEPTH / 2.0 + ANNEX_OVERLAP - ANNEX_DEPTH / 2.0  # m, along local z
    # The teams each size adds to the staff, from that size on: a size 2 outpost has one team of stevedores, a size 3
    # one more, a Komisar (a leader on duty all the time, as at the portal base; the coordinator still decides when
    # a pilot may leave, and has an office, see SIZE_OFFICES) and a team of security; from size 4, builders in two
    # teams; from size 5, four more builder teams and one of administrators; from size 6, four more builder teams, one
    # more of administrators and two of janitors; from size 7 (the haven), two of teachers, and the drawn teams that
    # give work to the families (DRAWN_TEAMS_ON_REACHING).
    SIZE_GENERIC_TEAMS: Dict[int, Dict[Role, int]] = {
        2: {STEVEDORE: 1},
        3: {STEVEDORE: 1, CHIEF_KOMISAR: 1, SECURITY: 1},
        4: {BUILDER: 2},
        5: {BUILDER: 4, BUREAUCRAT: 1},
        6: {BUILDER: 4, BUREAUCRAT: 1, JANITOR: 2},
        7: {TEACHER: 2},
    }
    # From size 7 the haven elects its Major (see staffing.py) and the Coordinator, who is a job of the outposts, goes
    # to be one somewhere else.
    SIZE_REPLACES: Dict[int, Dict[Role, Role]] = {HAVEN_FROM_SIZE: {COORDINATOR: MAJOR}}
    # The offices a size adds: the Komisar has one, in the Offices of the settlement screen, not a place in the chat.
    SIZE_OFFICES: Dict[int, Role] = {3: CHIEF_KOMISAR}
    # The tiding of each growth (see Settlement.ENLARGED_TEXTS).
    ENLARGED_TEXTS: Dict[int, str] = {
        2: "we opened the launching pad and got stevedores. This starts to look like something",
        3: "we opened the subterranean hangars and got our komisar",
        4: "we have now permanent builders, we are growing rapidly, we are specialising",
        5: "we are building massively, have you seen the excavation? That will be the haven",
        6: "the first buildings of the haven are completed. It's about time, our underground is crowded",
    }
    # The focus's team of specialists: one full team of a role of its own, from size 4, and one more from size 5. The
    # Captain is one for the whole outpost, so from size 5 the Defence team is only security.
    _FOCUS_SPECIALISTS: Dict[SettlementFocus, Dict[Role, int]] = {
        SettlementFocus.ADMINISTRATION: {BUREAUCRAT: 1},
        SettlementFocus.DEFENCE: {SECURITY: 1, CHIEF_CAPTAIN: 1},
        SettlementFocus.LIFE_SUPPORT: {FARMER: 1},
        SettlementFocus.INDUSTRY: {ENGINEER: 1},
        SettlementFocus.RESEARCH: {RESEARCHER: 1},
        SettlementFocus.RESOURCE_EXTRACTION: {SMITH: 1},
    }
    # The teams a size adds from that size on, by the outpost's focus. From size 6 each focus has four specialist teams.
    SIZE_FOCUS_TEAMS: Dict[int, Dict[SettlementFocus, Dict[Role, int]]] = {
        4: _FOCUS_SPECIALISTS,
        5: {**_FOCUS_SPECIALISTS, SettlementFocus.DEFENCE: {SECURITY: 1}},
        6: {
            SettlementFocus.ADMINISTRATION: {BUREAUCRAT: 2},
            SettlementFocus.DEFENCE: {SECURITY: 2},
            SettlementFocus.LIFE_SUPPORT: {FARMER: 2},
            SettlementFocus.INDUSTRY: {ENGINEER: 2},
            SettlementFocus.RESEARCH: {RESEARCHER: 2},
            SettlementFocus.RESOURCE_EXTRACTION: {SMITH: 2},
        },
    }

    # The specialists of each focus weigh FOCUS_INTENSITY times their frequency in the staff the haven's drawn teams aim
    # at (the portal base's military focus is stronger, see FOCUS_TEAM_WEIGHTS).
    FOCUS_WEIGHTS: Dict[SettlementFocus, Dict[Role, float]] = {
        focus: dict.fromkeys(roles, FOCUS_INTENSITY) for focus, roles in _FOCUS_SPECIALISTS.items()
    }
    # Researchers are rare (frequency 1 against 20), so a research haven needs ten times the intensity to show.
    FOCUS_WEIGHTS[SettlementFocus.RESEARCH] = {RESEARCHER: 10 * FOCUS_INTENSITY}

    def __init__(self, planet: RockyWorld, number: int, saved_alterations: Optional[dict],
                 enlargement_dates: list[datetime]) -> None:
        self.planet = planet
        self.number = number  # the settlement's number in its system's history: its identity, not a count
        seed = seeds.derive(planet.seed, 'outpost', self.number)
        super().__init__(seed, enlargement_dates)
        self.my_random: random.Random = random.Random(self.seed)

        entity = self.planet.parent_orbit.parent_stellar_system.political_entity
        assert entity is not None, "Outposts exist only in systems with a political entity"
        odds = focus_weights(self.planet, entity)  # what the world and its founders lean toward, not a certainty
        self._focus = random.Random(seeds.derive(self.seed, 'focus')).choices(
            list(odds), weights=list(odds.values()))[0]
        first, second = entity.generate_outpost_name_parts(self.my_random)  # drawn even when named by hand
        self._outpost_name: str = f"{first} {second}"
        self._haven_stem: str = second or first  # what the haven keeps of it
        self._named_by_hand: bool = False
        self._city_virtue: str = random.Random(seeds.derive(self.seed, 'city virtue')).choice(
            entity.portal_base_names)[0]
        self._city_first: Optional[str] = None  # the city's first name, once drawn from the seed
        named = self.planet.parent_orbit.parent_stellar_system.parent_galaxy.oldest_places.names_of(entity)
        if named is not None and self.seed in named.settlements:
            # the entity gave its oldest settlements their names by hand: they override every generated name
            self._outpost_name = named.settlements[self.seed][0]
            self._named_by_hand = True
        # The first settlement on a planet defines its meridian zero.
        self.longitude: int = \
            0 if not planet.outposts else \
            self.my_random.randint(int(-self.planet.radius*math.pi), int(self.planet.radius*math.pi))
        self.latitude: int = self.my_random.randint(int(-self.planet.radius*math.pi/2),
                                                    int(self.planet.radius*math.pi/2))

        self.orientation: float = self.my_random.random() * 360
        building: Part = (self.WIDTH, self.HEIGHT, self.DEPTH, 0.0, 0.0)
        annex: Part = (self.ANNEX_WIDTH, self.ANNEX_HEIGHT, self.ANNEX_DEPTH, self.ANNEX_CENTRE_Z, 0.0)
        self._building_solid: OutpostSolid = OutpostSolid([building], self.orientation)
        self._structure_solid: OutpostSolid = OutpostSolid([building, annex], self.orientation)
        west = self.NEW_DOCKS_CENTRAL_X - self.ANNEX_WIDTH / 2.0
        east = self.NEW_DOCKS_SECOND_X + self.ANNEX_WIDTH / 2.0
        new_docks: Part = (east - west, self.ANNEX_HEIGHT, self.ANNEX_DEPTH, self.NEW_DOCKS_Z, (west + east) / 2.0)
        self._new_docks_solid: OutpostSolid = OutpostSolid([new_docks], self.orientation)
        east = self.NEW_DOCKS_THIRD_X + self.ANNEX_WIDTH / 2.0
        long_docks: Part = (east - west, self.ANNEX_HEIGHT, self.ANNEX_DEPTH, self.NEW_DOCKS_Z, (west + east) / 2.0)
        self._long_docks_solid: OutpostSolid = OutpostSolid([long_docks], self.orientation)

        self.saved_alterations: Optional[dict] = None
        if saved_alterations:
            my_alterations: Optional[dict] = saved_alterations.get(self.get_alterations_key())
            if my_alterations:
                self.saved_alterations = copy.deepcopy(my_alterations)
                self._read_alterations(my_alterations)
                self.set_altered()
        planet.terrain.add_platform(self.longitude, self.latitude)   # the ground is graded under the site
        self.excavation: Optional[excavation.Excavation] = None
        self.poster: Optional[str] = None  # the billboard's poster today, chosen in prepare
        if self.size >= excavation.FROM_SIZE:
            self.excavation = excavation.Excavation.place(planet.terrain, self.longitude, self.latitude, self.seed,
                                              trench=self.size >= excavation.TRENCH_FROM_SIZE,
                                              haven=self.size if self.size >= excavation.HAVEN_FROM_SIZE else 0)
            planet.terrain.add_pit(self.excavation.pit)
        self.city_basement: Optional[city_basement.CityBasement] = None
        self.airspace_warnings: int = 0      # given on the present approach to its airspace (airspace.py)
        self.airspace_holding: bool = False  # the ship is at the edge of its airspace, and was told
        if self.excavation is not None and self.size >= city_basement.FROM_SIZE:
            self.city_basement = city_basement.CityBasement.place(planet.terrain, self.excavation.pit, self.seed,
                                                                 self.size)
            planet.terrain.add_pit(self.city_basement.pit)
            self.excavation = dataclasses.replace(
                self.excavation, far_rise=self.city_basement.pit.floor - self.excavation.pit.floor)

    def prepare(self) -> Settlement:
        super().prepare()
        import game_environment as gem  # local: the environment imports the galaxy
        entity = self.stellar_system.political_entity
        assert entity is not None, "Outposts exist only in systems with a political entity"
        day = gem.current_environment.date_time.date().toordinal()
        self.poster = poster.choose(self.seed, entity.name, day)
        if self.excavation is not None and self.excavation.haven:  # each board of the haven has a poster of its own
            boards = tuple(poster.choose(seeds.derive(self.seed, 'board', index), entity.name, day)
                           for index in range(len(self.excavation.layout.boards)))
            self.excavation = dataclasses.replace(self.excavation, posters=boards)
        return self

    @property
    def name(self) -> str:  # pyright: ignore[reportIncompatibleVariableOverride] - it changes at the haven size
        """The outpost's name: the entity's two words. From HAVEN_FROM_SIZE the first one goes and the focus's component
        follows ("Inspiring Task" of a research outpost becomes "Task Research Centre"): what was a plain word is now
        a proper name, as "Neustadt" is. From CITY_FROM_SIZE it is "Viktoriia's Kindness" (see _city_name). A name
        given by hand is never changed."""
        if self._named_by_hand or self.size < self.HAVEN_FROM_SIZE:
            return self._outpost_name
        if self.size >= self.CITY_FROM_SIZE:
            return self._city_name()
        return f"{self._haven_stem} {self.focus.haven_component}"

    def _city_name(self) -> str:
        """A first name from the seed, in its possessive, and the full virtue. From the seed alone, not from the staff
        history: a replay of the staff needs the names of the cities, which would loop back here."""
        if self._city_first is None:
            from universe.society.people.person import seeded_first_name  # local: the people import the settlements
            self._city_first = seeded_first_name(seeds.derive(self.seed, 'city first name'))
        possessive = f"{self._city_first}'" if self._city_first.lower().endswith('s') else f"{self._city_first}'s"
        return f"{possessive} {self._city_virtue}"

    def get_max_maintenance(self) -> float:
        return 0.8

    # region Alterations
    def get_alterations_key(self) -> str:
        return str(self.longitude) + " " + str(self.latitude)

    def get_alterations(self) -> Optional[dict]:
        alterations: dict = {}
        self._alterations_of_visits(alterations)
        if self.last_visited is not None:
            # Nobody on duty yet when the ship has not been near since the load: the saved list is kept.
            on_duty = [person.seed for person in self.on_duty_list()]
            if not on_duty:
                on_duty = (self.saved_alterations or {}).get('staff_on_duty', [])
            if on_duty:
                alterations['staff_on_duty'] = on_duty
        if not alterations:
            return None
        return alterations

    def _parent_altered(self) -> None:
        self.planet.set_altered()
    # endregion

    # region Screen and saves
    def inside_key(self) -> str:
        return self.full_keys()

    @property
    def stellar_system(self) -> StellarSystem:
        return self.planet.parent_orbit.parent_stellar_system

    @property
    def body(self) -> Body:
        return self.planet

    def stellar_velocity(self, current_datetime: datetime) -> Vector3:
        return self.planet.calculate_stellar_velocity(current_datetime)

    @property
    def plane_distance(self) -> float:
        return self.planet.parent_orbit.distance_from_star

    def needs_water(self) -> bool:
        return self.planet.surface_type is not SurfaceType.ICE

    def chat_sections(self) -> Tuple[str, ...]:
        """The haven's blocks (HAVEN_BLOCKS), from the size of a haven on: the Stroll then shows its map and lists the
        people of the block the pilot chooses (see chat_place_of)."""
        return HAVEN_BLOCKS[haven_design(self.size)] if self.size >= self.HAVEN_FROM_SIZE else ()

    @cached_property
    def sectors(self) -> HavenSectors:
        """The sectors made from a template (the core is the Docks)."""
        return HavenSectors(self)

    def chat_sector_people(self, place: str) -> Optional[List[Person]]:
        import game_environment as gem  # local: the environment imports the galaxy
        return self.sectors.people(place, gem.current_environment.date_time)

    def chat_place_of(self, person: Person) -> Optional[str]:
        """Where a person lives and works, for the haven's map: the core lives in the Docks. The base's rule elsewhere."""
        import game_environment as gem  # local: the environment imports the galaxy
        if not self.chat_sections():
            return super().chat_place_of(person)
        if person.template_place is None:
            return 'Docks'
        return self.sectors.block_of(person, gem.current_environment.date_time)

    def person_with_seed(self, seed: int) -> Optional[Person]:
        """As the base's, and the people of the template sectors, found by the place their record keeps."""
        import game_environment as gem  # local: the environment imports the galaxy
        place = gem.current_environment.persons.get(seed, {}).get('template_place')
        if place is not None:
            self.generate_staff()
            person = self.sectors.person_at(place[0], place[1], gem.current_environment.date_time)
            if person is not None and person.seed == seed:
                return person
        return super().person_with_seed(seed)

    def residency_line(self, person: Person) -> str:
        block = self.chat_place_of(person) if self.chat_sections() else None
        star = self.planet.parent_orbit.parent_stellar_system.star
        return ', '.join(part for part in (block, self.name, self.planet.name, star.name) if part)

    def place_details(self) -> list[str]:
        system = self.planet.parent_orbit.parent_stellar_system
        assert system.political_entity is not None, "Outposts exist only in systems with a political entity"
        return [self.planet.name, system.star.name, system.political_entity.name]
    # endregion

    # region Size
    @cached_property
    def ground_height(self) -> float:
        """The height of the ground the building stands on, in metres above the datum: that under its centre (the ground
        does not change). Everything of the outpost is measured from it."""
        return self.planet.ground_height(self.longitude, self.latitude)

    def bare_pits(self) -> Tuple[Pit, ...]:
        """Its pits that have no rocks in them: a trench, and the city basement once it has streets."""
        pits: Tuple[Pit, ...] = ()
        if self.excavation is not None and self.excavation.trench:
            pits += (self.excavation.pit,)
        if self.city_basement is not None and self.city_basement.streets:
            pits += (self.city_basement.pit,)
        return pits

    @property
    def clearing_radius(self) -> float:
        """How far from its centre the ground is cleared of rocks: it grows with the pad and the annex."""
        if self.has_second_pad:
            return self.CLEARED_RADIUS_WITH_SECOND_PAD
        if self.has_annex:
            return self.CLEARED_RADIUS_WITH_ANNEX
        return self.CLEARED_RADIUS_WITH_PAD if self.has_pad else self.CLEARED_RADIUS

    @property
    def has_pad(self) -> bool:
        return self.size >= self.PAD_FROM_SIZE

    @property
    def has_new_docks(self) -> bool:
        return self.size >= self.NEW_DOCKS_FROM_SIZE

    @property
    def has_long_docks(self) -> bool:
        return self.size >= self.LONG_DOCKS_FROM_SIZE

    def big_pad_centres(self) -> List[Tuple[float, float]]:
        """The centres of the big pads of the new Docks, (x, z) in the outpost's frame."""
        return list(self.BIG_PAD_CENTRES if self.size >= self.BIG_PADS_FROM_SIZE else self.BIG_PAD_CENTRES[:1])

    def blocks(self) -> List[Tuple[float, float, float, float, float]]:
        """The buildings of the surface complex in the outpost's frame, each as (x0, x1, z0, z1, height)."""
        big = (self.ANNEX_WIDTH, self.ANNEX_DEPTH, self.ANNEX_HEIGHT)
        small = (self.WIDTH, self.DEPTH, self.HEIGHT)
        if self.has_new_docks:
            placed = [(self.NEW_DOCKS_CENTRAL_X, self.NEW_DOCKS_Z, big),
                      (self.NEW_DOCKS_LINK_X, self.NEW_DOCKS_Z, small),
                      (self.NEW_DOCKS_SECOND_X, self.NEW_DOCKS_Z, big)]
            if self.has_long_docks:
                placed += [(self.NEW_DOCKS_SECOND_LINK_X, self.NEW_DOCKS_Z, small),
                           (self.NEW_DOCKS_THIRD_X, self.NEW_DOCKS_Z, big)]
        else:
            placed = [(0.0, 0.0, small)] + ([(0.0, self.ANNEX_CENTRE_Z, big)] if self.has_annex else [])
        return [(x - width / 2.0, x + width / 2.0, z - depth / 2.0, z + depth / 2.0, height)
                for x, z, (width, depth, height) in placed]

    @property
    def has_annex(self) -> bool:
        """Whether the annex stands behind the building. The pad is then a lift platform."""
        return self.size >= self.ANNEX_FROM_SIZE

    @property
    def has_second_pad(self) -> bool:
        return self.size >= self.SECOND_PAD_FROM_SIZE

    @property
    def pad_count(self) -> int:
        if self.size >= self.REAR_PADS_FROM_SIZE:  # a row in front of the building and its mirror behind it
            return 10 if self.has_long_docks else 8
        if self.size >= excavation.TRENCH_FROM_SIZE:  # four pads in a row on the landing area
            return 4
        return 2 if self.has_second_pad else 1

    @property
    def rear_axis(self) -> float:
        """The z of the line the rear pads are mirrored across: the middle of the building and its annex."""
        return (self.DEPTH / 2.0 + self.ANNEX_CENTRE_Z - self.ANNEX_DEPTH / 2.0) / 2.0

    @property
    def square_width(self) -> float:
        """The concrete's extent along the width: it grows by the spacing for each pad after the first."""
        return self.PAD_SQUARE + (self.pad_count - 1) * self.PAD_SPACING

    def pad_centres(self) -> List[Tuple[float, float]]:
        """The centres of the pads in the outpost's frame (x along the width, z on the door axis), side by side in front
        of the building; from REAR_PADS_FROM_SIZE a second row, mirrored across rear_axis, behind it."""
        left = -self.WIDTH / 2.0 - self.PAD_MARGIN
        back = -self.DEPTH / 2.0 - self.PAD_MARGIN
        two_rows = self.size >= self.REAR_PADS_FROM_SIZE
        front = [(left + self.PAD_CENTRE[0] + k * self.PAD_SPACING, back + self.PAD_CENTRE[1])
                 for k in range(self.pad_count // 2 if two_rows else self.pad_count)]
        rear = [(x, 2.0 * self.rear_axis - z) for x, z in front] if two_rows else []
        return front + rear

    def concrete_box(self) -> Tuple[float, float, float, float]:
        """The concrete in the outpost's frame, as (x0, x1, z0, z1). Below REAR_PADS_FROM_SIZE it is the square of the
        front pads; from there it covers every pad, and so the building and its annex, on both sides of the axis."""
        if self.size < self.REAR_PADS_FROM_SIZE:
            left = -self.WIDTH / 2.0 - self.PAD_MARGIN
            back = -self.DEPTH / 2.0 - self.PAD_MARGIN
            return left, left + self.square_width, back, back + self.PAD_SQUARE
        reach = self.PAD_RADIUS + self.PAD_MARGIN
        centres = self.pad_centres()
        xs = [x for x, _ in centres]
        # the fifth pad of a row widens the concrete on its own side only
        half = max(abs(x) for x in xs[:4]) + reach
        return -half, max(xs) + reach, min(z for _, z in centres) - reach, max(z for _, z in centres) + reach

    @property
    def known_focus(self) -> Optional[SettlementFocus]:
        """The focus, once the outpost is big enough for it to count."""
        return self.focus if self.size >= self.FOCUS_FROM_SIZE else None

    def reasons_for_focus(self) -> list[FocusReason]:
        """What leaned the world and its founders toward this outpost's focus, the strongest first."""
        entity = self.planet.parent_orbit.parent_stellar_system.political_entity
        assert entity is not None
        return focus_reasons(self.planet, entity, self.focus)

    @property
    def solid(self) -> OutpostSolid:
        """What a ship cannot fly through, which grows with the annex and the new Docks."""
        if self.has_new_docks:
            return self._long_docks_solid if self.has_long_docks else self._new_docks_solid
        return self._structure_solid if self.has_annex else self._building_solid

    def teams_at_size(self, size: int) -> Dict[Role, int]:
        teams: Dict[Role, int] = {self._role_at_size(role, size): count for role, count in self.roles.items()}
        for from_size, added in self.SIZE_GENERIC_TEAMS.items():
            if size >= from_size:
                for role, count in added.items():
                    teams[role] = teams.get(role, 0) + count
        for from_size, by_focus in self.SIZE_FOCUS_TEAMS.items():
            if size >= from_size:
                for role, count in by_focus.get(self.focus, {}).items():
                    teams[role] = teams.get(role, 0) + count
        return teams

    def offices_at_size(self, size: int) -> Tuple[Role, ...]:
        offices = tuple(self._role_at_size(role, size) for role in self.offices)
        return offices + tuple(role for from_size, role in self.SIZE_OFFICES.items() if size >= from_size)

    def sector_populations(self, when: datetime) -> List[int]:
        return self.sectors.populations(when)

    def sector_candidates(self, number: int, when: datetime, role: Role) -> List[Tuple[int, float, float]]:
        return self.sectors.candidates(number, when, role)

    def sector_major(self, number: int, index: int, since: datetime, reputation: float) -> Person:
        return self.sectors.major(number, index, since, reputation)

    def imprison(self, person: Person) -> Settlement:
        super().imprison(person)
        self._chat_people = None  # a sector's person is no staff change, and must still leave the lists
        return self

    def first_on_duty(self, role: Role) -> Optional[Person]:
        self.generate_staff()
        major = self.staffing.sector_major if role is MAJOR else None
        return self.sector_major(*major) if major is not None else super().first_on_duty(role)

    # region Offices of the sectors: the Municipality (the Major) and the Chief Komisar are the core's (the Docks), and
    # every sector has a Komisariat of its own.
    def office_sectors(self) -> Tuple[str, ...]:
        names = self.sectors.names()
        return ('Docks',) + names if names else ()

    def major_sector(self) -> Optional[str]:
        self.generate_staff()
        major = self.staffing.sector_major
        if major is not None:
            return self.sectors.names()[major[0] - 1]
        return 'Docks' if self.roster(MAJOR) else None

    def offices_in(self, sector: Optional[str]) -> Tuple[Role, ...]:
        """The Municipality is in the sector its Major lives in only."""
        major = self.staffing.sector_major
        names = self.sectors.names()
        if sector not in names:
            return tuple(role for role in super().offices_in(sector) if role is not MAJOR or major is None)
        lives_here = major is not None and major[0] == names.index(sector) + 1
        return (MAJOR, KOMISAR) if lives_here else (KOMISAR,)

    def office_name(self, role: Role, sector: Optional[str] = None) -> str:
        if role is MAJOR and self.size >= self.HAVEN_FROM_SIZE:
            return 'Municipality'
        return 'Komisariat' if role is KOMISAR or (role is CHIEF_KOMISAR and sector is not None) \
            else super().office_name(role)

    def office_lists_people(self, role: Role, sector: Optional[str] = None) -> bool:
        if role is MAJOR:
            return self.size >= self.HAVEN_FROM_SIZE
        return sector is not None and role in (KOMISAR, CHIEF_KOMISAR)

    def people_in_office(self, role: Role, sector: Optional[str] = None) -> List[Person]:
        """The Komisariat lists its komisars, and the Municipality its Major and the bureaucrats of the sector it is in
        (the core's, if it is in the Docks)."""
        import game_environment as gem  # local: the environment imports the galaxy
        now = gem.current_environment.date_time
        if role is MAJOR:
            major = self.first_on_duty(MAJOR)
            staff = (self.sectors.bureaucrats(sector, now) if sector in self.sectors.names()
                     else self.on_duty.get(BUREAUCRAT, []))
            return ([major] if major is not None else []) + staff
        if sector in self.sectors.names():
            return self.sectors.komisars(sector, now)
        if sector == 'Docks':
            return self.on_duty.get(CHIEF_KOMISAR, []) + self.on_duty.get(KOMISAR, [])
        return super().people_in_office(role)
    # endregion
    # endregion

    # region Place
    def stellar_position(self, current_datetime: datetime) -> Vector3:
        """Where the outpost is, in the stellar frame, moving with its planet."""
        return self.planet.surface_point_stellar(self.longitude, self.latitude, current_datetime)

    def full_keys(self) -> str:
        """The keys that find this outpost from the galaxy: system, orbit, planet, then its moon if it is on one,
        and its own, joined by '|'."""
        orbit = self.planet.parent_orbit
        keys = [orbit.parent_stellar_system.get_alterations_key(), orbit.get_alterations_key()]
        if self.planet.parent_planet:
            keys += [self.planet.parent_planet.get_alterations_key()]
        keys += [self.planet.get_alterations_key(), self.get_alterations_key()]
        return '|'.join(keys)

    def address(self) -> str:
        """User-friendly address of the outpost."""
        world = self.planet
        place: str = f"{self.name}, "
        if world.parent_planet:
            place += f"moon {world.name}, planet {world.parent_planet.name}"
        else:
            place += f"planet {world.name}"
        return f"{place}, {world.parent_orbit.parent_stellar_system.name}"
    # endregion
