"""The figures behind a haven's growth from one size to the next (the plan that uses them is in
common/design/population.md). Run from the project root:

    python -m tools.haven_growth history 8            how long the history takes from size 8 to 9
    python -m tools.haven_growth teams 8 [--runs 3]   the teams a haven of size 8 needs for the people of size 9
    python -m tools.haven_growth check 8 [--years 11] the haven as the game now grows it, size 8 held that long

Nothing here simulates: the history and the staffing are the game's own, with their caches off.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from datetime import datetime
from typing import Any, List

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import main as game_main  # noqa: E402,F401  (first: it loads the packages in the order the game does)
from tools.population_model import full  # noqa: E402
from universe.artifacts.settlements.outpost import Outpost  # noqa: E402
from universe.society.people.household import years  # noqa: E402
from universe.society.politics import expansion_history  # noqa: E402

HISTORY_GALAXIES = (4, 5, 987654)
HISTORY_END = datetime(800, 1, 1)  # run this far, so that the slow ones are seen to arrive
COUNTED_UNTIL = datetime(750, 1, 1)  # only the settlements of the size by then, for the same reason
EARLIER_GAP = 4  # years a test haven holds each size before the one measured


def history(size: int) -> None:
    """The time the history takes from `size` to the next one, over the outposts of some galaxies."""
    expansion_history._read_cache = lambda galaxy_seed, horizon: None
    expansion_history.ExpansionHistory._write_cache = lambda self: None
    everything: List[float] = []
    for seed in HISTORY_GALAXIES:
        run = expansion_history.ExpansionHistory(seed, HISTORY_END)
        gaps = [(dates[size] - dates[size - 1]).days / 365.2425
                for system in run.all_settled if system.chain != 'sol'
                for dates in system.settlements[1:] if len(dates) > size and dates[size - 1] < COUNTED_UNTIL]
        everything += gaps
        print(f"galaxy {seed}: {len(gaps)} outposts, mean {statistics.mean(gaps):.1f} years")
    low, median, high = statistics.quantiles(everything, n=4)
    print(f"size {size} to {size + 1}: mean {statistics.mean(everything):.1f} years, median {median:.1f}, "
          f"half between {low:.1f} and {high:.1f}")


def _haven(size: int, number: int, held: float) -> tuple[Any, List[datetime]]:
    """A haven made here, which holds `size` for `held` years, and the dates at which it reaches each size."""
    planet = full._world()
    dates: List[datetime] = [full.FIRST_ENLARGEMENT + years(EARLIER_GAP * n) for n in range(size)]
    dates.append(dates[-1] + years(held))
    return Outpost(planet, full.FIRST_NUMBER + number, None, dates), dates


def teams(size: int, runs: int) -> None:
    """The teams that bring a haven of `size` to the mean people of the next size, all opened on reaching it."""
    next_size = size + 1
    Outpost.TEAMS_A_MONTH = {**Outpost.TEAMS_A_MONTH, size: 0}
    Outpost.POPULATION_SPREAD = {**Outpost.POPULATION_SPREAD, next_size: 0.0}
    needed: List[int] = []
    for number in range(runs):
        settlement, dates = _haven(size, number, 1)
        staffing = settlement.staffing
        started = time.perf_counter()
        staffing.advance(dates[-1] - years(1 / 365))
        before_draws, before_people = staffing._draws, staffing._population(dates[-1])
        staffing.advance(dates[-1])
        needed.append(staffing._draws - before_draws)
        people = staffing._population(dates[-1])
        print(f"run {number}: {before_people} -> {people} people with {needed[-1]} teams "
              f"({(people - before_people) / needed[-1]:.1f} a team), replay {time.perf_counter() - started:.0f} s")
    print(f"mean {statistics.mean(needed):.0f} teams for {Outpost.POPULATION_ON_REACHING[next_size]} people; "
          f"divide by the months of `history {size}` for TEAMS_A_MONTH[{size}]")


def check(size: int, held: float, runs: int) -> None:
    """The haven as the game grows it, with its own targets and monthly teams."""
    for number in range(runs):
        settlement, dates = _haven(size, number, held)
        staffing = settlement.staffing
        started = time.perf_counter()
        staffing.advance(dates[-1] - years(1 / 365))
        before = staffing._population(dates[-1])
        staffing.advance(dates[-1])
        print(f"run {number}: target {settlement.population_on_reaching(size + 1)}, just before size {size + 1} "
              f"{before} people, after {staffing._population(dates[-1])}, replay {time.perf_counter() - started:.0f} s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('mode', choices=('history', 'teams', 'check'))
    parser.add_argument('size', type=int)
    parser.add_argument('--runs', type=int, default=3)
    parser.add_argument('--years', type=float, default=11.0)
    arguments = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    if arguments.mode == 'history':
        history(arguments.size)
    elif arguments.mode == 'teams':
        teams(arguments.size, arguments.runs)
    else:
        check(arguments.size, arguments.years, arguments.runs)


if __name__ == '__main__':
    main()
