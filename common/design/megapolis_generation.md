# People generation at megapolis scale: design

Written to be followed by Sonnet or Haiku.

## Goal
Today every settlement replays every person's life from its founding (`universe/society/people/staffing.py`,
`residents.py`, `household.py`), so the cost grows with people x years. The replay stays for the **core** (the Docks, up to about 1,400 people); everything else is built from
**societal templates**: societies replayed once, shipped as compact records, and read at any date. "Save only
alterations" stays. The tidings, chats and offices of a settlement then exist only for the people the pilot looks at,
as in the promotion of NPCs planned later (an NPC the pilot cares about becomes a full alteration, like a promoted
asteroid of a belt).

## Vocabulary 
From the smallest: **block** (a few dozen people, the unit of Stroll, so a chat list is short; today's Docks1-6 and
Vault1-8 are blocks) < **sector** (about 10K people at the end of its life, one template or the core: the unit of
templates; couples, families and elections live inside it) < **quarter** (about 25 sectors, at most about 30; in a city's Dome
they are redrawn at each size) < **municipality** (what has a Major, one each; every settlement of size 7
and up; **one municipality is one dome**) < **metropolis** (many municipalities: from size 19 sectors move to another
dome, not because there are more sectors but because there are more people; sectors then become physically larger).
Quarters and sectors have no leaders: they are units that decide other offices (schools, Komisariat, police station and
the like). The Major is one per municipality.
**Megapolis** is only a label.
- **Labels of the size** (kept): haven 7-12, city 13-18, metropolis 19-24, megapolis 25+. Not the same as the levels
  above (a "city" label is a municipality of 131 to 550 sectors).

## Notes
- **Abandoned sectors** (city, from size 16): the sectors the table's T- takes away (9, 23 and 41 at sizes 16 to 18)
  stay on the map. 40% of them, mostly near the middle and never next to each other, are rebuilt as one place as big as
  the sector, in green, where nobody lives: a **Palace** (flat square building), **Offices** (a round tower, the tallest
  in the city) or a **Lake**. The city builds as many new sectors more. In the code: `city_blocks.py`.
- **Migration**: in seed 5 the sizes' immigration and emigration do not cancel out (about +7.6 million a year net, more
  people arriving than leaving). Sol is the source that covers it. Trips to United Diversity are not in the game yet;
  when they are, Sol must be specified.
