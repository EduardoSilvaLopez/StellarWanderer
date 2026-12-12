"""Gives the people of a sector the roles their settlement leans to (temp/ideas/megapolis_generation_plan.md). A
template draws roles by frequency alone, the same in every sector, while a haven's focus fades too fast to matter beyond
its core. So the role of each job in the record is relabelled when it is read, within a group of roles that need the
same schooling, by the weights the settlement already gives its roles. The janitors, builders and teachers (the
schools need them for the children) stay as drawn, and so does everything with a count the game relies on (leaders,
lieutenants): they are in no group.

A sector has no Major and no Chief Komisar of its own (the municipality has one Major, the core the Chief Komisar), so
the ones the template elected are demoted: a Major to a bureaucrat, a Chief Komisar to a komisar of the sector's own
Komisariat.
"""

from __future__ import annotations

import random
from typing import Callable

from universe.society.people.role import (BUREAUCRAT, CHIEF_KOMISAR, COM_OFFICER, ENGINEER, FARMER, KOMISAR, MAJOR,
                                          RESEARCHER, SECURITY, SMITH, STEVEDORE, Role)

DEMOTED: dict[Role, Role] = {MAJOR: BUREAUCRAT, CHIEF_KOMISAR: KOMISAR}  # the template's leaders, in a sector

# Roles that can replace one another: those with a degree, and those without.
GROUPS: tuple[tuple[Role, ...], ...] = (
    (BUREAUCRAT, ENGINEER, RESEARCHER),
    (COM_OFFICER, FARMER, SECURITY, SMITH, STEVEDORE),
)


def mapped_role(role: Role, weight_of: Callable[[Role], float], seed: int, age: float) -> Role:
    """The role a job of `role` has in a settlement that weighs its roles by `weight_of`, for a person of `age` when
    they took it: drawn from the group of `role` by those weights, among the roles that would have hired them. The same
    `seed` gives the same role. A group the settlement does not lean on keeps what the template drew."""
    if role in DEMOTED:
        return DEMOTED[role]
    for group in GROUPS:
        if role in group:
            break
    else:
        return role
    if all(weight_of(each) == each.frequency for each in group):
        return role
    candidates = [each for each in group if each is role or each.hiring_ages[0] <= age]
    return random.Random(seed).choices(candidates, weights=[weight_of(each) for each in candidates])[0]
