"""Runs ExpansionHistory on its own, without the game, as of a year: the run is cached as the game caches it
(data/Cache/<seed>/history.json), and its results are written as text to data/Logs/<seed>/history_results_<year>.txt.

Usage: python -m universe.society.politics.simulation_script [seed, default 4] [year, default 750]"""

from __future__ import annotations

from datetime import datetime
import sys

from common.game_logging import configure_logging
from common.paths import data_path
from universe.society.politics.expansion_history import ExpansionHistory, HORIZON

DEFAULT_SEED = 4


def main() -> None:
    configure_logging()
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SEED
    year = int(sys.argv[2]) if len(sys.argv) > 2 else HORIZON.year
    history = ExpansionHistory(seed, datetime(year, 1, 1))  # makes the cache of the run, if there is none that reaches
    print(f"History of galaxy {seed}: {len(history.all_systems)} systems as of {year}.")

    results_path = data_path('Logs', str(seed), f'history_results_{year}.txt')
    history.write_results(results_path)
    print(f"Results written: {results_path}.")


if __name__ == '__main__':
    main()
