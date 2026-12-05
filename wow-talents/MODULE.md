# wow-talents — the trees, the score, and what the score is worth

This module answers the class of talent questions for all nine classes, not one
character. Three layers, kept apart because they have different evidence:

1. **Fact** — tree, tier, column, every rank's spell, prerequisites, unlock
   points and the client's text, at one client build. A fact never prints a
   score.
2. **Score** — a per-talent uplift in the unit the client's own description
   declares (`$s1%` is percent, `$s1 yards` is yards), computed from
   `EffectBasePointsF` on each rank's `SpellEffect` row, and counted per tree
   rather than summed into it.
3. **Verdict** — one sentence per talent and per tree, always with the tier that
   produced it.

## Where the input comes from

```bash
forge gamedata export --wow wow-client --defs <WoWDBDefs> --table Talent ...
```

The tables read are `Talent`, `TalentTab`, `ChrClasses`, `NumTalentsAtLevel`,
`Spell`, `SpellEffect` and `SpellName`. They are not committed: they are game
data read from a local install at build `1.60.1.71139`, and the document records
the row count and sha256 of each file it read. `forge gamedata list` opens the
same client; `--defs` needs a WoWDBDefs checkout, which the repository keeps only
as a licence and notice.

The document is `data/talents-<build>.json`. One file per build; the site reads
the newest and prints its build on the page. A second build adds a second file
and changes nothing else.

## The fact layer

- **Class** comes from `TalentTab.ClassMask` read against `ChrClasses`: the mask
  bit is `ID - 1`. `Talent.ClassID` is 0 for every row in this client and is not
  used.
- **Rank text** is `Spell.Description_lang` on the rank's own spell.
  `Talent.Description_lang` is empty for every row sampled. The client carries a
  rank-2 description for 44 spells and rank-3 for 26; the other ranks repeat
  rank 1's text, and the document says which it has rather than inventing the
  rest.
- **Unlock points**: tier *N* opens after 5*N* points in the tree. A
  prerequisite must hold its required ranks, and its own availability is a floor,
  so the minimum is the largest floor, not their sum — points are spent once.
  The walk refuses a prerequisite cycle, a prerequisite in another tree, and a
  prerequisite that sits above its dependent.
- **Points per level** are `NumTalentsAtLevel.NumberOfTalents`; level 60 grants
  51, and the validator refuses a table where it does not.

## The score layer, and why it is small

The client stores **one effect row on rank 1** for most talents. Their rank
spells 2..n exist as `Spell` rows with no `SpellEffect` row at all. That one
value is ambiguous: Ignite (5 ranks) stores 40, which is its maximum; Convection
(5 ranks) stores -2, which is its rank-1 value. The tables do not say which, so
this build does not divide it. The stored magnitude is still published as a fact
(`client_value`), with its unit, its effect slot and its basis.

A talent is scored only when all three hold:

- the effect is an aura (`Effect = 6`), because a non-aura effect is an active
  ability's own damage or heal, not a point's contribution;
- every rank's spell has the same effect slot;
- the values are **proportional to the rank number** within one percent. A
  6-yard rank 1 that becomes 50 at rank 2 is not linear, and is refused rather
  than averaged.

28 of 432 talents pass at `1.60.1.71139`; they total in percent per point. The
tree line counts them per (outcome, unit) and prints **no** total: Overpower's
crit-chance percent and Battle Shout's attack-power percent are percentages of
different effects, so adding them produces a number that means nothing. A tree
uplift needs the simulator; this build refuses the sum rather than invent it.
`outcome` is a fixed keyword lexicon over the client description's own sentence
(damage, healing, mitigation, effective health, mana spend, utility). It is a
classifier, not a theorycrafter; the basis shows the raw effect so a reader can
disagree with it.

## Evidence tiers

Highest first:

1. combat samples recorded by the addon on Forever at any level;
2. `wowsims/forever` at 60, audited against real Forever logs;
3. Warcraft Logs Classic Era parses (mechanics reference only — Forever reworked
   the trees);
4. cited 1.12 theorycraft, never used to score a Forever talent;
5. **model, uncalibrated** — this module's per-point arithmetic from the client's
   effect fields.

Tier 5 is new and lower than the four the design named. No combat sample, no
simulator run and no parse backs a number in this document, so every score
prints tier 5 rather than borrowing a higher tier's name. `facts only` is not a
tier: it marks a talent the client does not let this build score.

## The simulator, and the determinism contract it still needs

`wowsims/forever` does expose a headless entry point —
`go run --tags=with_db ./cmd/wowsimcli sim --infile <protojson>` — so feeding
profiles and reading a result is possible. Driving it is **not** this build:

- the binary needs Go 1.27 and a generated `wowsims.db`, built from the game
  files with `make db`; neither is in this checkout;
- a per-talent delta needs one run per talent point per spec, a fixed gear
  profile, a fixed iteration count and a seed, and the result must be
  byte-identical on a rerun. A stochastic number that moves between runs is not
  a number this repository can publish.

Until a card pins iterations, seed and gear profile, the simulator contributes
nothing to a score here. Its reports may be cited at tier 2; this build cites
none, so every score stays at tier 5.

## Determinism

`build.py` reads files, sorts everything it can, and writes canonical JSON with
sorted keys, two-space indent, LF endings and ASCII escapes. No clock, no random
number, no network. `--check` rebuilds from the same export and compares bytes;
`--validate` re-runs the contract over the committed file, which is what CI can
do without the game client.

## Validation rules, and the defect each one names

| rule | refuses |
|---|---|
| `doc-identity` | wrong kind/schema, a build string that is not `X.Y.Z.B`, non-canonical JSON |
| `build-provenance` | a source table with no sha256 or row count |
| `points-table` | level 60 not 51, levels not 1-60, points falling with level |
| `tier-gap` | a tier outside 0-6 |
| `class-mask` | a tab whose ClassMask names zero or two classes, or not the nine |
| `orphan-tab` | a tab with no talents, a talent naming an unknown tab |
| `rank-gap` | a talent with no rank spell |
| `unlock-order` | a cycle, a cross-tree prerequisite, a dependent above its prereq, a talent before its tier gate |
| `duplicate-talent` | the same talent twice in one tree |
| `score-tier` | a score or rollup whose tier is not one of the five, a score with no basis |
| `rollup-total` | a tree rollup carrying a summed number, or counting no talent |

`tests/test_talents.py` plants one defect per rule and requires each to go red by
the name in this table.