- Sectors have 10 blocks, save the core one (a guideline, for the user's own design).
- 1 municipality is 1 dome. Sectors will move to another one, growing to Metropolis, at size 19, not because the number
  of sectors increases, but because the population does. Sectors will become physically larger, then.

## The Docks, sizes 7 to 12
In the game. The core is one block (`Docks`), drawn with its buildings and chosen by a click. From size 11 the Docks have
other sectors too (below).

## Size 7
In the game (the maps as drawn in the game, 1920 x 1080: `common/design/images/megapolis/size7`).
- Three sectors, as in the table: the Docks (the core) and two template sectors, `Vault-West` and `Vault-East` (the
  convention of the map, not the real west and east). Core people live in the Docks only.
- The global map: the Docks, a single block (`Docks`) whose buildings show and which a click chooses, and the Vault cut
  in two, each half with its tunnel.
- Each half has its own map, near mirror images: `Vault-West1`-`8` in its half of the pit (4 x 2) and `Vault-West9` its
  tunnel; the same for the east.

## Size 8
In the game (the maps as drawn in the game, 1920 x 1080: `common/design/images/megapolis/size8`).
- Five sectors, as in the table: the Docks, `Vault-West`, `Vault-East`, `Dock Tunnel` and `Vault Tunnel`.
- The tunnels become sectors of their own, founded on reaching size 8, each with a map like a Vault's round a much
  longer and thinner pit: 10 blocks (5 x 2). The Vault halves keep 8 blocks each.

## Size 9
In the game (the maps as drawn in the game, 1920 x 1080: `common/design/images/megapolis/size9`). Blocks of a sector numbered after a hyphen:
`Vault-N1-4`.
- The Vault becomes six sectors, in two rows: `Vault-N1` to `N3` and `Vault-S1` to `S3` (the Vault kept symmetrical). The size-8 West sector's people are `N1`'s, the East's `N3`'s. Each has 9 blocks in a grid of 3 x 3 (as at size 9 always: few people).
- The Dock Tunnel becomes two sectors of 8 blocks (4 x 2): `Dock Tunnel-1` by the Docks and `Dock Tunnel-2` by the
  Vault, which keeps the size-8 sector's people. The Vault Tunnel stays one sector of 10.
- Sectors: 10 (Docks, 6 in the Vault, 3 in the tunnels): 5 new templates, 80 template blocks.
- The Docks: as at every size (above).

## Size 10
In the game (the maps as drawn in the game, 1920 x 1080: `common/design/images/megapolis/size10`).
- 23 sectors: the Docks, the Dock Tunnel in four, the Vault Tunnel in two, and the Vault in 16 (`Vault-N1` to `N8`, `S1` to `S8`).
  13 new templates.
- A size-9 sector's people stay where the new sector covers its middle: `Vault-N1` to `N2`, `N2` to `N4`, `N3` to
  `N7`, `S1` to `S2`, `S2` to `S4`, `S3` to `S7`; in a tunnel, `Dock Tunnel-2` (by the Vault) to `Dock Tunnel-4`,
  `Dock Tunnel-1` (by the Docks) stays `Dock Tunnel-1`, the Vault Tunnel's to `Vault Tunnel-1`. `Dock Tunnel-2`,
  `Dock Tunnel-3` and `Vault Tunnel-2` are new.
- Blocks: 10 in each sector: a Vault sector 2 x 5, the last two rows in the pit; a tunnel sector as a tunnel of size 8.

## Size 11
In the game, shown by quarters (below).
- 53 sectors, 30 new: the Docks North (the core, one block) and South (template); the Dock Tunnel
  `DT1` to `DT8`; the Vault `N`, `CN`, `CS` and `S`, 1 to 8; the Vault Tunnel as the Builders Quarter, `Builders-1` to
  `11`.
- Blocks: 521: one in the Docks' north, 10 in each of the 52 template sectors.
- A size-10 sector's people stay in: the Docks' north, `CN` and `CS` (nearest the main road, the same numbers as the Vault
  sectors of size 10), `DT5` to `DT8`, and `Builders-1` and `2`.
- The big map: the Docks (plain; with a map of its own two sectors), the Dock Tunnel and the Vault above, the Builders
  Quarter below.
- The tunnels' length and width in the world are free: no sector has a set size.

## Quarters at size 11
In the game (the maps as drawn in the game, 1920 x 1080: `common/design/images/megapolis/size11`). A Major election is of the core or of one sector, drawn by its people.
- The general map has three quarters, each with a map of its sectors: the **Docks Quarter** (the Docks, two sectors,
  and `Dock Tunnel-1` to `8`), the **Vault Quarter** (the Vault's 32) and the **Builders Quarter** (the Vault Tunnel,
  sectors `Builders-1` to `11`). No quarter is meant to have many more than 25 sectors.
- On the Docks Quarter map the north is drawn with its buildings and a click chooses it (one block); only the south
  has a sector map. The Vault Quarter map shows only the pit's rectangle, to scale, in hatched rock: no buildings.
- `common/design/haven_terms.md` defines "quarter".

## Size 12
In the game (the maps as drawn in the game, 1920 x 1080: `common/design/images/megapolis/size12`; on the Docks Quarter map the two lower layers
stand side by side under the tunnel, of the same size).
- Seven quarters: Docks, Western, Western Central, Eastern Central and Eastern (the Vault cut along its length),
  Builders West and Builders East.
- The Docks Quarter gets bigger and deeper, 24 sectors.
  Upper layer, at the tunnel: `NW` (the core, one block), `NE`, `SW`, `SE`. Middle layer (under it, smaller): `N` and `S`. Lower layer (as big as the Middle): `N` and `S`. The Dock
  Tunnel: 8 sectors on each side. Square sectors have 3 x 3 blocks, the long ones 10.
- A Vault quarter: 16 sectors, each size-11 sector cut across into two slabs. A Builders quarter: Builders West 20 sectors (10 on each side, `N1` to `N10`, `S1` to
  `S10`), Builders East 16 (8 on each side, `N11` to `N18`, `S11` to `S18`): 71 templates are added (the population
  guide needs 123 in all).
- 124 sectors: the core and 123 templates, the Pop. in 700 being 425,600.

## Sizes 13 to 18, the cities
In the game, tested (the maps as drawn in the game, 1920 x 1080: `common/design/images/megapolis/size13` to `size18`; the
general map and the sector maps are those of size 13, each size has its Dome map and one quarter map).
- The general map is that of size 12 plus the **Dome**, which is no unit: it stands for the quarters beyond the seventh.
  A click opens its map, drawn from the city's physical layout (`city_blocks.py`), turned so that the Vault Tunnel
  comes from the left and east is up.
- The Dome has 4, 6, 9, 12, 16 and 20 quarters at sizes 13 to 18 (`Dome Quarter N`), cut anew for each size: straight
  lines, about as many sectors in each, one rectangle a quarter, the empty places inside it being part of it. Nothing
  but the maps knows a sector's quarter.
- The Dome sectors follow the 123 of size 12 in order, a sector's number being its place in the city's layout
  (`city_sectors.py`). Names as `W2N5`; a block is `W2N5-4`, numbered in reading order with north up.
- A Dome sector has 3 x 3 blocks; its parks have no number, hold nobody and cannot be chosen.
- **T- in the game** (sizes 16 to 18): the special sectors (Notes, below) are the abandoned ones, 4, 13 and 29 in all;
  they cannot be chosen. The rest of the T- (5, 19 and 44) are resettled at once: the oldest sectors get new people,
  who start as a sector founded on that date, and nothing changes on the map.

## Template variation
In the game: four templates of Those-Who-Share (`those_who_share_0` to `3`, seeds 0 to 3, rate 1.95), and each sector
opens 0 to 9 years into the one its seed takes (`Sector`). The other entities borrow them all.

## Size table
- **Pop. in 700** is what a settlement of that size holds in 700, the game's start. Sizes 1 to 6:
  the staff measured in the game. Sizes 7 to 12: what their sectors give in 700. **From size 13 it is a population target**:
  size 13 holds 1,000,000 by definition, and its yearly growth toward size 14 is 1.5 %; each size after that has 90 % of
  the growth of the one before (size 14 1.35 %, size 15 1.215 %, and so on). A size's population is taken in the middle
  of the size, and a growth lasts the mean **Years** between the middles of two sizes. The natural growth is 1.2 % (see
  `common/design/population.md`); the difference with the target is the migration. It is inward up to size 15 and
  outward from size 16, growing with the size (about 54,000 people a year at size 24). No goal of a number of people
  for the biggest sizes: size 25 holds about 7 million. **T-, T+, New T's, S's in 700 and Q's from size 13 follow these targets (see New T's below).**
