# Portal base size

The portal base of a system is not enlarged like the other settlements. It is left out of the ordinary enlargements (the
history's draw of which settlement grows) and grows on its own, from the size of the whole system.

## The rule

- The system's **total size** is the sum of the sizes of all its settlements, the portal base included.
- The portal base has the size `1 + int(2 * log10(total size))`. It is founded at size 1, and it grows by one each time
  the integer value of `2 * log10(total size)` goes up.
- The base is enlarged at the moment the total size reaches each new threshold, so its extensions are dated with the
  enlargement that crosses it.

## Thresholds

The total size at which the portal base reaches each size. The base is size 1 below the first threshold.

| Portal base size | Total size needed |
|-----------------:|------------------:|
| 2 | 4 |
| 3 | 10 |
| 4 | 32 |
| 5 | 100 |
| 6 | 317 |
| 7 | 1000 |

Each threshold is the smallest whole total size with `2 * log10(total) >= size - 1`, that is `10 ** ((size - 1) / 2)`
rounded up: 3.16 becomes 4, 31.6 becomes 32, 316.2 becomes 317. At 100 and 1000 the value is exact.

## Status

Approved by the user and implemented (2026-11-22) in [expansion_history.py](../../universe/society/politics/expansion_history.py):
the draw of an enlargement covers the ordinary settlements only (no redraw), and the base steps up in `_grow_portal_base`
when the total reaches a threshold. `CACHE_VERSION` is 2.

Sol is the exception: its base is preset to 100 enlargements, the expansion's stated wish, and the rule does not reduce it.

## Check on the Ecowe system (seed 4)

With the new history, Ecowe at 700-04-10 has 39 settlements with a total size of 229. The rule gives a portal base of
size 5 (`2 * log10(229)` is about 4.72), and the base is size 5.

The save made before the change has the old history, where Ecowe had 37 settlements, a total of 189 and a base of size 1.
