"""The expansion of mankind from Sol: which star each settled system is, when and by which system it was settled,
and its settlements with their enlargements.

The history is a pure function of the galaxy seed and of the date it runs to, which is never earlier than HORIZON, so
the galaxy makes it again whenever it is made (a new game, a load) and nothing of it is saved. Running it to a later
date only adds what comes after the earlier run, so a run to a later date gives the same systems up to the earlier
one. `simulation_script.py` runs it without the game.

The run (ExpansionHistory._run). Sol is the yellow star nearest to SOL_REFERENCE_POSITION, and it is settled first.
Every settled system has one pending action, which is the next thing it does: settle a new star, enlarge one of its
settlements, or found a new settlement. Each action is dated when it is done. The actions of all systems are taken in
date order, from one queue, so a star goes to whoever reaches it first, and the result never depends on the order in
which the code visits the systems. An action dated at or after the horizon is not taken: the history ends there.

The pending action of a system is rolled from its own generator (SystemHistory.next_action). The slots of its entity's
profile decide between a new star, an enlargement and a new settlement; the time each takes is a Gaussian draw, divided
by the tech factor, which grows with time for everybody. An enlargement is of an ordinary settlement only, chosen as
the entity's growth asks (expansion_profile.Growth); a centralist entity's capital takes its share of them from any of
its systems, so its total size does not change. The portal base is not drawn: it steps up with the total size of its
system (common/design/portal_base_size.md).

A new star (settling.py). The settling system draws a candidate from the stars in reach, weighted by colour, by
direction away from Sol and by distance. If the drawn star is already settled, the settling is dropped: the action is
used up and nothing else changes. Otherwise the star is settled by the system, which takes the entity of its settling
system, except that the first system of Those-Who-Share (founded on or after 555) is the first of its entity. So is
the future capital of The Shining Throne: the next system founded on or after TST_CAPITAL_FROM, which the history marks
(`future_tst`, as everything it settles before TST_FOUNDED), and which stays United Diversity, with its profile, until
TST_FOUNDED. Then all of them become The Shining Throne at once and re-roll what they were about to do with its
profile. Nothing before TST_FOUNDED differs for the mark; `entity` is the one from TST_FOUNDED on, the only one the
game knows (it starts after).

The initial system is not chosen by the run: it is the anchor, which is the last system of Those-Who-Share founded on
or before EPOCH with at least two settlements by then (ExpansionHistory.initial_system). Its star is the galaxy's
initial star, and so the place of the start is the result of the generation.

Each event is dated at the end of its period. The first settlement of a system is its portal base, founded with the
system; the others are outposts made by StellarSystem._place_settlements.

The oldest systems of each entity are named by the entity (`oldest_systems`), oldest first; its oldest worlds and
settlements are named when they are made (oldest_places.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
import heapq
import logging
import math
import os
import pickle
import random
import zlib
from typing import TYPE_CHECKING, Dict, List, Optional

from common.paths import data_path
from universe.bodies.star import Star
from universe.society.politics.expansion_profile import CAPITAL_SHARE_FADE, Growth
from universe.society.politics import settling
from universe.structure import seeds
from universe.structure.constants import SOL_REFERENCE_POSITION
from universe.structure.fixed_stars import Cell, Position, StarField

if TYPE_CHECKING:
    from universe.society.politics.expansion_profile import ExpansionProfile
    from universe.society.politics.political_entity import PoliticalEntity

logger = logging.getLogger(__name__)

HORIZON = datetime(750, 1, 1)  # the history runs at least to here, or to the game date if that is later
SOL_FOUNDED = datetime(518, 1, 1)
TST_FOUNDED = datetime(575, 1, 1)  # the date The Shining Throne becomes an entity
TST_CAPITAL_FROM = datetime(555, 1, 1)  # from when on a system may be marked as its future capital
# Bumped whenever the run or the cache's layout changes, so an old cache is not read as the new history, and a save made
# for the old one is refused (savefile.py)
CACHE_VERSION = 6


def portal_base_size_for(total: int) -> int:
    """The size of the portal base of a system whose settlements add up to `total` (see common/design/portal_base_size.md)."""
    return 1 + int(2 * math.log10(total))


def _cache_path(galaxy_seed: int) -> str:
    return data_path('Cache', str(galaxy_seed), 'history.bin')


def _read_cache(galaxy_seed: int, horizon: datetime) -> Optional[dict]:
    """The cached run of this galaxy, if it was run at least to `horizon` (a run to a later date holds the same systems
    up to the earlier one). None when there is no usable cache: missing, unreadable, of another version or galaxy."""
    try:
        with open(_cache_path(galaxy_seed), 'rb') as file:
            data: dict = pickle.loads(zlib.decompress(file.read()))
    except (OSError, ValueError, EOFError, pickle.UnpicklingError, zlib.error):
        return None
    if data.get('version') != CACHE_VERSION or data.get('galaxy_seed') != galaxy_seed:
        return None
    if datetime.fromisoformat(data['horizon']) < horizon:
        return None
    return data


class Action(Enum):
    NEW_STAR = 0
    ENLARGEMENT = 1
    NEW_SETTLEMENT = 2


@dataclass(frozen=True)
class Pending:
    """The next action of a system: what it does, when it is done, and for an enlargement, which settlement."""
    when: datetime
    action: Action
    index: int = 0


class SystemHistory:
    """The history of one settled system: its star, when and by whom it was settled, and its settlements, in the order
    they were founded. Each settlement is the list of the dates of its enlargements, from the first, which is its
    founding. The first settlement is the portal base."""

    SECS_PER_YEAR = 365.2425 * 24 * 60 * 60
    NEW_STAR_AVG = 20 * SECS_PER_YEAR
    NEW_STAR_SIG = 5 * SECS_PER_YEAR
    UPGRADE_AVG = 3 * SECS_PER_YEAR / 12
    UPGRADE_SIG = 3 * SECS_PER_YEAR / 120
    SIZE_OF_CITY = 13

    def __init__(self, full_history: ExpansionHistory, star: Star, founded_at: datetime,
                 origin: Optional[SystemHistory], index: int) -> None:
        self.full_history: ExpansionHistory = full_history
        self.star: Star = star
        self.cell: Cell = star.cell
        self.seed: int = seeds.derive(full_history.seed, 'system', *self.cell)
        self.my_random: random.Random = random.Random(self.seed)
        self.chain: str = "sol" if origin is None else origin.chain + ">" + str(index)
        self.founded_at: datetime = founded_at
        self.cur_time: datetime = founded_at
        self.origin: Optional[SystemHistory] = origin
        self.children_count: int = 0
        self.children: List[SystemHistory] = []  # the systems it settled, in the order it settled them
        self.size: int = 0
        self.size_dates: List[datetime] = []  # when each step of size was done, from the start (see grow)
        self.settlements: List[List[datetime]] = [[founded_at]]  # the portal base is founded with the system
        self.total_size: int = 1  # what the settlements add up to, kept by the run (not by a restore)
        self.pending: Optional[Pending] = None
        self.future_tst: bool = origin is not None and origin.future_tst and founded_at < TST_FOUNDED

        import universe.society.politics.political_entity as pe
        self.entity: PoliticalEntity = pe.UNITED_DIVERSITY if origin is None else origin.entity
        if self.entity == pe.UNITED_DIVERSITY \
                and self.founded_at >= datetime(555, 1, 1) and not self.full_history.was_ths_founded:
            self.entity = pe.THOSE_WHO_SHARE
            self.full_history.was_ths_founded = True
        elif self.entity == pe.UNITED_DIVERSITY \
                and self.founded_at >= TST_CAPITAL_FROM and not self.full_history.was_tst_founded:
            self.entity = pe.THE_SHINING_THRONE
            self.future_tst = self.founded_at < TST_FOUNDED
            self.full_history.was_tst_founded = True

    def next_action(self) -> Pending:
        """Rolls the next action from the current time: an action of the entity's profile, dated when it is done. A
        future TST system rolls with United Diversity's until TST_FOUNDED, and re-rolls from then if its action falls
        after it."""
        import universe.society.politics.political_entity as pe
        if not self.future_tst or self.cur_time >= TST_FOUNDED:
            return self._roll(self.entity.expansion_profile)
        pending: Pending = self._roll(pe.UNITED_DIVERSITY.expansion_profile)
        if pending.when >= TST_FOUNDED:
            self.cur_time = TST_FOUNDED
            pending = self._roll(self.entity.expansion_profile)
        return pending

    def _roll(self, profile: ExpansionProfile) -> Pending:
        """One roll of `profile` from the current time. A new star is only rolled once the system has the size it
        needs; until then the roll is redone."""
        while True:
            tech_factor: float = self._time_tech_factor(self.cur_time, profile.tech_factor)
            # One slot per ordinary settlement: the portal base is not enlarged by the draw (see the module docstring).
            ordinary: int = len(self.settlements) - 1
            rolled: int = self.my_random.randint(
                1, profile.slots_for_new_star + ordinary + profile.slots_for_new_settlement)
            if rolled <= profile.slots_for_new_star:
                if self.size < profile.size_for_new_star:
                    continue
                cost: float = self.my_random.gauss(self.NEW_STAR_AVG, self.NEW_STAR_SIG) / tech_factor
                return Pending(self._after(cost), Action.NEW_STAR)
            cost = self.my_random.gauss(self.UPGRADE_AVG, self.UPGRADE_SIG) / tech_factor
            when: datetime = self._after(cost)
            if rolled <= profile.slots_for_new_star + ordinary:
                return Pending(when, Action.ENLARGEMENT, rolled - profile.slots_for_new_star)
            return Pending(when, Action.NEW_SETTLEMENT)

    def settlement_sizes_at(self, date: datetime) -> List[int]:
        """The size at `date` of each settlement founded by then, in the order they were founded."""
        sizes = [sum(1 for enlarged in dates if enlarged <= date) for dates in self.settlements]
        return [size for size in sizes if size > 0]

    def size_at(self, date: datetime) -> int:
        """The size at `date`: the size the system started with, plus the steps done by then."""
        return self.size - len(self.size_dates) + sum(1 for when in self.size_dates if when <= date)

    def settlements_at(self, date: datetime) -> int:
        """The number of settlements founded by `date`."""
        return sum(1 for dates in self.settlements if dates[0] <= date)

    def grow(self, when: datetime) -> None:
        """One more step of size, done at `when`."""
        self.size += 1
        self.size_dates.append(when)

    @property
    def settlement_sizes(self) -> List[int]:
        """The sizes at the game date the history was made for."""
        return self.settlement_sizes_at(self.full_history.now)

    def _after(self, cost: float) -> datetime:
        return self.cur_time + timedelta(seconds=cost)

    # Tech slowly advances for everybody.
    def _time_tech_factor(self, now: datetime, base_tech_factor: float) -> float:
        years: float = (now - datetime(518, 1, 1)).total_seconds() / SystemHistory.SECS_PER_YEAR
        return (1 + years / 100) * base_tech_factor


class ExpansionHistory:
    """Every system settled from Sol up to the horizon, with the stars of the galaxy they are in. The two flags remember
    whether the first system of Those-Who-Share and of The Shining Throne was founded: they belong to the run, which is
    in date order, so two runs of the same seed give the same history."""

    def __init__(self, galaxy_seed: int, now: datetime) -> None:
        self.galaxy_seed: int = galaxy_seed
        self.seed: int = seeds.derive(galaxy_seed, 'history')
        self.now: datetime = now
        self.horizon: datetime = max(now, HORIZON)
        self.stars: StarField = StarField(galaxy_seed)
        self.was_ths_founded: bool = False
        self.was_tst_founded: bool = False
        self.dropped_already_settled: List[datetime] = []  # when each settling was dropped, and why
        self.dropped_no_candidate: List[datetime] = []
        self.first_systems: Dict[str, SystemHistory] = {}  # by entity, for its capital; known to the run only

        cached: Optional[dict] = _read_cache(galaxy_seed, self.horizon)
        self.run_now: bool = cached is None  # not read from the cache: its results text is new (see write_results)
        if cached is None:
            self._make()
            self._write_cache()
        else:
            self._restore(cached)
        # The ones founded after `now` are not part of the history the game knows yet.
        self.all_systems: List[SystemHistory] = [system for system in self.all_settled if system.founded_at <= now]
        self._by_cell: Dict[Cell, SystemHistory] = {system.cell: system for system in self.all_systems}

    def _make(self) -> None:
        """Runs the expansion to the horizon, and names the oldest systems of each entity."""
        sol_star: Star = self.stars.nearest_of_type(SOL_REFERENCE_POSITION, Star.Type.G)
        self.sol_position: Position = sol_star.position
        sol = SystemHistory(self, sol_star, SOL_FOUNDED, None, 0)
        sol.size = 5000
        sol.settlements = [[sol.founded_at] * 100]
        sol.total_size = 100
        # Blatant lie which represents the wish for expansion in sol.
        self.settled: Dict[Cell, SystemHistory] = {sol.cell: sol}
        self._run(sol)

        self.all_settled: List[SystemHistory] = sorted(self.settled.values(), key=lambda system: system.founded_at)
        self._name_oldest_systems()

    def _restore(self, data: dict) -> None:
        """Rebuilds the systems of a cached run, as they were at its horizon: the events and the systems dated at or
        after this run's horizon are left out, so the result is the same as a run made now."""
        import universe.society.politics.political_entity as pe
        horizon: datetime = self.horizon
        self.dropped_already_settled = [when for when in map(datetime.fromisoformat, data['dropped_already_settled'])
                                        if when < horizon]
        self.dropped_no_candidate = [when for when in map(datetime.fromisoformat, data['dropped_no_candidate'])
                                     if when < horizon]
        entries: List[dict] = sorted((entry for entry in data['systems']
                                      if datetime.fromisoformat(entry['founded_at']) < horizon),
                                     key=lambda entry: datetime.fromisoformat(entry['founded_at']))
        by_cell: Dict[Cell, SystemHistory] = {}
        for entry in entries:  # oldest first, so that the origin of each system is made before it
            cell: Cell = tuple(entry['cell'])
            origin: Optional[SystemHistory] = None
            if entry['settled_by'] is not None:
                origin = by_cell[tuple(entry['settled_by'])]
            star: Optional[Star] = self.stars.star_at(cell)
            assert star is not None, f"The cached system at {cell} is not a star of galaxy {self.galaxy_seed}"
            star.name = entry['name']
            system = SystemHistory(self, star, datetime.fromisoformat(entry['founded_at']), origin, 0)
            system.entity = pe.ENTITIES[entry['entity']]
            system.chain = entry['chain']
            system.settlements = [[when for when in map(datetime.fromisoformat, dates) if when < horizon]
                                  for dates in entry['settlements']]
            system.settlements = [dates for dates in system.settlements if dates]
            system.size_dates = [when for when in map(datetime.fromisoformat, entry['size_dates']) if when < horizon]
            system.size = entry['start_size'] + len(system.size_dates)
            by_cell[cell] = system
        for entry in entries:
            system = by_cell[tuple(entry['cell'])]
            system.children = [by_cell[tuple(child)] for child in entry['children'] if tuple(child) in by_cell]
            system.children_count = len(system.children)
        self.settled = by_cell
        self.all_settled = sorted(by_cell.values(), key=lambda system: system.founded_at)
        # Set last: building the systems above may have set them.
        self.was_ths_founded = data['was_ths_founded']
        self.was_tst_founded = data['was_tst_founded']

    def _name_oldest_systems(self) -> None:
        """The oldest systems of each entity take the names it gave them by hand, oldest first. Foundation dates never
        change, and a run to a later date only adds younger systems, so a system keeps its name whatever the date."""
        named: Dict[str, int] = {}
        for system in self.all_settled:
            taken: int = named.get(system.entity.name, 0)
            if taken < len(system.entity.oldest_systems):
                system.star.name = system.entity.oldest_systems[taken]
            named[system.entity.name] = taken + 1

    def to_dict(self) -> dict:
        """The run as plain data, for its cache (see _write_cache): every system settled up to the horizon, with what
        `_restore` needs to rebuild it."""
        return {
            'version': CACHE_VERSION,
            'galaxy_seed': self.galaxy_seed,
            'horizon': self.horizon.isoformat(),
            'was_ths_founded': self.was_ths_founded,
            'was_tst_founded': self.was_tst_founded,
            'dropped_already_settled': [when.isoformat() for when in self.dropped_already_settled],
            'dropped_no_candidate': [when.isoformat() for when in self.dropped_no_candidate],
            'systems': [
                {
                    'cell': list(system.cell),
                    'name': system.star.name,
                    'founded_at': system.founded_at.isoformat(),
                    'entity': system.entity.name,
                    'chain': system.chain,
                    'settled_by': None if system.origin is None else list(system.origin.cell),
                    'children': [list(child.cell) for child in system.children],
                    'start_size': system.size - len(system.size_dates),
                    'size_dates': [when.isoformat() for when in system.size_dates],
                    'settlements': [[when.isoformat() for when in dates] for dates in system.settlements],
                }
                for system in self.all_settled
            ],
        }

    def _write_cache(self) -> None:
        """Keeps the run in data/Cache/<seed>/history.bin, where `_read_cache` finds it for the next game (a compressed
        pickle: it is read at every load, and a text file of its size is slow to read)."""
        path: str = _cache_path(self.galaxy_seed)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'wb') as file:
                file.write(zlib.compress(pickle.dumps(self.to_dict(), pickle.HIGHEST_PROTOCOL)))
        except OSError as error:
            logger.warning(f"The history of galaxy {self.galaxy_seed} is not cached: {error}")

    def system_at(self, cell: Cell) -> Optional[SystemHistory]:
        """The history of the system of a star's cell, if the star is settled as of the game date."""
        return self._by_cell.get(cell)

    def initial_system(self, epoch: datetime) -> SystemHistory:
        """The system a new game starts in: the last one of Those-Who-Share founded on or before `epoch` that has at
        least two settlements by then; a system still without them gives way to the next newest. Dates and entities do
        not depend on the date the history is run to, so the choice is the same whatever `now` is. A history without
        one is an error: a galaxy needs its initial system."""
        # local: the entities import the people, who import the galaxy
        import universe.society.politics.political_entity as pe
        candidates = [system for system in self.all_settled
                      if system.entity == pe.THOSE_WHO_SHARE and system.founded_at <= epoch]
        for system in reversed(candidates):
            if len(system.settlement_sizes_at(epoch)) >= 2:
                return system
        raise RuntimeError(f"No system of Those-Who-Share had two settlements by {epoch:%Y-%m-%d} in the history of "
                           f"galaxy {self.galaxy_seed}.")

    def _run(self, sol: SystemHistory) -> None:
        """Takes the actions of all the systems in date order until the horizon (see the module docstring)."""
        queue: List[tuple[datetime, Cell]] = []
        self._schedule(sol, queue)
        while queue:
            when, cell = heapq.heappop(queue)
            if when >= self.horizon:
                break
            system: SystemHistory = self.settled[cell]
            self._take(system, queue)
            self._schedule(system, queue)

    def _schedule(self, system: SystemHistory, queue: List[tuple[datetime, Cell]]) -> None:
        system.pending = system.next_action()
        heapq.heappush(queue, (system.pending.when, system.cell))

    def _take(self, system: SystemHistory, queue: List[tuple[datetime, Cell]]) -> None:
        """The pending action of a system, done: the time has come to it."""
        pending: Optional[Pending] = system.pending
        assert pending is not None, "a system is only queued with its next action"
        system.cur_time = pending.when
        if pending.action is Action.NEW_STAR:
            star: Optional[Star] = settling.draw_candidate(self.stars, system.star, self.sol_position,
                                                           system.my_random)
            if star is None:
                self.dropped_no_candidate.append(pending.when)
            elif star.cell in self.settled:
                self.dropped_already_settled.append(pending.when)
            else:
                child = SystemHistory(self, star, pending.when, system, system.children_count)
                system.children_count += 1
                system.children.append(child)
                self.settled[child.cell] = child
                self.first_systems.setdefault(child.entity.name, child)
                self._schedule(child, queue)
        elif pending.action is Action.ENLARGEMENT:
            enlarged, index = self._capital_instead(system) or (system, pending.index)
            enlarged.grow(pending.when)
            enlarged.settlements[index].append(pending.when)
            enlarged.total_size += 1
            self._grow_portal_base(enlarged, pending.when)
        else:
            system.grow(pending.when)
            system.settlements.append([pending.when])
            system.total_size += 1
            self._grow_portal_base(system, pending.when)

    def _capital_instead(self, system: SystemHistory) -> Optional[tuple[SystemHistory, int]]:
        """The capital's system and index, when a centralist entity's capital takes this enlargement for itself; its
        share fades as it grows, and is gone by the size where the fade reaches it."""
        profile = system.entity.expansion_profile
        if profile.growth is not Growth.CENTRALIST or (system.future_tst and system.cur_time < TST_FOUNDED):
            return None
        drawn: float = system.my_random.random()
        capital: Optional[SystemHistory] = self.first_systems.get(system.entity.name)
        if capital is None or len(capital.settlements) < 2:
            return None
        share: float = profile.capital_share * (1 - CAPITAL_SHARE_FADE * len(capital.settlements[1]))
        return (capital, 1) if drawn < share else None

    @staticmethod
    def _grow_portal_base(system: SystemHistory, when: datetime) -> None:
        """The portal base steps up each time the system's total size reaches a new portal_base_size_for value, at the
        date of the step that reaches it (see common/design/portal_base_size.md)."""
        base: List[datetime] = system.settlements[0]
        while len(base) < portal_base_size_for(system.total_size):
            system.grow(when)
            base.append(when)
            system.total_size += 1

    def write_results(self, path: str) -> None:
        """Writes the header, the dropped settlings, then the results (see results_text) to the text file `path`, unless
        it holds them already: the header has the day, and the results of a day are the same until the run changes."""
        header: str = (f"Expansion history of galaxy {self.galaxy_seed}: to {self.now:%Y-%m-%d}, run to "
                       f"{self.horizon:%Y-%m-%d}.\n")
        if not self.run_now:
            try:
                with open(path, encoding='utf-8') as file:
                    if file.readline() == header:
                        return
            except OSError:
                pass
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as file:
            file.write(header)
            file.write(self.dropped_text() + "\n" + self.results_text() + "\n")

    def dropped_text(self) -> str:
        """The settlings dropped up to the game date, and why."""
        already = sum(1 for when in self.dropped_already_settled if when <= self.now)
        none = sum(1 for when in self.dropped_no_candidate if when <= self.now)
        return (f"Settling actions dropped up to {self.now:%Y-%m-%d}: {already} because the star was already settled, "
                f"{none} because no star was in reach.")

    def results_text(self) -> str:
        """The systems of each entity, then how many each has and how many have cities, as the log shows them."""
        by_entity: Dict[str, List[SystemHistory]] = {}
        for system in self.all_systems:
            by_entity.setdefault(system.entity.name, []).append(system)

        text: str = "\n\nRESULTS:"
        for entity, systems in by_entity.items():
            big = sum(1 for system in systems if max(system.settlement_sizes) >= SystemHistory.SIZE_OF_CITY)
            text += f"\n\n{entity}: {len(systems)} systems, {big} with cities"
            for system in systems:
                largest = sorted(system.settlement_sizes, reverse=True)
                  # a copy: the list is in the order of foundation
                settlement_list: str = ''
                for i in range(0, 5):
                    if len(largest) > i:
                        settlement_list += str(largest[i]) + ', '
                if len(largest) > 5:
                    settlement_list += '...'
                text += (
                    f"\n- System '{system.chain}',"
                    f" founded {system.founded_at.strftime('%Y-%m-%d')},"
                    f" size {system.size_at(self.now)},"
                    f" {system.settlements_at(self.now)} settlements: {settlement_list}"
                    )

        text += "\n\nSUMMARY:"
        for entity, systems in by_entity.items().__reversed__():
            big = sum(1 for system in systems if max(system.settlement_sizes) >= SystemHistory.SIZE_OF_CITY)
            text += f"\n\n{entity}: {len(systems)} systems, {big} with cities."

        return text