- **Emigr. %/yr** is the people a size sends out each year, in percent of those it holds: the natural 1.2 % minus its yearly
  growth toward the next size. Negative is immigration. Below size 13 the growth is the one between the two sizes'
  populations (size 6 to 7 is the arrival of the first templates).
- **S's in 700**, the sectors a settlement of that size has in 700. Templates start in 660, so a
  settlement that was already big then cannot have grown its sectors since the old days; it has instead as many as
  its population needed 40 years before. The settlement is taken to be in the middle of its size in 700, and its sizes
  go back by their mean **Years**, which gives its size in 660. The sectors added after 660 come when their size
  comes; the ones it had by 660 all open in 660, each 0 to 9 years into its template, and there are as many as make
  the population in 700 equal the target (the core counted). A sector taken away is an old one. Sizes 9 to 12 add 5, 13, 30
  and 71 templates (9, 22, 52 and 123 in all), decided size by size. From size 13
  all the new sectors open in 660, and the quarters grow with it (57 at size 25).
- **New T's**, new templates. Size 7, the beginning of the real settlement: 2.
  Then `int(pop / 2,500)`, pop being the people it holds when the size comes, until that reaches 1,000,000. **T+** is
  the templates added, **T-** the ones taken away, and **New T's** is T+ minus T-. **T- from size 13 is the emigration
  of the population targets**: the net migration a year of the size (target growth against the
  natural 1.2 %) times its Years gives the people lost, and the templates that leave are the oldest ones, opened in 660,
  which hold about 4,900 people each in 700 (4,933: the mean of the four templates and their 0 to 9 years of offset), so the T- is the people lost over 4,933. No net emigration in sizes 13 to
  15, so T- is 0 there. Below zero, sectors disappear, each with the people of an old one. **T+ from size 13**: all
  the new sectors open in 660 and are small, so that none reaches 10,000 before 760. The sectors needed are the target
  minus the core and minus the 124 designed ones (sizes 7 to 12, at their own dates), over 4,933; **S's in 700** is 124 plus
  that, and **New T's** its difference with the size before. **T+** is New T's plus T-.
  **S's in 700**, the sectors, = 1 (the core) + templates. **Q's**, up to size 12 and from 19, is S's in 700 over 25, rounded up; for the cities it is the 7
  quarters of size 12 and the Dome's.
