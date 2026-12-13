"""A prototype of a societal template (temp/ideas/megapolis_generation_plan.md): one quarter run with the game's own
staffing and residents code from the cut-off to the end, to measure its growth and its migration before anything is
built on them. Run from the project root:

    python -m tools.societal_template [--rate 2.2] [--start 2500] [--seed 0]

The quarter is a haven made here (no history), whose families come at the cut-off, with teams for `--start` people at
once; from then the teams it opens follow its population, `--rate` of them a year for each 1,000 people. The focus has
faded: the roles are drawn by their frequency alone. The game's code is not changed: the rules are a subclass of
Outpost, here.
"""

from __future__ import annotations

import argparse
import collections
import os
import sys
import time
from datetime import datetime
from typing import List, Optional

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import main as game_main  # noqa: E402,F401  (first: it loads the packages in the order the game does)
from tools.population_model import full  # noqa: E402
from universe.artifacts.settlements.outpost import Outpost  # noqa: E402
from universe.society.people.household import years  # noqa: E402
from universe.society.people.residents import COMING_OF_AGE, UNEMPLOYED_UNTIL  # noqa: E402

CUT_OFF = datetime(660, 1, 2)  # the families come: the template's first day
END = datetime(760, 1, 1)
EARLIER_GAP = 4  # years between the sizes of the outpost before, which only staff it
REPORT_EVERY = 5  # years


class TemplateQuarter(Outpost):
    """A haven whose teams open as a template's would: all the first ones at once, then as its people grow."""
    RATE = 2.2  # teams a year for each 1,000 people
    UNIVERSITY_FROM_SIZE = Outpost.HAVEN_FROM_SIZE  # a city has one: its students stay
    FOCUS_WEIGHTS = {}  # a big settlement is "just another city": the roles by their frequency alone
    POPULATION_ON_REACHING = {Outpost.HAVEN_FROM_SIZE: 2500}
    COVERS_UNEMPLOYMENT_FROM_SIZE = None  # it has its own rule: RATE
    DRAWN_TEAMS_ON_REACHING = {}
    owed: float = 0.0  # the part of a team not opened yet

    def drawn_teams_on(self, size: int, when: datetime) -> int:
        self.owed += self.RATE / 1000 * self.staffing._population(when) / 12
        teams: int = int(self.owed)
        self.owed -= teams
        return teams

    def drawn_teams_ceiling(self, size: int) -> Optional[int]:
        return None


def run(seed: int) -> None:
    planet = full._world()
    dates: List[datetime] = [CUT_OFF - years(EARLIER_GAP * (Outpost.HAVEN_FROM_SIZE - 1 - n))
                             for n in range(Outpost.HAVEN_FROM_SIZE)]
    quarter = TemplateQuarter(planet, full.FIRST_NUMBER + seed, None, dates)
    staffing = quarter.staffing
    residents = staffing.residents
    started = time.perf_counter()
    staffing.advance(CUT_OFF)
    print(f"template prototype, seed {seed}: start {TemplateQuarter.POPULATION_ON_REACHING[Outpost.HAVEN_FROM_SIZE]}, "
          f"{TemplateQuarter.RATE} teams a year for each 1,000 people")
    print("  year  people  working  jobless  share   in/yr  out/yr  net %/yr  births/yr  deaths/yr  replay s")
    seen = [len(residents.history), len(residents.returns), len(residents.departures), len(residents.deaths),
            len(residents.chronicle)]
    previous: int = staffing._population(CUT_OFF)
    year: int = CUT_OFF.year
    while datetime(year + REPORT_EVERY, 1, 2) <= END + years(1):
        year += REPORT_EVERY
        when = datetime(year, 1, 2)
        staffing.advance(when)
        people = staffing._population(when)
        moved_in = sum(kind == 'moved in' for _, kind, _, _ in residents.history[seen[0]:])
        came = (moved_in + len(residents.returns) - seen[1]) / REPORT_EVERY
        went = (len(residents.departures) - seen[2]) / REPORT_EVERY
        births = sum(kind == 'birth' for _, kind, _, _ in residents.chronicle[seen[4]:]) / REPORT_EVERY
        deaths = (len(residents.deaths) - seen[3]) / REPORT_EVERY
        mean = (people + previous) / 2
        working = sum(1 for resident in residents.here.values()
                      if resident.person is not None and resident.person.retirement_at > when)
        jobless = len(residents.jobless(when))
        working_age = sum(1 for resident in residents.here.values()
                          if COMING_OF_AGE <= resident.life.age_at(when) < UNEMPLOYED_UNTIL)
        print(f"  {year}  {people:6d}  {working:7d}  {jobless:7d}  {jobless / max(1, working_age):5.1%}  "
              f"{came:6.1f}  {went:6.1f}  {100 * (came - went) / mean:8.2f}  {births:9.1f}  {deaths:9.1f}  "
              f"{time.perf_counter() - started:8.0f}")
        seen = [len(residents.history), len(residents.returns), len(residents.departures), len(residents.deaths),
                len(residents.chronicle)]
        previous = people
    reasons = collections.Counter(why for _, _, why in residents.departures)
    print("  left, by reason, over the run: " + ", ".join(f"{why} {count}" for why, count in reasons.most_common()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rate', type=float, default=TemplateQuarter.RATE)
    parser.add_argument('--start', type=int, default=TemplateQuarter.POPULATION_ON_REACHING[Outpost.HAVEN_FROM_SIZE])
    parser.add_argument('--seed', type=int, default=0)
    arguments = parser.parse_args()
    TemplateQuarter.RATE = arguments.rate
    TemplateQuarter.POPULATION_ON_REACHING = {Outpost.HAVEN_FROM_SIZE: arguments.start}
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    run(arguments.seed)


if __name__ == '__main__':
    main()
