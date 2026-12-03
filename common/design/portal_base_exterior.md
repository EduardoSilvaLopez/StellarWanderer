# Portal base: the exterior, size by size

How the portal base looks from outside, and the rules that keep it consistent. The dimensions are the constants of
[portal_base_solid.py](../../universe/artifacts/settlements/portal_base_solid.py) (metres), the shape is built in
[portal_base_shape.py](../../presentation/scene/artificial/portal_base_shape.py) and
[portal_base_grand.py](../../presentation/scene/artificial/portal_base_grand.py), and the size that decides which form
is shown is in [portal_base_size.md](portal_base_size.md). The base is a habitat that spins for 0.1 g: **habitat rings**
(the "ring" of the code) joined by **spokes** (the code's "lifts") to a **hub** on the axis. The star is toward -z, and
the engines' plumes point at it.

## The forms

| Size | What it looks like |
|-----:|--------------------|
| 1 | One small ring (100 to 200 m outer radius, drawn from the seed) with a hangar on the axis that does not spin; its mouth faces the star. |
| 2 | A medium ring (300 m) behind the small one, after a non-spinning chamber and a hub; the thrusters move to it. |
| 3 | A third ring, equal to the medium one, after another chamber and hub. |
| 4 | The small ring and its hangar are gone. The two medium rings (A, B, six sections each) stay, then a **docking shaft** with two side openings (the hangars) and a **pylon** with pressure doors, then a **large ring** (900 m, C, eight sections) with its own spin and eight engines. |
| 5 | The middle rings are gone. The docking shaft stays where it was; behind it the large ring (now **A**) and a second one (**E**), on one long hub, joined by eight arched bridges. |

## Size 5

![The base of size 5 seen from the star's side](images/portal_base_size5_overview.png)

- **Order, from the star backwards:** docking shaft (the size-4 one, in the same place, its front end closed), ring A
  (the old large ring, with the engines), ring E, with `TWIN_GAP` = 3 ring widths of empty space between A and E.
- **Letters:** A and E, both with eight numbered sections (A1-A8, E1-E8; the marks sheet has them). The second ring is E,
  not B: the reasons are the story's, to come.
- **Hub:** one hub from the back of the shaft to the back of E, radius as the large ring's, turning with both rings.
  Both rings turn at the same speed (`large_spin`) and with the same angle, so their spokes are exactly in line. The
  shaft does not turn.
- **Engines:** on ring A only (E's exhaust would hit A).
- **Bridges:** one at each spoke's angle, 10 m square (`BRIDGE_SIZE`, as thick as the spokes), arched toward the axis
  (`BRIDGE_RISE` = 40 m): gravity pulls outward, so a bridge arches against it like a real one and carries its weight to
  its ends. The ends are level with the middle of the rings (halfway between ceiling and outer wall). They turn with the
  rings. Their texture is orange with white trim and a few windows on the two sides, as the gravity makes the sides.

![The bridges between the rings](images/portal_base_size5_bridges.png)

## Rules that follow

- **Collision:** from size 5 the whole space of the two rings is one solid cylinder that ships may not enter (radius to
  the engines' fairings, from the nozzles' exits to the back of E, so it includes the space between the rings). Only the
  docking shaft and the pylon keep their detailed shape, because ships dock in the shaft's side openings.
  `TwinPortalBaseSolid`.
- **Portals:** they hang 1,000 m behind the model's origin and 1,000 m off the axis, which at size 5 is only 72 m outside
  the cylinder. A long base cannot be placed in the drawing order by its origin: a Portal whose line of sight from the
  ship crosses the cylinder is behind the base and is drawn first (`PortalBase.hides`).
- **Near plane:** the base is drawn with its own perspective. Its near plane goes at the nearest real part (hull or
  plume), never at a sphere that holds the plumes: with the near plane close to the camera the depth buffer has steps of
  metres, and what is pulled toward the camera by a few steps (the transparent ceilings) shows over the windows of the
  ring in front. `PortalBaseGl._nearest_distance`.
- **Textures:** `tools/generate_portal_base_texture.py` makes them; `... rings` and `... bridges` write only those
  files. The rectangles of the marks sheet are in the generator and in the shape module, and must match.