- **Comments** give the blocks and their layout, decided size by size by the user (sizes 7 to 12 are set).
- **Years** is the mean time an outpost stays at a size before the next (the history of three galaxies, only those
  that moved on). The median is much lower (size 7: 2.9, size 10: 4.6, size 11: 6.1). From size 19 there are under 70
  cases, from size 22 under 10.

- **Core**, the Docks' people on arrival: the replayed core, to know when the Docks need more blocks. It grows with its people,
  not with the size (rules in `common/design/population.md`), so it goes by the date: the column assumes
  the mean Years. The replay starts in 620, so it cannot pass about 1,400 by 800. About a third of the core is listed by
  the Stroll at a time.
- A settlement that reaches a size after 700 gets the same S's in 700, with younger sectors: fewer people than the
  guide, accepted, since the game starts in 700.

### SIZES

| Size | Years | Pop. in 700 | Emigr. %/yr | Core | T+ | T- | New T's | S's in 700 | Q's (25/s) | M's | Comments |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 6.2 | 9 | -4.6 | 9 | - | - | - | - | - | - | - |
| 2 | 6.9 | 13 | -6.3 | 13 | - | - | - | - | - | - | - |
| 3 | 7.7 | 22 | -4.4 | 22 | - | - | - | - | - | - | - |
| 4 | 8.4 | 34 | -5.1 | 34 | - | - | - | - | - | - | - |
| 5 | 9.1 | 58 | -4.1 | 58 | - | - | - | - | - | - | - |
| 6 | 9.7 | 94 | -48.9 | 94 | - | - | - | - | - | - | - |
| 7 | 10.6 | 5,800 | -6.2 | 190 | 2 | 0 | 2 | 3 | 1 | 1 | 19 blocks: Docks 1; Vault-West1 to 9, Vault-East1 to 9 |
| 8 | 11.7 | 12,800 | -6.0 | 240 | 2 | 0 | 2 | 5 | 1 | 1 | 37 blocks: Docks 1; Vault-West and East 8 each; two tunnels 10 each |
| 9 | 12.5 | 29,700 | -6.0 | 330 | 5 | 0 | 5 | 10 | 1 | 1 | 81 blocks: Docks 1; Vault-N1 to S3 9 each; Dock Tunnel-1 and -2 8 each; Vault Tunnel 10 |
| 10 | 13.7 | 74,000 | -5.1 | 440 | 13 | 0 | 13 | 23 | 1 | 1 | 221 blocks: Docks 1; 22 sectors of 10: Vault-N1 to N8 and S1 to S8, Dock Tunnel 1 to 4, Vault Tunnel 1 and 2 |
| 11 | 14.9 | 177,200 | -4.7 | 520 | 30 | 0 | 30 | 53 | 3 | 1 | 521 blocks: Docks Quarter (Docks N 1, Docks S 10, Dock Tunnel 8 sectors of 10); Vault Quarter (N, CN, CS, S 1 to 8, 10 each); Builders Quarter (Builders-1 to 11, 10 each) |
| 12 | 15.7 | 425,600 | -4.4 | 610 | 71 | 0 | 71 | 124 | 7 | 1 | 1,228 blocks: Docks Quarter (Docks NW 1; NE, SW and SE 9 each; Middle N and S, Lower N and S 10 each; Dock Tunnel 8 sectors of 10 on each side); four Vault quarters (16 slabs of 10 each); Builders West (10 sectors of 10 on each side) and East (8 on each side) |
| 13 | 15.9 | 1,000,000 | -0.30 | 710 | 97 | 0 | 97 | 221 | 11 | 1 | As 12; Dome: 97 sectors, 4 quarters, 755 blocks |
| 14 | 17.0 | 1,277,500 | -0.15 | 820 | 39 | 0 | 39 | 260 | 13 | 1 | As 12; Dome: 136 sectors, 6 quarters, 1,045 blocks |
| 15 | 17.7 | 1,612,200 | -0.02 | 940 | 68 | 0 | 68 | 328 | 16 | 1 | As 12; Dome: 204 sectors, 9 quarters, 1,586 blocks |
| 16 | 18.1 | 2,001,200 | 0.11 | 1,070 | 87 | 9 | 78 | 406 | 19 | 1 | As 12; Dome: 286 sectors, 12 quarters, 4 special, 2,189 blocks |
| 17 | 17.8 | 2,432,600 | 0.22 | 1,190 | 111 | 23 | 88 | 494 | 23 | 1 | As 12; Dome: 383 sectors, 16 quarters, 13 special, 2,838 blocks |
| 18 | 18.3 | 2,903,000 | 0.31 | 1,300 | 136 | 41 | 95 | 589 | 27 | 1 | As 12; Dome: 494 sectors, 20 quarters, 29 special, 3,534 blocks |
| 19 | 20.4 | 3,443,100 | 0.40 | 1,300 | 178 | 68 | 110 | 699 | 28 | 2 or more | to decide |
| 20 | 16.7 | 3,989,500 | 0.48 | 1,300 | 188 | 77 | 111 | 810 | 33 | 2 or more | to decide |
| 21 | 19.4 | 4,539,000 | 0.55 | 1,300 | 228 | 117 | 111 | 921 | 37 | 2 or more | to decide |
| 22 | 19.6 | 5,145,900 | 0.62 | 1,300 | 274 | 151 | 123 | 1,044 | 42 | 2 or more | to decide |
| 23 | 22.4 | 5,811,800 | 0.68 | 1,300 | 345 | 210 | 135 | 1,179 | 48 | 2 or more | to decide |
| 24 | 16.8 | 6,437,500 | 0.73 | 1,300 | 310 | 183 | 127 | 1,306 | 53 | 2 or more | to decide |
| 25 | 17.4 | 6,975,700 | 0.78 | 1,300 | 327 | 218 | 109 | 1,415 | 57 | 2 or more | to decide |

