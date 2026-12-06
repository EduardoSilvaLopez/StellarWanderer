"""The roles of the staff of a settlement (universe/artifacts/settlements/settlement.py says which roles it has, and how
many teams of each).

A role is data only: what depends on the role and not on the settlement. The teams, the rota, the substitutes and the
people themselves belong to the settlement (see people/staffing.py). A role with shifts takes one member for each
SHIFT_HOURS-hour shift, and one more is the substitute, on duty when a shift member is on leave (`vacation` is the
chance of that). The shifts follow each other from midnight unless `shift_starts` says otherwise (they may then
overlap, or leave the day uncovered). A role with one shift and no vacation is on duty all the time.

A person gets the role's traits once, when hired (see Person): a later change of role does not change them.
"""

from __future__ import annotations
from dataclasses import dataclass

STAFF_AGE_MIN = 20  # the age range of the staff when hired; a role raises it with `age_raise`
STAFF_AGE_MAX = 60
RETIREMENT_AGE_MIN = 65  # the age range of the retirement; a positive `age_raise` raises it too, so a leader hired at
RETIREMENT_AGE_MAX = 70  # the top of the hiring range never retires at once
CHILD_AGE_MAX = 13  # below this age a person is a Child, and from it to STUDENT_AGE_MAX a Student (a teen)
STUDENT_AGE_MAX = 20  # from this age on a person is an adult
SHIFT_HOURS = 8  # the length of every shift of the staff
UNIVERSITY_FROM = 70  # the education (0 to 100) from which a person went to university: a degree


@dataclass(frozen=True)
class Role:
    seed_kind: str  # the kind in the seeds of the role's vacation draws (seeds.derive), whatever the title
    name: str  # the title, as shown to the player
    shifts: int  # 8-hour shifts; 1 means on duty all the time
    vacation: float  # the chance that the substitute is on duty instead of a shift member
    ideal_for: tuple # Ideal for loyalty, empathy, sociability.
    personality_bonus: tuple  # Added to loyalty, empathy, sociability.
    age_raise: int = 0  # years added to both ends of the age range
    degree_required: bool = False  # University degree required.
    reputation_bonus: float = 0.0  # added to the reputation of each person if positive, multiplied if negative
    city_bonus_multiple: float = 1.0  # times the bonus in a city (see Settlement.CITY_FROM_SIZE)
    portrait: str = 'uniform'  # the part of the portrait file names (common/resources/portraits) that the role uses
    frequency: float = 0.0  # Just a number to compare with others, no real probability.
    shift_starts: tuple = ()  # the hour of the day each shift starts at; empty: one after the other from 00:00
    elected: bool = False  # filled by an election among the residents (staffing.py), never by a vacancy's hiring

    @property
    def hiring_ages(self) -> tuple[int, int]:
        """The ages (years, both ends included) at which somebody can be hired for this role, a newcomer or a resident
        (see staffing.py)."""
        return STAFF_AGE_MIN + self.age_raise, STAFF_AGE_MAX + self.age_raise

    def accepts(self, age: float, education: float) -> bool:
        """Whether somebody of this age (years) and education can be hired for this role: the hiring ages, and a
        degree where the role requires one."""
        low, high = self.hiring_ages
        return low <= age < high + 1 and (not self.degree_required or education >= UNIVERSITY_FROM)

    @property
    def always_on_duty(self) -> bool:
        """The one-shift role without vacation, on duty all the time."""
        return self.shifts == 1 and self.vacation == 0

    @property
    def starts(self) -> tuple[int, ...]:
        """The hour of the day each shift starts at."""
        return self.shift_starts or tuple(SHIFT_HOURS * shift for shift in range(self.shifts))

    @property
    def team_size(self) -> int:
        """The members of one team: its shift members, and the substitute if the role has any vacation."""
        return self.shifts + (1 if self.vacation > 0 else 0)


BUILDER = Role(
    'builder',
    'Builder',
    age_raise=-4,
    reputation_bonus=5,
    personality_bonus=(0, 0, 0),  #loy, emp, soc
    ideal_for=(40, 45, 50),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=50,
    )
BUREAUCRAT = Role(
    'bureaucrat',
    'Bureaucrat',
    degree_required = True,
    reputation_bonus=50,
    personality_bonus=(0, -10, 10),  #loy, emp, soc
    ideal_for=(50, 45, 55),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=20,
    )
