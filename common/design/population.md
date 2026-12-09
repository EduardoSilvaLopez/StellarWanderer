# Population: households, growth and jobs

This is a permanent policy. It says how people form households, have children, leave a settlement and take jobs, and
how the staff of a settlement grows. The code is the reference: the constants are in
`universe/society/people/household.py`, `residents.py`, `staffing.py`, `person.py` and `role.py`, and the settlement
numbers in `universe/artifacts/settlements/portal_base.py` and `settlement.py`. The closed-population check is
`tools/population_model/` (run `python -m tools.population_model`): its `isolated` mode has the household rules alone on a
settlement of size 7 with nobody coming or going, its `full` mode the game's own code on a haven made there, with its staff alone until the day the
families come at size 7.

The history of how these rules were reached is in `temp/ideas/families_plan.md`. It is not the design.

## Scope

- Households exist from the size at which people live in a settlement with their families: the portal base from size 4
  (`Settlement.FAMILIES_FROM_SIZE`). Below it, the staff are singles, and their relatives move in at size 4.
- The outposts have families from the haven size (7, `Outpost.HAVEN_FROM_SIZE`): the staff's families move in, two teacher
  teams are added and `DRAWN_TEAMS_ON_REACHING` (30) teams are drawn at once, about 4 of the arrivals' Unemployed for
  each team (per 100 families: about 209 people, 33 children up to 15, about 119 Unemployed). The drawn teams use the
  portal base's method, with the specialists of the outpost's focus at x20 (`Outpost.FOCUS_WEIGHTS`) instead of its x50.
- The haven grows size by size with teams (see Growth of a haven, below).
- A haven has a Major instead of the outposts' Coordinator, elected and not hired (`Role.elected`, `Staffing._elect`):
  on reaching size 7, every 6 years, and at once (the 6 years start again) when the post is free. The 5 residents of
  highest sociability x reputation stand, one is drawn by those weights, and the Major in office may be drawn again. The
  elected leave their job; a Major not re-elected is Unemployed with their reputation. The Coordinator emigrates.
- A vacancy goes to a jobless resident drawn among those the role accepts, with weight reputation x fit
  (`Staffing._applicant`): the Unemployed lose chances as their reputation falls, which is intended.
- Nothing about people is saved except what the pilot changed. Everyone else is replayed from the seeds.

## Growth of a haven

Each size from 8 on has its people (`Outpost.POPULATION_ON_REACHING`), varied from the seed by a share of them
(`Outpost.POPULATION_SPREAD`). While the haven is of the size before, `Outpost.TEAMS_A_MONTH` teams open each month, and
stop at that population; on reaching the size it is brought up to it at once. The monthly teams are for the mean time
the history takes: most havens grow sooner (the top-up then does most of it), a few much later (they wait, full).

| Size | People | Spread | Teams a month before it | Teams from the size before | Mean years in the history |
|---|---|---|---|---|---|
| 8 | 800 | 50% | 1 (at size 7) | about 110 (5.5 people a team) | 10.6 (median 2.9) |
| 9 | 3,000 | 15% | 3 (at size 8) | about 364 (6.0 people a team) | 11.7 (median 3.3) |

Size 7 brings about 190 people (163 to 208; 3 drawn teams, the guide has 178), size 8 about 800, size 9 about 3,000
(below 3,500). The guide's capacities and the plan beyond size 9 (templates) are in `temp/ideas/megapolis_generation_plan.md`.

To add the next size, N+1 (the user gives its people and spread):

1. `python -m tools.haven_growth history N`: the mean years from N to N+1.
2. Add N+1 to `POPULATION_ON_REACHING` and `POPULATION_SPREAD`.
3. `python -m tools.haven_growth teams N`: the teams needed. Divided by the mean months, they are `TEAMS_A_MONTH[N]`.
4. `python -m tools.haven_growth check N --years Y` for the median and mean years: the people and the replay's time.
5. Check `staffing.TEAMS_GUARD` is above the teams of the highest target, add the row above, delete `data/Cache`.

The cold replay of a haven grows with its people: 20 to 110 s for one of 15,600 people (2026-12-06); about 7 s for size 9 now (3,000).

## Who lives where

1. **A worker lives at their own job.** Someone who works does not live with their parents. A working person with no
   working partner lives at their job, with or without children.
2. **A working couple shares one home**: the job of whichever partner was hired first, wherever their jobs are.
3. **Someone without a job** (Unemployed, see below) lives with a working partner, else with a working Main Progenitor,
   else with a working child they are the Main Progenitor of.