### TEMPLATE GROWTH

One template (`those_who_share_0`, seed 0), by `t`, the years since the sector was founded:

- **First day:** 430 teams at once, for 2,500 people.
- **New teams a year:** 1.95 for each 1,000 people living there then (about 5 at the start, 20 at year 100).
- **Working people:** 60-67% of `P(t)`.

## How it works
- **Core** (agreed): the whole haven up to size 9 is one sector, replayed as today (a size-9 cold replay is about 7 s).
  Its people never change when the settlement grows; templates only add sectors beside it.
- **A sector is one template**, chosen per political entity. Each entity has its own templates
  (`common/resources/templates/<entity>_<n>.npz`; the count is open, first guess 6-10), so that
  neighbouring sectors do not repeat one: a sector takes one of its entity's files by its seed. The replay itself is
  entity-blind (nothing of `staffing.py`, `residents.py` or `household.py` reads the entity), so templates of different
  entities differ by their seed only; the entity shows when the people are read (names, ethnicity, the entity's titles).
  An entity with demographic parameters of its own would make its templates with them.
- **Template time** = years since the sector began: t = game date - max(founding, `CUT_OFF`). Sectors
  founded before the cut-off read the same moment. A later visit reads a later moment, with nothing saved.
- **Founding** (agreed): on the date a municipality reaches a size (from the expansion history), every sector that size
  adds (SIZES) is founded at once, with its 2,500 people, and then follows the template curve (TEMPLATE GROWTH).
  Population = core + sum of the sectors' curves.
- **Timeline** (first values): `CUT_OFF` 660 (what happened to an NPC before 650 does not matter at the game's start,
  700); end 760 (the game ends by 800 at the latest). So a template runs about 100 years, and 10K is its size at the end.
- **A template is self-contained** (agreed): jobs, unemployment, couples, newcomers and departures all happen inside it.
  All the teams for the first 2,500 people open on the first day, then new ones in proportion to the people living
  there. The focus of a settlement fades
  with its size, so the templates draw roles by frequency alone.
- **Role mapping** (in `universe/society/people/role_mapping.py`, called by `Sector._role_at`).
  The problem: a haven's focus fades too fast (the core is a small minority from size 10), and the templates draw roles
  by frequency alone (janitor 28%, farmer 26%, smith 14%, builder 13%, bureaucrat, engineer, teacher 5% each, the rest
  under 2%). The role of each job is
  relabelled when the record is read, by the weights the settlement already gives its roles (`Settlement.team_weight`:
  frequency times the focus weight, so nothing new to tune):
  1. Two groups of roles replace one another: with a degree (bureaucrat, engineer, researcher) and without (com_officer,
     farmer, security, smith, stevedore). A degree never changes: a person never crosses groups.
  2. Janitor, builder and teacher stay as drawn (upkeep, building, schools for the children), and so does every role the
     game counts (leaders, lieutenants, gunners).
  3. A pure function of the sector seed, the person and the job's start: the same job always has the same role, nothing
     is stored. Only the roles that would have hired the person at that age are candidates.
  4. A group the settlement does not lean on is left as drawn.
  Measured at year 99 (natural mix: farmer 26%, smith 14%, security 1.3%, engineer 5.4%): life support gives farmer 40%;
  extraction smith 35%; defence security 10%; industry engineer 14%; administration bureaucrat 14%; research
  researcher 3.2% (natural 0.3%) with the researcher's research focus weight at 100 (`Outpost.FOCUS_WEIGHTS`, which the
  haven core uses too) and the researcher's hiring age from 25 (`Role.age_raise`). It cannot pass 4.3%: most
  degree jobs of the template start before 25. Without a focus every sector of a template has the same mix.