COM_OFFICER = Role(
    'com_officer',
    'Communication Officer',
    age_raise=-4,
    reputation_bonus=10,
    personality_bonus=(5, 5, 5),  #loy, emp, soc
    ideal_for=(60, 50, 60),
    shifts=3,
    vacation=0.33,
    frequency=1,
    )
DOCKMASTER = Role(
    'outpost_dockmaster',
    'Dockmaster',
    degree_required = True,
    reputation_bonus=50,
    personality_bonus=(-5, -5, -5),  #loy, emp, soc
    ideal_for=(65, 45, 50),
    shifts=3,
    vacation=0.33,
    frequency=0.1,
    )
ENGINEER = Role(
    'engineer',
    'Engineer',
    degree_required = True,
    reputation_bonus=20,
    personality_bonus=(0, 0, 0),  #loy, emp, soc
    ideal_for=(50, 50, 50),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=20,
    )
FARMER = Role(
    'farmer',
    'Farmer',
    age_raise=-4,
    reputation_bonus=0,
    personality_bonus=(0, 0, 0),  #loy, emp, soc
    ideal_for=(50, 50, 50),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=100,
    )
GUNNER = Role(
    'gunner',
    'Gunner',
    degree_required = True,
    reputation_bonus=20,
    personality_bonus=(10, -10, -10),  #loy, emp, soc
    ideal_for=(70, 30, 30),
    shifts=3,
    vacation=0.0,
    frequency=0.1,
    )
JANITOR = Role(
    'janitor',
    'Janitor',
    age_raise=-4,
    reputation_bonus=0,
    personality_bonus=(0, -5, -5),  #loy, emp, soc
    ideal_for=(30, 20, 30),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=100,
    )
KOMISAR = Role(
    'komisar',
    'Komisar',
    degree_required = True,
    reputation_bonus=100,
    personality_bonus=(40, 10, 20),  #loy, emp, soc
    ideal_for=(80, 50, 80),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=0.1,
    )
LIEUTENANT = Role(
    'lieutenant',
    'Lieutenant',
    age_raise=0,
    reputation_bonus=10,
    personality_bonus=(7, 0, 2),  #loy, emp, soc
    ideal_for=(62, 45, 52),
    shifts=3,
    vacation=0.33,
    frequency=0.5,
    )
RESEARCHER = Role(
    'researcher',
    'Researcher',
    degree_required = True,
    age_raise=10,
    reputation_bonus=50,
    personality_bonus=(5, -10, -10),  #loy, emp, soc
    ideal_for=(50, 45, 40),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=1,
    )
SECURITY = Role(
    'security',
    'Security',
    age_raise=-4,
    reputation_bonus=5,
    personality_bonus=(5, 0, 0),  #loy, emp, soc
    ideal_for=(60, 45, 50),
    shifts=3,
    vacation=0.33,
    frequency=5,
    )
SMITH = Role(
    'smith',
    'Smith',
    age_raise=-4,
    reputation_bonus=5,
    personality_bonus=(-5, -5, -10),  #loy, emp, soc
    ideal_for=(40, 40, 20),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=50,
    )
STEVEDORE = Role(
    'stevedore',
    'Stevedore',
    age_raise=-4,
    reputation_bonus=0,
    personality_bonus=(-5, -10, 0),  #loy, emp, soc
    ideal_for=(30, 30, 30),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=1,
    )
TEACHER = Role(
    'teacher',
    'Teacher',
    degree_required = True,
    reputation_bonus=20,
    personality_bonus=(0, 10, 5),  #loy, emp, soc
    ideal_for=(60, 50, 60),
    shifts=2,
    shift_starts=(8, 14),  # 8:00 to 16:00 and 14:00 to 22:00: they overlap, and the night has no teacher
    vacation=0.33,  # a team is its two teachers and one substitute, who is never needed by both at once
    portrait="hydroponic",
    frequency=20,
    )

# Leaders are always available but work when they please.
CHIEF_COMMANDER = Role(
    'chief_commander',
    'Commander',
    age_raise=20,
    reputation_bonus=200,
    personality_bonus=(15, 0, 7),  #loy, emp, soc
    ideal_for=(70, 40, 65),
    shifts=1,
    vacation=0.0,
    frequency=0.05,
    )
