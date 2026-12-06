"""The "full" mode: a haven of the game's own code, year by year from the day its staff's families move in.

Nothing is taken from the game's history: the settlement is made here, with enlargement dates of its own, and is of
size 6 until the day it reaches size 7. Until then it has only its teams, staffed, with no households of more than one
person. On that day the families come (the first row of the report is the day before: the staff alone), and the
settlement runs from then on under the game's own staffing and residents code: jobs, students who leave and come back,
newcomers, quits, the elections, the teams it opens. Nothing is simulated here, only measured. Each run has a seed of its
own, which gives it other people.

Needs a started game (for the planet it stands on); the staff cache is off, or it would hide the replay.
"""

from __future__ import annotations

import collections
from datetime import datetime, timedelta
from typing import Any, Callable, List, Optional

import game_environment as gem
import main as game_main
from tools.population_model import model
from universe.artifacts.settlements.outpost import Outpost
from universe.society.people import staffing_cache
from universe.society.people.household import years
from universe.society.people.residents import COMING_OF_AGE, UNEMPLOYED_UNTIL
from universe.society.people.role import STUDENT_AGE_MAX

SIZE = 7  # the size at which the families come
# Any dates will do, since only the spans count: the enlargements one every ENLARGEMENT_GAP years from the day the
# replay of the staff begins (staffing.STAFFING_START), the last one being the arrival of the families.
FIRST_ENLARGEMENT = datetime(620, 1, 2)
ENLARGEMENT_GAP = 4  # years
FIRST_NUMBER = 1_000_000  # the number of the settlement of seed 0: far from the history's own
GALAXY_SEED = 1  # the game started for its planet
_planet: Any = None


class FullRun(model.IslandRun):
    """What one run measured: the isolated run's records (residents, births, deaths, adults in a couple, ages) and the
    rest of what the game's settlement has, each a record a year, the first of the day the families have come."""

    def __init__(self, seed: int) -> None:
        super().__init__(seed)
        self.before: int = 0  # the staff the day before the families come, who are alone
        self.working: List[int] = []
        self.unemployed: List[int] = []
        self.children: List[int] = []
        self.retired: List[int] = []
        self.left: List[collections.Counter[str]] = []  # during each year, by reason
        self.returned: List[int] = []
        self.newcomers: List[int] = []
        self.movements = {'immigrants': [], 'emigrants': []}  # the people who come (households of newcomers and returners)
        # and go (every departure, children with their progenitor included), each year: the chart draws them


def _world() -> Any:
    """The planet to stand on, from a game started once with the staff cache off."""
    global _planet
    if _planet is None:
        staffing_cache.load = lambda settlement, until: None
        staffing_cache.store = lambda settlement, snapshot: None
        game_main.start_game('new', GALAXY_SEED)
        world = gem.current_environment.fixed_world
        _planet = world.parent_planet if world.parent_planet is not None else world
    return _planet


def run_full(seed: int, span: int, progress: Optional[Callable[[int, int], None]] = None,
             house: bool = True) -> FullRun:
    """One run, `span` years from the day the families come. `progress` is told each year done and the residents.
    Without a collective house the Community's children are relatives elsewhere."""
    planet = _world()
    dates: List[datetime] = [FIRST_ENLARGEMENT + years(ENLARGEMENT_GAP * n) for n in range(SIZE)]
    start: datetime = dates[-1]
    kept = Outpost.COLLECTIVE_HOUSE_FROM_SIZE
    if not house:
        Outpost.COLLECTIVE_HOUSE_FROM_SIZE = None
    try:
        staffing = Outpost(planet, FIRST_NUMBER + seed, None, dates).staffing
        residents = staffing.residents
        result = FullRun(seed)
        before: datetime = start - timedelta(days=1)
        staffing.advance(before)
        result.before = len(staffing.everyone) - len(staffing._gone)  # the staff alone: they are no residents yet
        staffing.advance(start)  # the families come
        seen = [len(residents.chronicle), len(residents.deaths), len(residents.departures), len(residents.returns),
                len(residents.history)]
        newcomers: int = staffing._newcomers
        _record_state(result, staffing, start)
        for year in range(1, span + 1):
            when: datetime = start + years(year)
            staffing.advance(when)
            result.births.append(sum(kind == 'birth' and people[0] in residents.by_seed
                                     for _, kind, people, _ in residents.chronicle[seen[0]:]))
            result.deaths.append(len(residents.deaths) - seen[1])
            result.left.append(collections.Counter(why for _, _, why in residents.departures[seen[2]:]))
            result.returned.append(len(residents.returns) - seen[3])
            result.newcomers.append(staffing._newcomers - newcomers)
            result.movements['immigrants'].append(
                sum(kind == 'moved in' for _, kind, _, _ in residents.history[seen[4]:]) + result.returned[-1])
            result.movements['emigrants'].append(sum(result.left[-1].values()))
            seen = [len(residents.chronicle), len(residents.deaths), len(residents.departures), len(residents.returns),
                    len(residents.history)]
            newcomers = staffing._newcomers
            _record_state(result, staffing, when)
            if progress is not None:
                progress(year, result.sizes[-1])
            if year in model.SNAPSHOT_YEARS:
                result.snapshots[year] = [resident.life.age_at(when) for resident in _alive(staffing, when)]
        return result
    finally:
        Outpost.COLLECTIVE_HOUSE_FROM_SIZE = kept