- **Blocks** (agreed): a household's block is a seeded hash of its household number modulo the sector's number of
  blocks. The number of blocks changes only when the size grows (a big reorganisation), is set by hand for each size
  together with the layout of the sectors on the map, and has no fixed target. A household is an interval (the template
  stores person, household, from, to), because a couple moving in together changes it.
- **Identity** (agreed): names, looks and the rest come from the sector seed, only for the people looked at: a list shows
  names first, and a full `Person` is made only for the one the pilot speaks to.
- **Alterations** are keyed by (settlement, sector, template person), so saves stay small. Couples between the core and
  the sectors, or between sectors, are told as moves in and out; the templates never exchange people.
- **Shipping**: the templates are made once by a tool (`python -m tools.template_format export FILE --seed N`, 3-4 min
  each, about 0.9 MB) into `common/resources/templates`, which the installer packs; nothing is generated on the player's
  machine. Only Those-Who-Share has templates; the other entities borrow them until theirs are made, which the user put off
  to much later (`template_files` falls back to all the files).

## What exists
In the game:
- `universe/society/people/template_record.py` (`TemplateRecord`: reads a record once into memory, who is here and in
  which block on a day, jobs, Core, heritage; `template_files(entity)` the templates of an entity), `sector.py` (`Sector`:
  the people of one sector from a record and a seed; the full `Person` of one who is spoken to, and the list of a block:
  those who work and are free, `working_in_block`; a sector person's place is `Person.template_place`, so that they are found
  again) and `role_mapping.py` (the role mapping above). `Person.from_life`
  takes its Core from the `Life` (no patching), and `Person.listed_from_life` makes a names-only entry (not used by the
  Stroll, which lists full Persons: about 30 a block).
- `universe/artifacts/settlements/haven_sectors.py` (`HavenSectors`, `Outpost.sectors`, `chat_sector_people`): founds
  the template sectors (`template_sectors`: one list for each of the sizes 7 to 12, the city's layout beyond) with templates of its entity and lists its people per block, kept for the hour. Headless: about
  190 listed a year after the founding, about 700 after ten (39 a block); conversations with them run.
- `presentation/dialogs/haven_map.py` (`SECTOR_LAYOUTS`): the maps of sizes 7 to 12, the general map, the quarters and one for
  each sector (a right-click goes back). In the Offices the Major's place is marked with `Municipality Raw.webp`, on the
  quarter and on the sector.

Tools (`tools/`):
- `societal_template.py`: runs one template with the game's own code (`--rate` teams a year per 1,000 people, `--start`,
  `--seed`). Measured 660-760, start 2,500: rate 1.8 gives 9,100 people in 760, 1.95 gives 10,100, 2.2 gives 11,800,
  2.6 gives 14,900. Most departures are separations.
- `template_format.py` (`export`, `read`, `verify`): makes the compact record of a template (arrays of numbers: 19,417
  people, 13,957 couples, 20,803 jobs, about 1.9 MB raw and **0.84 MB zipped**) and checks it, through the game's own
  `TemplateRecord`, against the replay at years 3 to 99 (people present and working agree to within 5). It needed: stays
  (returners), arrests, children arriving with their family, and a job's end as the first of retirement, quit or the
  next job.
