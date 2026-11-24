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

STAFF_AGE_MIN = 25  # the age range of the staff when hired; a role raises it with `age_raise`
STAFF_AGE_MAX = 60
RETIREMENT_AGE_MIN = 65  # the age range of the retirement; a positive `age_raise` raises it too, so a leader hired at
RETIREMENT_AGE_MAX = 70  # the top of the hiring range never retires at once
CHILD_AGE_MAX = 13  # below this age a person is a Child, and from it to STUDENT_AGE_MAX a Student (a teen)
STUDENT_AGE_MAX = 20  # from this age on a person is an adult
SHIFT_HOURS = 8  # the length of every shift of the staff


@dataclass(frozen=True)
class Role:
    seed_kind: str  # the kind in the seeds of the role's vacation draws (seeds.derive), whatever the title
    name: str  # the title, as shown to the player
    shifts: int  # 8-hour shifts; 1 means on duty all the time
    vacation: float  # the chance that the substitute is on duty instead of a shift member
    ideal_for: tuple # Ideal for loyalty, empathy, sociability.
    personality_bonus: tuple  # Added to loyalty, empathy, sociability.
    age_raise: int = 0  # years added to both ends of the age range
    reputation_bonus: float = 0.0  # added to the reputation of each person if positive, multiplied if negative
    portrait: str = 'uniform'  # the part of the portrait file names (common/resources/portraits) that the role uses
    frequency: float = 0.0  # Just a number to compare with others, no real probability.
    shift_starts: tuple = ()  # the hour of the day each shift starts at; empty: one after the other from 00:00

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
    'person',
    'Builder',
    reputation_bonus=0,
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
    reputation_bonus=10,
    personality_bonus=(0, -10, 10),  #loy, emp, soc
    ideal_for=(50, 45, 55),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=20,
    )
COM_OFFICER = Role(
    'person',
    'Communication Officer',
    reputation_bonus=5,
    personality_bonus=(5, 5, 5),  #loy, emp, soc
    ideal_for=(60, 50, 60),
    shifts=3,
    vacation=0.33,
    frequency=1,
    )
DOCKMASTER = Role(
    'outpost_dockmaster',
    'Dockmaster',
    reputation_bonus=10,
    personality_bonus=(-5, -5, -5),  #loy, emp, soc
    ideal_for=(65, 45, 50),
    shifts=3,
    vacation=0.33,
    frequency=0.1,
    )
ENGINEER = Role(
    'engineer',
    'Engineer',
    reputation_bonus=5,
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
    age_raise=-2,
    personality_bonus=(10, -10, -10),  #loy, emp, soc
    ideal_for=(70, 30, 30),
    shifts=3,
    vacation=0.0,
    frequency=0.1,
    )
JANITOR = Role(
    'janitor',
    'Janitor',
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
    age_raise=5,
    reputation_bonus=50.0,
    personality_bonus=(40, 10, 20),  #loy, emp, soc
    ideal_for=(80, 50, 80),
    shifts=3,
    vacation=0.33,
    portrait="hydroponic",
    frequency=0.1,
    )
RESEARCHER = Role(
    'researcher',
    'Researcher',
    age_raise=10,
    reputation_bonus=100,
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
    age_raise=-2,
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
    age_raise=0,
    reputation_bonus=-5,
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
    reputation_bonus=-0.8,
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
    reputation_bonus=5,
    personality_bonus=(0, 10, 5),  #loy, emp, soc
    ideal_for=(60, 50, 60),
    shifts=2,
    shift_starts=(8, 14),  # 8:00 to 16:00 and 14:00 to 22:00: they overlap, and the night has no teacher
    vacation=0.33,  # a team is its two teachers and one substitute, who is never needed by both at once
    portrait="hydroponic",
    frequency=20,
    )

# Leaders are always available but work when they please.
CHIEF_CAPTAIN = Role(
    'chief_captain',
    'Captain',
    age_raise=10,
    reputation_bonus=50,
    personality_bonus=(10, 0, 5),  #loy, emp, soc
    ideal_for=(65, 45, 60),
    shifts=1,
    vacation=0.0,
    frequency=0.2,
    )
CHIEF_KOMISAR = Role(
    'chief_komisar',
        'Chief Komisar',
    age_raise=5,
    reputation_bonus=60.0,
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
    reputation_bonus=100.0,
    personality_bonus=(10, 0, 5),  #loy, emp, soc
    ideal_for=(70, 50, 60),
    shifts=1,
    vacation=0.0,
    frequency=0.01,
    )
RINGMASTER = Role(
    'ringmaster',
    'Ringmaster',
    age_raise=10,
    reputation_bonus=2000.0,
    personality_bonus=(20, 10, 20),  #loy, emp, soc
    ideal_for=(90, 40, 65),
    shifts=1,
    vacation=0.0,
    portrait="hydroponic",
    frequency=0.001,
    )

# What a person who is not hired is: a minor (see Person.contact). A frequency of 0, they are never drawn, and no
# settlement has them as staff. Their portraits are the ones for their age (child: street, teen: hydroponic). Their
# title comes from their reputation: Dependent under 16, Student from then to 19.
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

# The roles an adult may have, drawn by their frequencies.
WORKING_ROLES: tuple[Role, ...] = (
    BUILDER, BUREAUCRAT, COM_OFFICER, DOCKMASTER, ENGINEER, FARMER, GUNNER, JANITOR, RESEARCHER, SECURITY, SMITH,
    STEVEDORE, COORDINATOR, CHIEF_KOMISAR, CHIEF_CAPTAIN, RINGMASTER,
)
