"""How long the history holds a haven at a size (for common/design/population.md and the plan of the sizes). Run from
the project root:

    python -m tools.haven_growth 8    how long the history takes from size 8 to 9

Nothing here simulates: the history is the game's own, with its caches off.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
from datetime import datetime
from typing import List

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import main as game_main  # noqa: E402,F401  (first: it loads the packages in the order the game does)
from universe.society.politics import expansion_history  # noqa: E402

HISTORY_GALAXIES = (4, 5, 987654)
HISTORY_END = datetime(800, 1, 1)  # run this far, so that the slow ones are seen to arrive
COUNTED_UNTIL = datetime(750, 1, 1)  # only the settlements of the size by then, for the same reason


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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('size', type=int)
    arguments = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    history(arguments.size)


if __name__ == '__main__':
    main()
