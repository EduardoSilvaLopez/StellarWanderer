"""A cache on disk of the staffing replays (staffing.py, residents.py), so that a settlement that grew for decades is
not replayed from its founding every time it is made: the state of its replay at a few dates, as plain data (seeds,
dates, role names, indices), never Person or Settlement objects, which are made again from it.

In data/Cache/<galaxy seed>/staffing/, one binary file a settlement, deletable at any time like the history's cache
(expansion_history.py). A file is valid only for the same generation, the same history of the settlement and the same
changes the pilot made to people (an arrest changes the replay from its date): the generation is a fingerprint of the
compiled modules that make the people and the settlements, and of the name lists, so any change to them makes every
file obsolete with nothing to remember.
"""

from __future__ import annotations

import hashlib
import logging
import marshal
import os
import pickle
import sys
import zlib
from datetime import datetime
from functools import cache
from typing import TYPE_CHECKING, Optional

from common.paths import data_path, resource_path

if TYPE_CHECKING:
    from universe.artifacts.settlements.settlement import Settlement

logger = logging.getLogger(__name__)

CACHE_VERSION = 1  # bumped whenever the layout of a file changes
WORTH_SECONDS = 0.1  # a replay that took longer than this is kept
KEPT = 4  # dates kept for each settlement: the latest ones
# The modules whose code decides who lives in a settlement and when.
GENERATION_MODULES = (
    'universe.society.people.person', 'universe.society.people.role', 'universe.society.people.household',
    'universe.society.people.residents', 'universe.society.people.staffing', 'universe.structure.seeds',
    'universe.artifacts.settlements.settlement', 'universe.artifacts.settlements.portal_base',
    'universe.artifacts.settlements.outpost',
)


@cache
def _fingerprint() -> str:
    """The generation of people and settlements of this program: its code and its name lists."""
    digest = hashlib.sha256(str(CACHE_VERSION).encode())
    for name in GENERATION_MODULES:
        spec = sys.modules[name].__spec__
        assert spec is not None and spec.loader is not None, "The generation modules are loaded from code"
        digest.update(marshal.dumps(spec.loader.get_code(name)))  # type: ignore[attr-defined]
    folder: str = resource_path('people')
    for file_name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, file_name), 'rb') as file:
            digest.update(file.read())
    return digest.hexdigest()


def _stamp(settlement: Settlement) -> tuple:
    """What a file must match to be used: the generation, the settlement's history and the pilot's changes to people."""
    import game_environment as gem  # local: the environment loads the galaxy, which loads the settlements
    changes = sorted((seed, tuple(map(tuple, record['status_changes'])))
                     for seed, record in gem.current_environment.persons.items() if record.get('status_changes'))
    return (_fingerprint(), tuple(settlement.enlargement_dates),
            hashlib.sha256(repr(changes).encode()).hexdigest())


def _path(settlement: Settlement) -> str:
    import game_environment as gem  # local: see _stamp
    return data_path('Cache', str(gem.current_environment.galaxy.seed), 'staffing', f'{settlement.seed}.bin')


def _read(settlement: Settlement) -> dict:
    """The snapshots of the settlement's file by their date, if it is valid; else none."""
    try:
        with open(_path(settlement), 'rb') as file:
            stamp, snapshots = pickle.loads(zlib.decompress(file.read()))
    except (OSError, ValueError, EOFError, pickle.UnpicklingError, zlib.error):
        return {}
    return snapshots if stamp == _stamp(settlement) else {}


def load(settlement: Settlement, until: datetime) -> Optional[dict]:
    """The latest snapshot of the settlement's replay that is not after `until`, None if there is none."""
    snapshots: dict = _read(settlement)
    dates = [date for date in snapshots if date <= until]
    return snapshots[max(dates)] if dates else None


def store(settlement: Settlement, until: datetime, snapshot: dict) -> None:
    """Keeps the snapshot of the replay at `until`, with the latest others of the file."""
    snapshots: dict = _read(settlement)
    snapshots[until] = snapshot
    kept = {date: snapshots[date] for date in sorted(snapshots)[-KEPT:]}
    path: str = _path(settlement)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'wb') as file:
            file.write(zlib.compress(pickle.dumps((_stamp(settlement), kept), pickle.HIGHEST_PROTOCOL)))
        os.replace(path + '.tmp', path)
    except OSError as error:
        logger.info(f"The staffing of settlement {settlement.seed} could not be cached: {error}")
