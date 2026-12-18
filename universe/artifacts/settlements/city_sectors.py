"""The city's sectors as places where people live: their names and built blocks, from the city's physical layout
(city_blocks.py). A sector's place in the list is its number there, and a growing city only adds to the end. A special
sector was abandoned and rebuilt as one place where nobody lives: it keeps its place, with no blocks."""

from __future__ import annotations

from functools import cache
from typing import NamedTuple, Tuple

from universe.artifacts.settlements import city_blocks


class CitySector(NamedTuple):
    name: str                # W or E and the columns from the centre, then N or S and the rows: E2N4
    column: int              # sectors east of the centre (west: negative)
    row: int                 # sectors north of it, toward the Vault (south: negative)
    built: Tuple[int, ...]   # its built blocks, numbered 1 to 9 in reading order with north up; the others are parks
    special: str             # what was built instead of its blocks ('' for a sector of blocks)


@cache
def city_sectors(size: int) -> Tuple[CitySector, ...]:
    """The sectors of the city of a size, in the order of their numbers."""
    layout = city_blocks.layout(size)
    parks = {(round(x / city_blocks.PITCH), round(z / city_blocks.PITCH)) for x, z in layout.parks}
    specials = {(round(s.x / city_blocks.SECTOR), round(s.z / city_blocks.SECTOR)): s.kind for s in layout.specials}
    sectors = []
    for centre in layout.sectors:
        column, row = round(centre.x / city_blocks.SECTOR), round(centre.z / city_blocks.SECTOR)
        name = f"{'E' if column >= 0 else 'W'}{abs(column)}{'N' if row >= 0 else 'S'}{abs(row)}"
        built = tuple(3 * (1 - north) + east + 2 for north in (1, 0, -1) for east in (-1, 0, 1)
                      if (3 * column + east, 3 * row + north) not in parks)
        sectors.append(CitySector(name, column, row, built, specials.get((column, row), '')))
    return tuple(sectors)
