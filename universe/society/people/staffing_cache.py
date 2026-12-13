"""A cache on disk of the staffing replay (staffing.py, residents.py), so that a settlement that grew for decades is not
replayed from its founding every time it is made: the state of its replay at one 1 January, as plain data (seeds, dates,
role names, indices), never Person or Settlement objects, which are made again from it.

In data/Cache/<galaxy seed>/staffing/, one binary file a settlement, with one snapshot: the latest 1 January the replay
has stored, so a return after years replays only what came after it. The file is of the settlement, not of a pilot, but
what the pilot changed in its people up to the snapshot's date (an arrest) is inside it: it is used only by a game whose
own changes up to that date are the same, and another game's snapshot is never overwritten by it.

A file made with another set of roles, or that the staffing cannot restore, is not used: the replay starts again from the
founding (staffing.py). Beyond that the file is trusted whatever the code is: when the generation changes, the cache is
deleted by hand (data/Cache), and a shipped version never changes its generation. Only a change in the layout of the file
bumps CACHE_VERSION.
"""

from __future__ import annotations

import hashlib
import logging
import os
import pickle
import zlib
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from common.paths import data_path
from universe.society.people.role import ROLES_BY_SEED_KIND

if TYPE_CHECKING:
    from universe.artifacts.settlements.settlement import Settlement

logger = logging.getLogger(__name__)

CACHE_VERSION = 12  # bumped whenever the layout of a file changes
WORTH_SECONDS = 0.1  # a replay that took longer than this is kept


def _changes_hash(settlement: Settlement, seeds: list, until: datetime) -> str:
    """The pilot's changes up to `until` to the people with these seeds, and to whoever else lives there (a template
    sector's people are not among the staff), in this game: what a snapshot of that date depends on besides the seed."""
    import game_environment as gem  # local: the environment loads the galaxy, which loads the settlements
    changes: list = []
    place: str = settlement.full_keys()
    residents = [seed for seed, record in gem.current_environment.persons.items() if record.get('residency') == place]
    for seed in sorted(set(seeds) | set(residents)):
        record = gem.current_environment.persons.get(seed)
        dated = tuple((when, kind) for when, kind in record.get('status_changes', ()) if
                      datetime.fromisoformat(when) <= until) if record else ()
        if dated:
            changes.append((seed, dated))
    return hashlib.sha256(repr(changes).encode()).hexdigest()


def _path(settlement: Settlement) -> str:
    import game_environment as gem  # local: see _changes_hash
    return data_path('Cache', str(gem.current_environment.galaxy.seed), 'staffing', f'{settlement.seed}.bin')


def _read(settlement: Settlement) -> Optional[dict]:
    """The file's entry if it is of this layout and this settlement's history, whatever pilot made it; else None."""
    try:
        with open(_path(settlement), 'rb') as file:
            entry = pickle.loads(zlib.decompress(file.read()))
    except (OSError, ValueError, EOFError, pickle.UnpicklingError, zlib.error):
        return None
    if (entry.get('version') != CACHE_VERSION or entry['enlargements'] != tuple(settlement.enlargement_dates)
            or entry.get('roles') != tuple(sorted(ROLES_BY_SEED_KIND))):
        return None
    return entry


def _seeds(snapshot: dict) -> list:
    return [row[0] for row in snapshot['everyone']]


def _is_mine(settlement: Settlement, entry: dict) -> bool:
    """Whether the entry was made by a game with the same changes as this one up to its date."""
    snapshot: dict = entry['snapshot']
    return entry['changes'] == _changes_hash(settlement, _seeds(snapshot), snapshot['until'])


def load(settlement: Settlement, until: datetime) -> Optional[dict]:
    """The snapshot of the settlement's replay if it is not after `until` and is of this game, else None."""
    entry: Optional[dict] = _read(settlement)
    if entry is None:
        return None
    if entry['snapshot']['until'] > until:
        reason = f"its snapshot of {entry['snapshot']['until']:%Y-%m-%d} is after {until:%Y-%m-%d}"
    elif not _is_mine(settlement, entry):
        reason = "its snapshot is of other changes by the pilot"
    else:
        return entry['snapshot']
    logger.debug(f"Staffing of settlement {settlement.seed}: the cache is not used ({reason})")
    return None


def store(settlement: Settlement, snapshot: dict) -> None:
    """Keeps the snapshot as the only one of the settlement, unless the file holds one of another game's history."""
    entry: Optional[dict] = _read(settlement)
    if entry is not None and not _is_mine(settlement, entry):
        logger.debug(f"Staffing of settlement {settlement.seed}: the snapshot of other changes by the pilot is kept")
        return
    path: str = _path(settlement)
    content: dict = {'version': CACHE_VERSION, 'enlargements': tuple(settlement.enlargement_dates),
                     'roles': tuple(sorted(ROLES_BY_SEED_KIND)),
                     'changes': _changes_hash(settlement, _seeds(snapshot), snapshot['until']), 'snapshot': snapshot}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'wb') as file:
            file.write(zlib.compress(pickle.dumps(content, pickle.HIGHEST_PROTOCOL), 1))  # fast: it is in a frame
        os.replace(path + '.tmp', path)
        logger.debug(f"Staffing of settlement {settlement.seed}: snapshot of {snapshot['until']:%Y-%m-%d} stored")
    except OSError as error:
        logger.debug(f"The staffing of settlement {settlement.seed} could not be cached: {error}")
