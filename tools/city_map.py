"""The map of a city's sectors and blocks, as the game lays them out (city_blocks.py), for reading and for maps shown
to the player. Run from the project root:

    python -m tools.city_map          checks that each size keeps the sectors of the one before, then writes
                                      common/design/city_maps/size<N>.md for every size of the city

`sectors_of(size)` gives the same data to code.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, NamedTuple, Tuple

from universe.artifacts.settlements import city_blocks

OUTPUT = Path(__file__).resolve().parent.parent / 'common' / 'design' / 'city_maps'

LEGEND = """## Names and places

- The centre of the city is (0, 0): sector `E0N0`. In metres, x grows to the east and z to the north, where north is
  toward the Vault and east is across the Vault's axis.
- A sector is `W` or `E` and the columns from the centre, then `N` or `S` and the rows: `E2N4` is 2 sectors east and 4
  north. Its centre is at (columns x {sector} m, rows x {sector} m), with west and south negative.
- A sector has 3 x 3 blocks, numbered 1 to 9 in reading order with north up: 1 is the north-west one, 9 the
  south-east one. A block is {block} m, with {street} m streets between blocks.
- A block is built, with its tallest building in floors, or a park. A sector with parks is a sparse one.
- A sector's number is fixed: a bigger city keeps every sector as it is and adds the next numbers.
- A metro station is on the crossing where the four named blocks of a sector meet.
- A special sector was abandoned and rebuilt as one place as big as itself, in green, with nobody living there:
  `Palace` (a flat square building), `Offices` (a round tower, the tallest there is) or `Lake`. It has no blocks of
  its own.
