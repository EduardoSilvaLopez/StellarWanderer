from enum import Enum


class Growth(Enum):
    """Which settlement an enlargement goes to: the culture of the entity, read in the shape of its map."""
    CHAOTIC = 0  # every settlement alike: a culture of forces pushing in all directions
    CENTRALIST = 1  # as chaotic, but a share of all the entity's enlargements goes to its capital instead


CAPITAL_SHARE_FADE = 0.03  # the capital's share falls by this part of itself with each step of its size


class ExpansionProfile:
    """How an entity expands: the odds of founding a star or a settlement, the size a system needs before it founds a
    star, the speed of its technology, and how its settlements grow. The capital is the oldest settlement of the
    entity, the first outpost of its first system; `capital_share` is the part of the enlargements a centralist entity
    gives it."""

    def __init__(
            self,
            entity: str,
            slots_for_new_star: int,
            slots_for_new_settlement: int,
            size_for_new_star: int,
            tech_factor: float,
            growth: Growth = Growth.CHAOTIC,
            capital_share: float = 0.0
            ) -> None:
        self.entity = entity
        self.slots_for_new_star = slots_for_new_star
        self.slots_for_new_settlement = slots_for_new_settlement
        self.size_for_new_star = size_for_new_star
        self.tech_factor = tech_factor
        self.growth = growth
        self.capital_share = capital_share

LowTechImperialist = ExpansionProfile("The Shining Throne", 6, 10, 105, 0.8, Growth.CENTRALIST, 0.012)
TechConservative = ExpansionProfile("Those-Who-Share", 2, 4, 220, 1, Growth.CENTRALIST, 0.004)
TechOrganic = ExpansionProfile("United Diversity", 4, 6, 270, 1, Growth.CHAOTIC)