4. **Minors** live with their Main Progenitor (they leave with them).
5. **Retirees** stay with their household until they die. A retired worker is no longer a worker for this purpose.

`Residents.home_of` implements these rules.

## Couples

- **Looking.** A single adult draws when they next look for a partner: a wait with a mean of `SINGLE_WAIT` (5 years),
  shorter with higher sexuality and sociability, and `RECOVERY` (2 years) longer after a couple ends. Anyone with
  sexuality under `NEVER_LOOKS_BELOW` (20) never looks.
- **Forming.** The candidates are the singles of the settlement who are compatible both ways (each one's attraction
  matches the other's physiognomy). One is drawn with weights by compatibility, not the best one. No candidate: look
  again later.
- **Compatibility** falls with the age gap (soft), with the sexuality difference, and rises with the empathy of both.
- **Duration** is drawn when the couple forms: exponential, mean `COUPLE_MEAN` (15 years) at typical compatibility
  (`TYPICAL_COMPATIBILITY` 0.44). Most couples end early, good ones last. A death ends a couple sooner.
- **Separation.** Both go back to single, the recovery time applies, and a partner unhappy with their role may leave
  (see Leaving).
- Couples form only inside the settlement.

## Children

- **Fertile ages**: both parents from 20 to 50 (`FERTILE`). Fertility is highest up to 30, falls to 30% of that at 40,
  and is almost nothing from 50, by the older parent's age.
- **Births**: a couple has children at `BIRTH_RATE` (0.27 births a couple-year at full fertility), at least
  `PREGNANCY` (1 year) apart.
- **Main Progenitor**: set at each birth. The parent with the lower physiology is it with 75% (`LOWER_PHYSIOLOGY_MAIN`).
  The Main Progenitor keeps the child if the couple separates.
- **Rising** (who raises the child): the share raised in a Family is 2/3. Couples of one Rising keep their own way at
  90% (`SAME_RISING_KEEPS`); a mixed couple raises the child in a Family with 0.575 (`MIXED_FAMILY`). A child raised by
  the Community is a resident only where there is a collective house (`COLLECTIVE_HOUSE_FROM_SIZE`: a haven from the
  start, a portal base never): it has no Main Progenitor, follows nobody and belongs to no household. Its custody is in
  thirds: the State holds two, and the progenitor drawn as the Main one would be (lower physiology, 75%) holds one.
  Where there is no collective house it is a relative elsewhere, never a resident, as are the Community children who
  arrive with a household from outside.
- **Inheritance** (`Heritage`):
  - Surname: the Main Progenitor's at 60%, the other's at 20%, else a new one.
  - Ethnicity: one parent's, drawn evenly, whoever is Main.
  - Each name's language: the Main Progenitor's at 66%, else the other's.
  - Education: the child's own draw, shifted by half of how far the parents' mean is from 50 (`EDUCATION_LEAN`).
    About 30% reach university.

## Growing up and leaving

- **Coming of age at 16** (`COMING_OF_AGE`). From then a child works, studies or leaves. An adult from 20.
- **Study.** Before the settlement has a university (the portal base from size 7), a teen who would study leaves at 16
  to study elsewhere. Students come back for a free job after they have graduated (see Returners).
- **A teen who does not study and finds no job** is Unemployed from 16, as an adult is.
- **Unemployed.** Their reputation falls `REPUTATION_LOSS` (2.5) a year, from the value they had when they lost the job,
  until `UNEMPLOYED_UNTIL` (65). They leave when it reaches a fifth of their loyalty (`LEAVES_AT_LOYALTY`, at least 1).
  They take the minors they are the Main Progenitor of.
  - **Held by the family.** An Unemployed whose partner works here, and who has a minor here, stays past that limit,
    until their reputation falls below 0 (`HELD_UNTIL`). Then they leave alone: the couple ends and the minors stay
    with the working partner.
  - **Leaving together.** A couple who are both Unemployed leave together, with their minors, when the first of them
    would leave.
- **Quitting.** Each 1 January, a parent in a couple who is not happy with their job quits it with `QUIT_CHANCE` (10%)
  a year at the edge of not happy (role distance 50, `CONTENT_MAX_DIST`), in proportion beyond it. They keep their
  reputation, become Unemployed, and may take any job at once, even the same role. Quits are told as a tiding.
- **Separation.** A partner unhappy with their role leaves with a chance of 1 minus their sociability.
- **Returners.** Someone who left to study, or for want of a job, may come back for a free job, with the household they
  made outside. They are willing with a chance of 0.5 to the power of (years away / 5), and never after 20 years away.
  Graduates come first for a job that asks for a degree.
- **Death and retirement.** Retirement at 65 to 70 (by the role's age range). Retirees stay as residents until they die.

## Jobs

- **The fill.** A free post goes to the jobless resident who fits it best (the role's ideal against the resident's).
  Any job is better than none. With no resident who can take it, a newcomer is hired and their household moves in.
- **Ages and degrees.** A role's hiring ages are `STAFF_AGE_MIN` (20) to `STAFF_AGE_MAX` (60), plus its `age_raise`. A
  role with `degree_required` needs a university education. Most roles with an age raise of -4 hire from 16.
- **The size's teams** are the ones `SIZE_TEAMS` and `teams_at_size` give, as before.

### Growth of the teams (from size 4)

- **Ideal staff.** Each role that can be drawn (`TEAM_ROLES`: not the chiefs, the Coordinator, the Major or the
  Ringmaster) has a weight: its frequency, times the focus's factor (`FOCUS_TEAM_WEIGHTS`). The share of a role is its
  weight over the total.
- **Which role.** A new team goes to the role that lacks the most people against its share. The draw is weighted by
  how many people each role lacks.
- **The focus.** The portal base's focus is Administration up to size 3 and Defence from size 4. Defence weights:
  Security 50, Lieutenant 50, Gunner 10. This gives about 41% security in the long run: a military base.
- **Pace.** From size 4, 5 teams a year, on 1 January. From size 5, 2 teams on the 1st of every month.
- **At size 5** the base is brought up to `POPULATION_ON_REACHING[5]` (800 people) at once: teams open one after the
  other until about that many live there.
- Teams open at once are filled at once, as any free job.

## Hours in the chat

- Children and teens without a job go to school in one of the teachers' two shifts (half each, by seed). They are in
  the chat when awake (8:00 to 20:00) and out of school.
- The retired and the Unemployed are in the chat from 10:00 to 18:00.
- A resident without a job is listed in the chat of their home's ring.

## Numbers measured

- **Size-7 settlement on its own, with a collective house** (tools/population_model: a school and a university, a job
  for all, nobody leaves or comes, from 330 people as on reaching size 7, the constants above; checked again
  2026-12-05, the rules unchanged): growth about 1.2% a year, doubling about every 58 years.
  Median age 31, stable. About 19.5 births and 7.5 deaths per 1,000 a year. About 2.9 children per person over a
  lifetime, 0.84 per couple, and 67% of couples without children (most couples are short). About 67% of adults in a
  couple.
- **The same without a collective house** (`--collective-house no`, the Community's children are born elsewhere): growth
  about 0.8% a year after the first decades, doubling about every 85 years. About 17 births and 9 deaths per 1,000 a
  year. Couples are the same (67% of adults), with 0.75 children per couple.
- **A portal base** (seeds 1, 2, 3, 5, the game's own code, cache off): about 250 people at size 4 (159 staff); about 400
  just before size 5 (about 280 staff); about 800 on reaching size 5; about 935 a year later; about 1,470 after 5 years;
  about 2,100 after 10 years; about 3,500 after 20 years. The four seeds differ by a few percent.
- **A haven of size 7, before the retune of 2026-12-09 (30 drawn teams; now 3 and about 190 people)** (30 settlements of galaxy 5 reaching size 7 from 620 to 659, the game's own code, cache off,
  2026-12-05): about 330 people on reaching it (305 to 365): 220 working, 46 children up to 15, 63 retired. About 330
  after 10 years and 380 after 40 (with 94 children), the staff staying at 220. A year: about 5.4 births, 4.4 deaths,
  9.6 couples, 1.4 returners.
- Size 5 comes a median of 5.5 years after size 4 in the histories of two galaxies (range 0 to 13).

## Caches

- **Staffing** (`staffing_cache.py`): one file per settlement in `data/Cache/<galaxy seed>/staffing/`, with the latest
  1 January of the replay. It is valid only for the same cache version, the same enlargements, and a game with the same
  pilot changes up to its date. The file is trusted whatever the code is: when the generation changes, the cache is
  deleted by hand (`data/Cache`), without asking. Only a change in the layout bumps `CACHE_VERSION`.
- **History** (`expansion_history.py`): `data/Cache/<galaxy seed>/history.bin`, with its own `CACHE_VERSION`.
- Both can be deleted at any time. They are rebuilt from the seed.