CHIEF_CAPTAIN = Role(
    'chief_captain',
    'Captain',
    age_raise=10,
    reputation_bonus=100,
    personality_bonus=(10, 0, 5),  #loy, emp, soc
    ideal_for=(65, 45, 60),
    shifts=1,
    vacation=0.0,
    frequency=0.2,
    )
CHIEF_KOMISAR = Role(
    'chief_komisar',
    'Komisar',
    degree_required = True,
    age_raise=5,
    reputation_bonus=60,
    personality_bonus=(35, 5, 15),  #loy, emp, soc
    ideal_for=(85, 45, 75),
    shifts=1,
    vacation=0.0,
    portrait="hydroponic",
    frequency=0.005,
    )
COORDINATOR = Role(
    'outpost_coordinator',
    'Coordinator',
    age_raise=10,
    reputation_bonus=200,
    personality_bonus=(10, 0, 5),  #loy, emp, soc
    ideal_for=(70, 50, 60),
    shifts=1,
    vacation=0.0,
    frequency=0.005,
    )
MAJOR = Role(
    'major',
    'Major',
    age_raise=15,
    reputation_bonus=100, # Haven
    city_bonus_multiple=2.0,
    personality_bonus=(10, 5, 10),  #loy, emp, soc
    ideal_for=(80, 50, 65),
    shifts=1,
    vacation=0.0,
    frequency=0.05,
    elected=True,
    )
RINGMASTER = Role(
    'ringmaster',
    'Ringmaster',
    age_raise=10,
    reputation_bonus=2000,
    personality_bonus=(20, 10, 20),  #loy, emp, soc
    ideal_for=(90, 40, 65),
    shifts=1,
    vacation=0.0,
    portrait="hydroponic",
    frequency=0.001,
    )

# What a person who is not hired is: a minor (see Person.contact), or an adult living in a settlement with their family
# without a job there (UNEMPLOYED, see staffing.py). A frequency of 0, they are never drawn, and no settlement has them
# as staff. A minor's portraits are the ones for their age (child: street, teen: hydroponic), and their title comes from
# their reputation: Dependent under 16, Student from then to 19.
CHILD = Role(
    'child',
    'Child',
    personality_bonus=(0, 0, 0),  #loy, emp, soc
    ideal_for=(50, 50, 50),
    shifts=1,
    vacation=0.0,
    portrait="street",
    )

STUDENT = Role(
    'student',
    'Student',
    personality_bonus=(0, 0, 0),  #loy, emp, soc
    ideal_for=(50, 50, 50),
    shifts=1,
    vacation=0.0,
    portrait="hydroponic",
    )

UNEMPLOYED = Role(
    'unemployed',
    'Unemployed',
    personality_bonus=(0, 0, 0),  #loy, emp, soc
    ideal_for=(50, 50, 50),
    shifts=1,
    vacation=0.0,
    portrait="street",
    )

# Every role by its seed_kind, which is unique and never changes: how the cache of the staffing (staffing_cache.py) and
# the chronicle of the residents name them. The name is only for the screens, and may be shared or changed freely.
_ALL_ROLES: list[Role] = [role for role in list(globals().values()) if isinstance(role, Role)]
ROLES_BY_SEED_KIND: dict[str, Role] = {role.seed_kind: role for role in _ALL_ROLES}
assert len(ROLES_BY_SEED_KIND) == len(_ALL_ROLES), "two roles share a seed_kind"

# The roles an adult may have, drawn by their frequencies.
WORKING_ROLES: tuple[Role, ...] = (
    BUILDER,
    BUREAUCRAT,
    CHIEF_CAPTAIN,
    CHIEF_COMMANDER,
    CHIEF_KOMISAR,
    COM_OFFICER,
    COORDINATOR,
    DOCKMASTER,
    ENGINEER,
    FARMER,
    GUNNER,
    JANITOR,
    KOMISAR,
    LIEUTENANT,
    MAJOR,
    RESEARCHER,
    RINGMASTER,
    SECURITY,
    SMITH,
    STEVEDORE,
    TEACHER,
)
# The roles a settlement may open a new team of when its people lack jobs (see staffing.py): never its chiefs.
TEAM_ROLES: tuple[Role, ...] = tuple(
    role for role in WORKING_ROLES if role not in (
        CHIEF_CAPTAIN,
        CHIEF_COMMANDER,
        CHIEF_KOMISAR,
        COORDINATOR,
        MAJOR,
        RINGMASTER
        )
    )