def _alive(staffing: Any, when: datetime) -> List[Any]:
    return [resident for resident in staffing.residents.by_seed.values()
            if not resident.gone and resident.life.dob <= when]


def _record_state(result: FullRun, staffing: Any, when: datetime) -> None:
    """The residents now: how many, what they do, how many adults are in a couple."""
    alive = _alive(staffing, when)
    ages = [resident.life.age_at(when) for resident in alive]
    adults = [resident for resident, age in zip(alive, ages) if age >= STUDENT_AGE_MAX]
    result.sizes.append(len(alive))
    result.working.append(sum(resident.person is not None and resident.person.retirement_at > when
                              for resident in alive))
    result.unemployed.append(len(staffing.residents.jobless(when)))
    result.children.append(sum(age < COMING_OF_AGE for age in ages))
    result.retired.append(sum(age >= UNEMPLOYED_UNTIL for age in ages))
    result.coupled.append(sum(resident.couple is not None for resident in adults) / max(1, len(adults)))


def header(span: int, runs: int, house: bool) -> str:
    changed = [f"{name} {getattr(module, name)!r} (game {model.GAME_VALUES[name]!r})" for module, name in model.TUNABLE
               if getattr(module, name) != model.GAME_VALUES[name]]
    return (f"a haven of the game's own code (jobs, students, newcomers, everything), from the day the families of "
            f"its staff come at size {SIZE}, {span} years, {runs} runs, "
            f"{'with' if house else 'without'} a collective house; "
            + (f"changed: {', '.join(changed)}" if changed else "the game's constants"))


def report_full(run: FullRun) -> str:
    lines: List[str] = [f"seed {run.seed}"]
    lines.append("  year  residents  working  unemployed  under 16  retired  births/1000  deaths/1000  left/yr  "
                 "back/yr  newcomers/yr  in a couple")
    lines.append(f"  the day before the families come: {run.before} people, the staff alone")
    sizes, working, unemployed, children, retired, coupled = (
        run.sizes, run.working, run.unemployed, run.children, run.retired, run.coupled)
    last = len(run.births)
    for year in list(range(0, last + 1, model.REPORT_EVERY)) + ([last] if last % model.REPORT_EVERY else []):
        if year == 0:
            lines.append(f"  {0:4d}  {sizes[0]:9d}  {working[0]:7d}  {unemployed[0]:10d}  {children[0]:8d}  "
                         f"{retired[0]:7d}  (the families have come)")
            continue
        start = max(0, year - model.REPORT_EVERY) if year % model.REPORT_EVERY == 0 \
            else year - year % model.REPORT_EVERY
        span = year - start
        mean_size = sum(sizes[start:year]) / span
        left = sum(sum(count.values()) for count in run.left[start:year]) / span
        lines.append(f"  {year:4d}  {sizes[year]:9d}  {working[year]:7d}  {unemployed[year]:10d}  "
                     f"{children[year]:8d}  {retired[year]:7d}  "
                     f"{1000 * sum(run.births[start:year]) / span / mean_size:11.1f}  "
                     f"{1000 * sum(run.deaths[start:year]) / span / mean_size:11.1f}  {left:7.1f}  "
                     f"{sum(run.returned[start:year]) / span:7.1f}  {sum(run.newcomers[start:year]) / span:12.1f}  "
                     f"{100 * coupled[year]:10.0f}%")
    reasons: collections.Counter[str] = collections.Counter()
    for count in run.left:
        reasons.update(count)
    if run.left:
        lines.append("  left a year, by reason: " + ", ".join(
            f"{why} {total / len(run.left):.2f}" for why, total in reasons.most_common()))
    lines.extend(model.age_lines(run))
    return '\n'.join(lines)


def full(seed: int, span: int, runs: int, chart: str, house: bool = True) -> None:
    print(header(span, runs, house))
    results: List[FullRun] = []
    for index in range(runs):
        result = run_full(seed + index, span, house=house)
        print('\n' + report_full(result))
        results.append(result)
    model.chart_isolated(results, 0, chart)
    print(f"\nchart: {chart}")