"""


class Block(NamedTuple):
    number: int      # 1 to 9, reading order, north up
    floors: int      # of the tallest building; 0 for a park


class Sector(NamedTuple):
    number: int      # from 1, in the order the city grows
    name: str
    column: int      # sectors east of the centre (west: negative)
    row: int         # sectors north of the centre (south: negative)
    blocks: Tuple[Block, ...]
    station: Tuple[int, ...]    # the four blocks round its station's crossing; empty without one
    special: str     # 'Palace', 'Offices', 'Lake' or '' for a sector of blocks


def sector_name(column: int, row: int) -> str:
    return f"{'E' if column >= 0 else 'W'}{abs(column)}{'N' if row >= 0 else 'S'}{abs(row)}"


def sectors_of(size: int) -> List[Sector]:
    """The sectors of the city of a size, from north to south and west to east."""
    layout = city_blocks.layout(size)
    tallest: Dict[Tuple[int, int], int] = {}    # by the block's place on the grid of the blocks
    for building in layout.buildings:
        x = sum(corner[0] for corner in building.corners) / len(building.corners)
        z = sum(corner[1] for corner in building.corners) / len(building.corners)
        place = (round(x / city_blocks.PITCH), round(z / city_blocks.PITCH))
        tallest[place] = max(tallest.get(place, 0), round(building.height / city_blocks.FLOOR))
    sectors = []
    for number, centre in enumerate(layout.sectors, 1):
        column, row = round(centre.x / city_blocks.SECTOR), round(centre.z / city_blocks.SECTOR)
        blocks = tuple(Block(3 * (1 - north) + east + 2, tallest.get((3 * column + east, 3 * row + north), 0))
                       for north in (1, 0, -1) for east in (-1, 0, 1))
        station: Tuple[int, ...] = ()
        for place in layout.stations:
            if round(place.x / city_blocks.SECTOR) == column and round(place.z / city_blocks.SECTOR) == row:
                west = 0 if place.x < centre.x else 1
                north = 0 if place.z > centre.z else 1
                corner = 3 * north + west + 1
                station = (corner, corner + 1, corner + 3, corner + 4)
        special = next((s.kind for s in layout.specials
                        if (s.x, s.z) == (centre.x, centre.z)), '')
        sectors.append(Sector(number, sector_name(column, row), column, row, blocks, station, special))
    return sorted(sectors, key=lambda s: (-s.row, s.column))


def _picture(sectors: List[Sector]) -> List[str]:
    """One character a sector: what is where, at a glance."""
    kind = {(s.column, s.row): s.special[:1].replace('P', 'A') or ('P' if any(not b.floors for b in s.blocks) else 'F')
            for s in sectors}
    columns = [s.column for s in sectors]
    rows = [s.row for s in sectors]
    lines = ['F: all blocks built. P: with parks. A: Palace. O: Offices. L: Lake. The centre is in brackets.', '', '```']
    for row in range(max(rows), min(rows) - 1, -1):
        cells = [f"[{kind.get((c, row), '.')}]" if (c, row) == (0, 0) else f" {kind.get((c, row), '.')} "
                 for c in range(min(columns), max(columns) + 1)]
        lines.append(f"{sector_name(0, row)[2:]:>4} {''.join(cells).rstrip()}")
    header = ''.join(f"{sector_name(c, 0)[:-2]:^3}" for c in range(min(columns), max(columns) + 1))
    lines += [f"     {header.rstrip()}", '```']
    return lines


def document(size: int) -> str:
    """The markdown of a size's map."""
    sectors = sectors_of(size)
    built = sum(1 for s in sectors for block in s.blocks if block.floors)
    specials = sum(1 for s in sectors if s.special)
    lines = [f'# City of size {size}', '',
             f'{len(sectors)} sectors, {specials} of them special; {built} built blocks, '
             f'{9 * (len(sectors) - specials) - built} parks. '
             f'Written by `tools/city_map.py`: do not edit.', '',
             LEGEND.format(sector=round(city_blocks.SECTOR), block=round(city_blocks.BLOCK),
                           street=round(city_blocks.STREET)),
             '## Picture', '']
    lines += _picture(sectors)
    lines += ['', '## Sectors', '', '| No. | Sector | Built blocks (tallest, floors) | Parks | Station | Special |', '|---|---|---|---|---|---|']
    for sector in sectors:
        standing = ', '.join(f'{b.number} ({b.floors})' for b in sector.blocks if b.floors)
        parks = '' if sector.special else ', '.join(str(b.number) for b in sector.blocks if not b.floors)
        station = ', '.join(map(str, sector.station))
        lines.append(f'| {sector.number} | {sector.name} | {standing or "-"} | {parks or "-"} | {station or "-"} '
                     f'| {sector.special or "-"} |')
    return '\n'.join(lines) + '\n'


def check_growth() -> None:
    """Fails unless a bigger city keeps everything of the size before: the sectors in the same places of the list, their
    blocks, parks, buildings and stations, and the special places. Only a sector that becomes special may lose its
    buildings."""
    sizes = sorted(city_blocks.SECTORS)
    for size, following in zip(sizes, sizes[1:]):
        small, big = city_blocks.layout(size), city_blocks.layout(following)
        if big.sectors[:len(small.sectors)] != small.sectors:
            raise AssertionError(f'size {following} moves or drops sectors of size {size}')
        rebuilt = {(round(s.x / city_blocks.SECTOR), round(s.z / city_blocks.SECTOR)) for s in big.specials}
        kept = [building for building in small.buildings
                if (round(sum(x for x, _ in building.corners) / 4 / city_blocks.SECTOR),
                    round(sum(z for _, z in building.corners) / 4 / city_blocks.SECTOR)) not in rebuilt]
        for what, items in (('blocks', small.blocks), ('parks', small.parks), ('buildings', kept),
                            ('stations', small.stations), ('specials', small.specials)):
            lost = set(items) - set(getattr(big, what))
            if lost:
                raise AssertionError(f'size {following} changes or drops {len(lost)} {what} of size {size}')
        print(f'size {size} is all in size {following}')


def main() -> None:
    check_growth()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for size in city_blocks.SECTORS:
        (OUTPUT / f'size{size}.md').write_text(document(size), encoding='utf-8')
        print(f'size{size}.md written')


if __name__ == '__main__':
    main()