- `template_identity.py`: times the list of a block and the full Persons of the same people, over `Sector`.
- `haven_growth.py` and `common/design/population.md`: the growth of a haven from size to size (`history`, `teams`,
  `check`), with the steps for tuning a size.

## State of the game
Sizes 7 to 18 are in the game and closed. `settlement.TEST_SIZE_LIMIT` is 18 and `Outpost.TBD_FROM_SIZE` is 19 (temporary: no
settlement grows beyond it; they stay until sizes 19 and up are done).

The core grows at about the natural rate, from size 7 (`common/design/population.md`). The sectors a size adds open at
template age 0; those that go on keep their own age. Children born in a sector after its founding have the haven as
birthplace.

Next: the offices above the sector in a city, then sizes 19 and up.

## Offices of the sectors
- The Offices tab first shows the sectors map (`HavenMap(..., sectors_only=True)`: a click chooses a sector or quarter,
  no blocks); right-click goes back. `Settlement.office_sectors`, `offices_in(sector)`, and the `sector` argument of
  `office_name`, `office_lists_people`, `people_in_office`.
- Docks: Municipality (the Major) and Komisariat (chief + komisars on duty). A template sector: Komisariat only
  (`HavenSectors.komisars`, `Sector.komisars_on_duty`, `TemplateRecord.holding_at`). The Chief Komisar is the core's only.
- `role_mapping.DEMOTED`: in a sector a template Major becomes a bureaucrat, a Chief Komisar a komisar. Komisars are
  kept out of the sector's Stroll lists, as office holders are in the core.
- The Major belongs to the municipality. `Staffing._elect` draws among the core's residents and the sectors'
  candidates (`Sector.candidates`: the 60 most sociable the role accepts, weight sociability times reputation, the usual
  shortlist of 5). A sector winner is `Staffing.sector_major` (number, template person, date, reputation; in the cache
  snapshot); the core has no Major until the next election (term end, or the retirement of that Major). The
  Municipality office is only in the Major's sector (`Outpost.offices_in`), `first_on_duty(MAJOR)` gives the sector's
  person, and the sitting Major is off that sector's Stroll lists. No tiding for such an election.
- Reputation of a template person (`Sector.reputation_at`): the hire's plus the raises of each 1 January since; the
  fall of a jobless person's is not followed. The exporter ends a job where the person's next one starts and a Major's
  where the next Major's starts (one Major at a time in the record).
- The Municipality office lists the Major and the bureaucrats on duty of the sector it is in only
  (`Sector.bureaucrats_on_duty`, the core's in the Docks), from size 7. Elections won by a sector person are tidings too
  (chronicle kinds `elected from sector`, `re-elected from sector`, the name in the text). Arresting a Major (core or
  sector) brings an election at once, as a retirement does (`Settlement.imprison`, `Staffing.depart`; the arrested are
  off the sector's lists and candidates, `Person.is_imprisoned`; replayed from `persons`, cache kept per pilot).
  Nothing in the game arrests a sector Major yet (the traitor path looks at the core's staff).

## Open points
- The cut-off and the end (660 and 760 are first values). A sector founded before 660 is empty until then.
- The templates of the other entities (much later, by the user), how many each needs, and whether an entity gets
  parameters of its own.
- Above the sector (municipality, metropolis): the leaders and tidings come from aggregates, with people drawn on demand
  from the sectors; a head over a metropolis.
- Couples at the seam between the core and the sectors.
- The 5-year arrival period against the founding date (small).
- Sizes 19 and up: rows of the table from 19 keep the quarters of 25 sectors.

## Kept ideas, not used now
- Fewer characteristics per person (a constant gain, maybe 2x).
- Batch (vectorised) generation of households (10-50x faster), if making a template is too slow.
- Generating sectors of 1K or less only when entered, and pre-generating "the next sector"; a fallback, with the risk that
  NPC worlds look narrow.
- Household slots: each dwelling has its own seed and replays its own lineage (under 1 ms); the same narrowness risk, worse.
- Statistical aggregates (a cohort model like `tools/population_model`) for totals, without individuals.
- Opening a size's sectors evenly over the years up to the next size, instead of all at once (gentler steps).

## Not done
- Background caching of every system: gigabytes and hours at this scale, and against "save only alterations".

## Verification
- Time making one template, and entering a sector (target under 1 s).
- Two visits to the same sector at different dates show consistent lives.
- Totals match the cohort model within a few percent.
- Two sectors on the same template do not show the same families at the same date.
