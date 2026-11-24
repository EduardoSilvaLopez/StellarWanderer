"""What the chart shows: the universe of one galaxy seed at one date, as rows that open into rows. The systems come from
the expansion history alone; their worlds and settlements, which only exist once the game generates a system, from
systems built only to be read (Galaxy.preview_system). No window here: window.py shows the rows."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Iterable, Optional
from unittest import mock

import game_environment as gem
from common.paths import data_path
from universe.society.people import knowledge
from universe.society.politics import political_entity
from universe.society.politics.expansion_history import ExpansionHistory, SystemHistory

if TYPE_CHECKING:
    from universe.artifacts.settlements.settlement import Settlement
    from universe.bodies.world import World
    from universe.structure.stellar_system import StellarSystem

# The classes of settlement by size: (name, plural, smallest size, largest size). The portal base is none of them.
SIZE_CLASSES: tuple[tuple[str, str, int, float], ...] = (
    ("Megapolis", "Megapolis", 25, math.inf),
    ("Metropolis", "Metropolis", 19, 24),
    ("City", "Cities", 13, 18),
    ("Haven", "Havens", 7, 12),
    ("Outpost", "Outposts", 1, 6),
)


@dataclass(frozen=True)
class Column:
    key: str
    heading: str
    width: int
    numeric: bool


COLUMNS: tuple[Column, ...] = (
    Column('path', "Path", 130, False),
    Column('kind', "Kind", 80, False),
    Column('focus', "Focus", 130, False),
    Column('founded', "Founded", 85, False),
    Column('systems', "Systems", 60, True),
    Column('settlements', "Settlements", 80, True),
    Column('size', "Size", 60, True),
    Column('biggest_system', "Biggest system", 95, True),
    Column('biggest', "Biggest settlement", 115, True),
    Column('base', "Base", 45, True),
    Column('class', "Class", 80, False),
) + tuple(Column(plural, plural, 75, True) for _, plural, _, _ in SIZE_CLASSES)


@dataclass
class Row:
    """A line of the tree: its name, its cells by column key (raw values), and, if it opens, what is under it."""
    name: str
    cells: dict[str, Any]
    children: Optional[Callable[[], list[Row]]] = None


def size_class(size: int) -> str:
    return next((name for name, _, low, high in SIZE_CLASSES if low <= size <= high), "")


def class_counts(sizes: Iterable[int]) -> dict[str, int]:
    counts: dict[str, int] = {plural: 0 for _, plural, _, _ in SIZE_CLASSES}
    for size in sizes:
        for _, plural, low, high in SIZE_CLASSES:
            if low <= size <= high:
                counts[plural] += 1
    return counts


def day(when: datetime) -> str:
    return when.date().isoformat()


def known_seeds() -> list[int]:
    """The seeds the game has a folder for (saves, logs, cache), smallest first."""
    seeds: set[int] = set()
    for folder in ('Savefiles', 'Logs', 'Cache'):
        path: str = data_path(folder)
        if os.path.isdir(path):
            seeds.update(int(name) for name in os.listdir(path) if name.isdigit())
    return sorted(seeds)


def default_seed() -> int:
    """The seed of the newest save folder, else 4."""
    path: str = data_path('Savefiles')
    folders: list[str] = [name for name in os.listdir(path) if name.isdigit()] if os.path.isdir(path) else []
    if not folders:
        return 4
    return int(max(folders, key=lambda name: os.path.getmtime(os.path.join(path, name))))


class Chart:
    """The galaxy of `seed` at `date`. Nothing is written: the only file the game keeps for it is the history's cache."""

    def __init__(self, seed: int, date: datetime) -> None:
        self.seed: int = seed
        self.date: datetime = date
        knowledge.current_knowledge = knowledge.Knowledge()
        # The environment is the game's own (a system reads the game date from it); it would also write the history's
        # results beside the game's logs, which a chart must not.
        with mock.patch.object(ExpansionHistory, 'write_results', lambda self, path: None):
            gem.current_environment = gem.GameEnvironment(seed, date, None, None)
        self.history: ExpansionHistory = gem.current_environment.galaxy.history
        self._previews: dict[tuple[int, int, int], StellarSystem] = {}

    # region Entities and systems
    def entity_rows(self) -> list[Row]:
        by_entity: dict[str, list[SystemHistory]] = {name: [] for name in political_entity.ENTITIES}
        for system in self.history.all_systems:
            by_entity[system.entity.name].append(system)
        return [self._entity_row(name, systems) for name, systems in by_entity.items()]

    def _entity_row(self, name: str, systems: list[SystemHistory]) -> Row:
        sizes: list[list[int]] = [system.settlement_sizes_at(self.date) for system in systems]
        others: list[int] = [size for each in sizes for size in each[1:]]
        cells: dict[str, Any] = {
            'systems': len(systems),
            'settlements': sum(len(each) for each in sizes),
            'size': sum(sum(each) for each in sizes),
            'biggest_system': max((sum(each) for each in sizes), default=None),
            'biggest': max(others, default=None),
        }
        cells.update(class_counts(others))
        return Row(name, cells, lambda: [self._system_row(system) for system in systems])

    def _system_row(self, system: SystemHistory) -> Row:
        sizes: list[int] = system.settlement_sizes_at(self.date)
        cells: dict[str, Any] = {
            'path': system.chain,
            'founded': day(system.founded_at),
            'settlements': len(sizes),
            'size': sum(sizes),
            'biggest': max(sizes[1:], default=None),
            'base': sizes[0],
        }
        cells.update(class_counts(sizes[1:]))
        return Row(system.star.name, cells, lambda: self._world_rows(system))
    # endregion

    # region Worlds and settlements
    def _preview(self, system: SystemHistory) -> StellarSystem:
        built: Optional[StellarSystem] = self._previews.get(system.cell)
        if built is None:
            built = gem.current_environment.galaxy.preview_system(system.star)
            self._previews[system.cell] = built
        return built

    def _world_rows(self, system: SystemHistory) -> list[Row]:
        """What is under a system: its portal base, then the worlds that have settlements (a planet before its moons),
        then, if the history founded outposts that the system has no rocky world for, a line for them."""
        built: StellarSystem = self._preview(system)
        rows: list[Row] = []
        base = built.portal_base
        if base is not None:
            size: int = self._size_of(base.enlargement_dates)
            rows.append(Row("Portal base", {'kind': "Portal base", 'settlements': 1, 'size': size, 'biggest': size},
                            lambda: [self._settlement_row(base, "Portal base")]))
        placed: int = 0
        for orbit in built.orbits:
            for planet in orbit.planets:
                moons: list[Row] = [row for moon in planet.moons for row in self._world_row(moon, "Moon", [])]
                rows.extend(self._world_row(planet, "Planet", moons))
                placed += sum(len(self._outposts_of(world)) for world in [planet, *planet.moons])
        missing: int = system.settlements_at(self.date) - 1 - placed
        if missing > 0:
            rows.append(Row("(no rocky world)", {'kind': "Not placed", 'settlements': missing}))
        return rows

    def _world_row(self, world: World, kind: str, moons: list[Row]) -> list[Row]:
        """The row of a world, as a list: empty unless the world or one of its `moons` has settlements."""
        outposts: list[Settlement] = self._outposts_of(world)
        if not outposts and not moons:
            return []
        sizes: list[int] = [self._size_of(outpost.enlargement_dates) for outpost in outposts]
        cells: dict[str, Any] = {
            'kind': kind,
            'settlements': len(sizes) + sum(moon.cells['settlements'] for moon in moons),
            'size': sum(sizes) + sum(moon.cells['size'] for moon in moons),
            'biggest': max(sizes + [moon.cells['biggest'] for moon in moons], default=None),
        }
        cells.update(class_counts(sizes))
        for moon in moons:
            for _, plural, _, _ in SIZE_CLASSES:
                cells[plural] += moon.cells[plural]
        return [Row(world.name, cells,
                    lambda: [self._settlement_row(outpost, "Outpost") for outpost in outposts] + moons)]

    @staticmethod
    def _outposts_of(world: World) -> list[Settlement]:
        return list(getattr(world, 'outposts', {}).values())

    def _size_of(self, enlargement_dates: Iterable[datetime]) -> int:
        return sum(1 for enlarged in enlargement_dates if enlarged <= self.date)

    def _settlement_row(self, settlement: Settlement, kind: str) -> Row:
        size: int = self._size_of(settlement.enlargement_dates)
        return Row(settlement.name, {
            'kind': kind,
            'focus': settlement.focus.label,
            'founded': day(settlement.founded_at),
            'size': size,
            'class': size_class(size) if kind != "Portal base" else "",
        })
    # endregion
