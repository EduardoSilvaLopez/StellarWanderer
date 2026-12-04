"""The propaganda billboard of an outpost: how wide it is, for the poster the outpost chose (see
universe/artifacts/settlements/poster.py). The width keeps the poster's shape at a fixed height; an outpost with no
poster has a plain grey board. It is plain Python, with no GL, so the preview in temp/ uses it too.
"""

from __future__ import annotations
import functools
from typing import Optional

import pygame

from .outpost_yard import BILLBOARD_HEIGHT as HEIGHT

GREY_ASPECT = 1.25  # width over height of the board when there is no poster


@functools.lru_cache(maxsize=None)
def aspect_of(path: str) -> float:
    """Width over height of a poster image, read once per file."""
    width, height = pygame.image.load(path).get_size()
    return width / height


def board_width(path: Optional[str]) -> float:
    """The width in metres of the board for the poster at `path` (None: the plain board)."""
    return (aspect_of(path) if path else GREY_ASPECT) * HEIGHT
