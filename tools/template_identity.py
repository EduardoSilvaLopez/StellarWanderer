"""A prototype of the identity step of a societal template (temp/ideas/megapolis_generation_plan.md): the Persons of
one block of a sector, made from the template's compact record (tools/template_format.py) and the sector's seed. Run
from the project root, with a file made by `template_format export`:

    python -m tools.template_identity FILE [--year 40] [--block 3] [--blocks 100] [--sector-seed 12345]

A thin wrapper over the game's `universe/society/people/sector.py`, which does the work: it times the names-only list
of a block, the same people as full Persons, and prints some of them.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import timedelta
from typing import List

os.environ.setdefault('SDL_VIDEODRIVER', 'dummy')
os.environ.setdefault('SDL_AUDIODRIVER', 'dummy')

import main as game_main  # noqa: E402,F401  (first: it loads the packages in the order the game does)
from tools import societal_template  # noqa: E402
from tools.population_model import full  # noqa: E402
from universe.artifacts.settlements.outpost import Outpost  # noqa: E402
from universe.society.people.household import years  # noqa: E402
from universe.society.people.person import Person  # noqa: E402
from universe.society.people.sector import Sector  # noqa: E402
from universe.society.people.template_record import TEMPLATE_START, TemplateRecord  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('file')
    parser.add_argument('--year', type=float, default=40.0)
    parser.add_argument('--block', type=int, default=3)
    parser.add_argument('--blocks', type=int, default=100)
    parser.add_argument('--sector-seed', type=int, default=12345)
    arguments = parser.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # type: ignore[union-attr]
    gap = societal_template.EARLIER_GAP
    dates = [societal_template.CUT_OFF - years(gap * (Outpost.HAVEN_FROM_SIZE - 1 - n))
             for n in range(Outpost.HAVEN_FROM_SIZE)]
    residency = societal_template.TemplateQuarter(full._world(), full.FIRST_NUMBER, None, dates)
    started = time.perf_counter()
    sector = Sector(TemplateRecord(arguments.file), arguments.sector_seed, residency, TEMPLATE_START)
    when = TEMPLATE_START + timedelta(days=int(arguments.year * 365.25))
    prepared = time.perf_counter() - started
    listed: List[Person] = sector.block_people(when, arguments.blocks, arguments.block)
    spent = time.perf_counter() - started - prepared
    print(f"block {arguments.block} of {arguments.blocks} at year {arguments.year}: {len(listed)} listed in "
          f"{spent * 1000:.0f} ms (record read {prepared * 1000:.0f} ms before)")
    started = time.perf_counter()
    indices = sector.indices_in_block(when, arguments.blocks, arguments.block)
    people: List[Person] = [sector.person(int(index), when) for index in indices]
    print(f"the same {len(people)} as full Persons: {(time.perf_counter() - started) * 1000:.0f} ms; names equal: "
          f"{all((a.name, a.surname) == (b.name, b.surname) for a, b in zip(listed, people))}")
    for person in sorted(listed, key=lambda each: (str(each.surname), each.dob))[:14]:
        age = (when - person.dob).days / 365.25
        print(f"  {person.name} {person.surname}, {age:4.0f}, {person.role.seed_kind}, "
              f"soc {person.sociability100:.0f} emp {person.empathy100:.0f}")


if __name__ == '__main__':
    main()
