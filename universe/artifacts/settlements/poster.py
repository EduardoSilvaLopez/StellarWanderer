"""Which poster an outpost shows today: one of the .jpeg images in common/resources/posters named after its entity,
`<entity name>.<title>.jpeg`, chosen by the outpost's seed and the day. Files that start otherwise (the "Alt." ones, the
prompts) are ignored. An entity with no poster has none (None): the outpost shows a plain board.

Chosen once when the outpost is prepared (Outpost.prepare), not per frame; the drawing reads the result.
"""

from __future__ import annotations
import functools
import os
import random
from typing import Optional, Tuple

from common.paths import resource_path
from universe.structure import seeds

POSTERS_FOLDER = resource_path('posters')
EXTENSION = '.jpeg'


@functools.lru_cache(maxsize=None)
def posters_of(entity_name: str) -> Tuple[str, ...]:
    """The poster files of an entity, by name."""
    if not os.path.isdir(POSTERS_FOLDER):
        return ()
    return tuple(os.path.join(POSTERS_FOLDER, name) for name in sorted(os.listdir(POSTERS_FOLDER))
                 if name.startswith(entity_name + '.') and name.lower().endswith(EXTENSION))


def choose(seed: int, entity_name: str, day: int) -> Optional[str]:
    """The poster of an outpost with `seed` on `day` (a day number), or None if its entity has no poster."""
    files = posters_of(entity_name)
    if not files:
        return None
    return random.Random(seeds.derive(seed, 'poster', day)).choice(files)
