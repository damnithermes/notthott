#!/usr/bin/env python3
"""site_gates.py — the site's own gates (Notthott).

What this refuses:

  search-join        a known term returns its names, not NULL — the
                     contentless-FTS trap, asserted against the real query
  search-trap        the fixture really does return NULL when the rowid join
                     is skipped, so `search-join` cannot pass on an empty table
  search-wire        /search renders one results list with item links, and
                     spells, sets, a kind filter and an unknown-kind refusal
  search-golden      /search?q=thunder is byte-identical to the frozen page
  search-suggest     /suggest answers JSON rows the box can open and only those:
                     one per kind, every kind the labels name, every id a row in
                     the read model with that name, exact-then-prefix-then-
                     contains ranking that outranks kind order, no rows for a
                     short or nonsense term, and the plain form still submits
                     `/search` when nothing matches
  search-nameless    a NULL-named row never reaches a page
  item-golden        /item/868 is byte-identical to the frozen page
  bless-unrecognised a blessing refuses a diff carrying any line the case has
                     not declared, so a golden cannot quietly absorb a price,
                     a commenter or a shell change nobody wrote down
  bless-in-ci        the blessing path is unusable on a runner: `--bless` under
                     CI exits 2 by that name and writes nothing
  comments-determinism the Archive is seeded, not sampled: the same page twice
                     is identical bytes, 3-6 comments, the fiction label is in
                     the HTML with no script, a comment cites the page's own
                     facts, two ids draw different commenters, and no % or
                     price appears in the fiction
  comments-isolation a comment never becomes a fact: the tooltip and the plan
                     carry no Archive, ask.py and view.py never import the
                     generator, and the item page does carry it
  cast-bytes         the roster and the looks are the bytes their producers
                     emit: make_cast.py --check and wow-sync's looks.py --check
                     both exit 0 on the committed cast.json and
                     character_looks.json, with the producer named when they
                     drift — a check nobody runs is the defect this closes
  avatar-bake-refuses the bake refuses a member whose look names armour this
                     client cannot draw, instead of writing a bare bust for a
                     plate-wearing warrior: the real driver, run against a
                     fixture slice whose forge answers "encoding key … is not in
                     the local storage", writes no PNG, names the display id and
                     the texture page that failed, leaves the member on the
                     site's class-disc path, and removes a stale render an
                     earlier run left behind; a look that names no armour is not
                     refused on armour; and the bake's own `--verify` goes red on
                     the planted current state — a PNG written for that member
                     with no armour drawn — and on a refused member whose PNG is
                     still in the cache
  avatar-bake-renders a member whose look resolves is drawn, not crashed on: the
                     real driver, run against a fixture slice whose forge can
                     produce the pages, exits 0 with two renders, writes both
                     sizes under the member's names, records it as rendered
                     with the armour it drew, records a second bake as cached,
                     and passes `--verify` — and the pre-fix removal loop,
                     planted in a copy of the driver, is required to die
                     `KeyError` on that same member, so deleting the guard
                     turns the case red
  comment-vocabulary a template's `requires` names a fact its page kind
                     publishes: the vocabulary is `item_facts`/`quest_facts`/
                     `npc_facts`/`spell_facts`/`set_facts` run over a maximal
                     page of each kind, every committed template is read
                     as data and validated against it, the keys the templates
                     rely on must still be produced, and a planted
                     `requires: ["item-nam"]` fails naming the template, the
                     key and the known keys
  comments-silent    a page with no citable fact carries no fiction: an empty
                     document produces no fact, selects zero templates and
                     renders no block for npc, spell or set, so no template may
                     be satisfied by the commenter alone; a template with
                     `requires: []` planted in any of the three files turns the
                     case red naming the kind
  comments-world     a comment's container accepts the item's binding: every
                     template's `institutions` are in `data/world.json`, the
                     phrases a template names match its declaration, a template
                     that assumes a transferable item declares bindings that
                     exclude bop, every item template is satisfied by a real
                     item, and the sweep over every named fixture item (plus one
                     page per binding the fixture lacks) renders zero comments
                     that place an item in a container refusing its binding
  comment-era        a comment's year is true of its page: a Forever-added row
                     (94,964) renders 2026, a client-era row (quest 1) renders
                     only 2004-2006, a row whose origin cannot be pinned renders
                     no year, a template that spells a year is refused by name
                     (`era-literal`), and no rendered year escapes its window
  item-sources       every stored source kind is named in SOURCE_SECTIONS,
                     drops/vendors render in the contract's order even though
                     the fixture stores them out of order, and a source table is
                     drawn only when its row count earns one: one row is a
                     sentence, two or more are the table, zero rows keep the
                     unverified notice
  item-client        the item page shows the client's own quality, item level,
                     vendor price and icon file id beside the build they were
                     read from; an id the table has no row for says unknown and
                     carries none of them, and a disagreement names both sides
  item-client-unavailable an unreadable client table is named as unreadable,
                     never worded as "the client has no row"
  repair-cost        the item page prints the computed repair bill at full
                     durability from the client's durability tables and the
                     read model's max durability — recomputed in the gate
                     from the fixture row — or the named refusal: a stale
                     snapshot with no column, or no extract row; never 0c
  client-block       the client block is fed by the table the build actually
                     carries, and no page prints the machine: nine surfaces
                     sweep clean of `Errno`, `No such file`, `Traceback`,
                     `FileNotFoundError`, an absolute home path, `.csv` and
                     `wow-sync/`; a genuinely missing table names the block
                     without echoing the directory it looked in; the committed
                     export cached once and then pruned renders the same client
                     section from the SQLite; the reader's own reported path
                     exists in the build; and, where the live build is present,
                     one item per quality 0-7 plus 19019 draws the client's
                     quality, item level and icon on disk, never the empty-card
                     state
  item-zero-vendor   a zero vendor price is the client saying "no vendor
                     transaction": the page omits the line instead of quoting
                     0c, in both directions, while a real 20c sale renders
  item-icon          the client's icon reaches the card as /icon/<fdid>.png for
                     an id ItemSparse names and for one it does not; an id the
                     client records no icon for draws the named placeholder; the
                     route serves cached PNG bytes, answers a named placeholder
                     for an id it lacks, and 404s anything that is not one icon;
                     the exporter's resolved/unresolved counts add up
  item-description   the item page draws `items.description`: a stored sentence
                     reaches the page verbatim under a Description heading,
                     markup in one is escaped instead of becoming an element, a
                     trailing CRLF is stripped, a row with no description draws
                     no block (no class of item is suppressed), and the live
                     build's every described row — 232454's redemption text
                     included — carries its own words
  unknown-source-kind an unlisted source kind is named on the page instead of
                     a false "no source recorded" notice
  absence-contract   a fact column names its absence and an optional detail
                     keeps its blank: the damage cell prints the one recorded
                     end instead of "0 - 1 Damage", a drop with no Type, a
                     reward with no Effect and an item card whose subclass is
                     blank carry their pinned placeholders (the last names the
                     type and never the row's class), and the page and the CLI
                     print one absence phrase for the missing effect
  quest-detail       /quest/{id} states objectives, rewards, the XP and
                     reputation the read model pays, the client's description,
                     completion text, provided items and quest flags, the items
                     it asks for and the chain, keeps the stored objective
                     order, names an absent gain instead of drawing a zero, and
                     names the turn-in fee it cannot know instead of inventing
                     one; each client fact is proved by blanking its column
  quest-zone-membership a value under the label Zone is a zone of this build:
                     every Zone cell on the quest, item and NPC pages is a member
                     of the read model's `r_zones` (the map tables' own area
                     list), the quest header names the row's place instead of
                     its QuestSort word, an area QuestSort still reads as the
                     place, and the sort word that is not a place keeps its own
                     Category label on both the header and the reward row
  npc-page           /npc/{id} draws identity, loot, vendor stock and quests
                     from the read model and the KB, links both directions,
                     names an absent section instead of drawing an empty table,
                     never lends a creature the synthesized `source_id = 0`
                     world drop, carries the Archive block below the answer,
                     and 404s an unknown or non-numeric id
  set-page           /set/{id} draws the set's name and profession line, its
                     pieces joined from `item_ids_json` with the item page's
                     links and quality classes, and the threshold rows
                     `db2_item_set_spells` carries in threshold order; a piece
                     or a spell the KB cannot name is printed as unknown, a set
                     with no pieces or no bonuses names the absence, an
                     unreadable piece list is named, the page carries the
                     Archive block below the answer, and an unknown id is a 404
                     that says which set is absent
  set-golden         /set/1 (the live "The Gladiator" row) is byte-identical to
                     the frozen page
  source-chips       every block that shows a number names its tier and its
                     stamp: the item page's client section carries a Game
                     client chip rather than the page's Knowledge base default,
                     a pinned dataset names itself, every chip links /thanks
                     and the precedence order, the page heading and the footer
                     carry none, and the hover fragment carries the availability
                     chip and no source line
  availability-badge the item card answers where it can be got before the click:
                     vendor and drop counts (868), quest only (19019), an empty
                     index (11726), a synthesized world-drop aggregate named as
                     an aggregate, a duplicate source counted once, the drop
                     rate worded "up to" and attributed to the server table,
                     and the same chip in the hover card
  availability-honesty a page never says "no known source": the chip on an item
                     with zero `item_sources` rows reads the pinned sentence
                     ("source not recorded in this build"), the renderer holds
                     the same sentence once, the old string appears nowhere on
                     the page or its hover card, the page never carries both it
                     and "Source is unverified", and an aggregate-only item
                     keeps its own chip and notice unchanged
  prove-page         page + claim construction proof and named cannot-prove index
  prove-golden       the item construction proof is byte-compared
  receipt-line       the footer receipt is the committed projection, not a
                     hand-written mapping: receipts.py --check matches both
                     tables, every shipped page's receipt carries its entry
                     points and gates as GitHub links, the item page's data
                     stamp is on the receipt, and a prose page says it has no
                     game data instead of inventing an age
  release-line       the footer's release identity is the committed projection:
                     release.py --check matches VERSION and RELEASES/NAMES.md,
                     every shipped page draws that one sentence exactly once,
                     and a hand-edited projection turns the case red
  absence-literal    an absent value is named, not printed as a plausible one:
                     six documents (client export null, server log with no
                     digest or size, quest with no sharable bit, route with no
                     startable flag, turn-in with no name or zone-differs flag,
                     dump row with no name, roster member with no colour) render
                     through the live view and renderer, each surface says its
                     own judged sentence, and no page carries `None`, `nan`,
                     `sha256 None`, a `0 bytes` for an absent size, a `?`
                     placeholder or the grey fallback disc; the two sanctioned
                     phrase tables (`absence.py` and `view.ABSENT_TEXT` for the
                     auction documents) are the only ones in wow-site, so a
                     third cannot grow beside them
  spell-page         /spell/{id} draws the row's own name, subtext, description,
                     duration, cooldown, level band, category, dispel and
                     mechanic, each only when the row carries it; the effect rows
                     are in effect-index order with an effect's item linked when
                     `items` names it and printed by id when it does not; the
                     item sets whose bonuses name the spell are listed; a spell
                     with no effects names the absence, the page carries the
                     Archive block below the answer, an unreadable KB is a
                     named unavailable page, and an unknown or non-numeric id is
                     a 404 that says which spell is absent
  spell-golden       /spell/1022 (the live "Blessing of Protection" row) is
                     byte-identical to the frozen page
  client-markup-in-prose  no page the fixture serves prints the client's own
                     template markup: the spell resolver fills `$d`, `$sN` and a
                     referenced spell's fields from the rows it draws and names
                     every construct no row answers in words, and the one scan
                     covers every route rather than the spell page alone
  view-completeness  every schema id maps to blocks; unknown ids and unknown
                     block kinds raise instead of dumping raw JSON
  character-panel    /character/{slug} renders professions, the quest log and
                     its source, and never dates the capture with `.lastsynced`
  character-armory   a folder imported from the armory says the armory has no
                     quest log instead of printing a zero
  character-unknown  no quest file and no `.quests-source` reads as unknown, not
                     as armory, and an outdated capture is labelled
  character-slug     an unknown, empty or non-slug character path is a 404
  character-reputation a persisted reputation table renders faction, standing
                     and value; its absence is named as missing data
  character-reputation-file the dump's own `<given>-reputations.json` is read,
                     and it wins over a `reputation` key on the armory document
  upload-plan        /upload reads a real capture in memory and lists every
                     character in it; nothing is stored and nothing is written
  upload-refusals    every hostile dump produces its named refusal as a page,
                     never a traceback and never an unbounded read
  upload-bounds      the body, character-count, nesting-depth and wall-clock
                     caps each trip on a fixture built to exceed it
  upload-no-writes   the request path contains no write call, and a tree hash of
                     wow-character/ and the module is identical across requests
  upload-no-exec     no file under wow-site — or the importer's reader — reaches
                     for eval/exec/compile/lupa; a dump is parsed as data only
  plan-page          /plan dispatches the real planner, renders the plan lines,
                     the book share, the snapshot age and the one-market caveat
  plan-golden        /plan is byte-identical to the frozen plan page
  plan-refusals      every named engine refusal is a page: the code from
                     AH-CONTRACT.md, a 409, no traceback, no guessed plan
  plan-report        /plan?report=1 renders the report's headline and the
                     report's own `as_of`, not the plan's snapshot block
  plan-crash         a planner that dies with a traceback on stderr is a 503
                     page: no traceback and none of the engine's internals
  plan-readonly      the dispatch is a list with --out on the null device, the
                     data root is unchanged across requests, and both wow-site
                     connections are PRAGMA query_only
  flips-page         /flips draws the margin screen: cost, both nets, the purse
                     and market caps, the age and the professions' stats
  flips-refusals     a refused margin request is the engine's named code on a
                     409, never a table of unpriced crafts
  flip-scan-page     /flip-scan draws its matches and the floor it applied; an
                     empty screen says the filter found nothing; the same page
                     carries the vendor section over one snapshot, and the
                     /vendor-watch alias answers its bytes
  vendor-watch-page  /vendor-watch draws the flips with the vendor source and
                     its own age; one section refusing by name (an undated
                     price file, a missing flip engine) leaves the other
                     section drawn at 200, and 409 is for both refusing
  provenance-agreement a page cannot state a stamp and deny it: on every page
                     whose own copy carries a snapshot, build or fetch stamp,
                     no provenance detail on that page may say the same stamp
                     is unrecorded, every auction screen repeats its snapshot
                     stamp in a block chip, and one fact has one answer
                     (t_b24bd066, t_f5a0901c)
  absence-phrases    a document's null is a phrase, never a number: the four
                     auction screens and the timeline name a missing count,
                     flag, ratio, age or version instead of printing 0,
                     "learn needed", 0%, 25 minutes or the build id
  screens-readonly   the three screens dispatch a list argv without --out and
                     leave the data root byte-identical
  tooltip            the tooltip endpoint is a fragment; the item page is not
  leveling-route     a level alone reaches the route page; no other character's
                     quest log is borrowed to fill the open-quests half
  leveling-quests    a supplied character turns the open-quest list on, from that
                     character's own completed-quests file
  leveling-refusals  every request refusal is a named code on a rendered page,
                     and a host with no route model refuses by name too
  leveling-turnins   turn-ins render from end-NPC spawns; a bad id list is a
                     named refusal and an unreadable pack is a page, not a crash
  leveling-golden    the leveling page is byte-identical to the frozen page
  ask-menu           a line that matches nothing draws the menu, and the menu
                     is exactly the manifest's routed capabilities less /ask
                     itself — every row's phrasing parses back to its intent
  ask-reason         every /ask outcome carries a closed-set `data-reason` on
                     the answer region — answered, refused (missing field or
                     unreadable line) and the search fall-through — with the
                     route's filled facets in `data-slot`, and the prose is
                     byte-identical to the same route's own page
  ask-choice         a line that fits two intents offers both as a choice,
                     dispatches nothing, and turns a name into an id by search
  ask-missing        a matched line with a field missing names the field, shows
                     the line that completes it, and carries the intent in the
                     form so "43" finishes "what next" without a repeat
  ask-slots          a level is a level only when the line says so, a bare
                     number inside 1-60 names all three pages that take it, a
                     profession is one the recipe database carries, a realm may
                     contain spaces, and 500g is never a level
  ask-intent:<name>  one case per visitor intent in the manifest: the line a
                     player would type, the schema id /ask must draw, the line
                     on that page that makes the answer that answer, and the
                     blocks identical to what the intent's own route draws;
                     the three auction screens answer with the menu that names
                     the fields no phrasing carries
  ask-acquire        the acquisition question — "where do I get <name>" — is
                     the search intent's, not the menu's: it draws the results
                     page with the item's name and href, and its blocks are
                     byte-identical to /search?q= for the same name
  ask-golden         the page /ask draws for itself is byte-identical to the
                     frozen copy, and two renders agree
  chat-page          /chat with nothing asked draws the quoted column and one
                     box: a plain GET to /chat, no hidden turn, and the clear
                     control hidden because only a script can keep its promise
  chat-turns         three lines produce three documents, each the blocks its
                     own route draws less the box the column owns; `?q=` alone
                     is exactly one turn, which is the page without a script
  chat-share         a `?t=` link renders every turn in the server's own bytes,
                     the fragment a live append receives is byte-identical to
                     that turn on the page, and the same link twice agrees
  chat-boundary      a turn boundary carries the question, never a slot of its
                     own: "43" completes "what next" once and a second "43" is
                     the three-way choice, a follow-up's level does not leak
                     into the next turn, and the column keeps its last 20 turns
  chat-media         the column fetches nothing from another host, its script
                     names no remote host, and the page's weight is measured —
                     the hand-written four capped as before, the vendored
                     stylesheet counted and proved against the vendor manifest
  omnibar            one shell box dispatches through the closed intent list
  shell-landmarks    the shell's `nav` landmark and `/chat`'s native `<dialog>`
                     are in the rendered bytes on every surface: one nav labelled
                     `site`, the skip link first inside it, both doors in order,
                     a `main` to land on, `showModal()` and no vendored script
  ask-addon          the install question, in three phrasings, reaches the
                     addon page, and that page is held to the addon's README:
                     every load-bearing fact on it, in the README's order, and
                     no download link the site cannot honour
  voice-copy         the four owner-voiced blurbs — the refusal paragraph, the
                     upload page, the addon page and the market screens — are
                     TOML files, and each page carries its file's words
                     verbatim with no system copy left in Python
  about-page         /about answers with no database: the prose is the one TOML
                     file verbatim, the portrait is the cropped render cache
                     (and a named 404 when this host has none), the nameplate
                     agrees with the armory snapshot, the line under the
                     portrait is the cache's own fetch stamp (and says so when
                     the sidecar has none), and the stylesheet keeps the fade
                     and the sub-900px stack
  http-smoke         routes answer on a real socket, static files included
  link-resolution    every internal link a visitor can click on the fixed seed
                     pages answers a page, `/roadmap` links only routes this tree
                     can serve, a `/timeline` row links only an item page that
                     exists, and a link that must be dead carries a pinned reason
                     as visible text — the checks and their canaries are
                     `testing/link_gate.py`, and this case is the pipeline's
                     entry point against the same fixture server as every other
  roadmap-page       /roadmap draws the doc's themes and order, each item in one
                     of four public states, a route only on a shipped item and
                     byte-for-byte from the snapshot, no card id and no date, and
                     Not doing with its reasons; the snapshot itself is never
                     byte-goldened, because it moves on every refresh
  timeline-token-wrap every unbreakable token of 32+ characters on /timeline sits
                     in an element whose class chain carries a mid-token break
                     (a served sha256 is one such token), because no page can be
                     measured at 390px while the browser cannot fold its text
  quality-colours    the eight quality tiers keep eight colours: theme-2006.css,
                     tokens.css and tooltip.css each give every tier its own hue,
                     no tooltip rule selects two quality classes at once, and the
                     theme's --legendary is not --epic — a colour is the tier's
                     only channel, so a shared one is a false claim
  quality-paint      the value side of quality-colours: 0-7 wear their class and
                     their word on every renderer, and so does the search box's
                     row — worn by its script under the `q-` convention — and a
                     quality the client did not record wears neither: no `q-`
                     class, no tier name, an honest empty data-quality — because
                     "unrecorded" is the absence of a tier, not tier 1
                     (t_a24dd080)
  imports            wow-site imports stdlib, itself, and the packages the
                     vendoring manifest names — nothing installed, ever
  mapping-coverage   every fixed map a renderer looks a datum up in covers the
                     pinned build's values, or a declared exemption proves the
                     row is never drawn and the renderer still excludes it: an
                     uncovered quality on a named row, a client `$X…;` token
                     stripped to its argument, a ledger table or roadmap state
                     with no name, and an exemption whose count moved each turn
                     it red
  unavailable        a missing read model is a 503, not a traceback
  shape-vs-host      a committed document that fails its shape is a 503 naming
                     the document and the missing key, a database this host
                     cannot read keeps the read-model message, and every
                     committed document in the tree passes the same declaration
  gaps-matrix-agreement a section of `/gaps` that names a capability states the
                     state its `CAPABILITIES.md` row carries: the section
                     declares the rows it is about, every declared row is named
                     in its prose and agrees with `shipped` or `not-yet` plus
                     the card id, and a route or schema id the section did not
                     declare is refused
  doc-canary-count   the docs that document these two gates — the three
                     wow-site docs and capability_gate's own docstring — quote
                     the number their tool plants today when they quote one at
                     all, so the prose cannot age in silence when a canary is
                     added
  wow-site-capability-census the frozen wow-site capability registry
                     (`WOW_SITE_CAPABILITIES` in `testing/process_watchdog.py`)
                     is exactly the set of `wow-site/*.py` files declaring a
                     top-level `BINDINGS` (AST-scanned, by Cubert verdict C,
                     t_60f733ed): an unregistered-BINDINGS file and a
                     registered-but-gone/BINDINGS-less path each fail by name,
                     so a wow-site capability gains or sheds classification
                     only through the registry on a wow-site PR

The leveling cases run the real `wow-leveling` CLIs against the committed
`gps-canary` and `quest-pack-canary` slices, with `NOTTHOTT_HOME` and
`WOW_FOREVER_POLESTAR_DATA` set per request. The vendored polestar checkout is
gitignored, so without those slices a clone could only ever test a refusal.

`--self-test` plants one defect per critical case in a throwaway copy and
requires the case to fail. A gate that cannot be shown to fail guards nothing.

A golden is regenerated by `--bless <case>`, never by a dump: it draws the page
the check draws, prints a unified diff and writes it beside the run, and refuses
(`bless-unrecognised`) any changed line the case has not declared in
`GOLDEN_CASES`. Only a second run, naming that diff with `--confirm-diff`,
writes the page — the step where a person looks. Under `CI` the command refuses
by name (`bless-in-ci`), so a runner can never bless what a reviewer never read.

Run: python3 testing/site_gates.py            (fixture data, what CI runs)
     python3 testing/site_gates.py --live     (also searches the live read model)
     python3 testing/site_gates.py --bless item-golden
     python3 testing/site_gates.py --bless item-golden --confirm-diff item-golden.diff
"""
from __future__ import annotations

import argparse
import ast
import difflib
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import traceback
import urllib.error
import urllib.request
from contextlib import contextmanager, redirect_stdout
from html import escape as escape_text, unescape
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, NamedTuple, NoReturn

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODULE = ROOT / "wow-site"
DEFAULT_FIXTURE = ROOT / "testing" / "fixtures" / "chat-read-model"
DEFAULT_CHARACTER_FIXTURE = ROOT / "testing" / "fixtures" / "character-state"
DEFAULT_DUMP_FIXTURE = ROOT / "testing" / "fixtures" / "dumps" / "Notthott-fixture.lua"
# The same capture as the addon wrote it before the rename, root `HermesAddonDB`.
# Committed so the upload's back-compat is a case in this gate, not a claim.
LEGACY_DUMP_FIXTURE = ROOT / "testing" / "fixtures" / "dumps" / "HermesAddon-fixture.lua"
GPS_CANARY = ROOT / "testing" / "fixtures" / "gps-canary"
QUEST_PACK_CANARY = ROOT / "testing" / "fixtures" / "quest-pack-canary"
# The client build the axis, armour and item cases are answered from. It is a
# fixture shaped like an export directory, not a copy of one: the real tables
# are 14.7 MB of a local install and never enter this tree (ATTRIBUTION.md).
# `read/` carries two windows and `looks/` the roster the looks producer draws.
CLIENT_FIXTURE = ROOT / "testing" / "fixtures" / "client-build"
CLIENT_READ = CLIENT_FIXTURE / "read"
CLIENT_LOOKS = CLIENT_FIXTURE / "looks"
CLIENT_FIXTURE_BUILD = "1.60.1.71139"
IMPORTER = ROOT / "wow-sync" / "router" / "scripts" / "wow_character_sync.py"
CLIENT_ICONS = ROOT / "wow-sync" / "router" / "scripts" / "client_icons.py"
# The reader the site answers client facts with. The gate runs it for its own
# checks and builds the cache-only fixture with it, so a reader/producer
# disagreement is measured against the producer, not assumed.
CLIENT_ITEMS = ROOT / "wow-sync" / "router" / "scripts" / "client_items.py"
CLIENT_TABLES_REL = Path("wow-sync/databases/polestar/data/sources/client-tables")
GOLDEN_ITEM = 868
GOLDEN_LEVELING = "leveling-48-alliance.html"
ORDERING_ITEM = 4242
# The item whose only sources are quest-only drops: the shape the KB's upstream
# builder loses. Its rows live in the read model's overlay, from a pinned
# dataset, so they are drawn only when the overlay is read.
QUEST_ONLY_ITEM = 20028
# The fixture item with zero `item_sources` rows and no overlay row: the shape
# 11,690 live item pages had, where the chip used to call the item sourceless.
ZERO_ROW_ITEM = 11726
# The provenance the fixture overlay rows carry: the page must print it, and a
# row whose provenance could not be printed would not be in the table at all.
OVERLAY_SHA256 = hashlib.sha256(b"chat fixture item_source").hexdigest()
# The icon pipeline's three answers, all real ids in the committed exports:
# 19019 has an ItemSparse row and icon 135349; 868 has no ItemSparse row (TACT
# encrypted) and still has icon 133488 in Item.csv; 19972 is named and the client
# records IconFileDataID 0 for it, so its page must draw the placeholder.
ICON_ITEM = 19019
ICON_ONLY_ITEM = GOLDEN_ITEM
NO_ICON_ITEM = 19972
# Two real ids the committed ItemSparse export answers, pinning the one rule for
# a zero vendor price: 264908 records no vendor transaction in either direction,
# 258882 is a real 20c sale and a 1s 4c purchase.
ZERO_PRICE_ITEM = 264908
PAID_PRICE_ITEM = 258882
# The description case. 232454 is the live row the reading pass found — quality
# 7, "Emblem of the Wild Gods", whose redemption sentence no page drew — and
# 215129 is the one live row whose description keeps a trailing CRLF.
DESCRIPTION_ITEM = 232454
DESCRIPTION_TEXT = ("Proof of assisting the Shadowtooth Emissary. Redeemable at "
                    "the Rune Broker in capital cities.")
# A stored description is the server's text, not markup: this one carries the
# characters a page has to escape, in the shape live row 286274 has them.
DESCRIPTION_MARKUP = ("<You sense the ringing of three tones in your head, the "
                      "third barely audible under the others' din.>")
# A fixture item with no description at all: the page must draw no block for it.
NO_DESCRIPTION_ITEM = 11726
PLAN_GOLDEN = "plan-canary.html"
SET_GOLDEN = "set-1.html"
# Set 1 is the live `db2_item_sets` row this host answers first
# (`select set_id, name from db2_item_sets order by set_id limit 1`), and the
# fixture carries it verbatim: "The Gladiator", six pieces, thresholds 2-5.
GOLDEN_SET = 1
SPELL_GOLDEN = "spell-1022.html"
# Spell 1022 is the live `db2_spells` row "Blessing of Protection": rank 1,
# 6000 ms duration, 300000 ms cooldown, level band 10, category
# "Invulnerability (Other)", dispel Magic, mechanic invulnerable, two effect
# rows. The fixture carries it verbatim.
GOLDEN_SPELL = 1022
# The spell page's other states, each a real live row the fixture mirrors:
# 9331 is named by two sets in the fixture; 3759's effect names item 4242,
# which `items` holds; 2657's names 2840, which it does not; 6671 has no
# effect rows at all.
SPELL_GRANTED = 9331
SPELL_ITEM = 3759
SPELL_ITEM_MISSING = 2657
SPELL_NO_EFFECTS = 6671
# The search page's frozen bytes: /search?q=thunder, the mixed item+quest
# document the fixture has always answered, now carrying the kind filter.
SEARCH_GOLDEN = "search-thunder.html"
THANKS_GOLDEN = "thanks.html"
TIMELINE_GOLDEN = "timeline.html"
# A 1x1 transparent PNG: the gate needs bytes with the right signature and
# content type, not a character portrait. The real crop is exercised by the
# wow-sync render script's own checks.
ABOUT_TINY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c63000100000500010d0a2db40000000049454e44ae426082")
# The corpus cases the slot card signs off on, by id. The gate requires them to
# exist and to pass, so a case deleted from the corpus is a red gate rather than
# a quietly smaller test suite.
SLOT_CASE_IDS = (
    "slot-bare-item-id", "slot-bare-quest-id", "slot-bare-number-is-also-a-level",
    "slot-level-at", "slot-level-word", "slot-level-lvl",
    "slot-slug-lowercase", "slot-slug-display-case", "slot-slug-discriminator",
    "slot-professions-and", "slot-professions-plus", "slot-professions-shorthand",
    "slot-profession-not-in-database", "slot-realm-with-spaces",
    "slot-gold-with-space", "slot-gold-is-not-a-level", "slot-faction-optional",
)
EXPECTED_SCHEMAS = ("search-results", "item-page", "item-tooltip", "quest-page",
                    "npc-page", "set-page", "spell-page",
                    "character-page", "dump-plan", "leveling-plan",
                    "quest-endpoints", "drafted-guide", "wow-auction-plan/1",
                    "wow-auction-report/1", "wow-auction-flips/1",
                    "wow-auction-flip-scan/1", "wow-auction-vendor-watch/1",
                    "wow-auction-professions/1",
                    "ask-menu", "chat-page", "addon-install", "about-page",
                    "thanks-page", "how-page", "prove-page", "gaps-page", "timeline-page",
                    "roadmap-page",
                    "stats-dashboard/1",
                    "pulse-page",
                    "npc-map-page",
                    "not-found", "unavailable")
LOCAL_MODULES = {"search", "view", "render", "server", "character", "dump",
                 "lua", "leveling", "drafted", "quest", "ask", "slots", "absence",
                 "clientdata", "icons", "renders", "comments", "avatars",
                 "possession", "credits", "receipts", "release", "miss", "shape",
                 "model_renders", "map_cache", "repair", "map_render",
}
EXEC_NAMES = {"eval", "exec", "compile", "__import__", "open"}
LUA_EVAL = ("loadstring", "load(", "dofile", "require(", "lupa")

import auction_plan_fixture as plan_fixture  # noqa: E402  (testing/ harness)


class CaseFailure(Exception):
    def __init__(self, case, expected, got, artifact=None):
        super().__init__(case)
        self.case = case
        self.expected = expected
        self.got = got
        self.artifact = artifact


def sha256(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _fail(case, expected, got, artifact=None) -> "NoReturn":
    raise CaseFailure(case, expected, got, artifact)


def _artifact(body, suffix=".html"):
    handle = tempfile.NamedTemporaryFile(prefix="chat-gate-", suffix=suffix,
                                         delete=False)
    handle.write(body)
    handle.close()
    return handle.name


def _get(port, path):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type", ""), error.read()


class Context:
    def __init__(self, module_dir, fixture, server, view, search, html,
                 character_fixture=None, character=None, dump=None, lua=None,
                 dump_fixture=None, auction=None, quest=None, ask=None,
                 credits=None, client_fixture=None, receipts=None, shape=None):
        self.module_dir = module_dir
        self.fixture = fixture
        self.read_db = fixture / "read.db"
        self.character_fixture = character_fixture or DEFAULT_CHARACTER_FIXTURE
        self.server = server
        self.view = view
        self.search = search
        self.html = html
        self.character = character
        self.dump = dump
        self.lua = lua
        self.dump_fixture = Path(dump_fixture or DEFAULT_DUMP_FIXTURE)
        self.auction = auction
        self.quest = quest
        self.ask = ask
        self.credits = credits
        self.receipts = receipts
        self.shape = shape
        self.client_fixture = Path(client_fixture or CLIENT_FIXTURE)


# ---------------------------------------------------------------- search

def case_search_join(ctx):
    conn = ctx.search.connect(ctx.read_db)
    try:
        document = ctx.search.search(conn, "thunderfury")
    finally:
        conn.close()
    names = [entry.get("name") for entry in document["items"]]
    if not names:
        _fail("search-join", "at least one item for 'thunderfury'", "no rows")
    if any(not name for name in names):
        _fail("search-join", "every row carries a name", f"NULL names: {names}")
    ids = [entry["id"] for entry in document["items"]]
    if ids[:2] != [19019, 17802]:
        _fail("search-join", "exact match first, then the longer name",
              f"order {ids}")
    if not document["quests"]:
        _fail("search-join", "the quest index joins too", "no quest rows")


def case_search_trap(ctx):
    conn = ctx.search.connect(ctx.read_db)
    try:
        row = conn.execute(
            "SELECT rowid AS id, name FROM items_fts "
            "WHERE items_fts MATCH ? LIMIT 1", ('"thunderfury"',)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        _fail("search-trap", "a contentless hit", "no hit in items_fts")
    if row["name"] is not None:
        _fail("search-trap",
              "contentless FTS returns NULL for a selected column",
              f"got {row['name']!r} — the fixture is not contentless, so "
              "search-join proves nothing")


def case_search_nameless(ctx):
    conn = ctx.search.connect(ctx.read_db)
    try:
        nameless = conn.execute(
            "SELECT count(*) AS n FROM r_items WHERE name IS NULL OR name = ''"
        ).fetchone()["n"]
        document = ctx.search.search(conn, "thunder")
    finally:
        conn.close()
    if nameless == 0:
        _fail("search-nameless", "the fixture keeps a NULL-named row",
              "no nameless rows, so the check is blind")
    if any(not entry.get("name") for entry in document["items"]):
        _fail("search-nameless", "no nameless result", "a NULL name reached the document")


def _read_model_built_at(ctx):
    """The read model's own built_at, read from the file the page is served from.

    A receipt that prints a date is a claim about this row. Reading it here
    rather than quoting a frozen sentence means a rebuilt read model that
    disagrees with the page is a named finding, not a silent agreement.
    """
    conn = sqlite3.connect(f"file:{ctx.read_db}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT value FROM read_model_meta WHERE key = 'built_at'").fetchone()
    finally:
        conn.close()
    return row[0] if row else ""


def case_omnibar(ctx):
    """One shell form and the existing parser's routes, through a real socket.

    Also the front door's contract: its footer is the count and the disclaimer
    and nothing else, the receipt stays on the pages that prove the site's
    construction, and any date a receipt prints is the read model's own
    `built_at` from the file.
    """
    import http.client
    from dataclasses import replace
    from urllib.parse import urlencode
    problems = ctx.ask.example_problems()
    if problems:
        _fail("omnibar-examples", "name-shaped examples", "; ".join(problems))
    planted = [replace(intent, examples=("item 19019",))
               if intent.name == "item" else intent for intent in ctx.ask.INTENTS]
    if not any("item: bare entity integer" in problem
               for problem in ctx.ask.example_problems(intents=planted)):
        _fail("omnibar-examples", "a named refusal of a planted bare integer", "blind")
    # Synthetic ties need no mutation of the committed read model/counts.
    import sqlite3
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE r_quests (id INTEGER, name TEXT)")
    conn.executemany("INSERT INTO r_quests VALUES (?, ?)",
                     ((1, "Twin Quest"), (2, "Twin Quest"),
                      (3, "Long Prefix Quest"), (4, "Prefix")))
    for term, want in (("Twin Quest", None), ("twin", None),
                       ("Prefix", 4), ("Long Prefix", 3)):
        result = ctx.ask.parse("turn in " + term, read_conn=conn)
        got = result.slots.get("ids")
        if got != (str(want) if want else None):
            _fail("omnibar", f"{term!r} resolves to {want}", str(result))
    conn.close()
    conn = ctx.search.connect(ctx.read_db)
    try:
        for line, ident in (("turn in brew", "100"),
                            ("item blessed", 19019),
                            ("turn in zzzznotaquest", None)):
            result = ctx.ask.parse(line, read_conn=conn)
            if ident is not None and ident not in result.slots.values():
                _fail("omnibar", f"FTS name ranking for {line}", str(result))
            if ident is None and result.slots != {"q": "zzzznotaquest"}:
                _fail("omnibar", "unknown term preserved without shortened lookup", str(result))
    finally:
        conn.close()
    server = ctx.server.make_server("127.0.0.1", 0, ctx.read_db, ctx.read_db,
                                    quiet=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        routes = (
            ("thunderfury", "/search?q=thunderfury"),
            ("item 19019", "/item/19019"),
            ("what next at 43", "/plan/leveling?level=43"),
            ("where do i turn in 5538", "/plan/turnins?ids=5538"),
            ("where do i turn in Thunderbrew", "/plan/turnins?ids=100"),
            ("where do i turn in zzzznotaquest", "/search?q=zzzznotaquest"),
            ("item Ardent Custodian", "/item/868"),
            ("npc Brontus", "/npc/5827"),
            ("map for Brontus", "/npc/5827/map"),
            ("spell Fireball", "/spell/133"),
            ("set The Gladiator", "/set/1"),
            ("zzzz", "/search?q=zzzz"), ("", "/"),
            ("what next", "/ask?q=what+next"),
            ("a" * 241, "/search?q=" + "a" * 240),
        )
        for line, target in routes:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            conn.request("GET", "/go?" + urlencode({"q": line}))
            response = conn.getresponse()
            status, headers = response.status, dict(response.getheaders())
            response.read()
            conn.close()
            if status != 302 or headers.get("Location") != target:
                _fail("omnibar", f"{line!r} -> 302 {target}",
                      f"{status} {headers}")
        pages = {}
        for route, value in (("/", ""), ("/search?q=thunder", "thunder"),
                             ("/item/868", ""), ("/ask", ""),
                             ("/prove?page=/item/868", ""),
                             ("/ask?q=item+868", "item 868")):
            status, _, body = _get(port, route)
            text = body.decode("utf-8")
            pages[route] = text
            header = text.split("</header>", 1)[0]
            if status != 200 or text.count('role="search"') != 1:
                _fail("omnibar", f"one search form on {route}", str(status))
            for field in ('action="/go"', 'maxlength="240"',
                          'value="' + value + '"', 'method="get"'):
                if field not in header:
                    _fail("omnibar", f"shell on {route} carries {field}", header)
            if route == "/":
                if 'placeholder="Where do I turn in Bitter Rivals?"' not in text:
                    _fail("omnibar", "a name-shaped example from ask.py", header)
                # The footer is allowed on purpose: it carries the read-model
                # line numbers_gate pins to `/`. Chrome is what the lock hides.
                for forbidden in ('<nav', 'class="notice',
                                  'class="container"', '<button'):
                    if forbidden in text:
                        _fail("omnibar", "a blank front door", forbidden)
                if text.count('class="tagline"') != 1 or text.count('type="search"') != 1:
                    _fail("omnibar", "one tagline and one field", text)
                # The front door ends on the count, the disclaimer and the
                # AGPL source offer. The build and gate receipt is the proof
                # pages' job, so no file layout reaches this page in any form;
                # the source link is a licence obligation, not a receipt, and
                # §13 wants it on the page a visitor arrives on.
                footer = text[text.find("<footer"):]
                lines = re.findall(r"<p[^>]*>(.*?)</p>", footer, re.S)
                want = ("Read model: 15 items · 3 quests · 4 NPCs",
                        "Data from the WoW Forever database. Not affiliated "
                        "with Blizzard Entertainment.",
                        '<a class="source" href="https://github.com/ianweedlun/'
                        'notthott" rel="noopener noreferrer">Source, issues and '
                        'suggestions: github.com/ianweedlun/notthott</a>')
                if tuple(lines) != want:
                    _fail("omnibar", "the front door's footer is the count, the "
                          "disclaimer and the source offer, and nothing else",
                          str(lines))
                for forbidden in ("testing/", ".py", "Built by", "checked by",
                                  'class="receipt"', 'class="release"'):
                    if forbidden in text:
                        _fail("omnibar", "no build or gate name on the front door",
                              forbidden)
            elif route in ("/item/868", "/search?q=thunder"):
                if text.count('<a class="nav-link"') != 4:
                    _fail("omnibar", "four result-page nav links", route)
        # The receipt is not deleted: the result page and the proof page keep
        # exactly what they printed, while the front door carries none.
        for route in ("/item/868", "/search?q=thunder", "/prove?page=/item/868"):
            if "testing/" not in pages[route]:
                _fail("omnibar", f"the receipt still prints on {route}", "absent")
        prove = pages["/prove?page=/item/868"]
        if "The page for /item/868 is assembled by" not in prove \
                or "How it is made" not in prove:
            _fail("omnibar", "the per-page construction receipt on /prove",
                  prove[:400])
        # A date on a receipt is the read model's own built_at, from the file
        # the page was served from. A rebuilt read model that disagrees with the
        # printed stamp is a named finding, never a silent agreement.
        built_at = _read_model_built_at(ctx)
        if not built_at:
            _fail("omnibar", "a built_at in the read model's meta", "absent")
        for route in ("/item/868", "/search?q=thunder"):
            receipts = RECEIPT_LINE.findall(pages[route])
            if len(receipts) != 1:
                _fail("omnibar", f"one receipt on {route}", str(len(receipts)))
            stamps = re.findall(r"read model built\s+([0-9T:\-]+Z)", receipts[0])
            if stamps and stamps[0] != built_at:
                _fail("omnibar", f"{route}'s receipt prints the read model's own "
                      f"built_at {built_at}", "; ".join(stamps))
            if "Built " + built_at not in pages[route]:
                _fail("omnibar", f"{route}'s own stamp matches the file",
                      built_at)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def case_search_wire(ctx):
    server = ctx.server.make_server("127.0.0.1", 0, ctx.read_db, ctx.read_db,
                                    quiet=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        status, _, body = _get(port, "/search?q=thunder")
        text = body.decode("utf-8")
        if status != 200:
            _fail("search-wire", "200 for /search", str(status))
        if "Thunderfury, Blessed Blade of the Windseeker" not in text:
            _fail("search-wire", "the matched name", text[:300])
        if 'href="/item/19019"' not in text or 'data-item-id="19019"' not in text:
            _fail("search-wire", "an item link to /item/19019", text[:600])
        if "None" in text:
            _fail("search-wire", "no NULL leaked as text", "page contains 'None'")
        short_status, _, short_body = _get(port, "/search?q=th")
        if short_status != 200 or b"at least 3 characters" not in short_body:
            _fail("search-wire", "a short term gets a notice",
                  f"{short_status} {short_body[:200]!r}")
        empty_status, _, empty_body = _get(port, "/search?q=zzzznotathing")
        if empty_status != 200 or b"No results" not in empty_body:
            _fail("search-wire", "an unmatched term gets an empty state",
                  f"{empty_status} {empty_body[:200]!r}")
        # Richer search: the same box finds spells and sets and reaches their
        # own pages. "gladiator" names set 1 and a spell, so the default page
        # carries both kinds.
        mixed_status, _, mixed = _get(port, "/search?q=gladiator")
        mixed_text = mixed.decode("utf-8")
        if mixed_status != 200:
            _fail("search-wire", "200 for a mixed term", str(mixed_status))
        if 'href="/spell/1314795"' not in mixed_text:
            _fail("search-wire", "a spell result links to /spell/1314795",
                  mixed_text[:600])
        if 'href="/set/1"' not in mixed_text:
            _fail("search-wire", "a set result links to /set/1", mixed_text[:600])
        spell_status, _, only_spells = _get(port, "/search?q=gladiator&kind=spells")
        only_text = only_spells.decode("utf-8")
        if spell_status != 200 or 'href="/spell/1314795"' not in only_text:
            _fail("search-wire", "kind=spells keeps the spell row", only_text[:400])
        if 'href="/set/1"' in only_text or 'href="/item/11729"' in only_text:
            _fail("search-wire", "kind=spells drops every other kind",
                  only_text[:600])
        bad_status, _, bad = _get(port, "/search?q=gladiator&kind=toasters")
        bad_text = bad.decode("utf-8")
        if bad_status != 400:
            _fail("search-wire", "400 for an unknown kind", str(bad_status))
        if 'data-refusal="unknown_kind"' not in bad_text:
            _fail("search-wire", "a named unknown-kind refusal", bad_text[:400])
        for kind in ("items", "quests", "npcs", "spells", "sets"):
            if f"kind={kind}" not in bad_text:
                _fail("search-wire", f"the refusal lists {kind}", bad_text[:600])
        for hostile in ("*", '"', "OR", "NEAR(", "-", "%"):
            status, _, body, _ = ctx.server.respond(
                "/search", {"q": [hostile]}, ctx.read_db, ctx.read_db)
            if status != 200:
                _fail("search-wire", f"200 for {hostile!r} (user input)", f"{status}")
            if b"Traceback" in body:
                _fail("search-wire", f"no traceback for {hostile!r}", body[:200])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def case_search_golden(ctx):
    """The results document is frozen: a change to its bytes is deliberate."""
    _check_golden(ctx, "search-golden")


# The read-model table each search kind's rows live in. `search-suggest` reads
# it back, so a suggestion naming an id the model does not hold is a red gate.
SUGGEST_TABLES = {
    "items": "r_items",
    "quests": "r_quests",
    "npcs": "r_npcs",
    "spells": "r_spells",
    "sets": "r_sets",
}


def case_search_suggest(ctx):
    """`/suggest?q=` offers the rows the box can open, and only those.

    A known term answers JSON with at most `SUGGEST_LIMIT` rows, one per kind,
    every kind one `SEARCH_KIND_LABELS` names, and every id a row of that kind
    in the read model carrying that name; the same request twice is the same
    bytes. Ranking is the search's own tiers — exact name, then prefix, then a
    contains match — and the tier outranks the kind's place in the label order,
    proved on a copy whose three kinds are renamed to be exactly those tiers.
    A short term and a nonsense term answer no rows, and the page still carries
    the plain form and its script, so a visitor with no match lands on
    `/search`'s own "No results" exactly as before.
    """
    def ask(term):
        response = ctx.server.respond("/suggest", {"q": [term]},
                                      ctx.read_db, ctx.read_db)
        if response.status != 200:
            _fail("search-suggest", f"200 for /suggest?q={term!r}",
                  f"{response.status} {response.body[:200]!r}")
        if response.content_type != "application/json; charset=utf-8":
            _fail("search-suggest", "application/json; charset=utf-8",
                  response.content_type)
        try:
            payload = json.loads(response.body)
        except ValueError:
            _fail("search-suggest", "a JSON body", response.body[:200])
        return payload, response.body

    labels = ctx.view.SEARCH_KIND_LABELS
    paths = ctx.view.SEARCH_KIND_PATHS
    limit = ctx.view.SUGGEST_LIMIT
    if limit > 8:
        _fail("search-suggest", "a cap of 8 rows", str(limit))
    if [kind for kind, _label, _one in labels] != list(ctx.search.KINDS):
        _fail("search-suggest", "one label per searchable kind",
              [kind for kind, _label, _one in labels])
    if set(paths) != {kind for kind, _label, _one in labels}:
        _fail("search-suggest", "a route per labelled kind", sorted(paths))

    payload, first = ask("gladiator")
    again, second = ask("gladiator")
    if first != second:
        _fail("search-suggest", "the same bytes twice", "two runs differ")
    rows = payload.get("rows")
    if not isinstance(rows, list) or not rows:
        _fail("search-suggest", "rows for a known term", payload)
    if len(rows) > limit:
        _fail("search-suggest", f"at most {limit} rows", str(len(rows)))
    kinds = [row.get("kind") for row in rows]
    if len(set(kinds)) != len(kinds):
        _fail("search-suggest", "one row per kind", kinds)

    conn = sqlite3.connect(str(ctx.read_db))
    conn.row_factory = sqlite3.Row
    try:
        for row in rows:
            kind = row.get("kind")
            if kind not in SUGGEST_TABLES:
                _fail("search-suggest", "a kind the labels name", str(kind))
            for field in ("id", "name", "href"):
                if field not in row:
                    _fail("search-suggest", f"a {field} on every row", row)
            held = conn.execute(
                f"SELECT name FROM {SUGGEST_TABLES[kind]} WHERE id = ?",
                (row["id"],)).fetchone()
            if held is None:
                _fail("search-suggest", f"{kind} id {row['id']} in the read model",
                      "no row")
            if held["name"] != row["name"]:
                _fail("search-suggest", f"the read model's name for {row['id']}",
                      f"{held['name']!r} vs {row['name']!r}")
            wanted = f"/{paths[kind]}/{row['id']}"
            if row["href"] != wanted:
                _fail("search-suggest", wanted, row["href"])
    finally:
        conn.close()

    # The box's page and the route one row opens are both reachable: the click
    # is only worth offering because /item/19019 answers.
    page_status, _, page, _ = ctx.server.respond(
        "/search", {"q": ["thunder"]}, ctx.read_db, ctx.read_db)
    text = page.decode("utf-8")
    if page_status != 200 or 'action="/go"' not in text or 'name="q"' not in text:
        _fail("search-suggest", "the plain /search form on the page",
              f"{page_status} {text[:300]}")
    if '<script src="/static/suggest.js" defer></script>' not in text:
        _fail("search-suggest", "the suggestion script on the /search page",
              text[:600])
    script_status, script_type, script, _ = ctx.server.respond(
        "/static/suggest.js", {}, ctx.read_db, ctx.read_db)
    if script_status != 200 or "javascript" not in script_type or not script:
        _fail("search-suggest", "the script served as JavaScript",
              f"{script_status} {script_type} {len(script)} bytes")
    thunder, _ = ask("thunder")
    item_row = next((row for row in thunder.get("rows") or []
                     if row.get("kind") == "items"), None)
    if item_row is None:
        _fail("search-suggest", "the item row for 'thunder'", thunder)
    opened_status, _, _opened, _ = ctx.server.respond(
        item_row["href"], {}, ctx.read_db, ctx.read_db)
    if opened_status != 200:
        _fail("search-suggest", f"200 for {item_row['href']}", str(opened_status))

    # A term nothing carries is no rows, and the page says so itself.
    empty, _ = ask("zzzznotathing")
    if empty.get("rows") != []:
        _fail("search-suggest", "no rows for a nonsense term", empty)
    short, _ = ask("gl")
    if short.get("rows") != []:
        _fail("search-suggest", "no rows below the search's own minimum", short)
    miss_status, _, miss, _ = ctx.server.respond(
        "/search", {"q": ["zzzznotathing"]}, ctx.read_db, ctx.read_db)
    if miss_status != 200 or b"No results" not in miss:
        _fail("search-suggest", "an unmatched line still searches",
              f"{miss_status} {miss[:200]!r}")

    # Ranking, on a copy: the fixture's own full-text index still matches these
    # rows after a rename, because a contentless FTS row indexes the tokens it
    # was built with. The set is an exact name, the spell a prefix, the item a
    # contains match — and the item's kind is first in `SEARCH_KIND_LABELS`, so
    # a ranking that ignored the tier would answer items, spells, sets.
    with tempfile.TemporaryDirectory(prefix="suggest-rank-") as tmp:
        ranked_db = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, ranked_db)
        conn = sqlite3.connect(str(ranked_db))
        try:
            conn.execute("UPDATE r_sets SET name = 'Gladiator' WHERE id = 1")
            conn.execute("UPDATE r_spells SET name = 'Gladiator Set' "
                         "WHERE id = 1314795")
            conn.execute("UPDATE r_items SET name = 'Savage Gladiator Chain' "
                         "WHERE id = 11726")
            conn.commit()
        finally:
            conn.close()
        ranked = ctx.view.suggestions(ctx.search.connect(ranked_db), "gladiator")
    order = [(row["kind"], row["name"]) for row in ranked]
    if [kind for kind, _name in order] != ["sets", "spells", "items"]:
        _fail("search-suggest",
              "exact set, then prefix spell, then contains item", order)


# ---------------------------------------------------------------- item page

def case_item_golden(ctx):
    _check_golden(ctx, "item-golden")


def case_flip_item_golden(ctx):
    _check_golden(ctx, "flip-item-golden")


def case_flip_npc_golden(ctx):
    _check_golden(ctx, "flip-npc-golden")


def _comments_section(text, case):
    """The Moonbrook Archive block's own HTML, from its banner to its close."""
    start = text.find('<section class="comments"')
    if start < 0:
        _fail(case, "a comments block on the page", "none")
    # t_131008be (D7 upgrade): the plain-text non-data marker is its own
    # notice block immediately before the section, so a tag-stripping
    # reader meets the words before a single comment body. The attribute
    # alone does not survive stripping; the marker is text.
    marker = text.find("NON-DATA: fictional simulation")
    if marker < 0 or marker > start:
        _fail(case, "a plain-text non-data marker before the comments",
              text[max(0, start - 300):start] if start >= 0 else "no section")
    end = text.find("</section>", start)
    return text[start:end]


def case_comments_determinism(ctx):
    """The fiction is seeded, not sampled: same id twice, different ids differ.

    Five claims, all against the real route. The same page renders the same
    bytes twice; it carries 3-6 comments; the block says it is fiction in the
    clear without a script; at least one comment cites a name the page itself
    states; two ids draw different commenters. No drop chance and no price may
    appear in the block, because those numbers would read as data.
    """
    def page(item_id):
        status, _, body, _ = ctx.server.respond(
            f"/item/{item_id}", {}, ctx.read_db, ctx.read_db)
        if status != 200:
            _fail("comments-determinism", f"200 for item {item_id}",
                  f"{status} {body[:200]!r}")
        return body.decode("utf-8")

    first = page(GOLDEN_ITEM)
    second = page(GOLDEN_ITEM)
    if first != second:
        _fail("comments-determinism",
              f"identical bytes for item {GOLDEN_ITEM} twice",
              f"{sha256(first)} vs {sha256(second)}")
    section = _comments_section(first, "comments-determinism")
    count = section.count('<li class="comment">')
    if not 3 <= count <= 6:
        _fail("comments-determinism", "3-6 comments", str(count))
    if "Simulated players from a realm that does not exist" not in section:
        _fail("comments-determinism",
              "the fiction label is visible in the HTML", "label missing")
    if "<script" in section.lower():
        _fail("comments-determinism", "a label that needs no JavaScript",
              "the block carries a script")
    if first.index('<section class="comments"') < first.index("wow-tooltip--page"):
        _fail("comments-determinism", "comments below the answer",
              "the block precedes the item card")
    connection = ctx.search.connect(ctx.read_db)
    try:
        sources = ctx.search.item_sources(connection, GOLDEN_ITEM)
    finally:
        connection.close()
    cited = {entry.get("name") for entry in sources if entry.get("name")}
    cited |= {entry.get("zone") for entry in sources if entry.get("zone")}
    if not any(fact in section for fact in cited):
        _fail("comments-determinism",
              "at least one comment cites the page's own facts",
              "no source name or zone from the page appears in the block")
    if re.search(r"\d+(?:\.\d+)?%", section) or re.search(r"\d+c\b", section):
        _fail("comments-determinism",
              "no percentage or price in the fiction (it would read as data)",
              "the block quotes a number that looks like data")

    def authors(body):
        return re.findall(r'comment__author">([^<]+)',
                          _comments_section(body, "comments-determinism"))

    other = page(ORDERING_ITEM)
    if authors(first) == authors(other):
        _fail("comments-determinism",
              f"different commenters for items {GOLDEN_ITEM} and {ORDERING_ITEM}",
              f"both pages drew {authors(first)}")

    # A rebuild moves the read model's own metadata, never the fiction. Change
    # the recorded build time on a copy and require the block to be identical.
    with tempfile.TemporaryDirectory(prefix="comments-rebuild-") as tmp:
        rebuilt = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, rebuilt)
        connection = sqlite3.connect(str(rebuilt))
        try:
            connection.execute(
                "UPDATE read_model_meta SET value = ? WHERE key = 'built_at'",
                ("1999-01-01T00:00:00Z",))
            connection.commit()
        finally:
            connection.close()
        status, _, body, _ = ctx.server.respond(
            f"/item/{GOLDEN_ITEM}", {}, rebuilt, rebuilt)
        if status != 200:
            _fail("comments-determinism", "200 against a rebuilt read model",
                  str(status))
        if _comments_section(body.decode("utf-8"), "comments-determinism") != section:
            _fail("comments-determinism",
                  "the block survives a read-model rebuild byte for byte",
                  "the rebuild changed the fiction")

    # Quest pages carry the same block, with the same seed rule.
    status, _, quest_body, _ = ctx.server.respond(
        f"/quest/{GOLDEN_ITEM}", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("comments-determinism", "200 for the golden quest", str(status))
    status, _, quest_again, _ = ctx.server.respond(
        f"/quest/{GOLDEN_ITEM}", {}, ctx.read_db, ctx.read_db)
    if quest_body != quest_again:
        _fail("comments-determinism", "a byte-identical quest page twice",
              "the quest fiction changed between renders")
    _comments_section(quest_body.decode("utf-8"), "comments-determinism")


def case_comments_isolation(ctx):
    """A comment may not become a fact: the block is only ever a page aside.

    The tooltip route is a fragment of the item's answer, the plan is another
    document, and neither may carry the Archive. `ask.py` and `view.py` do not
    import the generator at all, so no answer document can read it. The item
    page still carries the block, so the absences are not a route that forgot to
    render anything.
    """
    status, _, body, _ = ctx.server.respond(
        f"/item/{GOLDEN_ITEM}", {}, ctx.read_db, ctx.read_db)
    if status != 200 or b"The Moonbrook Archive" not in body:
        _fail("comments-isolation", "the item page carries the fiction block",
              f"{status}: the block is missing from its own page")
    status, _, tooltip, _ = ctx.server.respond(
        f"/item/{GOLDEN_ITEM}/tooltip", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("comments-isolation", "200 for the tooltip fragment", str(status))
    if b"The Moonbrook Archive" in tooltip or b"comments__" in tooltip:
        _fail("comments-isolation", "no Archive in the tooltip fragment",
              "the tooltip carried the fiction block")
    status, plan = _plan_response(ctx)
    if status != 200:
        _fail("comments-isolation", "200 for the plan page", str(status))
    if "The Moonbrook Archive" in plan or "comments__" in plan:
        _fail("comments-isolation", "no Archive in the plan",
              "the plan carried the fiction block")
    for name in ("ask.py", "view.py"):
        source = (ctx.module_dir / name).read_text(encoding="utf-8")
        if re.search(r"^\s*(?:import\s+comments|from\s+comments\s+import)",
                     source, re.MULTILINE):
            _fail("comments-isolation",
                  f"{name} never reads the comment generator",
                  f"{name} imports comments")

    # The portrait contract: a warm render cache draws the 3D avatar, a cold one
    # draws the class-coloured disc. Neither branch may fetch anything.
    section = _comments_section(body.decode("utf-8"), "comments-isolation")
    author = re.search(r'comment__author">([^<]+)', section)
    slug = (author.group(1) if author else "").lower()
    if not slug:
        _fail("comments-isolation", "a named commenter in the block", "none")
    one_pixel = bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000d49444154789c6360000002000154a24f3f0000000049454e44ae426082")
    with tempfile.TemporaryDirectory(prefix="comments-avatars-") as tmp:
        (Path(tmp) / f"{slug}.png").write_bytes(one_pixel)
        previous = os.environ.get("NOTTHOTT_AVATARS")
        os.environ["NOTTHOTT_AVATARS"] = tmp
        try:
            status, _, warm, _ = ctx.server.respond(
                f"/item/{GOLDEN_ITEM}", {}, ctx.read_db, ctx.read_db)
            if status != 200:
                _fail("comments-isolation", "200 with a warm avatar cache",
                      str(status))
            if f'src="/avatar/{slug}.png"' not in warm.decode("utf-8"):
                _fail("comments-isolation",
                      "a warm cache draws the 3D render",
                      "the page did not point at the cached avatar")
            status, kind, image, _ = ctx.server.respond(
                f"/avatar/{slug}.png", {}, ctx.read_db, ctx.read_db)
            if status != 200 or kind != "image/png" or image != one_pixel:
                _fail("comments-isolation", "the avatar route serves the cache",
                      f"{status} {kind}")
        finally:
            if previous is None:
                os.environ.pop("NOTTHOTT_AVATARS", None)
            else:
                os.environ["NOTTHOTT_AVATARS"] = previous
    status, _, cold, _ = ctx.server.respond(
        f"/item/{GOLDEN_ITEM}", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("comments-isolation", "200 with a cold avatar cache", str(status))
    if f'src="/avatar/{slug}.png"' in cold.decode("utf-8"):
        _fail("comments-isolation",
              "a cold cache falls back to the disc, not a broken image",
              "the page kept pointing at a render it does not hold")


def _docstring_nodes(tree):
    """Every node that is a module, class or function docstring."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef)):
            body = getattr(node, "body", None) or []
            if body and isinstance(body[0], ast.Expr):
                value = body[0].value
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    found.add(id(value))
    return found


def case_commenter_provenance(ctx):
    """A commenter is simulated, and the code that builds one says so by path.

    The Archive's cast is a hundred invented players. A real player's character
    — a dump, an armory pull, the `wow-character/` folder the character page
    reads — must never become a commenter, and a docstring promising that is
    not an enforcement. Three mechanical checks:

    * the modules that build or read a commenter (`comments.py`, `avatars.py`,
      the wow-sync producer) name no real-character source in code — no path
      string, no import — so the data cannot arrive by accident;
    * no module under `wow-site/` names the characters database path at all;
    * the committed data says where every look came from: each axis and armour
      piece names a client table, and the producer's own `source` block names
      those tables and nothing else;
    * the recipe carries the rule as a sentence, because a rule that lives only
      in this file is a rule no reader meets.
    """
    repo = ctx.module_dir.parent
    producer = repo / "wow-sync" / "router" / "scripts" / "avatars"
    commenter_paths = [ctx.module_dir / "comments.py", ctx.module_dir / "avatars.py"]
    commenter_paths += sorted(producer.glob("*.py"))
    banned_strings = ("databases/characters", "wow-character", "SavedVariables",
                      "armory", "wow_character_sync", "armory_parse",
                      "wow_armory_snapshot")
    banned_imports = {"character", "wow_character_sync", "armory_parse",
                      "wow_armory_snapshot", "wow_chat.character"}
    violations = []
    for path in commenter_paths:
        if not path.is_file():
            _fail("commenter-provenance", f"{path} is part of the commenter path",
                  "the file the gate must read is missing")
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            _fail("commenter-provenance", f"{path.name} parses", repr(exc))
        skip = _docstring_nodes(tree)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and id(node) not in skip):
                for token in banned_strings:
                    if token in node.value:
                        violations.append(f"{path.name}:{node.lineno}: {token!r}")
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name in banned_imports:
                    violations.append(f"{path.name}:{node.lineno}: imports {name}")
    for path in sorted(ctx.module_dir.rglob("*.py")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "databases/characters" in text:
            violations.append(f"{path.relative_to(ctx.module_dir)}: the characters database")
    if violations:
        _fail("commenter-provenance",
              "no commenter is built from a real character's data",
              "; ".join(violations))

    # The evidence trail in the data itself: a look is client tables all the way
    # down, and it says which ones.
    cast_path = ctx.module_dir / "data" / "comments" / "cast.json"
    looks_path = ctx.module_dir / "data" / "comments" / "character_looks.json"
    for path in (cast_path, looks_path):
        if not path.is_file():
            _fail("commenter-provenance", f"{path.name} exists", f"missing {path}")
    cast = json.loads(cast_path.read_text(encoding="utf-8"))
    document = json.loads(looks_path.read_text(encoding="utf-8"))
    client_tables = {"ChrCustomizationOption", "ChrCustomizationChoice",
                     "ChrCustomizationElement", "ChrCustomizationGeoset",
                     "ChrCustomizationReq", "ChrModel", "ChrRaces", "Item",
                     "ItemSparse", "ItemAppearance", "ItemModifiedAppearance"}
    named = set((document.get("source") or {}).get("tables") or {})
    if not named or not named <= client_tables:
        _fail("commenter-provenance",
              "the producer names only client tables as its source",
              f"named {sorted(named - client_tables)}")
    traced = 0
    sample = None
    for member in cast.get("members") or []:
        look = member.get("look")
        if not look:
            if not member.get("look_reason"):
                _fail("commenter-provenance",
                      "a member without a look says why",
                      f"{member.get('id')} has neither")
            continue
        traced += 1
        if sample is None:
            sample = (member["id"], look)
        for field in ("race", "gender", "class", "level", "model"):
            if look.get(field) in (None, ""):
                _fail("commenter-provenance", f"{member['id']} names its {field}",
                      f"missing {field}")
        for axis, entry in (look.get("axes") or {}).items():
            if entry.get("table") != "ChrCustomizationChoice":
                _fail("commenter-provenance",
                      f"{member['id']}.{axis} traces to ChrCustomizationChoice",
                      f"names {entry.get('table')!r}")
            if not entry.get("choice") or not entry.get("option"):
                _fail("commenter-provenance",
                      f"{member['id']}.{axis} names a row id", "empty id")
        for slot, entry in (look.get("armour") or {}).items():
            if entry.get("table") != "ItemModifiedAppearance":
                _fail("commenter-provenance",
                      f"{member['id']}.{slot} traces to ItemModifiedAppearance",
                      f"names {entry.get('table')!r}")
            if not entry.get("item") or not entry.get("appearance"):
                _fail("commenter-provenance",
                      f"{member['id']}.{slot} names item and appearance", "empty id")
    if not traced:
        _fail("commenter-provenance", "the cast carries looks", "none traced")

    # The read side is the same record, not a second path to it: `avatars.look`
    # hands back exactly what `make_cast.py` embedded, and nothing for an id it
    # does not know. A renderer that drew something else would not be this one.
    import avatars  # noqa: E402  (the module under test, from `module_dir`)
    if sample is not None:
        slug, embedded = sample
        if avatars.look(slug) != embedded:
            _fail("commenter-provenance", f"avatars.look({slug!r}) is the embedded record",
                  "the reader disagrees with cast.json")
    if avatars.look("not-a-cast-member") is not None:
        _fail("commenter-provenance", "avatars.look refuses an unknown id",
              "returned a look for a slug nobody cast")

    # The rule as a sentence a reader meets in the recipe, not only here.
    recipe = repo / "wow-sync" / "router" / "recipes" / "character-avatars.md"
    text = recipe.read_text(encoding="utf-8") if recipe.is_file() else ""
    if "A real player's character is never presented as a commenter" not in text:
        _fail("commenter-provenance",
              "character-avatars.md states the product rule",
              "the rule sentence is missing from the recipe")


# ------------------------------------------------------- committed comment data

LOOKS_PRODUCER = ROOT / "wow-sync" / "router" / "scripts" / "avatars" / "looks.py"
# The real export lives in a local install and is ignored by git; this is the
# rule's path, kept only so the case can prove no file under it is tracked.
CLIENT_TABLES = (ROOT / "wow-sync" / "databases" / "polestar" / "data" / "sources"
                 / "client-tables")
FOREVER_DATA = ROOT / "wow-sync" / "databases" / "polestar" / "data" / "forever"


def _producer_check(command, env=None):
    """Run a producer's `--check` and hand back (exit code, its output)."""
    result = subprocess.run([sys.executable] + [str(part) for part in command],
                            cwd=ROOT, capture_output=True, text=True,
                            env=env)
    return result.returncode, (result.stdout + result.stderr).strip()


def _fixture_home(parent: Path, base: "Path | None" = None,
                  build: str = CLIENT_FIXTURE_BUILD) -> Path:
    """A repo-shaped home for `NOTTHOTT_HOME`, composed from committed fixtures.

    The item page reads its client facts through `client_items.py`, which
    resolves the export from `NOTTHOTT_HOME`; the character import reads the
    forever quest dump and the vendor manifest the same way. None of those are
    in the tree, so the gate hands the subprocesses a small tree that is: a
    fixture build window, the quest-pack canary as `quests.json`, and the
    tracked manifest. It is composed into a temp directory, never into the
    checkout, so the CLI's SQLite cache does not litter the fixture either.
    """
    base = Path(base or CLIENT_FIXTURE)
    home = Path(parent) / "home"
    tables = (home / "wow-sync" / "databases" / "polestar" / "data" / "sources"
              / "client-tables" / build)
    tables.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(base / "read" / build, tables)
    forever = home / "wow-sync" / "databases" / "polestar" / "data" / "forever"
    forever.mkdir(parents=True, exist_ok=True)
    shutil.copy2(QUEST_PACK_CANARY / "quests.json", forever / "quests.json")
    (home / "vendor").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "vendor" / "MANIFEST.json", home / "vendor" / "MANIFEST.json")
    return home


def _tracked_under(root: Path, relative: str):
    """Files git carries under `relative`, or None when git cannot answer."""
    try:
        done = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", relative],
                              capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return [raw.decode("utf-8", "surrogateescape")
            for raw in done.stdout.split(b"\0") if raw]


def case_cast_bytes(ctx):
    """The roster and the looks are the bytes their producers emit.

    Two committed data files are visible to a visitor and each has a producer
    that can rebuild it: `make_cast.py` for `cast.json`, wow-sync's `looks.py`
    for `character_looks.json`. Both grew a `--check` and the defect this case
    closes is a check nobody runs.

    The roster is rebuilt from the module under test, exactly as before. The
    looks cannot be: `looks.py` reads eleven client tables, and this tree does
    not carry them — it says so in `ATTRIBUTION.md`. So the byte-for-byte half
    runs on the fixture build under `testing/fixtures/client-build/`, with a
    committed fixture roster and its committed looks: the producer runs twice,
    the two runs agree, and both equal the committed bytes. A hand edit to the
    fixture is a red gate, and the same edit to the real `character_looks.json`
    is still caught structurally by `commenter-provenance`. The case also
    asserts the premise: no file under the real export path, and none under
    `data/forever/`, is tracked by git.
    """
    data = ctx.module_dir / "data" / "comments"
    for name in ("cast.json", "character_looks.json", "make_cast.py"):
        if not (data / name).is_file():
            _fail("cast-bytes", f"{name} is committed beside make_cast.py",
                  f"missing {_display(data / name)}")
    # make_cast.py reads character_looks.json from its own directory, so this
    # runs the copy under test and compares the roster beside it.
    code, output = _producer_check([data / "make_cast.py", "--check"])
    if code != 0:
        _fail("cast-bytes",
              "make_cast.py --check exits 0 on the committed cast.json",
              f"exit {code}: {output[:400]}")

    if not LOOKS_PRODUCER.is_file():
        _fail("cast-bytes", f"{_display(LOOKS_PRODUCER)} produces the looks",
              "the producer the file claims is missing")
    fixture_cast = ctx.client_fixture / "looks" / "cast.json"
    fixture_looks = ctx.client_fixture / "looks" / "character_looks.json"
    tables = ctx.client_fixture / "read" / CLIENT_FIXTURE_BUILD
    for path in (fixture_cast, fixture_looks, tables / "ChrModel.csv",
                 tables / "ItemSparse.csv"):
        if not path.is_file():
            _fail("cast-bytes", f"{_display(path)} is a committed fixture",
                  "the looks cannot be rebuilt from this checkout without it")
    code, output = _producer_check([
        LOOKS_PRODUCER, "--check",
        "--cast", fixture_cast,
        "--out", fixture_looks,
        "--tables", tables])
    if code != 0:
        _fail("cast-bytes",
              "looks.py --check exits 0 on the committed fixture looks",
              f"exit {code}: {output[:400]}")
    # Run twice, same bytes: the producer's determinism claim, not just its
    # agreement with a file somebody could have hand-edited.
    with tempfile.TemporaryDirectory(prefix="chat-gates-looks-") as tmp:
        runs = []
        for index in range(2):
            out = Path(tmp) / f"looks-{index}.json"
            result = subprocess.run(
                [sys.executable, str(LOOKS_PRODUCER), "--quiet",
                 "--cast", str(fixture_cast), "--tables", str(tables),
                 "--out", str(out)],
                cwd=ROOT, capture_output=True, text=True)
            if result.returncode != 0:
                _fail("cast-bytes", "looks.py rebuilds the fixture twice",
                      (result.stdout + result.stderr).strip()[:400])
                return
            runs.append(out.read_bytes())
        if runs[0] != runs[1]:
            _fail("cast-bytes", "two producer runs are the same bytes",
                  f"{sha256(runs[0])} vs {sha256(runs[1])}")
        if runs[0] != fixture_looks.read_bytes():
            _fail("cast-bytes",
                  "the committed fixture looks are the producer's bytes",
                  f"committed {sha256(fixture_looks.read_bytes())}, "
                  f"produced {sha256(runs[0])}")

    # The premise: the real export and the forever dumps are not carried. The
    # checkout is the module's own parent, so the self-test's copy is policed
    # exactly as the repository is. `vendor_gate` owns the same rule for the
    # whole tree and is the gate that names it in the docs.
    repo = ctx.module_dir.parent
    if not (repo / ".git").exists():
        # A self-test copy holds the module alone; the copy itself is the root.
        repo = ctx.module_dir
    for relative, suffix in (("wow-sync/databases/polestar/data/sources/client-tables", ".csv"),
                             ("wow-sync/databases/polestar/data/forever", ".json")):
        tracked = _tracked_under(repo, relative)
        if tracked is None:
            continue  # not a checkout: vendor_gate names the skip and owns the rule
        carried = [rel for rel in tracked if rel.endswith(suffix)]
        if carried:
            _fail("cast-bytes", f"no game data is tracked under {relative}",
                  "tracked: " + ", ".join(carried[:4]))


# ------------------------------------------------------------ the avatar bake

AVATAR_BAKE = ROOT / "wow-sync" / "router" / "scripts" / "archive_avatars.py"
AVATAR_BAKE_FIXTURE = ROOT / "testing" / "fixtures" / "avatar-bake"


def _run_avatar_bake(cast, root, *, forge, driver=None, node_stub=False,
                     case="avatar-bake", require_summary=True):
    """The real driver on the fixture slice; (exit code, its JSON, output).

    `node_stub` puts the fixture's stand-in `node` first on PATH: a gate cannot
    draw a real bust (that needs the client's model bytes and
    `@wowserhq/format`), so the renderer is stood in for and the case proves the
    driver's report, not its pixels. `require_summary=False` is for a run that
    is expected to die before printing one — the canary that puts the pre-fix
    removal loop back needs the traceback, not a summary parse failure.
    """
    root = Path(root)
    env = dict(os.environ, FORGE=str(forge),
               LISTFILE=str(AVATAR_BAKE_FIXTURE / "listfile.csv"),
               WOW_CLIENT=str(root), DEFS="")
    if node_stub:
        env["PATH"] = (str(AVATAR_BAKE_FIXTURE / "node-stub") + os.pathsep
                       + env.get("PATH", ""))
    done = subprocess.run(
        [sys.executable, str(driver or AVATAR_BAKE), "--cast", str(cast),
         "--tables", str(AVATAR_BAKE_FIXTURE / "tables"),
         "--raw", str(root / "raw"), "--renders", str(root / "renders"),
         "--report", str(root / "report.json"), "--sizes", "44", "88"],
        cwd=ROOT, capture_output=True, text=True, env=env)
    output = (done.stdout + done.stderr).strip()
    if not require_summary:
        return done.returncode, {}, output
    try:
        summary = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        _fail(case, f"the driver run on {_display(cast)} prints a summary",
              f"exit {done.returncode}: {output[:600]}")
    return done.returncode, summary, output


def _run_avatar_verify(cast, report, renders):
    """`--verify` over a report; (exit code, output)."""
    done = subprocess.run(
        [sys.executable, str(AVATAR_BAKE), "--verify", "--cast", str(cast),
         "--renders", str(renders), "--report", str(report)],
        cwd=ROOT, capture_output=True, text=True)
    return done.returncode, (done.stdout + done.stderr).strip()


def case_avatar_bake_refuses(ctx):
    """The bake refuses a look whose armour the client cannot draw.

    The shipped defect: the pinned client copy decrypts none of the item texture
    pages, so every armour slot resolved to nothing, and the bake drew the body
    and wrote the PNG anyway — 200 files of plate-wearing warriors in bare skin.
    That is not an absence on the page, it is an assertion about a design the
    tables never named, and it is the one thing `avatars.py` forbids.

    This case runs the real driver against a committed fixture slice
    (`testing/fixtures/avatar-bake/`) whose stand-in forge answers the client's
    own message for the page the look names. It requires:

    * no PNG written, the member listed as refused, and the report naming the
      display id and the texture page that failed — with the client's words;
    * a look that names no armour is *not* refused on armour; its failure, when
      there is one, is the body page's and it says so;
    * the site's reader answers `has()` false for the refused member, which is
      the class-coloured disc (`comments-isolation` owns the rendered page);
    * a stale render an earlier run left under that id is removed, so the wrong
      asset cannot keep being served;
    * `--verify` goes red on the planted current state (a report line saying the
      member rendered with no armour drawn, and the PNG on disk) and on a
      refused line whose PNG is still in the cache, and green on the bake's own
      report.
    """
    fixture = AVATAR_BAKE_FIXTURE
    armoured = fixture / "cast-armoured.json"
    bare = fixture / "cast-bare.json"
    for path in (AVATAR_BAKE, fixture / "forge-unreadable", fixture / "listfile.csv",
                 armoured, bare, fixture / "tables" / "ItemDisplayInfoMaterialRes.csv",
                 fixture / "tables" / "TextureFileData.csv"):
        if not path.is_file():
            _fail("avatar-bake-refuses", f"{_display(path)} is part of this case",
                  "the file the case must read is missing")

    def bake(cast, root):
        """The real driver on the fixture slice; (exit code, its JSON, output)."""
        return _run_avatar_bake(cast, root, forge=fixture / "forge-unreadable",
                                case="avatar-bake-refuses")

    def verify(report, cast, renders):
        return _run_avatar_verify(cast, report, renders)

    with tempfile.TemporaryDirectory(prefix="site-gates-bake-") as tmp:
        root = Path(tmp)
        renders = root / "renders"
        report = root / "report.json"

        # The planted situation: a chest piece the tables name and the client
        # cannot decrypt. No PNG, a refused line, the dependency named.
        code, summary, output = bake(armoured, root)
        if code != 0:
            _fail("avatar-bake-refuses",
                  "a refusal is the honest outcome and the run exits 0",
                  f"exit {code}: {output[:600]}")
        written = sorted(renders.glob("*.png"))
        if written:
            _fail("avatar-bake-refuses", "no PNG is written for a refused member",
                  "wrote " + ", ".join(png.name for png in written))
        if "plated" not in (summary.get("refused") or {}):
            _fail("avatar-bake-refuses",
                  "the member whose armour cannot resolve is reported as refused",
                  f"refused={summary.get('refused')!r} summary={output[:400]}")
        document = json.loads(report.read_text(encoding="utf-8"))
        line = next((one for one in document.get("members") or []
                     if one.get("id") == "plated"), None)
        if not line or line.get("state") != "refused":
            _fail("avatar-bake-refuses",
                  "the report carries the refused member", repr(line))
        detail = (line.get("armour_missing") or {}).get("chest") or {}
        if detail.get("display") != 3278:
            _fail("avatar-bake-refuses", "the report names the display id",
                  f"chest={detail!r}")
        if detail.get("textures") != [148822]:
            _fail("avatar-bake-refuses", "the report names the texture page that failed",
                  f"textures={detail.get('textures')!r}")
        if "not in the local storage" not in (detail.get("why") or ""):
            _fail("avatar-bake-refuses",
                  "the report quotes the client's own reason for the missing page",
                  f"why={detail.get('why')!r}")

        # A look the tables say has no chest piece is not an armour refusal: the
        # distinction is "the tables say no armour" against "the tables say a
        # chest piece and we could not draw it".
        bare_root = root / "bare-run"
        bare_root.mkdir()
        code, summary, output = bake(bare, bare_root)
        bare_document = json.loads((bare_root / "report.json").read_text(encoding="utf-8"))
        bare_line = (bare_document.get("members") or [{}])[0]
        if bare_line.get("state") == "refused":
            _fail("avatar-bake-refuses",
                  "a look that names no armour is not refused on armour",
                  f"{bare_line!r}")
        if "plated" in (summary.get("refused") or {}):
            _fail("avatar-bake-refuses",
                  "the bare run refuses nobody for armour", output[:400])

        # The site answers `has()` false, so the commenter draws the class disc
        # instead of a wrong asset — the cold-cache branch, not an error state.
        import avatars  # noqa: E402  (the module under test, from `module_dir`)
        with _env(NOTTHOTT_AVATARS=str(renders)):
            if avatars.has("plated"):
                _fail("avatar-bake-refuses",
                      "the site holds no render for the refused member",
                      "has() answered true for a member nothing was drawn for")
            (renders / "plated.png").write_bytes(b"\x89PNG\r\n\x1a\n not a real bust")
            if not avatars.has("plated"):
                _fail("avatar-bake-refuses",
                      "a PNG in the cache is what the site serves",
                      "has() answered false for a file that is there")

        # A stale render from an earlier bake is removed: the refusal has to
        # take the old asset out of the cache, or the site keeps serving it.
        (renders / "plated@2x.png").write_bytes(b"\x89PNG\r\n\x1a\n not a real bust")
        code, summary, output = bake(armoured, root)
        if (renders / "plated.png").is_file() or (renders / "plated@2x.png").is_file():
            _fail("avatar-bake-refuses",
                  "a refused member's earlier renders are removed from the cache",
                  "still on disk: " + ", ".join(p.name for p in renders.glob("plated*.png")))
        if sorted(summary.get("removed") or []) != ["plated.png", "plated@2x.png"]:
            _fail("avatar-bake-refuses", "the run reports the names it removed",
                  f"removed={summary.get('removed')!r}")

        # The bake's own record, re-read: green.
        code, output = verify(report, armoured, renders)
        if code != 0:
            _fail("avatar-bake-refuses", "the bake's own report verifies",
                  f"exit {code}: {output[:600]}")

        # The planted current state: the report says the member rendered, the
        # PNGs are on disk, and the render drew none of the armour the look
        # names. This is the 200 files, in miniature.
        (renders / "plated.png").write_bytes(b"\x89PNG\r\n\x1a\n not a real bust")
        (renders / "plated@2x.png").write_bytes(b"\x89PNG\r\n\x1a\n not a real bust")
        planted = {"cast": document.get("cast"), "sizes": [44, 88],
                   "selected": ["plated"],
                   "members": [{"id": "plated", "state": "rendered",
                                "files": ["plated.png", "plated@2x.png"], "armour": {}}]}
        (root / "planted.json").write_text(json.dumps(planted), encoding="utf-8")
        code, output = verify(root / "planted.json", armoured, renders)
        if code == 0:
            _fail("avatar-bake-refuses",
                  "--verify goes red on a PNG written for an armour-wearing member",
                  "exit 0 with the planted report")
        if "armour did not resolve" not in output or "plated" not in output:
            _fail("avatar-bake-refuses",
                  "--verify says which member was drawn without its armour",
                  output[:600])

        # And the other direction: the honest report, but the PNG is back.
        code, output = verify(report, armoured, renders)
        if code == 0 or "would be served" not in output:
            _fail("avatar-bake-refuses",
                  "--verify goes red when a refused member's PNG is in the cache",
                  f"exit {code}: {output[:600]}")


def case_avatar_bake_renders(ctx):
    """The bake draws a member whose look resolves, both sizes, and verifies.

    The shipped defect (issue #112): the removal loop iterated the selected
    members and indexed the report's line for each one, but a member that will
    render has no line yet at that point — its line is written in the
    `by_member` loop after rendering. Every selected member being refused (the
    state #109 was measured in, `100/100 refused`) kept the index safe; the
    first member whose armour resolved raised `KeyError` and killed the run
    before a PNG was written.

    This case is the other half of `avatar-bake-refuses`: the fixture's
    `forge-drawable` produces the pages the look names, so `drawn` resolves and
    is handed two jobs. It requires:

    * the run exits 0, reports two renders and refuses nobody;
    * both file names are on disk and the report records the member as
      `rendered`, naming both files and the armour it drew;
    * `--verify` re-reads that line green;
    * a second bake without `--force` records the member as `cached` — the
      removal loop must be safe for a member with no line yet either way;
    * the pre-fix removal loop, planted in a copy of the driver, dies `KeyError`
      naming the member. That is what makes the case red if the guard is
      deleted; a green bake alone would leave the regression free to return.

    The renderer is stood in for by `node-stub/node` (a manifest consumer that
    writes the files the driver names): a gate cannot carry the 49 GB client or
    `@wowserhq/format`. What this case pins is the driver's report, not the
    pixels — `render_bust.js` has its own evidence.
    """
    fixture = AVATAR_BAKE_FIXTURE
    drawable = fixture / "cast-drawable.json"
    for path in (AVATAR_BAKE, drawable, fixture / "forge-drawable",
                 fixture / "node-stub" / "node"):
        if not path.is_file():
            _fail("avatar-bake-renders", f"{_display(path)} is part of this case",
                  "the file the case must read is missing")
    names = ["drawn.png", "drawn@2x.png"]

    with tempfile.TemporaryDirectory(prefix="site-gates-bake-renders-") as tmp:
        root = Path(tmp)
        renders = root / "renders"
        report = root / "report.json"

        code, summary, output = _run_avatar_bake(
            drawable, root, forge=fixture / "forge-drawable", node_stub=True,
            case="avatar-bake-renders")
        if code != 0:
            _fail("avatar-bake-renders",
                  "a member whose look resolves bakes and the run exits 0",
                  f"exit {code}: {output[:600]}")
        if summary.get("rendered") != 2 or summary.get("refused") or summary.get("failed"):
            _fail("avatar-bake-renders",
                  "two jobs are handed to the renderer and nothing is refused",
                  f"summary={summary!r}")
        missing = [name for name in names if not (renders / name).is_file()]
        if missing:
            _fail("avatar-bake-renders", "both sizes are written under the member's names",
                  "missing " + ", ".join(missing) + "; on disk: "
                  + ", ".join(sorted(png.name for png in renders.glob("*.png"))))

        document = json.loads(report.read_text(encoding="utf-8"))
        line = next((one for one in document.get("members") or []
                     if one.get("id") == "drawn"), None)
        if not line or line.get("state") != "rendered":
            _fail("avatar-bake-renders",
                  "the report records the resolving member as rendered", repr(line))
        if line.get("files") != names:
            _fail("avatar-bake-renders", "the report names both files",
                  f"files={line.get('files')!r}")
        if sorted(line.get("armour") or {}) != ["chest"]:
            _fail("avatar-bake-renders",
                  "the report carries the armour the render drew",
                  f"armour={line.get('armour')!r}")

        code, output = _run_avatar_verify(drawable, report, renders)
        if code != 0:
            _fail("avatar-bake-renders",
                  "the bake's own report verifies for the rendered member",
                  f"exit {code}: {output[:600]}")

        # A cached member is the same shape as a rendered one: no line until
        # `by_member`, so the removal loop must not index it either.
        code, summary, output = _run_avatar_bake(
            drawable, root, forge=fixture / "forge-drawable", node_stub=True,
            case="avatar-bake-renders")
        if code != 0 or summary.get("rendered") != 0:
            _fail("avatar-bake-renders",
                  "a second bake draws nothing and exits 0",
                  f"exit {code}: {output[:600]}")
        cached = json.loads(report.read_text(encoding="utf-8"))
        line = next((one for one in cached.get("members") or []
                     if one.get("id") == "drawn"), None)
        if not line or line.get("state") != "cached":
            _fail("avatar-bake-renders",
                  "the second bake records the member as cached", repr(line))

        # The canary: the pre-fix removal loop, planted in a copy of the driver
        # with its own `avatars/` sibling, must die on the very member this
        # case draws. A case that stayed green with the index back would not
        # hold the guard.
        driver = root / "driver"
        shutil.copytree(AVATAR_BAKE.parent / "avatars", driver / "avatars")
        shutil.copy2(AVATAR_BAKE, driver / "archive_avatars.py")
        planted = driver / "archive_avatars.py"
        text = planted.read_text(encoding="utf-8")
        guard = '(lines.get(member_id) or {}).get("state")'
        if guard not in text:
            _fail("avatar-bake-renders",
                  "the removal loop indexes a report line defensively",
                  f"the canary cannot find {guard!r} in the driver")
        planted.write_text(text.replace(guard, 'lines[member_id]["state"]', 1),
                           encoding="utf-8", newline="")
        canary = root / "canary"
        canary.mkdir()
        code, summary, output = _run_avatar_bake(
            drawable, canary, forge=fixture / "forge-drawable", driver=planted,
            node_stub=True, case="avatar-bake-renders", require_summary=False)
        if code == 0:
            _fail("avatar-bake-renders",
                  "the case is red when the removal loop's guard is removed",
                  f"the pre-fix driver baked: {output[:400]}")
        if "KeyError" not in output or "drawn" not in output:
            _fail("avatar-bake-renders",
                  "the pre-fix driver dies naming the member it cannot index",
                  output[:600])


# A maximal page per kind: every fact a producer can put on the page is present,
# so the vocabulary is `comments.item_facts` / `comments.quest_facts` run, not a
# second list to keep in step with them.
_ITEM_PAGE = {
    "item": {"id": 1, "name": "Thunderfury", "quality_name": "Legendary",
             "item_class": "Weapon", "subclass": "Sword", "slot": "One-Hand",
             "bonding": "Binds when picked up", "item_level": 80,
             "required_level": 60, "effects": "Equip: Hits things"},
    "sources": [
        {"kind": "drop", "name": "Brontus", "extra": "Beast",
         "zone": "The Barrens", "source_id": 1234},
        {"kind": "vendor", "name": "Galamav the Marksman",
         "zone": "Orgrimmar", "source_id": 6109},
        {"kind": "quest", "name": "The Thunderfury Quest"},
        {"kind": "crafted", "name": "Thunderfury, Blessed Blade",
         "extra": "Blacksmithing"},
    ],
}
_QUEST_PAGE = {
    "quest": {"id": 2, "name": "The Boar Hunt", "zone": "Durotar",
              "faction": "Horde", "quest_level": 5, "required_level": 1,
              "start_npc": "Grunt X", "end_npc": "Grunt Y"},
    "objectives": [{"target_name": "Bristleback Boar"}, {"text": "Another"}],
    "rewards": [{"name": "Boar Slayer"}],
    "chain": {"pre": [{"name": "Before"}], "next": [{"name": "After"}]},
    "detail": {"repeatable": True},
}
# The other start: a quest taken from an item in the bag publishes `start_item`
# where an NPC-started quest publishes `start_npc`.
_QUEST_ITEM_PAGE = {
    "quest": {"id": 3, "name": "An Item Quest", "zone": "Durotar",
              "start_npc": "the item Sealed Letter", "end_npc": "Grunt Z"},
}
# A Forever-added page: the only shape that publishes `era_year`, because only a
# one-year window (2026) can state a date rather than a span.
_QUEST_FOREVER_PAGE = {
    "quest": {"id": 94964, "name": "Bloodmaster's Ring", "zone": "Riverglades",
              "source_db": "quests.json", "source_table": "quests"},
}
_ITEM_FOREVER_PAGE = {
    "item": {"id": 202251, "name": "Bag of Pet Treats", "quality_name": "Common",
             "item_class": "Miscellaneous", "subclass": "Junk", "slot": "Bag",
             "bonding": "", "item_level": 1, "required_level": 1},
    "sources": [],
}
# One maximal page per page kind that has its own template set. Each is shaped
# exactly like the document its route builds, so the vocabulary is the producer
# run, not a second list that could drift from it.
_NPC_PAGE = {
    "npc": {"id": 5827, "name": "Brontus", "zone": "The Barrens",
            "faction": "Creature"},
    "detail": {"title": "Warchief's Herald", "min_level": 27, "max_level": 28,
               "zone": "The Barrens", "elite": 1},
    "loot": [{"item_id": 868, "name": "Ardent Custodian", "extra": "rare elite"}],
    "vendor": [{"item_id": 117, "name": "Tough Jerky"}],
    "quests": [{"name": "The Ardent Errand", "quest_level": 5, "role": "start"}],
}
_SPELL_PAGE = {
    "spell": {"spell_id": 1022, "name": "Blessing of Protection",
              "subtext": "Rank 1", "base_level": "10", "max_level": "0",
              "category_id": "0", "category_name": "Invulnerability (Other)",
              "dispel": "Magic", "mechanic": "invulnerable"},
    "grants": [{"set_id": 1, "set_name": "The Gladiator", "threshold": 2}],
}
_SET_PAGE = {
    "set": {"set_id": 1, "name": "The Gladiator", "required_skill": "197",
            "required_skill_rank": "300", "required_skill_name": "Tailoring"},
    "pieces": [{"id": 11729, "name": "Savage Gladiator Helm", "item_level": 60,
                "slot": "Head"},
               {"id": 11726, "name": "Savage Gladiator Chain", "item_level": 60,
                "slot": "Chest"}],
    "bonuses": [{"threshold": 2, "spell_id": 1301126,
                 "spell_name": "Resist Fear 08"}],
}
# The one fact the generator supplies for every comment rather than the page, so
# a template may require it without the page carrying it.
COMMENT_UNIVERSAL_FACTS = frozenset({"level"})
# A synthetic page only guards what it exercises. These are the keys the
# committed templates actually require, so the pages above must keep producing
# them — the gate's own blind spot, named.
_VOCABULARY_SENTINELS = {
    "item": {"name", "drop_npc", "drop_zone", "vendor_zone", "craft_profession",
             "item_level", "effect", "bonding", "era_phrase", "era_year"},
    "quest": {"name", "reward", "objective", "chain_next", "start_npc",
              "start_item", "repeatable", "faction", "era_phrase", "era_year"},
    "npc": {"name", "zone", "title", "npc_level", "drops", "sells", "quest_name"},
    "spell": {"name", "rank", "spell_level", "category", "dispel", "mechanic",
              "grant_set"},
    "set": {"name", "piece", "piece_other", "profession", "bonus"},
}


def _unknown_requires(document, vocabulary):
    """Templates whose `requires` names a fact the page kind never publishes."""
    kind = document.get("page_kind")
    known = vocabulary.get(kind, set()) | set(COMMENT_UNIVERSAL_FACTS)
    trouble = []
    for entry in document.get("templates") or []:
        unknown = set(entry.get("requires") or ()) - known
        if unknown:
            trouble.append((entry.get("id"), sorted(unknown)))
    return trouble


def case_comment_vocabulary(ctx):
    """A template's `requires` names a fact its page kind publishes.

    `comments.block` selects a template with `facts.get(name)`, so a misspelled
    key does not fail: it removes that template from every page and every other
    gate stays green. The vocabulary here is what the page kinds actually
    publish — `comments.item_facts`, `quest_facts`, `npc_facts`, `spell_facts`
    and `set_facts` run over a maximal page of each kind — and every committed
    template is read as data and validated against it, naming the template, the
    key and the known keys.

    The synthetic pages are the gate's blind spot, so the keys the committed
    templates rely on are listed and must still be produced: a page that stops
    exercising one is a red gate, not a vocabulary that quietly shrank.
    """
    import comments  # noqa: E402  (the module under test, from `module_dir`)

    data = ctx.module_dir / "data" / "comments"
    vocabulary = {
        "item": set(comments.item_facts(_ITEM_PAGE))
                | set(comments.item_facts(_ITEM_FOREVER_PAGE)),
        "quest": set(comments.quest_facts(_QUEST_PAGE))
                 | set(comments.quest_facts(_QUEST_ITEM_PAGE))
                 | set(comments.quest_facts(_QUEST_FOREVER_PAGE)),
        "npc": set(comments.npc_facts(_NPC_PAGE)),
        "spell": set(comments.spell_facts(_SPELL_PAGE)),
        "set": set(comments.set_facts(_SET_PAGE)),
    }
    for kind, sentinels in sorted(_VOCABULARY_SENTINELS.items()):
        missing = sentinels - vocabulary[kind]
        if missing:
            _fail("comment-vocabulary",
                  f"the synthetic {kind} page exercises {sorted(sentinels)}",
                  f"the producers no longer publish {sorted(missing)}; the "
                  f"vocabulary would be missing them")
    kinds = {}
    for path in sorted(data.glob("*.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            _fail("comment-vocabulary", f"{_display(path)} is JSON", str(exc))
        if not document.get("page_kind"):
            continue
        kind = document["page_kind"]
        kinds[kind] = path
        if kind not in vocabulary:
            _fail("comment-vocabulary", f"{_display(path)} has a fact vocabulary",
                  f"no facts builder in comments.py publishes a {kind!r} page")
        if not document.get("templates"):
            _fail("comment-vocabulary", f"{_display(path)} carries templates",
                  "none")
        trouble = _unknown_requires(document, vocabulary)
        if trouble:
            entry, unknown = trouble[0]
            _fail("comment-vocabulary",
                  f"{_display(path)} requires only facts its page publishes",
                  f"template {entry!r} requires unknown fact(s) {unknown}; the "
                  f"{kind} page publishes "
                  f"{sorted(vocabulary[kind] | COMMENT_UNIVERSAL_FACTS)}")
    if not kinds:
        _fail("comment-vocabulary", "the template files are committed",
              "no page_kind in any data/comments/*.json")


def case_comments_silent(ctx):
    """A page with no citable fact carries no fiction, for the authored kinds.

    `block` returns None when no template is eligible, and the server appends
    nothing for a falsy block — so the only way a page with no facts could still
    carry a comment is a template that needs nothing from the page. An empty
    document must produce no fact, select no template and render no block for
    each of npc, spell and set; and every committed template in those files must
    name at least one page fact in `requires`, so the rule cannot be satisfied
    by a template that only needs the universal commenter level.
    """
    import comments  # noqa: E402  (the module under test, from `module_dir`)

    for kind in ("npc", "spell", "set"):
        facts = getattr(comments, kind + "_facts")({})
        if facts:
            _fail("comments-silent",
                  f"an empty {kind} document produces no fact",
                  f"it produced {sorted(facts)}")
        chosen = comments.eligible(kind, facts)
        if chosen:
            _fail("comments-silent",
                  f"an empty {kind} page selects no template",
                  f"it selected {sorted(entry['id'] for entry in chosen)}")
        block = getattr(comments, "for_" + kind)({})
        if block is not None:
            _fail("comments-silent", f"the {kind} block is absent, not empty",
                  f"it drew {block.get('count')} comment(s)")
        for entry in comments.templates(kind):
            if not entry["requires"]:
                _fail("comments-silent",
                      f"{kind} template {entry['id']!r} requires a page fact",
                      "its requires list is empty, so it fires on any page")


# A binding the committed item fixture does not carry. `Quest item` is a real
# phrase in the knowledge base (2,907 live rows) and the world model distinguishes
# it from BoP and BoE, so the sweep would be blind to that half of the rule
# without a page shaped like one.
_QUEST_BINDING_ITEM = {
    "item": {"id": 900001, "name": "Sealed Letter", "bonding": "Quest item",
             "quality": 1, "quality_name": "Common", "item_level": 1,
             "required_level": 1, "item_class": "Quest", "subclass": "Quest",
             "slot": "Non-equippable"},
    "sources": [],
}


def _load_world(module_dir):
    """`data/world.json`, validated as the vocabulary every template reads."""
    path = Path(module_dir) / "data" / "world.json"
    if not path.is_file():
        _fail("comments-world", "data/world.json describes the era and its containers",
              "the world model is missing")
    try:
        model = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        _fail("comments-world", f"{_display(path)} is JSON", str(exc))
    if not str(model.get("era") or "").strip():
        _fail("comments-world", "data/world.json names its era", "era is empty")
    bindings = model.get("bindings")
    if not isinstance(bindings, dict) or not bindings:
        _fail("comments-world", "data/world.json maps binding phrases to tokens",
              "bindings is not a non-empty object")
    tokens = set(bindings.values())
    if len(tokens) < 2 or any(not isinstance(token, str) or not token
                              for token in tokens):
        _fail("comments-world", "every binding phrase maps to a named token",
              f"tokens: {sorted(map(str, tokens))}")
    institutions = model.get("institutions")
    if not isinstance(institutions, dict) or not institutions:
        _fail("comments-world", "data/world.json lists the era's containers",
              "institutions is not a non-empty object")
    for name, spec in sorted(institutions.items()):
        accepts = (spec or {}).get("accepts")
        if not isinstance(accepts, list) or not accepts:
            _fail("comments-world", f"container {name!r} names what it accepts",
                  repr(accepts))
        unknown = sorted(set(accepts) - tokens)
        if unknown:
            _fail("comments-world",
                  f"container {name!r} accepts only binding tokens",
                  f"unknown token(s) {unknown}")
        words = (spec or {}).get("words")
        if (not isinstance(words, list) or not words
                or not all(isinstance(word, str) and word for word in words)):
            _fail("comments-world", f"container {name!r} names the phrases a "
                  "template may use", repr(words))
    return model, tokens


def _template_institution_static(template_files, model, tokens):
    """Every static rule a template must satisfy, as named violations."""
    institutions = model["institutions"]
    violations = []
    count = 0
    for path in template_files:
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            _fail("comments-world", f"{_display(path)} is JSON", str(exc))
        if not document.get("page_kind"):
            continue
        for entry in document.get("templates") or []:
            count += 1
            template_id = entry.get("id")
            text = entry.get("text") or ""
            declared = entry.get("institutions") or []
            binds = entry.get("binds")
            allowed = set(binds) if binds is not None else set(tokens)
            if binds is not None:
                unknown = sorted(set(binds) - tokens)
                if unknown:
                    violations.append(
                        f"{template_id!r} has unknown binding(s) {unknown}")
            if entry.get("assumes_transferable") and "bop" in allowed:
                violations.append(
                    f"{template_id!r} assumes a transferable item but its "
                    f"bindings include bop")
            for institution in declared:
                if institution not in institutions:
                    violations.append(
                        f"{template_id!r} names {institution!r}, which "
                        f"data/world.json does not have")
                    continue
                refused = sorted(allowed - set(institutions[institution]["accepts"]))
                if refused:
                    violations.append(
                        f"{template_id!r} places items in {institution!r} but "
                        f"allows binding(s) it refuses: {refused}")
                if "bop" not in institutions[institution]["accepts"] and \
                        not entry.get("assumes_transferable"):
                    violations.append(
                        f"{template_id!r} uses {institution!r}, a transfer "
                        f"container, without `assumes_transferable`")
            folded = text.casefold()
            detected = {name for name, spec in institutions.items()
                        if any(word.casefold() in folded for word in spec["words"])}
            missing = sorted(detected - set(declared))
            extra = sorted(set(declared) - detected)
            if missing:
                violations.append(
                    f"{template_id!r} names {missing} without declaring "
                    f"it in `institutions`")
            if extra:
                violations.append(
                    f"{template_id!r} declares {extra} without naming it in "
                    f"its text")
    return count, violations


def case_comments_world(ctx):
    """A comment's containers are the era's, and they accept the item's binding.

    `data/world.json` is the model the templates were missing: the era's binding
    phrases, the containers that exist, and which bindings each will hold. A
    template that names a container declares it; a template that assumes the item
    can be handed on declares the bindings it is true for. The case reads the
    template files as data first (so the current tree fails by name, not by a
    stack trace), then sweeps `comments.for_item` over every named fixture item
    plus one page per binding the fixture does not carry, and counts the rendered
    comments it checked against every container's `accepts` list.

    The file rules and the sweep prove different halves: a template can be
    well-declared and still be selected for the wrong item if the generator stops
    reading the declaration, so the planted `_world_matches` canary requires the
    sweep to go red on a BoP item.
    """
    import comments  # noqa: E402  (the module under test, from `module_dir`)

    model, tokens = _load_world(ctx.module_dir)
    institutions = model["institutions"]
    template_files = sorted((Path(ctx.module_dir) / "data" / "comments").glob("*.json"))
    if not template_files:
        _fail("comments-world", "data/comments carries templates", "no JSON files")
    template_count, violations = _template_institution_static(
        template_files, model, tokens)
    if violations:
        _fail("comments-world",
              "every template names only containers the world model has, and "
              "only bindings those containers accept",
              "; ".join(violations))

    connection = ctx.search.connect(ctx.read_db)
    try:
        item_ids = [row[0] for row in connection.execute(
            "SELECT id FROM items WHERE name IS NOT NULL AND trim(name) <> '' "
            "ORDER BY id")]
        samples = [{"item": ctx.search.item(connection, item_id),
                    "sources": ctx.search.item_sources(connection, item_id, connection)}
                   for item_id in item_ids]
    finally:
        connection.close()
    if not samples:
        _fail("comments-world", "the fixture carries named items to sweep",
              "no named rows")
    samples.append(_QUEST_BINDING_ITEM)

    covered = {comments.binding_token(document["item"].get("bonding"), model)
               for document in samples}
    blind = sorted(tokens - covered)
    if blind:
        _fail("comments-world", "the sweep covers every binding the world names",
              f"{blind} never appears; those rules would be checked against nothing")

    reachable = set()
    conflicts = []
    for document in samples:
        item_id = document["item"].get("id")
        token = comments.binding_token(document["item"].get("bonding"), model)
        facts = comments.item_facts(document)
        for entry in comments.eligible("item", facts):
            reachable.add(entry["id"])
            if entry.get("assumes_transferable") and token == "bop":
                conflicts.append(
                    f"template {entry['id']!r} assumes a transferable item but "
                    f"was eligible for BoP item {item_id}")
            for institution in entry.get("institutions") or []:
                if token not in institutions[institution]["accepts"]:
                    conflicts.append(
                        f"template {entry['id']!r} places {token} item {item_id} "
                        f"in {institution!r}, which refuses {token}")
    if conflicts:
        _fail("comments-world",
              "no eligible template puts an item in a container that refuses "
              "its binding", "; ".join(conflicts))

    unreachable = sorted({entry["id"] for entry in comments.templates("item")}
                         - reachable)
    if unreachable:
        _fail("comments-world",
              "every item template is satisfied by at least one real item",
              f"unreachable template(s): {unreachable}")

    rendered = 0
    rendered_conflicts = []
    for document in samples:
        item_id = document["item"].get("id")
        token = comments.binding_token(document["item"].get("bonding"), model)
        block = comments.for_item(document)
        if not block:
            continue
        for comment in block["items"]:
            rendered += 1
            body = comment["body"].casefold()
            for institution, spec in institutions.items():
                if any(word.casefold() in body for word in spec["words"]):
                    if token not in spec["accepts"]:
                        rendered_conflicts.append(
                            f"item {item_id} ({token}) rendered "
                            f"{institution!r}: {comment['body']!r}")
    if rendered_conflicts:
        _fail("comments-world",
              "no rendered comment places an item in a container that refuses "
              "its binding", "; ".join(rendered_conflicts))
    if rendered < 20:
        _fail("comments-world", "the sweep renders the block on most items",
              f"only {rendered} comments across {len(samples)} pages")
    print(f"comments-world: {template_count} templates, {len(samples)} pages, "
          f"{rendered} rendered comments, 0 container conflicts")


# The three era outcomes, planted into a temporary read model so the case does
# not depend on which rows the fixture happens to carry. Each row is shaped like
# its live counterpart: the ids and the `source_db` values are the live model's,
# and the pages are the ones the owner reported.
_ERA_PAGES = (
    ("forever", {"id": 94964, "name": "Bloodmaster's Ring", "zone": "Riverglades",
                 "quest_level": 43, "required_level": 36,
                 "source_db": "quests.json", "source_table": "quests"}, (2026, 2026)),
    ("client", {"id": 1, "name": 'The "Chow" Quest (123)aa', "quest_level": 4,
                "required_level": 1, "start_npc": "Simple Parchment",
                "source_db": "quests.json", "source_table": "quests"},
     (2004, 2006)),
    ("unpinnable", {"id": 60860, "name": "Your Reward has Arrived!",
                    "source_db": "quests.json", "source_table": "quests"}, None),
)


def case_comment_era(ctx):
    """A comment's year is true of the page it sits on, or it is not said.

    Three outcomes, three behaviours, all read off the rendered page:

    * a Forever-added row (*Bloodmaster's Ring*, 94,964) speaks from 2026;
    * a row in the client's era (*The "Chow" Quest*, id 1) speaks from inside
      2004-2006 and from no year outside it;
    * a row whose origin cannot be pinned (a seasonal quest id between the two
      ranges) carries no year at all, because a guessed year is the defect the
      rule exists to end.

    The templates are refused if one spells a year (`era-literal`), so the
    number can only arrive through `{era_year}`/`{era_phrase}` and the window
    check. The same rule is swept over every named fixture item, because the
    same author wrote both template files.
    """
    import comments  # noqa: E402  (the module under test, from `module_dir`)

    for kind in ("item", "quest"):
        try:
            comments.templates(kind)
        except ValueError as exc:
            _fail("comment-era",
                  f"every {kind} template interpolates its era", str(exc))
    windows = comments.era_windows()
    if set(windows) != {"client", "forever"}:
        _fail("comment-era", "world.json names the client and Forever eras",
              sorted(windows))

    with tempfile.TemporaryDirectory(prefix="comment-era-") as tmp:
        read_db = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, read_db)
        connection = sqlite3.connect(str(read_db))
        try:
            for _, page, _ in _ERA_PAGES:
                columns = ", ".join(page)
                marks = ", ".join("?" * len(page))
                connection.execute(
                    f"INSERT OR REPLACE INTO r_quests ({columns}) VALUES ({marks})",
                    list(page.values()))
            connection.commit()
        finally:
            connection.close()

        def section(quest_id):
            status, _, body, _ = ctx.server.respond(
                f"/quest/{quest_id}", {}, read_db, read_db)
            if status != 200:
                _fail("comment-era", f"200 for the planted quest {quest_id}",
                      str(status))
            return _comments_section(body.decode("utf-8"), "comment-era")

        def comments_text(section_text):
            """The comment bodies only: a roster's `played_since` is the
            player's own history, not a claim about the page's timeline."""
            return re.findall(r'<p class="comment__text">(.*?)</p>', section_text,
                              re.DOTALL)

        seen = {}
        for name, page, window in _ERA_PAGES:
            text = section(page["id"])
            bodies = comments_text(text)
            if not bodies:
                _fail("comment-era", f"the {name} page carries comment bodies",
                      text[:300])
            years = [int(year) for body in bodies for year in
                     re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", body)]
            if window is None:
                if years:
                    _fail("comment-era",
                          "a page whose origin cannot be pinned carries no year",
                          f"the {name} page rendered {sorted(set(years))}: "
                          f"{bodies}")
                continue
            if not years:
                _fail("comment-era",
                      f"the {name} page carries an era-bearing line", str(bodies))
            outside = sorted({year for year in years
                              if not window[0] <= year <= window[1]})
            if outside:
                _fail("comment-era",
                      f"every year on the {name} page is inside "
                      f"{window[0]}-{window[1]}",
                      f"{outside} in {bodies}")
            seen[name] = sorted(set(years))

        # The same rule over the generator, on every named fixture item: a line
        # may not state a year outside the item's own id-space window.
        connection = ctx.search.connect(ctx.read_db)
        try:
            item_ids = [row[0] for row in connection.execute(
                "SELECT id FROM items WHERE name IS NOT NULL AND trim(name) <> '' "
                "ORDER BY id")]
            samples = [{"item": ctx.search.item(connection, item_id),
                        "sources": ctx.search.item_sources(connection, item_id,
                                                          connection)}
                       for item_id in item_ids]
        finally:
            connection.close()
        for document in samples:
            block = comments.for_item(document)
            if not block:
                continue
            item_id = document["item"]["id"]
            years = [int(year) for comment in block["items"]
                     for year in re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)",
                                            comment["body"])]
            outside = sorted({year for year in years
                              if not windows["client"]["from"] <= year
                              <= windows["client"]["to"]})
            if outside:
                _fail("comment-era",
                      f"item {item_id}'s words stay inside its era", str(outside))
        print(f"comment-era: {seen} on 3 planted quest pages, "
              f"{len(samples)} fixture item pages")


def case_item_sources(ctx):
    def page(item_id):
        status, _, body, _ = ctx.server.respond(f"/item/{item_id}", {},
                                             ctx.read_db, ctx.read_db)
        if status != 200:
            _fail("item-sources", f"200 for item {item_id}", str(status))
        return body.decode("utf-8")

    def section(text, heading):
        marker = f"<h2>{heading} ("
        start = text.find(marker)
        if start < 0:
            _fail("item-sources", f"a {heading!r} section", text[:600])
        end = text.find("</section>", start)
        return text[start:end]

    def in_order(text, names, where):
        positions = []
        for name in names:
            index = text.find(name)
            if index < 0:
                _fail("item-sources", f"{name!r} in {where}", text[:600])
            positions.append(index)
        if positions != sorted(positions):
            _fail("item-sources", f"{where} order {names}",
                  f"{where} renders them in a different order")

    known = {kind for kind, _, _ in ctx.view.SOURCE_SECTIONS}
    conn = ctx.search.connect(ctx.read_db)
    try:
        stored_kinds = {row["kind"] for row in conn.execute(
            "SELECT DISTINCT kind FROM item_sources").fetchall()}
        ordered = [(row["kind"], row["name"], row["source_id"])
                   for row in ctx.search.item_sources(conn, ORDERING_ITEM)]
    finally:
        conn.close()
    unlisted = sorted(str(kind) for kind in stored_kinds - known)
    if unlisted:
        _fail("item-sources",
              "every stored source kind is named in view.SOURCE_SECTIONS",
              f"unlisted kinds: {unlisted}")
    expected_order = [
        ("drop", "Zeta Warden", 10),
        ("drop", "alpha beast", 30),
        ("drop", "Beta Beast", 20),
        ("vendor", "alpha vendor", 3999),
        ("vendor", "Alpha Vendor", 4000),
        ("vendor", "zeta Vendor", 4001),
    ]
    if ordered != expected_order:
        _fail("item-sources",
              f"item {ORDERING_ITEM} ignores storage order: {expected_order}",
              f"{ordered}")

    jerky = page(117)
    for heading in ("Sold by", "Found in objects", "Found in containers", "Crafted by"):
        if heading not in jerky:
            _fail("item-sources", f"{heading} on item 117", jerky[:600])
    thunderfury = page(19019)
    if "Rewarded by" not in thunderfury:
        _fail("item-sources", "Rewarded by on item 19019", thunderfury[:600])
    custodian = page(868)
    for heading in ("Dropped by (2)", "Sold by (2)"):
        if heading not in custodian:
            _fail("item-sources", f"{heading} on item 868", custodian[:600])
    in_order(section(custodian, "Dropped by"),
             ["Morgaine the Sly", "Brontus"], "item 868 drops")
    in_order(section(custodian, "Sold by"),
             ["Archibald Kava", "Varia Hardhide"], "item 868 vendors")
    ordering_page = page(ORDERING_ITEM)
    in_order(section(ordering_page, "Dropped by"),
             ["Zeta Warden", "alpha beast", "Beta Beast"], "item 4242 drops")
    in_order(section(ordering_page, "Sold by"),
             ["alpha vendor", "Alpha Vendor", "zeta Vendor"], "item 4242 vendors")

    # A `source_id = 0` row is the knowledge base's synthesized aggregate — one
    # line standing in for sources it never recorded one by one. It has no
    # source to name, so it is never a row of a "Dropped by" table: a one-row
    # table reads as a creature that was actually seen, and this is a summary of
    # creatures that were not. When it is the only drop row, no table is drawn.
    dropped = section(custodian, "Dropped by")
    if "World drop" in dropped:
        _fail("item-sources", "no synthesized aggregate row in the drop table",
              dropped[:600])
    if "synthesized aggregate" not in custodian:
        _fail("item-sources",
              "a note naming the synthesized aggregate row", custodian[:600])
    only_aggregate = ctx.view.item_page({
        "item": {"id": 1, "name": "Aggregate Only", "quality": 2,
                 "source_summary": "World drop: 191 creatures, lvl 39-47"},
        "sources": [{"kind": "drop", "source_id": 0, "name": "World drop",
                     "min_level": 39, "max_level": 47, "chance": 0.0012}],
    })
    headings = [block.get("title") or "" for block in only_aggregate
                if block.get("kind") == "section"]
    notices = " ".join(block.get("text") or "" for block in only_aggregate
                       if block.get("kind") == "notice")
    if any(heading.startswith("Dropped by") for heading in headings):
        _fail("item-sources", "no drop table for an item with only an aggregate",
              str(headings))
    if "synthesized aggregate" not in notices:
        _fail("item-sources", "the aggregate note on an aggregate-only item",
              notices[:400])
    if "No drop, vendor or other source is recorded" in notices:
        _fail("item-sources", "no false 'no source recorded' notice",
              notices[:400])

    # A single real row is one fact, so the page states it rather than drawing
    # a header over one body row. Two or more still earn the table (868 above),
    # and zero rows keep the unverified notice with no table at all.
    one_row = ctx.view.item_page({
        "item": {"id": 2, "name": "Single Drop", "quality": 2},
        "sources": [{"kind": "drop", "source_id": 5811, "name": "Brontus",
                     "min_level": 27, "max_level": 27, "zone": "The Barrens",
                     "extra": "rare elite", "chance": 1.282}],
    })
    tables = [block.get("title") or "" for block in one_row
              if block.get("kind") == "section"]
    if tables:
        _fail("item-sources", "no table for exactly one drop row", str(tables))
    said = [block.get("text") or "" for block in one_row
            if block.get("kind") == "prose"
            and block.get("title") == "Dropped by"]
    if not said:
        _fail("item-sources", "a 'Dropped by' sentence for one drop row",
              str([(block.get("kind"), block.get("title")) for block in one_row]))
    sentence = said[0]
    for fact in ("Brontus", "at level 27", "in The Barrens", "rare elite",
                 "at up to 1.282% of kills"):
        if fact not in sentence:
            _fail("item-sources", f"{fact!r} in the one-row sentence", sentence)
    one_row_html = ctx.html.render(one_row)
    if "<table" in one_row_html:
        _fail("item-sources", "no table element for one drop row",
              one_row_html[:600])
    if "Dropped by" not in one_row_html:
        _fail("item-sources", "the 'Dropped by' heading over the sentence",
              one_row_html[:600])

    no_rows = ctx.view.item_page({
        "item": {"id": 3, "name": "Unrecorded", "quality": 1}, "sources": [],
        "built_at": "2026-12-02T04:53:37Z", "build": "1.60.1.71139",
    })
    zero_tables = [block.get("title") or "" for block in no_rows
                   if block.get("kind") == "section"]
    if zero_tables:
        _fail("item-sources", "no table for zero source rows", str(zero_tables))
    zero_notices = " ".join(block.get("text") or "" for block in no_rows
                            if block.get("kind") == "notice")
    if "Source is unverified for this item" not in zero_notices:
        _fail("item-sources", "the existing zero-row absence phrasing",
              zero_notices[:400])
    if "<table" in ctx.html.render(no_rows):
        _fail("item-sources", "no table element for zero source rows",
              ctx.html.render(no_rows)[:600])


# The flip's own entities: item 13349 (Scepter of the Unholy) and NPC 99
# (Morgaine the Sly), the pairs the fixture's committed flip slice answers.
# Neither page is one numbers_gate scans, so the flip's evidence rides here
# while the scanned pages prove the flip leaves them byte-identical.
FLIP_ITEM = 13349
FLIP_NPC = 99


def _flip_page(ctx, path, case):
    status, _, body, _ = ctx.server.respond(path, {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail(case, f"200 for {path}", f"{status} {body[:200]!r}")
    return body.decode("utf-8")


def case_flip_item(ctx):
    """The item page draws the flip index's rows, not the knowledge base's.

    Item 13349 carries the flip's three shapes at once: the pair the dump and
    the KB both hold (99 -> 13349), where the server's chance — 1.5, a grouped
    reference row's derived share — displaces the KB's 3.5, and the KB's
    figure travels in the row's `stale`, quoted beside the count; the pair only
    the dump holds (3074 -> 13349), drawn with the KB's own name vocabulary
    resolved; and the vendor pair only the KB holds (Varia sells 13349), still
    drawn rather than dropped. The flip's rows are labelled with the dataset
    that answered them; the KB's rows keep the plain heading.
    """
    text = _flip_page(ctx, f"/item/{FLIP_ITEM}", "flip-item")
    for needle in ("Dropped by (2) · forever dump", "Varia Hardhide",
                   "Morgaine the Sly", "2.5%", "1.5%",
                   "kept as stale rather than drawn",
                   "Morgaine the Sly 3.5%", "Sold by · forever dump",
                   "Morgaine the Sly sells it", "Sold by",
                   "Varia Hardhide sells it",
                   "TDB_full_world_forever_2026_10_14.sql"):
        if needle not in text:
            _fail("flip-item", f"{needle!r} on the flipped item page",
                  text[:1600])
    # The KB's own percentage is quoted as stale, never drawn as the pair's
    # chance: the server's figure is the one the row carries.
    if "at up to 3.5% of kills" in text:
        _fail("flip-item", "the KB's chance drawn as the pair's own",
              text[:1600])


def case_flip_npc(ctx):
    """The NPC page draws the flip index's rows in the creature's direction.

    Morgaine (99) carries the flip both ways: the pair the dump holds for
    13349 is drawn with the server's chance and the KB's displaced 3.5 quoted
    as stale, the pair only the KB holds (868) is still drawn in the plain
    section, the coverage notice names both indexes and the rows each drew,
    and her vendor row comes from the index too.
    """
    text = _flip_page(ctx, f"/npc/{FLIP_NPC}", "flip-npc")
    for needle in ("Morgaine the Sly", "Drops (1) · forever dump",
                   "Drops (1)", "Scepter of the Unholy", "Ardent Custodian",
                   "1.5%", "kept as stale rather than drawn",
                   "Scepter of the Unholy 3.5%",
                   "Vendor stock (1) · forever dump", "flip index",
                   "TDB_full_world_forever_2026_10_14.sql"):
        if needle not in text:
            _fail("flip-npc", f"{needle!r} on the flipped NPC page",
                  text[:1600])
    # The KB-only pair is drawn, not dropped: its own 3.5 stands beside the
    # server's row.
    if "3.5%" not in text:
        _fail("flip-npc", "the KB-only pair's chance", text[:1600])


def case_flip_absent(ctx):
    """No index configured, or one that is not the index: the KB's rows.

    The flip is opt-in by configuration. With `NOTTHOTT_FLIP_INDEX` unset —
    the default a host keeps until the export-scheduling card points it at an
    export — or pointing at a file that is not the index, the pages draw
    exactly the rows they drew before the index existed: the server's
    percentages and the flip's label appear nowhere, because absence is a
    fact, not a failed page.
    """
    with _env(NOTTHOTT_FLIP_INDEX=None):
        text = _flip_page(ctx, f"/item/{FLIP_ITEM}", "flip-absent")
    for needle in ("3.5%", "Morgaine the Sly", "Varia Hardhide"):
        if needle not in text:
            _fail("flip-absent", f"{needle!r} on the unflipped item page",
                  text[:1600])
    for forbidden in ("1.5%", "2.5%", "forever dump", "kept as stale",
                      "flip index"):
        if forbidden in text:
            _fail("flip-absent", f"{forbidden!r} drawn with no index",
                  text[:1600])
    # A configured path that is not the index is absence too: the same rows.
    with tempfile.TemporaryDirectory(prefix="flip-absent-") as tmp:
        broken = Path(tmp) / "index.json"
        broken.write_text('{"schema": "not-the-index"}', encoding="utf-8")
        with _env(NOTTHOTT_FLIP_INDEX=str(broken)):
            wrong = _flip_page(ctx, f"/item/{FLIP_ITEM}", "flip-absent")
    for forbidden in ("1.5%", "forever dump", "kept as stale"):
        if forbidden in wrong:
            _fail("flip-absent", f"{forbidden!r} drawn from a wrong schema",
                  wrong[:1600])


def case_item_unverified(ctx):
    """Zero rows in `item_sources` is a coverage gap, not "this item has none".

    The KB's builder discards every quest-only loot row, so item 20028 has no
    row here while a dataset we pin carries two 80% rows for it (t_bcbc8fbd).
    The page must call the answer unverified, name the two build stamps it
    consulted, and leave the aggregate-only item's own notice in place.
    """
    document = {
        "item": {"id": 20028, "name": "Glittering Dust", "quality": 1},
        "sources": [],
        "built_at": "2026-12-02T04:53:37Z",
        "build": "1.60.1.71139",
    }
    blocks = ctx.view.item_page(document)
    notices = " ".join(block.get("text") or "" for block in blocks
                       if block.get("kind") == "notice")
    if "unverified" not in notices:
        _fail("item-unverified", "an 'unverified' notice on zero rows",
              notices[:400])
    for stamp in ("2026-12-02T04:53:37Z", "1.60.1.71139"):
        if stamp not in notices:
            _fail("item-unverified",
                  f"the consulted build stamp {stamp} in the notice",
                  notices[:400])
    for forbidden in ("No drop, vendor or other source is recorded",
                      "has no source", "nothing drops", "cannot be obtained"):
        if forbidden.lower() in notices.lower():
            _fail("item-unverified", f"no {forbidden!r} claim", notices[:400])
    # The tooltip is a hover card with no source claim at all: the page owns
    # the provenance sentence, so the fragment must not grow a second one.
    if any(block.get("kind") == "notice"
           for block in ctx.view.item_tooltip(document)):
        _fail("item-unverified", "no notice in the item tooltip",
              str(ctx.view.item_tooltip(document))[:400])
    # A read model built before the `build` key existed still says unverified
    # and names the missing stamp instead of dropping it.
    bare = ctx.view.item_page({
        "item": {"id": 7, "name": "No Stamps", "quality": 0},
        "sources": [],
    })
    bare_notices = " ".join(block.get("text") or "" for block in bare
                            if block.get("kind") == "notice")
    if "unverified" not in bare_notices or "unrecorded" not in bare_notices:
        _fail("item-unverified", "an unrecorded stamp is named as such",
              bare_notices[:400])

    # The rendered page, from an item row with no `item_sources` row at all:
    # the same shape item 20028 has in the live knowledge base.
    with tempfile.TemporaryDirectory(prefix="chat-gates-unverified-") as tmp:
        fixture_copy = Path(tmp) / "fixture"
        shutil.copytree(ctx.fixture, fixture_copy)
        conn = sqlite3.connect(str(fixture_copy / "read.db"))
        try:
            # `OR REPLACE`: the overlay case seeds this same id, and a case
            # must not depend on which of the two ran first.
            conn.execute("INSERT OR REPLACE INTO items (id, name, quality) "
                         "VALUES (20028, 'Glittering Dust', 1)")
            # The fixture's overlay carries this item's quest-only drops, and
            # with a source row the page is right to draw them. The case is
            # about a zero-row item, so empty every source table first.
            for table in ("item_sources", "item_source_overlay"):
                try:
                    conn.execute(f"DELETE FROM {table} WHERE item_id = 20028")
                except sqlite3.Error:
                    pass
            conn.commit()
        finally:
            conn.close()
        status, _, body, _ = ctx.server.respond(
            "/item/20028", {}, fixture_copy / "read.db",
            fixture_copy / "read.db")
        if status != 200:
            _fail("item-unverified", "200 for the zero-row item 20028",
                  str(status))
        page = body.decode("utf-8")
        for needle in ("unverified", "2026-12-02T04:53:37Z",
                       "1.60.1.71139", "item_sources"):
            if needle not in page:
                _fail("item-unverified", f"{needle!r} on the rendered page",
                      page[:600])
        if "No drop, vendor or other source is recorded" in page:
            _fail("item-unverified", "no false 'no source recorded' notice",
                  page[:600])

    # The aggregate-only item keeps the sentence about the table it already had;
    # the two cases are different claims and must not collapse into one.
    aggregate = ctx.view.item_page({
        "item": {"id": 868, "name": "Ardent Custodian", "quality": 2},
        "sources": [{"kind": "drop", "source_id": 0, "name": "World drop"}],
        "built_at": "2026-12-02T04:53:37Z",
        "build": "1.60.1.71139",
    })
    aggregate_notices = " ".join(block.get("text") or "" for block in aggregate
                                 if block.get("kind") == "notice")
    if "synthesized aggregate" not in aggregate_notices:
        _fail("item-unverified", "the aggregate-only notice is unchanged",
              aggregate_notices[:400])
    if "unverified" in aggregate_notices:
        _fail("item-unverified", "the two zero-row cases keep their own notices",
              aggregate_notices[:400])

    # A quest-objective item the index does reach draws no source notice.
    sourced = ctx.view.item_page({
        "item": {"id": 19019, "name": "Thunderfury", "quality": 5},
        "sources": [{"kind": "quest", "source_id": 7787,
                     "name": "Rise, Thunderfury!"}],
        "built_at": "2026-12-02T04:53:37Z",
        "build": "1.60.1.71139",
    })
    if any("unverified" in (block.get("text") or "")
           for block in sourced if block.get("kind") == "notice"):
        _fail("item-unverified", "no source notice when the index has a row",
              str(sourced)[:600])
def case_item_source_attribution(ctx):
    """A row the KB's builder discards is drawn, attributed, and never borrowed.

    The KB's upstream builder does `if chance < 0: continue  # quest-only drop`,
    so a quest-only drop never becomes an `item_sources` row and the item has no
    source at all. The read model's overlay carries those rows from the pinned
    polestar dataset. The page must draw them, label the dataset and its
    version, print the file and hash they came from, and never let a KB-only
    item grow a dataset label it does not have.
    """
    def page(item_id):
        status, _, body, _ = ctx.server.respond(f"/item/{item_id}", {},
                                                ctx.read_db, ctx.read_db)
        if status != 200:
            _fail("item-source-attribution", f"200 for item {item_id}",
                  str(status))
        return body.decode("utf-8")

    conn = ctx.search.connect(ctx.read_db)
    try:
        rows = ctx.search.item_sources(conn, QUEST_ONLY_ITEM, conn)
    finally:
        conn.close()
    if any(not row.get("dataset") for row in rows):
        _fail("item-source-attribution",
              "every source row names the dataset it came from",
              str([row.get("dataset") for row in rows]))
    drops = [(row["name"], row["kind"], row["chance"], row["dataset"],
              row["dataset_version"])
             for row in rows if row["kind"] == "drop"]
    expected = [("Blood Elf Reclaimer", "drop", 80.0, "polestar", "2026.11.2"),
                ("Blood Elf Surveyor", "drop", 80.0, "polestar", "2026.11.2")]
    if drops != expected:
        _fail("item-source-attribution",
              f"item {QUEST_ONLY_ITEM} keeps both quest-only drops in page order",
              str(drops))

    text = page(QUEST_ONLY_ITEM)
    heading = "Dropped by (2) · polestar 2026.11.2"
    if heading not in text:
        _fail("item-source-attribution", f"the labelled section {heading!r}",
              text[:900])
    for name, level, zone in (("Blood Elf Surveyor", "51-52", "Azshara"),
                              ("Blood Elf Reclaimer", "52-53", "Azshara")):
        row = (f"<tr><td>{name}</td><td>{level}</td><td>{zone}</td>"
               f"<td>quest-only drop</td><td>80%</td></tr>")
        if row not in text:
            _fail("item-source-attribution", f"the row for {name}", row)
    for fragment in ("forever-db/data/item_source.jsonl", OVERLAY_SHA256,
                     "v0.4.3.1"):
        if fragment not in text:
            _fail("item-source-attribution",
                  f"the provenance fragment {fragment!r}", text[:900])
    if "No drop, vendor or other source is recorded" in text:
        _fail("item-source-attribution",
              "no negative 'no source recorded' notice once a row exists",
              text[:900])

    # An object the KB cannot name is still a row, and says so. One object row
    # is a sentence, not a section: the heading carries the dataset, the text
    # carries the unresolved name.
    object_heading = "Found in objects · polestar 2026.11.2"
    if object_heading not in text:
        _fail("item-source-attribution", f"the labelled heading {object_heading!r}",
              text[:900])
    if "Found in objects (1)" in text:
        _fail("item-source-attribution",
              "no table header over a single object row", text[:900])
    if "Found in (name unresolved)" not in text:
        _fail("item-source-attribution",
              "an unresolved object name is named, not left blank", text[:900])

    # The label is not decoration on every page: a KB-only item keeps its own.
    if "polestar" in page(GOLDEN_ITEM):
        _fail("item-source-attribution",
              f"no dataset label on KB-only item {GOLDEN_ITEM}", "labelled")


def case_item_models(ctx):
    """A shared model is client data, shown only where the KB can link it.

    Item 868 and 13349 share display 19713 in the client's appearance tables.
    The block names the client's count, lists the KB's rows, and stops at the
    cap — a display group can hold 67 items and the page must stay a discovery
    path rather than a dump.
    """
    status, _, body, _ = ctx.server.respond("/item/868", {}, ctx.read_db, ctx.read_db)
    page = body.decode("utf-8")
    if status != 200:
        _fail("item-models", "200 for item 868", str(status))
    if "Same model as (1)" not in page:
        _fail("item-models", "the client's same-model count on 868", page[:600])
    if "/item/13349" not in page or "Scepter of the Unholy" not in page:
        _fail("item-models", "the KB's sibling rendered as a link", page[:600])

    cap = ctx.view.SAME_MODEL_SHOWN
    many = [{"id": 1000 + index, "name": f"Model Twin {index:02d}",
             "quality": 2, "item_level": 10} for index in range(cap + 8)]
    blocks = ctx.view.item_page({
        "item": {"id": 999, "name": "Capped", "quality": 4},
        "models": {"status": "resolved", "display_id": 5, "total": len(many) + 6,
                   "known": len(many), "shown": many},
    })
    sections = [block for block in blocks if block.get("kind") == "section"
                and (block.get("title") or "").startswith("Same model as")]
    if not sections:
        _fail("item-models", "a same-model section", str(blocks)[:600])
    rows = sections[0].get("rows") or []
    if len(rows) != cap:
        _fail("item-models", f"{cap} rows, the cap", f"{len(rows)} rows")
    text = " ".join(block.get("text") or "" for block in blocks
                    if block.get("kind") == "notice")
    if "Showing" not in text or str(len(many) + 6) not in text:
        _fail("item-models", "a note naming the client's total", text[:400])
    unknown = ctx.view.item_page({
        "item": {"id": 998, "name": "No Model", "quality": 1},
        "models": {"status": "unknown"},
    })
    if any((block.get("title") or "").startswith("Same model as") for block in unknown):
        _fail("item-models", "no same-model block when the client has no row",
              str(unknown)[:400])
    cold = ctx.view.item_page({
        "item": {"id": 997, "name": "Cold Tables", "quality": 1},
        "models": {"status": "unavailable", "detail": "ItemAppearance_missing"},
    })
    cold_text = " ".join(block.get("text") or "" for block in cold
                         if block.get("kind") == "notice")
    if "appearance tables are unavailable" not in cold_text:
        _fail("item-models", "a named unreadable-table notice", cold_text[:400])


# The model render cache's pins. Item 868 shares display 19713 with 13349 in the
# fixture's own appearance tables, so the page's own hop (item -> display) is
# exercised, not stubbed; item 11726 has no appearance row at all. Brontus is the
# fixture creature, and the display index is the cache's own file.
MODEL_ITEM = GOLDEN_ITEM
MODEL_DISPLAY = 19713
MODEL_DISPLAY_FDID = 148234
MODEL_DISPLAYLESS_ITEM = 11726
NPC_MODEL = 5827
NPC_DISPLAY = 127670
NPC_DISPLAY_FDID = 306773
# The attribution line every drawn model carries. The words are the `client`
# origin class's, in the spike's own spelling: a reworded credit is a review
# finding, not a style choice.
MODEL_CREDIT = "WoW: Forever client files (DB2 tables, DBCache, WDB caches)"
# A WebP signature is all the route needs to prove; the real bytes are the
# backfill's, and the fixture only has to be one image file.
MODEL_WEBP = b"RIFF\x26\x00\x00\x00WEBPVP8 fixture-gates-bytes"


def _model_manifest(kinds):
    """A cache manifest for the fixture: `{kind: [(display, m2 fdid)]}`."""
    sections = {}
    for kind, rows in kinds.items():
        renders = {}
        for display, fdid in rows:
            file_name = f"{kind}-{display}.webp"
            renders[str(display)] = {
                "display_id": display, "kind": kind, "origin": "client",
                "build": CLIENT_FIXTURE_BUILD, "m2_fdid": fdid, "out_px": 256,
                "bytes": len(MODEL_WEBP), "sha256": "0" * 64, "file": file_name,
            }
        sections[kind] = {"run": {"rendered": len(renders)}, "renders": renders,
                          "absences": {}, "failures": []}
    return {"build": CLIENT_FIXTURE_BUILD, "producer": "site_gates",
            "kinds": sections}


def _write_model_cache(root, manifest, index=None):
    """Write a cache directory: the manifest, its WebP files, the NPC index."""
    root.mkdir(parents=True, exist_ok=True)
    for kind, section in (manifest.get("kinds") or {}).items():
        for row in (section.get("renders") or {}).values():
            (root / row["file"]).write_bytes(MODEL_WEBP)
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    if index is not None:
        (root / "creature-displays.json").write_text(json.dumps(index),
                                                    encoding="utf-8")
    return root


def _live_model_databases(ctx):
    """The live read model and knowledge base, from this checkout or a parent.

    A worker checkout is a git worktree: the code is here, the gitignored
    databases are not. The walk-out is `lab/models/backfill.py`'s own — a
    worker still sweeps the live build the operator's checkout holds, and a CI
    runner, which has neither, is told the live half is unverified.
    """
    live = _absence_live_rows(ctx)
    if live is not None:
        return live
    relative = Path("wow-sync/databases/recipes/wow-forever-db")
    bases = [ROOT] + list(ROOT.parents)
    # A git worktree carries the code and not the databases; the checkout it
    # was cut from does. Its common git dir names that checkout directly.
    try:
        done = subprocess.run(["git", "-C", str(ROOT), "rev-parse",
                               "--path-format=absolute", "--git-common-dir"],
                              capture_output=True, text=True, timeout=20)
        common = Path(done.stdout.strip()) if done.returncode == 0 else None
        if common is not None:
            bases.insert(1, common.parent)
    except (OSError, subprocess.SubprocessError):
        pass
    for base in bases:
        read_db, kb_db = base / relative / "wow_read.db", base / relative / "wow_forever.db"
        if read_db.is_file() and kb_db.is_file():
            return read_db, kb_db
    return None


def case_item_model(ctx):
    """The item page draws its own client model, or names the hole.

    Two cache states on the fixture item 868 (display 19713 in the fixture's
    appearance tables): a cold cache must draw the named absence and no figure,
    a warm one must draw the cached WebP under `/item/{id}/model` with the
    attribution line — credit, build and the model's file data id. Item 11726
    has no appearance row, so its page names that fact instead of drawing a
    model block. The route's three answers are probed here too: cached bytes as
    image/webp, a labelled tile for a named item with no render, and the page's
    404 for an id the read model cannot name. The live half sweeps every named
    live item the client's appearance tables give a display id, and every one
    of them must draw its model block or its named absence.
    """
    def page(item_id):
        status, text = _item_page_text(ctx, item_id)
        if status != 200:
            _fail("item-model", f"200 for item {item_id}", f"{status} {text[:300]}")
        return text

    with tempfile.TemporaryDirectory(prefix="chat-gates-item-model-") as tmp:
        # The route answers from the read model alone, like the page. A copy of
        # the read db with the KB's `items` table dropped stands in for the
        # production split, where that table does not exist on this connection:
        # a route that still reaches for it answers 503 for every live item,
        # which is exactly what happened on the host before this probe existed.
        bare = Path(tmp) / "no-kb.db"
        shutil.copyfile(ctx.read_db, bare)
        bare_conn = sqlite3.connect(str(bare))
        try:
            bare_conn.execute("DROP TABLE items")
            bare_conn.commit()
        finally:
            bare_conn.close()
        cold = Path(tmp) / "cold"
        cold.mkdir()
        with _env(NOTTHOTT_MODEL_RENDERS=str(cold)):
            text = page(MODEL_ITEM)
            if 'class="model-render"' in text:
                _fail("item-model", "no model figure on a cold cache", text[:1200])
            if MODEL_ABSENCE_LINE_TEXT not in text:
                _fail("item-model", "the named absence for display 19713",
                      text[:1200])
            text = page(MODEL_DISPLAYLESS_ITEM)
            if 'class="model-render"' in text:
                _fail("item-model",
                      f"no model figure for {MODEL_DISPLAYLESS_ITEM}, which has "
                      "no appearance row", text[:1200])
            if "the client records no appearance for this item" not in text:
                _fail("item-model", "the display-id-less absence sentence",
                      text[:1200])

            status, content_type, body, headers = ctx.server.respond(
                f"/item/{MODEL_ITEM}/model", {}, bare, bare)
            if status != 200 or content_type != "image/svg+xml":
                _fail("item-model", "a labelled 200 tile for an uncached render",
                      f"{status} {content_type!r}")
            if headers.get("X-Render-Status") != "missing":
                _fail("item-model", "X-Render-Status: missing", str(headers))
            if b"model not cached" not in body:
                _fail("item-model", "the tile names what is missing", body[:200])

            status, content_type, _, _ = ctx.server.respond(
                "/item/999999/model", {}, bare, bare)
            if status != 404:
                _fail("item-model", "404 for an id the read model cannot name",
                      str(status))

        warm = _write_model_cache(
            Path(tmp) / "warm",
            _model_manifest({"item": [(MODEL_DISPLAY, MODEL_DISPLAY_FDID)]}))
        with _env(NOTTHOTT_MODEL_RENDERS=str(warm)):
            text = page(MODEL_ITEM)
            if '<figure class="model-render">' not in text:
                _fail("item-model", "the figure for a cached render", text[:1200])
            if f'src="/item/{MODEL_ITEM}/model"' not in text:
                _fail("item-model", "the figure points at the item's model route",
                      text[:1200])
            caption = MODEL_CREDIT + (f" · build {CLIENT_FIXTURE_BUILD} · "
                                      f"file data id {MODEL_DISPLAY_FDID}")
            if escape_text(caption) not in text:
                _fail("item-model", "the attribution line", text[:1200])
            if MODEL_ABSENCE_LINE_TEXT in text:
                _fail("item-model", "no absence sentence beside a drawn model",
                      text[:1200])

            status, content_type, body, headers = ctx.server.respond(
                f"/item/{MODEL_ITEM}/model", {}, bare, bare)
            if status != 200 or content_type != "image/webp":
                _fail("item-model", "the cached model as image/webp",
                      f"{status} {content_type!r}")
            if body != MODEL_WEBP:
                _fail("item-model", "the cache's own bytes", body[:32])
            if headers.get("X-Render-Status") != "served":
                _fail("item-model", "X-Render-Status: served", str(headers))

    # The live build: every named row the client gives a display id draws its
    # model block (a figure with attribution) or its named absence. The join is
    # read in bulk from the reader's own SQLite, so the sweep is about the page
    # and the cache, not 16,000 subprocess calls.
    live = _live_model_databases(ctx)
    if live is None:
        print("item-model: live build absent — pinned rows only")
        return
    read_db, kb_db = live
    models = _live_item_display_join()
    if models is None:
        print("item-model: no client item table on this host — live sweep skipped")
        return
    read_conn = ctx.search.connect(read_db)
    kb_conn = ctx.search.connect(kb_db)
    try:
        named = {}
        for item_id, display_id in models:
            row = ctx.search.item(kb_conn, item_id)
            if row and row.get("name"):
                named[item_id] = (row, display_id)
        try:
            source = [row["id"] for row in read_conn.execute(
                "SELECT id FROM items WHERE name IS NOT NULL AND trim(name) <> '' "
                "ORDER BY id")]
        except sqlite3.OperationalError:
            source = [row["id"] for row in read_conn.execute(
                "SELECT id FROM r_items WHERE name IS NOT NULL AND trim(name) <> "
                "'' ORDER BY id")]
        unmatched = source
        unmatched = [item_id for item_id in unmatched if item_id not in models][:40]
    finally:
        read_conn.close()
        kb_conn.close()
    if not named:
        _fail("item-model", "the live read model names items with a display id",
              "0 rows")
    with _env(NOTTHOTT_MODEL_RENDERS=None):
        dropped = []
        for item_id, (row, display_id) in named.items():
            render = ctx.server.model_renders.answer("item", display_id)
            rendered = ctx.html.render(ctx.view.item_page(
                {"item": row, "render": render}))
            if render.get("status") == "rendered":
                caption = (MODEL_CREDIT + f" · build {render.get('build')} · "
                           f"file data id {render.get('m2_fdid')}")
                if ('<figure class="model-render">' not in rendered
                        or escape_text(caption) not in rendered):
                    dropped.append((item_id, display_id, "no attributed figure"))
            elif escape_text(str(render.get("text") or "")) not in rendered:
                dropped.append((item_id, display_id, "no named absence"))
        for item_id in unmatched:
            render = ctx.server.model_renders.answer("item", None)
            rendered = ctx.html.render(ctx.view.item_page(
                {"item": {"id": item_id, "name": "unnamed"}, "render": render}))
            if '<figure class="model-render">' in rendered:
                dropped.append((item_id, None, "figure with no display id"))
    if dropped:
        _fail("item-model", f"all {len(named)} named items with a display id "
              "draw their model block", f"{len(dropped)} did not, "
              f"e.g. {dropped[:5]}")
    print(f"item-model: {len(named)} live items drawn, {len(unmatched)} "
          "display-id-less rows checked")


def _live_item_display_join():
    """`(item_id, display_id)` from the reader's own SQLite, or None."""
    bases = [ROOT]
    try:
        done = subprocess.run(["git", "-C", str(ROOT), "rev-parse",
                               "--path-format=absolute", "--git-common-dir"],
                              capture_output=True, text=True, timeout=20)
        if done.returncode == 0:
            bases.append(Path(done.stdout.strip()).parent)
    except (OSError, subprocess.SubprocessError):
        pass
    for base in bases:
        tables_root = base / CLIENT_TABLES_REL
        if not tables_root.is_dir():
            continue
        for build in sorted(tables_root.iterdir(), reverse=True):
            database = build / "client_items.sqlite3"
            if not database.is_file():
                continue
            try:
                conn = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
                try:
                    rows = [(int(row[0]), int(row[1])) for row in
                            conn.execute("SELECT item_id, display_id FROM models")]
                finally:
                    conn.close()
            except sqlite3.Error:
                continue
            if rows:
                return rows
    return None


def case_npc_model(ctx):
    """The NPC page draws its creature's client model, or names the hop.

    A creature id is not a display id: the page takes one hop through the
    pinned world dump's `creature_template_model` rows, which `--index-displays`
    writes into the cache as `creature-displays.json`. Three states are drawn
    here on fixture NPC 5827: no index on the host, an index that names a display
    the backfill never drew, and a cached render — the figure with its
    attribution. The route answers with the cache's bytes as image/webp, a
    labelled tile for a named creature with no render, and the page's 404 for an
    id the read model cannot name. The live half checks every creature the
    index names has a render or a recorded absence, and renders a sample of
    named NPCs through the page.
    """
    def page(npc_id):
        status, _, body, _ = ctx.server.respond(f"/npc/{npc_id}", {}, ctx.read_db,
                                                ctx.read_db)
        text = body.decode("utf-8")
        if status != 200:
            _fail("npc-model", f"200 for NPC {npc_id}", f"{status} {text[:300]}")
        return text

    with tempfile.TemporaryDirectory(prefix="chat-gates-npc-model-") as tmp:
        cold = Path(tmp) / "cold"
        cold.mkdir()
        with _env(NOTTHOTT_MODEL_RENDERS=str(cold)):
            text = page(NPC_MODEL)
            if 'class="model-render"' in text:
                _fail("npc-model", "no figure with no display index", text[:1200])
            if "the creature display index has not been built on this host" not in text:
                _fail("npc-model", "the no-index absence sentence", text[:1200])
            status, content_type, _, headers = ctx.server.respond(
                f"/npc/{NPC_MODEL}/model", {}, ctx.read_db, ctx.read_db)
            if status != 200 or content_type != "image/svg+xml":
                _fail("npc-model", "a labelled tile with no cache",
                      f"{status} {content_type!r}")
            status, _, _, _ = ctx.server.respond(
                "/npc/999999/model", {}, ctx.read_db, ctx.read_db)
            if status != 404:
                _fail("npc-model", "404 for an id the read model cannot name",
                      str(status))

        index = {"creatures": {str(NPC_MODEL): NPC_DISPLAY},
                 "multiple": 0, "source": "gates"}
        indexed = _write_model_cache(
            Path(tmp) / "indexed", _model_manifest({}), index=index)
        with _env(NOTTHOTT_MODEL_RENDERS=str(indexed)):
            text = page(NPC_MODEL)
            if 'class="model-render"' in text:
                _fail("npc-model", "no figure before the display is rendered",
                      text[:1200])
            if (f"no model render was backfilled for creature display "
                    f"{NPC_DISPLAY}" not in text):
                _fail("npc-model", "the named absence for the indexed display",
                      text[:1200])

        warm = _write_model_cache(
            Path(tmp) / "warm",
            _model_manifest({"creature": [(NPC_DISPLAY, NPC_DISPLAY_FDID)]}),
            index=index)
        with _env(NOTTHOTT_MODEL_RENDERS=str(warm)):
            text = page(NPC_MODEL)
            if '<figure class="model-render">' not in text:
                _fail("npc-model", "the figure for a cached creature render",
                      text[:1200])
            if f'src="/npc/{NPC_MODEL}/model"' not in text:
                _fail("npc-model", "the figure points at the NPC's model route",
                      text[:1200])
            caption = MODEL_CREDIT + (f" · build {CLIENT_FIXTURE_BUILD} · "
                                      f"file data id {NPC_DISPLAY_FDID}")
            if escape_text(caption) not in text:
                _fail("npc-model", "the attribution line", text[:1200])
            status, content_type, body, headers = ctx.server.respond(
                f"/npc/{NPC_MODEL}/model", {}, ctx.read_db, ctx.read_db)
            if status != 200 or content_type != "image/webp":
                _fail("npc-model", "the cached render as image/webp",
                      f"{status} {content_type!r}")
            if body != MODEL_WEBP:
                _fail("npc-model", "the cache's own bytes", body[:32])
            if headers.get("X-Render-Status") != "served":
                _fail("npc-model", "X-Render-Status: served", str(headers))

    live = _live_model_databases(ctx)
    if live is None:
        print("npc-model: live build absent — pinned rows only")
        return
    read_db, kb_db = live
    with _env(NOTTHOTT_MODEL_RENDERS=None):
        index = ctx.server.model_renders.display_index().get("creatures") or {}
        if not index:
            print("npc-model: no creature display index on this host — live "
                  "sweep skipped")
            return
        renderer = ctx.server.model_renders
        # The cache is filled by a batch that runs for hours, so "every indexed
        # display has a render" is a statement about the backfill's progress and
        # not about the page: a cache that has not reached a display yet draws
        # the named absence, which is exactly the treatment the card asks for.
        # What holds on any host at any hour is that no indexed display answers
        # with nothing, that every row the manifest claims is on disk, and that
        # the page draws whatever the cache answered.
        states = {"rendered": 0, "recorded": 0, "waiting": 0}
        blank = []
        for npc_id, display in index.items():
            render = renderer.answer("creature", display)
            if render.get("status") == "rendered":
                states["rendered"] += 1
            elif renderer.absence("creature", display) is not None:
                states["recorded"] += 1
            else:
                states["waiting"] += 1
            if render.get("status") != "rendered" \
                    and not str(render.get("text") or "").strip():
                blank.append((npc_id, display))
        if blank:
            _fail("npc-model",
                  "every indexed display answers with a render or a named "
                  "absence", f"{len(blank)} answer with neither, e.g. {blank[:5]}")
        # A manifest row whose bytes are gone turns the figure into a broken
        # image; the reader downgrades it to an absence, so check the cache the
        # manifest describes instead of trusting the row.
        unbacked = []
        for display in set(index.values()):
            if renderer.row("creature", display) is not None \
                    and renderer.webp("creature", display) is None:
                unbacked.append(display)
        if unbacked:
            _fail("npc-model", "every manifest row has its bytes on disk",
                  f"{len(unbacked)} rows do not, e.g. {sorted(unbacked)[:5]}")
        read_conn = ctx.search.connect(read_db)
        kb_conn = ctx.search.connect(kb_db)
        try:
            drawn = dropped = 0
            for npc_id in sorted(int(key) for key in index)[:200]:
                document = ctx.server._npc_document(read_conn, kb_conn, npc_id)
                if document is None:
                    continue
                render = ctx.server.model_renders.npc_answer(npc_id)
                document["render"] = render
                rendered = ctx.html.render(ctx.view.npc_page(document))
                drawn += 1
                if render.get("status") == "rendered":
                    ok = ('<figure class="model-render">' in rendered
                          and escape_text(MODEL_CREDIT) in rendered)
                else:
                    ok = escape_text(str(render.get("text") or "")) in rendered
                if not ok:
                    dropped += 1
        finally:
            read_conn.close()
            kb_conn.close()
    if dropped:
        _fail("npc-model", f"all {drawn} sampled NPC pages draw their model "
              "block", f"{dropped} did not")
    print(f"npc-model: {len(index)} indexed displays — {states['rendered']} "
          f"rendered, {states['recorded']} recorded absent, "
          f"{states['waiting']} not yet backfilled; {drawn} NPC pages drawn")


def case_item_aggregate_comments(ctx):
    """The Archive may only name an entity the page can link.

    A `source_id = 0` drop row is a count of creatures nobody recorded; in a
    slot the templates treat as a creature it produced "I have killed World
    drop more times than the archive has rows". The fact must be absent, and
    the paragraph text must never carry the category name.
    """
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "chat_comments", Path(ctx.module_dir) / "comments.py")
    if spec is None or spec.loader is None:
        _fail("item-aggregate-comments", "comments.py importable", "no spec")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    item = {"id": 1, "name": "Aggregate Only", "quality": 2}
    aggregate = {"kind": "drop", "source_id": 0, "name": "World drop",
                 "extra": "191 creatures", "chance": 0.0012}
    facts = module.item_facts({"item": item, "sources": [aggregate]})
    if "drop_npc" in facts:
        _fail("item-aggregate-comments", "no drop_npc for an aggregate-only item",
              str(facts.get("drop_npc")))
    block = module.for_item({"item": item, "sources": [aggregate]})
    text = json.dumps(block)
    if "World drop" in text:
        _fail("item-aggregate-comments",
              "no template names the aggregate category",
              text[:600])
    real = dict(aggregate, source_id=5827, name="Brontus")
    facts = module.item_facts({"item": item, "sources": [real]})
    if facts.get("drop_npc") != "Brontus":
        _fail("item-aggregate-comments", "a real source id is still a creature",
              str(facts.get("drop_npc")))


def _item_page_text(ctx, item_id, read_db=None):
    status, _, body, _ = ctx.server.respond(f"/item/{item_id}", {},
                                            read_db or ctx.read_db,
                                            read_db or ctx.read_db)
    return status, body.decode("utf-8")


# The committed ItemSparse export the item page reads. A page names it, so a
# reader can tell which build answered; the gates pin the same string.
CLIENT_BUILD = "1.60.1.71139"
CLIENT_SECTION = f"<h2>From the game client ({CLIENT_BUILD})</h2>"
# The same heading, with the build captured: the live sweep must read whatever
# build the reader reported, not the fixture's pin.
CLIENT_SECTION_RE = re.compile(r"<h2>From the game client \(([^)]*)\)</h2>")


def case_item_client(ctx):
    """The item page shows the client's own answer, or says why it has none.

    Three ids, one rule. 19019 is in the committed table and the knowledge base
    agrees with it, so the section appears and no conflict is claimed. 4242 is
    in the table and the synthetic fixture deliberately disagrees, so both
    answers must be on the page and neither is picked. 868 — the golden item —
    has no row (its chunk is TACT-encrypted), so the page must say the client
    has no answer and print none of its numbers.
    """
    def section(text, where):
        start = text.find(CLIENT_SECTION)
        if start < 0:
            _fail("item-client", f"a client section on {where}", text[:600])
        return text[start:text.find("</section>", start)]

    status, thunderfury = _item_page_text(ctx, 19019)
    if status != 200:
        _fail("item-client", "200 for item 19019", str(status))
    block = section(thunderfury, "item 19019")
    for needle in ("Thunderfury, Blessed Blade of the Windseeker", "Legendary",
                   "<td>80</td>", "25g 53s 55c", "127g 67s 77c", "135349"):
        if needle not in block:
            _fail("item-client", f"{needle!r} in the client section", block[:800])
    if "disagree" in thunderfury:
        _fail("item-client",
              "no conflict claimed where the client and the knowledge base agree",
              thunderfury[:800])

    status, pants = _item_page_text(ctx, ORDERING_ITEM)
    if status != 200:
        _fail("item-client", f"200 for item {ORDERING_ITEM}", str(status))
    block = section(pants, f"item {ORDERING_ITEM}")
    for needle in ("Embossed Leather Pants", "Uncommon", "<td>15</td>", "3s 47c"):
        if needle not in block:
            _fail("item-client", f"{needle!r} in the client section", block[:800])
    if "disagree here (client first)" not in pants:
        _fail("item-client",
              "a named disagreement where the two sources differ", pants[:800])
    if "Ordering Test Charm" not in pants:
        _fail("item-client",
              "the knowledge base's side of the disagreement, named",
              pants[:800])

    status, custodian = _item_page_text(ctx, GOLDEN_ITEM)
    if status != 200:
        _fail("item-client", f"200 for item {GOLDEN_ITEM}", str(status))
    if CLIENT_SECTION in custodian:
        _fail("item-client",
              f"no client table for an id the table cannot answer ({GOLDEN_ITEM})",
              custodian[:800])
    if f"has no row for this id in build {CLIENT_BUILD}" not in custodian:
        _fail("item-client", "the client's no-row answer, named", custodian[:800])
    for leak in ("25g 53s 55c", "135349", "127g 67s 77c"):
        if leak in custodian:
            _fail("item-client",
                  f"no other item's client number ({leak!r}) borrowed", custodian[:800])
    if "2g 15s 32c" not in custodian:
        _fail("item-client",
              "the knowledge base's own vendor price, still shown", custodian[:800])

    status, _, body, _ = ctx.server.respond("/item/999999999", {}, ctx.read_db,
                                            ctx.read_db)
    if status != 404:
        _fail("item-client", "404 for an id in neither source", str(status))
    text = body.decode("utf-8")
    if "25g 53s 55c" in text or "135349" in text:
        _fail("item-client", "no invented numbers on the not-found page", text[:600])


def case_item_client_unavailable(ctx):
    """A client table that cannot be read is not "the client has no row".

    `NOTTHOTT_HOME` points at an empty tree for one request, so the CLI that
    reads the table finds no table at all. The page must still render, name the
    block as unavailable, and never use the no-row sentence: one is a fact about
    this tree, the other about the item. It says the numbers above are the
    knowledge base's and stops; the reason is the server log's, not the page's.
    """
    with tempfile.TemporaryDirectory(prefix="chat-gates-noclient-") as tmp:
        with _env(NOTTHOTT_HOME=tmp):
            status, text = _item_page_text(ctx, 19019)
    if status != 200:
        _fail("item-client-unavailable", "200 with no client table", str(status))
    if CLIENT_BLOCK_TITLE not in text:
        _fail("item-client-unavailable",
              "the unavailable block, named as unavailable", text[:800])
    if "has no row for this id" in text:
        _fail("item-client-unavailable",
              "an unreadable table is not reported as the client having no row",
              text[:800])
    if CLIENT_SECTION in text:
        _fail("item-client-unavailable",
              "no client numbers when there is no table to read them from",
              text[:800])
    for needle in ("Legendary", "Item Level 80"):
        if needle not in text:
            _fail("item-client-unavailable",
                  f"the knowledge base's {needle!r}, still shown", text[:800])


def case_repair_cost(ctx):
    """The item page's repair bill, or the named refusal for its missing input.

    Three states, one page. A fixture-backed item whose read-model row
    carries `max_durability` prints the computed bill at full durability:
    the gate recomputes it from the fixture row and the committed client
    durability tables itself (`floor(cost x max_durability x
    DurabilityQuality[2q+2])`, the hand-checked 19019 case in
    `testing/fixtures/read-build-durability/expected.json`) and holds the
    page to that number, its gold formatting and both stamps. A stale-schema
    fixture with no column prints the named unknown — the snapshot's
    `built_at`, extraction landed, rebuild pending — and no bill. A present
    column with no extract row for the item refuses by name instead. No
    state prints `0c` as a repair bill.
    """
    import csv as _csv
    from fractions import Fraction

    case_name = "repair-cost"
    item_id = 19019
    expectation = json.loads(
        (ROOT / "testing" / "fixtures" / "read-build-durability"
         / "expected.json").read_text(encoding="utf-8"))
    hand = next(case for case in expectation["cases"]
                if case["item_id"] == item_id)
    fixture_build = (CLIENT_READ / CLIENT_FIXTURE_BUILD)
    with (fixture_build / "DurabilityCosts.csv").open(
            newline="", encoding="utf-8") as handle:
        cost_row = next(row for row in _csv.DictReader(handle)
                        if row["ID"] == str(hand["item_level"]))
    with (fixture_build / "DurabilityQuality.csv").open(
            newline="", encoding="utf-8") as handle:
        quality_rows = {int(row["ID"]): row["Data"]
                        for row in _csv.DictReader(handle)}
    cost = int(cost_row[hand["cost_field"]])
    multiplier = Fraction(quality_rows[2 * hand["quality"] + 2])
    if cost != hand["cost"] or multiplier != Fraction(
            str(hand["quality_multiplier"])):
        _fail(case_name, "the gate's own table reads match the hand-checked "
              "case", f"cost {cost}, multiplier {multiplier}")

    with tempfile.TemporaryDirectory(prefix="chat-gates-repair-") as tmp:
        # Stale schema first: the committed fixture carries no column.
        status, text = _item_page_text(ctx, item_id)
        if status != 200:
            _fail(case_name, "200 for item 19019 on the stale fixture",
                  str(status))
        conn = sqlite3.connect(str(ctx.read_db))
        try:
            built_at = conn.execute(
                "SELECT value FROM read_model_meta WHERE key = 'built_at'"
            ).fetchone()[0]
        finally:
            conn.close()
        for needle in ("Repair cost unknown: repair cost not in this "
                       "read-model snapshot",
                       f"built_at {built_at}", "rebuild pending"):
            if needle not in text:
                _fail(case_name, f"the stale-snapshot refusal names "
                      f"{needle[:40]!r}", text[:800])
        for forbidden in ("Repair cost at full durability",
                          f"{hand['expected_copper']:,} copper"):
            if forbidden in text:
                _fail(case_name, f"no computed bill on a stale snapshot: "
                      f"{forbidden!r}", text[:800])

        # The joined fixture: the column exists and the extract names 19019.
        read_db = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, read_db)
        conn = sqlite3.connect(str(read_db))
        try:
            conn.execute(
                "ALTER TABLE r_items ADD COLUMN max_durability INTEGER")
            conn.execute(
                "UPDATE r_items SET max_durability = ? WHERE id = ?",
                (hand["expected_max_durability"], item_id))
            conn.commit()
            max_durability = conn.execute(
                "SELECT max_durability FROM r_items WHERE id = ?",
                (item_id,)).fetchone()[0]
        finally:
            conn.close()
        want = int(Fraction(cost) * max_durability * multiplier)
        if want != hand["expected_copper"]:
            _fail(case_name, "the gate's recomputation matches the "
                  "hand-checked copper", f"{want} != "
                  f"{hand['expected_copper']}")
        status, text = _item_page_text(ctx, item_id, str(read_db))
        if status != 200:
            _fail(case_name, "200 for item 19019 with durability joined",
                  str(status))
        for needle in ("Repair cost at full durability",
                       f"{want:,} copper",
                       f"durability {max_durability}/{max_durability}",
                       f"floor({cost} x {max_durability} x "
                       f"{multiplier.numerator // multiplier.denominator})"
                       if multiplier.denominator == 1 else "floor(",
                       f"game client build {CLIENT_FIXTURE_BUILD}",
                       hand["cost_field"],
                       f"read model built_at {built_at}"):
            if needle not in text:
                _fail(case_name, f"the computed bill prints {needle[:50]!r}",
                      text[:1200])
        if "Repair cost unknown" in text:
            _fail(case_name, "no stale refusal where durability is joined",
                  text[:800])

        # Present column, no extract row: the refusal names the missing row.
        conn = sqlite3.connect(str(read_db))
        try:
            conn.execute(
                "UPDATE r_items SET max_durability = NULL WHERE id = ?",
                (item_id,))
            conn.commit()
        finally:
            conn.close()
        status, text = _item_page_text(ctx, item_id, str(read_db))
        if status != 200:
            _fail(case_name, "200 for item 19019 with no extract row",
                  str(status))
        if "no max durability is recorded for this item" not in text:
            _fail(case_name, "the unrecorded-durability refusal names its "
                  "cause", text[:800])
        if "Repair cost at full durability" in text or "Repair: 0c" in text:
            _fail(case_name, "no bill where durability is unrecorded",
                  text[:800])


def case_item_zero_vendor(ctx):
    """A zero vendor price is the client saying "no vendor transaction".

    The committed ItemSparse export stores 0 in both directions for the Ancient
    Heirloom, so the page must not quote `0c` for it: no "Vendor pays", no
    "Vendor charges", and no knowledge-base "Sell Price" line either. The Worn
    Greatsword is the control — a real 20c sale and a 1s 4c purchase still
    render as numbers. The fixture supplies the two knowledge-base rows; the
    vendor numbers are the committed client table's, the same export the live
    site reads.
    """
    with tempfile.TemporaryDirectory(prefix="chat-gates-zeroprice-") as tmp:
        read_db = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, read_db)
        conn = sqlite3.connect(str(read_db))
        try:
            # Name, quality and item level match the client's own row, so the
            # page has no reason to print a disagreement notice.
            for item_id, name, level, sell, buy in (
                    (ZERO_PRICE_ITEM, "Ancient Heirloom", 1, 0, 0),
                    (PAID_PRICE_ITEM, "Worn Greatsword", 5, 20, 104)):
                conn.execute(
                    "INSERT OR REPLACE INTO items(id, name, quality, quality_name, "
                    "item_level, item_class, subclass, sell_price_copper, "
                    "buy_price_copper) VALUES (?, ?, 1, 'Common', ?, 'Armor', "
                    "'Miscellaneous', ?, ?)",
                    (item_id, name, level, sell, buy))
            conn.commit()
        finally:
            conn.close()

        status, text = _item_page_text(ctx, ZERO_PRICE_ITEM, str(read_db))
        if status != 200:
            _fail("item-zero-vendor", "200 for the zero-price item", str(status))
        start = text.find(CLIENT_SECTION)
        if start < 0:
            _fail("item-zero-vendor", "a client section on the zero-price item",
                  text[:600])
        block = text[start:text.find("</section>", start)]
        for label in ("Vendor pays", "Vendor charges"):
            if label in text:
                _fail("item-zero-vendor",
                      f"no {label!r} row for an item no vendor trades",
                      block[:800])
        if "<td>0c</td>" in text or "Sell Price: 0c" in text:
            _fail("item-zero-vendor", "no 0c quote anywhere on the page",
                  text[:800])
        for needle in ("Ancient Heirloom", "Common", "<td>1</td>",
                       "file id 629694"):
            if needle not in block:
                _fail("item-zero-vendor",
                      f"{needle!r} still in the client section", block[:800])

        status, text = _item_page_text(ctx, PAID_PRICE_ITEM, str(read_db))
        if status != 200:
            _fail("item-zero-vendor", "200 for the vendorable item", str(status))
        if CLIENT_SECTION not in text:
            _fail("item-zero-vendor", "a client section on the vendorable item",
                  text[:600])
        for needle in ("Vendor pays", "<td>20c</td>", "Vendor charges",
                       "<td>1s 4c</td>", "Sell Price: 20c"):
            if needle not in text:
                _fail("item-zero-vendor",
                      f"{needle!r} for an item a vendor trades", text[:800])


def case_item_icon(ctx):
    """The client's icon reaches the item page, and a missing one is named.

    Three ids, three answers. 19019 has a named row and icon 135349, so the card
    links that file and the client section says it is drawn. 868 has no
    ItemSparse row — its chunk is TACT-encrypted — and Item.csv still records
    icon 133488, so the card draws it while the page keeps saying what it cannot
    prove. 19972 is named and the client stores IconFileDataID 0, so the card
    draws the placeholder and the page does not claim an icon.

    The route is probed against a cache this case builds, so both branches are
    covered on a host with no client and on one with a full cache: a cached PNG
    is served as image/png, an id with no PNG is a named placeholder, and no
    path that is not one icon is served at all.
    """
    def page(item_id, read_db=None):
        status, text = _item_page_text(ctx, item_id, read_db)
        if status != 200:
            _fail("item-icon", f"200 for item {item_id}", str(status))
        return text

    text = page(ICON_ITEM)
    if 'src="/icon/135349.png"' not in text:
        _fail("item-icon",
              f"the card links /icon/135349.png for item {ICON_ITEM}", text[:800])
    if "file id 135349, drawn on the card above" not in text:
        _fail("item-icon", "the client section says the icon is drawn", text[:800])
    if "does not draw it" in text:
        _fail("item-icon", "no stale 'does not draw it' sentence", text[:800])

    text = page(ICON_ONLY_ITEM)
    if 'src="/icon/133488.png"' not in text:
        _fail("item-icon",
              f"the Item.csv icon for {ICON_ONLY_ITEM} (133488) on its card",
              text[:800])
    if f"has no row for this id in build {CLIENT_BUILD}" not in text:
        _fail("item-icon",
              "the client's no-row answer, still stated beside the icon", text[:800])
    if "records icon file id 133488" not in text:
        _fail("item-icon",
              "the notice names the icon's own table", text[:800])

    with tempfile.TemporaryDirectory(prefix="chat-gates-noicon-") as tmp:
        read_db = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, read_db)
        conn = sqlite3.connect(str(read_db))
        try:
            conn.execute(
                "INSERT OR REPLACE INTO items(id, name, quality, quality_name, "
                "item_level, item_class, subclass) VALUES (?, 'Lucky Fishing Hat', "
                "2, 'Uncommon', 40, 'Armor', 'Miscellaneous')", (NO_ICON_ITEM,))
            conn.commit()
        finally:
            conn.close()
        text = page(NO_ICON_ITEM, str(read_db))
    if 'src="/icon/' in text:
        _fail("item-icon", "no icon link where the client records none", text[:800])
    placeholder = "not recorded in this build"
    if placeholder not in text:
        _fail("item-icon", "the named placeholder on the card", text[:800])
    if placeholder not in text:
        _fail("item-icon", "the client section's icon answer", text[:800])

    # The route, both branches, from a cache this case owns.
    with tempfile.TemporaryDirectory(prefix="chat-gates-iconcache-") as tmp:
        cache = Path(tmp)
        (cache / "135349.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"fixture")
        with _env(NOTTHOTT_ICONS=str(cache)):
            status, content_type, body, headers = ctx.server.respond(
                "/icon/135349.png", {}, ctx.read_db, ctx.read_db)
            if status != 200 or content_type != "image/png":
                _fail("item-icon", "a cached icon as image/png",
                      f"{status} {content_type!r}")
            if not body.startswith(b"\x89PNG\r\n\x1a\n"):
                _fail("item-icon", "the cache's own PNG bytes", body[:16])
            if headers.get("X-Icon-Status") != "served":
                _fail("item-icon", "X-Icon-Status: served", str(headers))

            status, content_type, body, headers = ctx.server.respond(
                "/icon/999999.png", {}, ctx.read_db, ctx.read_db)
            if status != 200 or content_type != "image/svg+xml":
                _fail("item-icon", "a missing icon as a placeholder",
                      f"{status} {content_type!r}")
            if b"no icon" not in body or b"file 999999" not in body:
                _fail("item-icon", "the placeholder names the missing file",
                      body[:200])
            if headers.get("X-Icon-Status") != "missing":
                _fail("item-icon", "X-Icon-Status: missing", str(headers))

        with _env(NOTTHOTT_ICONS=str(cache / "absent")):
            status, content_type, _, _ = ctx.server.respond(
                "/icon/135349.png", {}, ctx.read_db, ctx.read_db)
            if status != 200 or content_type != "image/svg+xml":
                _fail("item-icon", "a placeholder when no cache exists",
                      f"{status} {content_type!r}")

        for path in ("/icon/", "/icon/135349", "/icon/135349.jpg",
                     "/icon/0.png", "/icon/top.png", "/icon/135349.png/extra"):
            status, _, _, _ = ctx.server.respond(path, {}, ctx.read_db, ctx.read_db)
            if status != 404:
                _fail("item-icon", f"404 for {path!r}, never a listing", str(status))

    # The exporter's counts, the same shape client_items.py prints.
    done = subprocess.run([sys.executable, str(CLIENT_ICONS), "--stats"],
                          capture_output=True, text=True)
    try:
        stats = json.loads(done.stdout)
    except ValueError:
        stats = None
    if done.returncode != 0 or not isinstance(stats, dict):
        _fail("item-icon", "client_icons.py --stats answers its JSON",
              (done.stderr or done.stdout)[:400])
    resolved = stats.get("items_resolved", 0)
    unresolved = stats.get("items_unresolved", 0)
    if not resolved or not unresolved or \
            resolved + unresolved != stats.get("items_named"):
        _fail("item-icon",
              "resolved + unresolved == every named item, both non-zero",
              json.dumps(stats)[:400])


def _type_slots(text):
    """The two rendered type slots: the page subhead and every tooltip meta line."""
    subheads = re.findall(r'<p class="page-subhead">(.*?)</p>', text, re.S)
    metas = re.findall(r'<div class="wow-tooltip__meta">(.*?)</div>', text, re.S)
    return subheads, metas


def _absence_item_type(ctx):
    """The item card's Type slot, held by `case_absence_contract`.

    Item 122270 (`WoW Token`) carries `subclass = ''` and `item_class = 'WoW
    Token'`, and `subclass or item_class` printed the class in the type slot —
    on the tooltip's meta line and in the page's subhead, so a reader was told
    the subclass field's value with the class field's value. Both slots must
    say "type not recorded"; the class may appear only as the item's name. The
    row keeps its `item_class`, and a recorded subclass still prints (the golden
    item is the control, so the placeholder cannot pass by replacing every type
    line). t_9d0062f4.
    """
    phrase = ctx.view.absence.TYPE_UNRECORDED
    with tempfile.TemporaryDirectory(prefix="chat-gates-typetoken-") as tmp:
        read_db = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, read_db)
        conn = sqlite3.connect(str(read_db))
        try:
            # Item 122270's row field for field from pinned build 1.60.1.71139.
            conn.execute(
                "INSERT OR REPLACE INTO items(id, name, quality, quality_name, "
                "item_level, required_level, item_class, subclass, slot, bonding) "
                "VALUES (?, 'WoW Token', 1, 'Common', 1, 1, 'WoW Token', '', "
                "'Non-equippable', 'Binds when picked up')",
                (ABSENCE_ITEM_SUBCLASS,))
            conn.commit()
        finally:
            conn.close()

        status, text = _item_page_text(ctx, ABSENCE_ITEM_SUBCLASS, str(read_db))
        if status != 200:
            _fail("absence-contract", f"200 for item {ABSENCE_ITEM_SUBCLASS}",
                  str(status))
        subheads, metas = _type_slots(text)
        subhead_rule = f"Common · {phrase}"
        meta_rule = f"Non-equippable · {phrase}"
        if subheads != [subhead_rule]:
            _fail("absence-contract",
                  f"the subhead is {subhead_rule!r}", str(subheads))
        if meta_rule not in metas:
            _fail("absence-contract", f"the meta line is {meta_rule!r}",
                  str(metas))
        if any("WoW Token" in part for part in subheads + metas):
            _fail("absence-contract",
                  "the class is in neither type slot", str(subheads + metas))

        status, _, body, _ = ctx.server.respond(
            f"/item/{ABSENCE_ITEM_SUBCLASS}/tooltip", {}, str(read_db),
            str(read_db))
        if status != 200:
            _fail("absence-contract", "200 for the tooltip fragment", str(status))
        _, tooltip_metas = _type_slots(body.decode("utf-8"))
        if meta_rule not in tooltip_metas:
            _fail("absence-contract",
                  "the fragment's type line names the absence",
                  str(tooltip_metas))
        if any("WoW Token" in part for part in tooltip_metas):
            _fail("absence-contract",
                  "the fragment's type line is not the class",
                  str(tooltip_metas))

        # The class is still the row's, and the subclass is still blank: this
        # change removes the substitution, not the information the row carries.
        conn = ctx.search.connect(read_db)
        try:
            row = ctx.search.item(conn, ABSENCE_ITEM_SUBCLASS)
        finally:
            conn.close()
        if row is None or row.get("item_class") != "WoW Token" \
                or row.get("subclass") not in (None, ""):
            _fail("absence-contract",
                  "the row keeps its class and its blank subclass",
                  str(dict(row) if row else row)[:400])

        # The control: a recorded subclass still prints as itself.
        conn = ctx.search.connect(ctx.read_db)
        try:
            control = ctx.search.item(conn, GOLDEN_ITEM)
        finally:
            conn.close()
        control_subclass = (control or {}).get("subclass") or ""
        if not control_subclass:
            _fail("absence-contract",
                  f"the control item {GOLDEN_ITEM} records a subclass",
                  repr(control_subclass))
        control_status, control_text = _item_page_text(ctx, GOLDEN_ITEM)
        if control_status != 200:
            _fail("absence-contract", f"200 for control item {GOLDEN_ITEM}",
                  str(control_status))
        control_subheads, control_metas = _type_slots(control_text)
        if not any(control_subclass in part for part in control_subheads):
            _fail("absence-contract", "the control subhead keeps its subclass",
                  str(control_subheads))
        if any(phrase in part for part in control_subheads + control_metas):
            _fail("absence-contract",
                  "no absence phrase on a row whose type is recorded",
                  str(control_subheads + control_metas))

    # The live build: the pinned row still carries a blank subclass beside its
    # own class, and the real page states the same phrase. A runner has no
    # build, so this half is a reported skip, never a silent pass.
    live = _absence_live_rows(ctx)
    if live is None:
        print("absence-contract: live build absent — item "
              f"{ABSENCE_ITEM_SUBCLASS} type slot pinned on the fixture only")
        return
    _, kb_db = live
    conn = ctx.search.connect(kb_db)
    try:
        live_item = dict(ctx.search.item(conn, ABSENCE_ITEM_SUBCLASS) or {})
    finally:
        conn.close()
    live_shape = {key: live_item.get(key) for key in ("subclass", "item_class")}
    if live_shape["subclass"] not in (None, "") \
            or live_shape["item_class"] != "WoW Token":
        _fail("absence-contract",
              f"live item {ABSENCE_ITEM_SUBCLASS} is still a blank subclass on "
              "class 'WoW Token' (the pin moved)", str(live_shape))
    live_page = ctx.html.render(ctx.view.item_page({"item": live_item,
                                                    "sources": []}))
    live_subheads, live_metas = _type_slots(live_page)
    if not any(phrase in part for part in live_subheads + live_metas):
        _fail("absence-contract",
              f"the live item {ABSENCE_ITEM_SUBCLASS} page says {phrase!r}",
              str(live_subheads + live_metas))
    if any("WoW Token" in part for part in live_subheads + live_metas):
        _fail("absence-contract",
              f"the live item {ABSENCE_ITEM_SUBCLASS} page prints its class in "
              "a type slot", str(live_subheads + live_metas))
    print(f"absence-contract: live build read — item {ABSENCE_ITEM_SUBCLASS} "
          "type slot")


# ------------------------------------------------------------- client block

# One reachable page per surface. The rule this sweeps is about the product, so
# the sample is not an item-page patch: every surface a visitor can open is in
# it.
CLIENT_BLOCK_SAMPLE = ("/", "/item/19019", "/quest/7787", "/npc/2113", "/set/1",
                       "/spell/1022", "/chat", "/timeline", "/gaps")

# A machine talking, in the shapes a visitor must never meet: a Python
# exception, its errno wording, a filesystem path, and the name of a file or a
# directory inside this checkout. The home prefix is built from parts so this
# file does not carry the literal it scans for, the same way
# `testing/portability.py` builds its own.
INTERNALS = ("Errno", "No such file", "Traceback", "FileNotFoundError",
             "/" + "home/", ".csv", "wow-sync/")

# The sentence the page uses when the table genuinely is not there. It names
# the block and what the reader is looking at instead; it never names a path,
# an exception or the machine. The needle avoids the apostrophe: rendered HTML
# escapes it as `&#x27;`.
CLIENT_BLOCK_TITLE = "item table is unavailable here"


def _clientdata():
    """The module the server imported; `load_context` put the module dir on path."""
    import clientdata  # noqa: E402
    return clientdata


def _client_items_run(*args, expect=0):
    """Run the producer/reader CLI and hand back its stdout, or fail by name."""
    done = subprocess.run([sys.executable, str(CLIENT_ITEMS), *args],
                          cwd=ROOT, capture_output=True, text=True,
                          env=dict(os.environ))
    if done.returncode != expect:
        _fail("client-block",
              f"client_items.py {' '.join(args)} exits {expect}",
              (done.stderr or done.stdout).strip()[:400])
    return done.stdout


def _client_block_pages(ctx):
    """The sweep sample, rendered against the fixture read model."""
    pages = {}
    for path in CLIENT_BLOCK_SAMPLE:
        status, _, body, _ = ctx.server.respond(path, {}, ctx.read_db, ctx.read_db)
        if status != 200:
            _fail("client-block", f"200 for {path}", str(status))
        pages[path] = body.decode("utf-8")
    return pages


# A link to a source file is a citation, not a filesystem path: the footer
# receipt deliberately prints `wow-sync/router/scripts/wow_read_build.py` as the
# label of a GitHub link, and that is the receipt doing its job. So a whole
# external anchor is masked before the sweep; everything else — element text and
# every other attribute, link targets inside this site included — is read.
_EXTERNAL_ANCHOR = re.compile(r'<a\b[^>]*\bhref="https?://[^"]*"[^>]*>.*?</a>',
                              re.DOTALL)
_HREF_VALUE = re.compile(r'\bhref="[^"]*"')


def _visible(text):
    """The page minus its citations and link targets — what a visitor reads."""
    return _HREF_VALUE.sub('href=""', _EXTERNAL_ANCHOR.sub("", text))


def _sweep_internals(pages, where=""):
    """No sampled page may print the machine's words."""
    for path, text in pages.items():
        visible = _visible(text)
        for token in INTERNALS:
            if token in visible:
                at = visible.find(token)
                _fail("client-block", f"no {token!r} in {where}{path}",
                      visible[max(0, at - 200):at + 200])


def _carries_item_table(build_dir):
    """Does this build directory hold the table, in either documented shape?

    The two names are `docs/data.md`'s: the export CSVs, or the SQLite built
    from them. A directory with only `source.json` is the tracked husk a clone
    gets, not a build.
    """
    build_dir = Path(build_dir)
    return ((build_dir / "ItemSparse.csv").is_file()
            or (build_dir / "client_items.sqlite3").is_file())


def _client_section(text, where, build=None):
    """The client block on a page, with the build it names checked when given."""
    match = CLIENT_SECTION_RE.search(text)
    if match is None:
        _fail("client-block", f"a client section on {where}", text[:600])
    if build is not None and match.group(1) != build:
        _fail("client-block", f"the client section's build on {where}",
              f"{match.group(1)!r}, the reader reported {build!r}")
    start = match.start()
    return text[start:text.find("</section>", start)]


def case_client_block(ctx):
    """The client block is fed by the build, and no page speaks the machine.

    The defect this closes had two halves, so the case has three claims.

    *No internals.* Nine surfaces, swept for a Python exception, its errno
    wording, an absolute path and the name of a file or directory inside this
    checkout. This is the general rule; the item page is where it was noticed.

    *The block answers from where the table actually lives.* The committed
    export is cached once by `client_items.py --cache-build`, the CSVs are then
    removed — the build's real shape, since the export is pruned — and the item
    page must render the same client section, byte for byte, from the SQLite.
    The reader's own `--stats` names the file it opened; the case requires that
    file to exist, which is the doc-vs-code check for the next layout change.

    *The live build, where there is one.* One item per quality 0-7 whose icon is
    on disk, plus 19019, drawn from the live read model: the page must show the
    client's quality, item level and `/icon/<fdid>.png`, and must not draw the
    empty-card state for an item whose PNG exists. The live tables are
    gitignored, so on a CI runner this half is unverified and says so; the
    cache-only half above runs everywhere and is what keeps the reader honest.
    """
    # 1. The committed export: every surface clean, and the icon drawn.
    export_pages = _client_block_pages(ctx)
    _sweep_internals(export_pages)
    export_item = export_pages[f"/item/{ICON_ITEM}"]
    export_section = _client_section(export_item, f"item {ICON_ITEM}")
    if 'src="/icon/135349.png"' not in export_item:
        _fail("client-block", "the icon the build records, drawn on the card",
              export_item[:800])

    # 2. A table that genuinely is not there: the page names the block, and
    #    neither the directory the reader looked in nor the exception reaches it.
    with tempfile.TemporaryDirectory(prefix="chat-gates-notable-") as tmp:
        clientdata = _clientdata()
        with _env(NOTTHOTT_HOME=tmp):
            clientdata.cache_clear()
            status, _, body, _ = ctx.server.respond(f"/item/{ICON_ITEM}", {},
                                                    ctx.read_db, ctx.read_db)
            clientdata.cache_clear()
        text = body.decode("utf-8")
    if status != 200:
        _fail("client-block", "200 with no client table", str(status))
    _sweep_internals({f"/item/{ICON_ITEM}": text}, "no-table home ")
    if tmp in text:
        _fail("client-block",
              "the page does not echo the directory the reader looked in",
              text[:800])
    if CLIENT_BLOCK_TITLE not in text:
        _fail("client-block", "the unavailable block, named as unavailable",
              text[:800])
    if "has no row for this id" in text:
        _fail("client-block",
              "an unreadable table is not reported as the client having no row",
              text[:800])

    # 3. The build's real shape: the export pruned, the SQLite the record.
    with tempfile.TemporaryDirectory(prefix="chat-gates-cacheonly-") as tmp:
        home = _fixture_home(Path(tmp))
        tables = home / CLIENT_TABLES_REL
        build_dir = tables / CLIENT_FIXTURE_BUILD
        clientdata = _clientdata()
        _client_items_run("--cache-build", "--tables-root", str(tables))
        stats = json.loads(_client_items_run("--stats", "--tables-root", str(tables)))
        if stats.get("build") != CLIENT_FIXTURE_BUILD:
            _fail("client-block", "the reader names the fixture build", str(stats))
        if not Path(str(stats.get("path") or "")).is_file():
            _fail("client-block", "the reader's reported path exists (export)",
                  json.dumps(stats)[:400])
        for name in ("ItemSparse.csv", "Item.csv"):
            (build_dir / name).unlink()
        with _env(NOTTHOTT_HOME=str(home)):
            clientdata.cache_clear()
            cache_pages = _client_block_pages(ctx)
            clientdata.cache_clear()
        _sweep_internals(cache_pages, "cache-only home ")
        cache_item = cache_pages[f"/item/{ICON_ITEM}"]
        cache_section = _client_section(cache_item,
                                        f"item {ICON_ITEM} in the cache-only home")
        if cache_section != export_section:
            _fail("client-block",
                  "the SQLite answers the client section the export answered",
                  f"{_first_difference(cache_section, export_section)}")
        stats = json.loads(_client_items_run("--stats", "--tables-root", str(tables)))
        if stats.get("source") != "cache":
            _fail("client-block", "the reader answers from the cache without a CSV",
                  json.dumps(stats)[:400])
        if not Path(str(stats.get("path") or "")).is_file():
            _fail("client-block", "the path the reader opens exists in the build",
                  json.dumps(stats)[:400])

    # 4. The live build, when this checkout has one. A tracked `source.json`
    #    makes the directory exist on a fresh clone, so the test is the table
    #    itself, in either shape `docs/data.md` names — not the folder.
    live_tables = ROOT / CLIENT_TABLES_REL
    builds = ([entry for entry in live_tables.iterdir()
               if entry.is_dir() and _carries_item_table(entry)]
              if live_tables.is_dir() else [])
    if not builds:
        print("client-block: no client tables in this checkout; the live sample "
              "is unverified here")
        return
    # The live databases by path, not through `default_paths`: this case runs
    # under `_with_fixture_home`, where NOTTHOTT_HOME is the fixture and the
    # live read model is not what that helper resolves.
    live_db = (ROOT / "wow-sync" / "databases" / "recipes" / "wow-forever-db")
    read_db, kb_db = live_db / "wow_read.db", live_db / "wow_forever.db"
    with _env(NOTTHOTT_HOME=None, NOTTHOTT_CLIENT_ITEMS_NO_CACHE=None,
              NOTTHOTT_ICONS=None):
        clientdata = _clientdata()
        clientdata.cache_clear()
        stats = json.loads(_client_items_run("--stats"))
        if stats.get("source") not in ("csv", "cache"):
            _fail("client-block", "the reader names what answered", str(stats))
        reader_path = Path(str(stats.get("path") or ""))
        if not reader_path.is_file():
            _fail("client-block",
                  "the path the reader opens exists in the live build",
                  json.dumps(stats)[:400])
        build = str(stats.get("build") or "")
        if not (Path(read_db).is_file() and Path(kb_db).is_file()):
            print(f"client-block: live tables at build {build}, but no live read "
                  "model; the page sample is unverified here")
            clientdata.cache_clear()
            return
        db = live_tables / build / "client_items.sqlite3"
        if not db.is_file():
            print(f"client-block: live build {build} answers from the export "
                  "CSV; the quality sweep needs the SQLite and is unverified here")
        else:
            picks = _live_quality_picks(ctx, db, kb_db)
            for quality, (item_id, level, fdid, _sell, _buy) in enumerate(picks):
                where = f"live item {item_id} (quality {quality})"
                icon_file = live_tables / build / "icons" / f"{fdid}.png"
                if not icon_file.is_file():
                    _fail("client-block", f"the icon file for {where} is on disk",
                          f"{icon_file.name} is not in the build")
                status, text = _live_item_page(ctx, item_id, read_db, kb_db)
                if status != 200:
                    _fail("client-block", f"200 for {where}", str(status))
                section = _client_section(text, where, build)
                quality_name = ctx.view.quality_name(quality) or str(quality)
                for needle in (f"<td>{quality_name}</td>", f"<td>{level}</td>"):
                    if needle not in section:
                        _fail("client-block", f"{needle!r} on {where}",
                              section[:800])
                # The icon is the card's, above the section: the section says it
                # is drawn there, and the card's own <img> points at the file.
                if f"/icon/{fdid}.png" not in text:
                    _fail("client-block", f"the card links /icon/{fdid}.png on {where}",
                          text[:800])
                if "wow-tooltip__icon--none" in text:
                    _fail("client-block",
                          f"the card draws the icon on disk for {where}", text[:800])

        # The reported item, end to end: the KB agrees with the client, so this
        # is an expectation read from neither side's guess.
        status, text = _live_item_page(ctx, ICON_ITEM, read_db, kb_db)
        if status != 200:
            _fail("client-block", f"200 for live item {ICON_ITEM}", str(status))
        section = _client_section(text, f"live item {ICON_ITEM}", build)
        for needle in ("Legendary", f"<td>80</td>",
                       "Vendor pays", "Vendor charges"):
            if needle not in section:
                _fail("client-block", f"{needle!r} on live item {ICON_ITEM}",
                      section[:800])
        if "/icon/135349.png" not in text:
            _fail("client-block",
                  f"the card links /icon/135349.png on live item {ICON_ITEM}",
                  text[:800])
        if "wow-tooltip__icon--none" in text:
            _fail("client-block",
                  f"no empty-card icon for live item {ICON_ITEM}", text[:800])
        if not (live_tables / build / "icons" / "135349.png").is_file():
            _fail("client-block", "the icon file live item 19019 names is on disk",
                  "135349.png is not in the build")
        clientdata.cache_clear()


def _live_item_page(ctx, item_id, read_db, kb_db):
    status, _, body, _ = ctx.server.respond(f"/item/{item_id}", {}, read_db, kb_db)
    return status, body.decode("utf-8")


def _live_quality_picks(ctx, db, kb_db):
    """One item per quality 0-7: icon on the client's row, name in the KB.

    The client has eight qualities and the page prints the client's answer, so
    the sample is one of each. An id needs both a client row and a knowledge-base
    row to have a page at all; the case names the quality it could not sample.
    """
    conn = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    kb = ctx.search.connect(kb_db)
    try:
        picks = []
        for quality in range(8):
            rows = conn.execute(
                "SELECT id, item_level, icon_file_data_id, sell_price, buy_price "
                "FROM items WHERE quality = ? AND icon_file_data_id IS NOT NULL "
                "AND icon_file_data_id != 0 ORDER BY id", (quality,)).fetchall()
            pick = None
            for row in rows:
                named = kb.execute(
                    "SELECT 1 FROM items WHERE id = ? AND name IS NOT NULL "
                    "AND name != ''", (row[0],)).fetchone()
                if named:
                    pick = tuple(row)
                    break
            if pick is None:
                _fail("client-block",
                      f"a live item of quality {quality} with an icon and a page",
                      f"{len(rows)} client row(s), none the knowledge base names")
            picks.append(pick)
        return picks
    finally:
        conn.close()
        kb.close()


def case_item_description(ctx):
    """An item's own description is drawn; a row without one draws no block.

    `items.description` is populated on 4,875 live rows and the item branch read
    none of them (docs/qa/2026-12-05-v0.9.md finding 11): 232454's redemption
    sentence appeared nowhere on its page. No class of item is suppressed here —
    every named row that carries a description gets the block — so the only
    absence the page may draw is the row whose description is empty.

    Three shapes on a copy of the fixture: a plain sentence reaches the page
    verbatim, a sentence carrying markup reaches it escaped (a `<` in a stored
    description is text, never an element) and a trailing CRLF is stripped, and
    a row with no description draws no Description block at all. The live half
    then reads every row the build holds a description for, because "the item
    page draws descriptions" is a claim about the table, not about three ids.
    """
    def page(item_id, read_db):
        status, text = _item_page_text(ctx, item_id, read_db)
        if status != 200:
            _fail("item-description", f"200 for item {item_id}", str(status))
        return text

    with tempfile.TemporaryDirectory(prefix="chat-gates-description-") as tmp:
        read_db = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, read_db)
        conn = sqlite3.connect(str(read_db))
        try:
            conn.execute("UPDATE items SET description = ? WHERE id = ?",
                         (DESCRIPTION_TEXT, GOLDEN_ITEM))
            # A stored description is the server's text, so markup in it is
            # characters: the page must escape it, and the CRLF the world
            # database keeps on one live row must not reach the HTML.
            conn.execute("UPDATE items SET description = ? WHERE id = ?",
                         (DESCRIPTION_MARKUP + "\r\n", ORDERING_ITEM))
            conn.execute("UPDATE items SET description = NULL WHERE id = ?",
                         (NO_DESCRIPTION_ITEM,))
            conn.commit()
        finally:
            conn.close()

        text = page(GOLDEN_ITEM, str(read_db))
        if "<h2>Description</h2>" not in text:
            _fail("item-description",
                  f"item {GOLDEN_ITEM}'s page heads its description", text[:800])
        if escape_text(DESCRIPTION_TEXT) not in text:
            _fail("item-description",
                  f"item {GOLDEN_ITEM}'s stored sentence on its page", text[:800])

        text = page(ORDERING_ITEM, str(read_db))
        if escape_text(DESCRIPTION_MARKUP) not in text:
            _fail("item-description",
                  f"item {ORDERING_ITEM}'s markup rendered as text", text[:800])
        if "\r" in text:
            _fail("item-description",
                  "no carried CRLF in the page", repr(text[:400]))
        if "<You sense" in text:
            _fail("item-description",
                  "no element built out of a stored description",
                  "the description's own `<` became markup")

        text = page(NO_DESCRIPTION_ITEM, str(read_db))
        if "<h2>Description</h2>" in text:
            _fail("item-description",
                  f"no Description block on item {NO_DESCRIPTION_ITEM}, which "
                  "has none", text[:800])

    # 2. The live build: every row that carries a description draws it. The
    #    renderer is given the row and no source rows — the source tables are
    #    another case's question, and asking for them 4,875 times would make
    #    this one about the query rather than about the description.
    live = _absence_live_rows(ctx)
    if live is None:
        print("item-description: live build absent — pinned rows only")
        return
    read_db, kb_db = live
    conn = ctx.search.connect(kb_db)
    try:
        columns = ", ".join(ctx.search.ITEM_COLUMNS)
        rows = [dict(row) for row in conn.execute(
            "SELECT " + columns + " FROM items "
            "WHERE description IS NOT NULL AND trim(description) <> ''")]
    finally:
        conn.close()
    if not rows:
        _fail("item-description",
              "the live build holds item rows with a description", "0 rows")
    named = [row for row in rows if row.get("id") == DESCRIPTION_ITEM]
    if not named:
        _fail("item-description",
              f"live item {DESCRIPTION_ITEM} still carries a description "
              "(the pin moved)", "no such row")
    # The stored description is not what the page draws byte-for-byte: the
    # view's prose cleaner (view._item_effects_text) strips colour codes and
    # control characters, folds whitespace runs onto punctuation, re-agrees
    # articles (a stored "an Draught" ships as "a Draught"), and replaces
    # placeholders it cannot resolve with explicit not-recorded phrases
    # ("$439164s1" becomes "(value not recorded in this build)", a bare "X"
    # becomes "an unknown amount"). Byte-exactness is the fixture half's
    # contract above; the live half's question is the visitor-facing one the
    # finding asked — the row's own sentence, under those documented
    # rewrites, in the row's own Description block. Comparing stored bytes
    # against the page called 83 correctly-rendered sentences drops.
    # The needle is therefore fragment-wise: the stored text with markup and
    # placeholders removed is split into word runs at each placeholder, and
    # every non-empty run must appear in the row's own Description block as
    # drawn (a placeholder's position is where the cleaner's not-recorded
    # phrase stands, so the runs on either side are what continuity means),
    # while the block itself must always be present and non-empty.
    def prose_fold(s):
        s = s.casefold()  # articles are re-agreed at sentence start too
        s = re.sub(r"\|c[0-9a-f]{8}|\|cn[a-z0-9_]+:|\|r", "", s)
        s = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", s)
        s = re.sub(r"\s+", " ", s)
        s = re.sub(r" ([.,;:!?\)\]])", r"\1", s)
        s = re.sub(r"\ban?\s+(?=\w)", " ", s)
        return unescape(s).strip()

    PLACEHOLDER_TOKEN = re.compile(
        r"\$[^\s]*"                # $<id>s<n>, $@spelldesc<id>, ... client tokens
        r"|\bx%(?!\w)|\bx\b")      # a bare X or X% the cleaner rewrites
    def fragments(stored):
        parts = PLACEHOLDER_TOKEN.split(prose_fold(stored))
        return [p.strip() for p in parts if p.strip().split()]

    dropped = []
    for row in rows:
        rendered = ctx.html.render(ctx.view.item_page({"item": row,
                                                       "sources": []}))
        block = re.search(r"<h2>Description</h2>(.*?)</section>",
                          rendered, re.S)
        if block is None:
            dropped.append((row["id"], "no block"))
            continue
        block_text = prose_fold(re.sub(r"<[^>]+>", " ", block.group(1)))
        if not block_text:
            dropped.append((row["id"], "empty block"))
            continue
        missing = [f for f in fragments(str(row["description"]).strip())
                   if f not in block_text]
        if missing:
            dropped.append((row["id"], "text dropped"))
    if dropped:
        _fail("item-description",
              f"all {len(rows)} described live items draw their own text",
              f"{len(dropped)} dropped it, e.g. {dropped[:5]}")
    # The route the finding used: the page a visitor gets, not just the view.
    status, _content_type, body, _response = ctx.server.respond(
        f"/item/{DESCRIPTION_ITEM}", {}, read_db, kb_db)
    if status != 200 or "Shadowtooth Emissary" not in body.decode("utf-8"):
        _fail("item-description",
              f"live item {DESCRIPTION_ITEM} answers with its own text",
              f"status {status}: {body.decode('utf-8')[:400]}")
    print(f"item-description: {len(rows)} described live rows drawn, "
          f"{DESCRIPTION_ITEM} served over the route")


def case_unknown_source_kind(ctx):
    """A source kind SOURCE_SECTIONS does not name must be reported, not
    silently dropped, and never rendered as "no source recorded"."""
    with tempfile.TemporaryDirectory(prefix="chat-gates-unknown-") as tmp:
        fixture_copy = Path(tmp) / "fixture"
        shutil.copytree(ctx.fixture, fixture_copy)
        conn = sqlite3.connect(str(fixture_copy / "read.db"))
        try:
            conn.execute(
                "INSERT INTO item_sources (item_id, kind, source_id, name) "
                "VALUES (?, 'salvage', 1, 'Salvage Yard')",
                (GOLDEN_ITEM,))
            conn.commit()
        finally:
            conn.close()
        status, _, body, _ = ctx.server.respond(
            f"/item/{GOLDEN_ITEM}", {}, fixture_copy / "read.db",
            fixture_copy / "read.db")
        if status != 200:
            _fail("unknown-source-kind", f"200 for item {GOLDEN_ITEM}",
                  str(status))
        text = body.decode("utf-8")
        if "Source kind not displayed" not in text or "salvage" not in text:
            _fail("unknown-source-kind",
                  "'Source kind not displayed' naming 'salvage' on item "
                  f"{GOLDEN_ITEM}", text[:600])
        if "No drop, vendor or other source is recorded" in text:
            _fail("unknown-source-kind",
                  "no false 'no source recorded' notice", text[:600])


# ---------------------------------------------------------------- absence

# The three fact cells the audit found stating a falsehood (t_c25d54d4), pinned
# to the rows that carry them in the pinned build (1.60.1.71139): item 45's one
# drop row has `extra = NULL`; item 1259 is `min_damage 0, max_damage 1`; quest
# 5501's reward has `effect = NULL`. The case renders each shape from its own
# values, and the live half re-reads the rows, so a pin that drifts from the
# data is named rather than quietly kept.
ABSENCE_ITEM_TYPE = 45        # Squire's Shirt
ABSENCE_ITEM_DAMAGE = 1259    # JYoo test item
ABSENCE_QUEST = 5501          # Bone Collector
# The blank-subclass pin: item 122270 (`WoW Token`) carries `subclass = ''` and
# `item_class = 'WoW Token'` in build 1.60.1.71139, and its sibling 122284 is
# the only other row shaped that way. The type slot names the absence rather
# than lending the row's class to a field it does not belong to.
ABSENCE_ITEM_SUBCLASS = 122270
# The fixture's own rows for two of the shapes: quest 868's reward carries no
# effect, so the CLI and the page are compared on committed bytes, and item
# 4242's vendor rows carry no title while item 117's object row carries no
# detail, so the optional-detail half is proved without a live build.
ABSENCE_FIXTURE_QUEST = 868
ABSENCE_VENDOR_ITEM = 4242
ABSENCE_OBJECT_ITEM = 117
# The fact columns this case holds to a rule. Every column named here must have
# one in `case_absence_contract` (a placeholder constant or a stated reading),
# which is what makes the list a contract rather than a comment. The detail
# columns are the other half: their cells stay blank, and a placeholder
# appearing in one fails the case.
FACT_COLUMNS = ("item-card/Type", "item-card/Damage", "item-drops/Type",
                "quest-rewards/Effect")
DETAIL_COLUMNS = ("item-vendors/Title", "item-objects/Detail")


def _absence_cells(text, heading):
    """(column names, [row cells as text]) for the section headed `heading`."""
    start = text.find(f"<h2>{heading}")
    if start < 0:
        _fail("absence-contract", f"a {heading} section", text[:600])
    end = text.find("</section>", start)
    chunk = text[start:end]
    columns = re.findall(r"<th>(.*?)</th>", chunk)
    rows = []
    for row in re.findall(r"<tr>(.*?)</tr>", chunk, re.S)[1:]:
        cells = [unescape(re.sub(r"<[^>]+>", "", cell)).strip()
                 for cell in re.findall(r"<td>(.*?)</td>", row, re.S)]
        rows.append(cells)
    return columns, rows


def _absence_item_page(ctx, item_id, db):
    """The item page for one stored row, drawn by the module's own reader."""
    conn = ctx.search.connect(db)
    try:
        item = dict(ctx.search.item(conn, item_id))
        sources = [dict(row) for row in ctx.search.item_sources(conn, item_id)]
    finally:
        conn.close()
    return ctx.html.render(ctx.view.item_page({"item": item,
                                               "sources": sources}))


def _absence_live_rows(ctx):
    """The live build's paths, or None when this host has no read model.

    `_with_fixture_home` pins NOTTHOTT_HOME at the committed fixtures so every
    case is host-independent; this half deliberately steps outside it to read
    the operator's own build, which a CI runner does not have.
    """
    with _env(NOTTHOTT_HOME=None):
        read_db, kb_db = ctx.search.default_paths()
    if not Path(read_db).is_file() or not Path(kb_db).is_file():
        return None
    return Path(read_db), Path(kb_db)


def case_absence_contract(ctx):
    """A fact column names its absence; an optional detail may stay blank.

    Three cells stated a falsehood before t_c25d54d4: a damage range printed a
    `0` low end the row never carried (49 items), a drop's Type was an empty
    cell, and a reward's Effect was empty while the CLI said "no effect
    recorded". A fourth shape (t_9d0062f4) printed the item's class in its type
    slot because a blank subclass borrowed it. Each is rendered here from the
    pinned row's own values, and the optional-detail half is proved too, because
    "name every absence" would turn the site into a wall of placeholders.
    """
    absence = ctx.view.absence
    rules = {
        "item-card/Type": absence.TYPE_UNRECORDED,
        "item-card/Damage": "the one recorded end, never a 0 - range",
        "item-drops/Type": absence.TYPE_UNRECORDED,
        "quest-rewards/Effect": absence.EFFECT_UNRECORDED,
    }
    unruly = [column for column in FACT_COLUMNS if not rules.get(column)]
    if unruly:
        _fail("absence-contract", "every fact column has a placeholder rule",
              "no rule for: " + ", ".join(unruly))
    for name in ("TYPE_UNRECORDED", "EFFECT_UNRECORDED",
                 "DAMAGE_MAX_UNRECORDED"):
        value = getattr(absence, name, "")
        if not isinstance(value, str) or not value.strip():
            _fail("absence-contract", f"absence.{name} is a non-empty phrase",
                  repr(value))

    # 1. Damage: only the max was recorded, so the card states one value.
    damage_page = ctx.html.render(ctx.view.item_page({
        "item": {"id": ABSENCE_ITEM_DAMAGE, "name": "JYoo test item",
                 "quality": 0, "quality_name": "Poor", "item_class": "Weapon",
                 "subclass": "One-Handed Axe", "min_damage": 0,
                 "max_damage": 1, "dps": 0.5, "speed": 1.0},
        "sources": [],
    }))
    match = re.search(r'wow-tooltip__damage-value">([^<]*)<', damage_page)
    if not match:
        _fail("absence-contract", "a damage line on the pinned damage row",
              damage_page[:600])
    if match.group(1) != "1 Damage":
        _fail("absence-contract",
              "the damage cell says '1 Damage' when only the max was recorded",
              match.group(1))
    if "0 - " in damage_page:
        _fail("absence-contract", "no '0 - ' range on the pinned damage page",
              damage_page[:600])
    # Only the minimum recorded: a range cannot be stated, so the cell names the
    # end the data does not carry instead of printing half of one.
    low_only = ctx.html.render(ctx.view.item_page({
        "item": {"id": 1, "name": "Low Only", "quality": 2,
                 "min_damage": 7, "max_damage": 0},
        "sources": [],
    }))
    match = re.search(r'wow-tooltip__damage-value">([^<]*)<', low_only)
    if not match or match.group(1) != absence.DAMAGE_MAX_UNRECORDED:
        _fail("absence-contract",
              "a min-only row says " + repr(absence.DAMAGE_MAX_UNRECORDED),
              match.group(1) if match else low_only[:600])

    # 2. Drop Type: a fact about the row, so the placeholder is stated and no
    #    fact is left blank — in both shapes, the one-row sentence and the
    #    two-row table.
    type_item = {"id": ABSENCE_ITEM_TYPE, "name": "Squire's Shirt",
                 "quality": 1, "quality_name": "Common",
                 "item_class": "Armor", "subclass": "Miscellaneous"}
    type_row = {"kind": "drop", "source_id": 5623,
                "name": "Wastewander Assassin", "extra": None,
                "zone": "Tanaris", "chance": 0.02,
                "min_level": 44, "max_level": 45}
    type_page = ctx.html.render(ctx.view.item_page({
        "item": type_item, "sources": [dict(type_row)]}))
    if absence.TYPE_UNRECORDED not in type_page:
        _fail("absence-contract",
              "the one-row drop sentence says " + repr(absence.TYPE_UNRECORDED),
              type_page[:900])
    if "<th>Type</th>" in type_page or "<h2>Dropped by (" in type_page:
        _fail("absence-contract", "no one-row Type table on the pinned drop page",
              type_page[:600])
    table_page = ctx.html.render(ctx.view.item_page({
        "item": type_item, "sources": [dict(type_row), dict(type_row)]}))
    columns, rows = _absence_cells(table_page, "Dropped by")
    if "Type" not in columns:
        _fail("absence-contract", "a Type column in the drop table", str(columns))
    if not rows or rows[0][columns.index("Type")] != absence.TYPE_UNRECORDED:
        _fail("absence-contract",
              "item 45's drop row says " + repr(absence.TYPE_UNRECORDED),
              str(rows))
    if "<td></td>" in type_page:
        _fail("absence-contract", "no empty fact cell on the pinned drop page",
              type_page[:600])

    # 2b. Item card Type: a blank subclass names the absence in both slots and
    #     the class stays where it belongs. Held here rather than in a case of
    #     its own because `FACT_COLUMNS` is this contract's registry of fact
    #     columns, and a column proved outside the registry is how it drifts.
    _absence_item_type(ctx)

    # 3. Reward Effect: the page agrees with the CLI, proved on the fixture's
    #    own effectless reward so both callers run on committed bytes.
    fixture_doc = ctx.quest.answer(ctx.read_db, ABSENCE_FIXTURE_QUEST)
    reward_page = ctx.html.render(ctx.view.quest_page(fixture_doc))
    columns, rows = _absence_cells(reward_page, "Rewards")
    if "Effect" not in columns:
        _fail("absence-contract", "an Effect column in the reward table",
              str(columns))
    page_phrase = rows[0][columns.index("Effect")]
    out = io.StringIO()
    with redirect_stdout(out):
        code = ctx.quest.main(["--quest", str(ABSENCE_FIXTURE_QUEST),
                               "--read-db", str(ctx.read_db)])
    if code != 0:
        _fail("absence-contract",
              f"quest.py --quest {ABSENCE_FIXTURE_QUEST} exits 0", str(code))
    cli_phrases = [line.split("— ", 1)[1]
                   for line in out.getvalue().splitlines()
                   if line.strip().startswith("reward:")]
    if (page_phrase != absence.EFFECT_UNRECORDED or not cli_phrases
            or set(cli_phrases) != {page_phrase}):
        _fail("absence-contract",
              "the page and the CLI print one phrase, "
              + repr(absence.EFFECT_UNRECORDED),
              f"page {page_phrase!r}, CLI {cli_phrases!r}")

    # 4. Optional detail keeps its blank. The fixture's vendor rows carry no
    #    title and an object row carries no detail: a placeholder in either is
    #    the wall of "not recorded" this rule exists to prevent.
    blank_details = 0
    for item_id, heading, column in (
            (ABSENCE_VENDOR_ITEM, "Sold by", "Title"),
            (ABSENCE_OBJECT_ITEM, "Found in objects", "Detail")):
        detail_page = _absence_item_page(ctx, item_id, ctx.read_db)
        if f"<h2>{heading} (" not in detail_page:
            # One row is a sentence: the optional detail it does not carry
            # stays unsaid, never spelled as an absence.
            if absence.TYPE_UNRECORDED in detail_page:
                _fail("absence-contract",
                      f"the blank {column} detail stays unsaid under {heading}",
                      detail_page[:900])
            blank_details += 1
            continue
        columns, rows = _absence_cells(detail_page, heading)
        if column not in columns:
            _fail("absence-contract",
                  f"a {column} column under {heading}", str(columns))
        for row in rows:
            cell = row[columns.index(column)]
            if cell in (absence.TYPE_UNRECORDED, absence.EFFECT_UNRECORDED):
                _fail("absence-contract",
                      f"the blank {column} detail stays blank", str(row))
            if cell == "":
                blank_details += 1
    if not blank_details:
        _fail("absence-contract",
              "a deliberately blank detail cell that stays blank", "")

    # 5. The live build: the pinned rows still carry these shapes, and the real
    #    page states the same placeholders. A runner has no build, so this half
    #    is a reported skip, never a silent pass.
    live = _absence_live_rows(ctx)
    if live is None:
        print("absence-contract: live build absent — pinned documents only")
        return
    read_db, kb_db = live
    conn = ctx.search.connect(kb_db)
    try:
        type_item = dict(ctx.search.item(conn, ABSENCE_ITEM_TYPE))
        type_sources = [dict(row) for row in
                        ctx.search.item_sources(conn, ABSENCE_ITEM_TYPE)]
        damage_item = dict(ctx.search.item(conn, ABSENCE_ITEM_DAMAGE))
    finally:
        conn.close()
    drops = [row for row in type_sources if row.get("kind") == "drop"]
    if not drops or drops[0].get("extra") not in (None, ""):
        _fail("absence-contract",
              f"item {ABSENCE_ITEM_TYPE}'s live drop row still carries no type "
              "(the pin moved)", str(drops[:1]))
    if (damage_item.get("min_damage"), damage_item.get("max_damage")) != (0, 1):
        _fail("absence-contract",
              f"item {ABSENCE_ITEM_DAMAGE}'s live row is still min 0, max 1 "
              "(the pin moved)",
              f"min {damage_item.get('min_damage')}, "
              f"max {damage_item.get('max_damage')}")
    live_type = ctx.html.render(ctx.view.item_page({"item": type_item,
                                                    "sources": type_sources}))
    if len(drops) == 1:
        if absence.TYPE_UNRECORDED not in live_type:
            _fail("absence-contract",
                  f"the live item {ABSENCE_ITEM_TYPE} one-row drop sentence says "
                  + repr(absence.TYPE_UNRECORDED), live_type[:800])
    else:
        columns, rows = _absence_cells(live_type, "Dropped by")
        if not rows or rows[0][columns.index("Type")] != absence.TYPE_UNRECORDED:
            _fail("absence-contract",
                  f"the live item {ABSENCE_ITEM_TYPE} page says "
                  + repr(absence.TYPE_UNRECORDED), str(rows))
    live_damage = ctx.html.render(ctx.view.item_page({"item": damage_item,
                                                      "sources": []}))
    if "0 - " in live_damage or "1 Damage" not in live_damage:
        _fail("absence-contract",
              f"the live item {ABSENCE_ITEM_DAMAGE} page says '1 Damage'",
              live_damage[:600])
    live_quest = ctx.quest.answer(read_db, ABSENCE_QUEST)
    effects = [row.get("effect") for row in live_quest.get("rewards") or []]
    if None not in effects:
        _fail("absence-contract",
              f"quest {ABSENCE_QUEST}'s live reward still carries no effect "
              "(the pin moved)", str(effects))
    live_reward = ctx.html.render(ctx.view.quest_page(live_quest))
    if absence.EFFECT_UNRECORDED not in live_reward:
        _fail("absence-contract",
              f"the live quest {ABSENCE_QUEST} page says "
              + repr(absence.EFFECT_UNRECORDED), live_reward[:600])
    print(f"absence-contract: live build read — item {ABSENCE_ITEM_TYPE} drop "
          f"type, item {ABSENCE_ITEM_DAMAGE} damage, quest {ABSENCE_QUEST} "
          "reward effect")


# ---------------------------------------------------------------- character

def _character_page(ctx, slug, path=None, fixture=None, claim=None):
    status, _, body, _ = ctx.server.respond(
        path or f"/character/{slug}", {}, ctx.read_db, ctx.read_db,
        fixture or ctx.character_fixture, claim=claim)
    return status, body.decode("utf-8")


def case_quest_facts_source(ctx):
    """A fact's source is named, and the loser of a disagreement is quoted.

    Three records, one page each: the installed client's own cache (which wins
    and carries a displaced dump wording), the world dump alone (which is named
    as the third-party export it is, with no client build), and a quest no
    source reaches (which keeps saying so).
    """
    status, _, body, _ = ctx.server.respond(f"/quest/{GOLDEN_ITEM}", {},
                                            ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("quest-facts-source", "200 for the client-record quest", str(status))
    # The page escapes apostrophes, so every needle below avoids one.
    for needle in ("own quest cache, build 1.60.1.71139",
                   "A lower-ranking source words this description differently",
                   "The dump says Brontus ate the kodos and wants payback."):
        if needle not in text:
            _fail("quest-facts-source", f"{needle!r} on the page", text[-1600:])
    # The client's prose is the description; the dump's wording is only quoted.
    description = text.split("<h2>Description</h2>", 1)
    if len(description) != 2:
        _fail("quest-facts-source", "a Description block", text[:1200])
    section = description[1].split("</section>", 1)[0]
    if "Brontus has chewed his way through the Barrens" not in section:
        _fail("quest-facts-source", "the client's description is drawn",
              section[:600])
    if "The dump says" in section:
        _fail("quest-facts-source", "the loser is not drawn as the description",
              section[:600])

    status, _, body, _ = ctx.server.respond("/quest/100", {}, ctx.read_db,
                                            ctx.read_db)
    dump_text = body.decode("utf-8")
    if status != 200:
        _fail("quest-facts-source", "200 for the dump-only quest", str(status))
    if ("Forever world database dump (TDB_full_world_forever_2026_10_14.sql)"
            not in dump_text):
        _fail("quest-facts-source", "the dump is named", dump_text[-1600:])
    if "own quest cache, build" in dump_text:
        _fail("quest-facts-source", "a dump record claims no client build",
              dump_text[-1200:])
    if "The Thunderbrew lager went missing" not in dump_text:
        _fail("quest-facts-source", "the dump's description is drawn",
              dump_text[:1200])
    if "Find it, you." not in dump_text:
        _fail("quest-facts-source", "the client's $n markup is resolved",
              dump_text[:1200])
    if "$B" in dump_text or "$n" in dump_text:
        _fail("quest-facts-source", "no raw client markup reaches the page",
              dump_text[:1200])

    status, _, body, _ = ctx.server.respond("/quest/7787", {}, ctx.read_db,
                                            ctx.read_db)
    absent = body.decode("utf-8")
    if "no record for this quest" not in absent:
        _fail("quest-facts-source", "an unreached quest says so", absent[-1200:])


def case_character_panel(ctx):
    status, text = _character_page(ctx, "ada-lovelace")
    if status != 200:
        _fail("character-panel", "200 for a dump-backed character", f"{status}")
    for needle in ("Ada Lovelace", "Level 12", "Human Mage", "Alliance",
                   "Tailoring", "47 / 75", "Primary", "Secondary"):
        if needle not in text:
            _fail("character-panel", f"{needle!r} on the page", text[:800])
    for needle in ("A Threat Within", "Kobold Camp Cleanup",
                   "Completed quests (2)", "3 completed", "1 unresolved id",
                   "Source: an addon dump"):
        if needle not in text:
            _fail("character-panel", f"{needle!r} in the quest log", text[-1200:])
    if "999" in text:
        _fail("character-panel",
              "the page reads the contracted JSON, never <SLUG>-STATE-REPORT.md",
              "a report value (999) reached the page")
    # Two timestamps, two labels: the capture is identity.lastUpdated, and
    # `.lastsynced` is the import. Swapping them is the defect this catches.
    if "Captured 2026-11-30T11:30:00Z" not in text:
        _fail("character-panel", "the capture time, labelled as the capture",
              text[:800])
    if "imported 2026-11-30T12:00:00Z" not in text:
        _fail("character-panel", "the import time, labelled as the import",
              text[:800])
    if "Captured 2026-11-30T12:00:00Z" in text:
        _fail("character-panel",
              "the import time is never presented as the capture time",
              "`.lastsynced` was used as the capture")
    if "Cached character state, not a live view" not in text:
        _fail("character-panel", "an explicit cached-not-live label", text[:600])
    if "None" in text:
        _fail("character-panel", "no NULL leaked as text", "page contains 'None'")
    # Determinism: the same folder renders the same bytes twice.
    _, again = _character_page(ctx, "ada-lovelace")
    if again != text:
        _fail("character-panel", "a byte-identical second render",
              "the page changed between renders")
    # The page needs the state folder, not either database.
    status, _, body, _ = ctx.server.respond(
        "/character/ada-lovelace", {}, ctx.fixture / "missing.db",
        ctx.fixture / "missing.db", ctx.character_fixture)
    if status != 200:
        _fail("character-panel",
              "200 with no database: character state is not the read model",
              f"{status} {body[:200]!r}")


def case_character_armory(ctx):
    status, text = _character_page(ctx, "grace-hopper")
    if status != 200:
        _fail("character-armory", "200 for an armory-only character", f"{status}")
    if "The armory has no quest log" not in text:
        _fail("character-armory", "the armory caveat", text[-1000:])
    for lie in ("0 quests", "Completed quests (0)", "records no completed quests",
                "has completed none of"):
        if lie in text:
            _fail("character-armory",
                  "an empty quest list is never rendered as a count",
                  f"the page says {lie!r}")
    if "Grace Hopper" not in text or "Mining" not in text:
        _fail("character-armory", "identity and professions still render",
              text[:600])


def case_character_unknown(ctx):
    status, text = _character_page(ctx, "alan-turing")
    if status != 200:
        _fail("character-unknown", "200 for a character with no quest file",
              f"{status}")
    if "unrecorded" not in text:
        _fail("character-unknown",
              "an absent .quests-source reads as unknown", text[-1000:])
    if "The armory has no quest log" in text:
        _fail("character-unknown",
              "absence of .quests-source is not reported as armory", text[-800:])
    if "marked outdated" not in text:
        _fail("character-unknown", "the outdated capture is labelled",
              text[-800:])
    # A quest file with no `.quests-source` is real state (the live tree has
    # one): the quests render and the marker's absence is named, not guessed.
    status, text = _character_page(ctx, "hedy-lamarr")
    if status != 200:
        _fail("character-unknown", "200 for a quest file with no marker",
              f"{status}")
    for needle in ("Completed quests (1)", "A Threat Within",
                   "which import wrote it is unrecorded",
                   "1 unresolved id", "1 quest-table value"):
        if needle not in text:
            _fail("character-unknown", f"{needle!r} on the page", text[-1200:])
    if "Source: an addon dump" in text:
        _fail("character-unknown",
              "an unrecorded source is not claimed to be a dump", text[-800:])


def case_character_slug(ctx):
    for path in ("/character/", "/character", "/character/Ada-Lovelace",
                 "/character/no-such-guy", "/character/../../etc/passwd",
                 "/character/ada-lovelace/extra"):
        status, _, body, _ = ctx.server.respond(
            path, {}, ctx.read_db, ctx.read_db, ctx.character_fixture)
        if status != 404:
            _fail("character-slug", f"404 for {path!r}",
                  f"{status} {body[:200]!r}")
        if b"The read model" in body:
            _fail("character-slug", f"a page-shaped 404 for {path!r}", body[:200])
    status, _, body, _ = ctx.server.respond(
        "/character/ada-lovelace/", {}, ctx.read_db, ctx.read_db,
        ctx.character_fixture)
    if status != 200:
        _fail("character-slug", "200 for a trailing slash", f"{status}")


def case_character_reputation(ctx):
    """A `reputation` key on the armory document still renders, and its absence
    is named. The dump writes its own file (see character-reputation-file), so
    this covers the tolerated fallback instead of committing fake state."""
    slug = "ada-lovelace"
    with tempfile.TemporaryDirectory(prefix="chat-gates-reputation-") as tmp:
        copy = Path(tmp) / "state"
        shutil.copytree(ctx.character_fixture, copy)
        armory_path = copy / slug / f"wow-armory-{slug}.json"
        armory = json.loads(armory_path.read_text(encoding="utf-8"))
        armory["reputation"] = {
            "Stormwind": {"name": "Stormwind", "standing": "Honored",
                          "value": 7505, "ceiling": 12000},
            "Ironforge": {"name": "Ironforge", "standing": "Friendly",
                          "value": 5198, "ceiling": 6000},
        }
        armory_path.write_text(json.dumps(armory, indent=1) + "\n",
                               encoding="utf-8", newline="")
        status, text = _character_page(ctx, slug, fixture=copy)
        if status != 200:
            _fail("character-reputation", "200 with a reputation table",
                  f"{status}")
        for needle in ("Reputations (2)", "Stormwind", "Honored",
                       "7505 / 12000", "Ironforge", "Friendly", "5198 / 6000"):
            if needle not in text:
                _fail("character-reputation", f"{needle!r} in the table",
                      text[-1400:])
        if "No reputation table is recorded" in text:
            _fail("character-reputation",
                  "no absence notice when rows exist", text[-800:])
        if text.find("Ironforge") > text.find("Stormwind"):
            _fail("character-reputation",
                  "standing order: Friendly before Honored",
                  "Honored sorted before Friendly")
    _, absent = _character_page(ctx, "ada-lovelace")
    if "No reputation table is recorded" not in absent:
        _fail("character-reputation", "a named absence, not a silent gap",
              absent[-800:])


# --------------------------------------------------------------- possession

# The fixture dump names this installation, and the character fixture's
# `ada-lovelace/.install-id` carries the same value, so a gate can follow one
# upload all the way to "Your character" without inventing state.
INSTALL_FIXTURE = ROOT / "testing" / "fixtures" / "dumps" / "Notthott-install.lua"
INSTALL_ID = "6b1d0f4a92ce73b58d10af6e2c4b9a07"
INSTALL_CLAIM = sha256(INSTALL_ID)
CLAIM_COOKIE = "notthott_claim"


def _no_id(case, text, where):
    """Neither the install id nor its claim digest may be readable."""
    for secret, label in ((INSTALL_ID, "the install id"), (INSTALL_CLAIM, "the claim digest")):
        if secret in text:
            _fail(case, f"{label} never appears in {where}", text[:500])


def case_character_possession(ctx):
    """The page says whose it is from a held claim, and from nothing else."""
    status, text = _character_page(ctx, "ada-lovelace")
    if status != 200:
        _fail("character-possession", "200 for an unclaimed character", str(status))
    if "Public profile" not in text or "Your character" in text:
        _fail("character-possession", "a public profile with no claim", text[:900])
    if "Prove possession" not in text:
        _fail("character-possession", "the one-line offer to prove it", text[:900])
    _no_id("character-possession", text, "the public character page")

    # Repeat visits infer nothing: two more reads with no claim stay public.
    for _ in range(2):
        _, again = _character_page(ctx, "ada-lovelace")
        if "Public profile" not in again or "Your character" in again:
            _fail("character-possession",
                  "a repeat visit is not a claim", again[:900])

    status, text = _character_page(ctx, "ada-lovelace", claim=INSTALL_CLAIM)
    if status != 200:
        _fail("character-possession", "200 for the matching claim", str(status))
    for needle in ("Your character", "possession"):
        if needle not in text:
            _fail("character-possession", f"{needle!r} on the claimed page", text[:900])
    for lie in ("Public profile", "verified owner", "verified"):
        if lie in text:
            _fail("character-possession",
                  "possession, never ownership and never 'verified'", f"page says {lie!r}")
    _no_id("character-possession", text, "the claimed character page")

    other = sha256("a different installation")
    for claim in (other, "not-a-claim", INSTALL_ID):
        _, text = _character_page(ctx, "ada-lovelace", claim=claim)
        if "Public profile" not in text:
            _fail("character-possession",
                  f"claim {claim[:10]!r} must not match", text[:600])

    # A folder with no recorded installation is public and says why, even with
    # a claim that matches some other folder.
    _, text = _character_page(ctx, "grace-hopper", claim=INSTALL_CLAIM)
    if "Public profile" not in text or "records no installation" not in text:
        _fail("character-possession",
              "an armory-only folder names its missing installation", text[:900])


def case_upload_claim(ctx):
    """A dump that names its installation sets a claim; one that does not sets none."""
    response = ctx.server.upload_response(INSTALL_FIXTURE.read_bytes(), "text/plain")
    page = response.body.decode("utf-8")
    cookie = response.headers.get("Set-Cookie") or ""
    if response.status != 200:
        _fail("upload-claim", "200 for the install fixture", f"{response.status} {page[:300]!r}")
    if f"{CLAIM_COOKIE}={INSTALL_CLAIM}" not in cookie:
        _fail("upload-claim", "a cookie holding the claim digest", cookie[:300])
    for part in ("HttpOnly", "Path=/", "SameSite=Lax", "Max-Age="):
        if part not in cookie:
            _fail("upload-claim", f"the claim cookie is {part}", cookie[:300])
    for needle in ("Nothing was stored", "claim", "installation"):
        if needle not in page:
            _fail("upload-claim", f"{needle!r} on the plan page", page[:1200])
    _no_id("upload-claim", page, "the plan page")
    # The cookie carries the digest — that is the claim the browser holds, and
    # HttpOnly keeps it out of scripts and pages — but never the id itself.
    if INSTALL_ID in cookie:
        _fail("upload-claim", "the cookie holds the digest, never the id", cookie[:300])

    # A pre-change dump carries no key: no cookie, and the page says nothing
    # about a claim. This is the fixture real captures still use.
    reply = ctx.server.upload_response(ctx.dump_fixture.read_bytes(), "text/plain")
    if reply.headers.get("Set-Cookie"):
        _fail("upload-claim", "no claim for a dump with no install key",
              reply.headers.get("Set-Cookie"))
    if "holds a claim" in reply.body.decode("utf-8"):
        _fail("upload-claim", "a keyless dump is not promised a claim",
              "the plan page mentions a claim for a dump that names none")

    # A malformed key is absent, not repaired into a claim.
    forged = INSTALL_FIXTURE.read_bytes().replace(INSTALL_ID.encode(), b"not-a-real-install-id", 1)
    reply = ctx.server.upload_response(forged, "text/plain")
    if reply.headers.get("Set-Cookie"):
        _fail("upload-claim", "a malformed key sets no claim",
              reply.headers.get("Set-Cookie"))


def case_possession_no_leak(ctx):
    """Grep everything a stranger can read for the id and its digest."""
    pages = {
        "the upload form": ctx.server.respond(
            "/upload", {}, ctx.read_db, ctx.read_db, ctx.character_fixture).body.decode("utf-8"),
        "the upload plan": ctx.server.upload_response(
            INSTALL_FIXTURE.read_bytes(), "text/plain").body.decode("utf-8"),
        "the public character page": _character_page(ctx, "ada-lovelace")[1],
        "the claimed character page": _character_page(
            ctx, "ada-lovelace", claim=INSTALL_CLAIM)[1],
        "an unrecorded character page": _character_page(ctx, "grace-hopper")[1],
        "the character 404": ctx.server.respond(
            "/character/no-such-guy", {}, ctx.read_db, ctx.read_db,
            ctx.character_fixture).body.decode("utf-8"),
    }
    for where, text in pages.items():
        _no_id("possession-no-leak", text, where)

    # The importer's own output and files: the id belongs in `.install-id` and
    # nowhere else. A log line or a report that names it is the leak this gate
    # exists to catch.
    with tempfile.TemporaryDirectory(prefix="chat-gates-possession-") as tmp:
        root = Path(tmp) / "root"
        (root / "wow-sync/state").mkdir(parents=True)
        proc = subprocess.run(
            [sys.executable, str(IMPORTER), "--dump", str(INSTALL_FIXTURE),
             "--root", str(root), "--no-render", "--force"],
            capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            _fail("possession-no-leak", "the fixture imports",
                  (proc.stderr or proc.stdout).strip()[-400:])
        _no_id("possession-no-leak", proc.stdout, "the importer's manifest")
        _no_id("possession-no-leak", proc.stderr, "the importer's stderr")
        carriers = []
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.name == ".install-id":
                continue
            if INSTALL_ID in path.read_text(encoding="utf-8", errors="replace"):
                carriers.append(str(path.relative_to(root)))
        if carriers:
            _fail("possession-no-leak", "the id stays in .install-id only",
                  "also in " + ", ".join(carriers))
        recorded = sorted(str(p.relative_to(root)) for p in root.rglob(".install-id"))
        if len(recorded) != 2:
            _fail("possession-no-leak", "one .install-id per imported character",
                  recorded)


# ---------------------------------------------------------------- upload

def _multipart(payload, boundary="chatgate"):
    body = (f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="dump"; '
            f'filename="Notthott.lua"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n").encode() \
        + payload + f"\r\n--{boundary}--\r\n".encode()
    return body, f"multipart/form-data; boundary={boundary}"


def _upload(ctx, body, content_type="text/plain"):
    response = ctx.server.upload_response(body, content_type)
    return response.status, response.body.decode("utf-8")


def _tree_digest(root, skip=()):
    entries = {}
    root = Path(root)
    if not root.is_dir():
        return entries
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if any(relative == prefix or relative.startswith(prefix + "/")
               for prefix in skip):
            continue
        entries[relative] = sha256(path.read_bytes())
    return entries


def case_upload_plan(ctx):
    """A real capture is read in memory: every character, nothing stored."""
    body = ctx.dump_fixture.read_bytes()
    status, text = _upload(ctx, body)
    if status != 200:
        _fail("upload-plan", "200 for a real capture", f"{status} {text[:300]}")
    for needle in ("Douglas Falcon", "Level 50", "Human Mage", "Characters (2)",
                   "633", "Nothing was stored"):
        if needle not in text:
            _fail("upload-plan", f"{needle!r} on the plan page", text[:1200])
    for lie in ("data-refusal=", "Traceback"):
        if lie in text:
            _fail("upload-plan", "no refusal on a readable dump", f"page says {lie!r}")
    if 'href="/character/' in text:
        _fail("upload-plan", "no link into the operator's state folders",
              "the plan page linked a wow-character folder")

    form = ctx.server.respond("/upload", {}, ctx.read_db, ctx.read_db,
                              ctx.character_fixture)
    if form.status != 200:
        _fail("upload-plan", "200 for the upload form", str(form.status))
    page = form.body.decode("utf-8")
    if 'method="post"' not in page or 'name="dump"' not in page:
        _fail("upload-plan", "the page carries the upload form", page[:600])

    # Determinism, and the form path agrees with the plain path.
    again = ctx.server.upload_response(body, "text/plain").body
    if again != ctx.server.upload_response(body, "text/plain").body:
        _fail("upload-plan", "a byte-identical second render", "the page changed")
    payload, content_type = _multipart(body)
    multipart = ctx.server.upload_response(payload, content_type).body
    if multipart != again:
        _fail("upload-plan", "the form path and the plain path agree",
              "the same dump rendered two different pages")

    # Back-compat, and the reason a reader may never key on the global's name:
    # the pre-rename capture says `HermesAddonDB = {` and must render the exact
    # same plan. testing/fixtures/dumps/README.md explains the pair.
    legacy = LEGACY_DUMP_FIXTURE.read_bytes()
    status, legacy_text = _upload(ctx, legacy)
    if status != 200 or legacy_text != text:
        _fail("upload-plan", "a pre-rename capture renders the same plan",
              f"{status} {legacy_text[:300]!r}")


def _hostile_fixtures(ctx):
    """The adversarial set, each with the code it must be refused under."""
    lua = ctx.lua
    fixture = ctx.dump_fixture.read_bytes()
    return [
        ("truncated mid-table", fixture[: len(fixture) // 2], "text/plain",
         lua.UNPARSEABLE, 400),
        ("braces in an unterminated string",
         b'NotthottDB = {["characters"] = {["A-1"] = {["character"] = '
         b'{["name"] = "Dou{glas}}}}', "text/plain", lua.UNPARSEABLE, 400),
        ("50 MB of repeated keys",
         b'NotthottDB = {["characters"] = {' + b'["k"]=1,' * 6_500_000,
         "text/plain", lua.TOO_LARGE, 413),
        ("10,000-deep nesting",
         b"NotthottDB = " + b"{" * 10000 + b"}" * 10000 + b"\n",
         "text/plain", lua.TOO_DEEP, 422),
        ("non-UTF8 bytes",
         b'NotthottDB = {["characters"] = {["B\xff-1"] = {}}}\n',
         "text/plain", lua.UNPARSEABLE, 400),
        ("zero characters",
         b'NotthottDB = {["characters"] = {}}\n', "text/plain",
         lua.NO_CHARACTERS, 400),
        ("a million characters",
         b'NotthottDB = {["characters"] = {'
         + b",".join(b'["c%d"]={}' % index for index in range(1_000_000))
         + b"}}", "text/plain", lua.TOO_LARGE, 413),
        ("a table with more entries than the reader takes",
         b'NotthottDB = {["characters"] = {["c-1"] = {["list"] = {'
         + b",".join(b"1" for _ in range(150_000)) + b"}}}}", "text/plain",
         lua.TOO_LARGE, 413),
        ("NotthottDB that is not a table", b'NotthottDB = 42\n',
         "text/plain", lua.NOT_A_TABLE, 400),
        ("a positional list of characters",
         b'NotthottDB = {["characters"] = {{["character"] = {["name"] = "A"}}}}\n',
         "text/plain", lua.NOT_A_TABLE, 400),
        ("no characters key", b'NotthottDB = {["last"] = "Douglas-6796"}\n',
         "text/plain", lua.NO_CHARACTERS, 400),
        ("an empty body", b"", "text/plain", lua.UNPARSEABLE, 400),
        ("a form with no dump part",
         b'--B\r\nContent-Disposition: form-data; name="other"\r\n\r\nx'
         b'\r\n--B--\r\n', "multipart/form-data; boundary=B",
         lua.UNPARSEABLE, 400),
        ("a content type that is not an upload", b'NotthottDB = {}\n',
         "application/json", lua.UNPARSEABLE, 400),
    ]


def case_upload_refusals(ctx):
    """Every hostile fixture is a named page, never a traceback or a hang."""
    for label, body, content_type, code, expected_status in _hostile_fixtures(ctx):
        started = time.monotonic()
        status, text = _upload(ctx, body, content_type)
        seconds = time.monotonic() - started
        if status != expected_status:
            _fail("upload-refusals", f"{expected_status} for {label}",
                  f"{status} {text[:200]!r}")
        if f'data-refusal="{code}"' not in text:
            _fail("upload-refusals", f"{code} rendered for {label}", text[:600])
        if "Traceback" in text:
            _fail("upload-refusals", f"no traceback for {label}", text[:300])
        if seconds > 5.0:
            _fail("upload-refusals", f"{label} refused within 5s", f"{seconds:.1f}s")
    # Braces and tags inside a string are data: escaped, never markup.
    body = (b'NotthottDB = {["characters"] = {["A-1"] = {["character"] = '
            b'{["name"] = "<b>Dou{glas}</b>", ["level"] = 5}}}}\n')
    status, text = _upload(ctx, body)
    if status != 200 or "&lt;b&gt;Dou{glas}&lt;/b&gt;" not in text:
        _fail("upload-refusals", "a name is escaped, never markup", text[:600])


class _TrickleClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def case_upload_bounds(ctx):
    """Each cap trips on a fixture built to exceed it, by its own code."""
    lua = ctx.lua
    status, text = _upload(ctx, b"x" * (ctx.dump.MAX_UPLOAD_BYTES + 1))
    if status != 413 or f'data-refusal="{lua.TOO_LARGE}"' not in text:
        _fail("upload-bounds", "413 dump_too_large one byte over the body cap",
              f"{status} {text[:200]!r}")

    over = ctx.dump.MAX_CHARACTERS + 50
    body = (b'NotthottDB = {["characters"] = {'
            + b",".join(b'["c%d-1"]={}' % index for index in range(over)) + b"}}")
    status, text = _upload(ctx, body)
    if status != 422 or f'data-refusal="{lua.TOO_MANY_CHARACTERS}"' not in text:
        _fail("upload-bounds",
              f"422 dump_too_many_characters for {over} characters",
              f"{status} {text[:200]!r}")

    body = b"NotthottDB = " + b"{" * 10000 + b"}" * 10000 + b"\n"
    status, text = _upload(ctx, body)
    if status != 422 or f'data-refusal="{lua.TOO_DEEP}"' not in text:
        _fail("upload-bounds", "422 dump_too_deep for 10,000 levels",
              f"{status} {text[:200]!r}")

    # Wall clock, body side: a stream that never finishes is given up on.
    ticks = _TrickleClock()

    class Trickle:
        def read(self, size):
            ticks.now += 1.0
            return b"x"

    try:
        ctx.dump.read_limited(Trickle(), 1024, deadline=0.5, clock=ticks)
    except lua.Refusal as refusal:
        if refusal.code != lua.TOO_SLOW:
            _fail("upload-bounds", f"{lua.TOO_SLOW} for a body that never ends",
                  refusal.code)
    else:
        _fail("upload-bounds", "the body reader gives up on a trickle",
              "read_limited returned")

    # Wall clock, parse side, through the real request path.
    original = ctx.dump.LIMITS
    ctx.dump.LIMITS = lua.Limits(max_chars=original.max_chars,
                                 max_depth=original.max_depth,
                                 max_nodes=original.max_nodes,
                                 max_entries=original.max_entries,
                                 wall_seconds=-1.0)
    try:
        status, text = _upload(
            ctx, b'NotthottDB = {["a"] = {'
                 + b",".join(b"%d" % index for index in range(8000)) + b"}}")
    finally:
        ctx.dump.LIMITS = original
    if status != 408 or f'data-refusal="{lua.TOO_SLOW}"' not in text:
        _fail("upload-bounds", "408 dump_too_slow when reading overruns its clock",
              f"{status} {text[:200]!r}")


WRITE_CALLS = {"write", "write_text", "write_bytes", "mkdir", "unlink",
               "remove", "rmdir", "rename", "replace", "open"}
FILE_IMPORTS = {"tempfile", "shutil", "subprocess", "os", "sqlite3", "pathlib"}


def case_upload_no_writes(ctx):
    """The request path holds no write call, and no tree changes under it."""
    violations = []
    for name in ("dump.py", "lua.py"):
        path = Path(ctx.module_dir) / name
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Name) and func.id in WRITE_CALLS:
                    violations.append(f"{name}:{node.lineno}: {func.id}()")
                elif isinstance(func, ast.Attribute) and func.attr in WRITE_CALLS:
                    violations.append(f"{name}:{node.lineno}: .{func.attr}()")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in FILE_IMPORTS:
                        violations.append(f"{name}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                if (node.module or "").split(".")[0] in FILE_IMPORTS:
                    violations.append(f"{name}:{node.lineno}: from {node.module}")
    if violations:
        _fail("upload-no-writes",
              "dump.py and lua.py hold no write call and no file import",
              "; ".join(violations))

    with tempfile.TemporaryDirectory(prefix="chat-gates-nowrite-") as tmp:
        state = Path(tmp) / "state"
        shutil.copytree(ctx.character_fixture, state)
        watched = {
            "character fixture": state,
            "module": Path(ctx.module_dir),
            "wow-character": ROOT / "wow-character",
        }
        # The render cache is a batch output inside the module: the backfill
        # writes it while a sweep runs, and a cache that lands mid-request is
        # not the request path writing anything. Everything else the module
        # holds is still compared byte for byte.
        before = {name: _tree_digest(root, skip=("static/render",) if name == "module"
                                     else ())
                  for name, root in watched.items()}
        body = ctx.dump_fixture.read_bytes()
        ctx.server.upload_response(body, "text/plain")
        ctx.server.upload_response(b'NotthottDB = {["characters"] = {}}\n')
        ctx.server.upload_response(b"x" * (ctx.dump.MAX_UPLOAD_BYTES + 1))
        ctx.server.respond("/upload", {}, ctx.read_db, ctx.read_db, state)
        ctx.server.respond("/upload", {}, ctx.read_db, ctx.read_db, state,
                           method="POST", body=body, content_type="text/plain")
        for name, root in watched.items():
            after = _tree_digest(root, skip=("static/render",) if name == "module"
                                 else ())
            if after != before[name]:
                added = sorted(set(after) - set(before[name]))
                changed = sorted(path for path in set(after) & set(before[name])
                                 if after[path] != before[name][path])
                removed = sorted(set(before[name]) - set(after))
                _fail("upload-no-writes", f"{name} is byte-identical after the requests",
                      f"added {added[:5]} changed {changed[:5]} removed {removed[:5]}")


def case_upload_no_exec(ctx):
    """A dump is data: no reader may reach for eval, an interpreter or lupa.

    The worker sandbox is the test. `wow-site` starts a process only to dispatch
    a neighbour's documented CLI, never to interpret a dump: `server.py` runs the
    auction plan engine, `leveling.py` runs the `wow-leveling` CLIs the site is
    built for, and `clientdata.py` runs the `wow-sync` item resolver, all as
    argv and never through a shell. Every other file in the module starts none.
    The importer shells out only to fetch an armory page, never to read a dump,
    so it is held to the eval/exec/lupa rule and nothing wider.
    """
    forbidden_calls = {"eval", "exec", "compile", "__import__"}
    interpreter_needles = ("loadstring", "dofile", "import lupa", "from lupa")
    subprocess_callers = {"server.py", "leveling.py", "clientdata.py"}
    shell_needles = ("shell=True", "Popen(", "os.system", "os.popen")
    violations = []
    targets = [(path, True) for path in sorted(Path(ctx.module_dir).rglob("*.py"))]
    targets.append((IMPORTER, False))
    for path, is_site in targets:
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError as error:
            _fail("upload-no-exec", f"{path.name} parses", repr(error))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in forbidden_calls:
                violations.append(f"{path.name}:{node.lineno}: {node.func.id}()")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and node.func.attr in {"system", "popen"} \
                    and getattr(node.func.value, "id", "") == "os":
                violations.append(f"{path.name}:{node.lineno}: os.{node.func.attr}()")
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                modules = ([alias.name for alias in node.names]
                           if isinstance(node, ast.Import) else [node.module or ""])
                for module in modules:
                    root = module.split(".")[0]
                    if root == "lupa":
                        violations.append(f"{path.name}:{node.lineno}: imports lupa")
                    elif is_site and root == "subprocess" \
                            and path.name not in subprocess_callers:
                        violations.append(f"{path.name}:{node.lineno}: imports subprocess")
        if is_site and path.name in subprocess_callers:
            for needle in shell_needles:
                if needle in source:
                    violations.append(f"{path.name}: contains {needle!r}")
        for needle in interpreter_needles:
            if needle in source:
                violations.append(f"{path.name}: contains {needle!r}")
    if violations:
        _fail("upload-no-exec",
              "no eval/exec/interpreter in the readers, and no shell string in "
              "the one file that starts a process",
              "; ".join(violations))


# ---------------------------------------------------------------- seams

def case_character_reputation_file(ctx):
    """`<given>-reputations.json` is the file a dump writes; the page reads it.

    The armory document also carries a `reputation` key here with a different
    faction, so this pins which of the two wins: the dedicated file.
    """
    slug = "ada-lovelace"
    with tempfile.TemporaryDirectory(prefix="chat-gates-repfile-") as tmp:
        copy = Path(tmp) / "state"
        shutil.copytree(ctx.character_fixture, copy)
        folder = copy / slug
        (folder / "ada-reputations.json").write_text(json.dumps({
            "Ironforge": {"name": "Ironforge", "standing": "Friendly",
                          "value": 5198, "ceiling": 6000},
            "Stormwind": {"name": "Stormwind", "standing": "Honored",
                          "value": 7505, "ceiling": 12000},
        }, indent=1) + "\n", encoding="utf-8", newline="")
        armory_path = folder / f"wow-armory-{slug}.json"
        armory = json.loads(armory_path.read_text(encoding="utf-8"))
        armory["reputation"] = {"Darnassus": {"name": "Darnassus",
                                             "standing": "Neutral", "value": 1}}
        armory_path.write_text(json.dumps(armory, indent=1) + "\n",
                               encoding="utf-8", newline="")
        status, text = _character_page(ctx, slug, fixture=copy)
        if status != 200:
            _fail("character-reputation-file", "200 with a persisted table",
                  f"{status}")
        for needle in ("Reputations (2)", "Ironforge", "5198 / 6000",
                       "Stormwind", "7505 / 12000"):
            if needle not in text:
                _fail("character-reputation-file", f"{needle!r} in the table",
                      text[-1200:])
        if "Darnassus" in text:
            _fail("character-reputation-file",
                  "the dump's file wins over the armory key", text[-1200:])
        if "No reputation table is recorded" in text:
            _fail("character-reputation-file", "no absence notice when rows exist",
                  text[-800:])
        if text.find("Ironforge") > text.find("Stormwind"):
            _fail("character-reputation-file",
                  "standing order: Friendly before Honored",
                  "Honored sorted before Friendly")


# ------------------------------------------------------------------- plan

def _plan_response(ctx, path="/plan", query=None, auction=None, read_db=None):
    response = ctx.server.respond(path, query or plan_fixture.visitor_query(),
                                  read_db or ctx.read_db, read_db or ctx.read_db,
                                  auction=auction or ctx.auction)
    return response.status, response.body.decode("utf-8")


def case_plan_page(ctx):
    """A visitor's /plan renders the engine's own document, age and caveat included."""
    status, text = _plan_response(ctx)
    if status != 200:
        _fail("plan-page", "200 for a valid visitor", f"{status} {text[:600]}")
    for needle in ("Purse plan", "canary-player", "Troll", "Alchemy",
                   "Canary Potion", "Widget", "Hollow Gem",
                   "Recipe", "Crafts", "Book share",
                   "2 of 10 units (20%)", "8s 40c", "82s 75c", "74s 35c",
                   "885% on spend", "What the plan buys", "The recipes screened",
                   "One market, one book", "10 minutes old"):
        if needle not in text:
            _fail("plan-page", f"{needle!r} on the plan page", text[:1500])
    # The snapshot's age, not the request's: a page that dates the plan with the
    # clock would call a stale book current.
    if "20261203T000000Z" not in text:
        _fail("plan-page", "the snapshot's own retrieved_at", text[:1200])
    for leak in ("Traceback", "None"):
        if leak in text:
            _fail("plan-page", f"no {leak!r} on the page", "the page leaked it")
    # Determinism: the same inputs render the same bytes.
    _, again = _plan_response(ctx)
    if again != text:
        _fail("plan-page", "a byte-identical second render", "the page changed")
    # The plan needs the auction cache, never either wow-site database.
    missing = ctx.fixture / "no-such-read-model.db"
    status, trade = _plan_response(ctx, read_db=missing)
    if status != 200:
        _fail("plan-page", "200 with neither wow-site database",
              f"{status} {trade[:300]}")
    if missing.exists():
        _fail("plan-page", "a missing database stays missing",
              "the plan route created it")
    # A form serialises checkbox professions as one comma-joined value. The
    # dispatch splits it into separate argv tokens: `--professions=A,B` would
    # reach the settings layer as a single name and refuse `unknown_profession`.
    status, two = _plan_response(ctx, query=plan_fixture.visitor_query(
        professions="Alchemy,Enchanting"))
    if status != 200 or "Canary Potion" not in two:
        _fail("plan-page", "200 for two comma-joined professions",
              f"{status} {two[:400]}")


def case_plan_golden(ctx):
    _check_golden(ctx, "plan-golden")


def _plan_refusal_cases():
    """(label, query, expected code, auction) — one case per named refusal."""
    seconds = plan_fixture.visitor_query
    return [
        ("a request with no character", seconds(character=None),
         "settings_incomplete", None),
        ("a display name where a slug belongs",
         seconds(character="Not A Slug"), "bad_character", None),
        ("a profession outside the vocabulary",
         seconds(professions="Basketweaving"), "unknown_profession", None),
        ("a race this world does not have",
         seconds(race="Pandaren"), "unknown_race", None),
        ("a race and a faction that disagree",
         seconds(race="Human", faction="Horde"), "faction_race_conflict", None),
        ("a race that cannot shop this house",
         seconds(race="Human"), "market_mismatch", None),
        ("a character the snapshot never cached",
         seconds(character="nobody-here"), "no_player_snapshot", None),
        ("a realm the snapshot was not written for",
         seconds(realm="Elsewhere"), "unknown_realm", None),
        ("a budget that is not a number of gold",
         seconds(budget_g="lots"), "settings_shape", None),
        ("a profession name that looks like an option",
         seconds(professions="--scope"), "settings_shape", None),
        ("a snapshot past the freshness bound", seconds(), "stale_snapshot", "stale"),
        ("an auction cache that was never written", seconds(),
         "missing_snapshot", "missing"),
    ]


def case_plan_refusals(ctx):
    """Every refusal is a page naming the engine's code, never a stack trace."""
    for label, query, code, auction in _plan_refusal_cases():
        if auction == "stale":
            auction = plan_fixture.build(ctx.server, now=plan_fixture.STALE_NOW)
        elif auction == "missing":
            auction = plan_fixture.build(ctx.server, cache=False)
        status, text = _plan_response(ctx, query=query, auction=auction)
        if status != 409:
            _fail("plan-refusals", f"409 for {label}", f"{status} {text[:400]}")
        if f'data-refusal="{code}"' not in text:
            _fail("plan-refusals", f"{code} rendered for {label}", text[:700])
        if f"Refused: {code}" not in text:
            _fail("plan-refusals", f"{code} named in the page text for {label}",
                  text[:700])
        if "Traceback" in text:
            _fail("plan-refusals", f"no traceback for {label}", "a traceback reached the page")
        if "<table" in text:
            _fail("plan-refusals", f"no plan table for {label}",
                  "a refused request rendered a plan")


def case_plan_report(ctx):
    """`/plan?report=1` draws the report, whose age is the report's own `as_of`."""
    query = plan_fixture.visitor_query(report="1")
    status, text = _plan_response(ctx, query=query)
    if status != 200:
        _fail("plan-report", "200 for a valid visitor", f"{status} {text[:600]}")
    for needle in ("Plan report", "Verdict", "There is a plan: 2 crafts",
                   "Headline numbers", "885% on spend", "10 minutes old",
                   "One market, one book"):
        if needle not in text:
            _fail("plan-report", f"{needle!r} on the report page", text[:1200])
    # The age comes from `as_of`, not from the plan's snapshot block: tamper
    # with as_of alone and the page must follow it.
    document = plan_fixture.document(ctx.server, ctx.auction,
                                     ctx.server.REPORT_SCRIPT)
    if document.get("schema") != ctx.server.REPORT_SCHEMA:
        _fail("plan-report", "a wow-auction-report/1 document",
              f"{document.get('schema')!r}")
    document["as_of"]["retrieved_at"] = "20260101T000000Z"
    page = ctx.html.render(ctx.view.blocks(ctx.server.REPORT_SCHEMA, document))
    if "20260101T000000Z" not in page:
        _fail("plan-report", "the page dates the report from as_of",
              page[:1200])
    if "20261203T000000Z" in page:
        _fail("plan-report", "as_of wins over the plan's snapshot block",
              "the page read the snapshot, not as_of")


def case_plan_crash(ctx):
    """A planner that dies is a 503 page; its traceback stays in the log."""
    with tempfile.TemporaryDirectory(prefix="chat-gates-crash-") as tmp:
        scripts = Path(tmp)
        for name in (ctx.server.PLAN_SCRIPT, ctx.server.REPORT_SCRIPT):
            (scripts / name).write_text("raise RuntimeError('planner-boom')\n",
                                        encoding="utf-8", newline="")
        auction = ctx.auction._replace(scripts=scripts)
        status, text = _plan_response(ctx, auction=auction)
        report_status, report_text = _plan_response(
            ctx, query=plan_fixture.visitor_query(report="1"), auction=auction)
    for label, code, page in (("plan", status, text), ("report", report_status, report_text)):
        if code != 503:
            _fail("plan-crash", f"503 when the planner dies ({label})",
                  f"{code} {page[:400]}")
        for leak in ("Traceback", "RuntimeError", "planner-boom"):
            if leak in page:
                _fail("plan-crash",
                      f"no {leak!r} from the engine's stderr on the {label} page",
                      page[:600])
        if "could not answer" not in page:
            _fail("plan-crash", f"a page that says the engine could not answer ({label})",
                  page[:600])


def case_plan_readonly(ctx):
    """A request writes nothing, and the dispatch is a list, never a shell line."""
    argv, refusal = ctx.server.auction_argv(plan_fixture.visitor_query(), ctx.auction)
    if refusal is not None:
        _fail("plan-readonly", "an argv for a valid visitor", repr(refusal))
    if not isinstance(argv, list) or not all(isinstance(part, str) for part in argv):
        _fail("plan-readonly", "argv as a list of strings", repr(argv))
    command = ctx.server.auction_command(ctx.server.PLAN_SCRIPT, argv, ctx.auction)
    if not isinstance(command, list):
        _fail("plan-readonly", "the command is a list, never a shell string",
              type(command).__name__)
    if "--out" not in command:
        _fail("plan-readonly", "the engine is told where to write", command)
    if command[command.index("--out") + 1] != os.devnull:
        _fail("plan-readonly",
              f"--out spent on {os.devnull}, so a request writes no file",
              command[command.index("--out") + 1])
    root = Path((ctx.auction.env or {}).get("NOTTHOTT_HOME") or ctx.fixture)
    before = _tree_digest(root)
    _plan_response(ctx)
    _plan_response(ctx, query=plan_fixture.visitor_query(report="1"))
    after = _tree_digest(root)
    if before != after:
        changed = sorted(set(before) ^ set(after)) or [
            name for name in before if before[name] != after.get(name)]
        _fail("plan-readonly", "the data root unchanged across requests",
              f"changed: {changed[:4]}")
    for path in (ctx.read_db, ctx.search.default_paths()[0]):
        if not Path(path).is_file():
            continue
        conn = ctx.search.connect(path)
        try:
            mode = conn.execute("PRAGMA query_only").fetchone()[0]
        finally:
            conn.close()
        if mode != 1:
            _fail("plan-readonly", f"PRAGMA query_only on {Path(path).name}",
                  f"query_only={mode}")


# ------------------------------------------------- auction screens beyond the plan

# A dislocation (five listings, one at 100c against a 5000g median) and a vendor
# item (a 6000g book against a 10s vendor price): the two screens need rows that
# clear their floors, and the pinned snapshot has none.
SCREEN_LISTINGS = [
    [6, 100, 1, "h"], [6, 500000, 10, "h"], [6, 500000, 10, "h"],
    [6, 500000, 10, "h"], [6, 500000, 10, "h"],
    [8, 600000, 4, "h"],
]
SCREEN_VENDOR = {
    "schema": "wow-auction-vendor-prices/1",
    "source": "a canary vendor price file",
    "observed_at": "2026-12-03T00:00:00Z",
    "items": {"5": 30, "8": 1000},
}


def _screen_auction(ctx):
    """The canary market plus the two planted rows, built once per case."""
    return plan_fixture.build(ctx.server, listings=SCREEN_LISTINGS,
                              vendor=SCREEN_VENDOR)


def _screen_response(ctx, path, query=None, auction=None, read_db=None):
    response = ctx.server.respond(path, query or {}, read_db or ctx.read_db,
                                  read_db or ctx.read_db,
                                  auction=auction or _screen_auction(ctx))
    return response.status, response.body.decode("utf-8")


def case_flips_page(ctx):
    """/flips draws the screen's own document: margins, caps and the age."""
    status, text = _screen_response(ctx, "/flips", plan_fixture.visitor_query())
    if status != 200:
        _fail("flips-page", "200 for a valid visitor", f"{status} {text[:600]}")
    for needle in ("Per-craft margins", "canary-player", "Troll", "Alchemy",
                   "Canary Potion", "Widget", "Crafts by purse",
                   "Crafts by reagents", "Units listed", "learn needed",
                   "10 minutes old", "20261203T000000Z", "Screened —",
                   "stress-canary-build", "What a margin is",
                   "One market, one book"):
        if needle not in text:
            _fail("flips-page", f"{needle!r} on the margins page", text[:1800])
    for leak in ("Traceback", "None"):
        if leak in text:
            _fail("flips-page", f"no {leak!r} on the page", "the page leaked it")
    _, again = _screen_response(ctx, "/flips", plan_fixture.visitor_query())
    if again != text:
        _fail("flips-page", "a byte-identical second render", "the page changed")
    # The screen reads the auction cache, never either wow-site database.
    missing = ctx.fixture / "no-such-read-model.db"
    status, trade = _screen_response(ctx, "/flips", plan_fixture.visitor_query(),
                                     read_db=missing)
    if status != 200:
        _fail("flips-page", "200 with neither wow-site database",
              f"{status} {trade[:300]}")
    if missing.exists():
        _fail("flips-page", "a missing database stays missing",
              "the margins route created it")


def case_flips_refusals(ctx):
    """A refusal is the engine's code on a 409, never an unpriced table."""
    cases = (
        ("no character", plan_fixture.visitor_query(character=None),
         "settings_incomplete"),
        ("a profession outside the vocabulary",
         plan_fixture.visitor_query(professions="Basketweaving"),
         "unknown_profession"),
        ("a budget that is not a number of gold",
         plan_fixture.visitor_query(budget_g="lots"), "settings_shape"),
    )
    for label, query, code in cases:
        status, text = _screen_response(ctx, "/flips", query)
        if status != 409:
            _fail("flips-refusals", f"409 for {label}", f"{status} {text[:400]}")
        if f'data-refusal="{code}"' not in text:
            _fail("flips-refusals", f"{code} rendered for {label}", text[:800])
        if "<table" in text:
            _fail("flips-refusals", f"no priced table for {label}",
                  "a refused request rendered margins")


def _market_without(ctx, script_name):
    """The canary market with one engine left out of the dispatch directory.

    The server runs each screen as a script in one directory, so a directory
    that lacks one script is that engine failing while the other still answers.
    The links are symlinks, so the fixture tree is not copied per case.
    """
    auction = _screen_auction(ctx)
    root = tempfile.mkdtemp(prefix="market-scripts-")
    for entry in sorted(Path(auction.scripts).iterdir()):
        if entry.name == script_name:
            continue
        os.symlink(entry, Path(root) / entry.name)
    return auction._replace(scripts=Path(root)), root


def case_flip_scan_page(ctx):
    """/flip-scan draws the ranked matches and the floor that produced them."""
    status, text = _screen_response(ctx, "/flip-scan")
    if status != 200:
        _fail("flip-scan-page", "200 for the canary book", f"{status} {text[:600]}")
    for needle in ("Flip scan", "Underpriced listings (1)", "Flask",
                   "at least 5 live listings", "60% of the median",
                   "1g left after the", "10 minutes old",
                   "20261203T000000Z", "0.00x", "46g 48s 99c",
                   "One market, one book"):
        if needle not in text:
            _fail("flip-scan-page", f"{needle!r} on the scan page", text[:1800])
    # One URL answers both sections from one snapshot: the vendor half is drawn
    # under the flip half, and the page says which snapshot both read.
    for needle in ("Vendor watch", "Canary Widget", "600x",
                   "One snapshot for this page: auction snapshot "
                   "20261203T000000Z"):
        if needle not in text:
            _fail("flip-scan-page", f"the composed page draws {needle!r}",
                  text[:1800])
    # `/vendor-watch` is an alias, not a second page: the two URLs draw the same
    # sections from the same snapshot, and each page's construction link names
    # the URL the visitor is on (the surface table keys a link per route).
    alias_status, alias = _screen_response(ctx, "/vendor-watch")

    def _without_receipt_href(body):
        return re.sub(r'href="/prove\?page=[^"]*"', 'href="/prove"', body)

    if alias_status != 200 or _without_receipt_href(alias) != _without_receipt_href(text):
        _fail("flip-scan-page", "the alias answers the same page",
              f"{alias_status}, {_first_difference(alias, text)}")
    if 'page=%2Fvendor-watch&amp;claim=how-made' not in alias:
        _fail("flip-scan-page", "the alias's receipt names /vendor-watch",
              alias[-600:])
    if 'page=%2Fflip-scan&amp;claim=how-made' not in text:
        _fail("flip-scan-page", "the canonical page's receipt names /flip-scan",
              text[-600:])
    # The data chip in the footer is the page's own freshness claim, and it
    # reads the same block the notice above the table reads: "when read" is
    # `_auction_detail`'s wording and appears nowhere else, so a footer that
    # says "snapshot time unrecorded" over a body that quotes the stamp is red.
    if "when read" not in text or "snapshot time unrecorded" in text:
        _fail("flip-scan-page", "the footer carries the snapshot stamp it was read at",
              text[-1200:])
    for leak in ("Traceback", "None"):
        if leak in text:
            _fail("flip-scan-page", f"no {leak!r} on the page", "the page leaked it")
    # An honest empty screen: the pinned snapshot has no dislocation, and the
    # page says the filter found nothing rather than claiming none exists.
    status, empty = _screen_response(ctx, "/flip-scan", auction=ctx.auction)
    if status != 200:
        _fail("flip-scan-page", "200 for a book with no match", f"{status} {empty[:400]}")
    if "No item clears that floor" not in empty:
        _fail("flip-scan-page", "an empty screen says so", empty[:1200])
    missing = ctx.fixture / "no-such-read-model.db"
    status, trade = _screen_response(ctx, "/flip-scan", read_db=missing)
    if status != 200:
        _fail("flip-scan-page", "200 with neither wow-site database",
              f"{status} {trade[:300]}")


def case_vendor_watch_page(ctx):
    """/vendor-watch draws the flips, the vendor source and its own age."""
    status, text = _screen_response(ctx, "/vendor-watch")
    if status != 200:
        _fail("vendor-watch-page", "200 for the canary market",
              f"{status} {text[:600]}")
    for needle in ("Vendor watch", "Canary Widget", "10s",
                   "55g 70s", "600x", "Canary Vendor", "Canary Vale",
                   "Vendor prices: a canary vendor price file, observed "
                   "2026-12-03T00:00:00Z (10m old)",
                   "10 minutes old", "One market, one book"):
        if needle not in text:
            _fail("vendor-watch-page", f"{needle!r} on the vendor page",
                  text[:1800])
    for leak in ("Traceback", "None"):
        if leak in text:
            _fail("vendor-watch-page", f"no {leak!r} on the page",
                  "the page leaked it")
    # The page names the bound it actually applied, read from the document the
    # engine just printed — a literal here would rot the moment the constant moves.
    doc = _screen_document(ctx, ctx.server.VENDOR_SCRIPT)
    bound = (doc.get("limits") or {}).get("max_age_minutes")
    if bound is None or f"{bound} minutes" not in text:
        _fail("vendor-watch-page", "the page names the bound it applied",
              f"bound={bound!r} {text[:600]}")
    # A book with no vendor flip is a notice, not an invented row.
    status, empty = _screen_response(ctx, "/vendor-watch", auction=ctx.auction)
    if status != 200:
        _fail("vendor-watch-page", "200 for a book with no flip",
              f"{status} {empty[:400]}")
    if "No vendor item clears that floor" not in empty:
        _fail("vendor-watch-page", "an empty watch says so", empty[:1200])
    # One section refusing by name leaves the other drawn. The vendor file
    # dates nothing, so the vendor watch refuses `vendor_undated`; the flip
    # scan never reads that file, so its table is still on the page.
    undated = {"schema": "wow-auction-vendor-prices/1", "items": {"8": 1000}}
    status, refused = _screen_response(
        ctx, "/vendor-watch",
        auction=plan_fixture.build(ctx.server, listings=SCREEN_LISTINGS,
                                   vendor=undated))
    if status != 200 or 'data-refusal="vendor_undated"' not in refused:
        _fail("vendor-watch-page", "200 with vendor_undated named in place",
              f"{status} {refused[:600]}")
    for needle, wanted, why in (
            ("Refused: vendor_undated.", True,
             "the refusal names its code in the vendor section"),
            ('data-section="/vendor-watch"', True,
             "the vendor refusal carries the route it answers"),
            ("Underpriced listings (1)", True,
             "the flip section still draws its match"),
            ("Vendor flips (", False,
             "no vendor table under a refusal")):
        if (needle in refused) != wanted:
            _fail("vendor-watch-page", why, refused[:1200])
    # The other direction: the flip engine missing from the dispatch directory
    # is that section's failure, and the vendor half still answers.
    auction, root = _market_without(ctx, ctx.server.FLIP_SCAN_SCRIPT)
    try:
        status, absent = _screen_response(ctx, "/flip-scan", auction=auction)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    if status != 200:
        _fail("vendor-watch-page", "200 with the flip engine unavailable",
              f"{status} {absent[:600]}")
    for needle in ("The flip scanner could not read this book.",
                   "Vendor flips (", "Canary Widget"):
        if needle not in absent:
            _fail("vendor-watch-page",
                  f"the other section answers while the flip engine is gone: "
                  f"{needle!r}", absent[:1600])
    if "Underpriced listings (" in absent:
        _fail("vendor-watch-page", "no flip table from an engine that failed",
              absent[:1200])
    # Both refuse: the page is the 409 the ruling keeps, with both codes named.
    status, both = _screen_response(
        ctx, "/flip-scan", auction=plan_fixture.build(ctx.server, cache=False))
    if status != 409:
        _fail("vendor-watch-page", "409 when both sections refuse",
              f"{status} {both[:600]}")
    for needle in ('data-section="/flip-scan"', 'data-section="/vendor-watch"'):
        if needle not in both:
            _fail("vendor-watch-page", f"{needle!r} on a page both refused",
                  both[:1200])
    if both.count("Refused:") != 2:
        _fail("vendor-watch-page",
              "both refusals are sentences a reader can read",
              both[:1200])


def _document_blocks_text(blocks):
    """A block list as the words a reader would get, for a phrase assertion."""
    return json.dumps(blocks, ensure_ascii=False)


# One field name the phrase lookup is exercised on, and the phrase each code
# must own. The site's table is compared with the engine's on every run.
ABSENT_CASE_FIELD = "measurement"
ABSENT_CASE_PHRASES = {
    "not_computed": "not computed for this document",
    "no_data": "not recorded in this build",
    "not_applicable": "not applicable to this request",
}


def _absent_engine():
    """The engine's own absence module, as the contract's one owner."""
    scripts = str(ROOT / "wow-auction" / "router" / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    import absent  # noqa: E402  (the module's own vocabulary)
    return absent


def _screen_document(ctx, script):
    """The document an engine mode prints, straight from its own CLI.

    `market_argv` carries the canary settings and the pinned instant; the three
    screens beyond the plan have no `--out`, so the call asks for no file.
    """
    auction = _screen_auction(ctx)
    argv = ctx.server.market_argv(auction)
    completed = ctx.server.auction_call(script, argv, auction, out=False)
    if completed.returncode != 0:
        _fail("absence-phrases", f"{script} exits 0 on the canary market",
              f"{completed.returncode} {completed.stdout[-300:]}"
              f" {completed.stderr[-300:]}")
    return json.loads(completed.stdout)


def case_absence_phrases(ctx):
    """An absent measurement is a phrase, never a plausible number.

    Each of the four auction screens and the timeline is handed the engine's
    own document with one watched field left null the way a producer emits it
    when its source is absent. The page must print the phrase the reason code
    owns — never "0 recipes", "learn needed", "0%", "25 minutes" or the build id
    in the version slot — and the site's phrase table must be the engine's
    closed set, which is what makes the renderer a lookup rather than a default.
    """
    absent = _absent_engine()
    if dict(ctx.view.ABSENT_TEXT) != dict(absent.REASONS):
        _fail("absence-phrases", "the site's phrases are the engine's set",
              f"site {sorted(ctx.view.ABSENT_TEXT)} / engine "
              f"{sorted(absent.REASONS)}")
    for code, phrase in ABSENT_CASE_PHRASES.items():
        probe = {"nulls": {ABSENT_CASE_FIELD: code}}
        probe[ABSENT_CASE_FIELD] = None
        if ctx.view._absent(probe, ABSENT_CASE_FIELD) != phrase:
            _fail("absence-phrases", f"{code!r} renders {phrase!r}",
                  ctx.view._absent(probe, ABSENT_CASE_FIELD))

    # /plan: a recipe count the document never computed.
    plan = plan_fixture.document(ctx.server, ctx.auction)
    if plan.get("schema") != ctx.server.PLAN_SCHEMA:
        _fail("absence-phrases", "the plan document on the canary market",
              str(plan)[:400])
    probe = json.loads(json.dumps(plan))
    absent.null(probe["recipe_index"], "scoped_recipes", "no_data")
    text = _document_blocks_text(ctx.view.auction_plan_page(probe))
    if "recipes in scope: not recorded in this build" not in text:
        _fail("absence-phrases", "the plan names the absent recipe count",
              text[:1200])
    if "0 recipes" in text:
        _fail("absence-phrases", "no '0 recipes' for a missing count", "the "
              "page asserted a measurement it does not have")

    # /flips: a known flag the document never measured.
    flips = plan_fixture.document(ctx.server, ctx.auction,
                                  script=ctx.server.FLIPS_SCRIPT)
    if not flips.get("rows"):
        _fail("absence-phrases", "the flips document carries rows",
              str(flips)[:400])
    probe = json.loads(json.dumps(flips))
    absent.null(probe["known_source"], "known_recipes", "no_data")
    for row in probe["rows"]:
        absent.null(row, "known", "no_data")
    for block in probe["stats"].values():
        absent.null(block, "known", "no_data")
        absent.null(block, "unknown", "no_data")
    text = _document_blocks_text(ctx.view.auction_flips_page(probe))
    for needle in ("not recorded in this build", "known recipes: not recorded"):
        if needle not in text:
            _fail("absence-phrases", f"{needle!r} on the margins page",
                  text[:1200])
    if "learn needed" in text:
        _fail("absence-phrases", "no 'learn needed' for a missing known flag",
              "the page turned an absence into an instruction")

    # /flip-scan and /vendor-watch: a floor the document does not carry.
    scan = _screen_document(ctx, ctx.server.FLIP_SCAN_SCRIPT)
    probe = json.loads(json.dumps(scan))
    for name in ("min_listings", "max_ratio", "min_net_copper"):
        absent.null(probe["floor"], name, "not_computed")
    text = _document_blocks_text(ctx.view.auction_flip_scan_page(probe))
    if ("cheapest-listing ceiling is not computed for this document"
            not in text):
        _fail("absence-phrases", "the scan names its missing floor", text[:1200])
    if "no more than 0%" in text:
        _fail("absence-phrases", "no '0%' for a missing ratio",
              "a ratio nobody measured")

    vendor = _screen_document(ctx, ctx.server.VENDOR_SCRIPT)
    probe = json.loads(json.dumps(vendor))
    for name in ("min_net", "min_ratio", "max_age_minutes"):
        absent.null(probe["limits"], name, "not_computed")
    text = _document_blocks_text(ctx.view.auction_vendor_watch_page(probe))
    if "the book-age bound is not computed for this document" not in text:
        _fail("absence-phrases", "the watch names its missing floor", text[:1200])
    if __import__("re").search(r"older than \d+ minutes", text):
        _fail("absence-phrases", "no '<N> minutes' for a missing age bound",
              "an age nobody measured")

    # /timeline: a build id is not a version.
    path = (ROOT / "wow-timeline" / "data" / "timeline.json")
    document = json.loads(path.read_text(encoding="utf-8"))
    probe = json.loads(json.dumps(document))
    target = probe["builds"][-1]
    build = dict(target)
    target.pop("version", None)
    blocks = ctx.view.timeline_page(probe)
    spine = next((block for block in blocks if block.get("kind") == "timeline"),
                 {})
    node = next((item for item in spine.get("nodes") or []
                 if item.get("build") == build["build"]), None)
    if node is None:
        _fail("absence-phrases", "the timeline keeps its build node", "missing")
    if node.get("version") is not None or (
            node.get("nulls") or {}).get("version") != "no_data":
        _fail("absence-phrases", "the version slot is null with no_data",
              json.dumps({k: node.get(k) for k in ("version", "nulls")}))
    if "not recorded in this build" not in (node.get("when") or ""):
        _fail("absence-phrases", "the node's when line names the absence",
              str(node.get("when")))
    if node.get("headline") == build["build"]:
        _fail("absence-phrases", "the build id is not printed as the version",
              str(node.get("headline")))


def case_professions_page(ctx):
    """/professions answers the gold half and refuses the ranking on that page.

    Two profession selections come from the fixture — the pair the canary market
    prices, and one of the two on its own — and a "best" line through `/ask`
    must land on the same page, refusal prose above the gold table, rather than
    on a menu.
    """
    status, text = _screen_response(ctx, "/professions", auction=ctx.auction)
    if status != 200:
        _fail("professions-page", "200 for the canary book",
              f"{status} {text[:600]}")
    for needle in ("Which professions pay", "What this page refuses to rank",
                   "not a tier list", "levelling speed, raid utility and PvP value",
                   "the output book holds at least 2 crafts",
                   "Professions that clear this book (2)",
                   "Tailoring", "Alchemy", "Canary Flask", "Canary Potion",
                   "23s 90c", "11s 39c", "10 minutes old",
                   "20261203T000000Z", "wow-auction-professions/1",
                   "One market, one book"):
        if needle not in text:
            _fail("professions-page", f"{needle!r} on the professions page",
                  text[:1800])
    if "when read" not in text or "snapshot time unrecorded" in text:
        _fail("professions-page", "the footer carries the snapshot stamp it was read at",
              text[-1200:])
    for leak in ("Traceback", "None"):
        if leak in text:
            _fail("professions-page", f"no {leak!r} on the page",
                  "the page leaked it")
    # The refusal is on the answer page and above the gold table: a visitor who
    # asked for a ranking reads what is measured before reading a number.
    if text.find("not a tier list") > text.find("Professions that clear this book"):
        _fail("professions-page", "the refusal above the gold table",
              "the table came first")
    _, again = _screen_response(ctx, "/professions", auction=ctx.auction)
    if again != text:
        _fail("professions-page", "a byte-identical second render",
              "the page changed")
    # Two profession selections: the fixture's pair, then one of the pair alone.
    status, pair = _screen_response(ctx, "/professions",
                                    {"professions": ["Alchemy,Tailoring"]}, auction=ctx.auction)
    if status != 200 or "Alchemy" not in pair or "Tailoring" not in pair:
        _fail("professions-page", "200 for the pair Alchemy,Tailoring",
              f"{status} {pair[:400]}")
    status, single = _screen_response(ctx, "/professions",
                                      {"professions": ["Tailoring"]}, auction=ctx.auction)
    if status != 200 or "Tailoring" not in single or "Alchemy" in single:
        _fail("professions-page", "a named profession narrows the screen",
              f"{status} {single[:400]}")
    # A profession the recipe index does not carry is the engine's named
    # refusal, never an empty table that reads as "no gold there".
    status, refused = _screen_response(ctx, "/professions",
                                       {"professions": ["Mining"]}, auction=ctx.auction)
    if status != 409 or 'data-refusal="profession_not_indexed"' not in refused:
        _fail("professions-page", "409 profession_not_indexed for a miss",
              f"{status} {refused[:600]}")
    if "<table" in refused:
        _fail("professions-page", "no table for a refused screen",
              "a refused request ranked professions")
    # The "best" question: the page, not the menu. This is the whole point of
    # the card — a visitor asking for a tier list learns what can be measured.
    status, body, drawn = _captured(
        ctx, "/ask", {"q": ["best professions in wow forever"]})
    asked = body.decode("utf-8")
    if status != 200 or [entry["schema"] for entry in drawn] != [
            "wow-auction-professions/1"]:
        _fail("professions-page", "a 'best' question draws the professions page",
              f"{status} {[entry['schema'] for entry in drawn]}")
    for needle in ("not a tier list", "Professions that clear this book (2)"):
        if needle not in asked:
            _fail("professions-page", f"{needle!r} on the 'best' page",
                  asked[:1200])


def case_screens_readonly(ctx):
    """Each screen's machine mode writes no file and the dispatch is a list."""
    auction = _screen_auction(ctx)
    for script in (ctx.server.FLIPS_SCRIPT, ctx.server.FLIP_SCAN_SCRIPT,
                   ctx.server.VENDOR_SCRIPT, ctx.server.PROFESSIONS_SCRIPT):
        command = ctx.server.auction_command(script, [], auction, out=False)
        if not isinstance(command, list) or not all(isinstance(p, str)
                                                    for p in command):
            _fail("screens-readonly", "argv as a list of strings", repr(command))
        if "--json" not in command:
            _fail("screens-readonly", f"{script} dispatched in its document mode",
                  command)
        if "--out" in command:
            _fail("screens-readonly",
                  f"no --out for {script}: its machine mode writes no file",
                  command)
    root = Path((auction.env or {}).get("NOTTHOTT_HOME") or ctx.fixture)
    before = _tree_digest(root)
    _screen_response(ctx, "/flips", plan_fixture.visitor_query(), auction)
    _screen_response(ctx, "/flip-scan", auction=auction)
    _screen_response(ctx, "/vendor-watch", auction=auction)
    _screen_response(ctx, "/professions", auction=auction)
    after = _tree_digest(root)
    if before != after:
        changed = sorted(set(before) ^ set(after)) or [
            name for name in before if before[name] != after.get(name)]
        _fail("screens-readonly", "the data root unchanged across requests",
              f"changed: {changed[:4]}")


def case_quest_detail(ctx):
    """A quest page states objectives, rewards, the gains it pays, the items it
    asks for, and the chain, and names what it cannot know instead of inventing
    it."""
    status, _, body, _ = ctx.server.respond(f"/quest/{GOLDEN_ITEM}", {},
                                            ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("quest-detail", "200 for the fixture quest",
              f"{status} {text[:300]}")
    for needle in ("The Ardent Errand", "Objectives (2)", "Ardent Custodian",
                   "Tough Jerky", "Rewards (1)", "Wicked Chain Bracers",
                   "Repeatable", "Gains", "Experience", "3,450",
                   "Reputation", "+250 with Ratchet",
                   "Requirements (1)", "Quest item", "Chain",
                   "Rise, Thunderfury!"):
        if needle not in text:
            _fail("quest-detail", f"{needle!r} on the page", text[:1200])
    # The gains block is the columns, not a fixture ornament: `r_quest_detail`
    # carries `xp` and `reputation` and the page reads both. A gain the merge
    # did not record is named, never drawn as a zero. Only a copy is blanked, so
    # the committed fixture and every other page keep their bytes.
    with tempfile.TemporaryDirectory(prefix="quest-gains-") as tmp:
        bare_db = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, bare_db)
        connection = sqlite3.connect(str(bare_db))
        try:
            connection.execute(
                "UPDATE r_quest_detail SET xp = NULL, reputation = '[]' "
                "WHERE quest_id = ?", (GOLDEN_ITEM,))
            connection.commit()
        finally:
            connection.close()
        bare_status, _, bare_body, _ = ctx.server.respond(
            f"/quest/{GOLDEN_ITEM}", {}, bare_db, bare_db)
        bare = bare_body.decode("utf-8")
        if bare_status != 200:
            _fail("quest-detail", "200 with no gains recorded", str(bare_status))
        if "This quest records no experience and no reputation change." not in bare:
            _fail("quest-detail", "an absent gain is named, not omitted",
                  bare[:1200])
        for row in ("<td>Experience</td>", "<td>Reputation</td>"):
            if row in bare:
                _fail("quest-detail", "no gains row for an absent gain",
                      f"{row} was drawn")
        if "0 experience" in bare:
            _fail("quest-detail", "an absent gain is never a zero", bare[:800])
    if 'href="/item/868"' not in text:
        _fail("quest-detail", "an item link on the objective",
              "no /item/868 href")
    # Scoped to the objectives table: the quest-items block above it also names
    # a fixtured item, and an unscoped find() would compare across sections.
    objectives_at = text.find("Objectives (2)")
    if (objectives_at < 0
            or text.find("Ardent Custodian", objectives_at)
            > text.find("Tough Jerky", objectives_at)):
        _fail("quest-detail", "objectives in stored order",
              "the fixture order was not kept")
    if "turn-in fee in money is not recorded" not in text:
        _fail("quest-detail", "the money absence is named", text[-900:])

    # The client's own quest record is a second source, not a fixture ornament.
    # `r_quest_detail` carries description, completion_text, flags,
    # provided_items and stale, and each block below is proved by blanking that
    # column in a copy and requiring the block to go with it.
    for needle in ("Quick Facts", "Not sharable",
                   "red at 38, orange at 39, yellow at 41, green at 46, "
                   "gray at 53",
                   "<h2>Description</h2>",
                   "Brontus has chewed his way through the Barrens",
                   "<h2>Completion</h2>",
                   "Hand the jerky over before the kodo smell it.",
                   "Quest items (1)", "(Provided)",
                   "Bring the jerkies to Brontus, three of them."):
        if needle not in text:
            _fail("quest-detail", f"{needle!r} on the page", text[:1600])

    with tempfile.TemporaryDirectory(prefix="quest-client-") as tmp:
        def mutated(name, detail_sql=None, quest_sql=None):
            """A fixture copy with one column changed; the fixture keeps its bytes."""
            path = Path(tmp) / f"{name}.db"
            shutil.copyfile(ctx.read_db, path)
            connection = sqlite3.connect(str(path))
            try:
                if detail_sql:
                    connection.execute("UPDATE r_quest_detail SET " + detail_sql +
                                       " WHERE quest_id = ?", (GOLDEN_ITEM,))
                if quest_sql:
                    connection.execute("UPDATE r_quests SET " + quest_sql +
                                       " WHERE id = ?", (GOLDEN_ITEM,))
                connection.commit()
            finally:
                connection.close()
            status, _, body, _ = ctx.server.respond(f"/quest/{GOLDEN_ITEM}", {},
                                                    path, path)
            if status != 200:
                _fail("quest-detail", f"200 with {name} changed", str(status))
            return body.decode("utf-8")

        bare = mutated("no-prose", "description = NULL, completion_text = NULL")
        for heading in ("<h2>Description</h2>", "<h2>Completion</h2>"):
            if heading in bare:
                _fail("quest-detail", "no prose block without its column", heading)
        if ("Brontus has chewed his way through the Barrens" in bare
                or "Hand the jerky over before the kodo smell it." in bare):
            _fail("quest-detail", "the prose is the columns, not a fixture",
                  bare[:900])

        bare = mutated("no-items", "provided_items = '[]'")
        if "<h2>Quest items (1)</h2>" in bare or "(Provided)" in bare:
            _fail("quest-detail", "no provided item without its column",
                  bare[:900])

        bare = mutated("sharable", "flags = 8")
        if "Not sharable" in bare or "<td>Sharable</td>" not in bare:
            _fail("quest-detail", "the sharable row is the flags bit", bare[:900])

        bare = mutated("no-flags", "flags = NULL")
        if "<td>Sharable</td>" in bare or "<td>Not sharable</td>" in bare:
            _fail("quest-detail", "no sharable row without flags", bare[:900])
        if "<h2>Quick Facts</h2>" not in bare:
            _fail("quest-detail", "the level bands outlive the flag", bare[:900])

        bare = mutated("level", quest_sql="quest_level = 50")
        if ("red at 38, orange at 46, yellow at 48, green at 53, gray at 61"
                not in bare):
            _fail("quest-detail", "the bands follow the quest level", bare[:1200])

        bare = mutated("no-stale", "stale = NULL")
        if "Bring the jerkies to Brontus" in bare:
            _fail("quest-detail", "the stale wording is the column", bare[:1200])

    status, _, absent_body, _ = ctx.server.respond("/quest/7787", {},
                                                   ctx.read_db, ctx.read_db)
    absent = absent_body.decode("utf-8")
    if status != 200 or "no record for this quest" not in absent:
        _fail("quest-detail", "a quest with no client record says so",
              f"{status} {absent[:600]}")
    if "<td>Sharable</td>" in absent:
        _fail("quest-detail", "a sharable row is never invented", absent[:600])
    missing, _, missing_body, _ = ctx.server.respond("/quest/999999", {},
                                                     ctx.read_db, ctx.read_db)
    if missing != 404 or b"No quest" not in missing_body:
        _fail("quest-detail", "404 'No quest' for an unknown id",
              f"{missing} {missing_body[:160]!r}")


def case_quest_zone_membership(ctx):
    """A value drawn under the label Zone is a zone of this build.

    `r_quests.zone` is a QuestSort: the area a quest happens in for 3,260 of
    4,243 live quests, and a category ("Legendary", "Warlock", "Seasonal") for
    983. The page drew that word where it draws a place — the quest header and
    the item page's "Rewarded by" Zone column — so "Legendary" read as a where.
    The test is membership in `r_zones`, the map tables' own area list, and it
    is asked in both directions: every value under a Zone heading is a member,
    and a value that is not a member is drawn under its own label.

    The page set is the fixture's: quest 7787 (a QuestSort with a real place in
    `end_where`), quest 868 (a QuestSort that is an area), and the items and
    creatures their rows name.
    """
    conn = ctx.search.connect(ctx.read_db)
    try:
        zones = {row[0] for row in conn.execute("SELECT name FROM r_zones")}
    finally:
        conn.close()
    if not zones:
        _fail("quest-zone-membership", "a zone list in r_zones", "empty")

    def page(path):
        status, _, body, _ = ctx.server.respond(path, {}, ctx.read_db, ctx.read_db)
        if status != 200:
            _fail("quest-zone-membership", f"200 for {path}",
                  f"{status} {body[:200]!r}")
        return body.decode("utf-8")

    def zone_columns(text):
        """Every cell in every table that carries a Zone column."""
        found = []
        for table in re.findall(r"<table.*?</table>", text, re.S):
            heads = [unescape(re.sub(r"<[^>]+>", "", head)).strip()
                     for head in re.findall(r"<th>(.*?)</th>", table, re.S)]
            if "Zone" not in heads:
                continue
            index = heads.index("Zone")
            cells = []
            for row in re.findall(r"<tr>(.*?)</tr>", table, re.S)[1:]:
                values = [unescape(re.sub(r"<[^>]+>", "", cell)).strip()
                          for cell in re.findall(r"<td>(.*?)</td>", row, re.S)]
                if len(values) > index:
                    cells.append(values[index])
            found.append(cells)
        return found

    for path in ("/item/19019", "/item/868", "/item/117", "/item/4242",
                 "/npc/5827", "/quest/868"):
        text = page(path)
        for cells in zone_columns(text):
            for value in cells:
                if value and value not in zones:
                    _fail("quest-zone-membership",
                          f"every value under a Zone heading on {path} is a "
                          "zone of this build", f"{value!r} is not")

    # The quest header: the place, and a sort word only under its own label.
    def subhead(path):
        text = page(path)
        found = re.search(r'<p class="page-subhead">(.*?)</p>', text, re.S)
        if found is None:
            _fail("quest-zone-membership", f"a subhead on {path}", text[:600])
        return unescape(re.sub(r"<[^>]+>", "", found.group(1))).strip()

    line = subhead("/quest/7787")
    if "Silithus" not in line:
        _fail("quest-zone-membership", "the quest header names its place", line)
    if "Category: Legendary" not in line:
        _fail("quest-zone-membership", "the sort word keeps its own label", line)
    if "Legendary" in line.replace("Category: Legendary", ""):
        _fail("quest-zone-membership", "no bare category word in the header",
              line)
    area = subhead("/quest/868")
    if "The Barrens" not in area or "Category:" in area:
        _fail("quest-zone-membership",
              "an area QuestSort is a place, not a category", area)
    # The item page's reward row: one reward is a sentence, and the sort word
    # is kept apart from the place there, never drawn as a Zone.
    reward = page("/item/19019")
    if "<h2>Rewarded by</h2>" not in reward:
        _fail("quest-zone-membership", "a 'Rewarded by' sentence on item 19019",
              reward[:900])
    if "<th>Zone</th><th>Category</th>" in reward:
        _fail("quest-zone-membership", "no one-row reward table", reward[:900])
    for fragment in ("Rise, Thunderfury!", "Silithus", "Legendary"):
        if fragment not in reward:
            _fail("quest-zone-membership",
                  f"{fragment!r} in the reward sentence", reward[:1200])
    if "Quest: Rise, Thunderfury! (lvl 60, Legendary, Both;" in reward:
        _fail("quest-zone-membership",
              "structured quest sources replace the malformed KB summary",
              reward[:1200])


def case_npc_page(ctx):
    """A creature page: identity, loot, stock, quests, and its honest absences.

    Brontus carries three drops and one quest that both starts and ends with
    him; Archibald Kava carries vendor stock and nothing else. Those two are
    the page in both directions: a section with rows, and a section that names
    its absence instead of drawing an empty table. An unknown id and a
    non-numeric id are 404s that say which NPC is missing. The world-drop
    fixture is built in memory, because the committed read model must not gain
    a row just to prove the guard: `source_id = 0` is never a creature's loot.
    """
    status, _, body, _ = ctx.server.respond("/npc/5827", {}, ctx.read_db,
                                            ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("npc-page", "200 for the fixture creature", f"{status} {text[:300]}")
    _comments_section(text, "npc-page")
    for needle in ("Brontus", "Rare Elite", "Drops (3)", "Quests (1)",
                   "The Ardent Errand", "Starts and ends",
                   "No vendor stock is recorded for this NPC."):
        if needle not in text:
            _fail("npc-page", f"{needle!r} on the creature page", text[:1600])
    if 'href="/item/868"' not in text or 'href="/quest/868"' not in text:
        _fail("npc-page", "the drop and quest link to their own pages",
              "a /item/868 or /quest/868 href is missing")
    if "World drop" in text or "Dropped by" in text or "Sold by" in text:
        _fail("npc-page", "loot read in the creature's direction only",
              "the page carries a source table or a synthesized world drop")
    status, _, body, _ = ctx.server.respond("/npc/2113", {}, ctx.read_db,
                                            ctx.read_db)
    text = body.decode("utf-8")
    if status != 200 or "Archibald Kava" not in text:
        _fail("npc-page", "200 for the vendor fixture", f"{status} {text[:300]}")
    for needle in ("No drops recorded for this NPC.", "Vendor stock (2)",
                   "No quests are recorded for this NPC."):
        if needle not in text:
            _fail("npc-page", f"{needle!r} on the vendor page", text[:1600])
    if "Drops (" in text:
        _fail("npc-page", "no empty drop table on a creature without loot",
              "Drops ( heading drawn")
    status, _, body, _ = ctx.server.respond("/npc/999999", {}, ctx.read_db,
                                            ctx.read_db)
    if status != 404 or b"No NPC 999999" not in body:
        _fail("npc-page", "404 'No NPC 999999' for an unknown id",
              f"{status} {body[:200]!r}")
    status, _, body, _ = ctx.server.respond("/npc/brontus", {}, ctx.read_db,
                                            ctx.read_db)
    if status != 404:
        _fail("npc-page", "404 for a non-numeric id", str(status))
    # The join is a whole-cell name match, not a substring.
    if not ctx.search._names_include("Alpha, Brontus", "Brontus"):
        _fail("npc-page", "a merged giver list matches its member",
              "_names_include said no")
    if ctx.search._names_include("Brontus's Pet", "Brontus"):
        _fail("npc-page", "a longer name is not the same giver",
              "_names_include matched a substring")
    # `source_id = 0` is the world-drop band: it must never become loot.
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("CREATE TABLE item_sources (item_id INTEGER, kind TEXT, "
                     "source_id INTEGER, name TEXT, min_level INTEGER, "
                     "max_level INTEGER, zone TEXT, extra TEXT, chance REAL)")
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT, "
                     "quality INTEGER, item_level INTEGER, required_level INTEGER, "
                     "slot TEXT, buy_price_copper INTEGER)")
        conn.execute("INSERT INTO items VALUES (1, 'Real Drop', 2, 40, 30, "
                     "'Head', 0)")
        conn.execute("INSERT INTO items VALUES (2, 'World Drop', 1, 10, 1, "
                     "'Head', 0)")
        conn.execute("INSERT INTO item_sources VALUES (1, 'drop', 7, 'Brontus', "
                     "27, 27, 'The Barrens', 'rare elite', 5.0)")
        conn.execute("INSERT INTO item_sources VALUES (2, 'drop', 0, "
                     "'World drop', 20, 30, NULL, NULL, 1.0)")
        rows = ctx.search.npc_items(conn, 7, "drop")
    finally:
        conn.close()
    if [row["item_id"] for row in rows] != [1]:
        _fail("npc-page", "only the creature's own drop row",
              f"got item ids {[row['item_id'] for row in rows]}")


def case_set_page(ctx):
    """An item set: its pieces, its threshold rows, and every honest absence.

    Set 1 is the live row ("The Gladiator", six piece ids, four thresholds) and
    is the page in both directions: five pieces link with their quality class,
    the sixth exists in `items` with no name and is printed by id, and the
    bonuses are the rows `db2_item_set_spells` carries. Set 421 proves the
    profession line comes from the skill table, not from the id. Set 9001 has a
    piece and a spell the KB does not hold, set 9002 records neither pieces nor
    bonuses, an unknown id and a non-numeric one are 404s that say which set is
    absent, and an unreadable piece list is named instead of drawn empty.
    """
    status, _, body, _ = ctx.server.respond("/set/1", {}, ctx.read_db,
                                            ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("set-page", "200 for the fixture set", f"{status} {text[:300]}")
    _comments_section(text, "set-page")
    for needle in ("The Gladiator", "Item set 1", "Pieces (6)",
                   "Set bonuses (4)", "Savage Gladiator Helm",
                   'data-item-id="11729" class="q-rare item-link"',
                   'data-item-id="11726" class="q-epic item-link"',
                   "item 277117 — name not recorded in this build",
                   "Resist Fear 08", "1301126"):
        if needle not in text:
            _fail("set-page", f"{needle!r} on the set page", text[:1600])
    # A piece the KB cannot name is printed, never dropped and never linked:
    # a link promises a page the item route would 404. The name field is an
    # explicit unknown, never the word for an unnamed row.
    if "item 277117" not in text or 'href="/item/277117"' in text:
        _fail("set-page", "the piece with no recorded name printed by id, unlinked",
              text[text.find("Pieces ("):text.find("Set bonuses (")][:600])
    # The bonus rows are the recorded thresholds, in threshold order, and
    # nothing is derived: set 1 has 2, 3, 4 and 5, so a 6-piece row is invented.
    bonuses = text[text.find("Set bonuses ("):]
    marks = [bonuses.find(f"{n} pieces") for n in (2, 3, 4, 5)]
    if -1 in marks or marks != sorted(marks):
        _fail("set-page", "threshold rows in threshold order", str(marks))
    if "6 pieces" in bonuses:
        _fail("set-page", "no bonus beyond the recorded thresholds",
              "a 6-piece row was drawn")
    # The profession line joins the skill table; the id alone is not a name.
    status, _, body, _ = ctx.server.respond("/set/421", {}, ctx.read_db,
                                            ctx.read_db)
    text = body.decode("utf-8")
    if status != 200 or "Item set 421 · Tailoring 300" not in text:
        _fail("set-page", "set 421 names Tailoring 300",
              f"{status} {text[:400]}")
    # A piece and a spell the KB does not hold are both named as unknown.
    status, _, body, _ = ctx.server.respond("/set/9001", {}, ctx.read_db,
                                            ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("set-page", "200 for the test set", f"{status} {text[:300]}")
    for needle in ("item 999999 — not recorded in this build",
                   "Spell With No Row (no spell row in this database)"):
        if needle not in text:
            _fail("set-page", f"{needle!r} on the test set", text[:1600])
    # A set that records neither says so, twice, and draws no empty table.
    status, _, body, _ = ctx.server.respond("/set/9002", {}, ctx.read_db,
                                            ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("set-page", "200 for the empty set", f"{status} {text[:300]}")
    for needle in ("This set records no pieces.",
                   "No set bonus is recorded for this set."):
        if needle not in text:
            _fail("set-page", f"{needle!r} on the empty set", text[:1200])
    if "Pieces (" in text or "Set bonuses (" in text:
        _fail("set-page", "no empty table on a set with no rows",
              "a section heading was drawn")
    # An unreadable piece list is a named state, not an empty set.
    blocks = ctx.view.blocks("set-page", {
        "set": {"set_id": "9", "name": "Broken List", "required_skill": "0",
                "required_skill_rank": "0", "item_ids_json": "not json",
                "required_skill_name": None},
        "pieces": [], "pieces_status": "unreadable", "bonuses": [],
        "counts": {}, "built_at": ""})
    notices = [block["text"] for block in blocks if block.get("kind") == "notice"]
    if not any("not a readable JSON array" in text for text in notices):
        _fail("set-page", "an unreadable piece list is named", str(notices))
    # An unknown id is a 404 naming the set, with the search field as the way
    # on; a non-numeric id and the bare route are 404s too.
    status, _, body, _ = ctx.server.respond("/set/999999", {}, ctx.read_db,
                                            ctx.read_db)
    if status != 404 or b"No item set 999999" not in body:
        _fail("set-page", "404 'No item set 999999'", f"{status} {body[:200]!r}")
    status, _, body, _ = ctx.server.respond("/set/gladiator", {}, ctx.read_db,
                                            ctx.read_db)
    if status != 404:
        _fail("set-page", "404 for a non-numeric id", str(status))
    status, _, body, _ = ctx.server.respond("/set", {}, ctx.read_db,
                                            ctx.read_db)
    if status != 404:
        _fail("set-page", "404 for the bare route", str(status))


def case_set_golden(ctx):
    """The real set's page is frozen: a diff means the page changed."""
    _check_golden(ctx, "set-golden")


def case_spell_page(ctx):
    """A spell: its recorded facts, its effect rows and the sets that grant it.

    Spell 1022 is the live row "Blessing of Protection" and carries every fact
    the page can print; 9331 is named by two sets in the fixture and proves the
    grant table is the threshold rows in order; 3759's effect names item 4242,
    which `items` holds, so the cell links; 2657's names 2840, which it does
    not, so the cell prints the id instead; 6671 records no effect rows and
    says so instead of drawing an empty table. An unknown id and a non-numeric
    one are 404s that say which spell is absent, and a KB the server cannot open
    is the named unavailable page.

    The description is the client's template and the page fills only what its
    own rows answer: 1022's `$d` and `$25771d` are the two spells' durations,
    and its sentence says the figures were filled rather than scaled. 133 asks
    for a periodic total no row carries, so the page names that gap instead of
    printing `$o2`; 437739 is `$@spelldesc438170`, which the page draws as that
    spell's own sentence. `client-markup-in-prose` scans every page for what is
    left when a resolver forgets one.
    """
    status, content_type, body, _ = ctx.server.respond(
        f"/spell/{GOLDEN_SPELL}", {}, ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("spell-page", "200 for the fixture spell", f"{status} {text[:300]}")
    _comments_section(text, "spell-page")
    if content_type != "text/html; charset=utf-8":
        _fail("spell-page", "text/html; charset=utf-8", content_type)
    for needle in ("Blessing of Protection", "Spell 1022 · Rank 1",
                   "protected from all physical attacks for 6 s",
                   "Applies Forbearance for 60 s",
                   "fills it from rows it already draws",
                   "Recorded facts", "<td>Rank</td><td>Rank 1</td>",
                   "<td>Level band</td><td>10</td>",
                   "<td>Duration</td><td>6 s</td>",
                   "<td>Cooldown</td><td>300 s</td>",
                   "<td>Category</td><td>Invulnerability (Other)</td>",
                   "<td>Dispel type</td><td>Magic</td>",
                   "<td>Mechanic</td><td>invulnerable</td>",
                   "Effects (2)", "Effect type", "Base points"):
        if needle not in text:
            _fail("spell-page", f"{needle!r} on the spell page", text[:2000])
    # The effect rows are in effect-index order even though the fixture stores
    # 1 before 0, and a base-points cell the table marks 0 names the absence
    # rather than printing a bare code row (D4).
    first = text.find("<td>0</td><td>code 6 not recorded in this build</td>"
                      "<td>not recorded in this build</td>")
    second = text.find("<td>1</td><td>code 6 not recorded in this build</td>"
                       "<td>not recorded in this build</td>")
    if first == -1 or second == -1 or first > second:
        _fail("spell-page", "the effects in effect-index order", str((first, second)))
    # An effect that names an item the KB holds is the item page's own link.
    status, _, body, _ = ctx.server.respond(f"/spell/{SPELL_ITEM}", {},
                                            ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200 or "Ordering Test Charm" not in text:
        _fail("spell-page", "the item an effect names", f"{status} {text[:600]}")
    if 'href="/item/4242"' not in text or 'data-item-id="4242"' not in text:
        _fail("spell-page", "the named item links to /item/4242", text[:1200])
    # An item the KB cannot name is printed by id, never dropped, never linked.
    status, _, body, _ = ctx.server.respond(f"/spell/{SPELL_ITEM_MISSING}", {},
                                            ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200 or "item 2840 — not recorded in this build" not in text:
        _fail("spell-page", "an unnamed effect item printed by id", text[:1200])
    if 'href="/item/2840"' in text:
        _fail("spell-page", "no link to an item the KB lacks", "a link was drawn")
    # The sets that name the spell, in threshold order, linked when named.
    status, _, body, _ = ctx.server.respond(f"/spell/{SPELL_GRANTED}", {},
                                            ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("spell-page", "200 for the granted spell", str(status))
    for needle in ("Granted by item sets (2)", "The Gladiator", "Piece Test Set",
                   "3 pieces", "2 pieces", 'href="/set/1"'):
        if needle not in text:
            _fail("spell-page", f"{needle!r} in the grant table", text[:1200])
    grants = text[text.find("Granted by item sets"):]
    if not (-1 < grants.find("2 pieces") < grants.find("3 pieces")):
        _fail("spell-page", "the grant rows in threshold order", grants[:600])
    # A spell with no effect rows names the absence and draws no table.
    status, _, body, _ = ctx.server.respond(f"/spell/{SPELL_NO_EFFECTS}", {},
                                            ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("spell-page", "200 for the spell with no effects", str(status))
    if "This spell records no effects in this database." not in text:
        _fail("spell-page", "the empty effect state is named", text[:1200])
    if "Effects (" in text:
        _fail("spell-page", "no empty effect table", "a section heading was drawn")
    # An unknown id is a 404 naming the spell; non-numeric and the bare route
    # are 404s too.
    status, _, body, _ = ctx.server.respond("/spell/999999", {}, ctx.read_db,
                                            ctx.read_db)
    if status != 404 or b"No spell 999999" not in body:
        _fail("spell-page", "404 'No spell 999999'", f"{status} {body[:200]!r}")
    for path in ("/spell/abc", "/spell", "/spell/"):
        status, _, _, _ = ctx.server.respond(path, {}, ctx.read_db, ctx.read_db)
        if status != 404:
            _fail("spell-page", f"404 for {path!r}", str(status))
    # A KB the server cannot open is the named unavailable page, not a 404.
    missing_kb = ctx.read_db.with_name("no-such-kb.db")
    status, _, body, _ = ctx.server.respond(f"/spell/{GOLDEN_SPELL}", {},
                                            ctx.read_db, missing_kb)
    if status != 503 or b"Unavailable" not in body:
        _fail("spell-page", "503 when the KB cannot be read",
              f"{status} {body[:200]!r}")
    # A template with a construct no row answers prints the gap, not the markup.
    status, _, body, _ = ctx.server.respond("/spell/133", {}, ctx.read_db,
                                            ctx.read_db)
    fireball = body.decode("utf-8")
    if status != 200:
        _fail("spell-page", "200 for the template spell", str(status))
    if "total over its duration" not in fireball:
        _fail("spell-page", "Fireball's periodic total is named as a gap",
              fireball[:800])
    if "Hurls a fiery ball" in fireball:
        _fail("spell-page", "no half-filled sentence", "the template was drawn")
    # `$@spelldesc<id>` is the referenced spell's own sentence, said out loud.
    status, _, body, _ = ctx.server.respond("/spell/437739", {}, ctx.read_db,
                                            ctx.read_db)
    inline = body.decode("utf-8")
    if status != 200:
        _fail("spell-page", "200 for the description pointer", str(status))
    if "Balnazzar plunges the cathedral into darkness" not in inline:
        _fail("spell-page", "the pointed-at description is drawn", inline[:800])
    if "the description of the spell it points at" not in inline:
        _fail("spell-page", "the page says whose words these are", inline[:800])
    # /ask is the second door, not a second rendering: the matched line draws
    # the route's own document and blocks. The bytes differ only by the answer
    # region `/ask` announces above the page, which is the door's own chrome.
    asked = _captured(ctx, "/ask", {"q": [f"spell {GOLDEN_SPELL}"]})
    direct = _captured(ctx, f"/spell/{GOLDEN_SPELL}", {})
    if ([entry["schema"] for entry in asked[2]] != ["spell-page"]
            or asked[2][0]["blocks"] != direct[2][0]["blocks"]):
        _fail("spell-page", "/ask?q=spell 1022 draws the spell page's blocks",
              f"{[entry['schema'] for entry in asked[2]]}")


# The client's own template markup, in one pattern for every page. Two shapes:
# `$s1`/`$d`/`$25771d` (a letter after the `$`, optionally behind a spell id)
# and `$?`/`${`/`$@` (the conditional, arithmetic and description-pointer
# wrappers). A money figure (`$5`, `$1,000`) has no letter after the digits and
# is deliberately not matched. This is the one scan a new client string has to
# pass: the spell resolver is what fills them today, and
# `testing/mapping_gate.py` owns the quest half.
CLIENT_MARKUP = re.compile(r"\$(?:\{|\?|@|<|\d*[A-Za-z])")

# Every page the fixture answers, drawn through the real server. Entity pages
# that exist only on the live KB are not here — `--live` has its own probe —
# and a route this list does not name is a page the scan does not see.
CLIENT_MARKUP_PAGES = (
    ("/", ()), ("/search?q=thunder", ("q", "thunder")),
    ("/item/868", ()), ("/item/19019", ()),
    ("/item/868/tooltip", ()),
    ("/quest/868", ()), ("/npc/5827", ()), ("/set/1", ()),
    ("/spell/1022", ()), ("/spell/133", ()),
    ("/spell/437739", ()), ("/spell/9331", ()),
    # The card's own reproduce line, and the spell page's second door: `/ask`
    # re-enters the same route, so a door that re-rendered would leak here.
    ("/ask?q=spell%20133", ("q", "spell 133")),
    ("/character/ada-lovelace", ()), ("/timeline", ()),
    ("/gaps", ()), ("/roadmap", ()), ("/about", ()),
    ("/thanks", ()), ("/how", ()), ("/plan", ()),
)


def _visible_text(body):
    """The words a reader sees: tags dropped, entities resolved."""
    return unescape(re.sub(r"<[^>]+>", " ", body))


def case_client_markup(ctx):
    """No page prints the client's own template markup as prose.

    The spell page's description is a client template (`$s1`, `$o2`, `$d`) and
    used to be drawn as written; the quest page had a resolver and the spell
    page did not. This case is the scan that closes the class rather than the
    instance: every page the fixture serves is drawn through the real server,
    its text is stripped of tags, and any `$` + letter, `$?`, `${`, `$@` or `$<`
    left in it fails by page, token and context. A template with a construct no
    row answers must say so in words, which is why an empty page is not a pass:
    a page that draws nothing because it 500s is caught here too.
    """
    for label, query in CLIENT_MARKUP_PAGES:
        path = label.split("?", 1)[0]
        params = {query[0]: [query[1]]} if query else {}
        if path == "/plan":
            # `/plan` is the one page that reads the pinned market instead of
            # either database, and it refuses a request with no visitor.
            status, _, body, _ = ctx.server.respond(
                path, plan_fixture.visitor_query(), ctx.read_db, ctx.read_db,
                auction=ctx.auction)
        else:
            status, _, body, _ = ctx.server.respond(
                path, params, ctx.read_db, ctx.read_db, ctx.character_fixture)
        if status != 200:
            _fail("client-markup-in-prose", f"200 for {label}",
                  f"{status} {body[:200]!r}")
        text = _visible_text(body.decode("utf-8"))
        match = CLIENT_MARKUP.search(text)
        if match:
            start = max(0, match.start() - 60)
            _fail("client-markup-in-prose", f"no template markup on {label}",
                  f"{match.group(0)!r} in …{text[start:match.end() + 60]!r}",
                  _artifact(body))


def case_wowhead_upgrade(ctx):
    """t_131008be upgrade: every D1-D9 mechanism, on recorded cases.

    The first fix for this card shipped explicit unknowns; the re-torture
    found the classes behind them still shipping (a literal `X%` in a new
    spelling, a duplicate set with no link to its twin, a bare effect
    code, a damage line whose caveat lived in one client mode only, a
    vendor list with no stamp at its head). Each mechanism is proved here
    on the recorded live rows that exposed it (items 117/159/724/14557/
    11815/19019/273112, sets 209/2146, spell 21838, Ras Frostwhisper's and
    Marda Weller's shapes), on the fixture item 117's real page, and by a
    scan over every fixture item's effect text — never on a number this
    gate invents.
    """
    # D1: recorded KB effect texts, class by class. No placeholder shape
    # survives, and the article before a substitute agrees with it.
    recorded = (
        ("Use: Restores X mana over 18 sec. Must remain seated while drinking.",
         "Restores an unknown amount of mana", ("X mana", "a unknown")),
        ("Use: $@spelldesc434 If you spend at least 10 sec eating, you will "
         "become well fed and gain 3 Strength for 15 min. $@spelldesc1243969",
         "spell description not recorded in this build", ("$@", "spelldesc")),
        ("Equip: When struck in combat has a X% chance of increasing all "
         "party member's armor by 725 for 30 sec.",
         "an unknown chance", ("X%", "a unknown")),
        ("Equip: X% chance on Melee hit to gain 1 extra attack.",
         "unknown chance", ("X%",)),
        ("Learn: Absorbs X Frost damage. Lasts 30 sec.",
         "an unknown amount of Frost damage", ("X Frost",)),
        ("Learn: The caster is surrounded by X balls of lightning.",
         "an unknown number of balls", ("X balls",)),
        ("Learn: until X charges are used.",
         "an unknown number of charges", ("X charges",)),
        ("Use: Inflicts $?$pl>=25[50][X to X] Frost damage in a 5 yard radius.",
         "value not recorded in this build", ("$",)),
        # Round 3 (Dwight deleg_87b9738e): the colon/semicolon token
        # shapes the second-pass scanner half-consumed, the divisor
        # form, the pipe-suffixed spelldesc, and bare numeric refs.
        ("Use: Learning | Learn: Conjures 2 of bread, providing the mage "
         "and $ghis:her; allies with something to eat.",
         "(value not recorded in this build) allies",
         (":her;", "$ghis", "$")),
        ("Use: A crystal shield surrounds the friendly target, doing 12 "
         "damage to anyone who hits $ghim:her;. Lasts 10 min.",
         "(value not recorded in this build). Lasts",
         (":her;.", "$ghim")),
        ("Use: Increases Rage by $/10;s1 and increases Strength by 60 "
         "for 20 sec.",
         "(value not recorded in this build) and",
         ("$/", ";s1", "$")),
        ("Use: $@spelldesc1308117|cnIQ1: - 20 Peacebloom - 20 Silverleaf|r",
         "(spell description not recorded in this build) - 20 Peacebloom",
         ("|cn", "|r", "spelldesc", "$@")),
        ("Use: Grants a chance to summon a spore. $@spellicon370337"
         "$@spellname370337 $@spellaura370337 | Use: spell 370451",
         "(spell not recorded in this build)",
         ("$@", "spellicon", "spellname", "spellaura", "spell 370451")),
        ("Learn: Absorbs X Frost damage\x02. Lasts 30 sec.",
         "an unknown amount of Frost damage. Lasts",
         ("damage .", "X Frost")),
        ("Use: Stacks up to $2818u times on a single target.",
         "(value not recorded in this build) times",
         ("$2818u", "$")),
        ("Equip: Can only occur once every $proccooldown sec.",
         "(value not recorded in this build) sec.",
         ("$proccooldown", "$")),
    )
    for effects, needle, absent in recorded:
        cleaned = ctx.view._item_effects_text({"effects": effects})
        if needle not in cleaned or any(bad in cleaned for bad in absent):
            _fail("wowhead-upgrade", f"D1 {needle!r} and no placeholder",
                  f"{effects!r} -> {cleaned!r}")
    # A bare spell reference joins its recorded text when the producer
    # supplied it; unjoined it never ships verbatim (above).
    joined_ref = ctx.view._item_effects_text({
        "effects": "Use: spell 434",
        "spell_ref_texts": {"434": "Restores health over 18 sec."}})
    if joined_ref != "Use: Restores health over 18 sec.":
        _fail("wowhead-upgrade", "D1 a joined bare spell ref draws its text",
              joined_ref)
    # Round 4: a clean $@spelldesc target joins its recorded description
    # (15 token-free targets in this build); a template-bearing or
    # missing one keeps the explicit substitution. The producer join is
    # `search.ref_texts` over `db2_spells` — description only, no name
    # fallback — and the view re-checks token-freedom before drawing.
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("CREATE TABLE db2_spells (spell_id TEXT, name TEXT, "
                     "description TEXT)")
        conn.executemany("INSERT INTO db2_spells VALUES (?, ?, ?)", (
            ("1308117", "Stock Crate",
             "Fill the crate with any bundle from the following list:"),
            ("434", "Food",
             "Restores $o1 health over $d. Must remain seated while eating."),
            ("999", "Nameless Template", "")))
        joined_desc_refs, _item_refs = ctx.search.ref_texts(conn, {
            "effects": "Use: $@spelldesc1308117 $@spelldesc434 "
                       "$@spelldesc999 $@spelldesc424242",
            "description": ""})
    finally:
        conn.close()
    if joined_desc_refs != {
            "1308117": "Fill the crate with any bundle from the "
                       "following list:"}:
        _fail("wowhead-upgrade",
              "D1 only the clean spelldesc target joins via ref_texts",
              str(joined_desc_refs))
    clean_join = ctx.view._item_effects_text({
        "effects": "Use: $@spelldesc1308117|cnIQ1: - 20 Peacebloom "
                   "- 20 Silverleaf|r",
        "spell_ref_texts": joined_desc_refs})
    if clean_join != ("Use: Fill the crate with any bundle from the "
                      "following list: - 20 Peacebloom - 20 Silverleaf"):
        _fail("wowhead-upgrade", "D1 a clean spelldesc target draws its "
              "description", clean_join)
    dirty_join = ctx.view._item_effects_text({
        "effects": "Use: $@spelldesc434 If you spend at least 10 sec eating.",
        "spell_ref_texts": {
            "434": "Restores $o1 health over $d. Must remain seated "
                   "while eating."}})
    if ("(spell description not recorded in this build)" not in dirty_join
            or "$" in dirty_join):
        _fail("wowhead-upgrade", "D1 a template-bearing spelldesc target "
              "keeps the substitution", dirty_join)
    # The colour reset is consumed unconditionally: `|rFoo` (reset
    # glued to the word it resets to) must not survive behind a
    # lookahead that requires a non-letter next.
    for effects, needle in (
            ("Use: Holds steady |rFoo applies after the reset.",
             "Holds steady Foo applies"),
            ("Use: |cFFffffffRequires the thing |rFoo follows.",
             "Requires the thing Foo follows.")):
        cleaned = ctx.view._item_effects_text({"effects": effects})
        if needle not in cleaned or "|r" in cleaned or "|" in cleaned:
            _fail("wowhead-upgrade", "D1 |rFoo leaves no reset behind",
                  f"{effects!r} -> {cleaned!r}")
    # D1 scan: every effect text the fixture holds, through the same
    # cleaning the card draws. A placeholder class added tomorrow fails
    # here by shape, not by a page somebody remembered to check. The
    # round-3 shapes ride the same scan: colon/semicolon pronoun
    # orphans, pipe colour markup, bare numeric refs, and a space
    # stranded before punctuation.
    connection = ctx.search.connect(ctx.read_db)
    try:
        fixture_effects = [dict(row) for row in connection.execute(
            "SELECT id, effects FROM items "
            "WHERE effects IS NOT NULL AND effects <> ''")]
        fixture_columns = {row[1] for row in connection.execute(
            "PRAGMA table_info(items)")}
        if "description" in fixture_columns:
            fixture_effects += [dict(row) for row in connection.execute(
                "SELECT id, description AS effects FROM items "
                "WHERE description IS NOT NULL AND description <> ''")]
    finally:
        connection.close()
    unresolved = re.compile(
        r"\$|:her;|:him;|:his;|:hers;|;s\d+|\|cn|\|c[0-9A-Fa-f]{8}|\|r"
        r"|\bX%|\bX\b|\$@|\$\d*[A-Za-z]|\$[A-Za-z?{/]"
        r"|\bspells?\s+\d+\b|\bitems?\s+\d+\b|\s[.,;:!?]")
    for row in fixture_effects:
        cleaned = ctx.view._item_effects_text(
            {"effects": row["effects"]})
        match = unresolved.search(cleaned)
        if match:
            _fail("wowhead-upgrade",
                  f"D1 no unresolved token on fixture item {row['id']}",
                  f"{match.group(0)!r} in {cleaned!r}")
    # D1 on the fixture's real page (item 117 is the Restores-X class).
    status, _, body, _ = ctx.server.respond("/item/117", {}, ctx.read_db,
                                            ctx.read_db)
    text = body.decode("utf-8")
    if status != 200 or "Restores an unknown amount of health" not in text:
        _fail("wowhead-upgrade", "D1 item 117 renders the amount unknown",
              text[:800])
    if "Restores X" in text or "a unknown" in text:
        _fail("wowhead-upgrade", "D1 no placeholder on item 117", text[:800])
    _comments_section(text, "wowhead-upgrade")
    # D1: KB effects are labelled where they are read, in EVERY client
    # mode (round 3): the client export carries no effect-text column,
    # so resolved, unknown, unavailable and no-check pages alike show
    # the label, each naming why the client does not confirm the prose.
    hand = {"id": 11815, "name": "Hand of Justice", "quality": 3,
            "effects": "Equip: X% chance on Melee hit to gain 1 extra attack."}
    for client, needle in (
            ({"status": "resolved", "build": "1.60.1.71139",
              "item": {"name": "Hand of Justice"},
              "icon": {}}, "no effect-text column"),
            ({"status": "unknown", "build": "1.60.1.71139", "icon": {}},
             "has no row for this id"),
            ({"status": "unavailable", "build": "", "icon": None},
             "unavailable here"),
            (None, "no client check was run")):
        blocks = ctx.view.item_page({
            "item": dict(hand), "sources": [], "client": client,
            "counts": {}, "built_at": "2026-12-02T04:53:37Z",
            "build": "1.60.1.71139"})
        notices = " ".join(block.get("text") or "" for block in blocks
                           if block.get("kind") == "notice")
        if ("Effects unverified against the client" not in notices
                or needle not in notices):
            _fail("wowhead-upgrade",
                  f"D1 KB-only label in client mode "
                  f"{(client or {}).get('status')!r}",
                  notices[:400])
    # D2: the producer joins a learn-item to its recipes row by the taught
    # spell's own description, reagents included (recorded live rows).
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(
            "CREATE TABLE recipes (spell_id INTEGER, name TEXT, "
            "profession TEXT, skill_tier INTEGER, required_skill INTEGER, "
            "output_item_id INTEGER, output_item_name TEXT, "
            "output_count INTEGER, build TEXT, generated_at TEXT);"
            "CREATE TABLE recipe_reagents (spell_id INTEGER, slot INTEGER, "
            "item_id INTEGER, item_name TEXT, count INTEGER);"
            "CREATE TABLE db2_spells (spell_id TEXT, name TEXT, "
            "description TEXT);")
        conn.execute("INSERT INTO recipes VALUES (1263078, "
                     "'Alchemy Laboratory', 'Alchemy', 300, NULL, 279990, "
                     "'Alchemy Laboratory', 1, '1.60.1.71139', "
                     "'2026-12-01T17:00:21+00:00')")
        conn.execute("INSERT INTO db2_spells VALUES ('1263078', "
                     "'Alchemy Laboratory', 'Craft an Alchemy Laboratory.')")
        for slot, (item_id, reagent, count) in enumerate((
                (273125, "Lich's Index Finger", 1),
                (8925, "Crystal Vial", 1), (13463, "Dreamfoil", 2))):
            conn.execute("INSERT INTO recipe_reagents VALUES "
                         f"(1263078, {slot}, {item_id}, ?, {count})",
                         (reagent,))
        joined = ctx.search.learned_recipe(conn, {
            "id": 273112, "name": "Blueprint: Alchemy Laboratory",
            "effects": "Use: Learning | Learn: Craft an Alchemy Laboratory."})
    finally:
        conn.close()
    if (not joined or joined.get("spell_id") != 1263078
            or joined.get("profession") != "Alchemy"
            or joined.get("skill_tier") != 300
            or [(row["item_id"], row["count"])
                for row in joined.get("reagents") or []]
            != [(273125, 1), (8925, 1), (13463, 2)]):
        _fail("wowhead-upgrade", "D2 item 273112 joins recipe spell 1263078",
              str(joined))
    # D2 on the page: requirement and reagents are the joined row's facts,
    # and the drop unknown names the sources searched.
    blocks = ctx.view.item_page({
        "item": {"id": 273112, "name": "Blueprint: Alchemy Laboratory",
                 "quality": 2, "item_class": "Recipe",
                 "effects": "Use: Learning | Learn: Craft an Alchemy Laboratory."},
        "sources": [], "counts": {},
        "built_at": "2026-12-02T04:53:37Z", "build": "1.60.1.71139",
        "learned_recipe": joined})
    notices = " ".join(block.get("text") or "" for block in blocks
                       if block.get("kind") == "notice")
    for needle in ("Requirement: Alchemy (300)", "Lich's Index Finger",
                   "Crystal Vial", "Dreamfoil x2", "Recorded source search:",
                   "creature_loot_template", "reference_loot_template",
                   ":item=273112", "3357f624", "held and read"):
        if needle not in notices:
            _fail("wowhead-upgrade", f"D2 {needle!r} on the blueprint page",
                  notices[:1200])
    # Recipe inventory replaces the frozen twelve-table sentence.
    import absence
    record = absence.search_record(273112)
    if record is None:
        _fail("wowhead-upgrade", "a recorded search for 273112", "missing")
    for source in record["sources"]:
        for needle in (source["source"], source["query"], source["pin"]):
            if needle not in notices:
                _fail("wowhead-upgrade", f"D2 pinned search {needle!r}", notices[:1200])
    # A zero-source item with no measured dump absence names the same
    # twelve tables and counts, claims no per-item dump search, and
    # never borrows the 273112 zero.
    generic_blocks = ctx.view.item_page({
        "item": {"id": 999999, "name": "Nowhere Widget", "quality": 1,
                 "effects": "Use: Does a thing."},
        "sources": [], "counts": {},
        "built_at": "2026-12-02T04:53:37Z", "build": "1.60.1.71139"})
    generic_notices = " ".join(block.get("text") or ""
                               for block in generic_blocks
                               if block.get("kind") == "notice")
    for needle in ("spell_loot_template (443 rows)",
                   "disenchant_loot_template (180 rows)",
                   "no per-item search of them is claimed"):
        if needle not in generic_notices:
            _fail("wowhead-upgrade",
                  f"D2 twelve-table counts on a generic zero-source "
                  f"page ({needle!r})", generic_notices[:1200])
    if "Item=273112 in zero rows" in generic_notices:
        _fail("wowhead-upgrade", "D2 generic page borrows the 273112 zero",
              generic_notices[:1200])
    if "pinned client dump carries no loot table" in notices:
        _fail("wowhead-upgrade", "D2 no stale client-dump loot claim",
              notices[:600])
    if "Requirement: unknown" in notices or "Reagents: unknown" in notices:
        _fail("wowhead-upgrade", "D2 no unknown where the join answered",
              notices[:600])
    # D3: the canonical twin is found by matching set name to the row whose
    # pieces are named — offered from the duplicate, never from the twin.
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(
            "CREATE TABLE db2_item_sets (set_id TEXT, name TEXT, "
            "item_ids_json TEXT);"
            "CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT);")
        conn.executemany("INSERT INTO items VALUES (?, ?)",
                         [(1, "Named One"), (2, "Named Two"),
                          (3, None), (4, None)])
        conn.executemany("INSERT INTO db2_item_sets VALUES (?, ?, ?)", (
            ("209", "Battlegear of Might", "[1, 2]"),
            ("2146", "Battlegear of Might", "[3, 4]")))
        twin = ctx.search.canonical_set(conn, "Battlegear of Might", "2146")
        own = ctx.search.canonical_set(conn, "Battlegear of Might", "209")
        no_twin = ctx.search.canonical_set(conn, "No Such Set", "2146")
    finally:
        conn.close()
    if (not twin or twin.get("set_id") != "209" or own is not None
            or no_twin is not None):
        _fail("wowhead-upgrade", "D3 /set/2146's canonical twin is /set/209",
              f"twin={twin} own={own} none={no_twin}")
    blocks = ctx.view.set_page({
        "set": {"set_id": "2146", "name": "Battlegear of Might",
                "required_skill": "0", "required_skill_rank": "0"},
        "pieces": [{"id": 288887, "name": None, "row": True,
                    "item_level": 66, "slot": "Head"}],
        "pieces_status": "ok", "bonuses": [],
        "canonical_set": twin, "counts": {}, "built_at": ""})
    linked = [block for block in blocks
              if block.get("href") == "/set/209"]
    if (len(linked) != 1 or "/set/209" not in linked[0].get("text", "")):
        _fail("wowhead-upgrade", "D3 the duplicate page links its twin",
              str(blocks)[:600])
    # D4: identical bonus lines draw once, and an effect-type code is
    # humanised with its absence named (or its name when a row carries one).
    blocks = ctx.view.spell_page({
        "spell": {"spell_id": "21838", "name": "Battlegear of Might",
                  "description": ""},
        "effects": [],
        "grants": [{"set_id": "209", "threshold": "5",
                    "set_name": "Battlegear of Might"},
                   {"set_id": "2146", "threshold": "5",
                    "set_name": "Battlegear of Might"}],
        "counts": {}, "built_at": ""})
    granted = [block for block in blocks
               if (block.get("title") or "").startswith("Granted by")]
    if (len(granted) != 1 or granted[0].get("title") != "Granted by item sets (1)"
            or len(granted[0].get("rows") or []) != 1
            or granted[0]["rows"][0][0].get("href") != "/set/209"):
        _fail("wowhead-upgrade", "D4 spell 21838's bonus line draws once",
              str(granted)[:600])
    _, rows = ctx.view._spell_effect_table([{
        "effect_index": "0", "effect_type": "6", "base_points": "0",
        "item": None, "item_row": False}])
    if rows[0][1].get("text") != "code 6 not recorded in this build":
        _fail("wowhead-upgrade", "D4 a bare effect code names its absence",
              str(rows))
    _, rows = ctx.view._spell_effect_table([{
        "effect_index": "0", "effect_type": "6", "base_points": "0",
        "effect_type_name": "Apply aura", "item": None, "item_row": False}])
    if rows[0][1].get("text") != "Apply aura (code 6)":
        _fail("wowhead-upgrade", "D4 a recorded effect name is drawn",
              str(rows))
    # D8: the damage note rides the card in every client mode, with both
    # ranges for the divergent row; a non-weapon draws no Damage row.
    thunderfury = {"id": 19019,
                   "name": "Thunderfury, Blessed Blade of the Windseeker",
                   "quality": 5, "item_level": 80, "required_level": 60,
                   "item_class": "Weapon", "subclass": "One-Handed Sword",
                   "slot": "One-Hand", "inventory_type": 13, "speed": 1.9,
                   "min_damage": 82, "max_damage": 153, "dps": 61.84,
                   "dps_approx": 1, "sell_price_copper": 255355,
                   "buy_price_copper": 1276777}
    resolved_row = {"name": "Thunderfury, Blessed Blade of the Windseeker",
                    "quality": 5, "item_level": 80, "sell_price": 255355,
                    "buy_price": 1276777}
    for client in (
            {"status": "resolved", "build": "1.60.1.71139",
             "item": resolved_row,
             "icon": {"resolved": True, "icon_file_data_id": 135349}},
            {"status": "unknown", "build": "1.60.1.71139", "icon": {}},
            {"status": "unavailable", "build": "", "icon": None}):
        blocks = ctx.view.item_page({
            "item": dict(thunderfury), "sources": [], "client": client,
            "counts": {}, "built_at": "2026-12-02T04:53:37Z",
            "build": "1.60.1.71139"})
        cards = [block for block in blocks
                 if block.get("kind") == "item-tooltip"]
        note = cards[0].get("damage_note") or "" if cards else ""
        if (not cards or cards[0].get("damage") != "82 - 153 Damage"
                or "82 - 153" not in note or "44 - 115" not in note
                or "unverified" not in note):
            _fail("wowhead-upgrade",
                  f"D8 both ranges beside the damage in mode "
                  f"{client['status']!r}", str(cards)[:400])
    blocks = ctx.view.item_page({
        "item": {"id": 273112, "name": "Blueprint: Alchemy Laboratory",
                 "quality": 2, "item_class": "Recipe", "item_level": 60},
        "sources": [],
        "client": {"status": "resolved", "build": "1.60.1.71139",
                   "item": {"name": "Blueprint: Alchemy Laboratory",
                            "quality": 2, "item_level": 60,
                            "sell_price": 120000, "buy_price": 480000},
                   "icon": {}},
        "counts": {}, "built_at": "2026-12-02T04:53:37Z",
        "build": "1.60.1.71139"})
    client_sections = [block for block in blocks
                       if (block.get("title") or "").startswith("From the game client")]
    labels = [row[0].get("text") for row in
              (client_sections[0].get("rows") or [])] if client_sections else []
    if "Damage" in labels:
        _fail("wowhead-upgrade", "D8 no Damage row on a non-weapon",
              str(labels))
    # D5/D9: teaches wiring, map state, drops coverage, and the vendor
    # head's stamp with its verified-count claim gated on the check.
    def npc_document(**overrides):
        document = {
            "npc": {"id": 5032, "name": "World Alchemy Trainer",
                    "zone": None, "faction": "Friendly"},
            "detail": {"title": "Alchemy Trainer", "min_level": 10,
                       "max_level": 10, "elite": 0, "faction": "Friendly"},
            "loot": [], "vendor": [], "quests": [], "name_matches": 1,
            "counts": {}, "built_at": "2026-12-02T04:53:37Z",
            "build": "1.60.1.71139",
            "kb_meta": {"reference_index_build": "1.60.1.71139",
                        "reference_index_generated_at":
                            "2026-12-01T17:00:21+00:00"},
            "trainer_services": [],
            "map": {"available": False, "cache": "present",
                    "pins": False, "frames": 0},
            "vendor_verification": None,
        }
        document.update(overrides)
        return document

    def notices_of(blocks):
        return " ".join(block.get("text") or "" for block in blocks
                        if block.get("kind") == "notice")

    def facts_rows(blocks):
        for block in blocks:
            if block.get("title") == "Place and standing":
                return {row[0].get("text"): row[1]
                        for row in block.get("rows") or []}
        return {}

    blocks = ctx.view.npc_page(npc_document())
    if "What this NPC teaches: unknown" not in notices_of(blocks):
        _fail("wowhead-upgrade", "D5 the teaches unknown stands unwired",
              notices_of(blocks)[:400])
    facts = facts_rows(blocks)
    if (facts.get("Map", {}).get("href") is not None
            or "not built" not in (facts.get("Map", {}).get("text") or "")):
        _fail("wowhead-upgrade", "D5 no hollow map link without a chart",
              str(facts.get("Map")))
    blocks = ctx.view.npc_page(npc_document(
        trainer_services=[{"name": "Alchemy", "rank": "Rank 1",
                           "levelRequired": 10, "costCopper": 600}],
        map={"available": True, "cache": "present", "pins": True,
             "frames": 1}))
    teaches = [block for block in blocks
               if (block.get("title") or "").startswith("What this NPC teaches")]
    taught_row = (teaches[0].get("rows") or [[]])[0] if teaches else []
    if (not teaches or not taught_row
            or taught_row[0].get("text") != "Alchemy"
            or taught_row[1].get("text") != "10"
            or taught_row[2].get("text") != ctx.view.money(600)):
        _fail("wowhead-upgrade", "D5 trainer services drawn when held",
              str(teaches)[:400])
    facts = facts_rows(blocks)
    if facts.get("Map", {}).get("href") != "/npc/5032/map":
        _fail("wowhead-upgrade", "D5 the chart links when it was built",
              str(facts.get("Map")))
    loot_row = {"item_id": 13314, "name": "Righteous Orb", "quality": 3,
                "item_level": 55, "slot": "Junk", "chance": 2.0}
    blocks = ctx.view.npc_page(npc_document(loot=[loot_row]))
    if "Drops coverage" not in notices_of(blocks) \
            or "partial" not in notices_of(blocks):
        _fail("wowhead-upgrade", "D2 drops carry their coverage admission",
              notices_of(blocks)[:400])
    vendor_rows = [
        {"item_id": 926, "name": "Battle Axe", "quality": 1,
         "item_level": 15, "slot": "Two-Hand", "buy_price_copper": 9784},
        {"item_id": 851, "name": "Cutlass", "quality": 1,
         "item_level": 10, "slot": "One-Hand", "buy_price_copper": 2023},
    ]
    blocks = ctx.view.npc_page(npc_document(
        vendor=vendor_rows,
        vendor_verification={"checked": 2, "matched": 2,
                             "client_build": "1.60.1.71139"}))
    notices = notices_of(blocks)
    if "all 2 vendor prices" not in notices \
            or "2026-12-01T17:00:21+00:00" not in notices \
            or "unrecorded" in notices:
        _fail("wowhead-upgrade",
              "D9 the vendor head stamps and verifies row by row",
              notices[:600])
    blocks = ctx.view.npc_page(npc_document(
        vendor=vendor_rows,
        vendor_verification={"checked": 2, "matched": 1,
                             "client_build": "1.60.1.71139"}))
    notices = notices_of(blocks)
    if "1 of 2 checked" not in notices or "all 2 vendor" in notices:
        _fail("wowhead-upgrade",
              "D9 a partial check prints its exact count, never a claim",
              notices[:600])
    # Round 3: without dump evidence the repair unknown names the
    # searched KB columns/tables exactly; Marda Weller's page (npc
    # 1287) prints the decoded npcflag with provenance, and the vendor
    # head carries the Battle Axe divergence with both values.
    if ("Can repair: unknown" not in notices
            or "db2_creatures" not in notices
            or "creature_id, name, classification" not in notices
            or "creature_template.npcflag" not in notices):
        _fail("wowhead-upgrade",
              "D9 the repair unknown names its searched sources",
              notices[:600])
    blocks = ctx.view.npc_page(npc_document(
        npc={"id": 1287, "name": "Marda Weller",
             "zone": "Stormwind City", "faction": "Friendly"},
        vendor=vendor_rows,
        vendor_verification={"checked": 2, "matched": 2,
                             "client_build": "1.60.1.71139"}))
    notices = notices_of(blocks)
    for needle in ("Can repair: yes", "4224", "0x1000",
                   "UNIT_NPC_FLAG_REPAIR", "creature_template.npcflag",
                   "TDB_full_world_forever_2026_10_14.sql",
                   "Price divergence, unadjudicated", "9784c",
                   "97s 84c", "'1 3 60'", "13s 60c or 1g 3s 60c",
                   "not adjudicated in-game"):
        if needle not in notices:
            _fail("wowhead-upgrade", f"D9 {needle!r} on Marda Weller's page",
                  notices[:800])


def case_spell_golden(ctx):
    """The real spell's page is frozen: a diff means the page changed."""
    _check_golden(ctx, "spell-golden")


def case_timeline_page(ctx):
    """The patch timeline: every listed row in the static HTML, no script needed.

    The page is `wow-timeline`'s committed document drawn by this module's one
    renderer. The assertions are the card's claims, not a screenshot: every
    build's version and stamp is named, every listed row carries its label and
    (for a change) its before and after, the row cap is stated, a hotfix's zero
    says which zero it is, the bytes are the golden, and the same document
    drawn twice is the same bytes. A row that only appears after a script runs
    is a row this case would not find, which is the point of checking the bytes.
    """
    status, content_type, body, _ = ctx.server.respond(
        "/timeline", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("timeline-page", "200 for /timeline", f"{status} {body[:200]!r}")
    if content_type != "text/html; charset=utf-8":
        _fail("timeline-page", "text/html; charset=utf-8", content_type)
    path = Path(ctx.module_dir).resolve().parent / "wow-timeline" / "data" / "timeline.json"
    if not path.is_file():
        _fail("timeline-page", "the committed ledger document", f"missing at {path}")
    document = json.loads(path.read_text(encoding="utf-8"))
    text = body.decode("utf-8")

    if "/static/timeline.js" in text and "</script>" not in text:
        _fail("timeline-page", "the enhancement is a defer script tag", "unterminated tag")
    for marker in ('src="http://', 'src="https://', "src=\"//"):
        if marker in text:
            _fail("timeline-page", "no asset from another host", marker)

    for build in document["builds"]:
        version = build["version"]
        if f">{version} " not in text and f">{version}<" not in text:
            _fail("timeline-page", f"{version} is the headline", "not on the page")
        if f"build {build['build_id']}" not in text:
            _fail("timeline-page", f"the build id {build['build_id']} above the headline",
                  "not on the page")
        if build.get("stamp") and f'data-stamp-iso="{build["stamp"]}"' not in text:
            _fail("timeline-page", f"the export stamp {build['stamp']} on the node",
                  "not on the page")
        for table in build.get("tables") or []:
            for row in table["rows"]:
                label = row.get("label") or ""
                if label and escape_text(label) not in text:
                    _fail("timeline-page", f"row {row['id']}'s label in the static HTML",
                          f"{label!r} missing")
                if row["kind"] == "changed":
                    for column in row.get("columns") or []:
                        before, after = row["delta"][column]
                        for value in (before, after):
                            if value and escape_text(value) not in text:
                                _fail("timeline-page", f"row {row['id']} shows {value!r}",
                                      "missing from the static HTML")
            cap = (table.get("cap") or {}).get("per_kind")
            if any(table["listed"].get(kind, 0) < table["counts"][kind]
                   for kind in ("changed", "removed", "added")):
                if f"the cap is {cap} rows per kind per table" not in text:
                    _fail("timeline-page", "a capped table states its cap",
                          f"{table['table']} is capped and says nothing")

    # The patch notes are the same counts under a player's headings: every
    # sentence the view builds has to be on the page, no script needed.
    mapped = next((block for block in ctx.view.timeline_page(document)
                   if block.get("kind") == "timeline"), {})
    for node in mapped.get("nodes") or []:
        for group in node.get("patch_notes") or []:
            for line in group.get("lines") or []:
                if escape_text(line) not in text:
                    _fail("timeline-page", f"the {group.get('key')} patch note",
                          f"{line!r} is missing from the static HTML")

    # The server layer is the dump's own dated update log. The page names the
    # dump and its sha256, every subject count, and the newest release files.
    server = document.get("server") or {}
    if server.get("available"):
        if "Server patch log" not in text:
            _fail("timeline-page", "the server layer's heading", "not on the page")
        source = server.get("source") or {}
        for needle in (source.get("dump"), source.get("sha256")):
            if needle and escape_text(str(needle)) not in text:
                _fail("timeline-page", f"the server source {needle!r}", "not on the page")
        for group in server.get("groups") or []:
            if int(group.get("updates") or 0) and escape_text(group["label"]) not in text:
                _fail("timeline-page", f"the server subject {group['label']!r}",
                      "not on the page")
        for row in server.get("recent") or []:
            if escape_text(str(row.get("name"))) not in text:
                _fail("timeline-page", f"the released update {row.get('name')!r}",
                      "not on the page")
    elif server.get("note") and escape_text(server["note"]) not in text:
        _fail("timeline-page", "an absent server log says so", server["note"])

    hotfixes = document.get("hotfixes") or {}
    if hotfixes.get("note") and escape_text(hotfixes["note"]) not in text:
        _fail("timeline-page", "the hotfix count says which zero it is",
              hotfixes.get("note"))
    if document.get("prehistory") == [] and "No node before the first export" not in text:
        _fail("timeline-page", "an empty pre-history says so", "silent")

    _compare_golden(ctx, "timeline-page", body)
    again = ctx.server.respond("/timeline", {}, ctx.read_db, ctx.read_db)
    if again[2] != body:
        _fail("timeline-page", "the same document draws the same bytes twice",
              "the second render differs")


# ---------------------------------------------------------------- pulse

# The artefact is a reading of a moving thing, so the page's gate owns its
# freshness: a record older than a day is not evidence about today's loop.
PULSE_MAX_AGE_S = 24 * 3600


def case_pulse_page(ctx):
    """`/pulse`: the committed artefact, drawn whole, and red when it is stale.

    The page is one generated document (`wow-site/data/loop.json`, written by
    `testing/loop_export.py`) drawn by this module's one renderer, so the
    assertions are the artefact's own claims: every row and its count, every
    cell's outcome as a class *and* a glyph, the family groups and their
    answered-first order, the labour lines with their carded → fixed → verified
    segments, the honesty line's figures and the blind-spot sentence verbatim.
    A page drawn with no database behind it must be the same bytes, which is
    what proves the render path opens none; and an artefact older than 24 hours
    is a refusal, so a page quietly serving last week's record cannot pass.
    """
    from datetime import datetime, timezone

    artefact = Path(ctx.module_dir) / "data" / "loop.json"
    if not artefact.is_file():
        _fail("pulse-page", "the committed artefact wow-site/data/loop.json",
              f"missing at {artefact}")
    try:
        document = json.loads(artefact.read_text(encoding="utf-8"))
    except ValueError as error:
        _fail("pulse-page", "a parsable artefact", str(error))
    generated = str(document.get("generated_at") or "")
    try:
        stamp = datetime.fromisoformat(generated.replace("Z", "+00:00"))
    except ValueError:
        _fail("pulse-page", "a parsable generated_at", repr(generated))
    if stamp.tzinfo is None:
        _fail("pulse-page", "a generated_at with a timezone", repr(generated))
    age = (datetime.now(timezone.utc) - stamp).total_seconds()
    if age > PULSE_MAX_AGE_S:
        _fail("pulse-page", "an artefact younger than 24 hours",
              f"generated_at is {generated} ({age / 3600:.1f} h old); run "
              f"`python3 testing/loop_export.py` and commit the artefact")

    status, content_type, body, _ = ctx.server.respond(
        "/pulse", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("pulse-page", "200 for /pulse", f"{status} {body[:200]!r}")
    if content_type != "text/html; charset=utf-8":
        _fail("pulse-page", "text/html; charset=utf-8", content_type)
    text = body.decode("utf-8")

    # The render path opens no database: the same page over a path that is not
    # one is the same bytes. A live board query could not survive that.
    absent = ctx.fixture / "no-read-model-here.db"
    if absent.exists():
        _fail("pulse-page", "a path with no database", f"{absent} exists")
    status, _, bare, _ = ctx.server.respond("/pulse", {}, absent, absent)
    if status != 200 or bare != body:
        _fail("pulse-page", "the page rendered with no database behind it",
              f"{status}, {len(bare)} bytes vs {len(body)}")

    rows = document["rows"]
    runs = document["runs"]
    if len(rows) != int(document["probes"]["expected"]):
        _fail("pulse-page", "one row per corpus question",
              f"{len(rows)} rows for {document['probes']['expected']} probes")
    if text.count('class="pulse__row ') != len(rows):
        _fail("pulse-page", f"{len(rows)} question rows",
              f"{text.count('class=\"pulse__row ')} on the page")
    for row in rows:
        needle = (f'<span class="pulse__id">{escape_text(str(row["id"]))}</span> '
                  f'{escape_text(str(row["title"]))}')
        if needle not in text:
            _fail("pulse-page", f"row {row['id']}'s id and title", "missing")
        if len(row["cells"]) != len(runs):
            _fail("pulse-page", f"row {row['id']} carries one cell per run",
                  f"{len(row['cells'])} cells for {len(runs)} runs")
        tally = f'>{row["answered_runs"]}/{len(runs)}</td>'
        if tally not in text:
            _fail("pulse-page", f"row {row['id']}'s answered count {tally}",
                  "missing")

    # The grid's encoding: every cell is its outcome as a class, and the mark
    # beside it is the shape, so the colour is never the only signal.
    for name, mark in (("answered", "●"), ("refused", "○"),
                       ("searched", "◐"), ("crashed", "✗")):
        cells = sum(1 for row in rows for cell in row["cells"] if cell == name)
        wrapped = (f'class="pulse__cell pulse__cell--{name}">'
                   f'<span class="pulse__mark pulse__mark--{name}" '
                   f'aria-hidden="true">{mark}</span>')
        if text.count(wrapped) != cells:
            _fail("pulse-page", f"{cells} {name} cells, each with its glyph",
                  f"{text.count(wrapped)} on the page")

    # Groups in the artefact's order, rows answered-first inside each. The order
    # is a rendering decision, so it is read back out of the page: an artefact
    # sorted by probe key and a page that simply drew it in that order would
    # satisfy a check written against the artefact's own list, and a reader would
    # see nothing sorted at all.
    order = [entry["family"] for entry in document["families"]]
    by_id = {str(row["id"]): row for row in rows}
    rendered = [by_id[name] for name in
                re.findall(r'<span class="pulse__id">([^<]+)</span>', text)
                if name in by_id]
    if len(rendered) != len(rows):
        _fail("pulse-page", f"all {len(rows)} rows drawn",
              f"{len(rendered)} read back from the page")
    headings = []
    for family in order:
        members = [row for row in rows if row["family"] == family]
        answered_rows = sum(1 for row in members if row["answered_runs"])
        heading = (f'{escape_text(family)} · {len(members)} questions · '
                   f'{answered_rows} answered')
        if heading not in text:
            _fail("pulse-page", f"the {family} group heading", heading)
        drawn = [row for row in rendered if row["family"] == family]
        order_key = [(0 if row["answered_runs"] else 1, str(row["id"]))
                     for row in drawn]
        if order_key != sorted(order_key):
            _fail("pulse-page", "rows inside a family are answered-first",
                  f"{family} drew {[key[1] for key in order_key]}")
        headings.append(text.find(heading))
    if headings != sorted(headings):
        _fail("pulse-page", "the groups in the artefact's order",
              f"headings appear at {headings}, which is not ascending")

    # Per-run footers: the column's own total, in text.
    for run in runs:
        tally = f'>{run["answered"]}/{document["probes"]["expected"]}</td>'
        if tally not in text:
            _fail("pulse-page", f"run {run['run_at']}'s answered total",
                  "missing from the footers")

    # The labour panel: one line per defect class, with its segments drawn.
    labour = document["labour"]
    for defect in document["defects"]:
        if escape_text(defect["defect_key"]) not in text:
            _fail("pulse-page", f"defect {defect['defect_key']}", "missing")
        probes = len(defect["probe_keys"])
        plural = "s" if probes != 1 else ""
        if f'{defect["sightings"]} over {probes} probe{plural}' not in text:
            _fail("pulse-page", f"{defect['defect_key']}'s sighting count",
                  "missing")
        seen = sum(1 for tick in defect["track"] if True)
        if f'seen in {seen} of {len(runs)} runs' not in text:
            _fail("pulse-page", f"{defect['defect_key']}'s run line", "missing")
    filled = (labour["carded"] + labour["fixed"] + labour["verified"])
    if text.count("pulse__seg--filled") != filled:
        _fail("pulse-page", f"{filled} filled segment(s)",
              f"{text.count('pulse__seg--filled')} on the page")
    if text.count("pulse__seg--empty") != 3 * len(document["defects"]) - filled:
        _fail("pulse-page", "every unearned segment is drawn empty",
              f"{text.count('pulse__seg--empty')} empty")

    # The two lines under the grid, one each: figures, then the blind spot.
    board = document["sources"]["board"]
    honesty = (f'{board["done_cards"]} done cards over {board["attempts"]} '
               f'attempts — {board["attempts_per_card"]} attempts per card')
    if honesty not in text:
        _fail("pulse-page", "the honesty line's figures", honesty)
    blind = ("answered is not correct — this counts answers, and the corpus of "
             "expected answers does not exist yet.")
    if blind not in text:
        _fail("pulse-page", "the blind spot, verbatim", "missing or softened")

    # No script, no animation: the page is static by construction.
    if "/static/pulse" in text or "<canvas" in text or "@keyframes" in text:
        _fail("pulse-page", "no script or animation on the page", "found one")
    sheet = (Path(ctx.module_dir) / "static" / "style.css").read_text(
        encoding="utf-8")
    block = sheet[sheet.find(".pulse {"):]
    for forbidden in ("animation", "gradient", "rotate3d", "perspective"):
        if forbidden in block:
            _fail("pulse-page", "a quiet instrument, no motion or depth",
                  f"{forbidden!r} in the .pulse sheet")

    again = ctx.server.respond("/pulse", {}, ctx.read_db, ctx.read_db)
    if again[2] != body:
        _fail("pulse-page", "the same artefact draws the same bytes twice",
              "the second render differs")


# ---------------------------------------------------------------- token wrap

# A token shorter than this fits a phone column at the page's smallest type,
# so only longer runs need proof that the page can fold them.
TOKEN_MIN = 32
# Every browser's line breaker (UAX #14) finds a soft wrap opportunity after
# these, so a run carrying one folds with no CSS help; anything else is one
# unbreakable word until a stylesheet says otherwise.
TOKEN_BREAK_CHARS = "/-"
# The declarations that let a long token fold, per property. `word-wrap` is the
# legacy name for `overflow-wrap` and is still honoured.
BREAK_VALUES = {"overflow-wrap": ("anywhere", "break-word"),
                "word-wrap": ("anywhere", "break-word"),
                "word-break": ("break-all", "break-word")}
CSS_CLASS = re.compile(r"\.([A-Za-z_][A-Za-z0-9_-]*)")


def _break_classes(stylesheets):
    """Class names the sheets declare a mid-token break for.

    Comments are stripped first (style.css explains itself in prose, and a
    commented-out declaration is not a declaration). Nested blocks — `@media`
    preludes, and rules inside them — fall out of the same scan because the
    pattern matches the innermost `selector { body }` it can find.
    """
    allowed = set()
    for path in stylesheets:
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
        for selector, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
            declarations = {}
            for chunk in body.split(";"):
                if ":" not in chunk:
                    continue
                prop, value = chunk.split(":", 1)
                declarations[prop.strip().lower()] = value.split("!")[0].strip().lower()
            if any(declarations.get(prop) in values
                   for prop, values in BREAK_VALUES.items()):
                allowed.update(CSS_CLASS.findall(selector))
    return allowed


class _LongTokenWalk(HTMLParser):
    """Every 32+ character run of non-space text, with its element chain."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.tokens = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.stack.append((tag, set((attrs.get("class") or "").split())))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        for token in re.findall(r"\S{%d,}" % TOKEN_MIN, data):
            if any(char in token for char in TOKEN_BREAK_CHARS):
                continue
            self.tokens.append((token, list(self.stack)))


def case_timeline_token_wrap(ctx):
    """No unbreakable 32+ character run on /timeline without a class that breaks.

    The server patch log's provenance line carries the dump's whole sha256
    because the hash is provenance — truncating it to fit would be the defect.
    So the page has to fold it, and `.timeline__note` did not: at 390×844 the
    document laid out 443px wide, a sideways scrollbar on a phone (t_7e03987b).
    This case is the browser-free half of that measurement: it reads the served
    bytes, finds every run with no soft wrap opportunity of its own, and
    requires a class on the element or an ancestor that a loaded stylesheet
    declares `overflow-wrap`/`word-break` for. It cannot see specificity or
    computed width — the 390px browser measurement on the card is that half —
    but it fails when the break rule is dropped, which is the change that broke
    the page.
    """
    status, _content_type, body, _response = ctx.server.respond(
        "/timeline", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("timeline-token-wrap", "200 for /timeline", str(status))
    allowed = _break_classes([
        ctx.module_dir / "static" / "style.css",
        ctx.module_dir / "static" / "theme-2006.css",
        ctx.module_dir / "static" / "tooltip.css",
    ])
    walk = _LongTokenWalk()
    walk.feed(body.decode("utf-8"))
    if not walk.tokens:
        _fail("timeline-token-wrap", "at least one long token on /timeline",
              "none found — the page, or this scan, is blind")
    for token, stack in walk.tokens:
        if any(classes & allowed for _tag, classes in stack):
            continue
        tag, classes = stack[-1] if stack else ("html", set())
        where = f"<{tag} class=\"{' '.join(sorted(classes))}\">" if classes else f"<{tag}>"
        _fail("timeline-token-wrap",
              f"a break rule for the {len(token)}-character token "
              f"{token[:24]}… in {where}",
              "no class on the element or an ancestor carries "
              "overflow-wrap/word-break, so the browser cannot fold it and the "
              "page scrolls sideways at 390px")


# ------------------------------------------------------------ quality colours

# The client orders an item by a quality tier 0-7, and the tier's colour is the
# only channel that carries it: the name text does not say "legendary". Two
# tiers painted one hue is a page stating something false about the game
# (t_fca78319: legendary was epic's #8f2bd6 in the tokens and shared the epic
# rule in the tooltip). These are the eight class names the site ships.
QUALITY_TIERS = ("poor", "common", "uncommon", "rare", "epic", "legendary",
                 "artifact", "heirloom")
QUALITY_RULE = re.compile(r"\.q-([a-z]+)(?![a-z0-9-])")
QUALITY_TOKEN = re.compile(r"--nt-q-([a-z]+)\s*:\s*([^;]+);")
CSS_PROPERTY = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;]+);")
CSS_COLOUR = re.compile(r"(?:^|[;{])\s*color\s*:\s*([^;]+)")
HEX_COLOUR = re.compile(r"#[0-9a-f]{6}")


def _css_rules(text):
    """[(selector, declarations)] in file order, comments stripped.

    The sheets are flat at the rule level: an at-rule wraps rules and no rule
    nests in another, so splitting on `}` and taking the text after the last
    `{` of each chunk gives the innermost selector with its own body.
    """
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    rules = []
    for chunk in text.split("}"):
        if "{" not in chunk:
            continue
        head, declarations = chunk.rsplit("{", 1)
        selector = head.strip()
        if selector:
            rules.append((selector, declarations))
    return rules


def _css_custom_properties(rules):
    """The `:root` custom properties, first definition winning."""
    variables = {}
    for selector, declarations in rules:
        if ":root" not in selector:
            continue
        for name, value in CSS_PROPERTY.findall(declarations):
            variables.setdefault(name, value.strip())
    return variables


def _css_colour(value, variables, seen=()):
    """A declared value → '#rrggbb', following `var(--token)` chains.

    None when the tokens run out on something that is not six-digit hex, so a
    rule that stops carrying a colour is named rather than silently skipped.
    """
    value = value.strip()
    reference = re.fullmatch(r"var\(\s*(--[a-z0-9-]+)\s*\)", value)
    if reference:
        name = reference.group(1)
        if name in seen or name not in variables:
            return None
        return _css_colour(variables[name], variables, seen + (name,))
    value = value.lower()
    return value if HEX_COLOUR.fullmatch(value) else None


def _sheet_quality_colours(path, shared_variables=None):
    """{quality: [colour, ...]} from one sheet, in file order.

    Both spellings of the palette are read: a `.q-<quality>` rule (the page
    theme and the tooltip alike) and an `--nt-q-<quality>` token (the skin's
    mirror of the same values). A sheet that names a tier through either one is
    making the same claim about it. Tokens declared in another sheet arrive in
    `shared_variables`, so a lifted `color: var(--nt-q-poor)` resolves to the
    same answer the literal used to carry; the sheet's own definitions win.
    """
    rules = _css_rules(path.read_text(encoding="utf-8"))
    variables = dict(shared_variables or {})
    variables.update(_css_custom_properties(rules))
    colours = {}
    for selector, declarations in rules:
        tiers = {name for name in QUALITY_RULE.findall(selector)
                 if name in QUALITY_TIERS}
        if tiers:
            declaration = CSS_COLOUR.search(";" + declarations)
            if declaration is not None:
                colour = _css_colour(declaration.group(1), variables)
                if colour is not None:
                    for tier in tiers:
                        colours.setdefault(tier, []).append(colour)
        for name, value in QUALITY_TOKEN.findall(declarations):
            if name in QUALITY_TIERS:
                colour = _css_colour(value, variables)
                if colour is not None:
                    colours.setdefault(name, []).append(colour)
    return colours


def _quality_colour_problems(static):
    """Every way the shipped sheets break the tier rule, as named strings."""
    problems = []
    # A tier may name its colour through a token the sheet did not declare.
    # tokens.css owns the --nt-* palette, so give every sheet that map too;
    # otherwise a migrated `.q-*` rule reads as "no colour" for its tier.
    shared = _css_custom_properties(
        _css_rules((static / "tokens.css").read_text(encoding="utf-8")))
    sheets = {name: _sheet_quality_colours(static / name, shared)
              for name in ("theme-2006.css", "tokens.css", "tooltip.css")}
    # 1. A tier with no colour, or two tiers sharing one.
    for sheet, colours in sheets.items():
        missing = [tier for tier in QUALITY_TIERS if not colours.get(tier)]
        if missing:
            problems.append(f"{sheet}: no colour for {', '.join(missing)}")
        seen = {}
        for tier in QUALITY_TIERS:
            for colour in colours.get(tier, []):
                if colour in seen:
                    problems.append(f"{sheet}: {seen[colour]} and {tier} both "
                                    f"paint {colour}")
                else:
                    seen[colour] = tier
    # 2. One tooltip rule selecting two tiers at once gives the merged pair no
    #    hue of its own, whatever colour the rule carries. The whole selector
    #    is the rule: `q-epic, q-legendary` picks a tier per matching element,
    #    so it is one rule with two answers. The same class twice is fine.
    for selector, _declarations in _css_rules(
            (static / "tooltip.css").read_text(encoding="utf-8")):
        tiers = sorted({name for name in QUALITY_RULE.findall(selector)
                        if name in QUALITY_TIERS})
        if len(tiers) > 1:
            problems.append(f"tooltip.css: rule {selector.strip()!r} selects "
                            f"{' and '.join(tiers)} at once")
    # 3. The page theme's own tokens: the alias that made legendary purple.
    theme = _css_custom_properties(
        _css_rules((static / "theme-2006.css").read_text(encoding="utf-8")))
    legendary = _css_colour(theme.get("--legendary", ""), theme)
    epic = _css_colour(theme.get("--epic", ""), theme)
    if legendary is None or epic is None:
        problems.append("theme-2006.css: --legendary and --epic are not both "
                        "six-digit hex colours")
    elif legendary == epic:
        problems.append(f"theme-2006.css: --legendary and --epic both resolve "
                        f"to {epic}")
    return problems


def case_quality_colours(ctx):
    """Eight tiers, eight colours: a source parse, no browser.

    The colour is the only channel that carries an item's quality tier, so the
    page may not paint two tiers one hue (t_fca78319). Read from the served
    CSS: theme-2006.css, tokens.css and tooltip.css each give all eight
    qualities a distinct colour; no tooltip rule selects two quality classes at
    once — the merged `q-epic, q-legendary` rule is the defect this case exists
    for; and the theme's `--legendary` and `--epic` tokens differ. The tooltip
    is allowed its own lightened values, so the sheets are compared within
    themselves, never across. Computed browser values are the card's evidence;
    this is the half that runs in CI.
    """
    problems = _quality_colour_problems(ctx.module_dir / "static")
    if problems:
        _fail("quality-colours",
              "every sheet keeps the eight tiers distinct, one quality class "
              "per tooltip rule, and legendary its own token",
              "; ".join(problems))


# ------------------------------------------------------------- quality paint

# The ninth state: a quality value the client never recorded. `quality-colours`
# owns the eight hues, this case owns which values may wear one. `True` is here
# because `True == 1` in Python, so a boolean column value would otherwise be
# painted — and worded — as tier 1.
QUALITY_UNRECORDED = (None, "", 8, -1, 9, "3", True)
QUALITY_WORD = re.compile(r"\b(?:Poor|Common|Uncommon|Rare|Epic|Legendary|"
                          r"Artifact|Heirloom)\b")
# A literal that spells a quality class: a quote, then the prefix inside it.
# `f"q-{tier}"` and `"q-common"` both match; a prose `q-` in a comment, with no
# quote around it, does not.
QUALITY_CLASS_LITERAL = re.compile(r"""["'][^"'\n]*\bq-""")
# The one file and function allowed to spell it.
QUALITY_CLASS_OWNER = ("render/html.py", "def _quality_class(")

# The search box is the fifth surface, and its markup is built in the browser:
# the server emits the row and the script wears it. So the sweep asks
# `view.suggestions` over a copy of the fixture with the item's quality
# planted — the row `/suggest` would answer — and the script's wear of the row
# is a source contract. SQLite coerces "3" to 3 and True to 1, so those two
# unrecorded values never reach the box through a database; the helper's
# answer for them is claim 1's, and the row is that answer's carrier.
SUGGEST_PAINT_ITEM = 117
SUGGEST_PAINT_ABSENT = (None, "", 8, -1, 9)
# The wear, pinned from both sides: the script adds the row's class under the
# `q-` convention the sheets spell, and invents no tier of its own. A rename on
# either side goes red instead of quietly uncolouring the box.
SUGGEST_WEAR = re.compile(r'classList\.add\(\s*"q-"\s*\+\s*row\.class\s*\)')


def _suggest_box_row(ctx, db, quality):
    """The suggest box's item row for one planted item quality, or None.

    The quality is planted in a copy of the read model and the term is the
    item's own id — the path a pure-number search takes — so the row is what
    `/suggest` answers for it, class field and all, as the server emits it.
    """
    conn = sqlite3.connect(db)
    try:
        conn.execute("UPDATE r_items SET quality = ? WHERE id = ?",
                     (quality, SUGGEST_PAINT_ITEM))
        conn.commit()
    finally:
        conn.close()
    read = ctx.search.connect(db)
    try:
        rows = ctx.view.suggestions(read, str(SUGGEST_PAINT_ITEM))
    finally:
        read.close()
    return next((row for row in rows if row.get("kind") == "items"), None)


def _tier_class_tokens(markup):
    """The `q-` class tokens of every class attribute in the markup."""
    tokens = []
    for value in re.findall(r'class="([^"]*)"', markup):
        tokens.extend(token for token in value.split()
                      if token.startswith("q-"))
    return tokens


def _paint_tooltip(ctx, quality):
    """The hover card for one quality value, through the two owners.

    Built by `view.item_tooltip` and drawn by the one renderer, so the tier word
    and the tier class are whichever those two produce — the seam the defect sat
    on, not a hand-assembled block that could diverge from it.
    """
    blocks = ctx.view.item_tooltip(
        {"item": {"name": "Mystery Shard", "quality": quality}})
    return ctx.html.render(blocks, fragment=True)


def _quality_surfaces(ctx, quality):
    """[(surface, markup)] — every renderer that can paint a tier.

    Four, all through `render`: the tooltip's name (where the defect was found),
    a page's own title, a turn's title (the answer's page block) and a table
    cell. The case asks the renderer instead of grepping today's source, so a
    renderer that grows its own answer for a quality is caught when it is
    written, not when someone remembers to look.
    """
    page = ctx.html.render([{"kind": "page", "title": "paint",
                             "heading": "Mystery Shard", "quality": quality}])
    title = re.search(r"<h1\b[^>]*>.*?</h1>", page, re.S)
    if title is None:
        _fail("quality-paint", "a page title for the paint harness", page[:200])
    return (
        ("tooltip", _paint_tooltip(ctx, quality)),
        ("page-title", title.group(0)),
        ("turn-title", ctx.html.render(
            [{"kind": "turn", "line": "item 1",
              "blocks": [{"kind": "page", "heading": "Mystery Shard",
                          "quality": quality}]}], fragment=True)),
        ("table-cell", ctx.html.render(
            [{"kind": "section", "title": "Paint", "columns": ["Name"],
              "rows": [[{"text": "Mystery Shard", "quality": quality}]]}],
            fragment=True)),
    )


def _quality_class_literals(module_dir):
    """Every source line that spells a quality class: [(file, line, text)]."""
    hits = []
    for path in sorted(Path(module_dir).rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        relative = path.relative_to(module_dir).as_posix()
        for number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1):
            if QUALITY_CLASS_LITERAL.search(line):
                hits.append((relative, number, line.strip()))
    return hits


def _quality_class_span(module_dir):
    """(first, last) line of the class helper's body, or None when absent."""
    path = Path(module_dir) / QUALITY_CLASS_OWNER[0]
    lines = path.read_text(encoding="utf-8").splitlines()
    start = None
    for number, line in enumerate(lines, 1):
        if line.startswith(QUALITY_CLASS_OWNER[1]):
            start = number
            continue
        if start is not None and line.startswith("def "):
            return start, number - 1
    if start is not None:
        return start, len(lines)
    return None


def _paint_quote(markup):
    return ": " + markup.strip()[:240]


def case_quality_paint(ctx):
    """An unrecorded quality wears no tier — it is not a neighbour's tier.

    `quality_class(None)` answered "common", so a row whose quality the client
    never recorded was painted white with `q-common` beside it: the client's
    tier 1, invented by the renderer. That is the legendary-purple bug with a
    different trigger (t_fca78319, t_a24dd080), and the fix is the same shape:
    the absence of a tier is not a tier.

    Five claims: the helper answers "" for every value that is not 0-7; no
    renderer paints a class or a tier word for one (the honest spelling of "not
    recorded" is `data-quality=""`, no class at all); every 0-7 still paints
    its own class and word, so this cannot be bought by deleting the tier; the
    search box's row wears the tier's class name and the absence wears none,
    and its script wears the row under the `q-` convention; and the one place a
    `q-` class is spelled is the helper, so a second renderer cannot grow its
    own.
    """
    problems = []
    # 1. The helper's own answer, for every value that is not a tier.
    for value in QUALITY_UNRECORDED:
        got = ctx.view.quality_class(value)
        if got:
            problems.append(f"quality_class({value!r}) is {got!r}, not ''")
    # 2. No renderer paints a class or a tier word for one.
    for value in QUALITY_UNRECORDED:
        for surface, markup in _quality_surfaces(ctx, value):
            classes = _tier_class_tokens(markup)
            if classes:
                problems.append(f"{surface} paints {', '.join(classes)} for "
                                f"quality={value!r}" + _paint_quote(markup))
            word = QUALITY_WORD.search(markup)
            if word:
                problems.append(f"{surface} calls quality={value!r} "
                                f"{word.group(0)!r}" + _paint_quote(markup))
    # 3. Every tier the client does record still paints its class and its word,
    #    taken from the two tables that own them: the class order the sheets
    #    paint (`QUALITY_TIERS`) and the words the client's values map to.
    for value in range(len(QUALITY_TIERS)):
        tier = QUALITY_TIERS[value]
        word = ctx.search.QUALITY_NAMES[value]
        for surface, markup in _quality_surfaces(ctx, value):
            if f"q-{tier}" not in _tier_class_tokens(markup):
                problems.append(
                    f"{surface} does not paint q-{tier} for quality={value}"
                    + _paint_quote(markup))
        tooltip = _paint_tooltip(ctx, value)
        for needle, what in ((f'data-quality="{word}"', "the tier name"),
                             (f">{word}<", "the tier word in its own line")):
            if needle not in tooltip:
                problems.append(f"tooltip loses {what} {word!r} for "
                                f"quality={value}" + _paint_quote(tooltip))
    # 4. One owner for the class spelling, and no second one anywhere.
    hits = _quality_class_literals(ctx.module_dir)
    span = _quality_class_span(ctx.module_dir)
    if not hits:
        problems.append("no source spells a quality class at all, so this "
                        "scan is blind")
    for relative, number, line in hits:
        inside = (span is not None and relative == QUALITY_CLASS_OWNER[0]
                  and span[0] <= number <= span[1])
        if not inside:
            problems.append(f"{relative}:{number} spells a quality class "
                            f"outside {QUALITY_CLASS_OWNER[0]}'s "
                            f"{QUALITY_CLASS_OWNER[1]!r}: {line}")
    # 5. The search box: the row wears the tier's class name, and the absence
    #    wears none. The box is drawn in the browser from the row the server
    #    emits, so the surface is that row — asked of `view.suggestions` over a
    #    copy of the fixture with the item's quality planted — and the script's
    #    wear of it is a source contract: a rename on either side goes red
    #    instead of quietly uncolouring the box.
    with tempfile.TemporaryDirectory(prefix="suggest-paint-") as tmp:
        db = str(Path(tmp) / "read.db")
        shutil.copyfile(ctx.read_db, db)
        for value in SUGGEST_PAINT_ABSENT:
            row = _suggest_box_row(ctx, db, value)
            if row is None:
                problems.append(f"the suggest box answers no item row for "
                                f"quality={value!r}")
            elif row.get("class") != "":
                problems.append(f"the suggest box's row for quality={value!r} "
                                f"wears {row.get('class')!r}, not the honest "
                                f"absence")
        for value in range(len(QUALITY_TIERS)):
            tier = QUALITY_TIERS[value]
            row = _suggest_box_row(ctx, db, value)
            got = row.get("class") if row is not None else None
            if got != tier:
                problems.append(f"the suggest box's row for quality={value} "
                                f"wears {got!r}, not {tier!r}")
    # The card's own example: Thunderfury is quality 5 and wears legendary.
    read = ctx.search.connect(ctx.read_db)
    try:
        rows = ctx.view.suggestions(read, "thunder")
    finally:
        read.close()
    item = next((row for row in rows if row.get("kind") == "items"), None)
    if item is None or item.get("class") != QUALITY_TIERS[5]:
        problems.append("the box's row for 'thunder' does not wear "
                        f"{QUALITY_TIERS[5]!r} for Thunderfury")
    for row in rows:
        if row.get("kind") != "items" and row.get("class") != "":
            problems.append(f"the suggest box's {row.get('kind')} row wears "
                            f"{row.get('class')!r}, not the honest absence — "
                            f"a kind with no quality to paint")
    script_status, _, script, _ = ctx.server.respond(
        "/static/suggest.js", {}, ctx.read_db, ctx.read_db)
    if script_status != 200:
        problems.append(f"suggest.js is not served: {script_status}")
    else:
        text = script.decode("utf-8")
        if not SUGGEST_WEAR.search(text):
            problems.append("the suggest box's script does not wear the row's "
                            "class under the q- convention")
        word = QUALITY_WORD.search(text)
        if word:
            problems.append(f"the suggest box's script invents a tier of its "
                            f"own: {word.group(0)!r}")
    if problems:
        _fail("quality-paint",
              "an unrecorded quality wears no tier class and no tier word "
              "while 0-7 keep theirs, the search box's row wears the tier "
              "with them, and the one class spelling lives in the helper",
              "; ".join(problems))


# ---------------------------------------------------------------- roadmap

ROADMAP_STATES = ("shipped", "building", "next", "considering", "shelved")
ROADMAP_THEME_SECTION = re.compile(
    r'<section class="roadmap__theme" data-roadmap-theme="([^"]+)">')
ROADMAP_ITEM = re.compile(
    r'<li class="roadmap__item" data-roadmap-state="([^"]*)">(.*?)</li>', re.S)
ROADMAP_ROUTE = re.compile(r'<a class="roadmap__route" href="([^"]*)">')
ROADMAP_TEXT = re.compile(r'<span class="roadmap__route">([^<]*)</span>')
ROADMAP_CONDITION = re.compile(r'<span class="roadmap__condition">([^<]*)</span>')
ROADMAP_NO_ROUTE = "\u2014"
ROADMAP_MARKET_MODULES = frozenset({"wow-auction"})
ROADMAP_MARKET_CONDITION = "answers from a pinned auction snapshot"
ROADMAP_CARD = re.compile(r"\bt_[0-9a-f]{8}\b")
# The defect the self-test plants: a shipped item with no route is a shipped
# item the page cannot point at, and the case must fail naming it.
ROADMAP_CANARY = "a canary capability shipped with no route"
# A date is anything a reader would take as one: an ISO day or month, a month
# name, or a quarter. The page refuses all of them — the order is editorial and
# the state is answered by the snapshot, so a date here would be a promise.
ROADMAP_DATE = re.compile(
    r"\b\d{4}-\d{2}(?:-\d{2})?\b|\b(?:January|February|March|April|May|June|"
    r"July|August|September|October|November|December)\b|\bQ[1-4]\s*\d{4}\b")


def _roadmap_modules(ctx):
    """capability -> module, from the matrix, read here rather than asked of the
    page: a case that used the page's own reader would agree with a page that
    misread the file."""
    text = (Path(ctx.module_dir) / "CAPABILITIES.md").read_text(encoding="utf-8")
    rows, inside = {}, False
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            inside = False
            continue
        cells = [cell.strip().strip("`").strip()
                 for cell in stripped.strip("|").split("|")]
        if not inside:
            inside = len(cells) == 6 and cells[0] == "capability"
            continue
        if all(cell and set(cell) <= {"-", ":"} for cell in cells):
            continue
        if len(cells) == 6:
            rows[cells[0]] = cells[1]
    return rows


def _roadmap_files(ctx):
    """(the doc beside the module, the snapshot inside it)."""
    module = Path(ctx.module_dir)
    return module.parent / "docs" / "roadmap.md", module / "data" / "roadmap.json"


def _roadmap_doc_facts(text):
    """([(key, title)], [(name, reason)]) read from the doc, in file order.

    Deliberately not `view.roadmap_document`: a case that asks the page's own
    reader what the doc says would agree with a page that misread it.
    """
    themes, not_doing, section = [], [], None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("## Theme: "):
            key, _dash, title = stripped[len("## Theme: "):].partition("\u2014")
            themes.append((key.strip(), title.strip()))
            section = "theme"
        elif stripped == "## Not doing":
            section = "not-doing"
        elif stripped.startswith("- ") and section == "not-doing":
            name, _dash, reason = stripped[2:].partition("\u2014")
            not_doing.append((name.strip(), reason.strip()))
    return themes, not_doing


def case_roadmap_page(ctx):
    """`/roadmap`: the doc's themes and order, drawn with the committed states.

    Five claims, all read from the rendered bytes. Every theme in
    docs/roadmap.md is a section in doc order; a state is one of five words;
    only a shipped item carries its route, and it is the snapshot's route byte
    for byte; no card id and no date reaches the page; and Not doing is drawn
    with each reason when the doc has one. The snapshot is not byte-goldened on
    purpose: it moves on every refresh, and a frozen page would be refrozen into
    agreeing with whatever data happened to be committed.
    """
    status, content_type, body, _ = ctx.server.respond(
        "/roadmap", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("roadmap-page", "200 for /roadmap", f"{status} {body[:200]!r}")
    if content_type != "text/html; charset=utf-8":
        _fail("roadmap-page", "text/html; charset=utf-8", content_type)
    doc_path, snapshot_path = _roadmap_files(ctx)
    for path in (doc_path, snapshot_path):
        if not path.is_file():
            _fail("roadmap-page", "a committed input", f"missing at {path}")
    themes, not_doing = _roadmap_doc_facts(doc_path.read_text(encoding="utf-8"))
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    text = body.decode("utf-8")

    drawn = ROADMAP_THEME_SECTION.findall(text)
    if drawn != [key for key, _title in themes]:
        _fail("roadmap-page",
              f"the doc's theme keys, in doc order {[key for key, _ in themes]}",
              str(drawn))
    for key, title in themes:
        if f'<h2 class="roadmap__title">{escape_text(title)}</h2>' not in text:
            _fail("roadmap-page", f"{title!r} as the heading under {key!r}",
                  "not on the page")

    expected = snapshot.get("items") or []
    modules = _roadmap_modules(ctx)
    items = ROADMAP_ITEM.findall(text)
    if len(items) != len(expected):
        _fail("roadmap-page", f"{len(expected)} item(s) drawn", str(len(items)))
    for number, (item, (state, chunk)) in enumerate(zip(expected, items), 1):
        capability = str(item.get("capability") or "")
        label = capability[:50]
        if escape_text(capability) not in chunk:
            _fail("roadmap-page", f"item {number} ({label!r}) shows the matrix's words",
                  chunk[:240])
        if state not in ROADMAP_STATES:
            _fail("roadmap-page", f"item {number} ({label!r}) in one of {ROADMAP_STATES}",
                  state)
        if state != item.get("state"):
            _fail("roadmap-page",
                  f"item {number} ({label!r}) drawn as {item.get('state')!r}", state)
        hrefs = ROADMAP_ROUTE.findall(chunk)
        # A visible route is text in the page (already escaped once); an href is
        # an attribute (escaped once too). Compare each in its own form.
        named = [unescape(value) for value in ROADMAP_TEXT.findall(chunk)]
        route = item.get("route")
        if state != "shipped":
            if hrefs:
                _fail("roadmap-page",
                      f"item {number} ({label!r}) is {state} and carries no link",
                      str(hrefs))
            continue
        if not route:
            _fail("roadmap-page",
                  f"item {number} ({label!r}) is shipped with a route",
                  "the snapshot carries none")
        drawn = escape_text(str(route))
        module = modules.get(capability)
        linkable = (drawn not in ("", ROADMAP_NO_ROUTE) and "{" not in drawn
                    and module not in ROADMAP_MARKET_MODULES)
        if linkable:
            if hrefs != [drawn]:
                _fail("roadmap-page",
                      f"item {number} ({label!r}) links its route {route!r}",
                      str(hrefs))
        else:
            if hrefs:
                _fail("roadmap-page",
                      f"item {number} ({label!r}) has no page to link and "
                      f"carries one: {hrefs[0]!r}", str(hrefs))
            if named != [str(route)]:
                _fail("roadmap-page",
                      f"item {number} ({label!r}) names its route {route!r} as text",
                      str(named))
            market = (drawn and drawn != ROADMAP_NO_ROUTE and "{" not in drawn
                      and module in ROADMAP_MARKET_MODULES)
            conditions = [unescape(value)
                          for value in ROADMAP_CONDITION.findall(chunk)]
            if market and conditions != [ROADMAP_MARKET_CONDITION]:
                _fail("roadmap-page",
                      f"item {number} ({label!r}) names the market book it "
                      "answers from", str(conditions))

    card = ROADMAP_CARD.search(text)
    if card:
        _fail("roadmap-page", "no card id on the page", card.group(0))
    date = ROADMAP_DATE.search(text)
    if date:
        _fail("roadmap-page", "no date on the page", date.group(0))

    if not_doing:
        if ">Not doing<" not in text:
            _fail("roadmap-page", "the Not doing heading", "missing")
        for name, reason in not_doing:
            for field in (name, reason):
                if escape_text(field) not in text:
                    _fail("roadmap-page",
                          f"the Not doing entry {name[:40]!r} with its reason",
                          escape_text(field)[:200])
    elif ">Not doing<" in text:
        _fail("roadmap-page", "no Not doing section when the doc has none",
              "one is drawn")

    again_status, _, again, _ = ctx.server.respond(
        "/roadmap", {}, ctx.read_db, ctx.read_db)
    if again_status != status or again != body:
        _fail("roadmap-page", "the same bytes twice", "the page moved between reads")


def case_stats_dashboard(ctx):
    """`/stats`: every figure recomputed from the fixture DB, and proved by its link.

    The expectation is counted here with raw SQL over the fixture read
    model — never through `search.counts`, the meta stamp, or the view —
    and each figure is then required on the page as its exact row bytes:
    label linked to its own `?figure=` result, count in the next cell.
    Distributions must arrive in count-desc, label-asc order; the printed
    snapshot stamp must be the fixture's `read_model_meta.built_at`; and
    the recomputed totals must reconcile with the meta `counts` the model
    recorded for itself.

    The link is the receipt, so HTTP 200 is not enough: resolving each
    figure's `?figure=` link must land on the page's `stats-proof` JSON
    surface whose entry for that figure returns a count equal to the
    independently recomputed figure. A link to a name search, another
    figure's result or a stale number turns the case red. An emptied copy
    of the fixture must draw the explicit 0-records state at that stamp,
    with no facet section dressed up over nothing. Determinism: the same
    bytes twice.
    """
    from urllib.parse import parse_qs, quote as url_quote, urlsplit

    conn = sqlite3.connect(f"file:{ctx.read_db}?mode=ro", uri=True)
    try:
        meta = dict(conn.execute(
            "SELECT key, value FROM read_model_meta").fetchall())
        totals = {}
        for kind, table in (("items", "r_items"), ("quests", "r_quests"),
                            ("npcs", "r_npcs"), ("spells", "r_spells"),
                            ("sets", "r_sets")):
            totals[kind] = conn.execute(
                f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        quality_names = {0: "Poor", 1: "Common", 2: "Uncommon", 3: "Rare",
                         4: "Epic", 5: "Legendary", 6: "Artifact",
                         7: "Heirloom"}

        def ordered(rows):
            return sorted(rows, key=lambda row: (-row[2], row[0].casefold(),
                                                 row[0]))

        quality = ordered([
            ((quality_names.get(value, f"quality {value}")
              if value is not None else "quality not recorded"),
             quality_names.get(value), count)
            for value, count in conn.execute(
                "SELECT quality, COUNT(*) FROM r_items GROUP BY quality")])
        classes = ordered([
            ((value or "item class not recorded"), value or None, count)
            for value, count in conn.execute(
                "SELECT item_class, COUNT(*) FROM r_items"
                " GROUP BY item_class")])
        professions = ordered([
            ((value or "profession not recorded"), value or None, count)
            for value, count in conn.execute(
                "SELECT profession, COUNT(*) FROM r_sets"
                " GROUP BY profession")])
        priced, started = conn.execute(
            "SELECT COUNT(sell_price_copper), COUNT(starts_quest)"
            " FROM r_items").fetchone()
    finally:
        conn.close()
    recorded = json.loads(meta.get("counts") or "{}")
    for kind, count in totals.items():
        if recorded.get(kind) != count:
            _fail("stats-dashboard",
                  f"meta counts[{kind!r}] reconciles with a live count",
                  f"meta {recorded.get(kind)!r} vs counted {count!r}")

    def figure_key(kind, label):
        return f"{kind}/{label}"

    def href(kind, label):
        return "/stats?figure=" + url_quote(figure_key(kind, label), safe="")

    def needle(label, facet, kind, count):
        return (f'<a href="{escape_text(href(kind, label))}" '
                f'class="item-link">{escape_text(label)}</a></td>'
                f"<td>{count}</td>")

    def proof_of(page_body):
        """The /stats JSON surface, parsed from one resolved link's result."""
        match = re.search(
            r'<script type="application/json" id="stats-proof">(.*?)</script>',
            page_body.decode("utf-8", "replace"), re.S)
        if not match:
            _fail("stats-dashboard", "the /stats JSON proof surface",
                  "no id=\"stats-proof\" island on the linked result")
        try:
            payload = json.loads(match.group(1))
        except ValueError as exc:
            _fail("stats-dashboard", "the /stats JSON proof surface parses",
                  f"{exc}: {match.group(1)[:200]!r}")
        if not isinstance(payload, dict):
            _fail("stats-dashboard", "the /stats JSON proof surface is an object",
                  repr(payload)[:200])
        return payload

    coverage = [("Items with a recorded sell price", None, priced),
                ("Items with no recorded sell price", None,
                 totals["items"] - priced),
                ("Items that start a quest", None, started)]
    sections = [
        (("Items", "items"), ("Quests", "quests"), ("NPCs", "npcs"),
         ("Spells", "spells"), ("Sets", "sets")),
        tuple(quality), tuple(classes), tuple(coverage), tuple(professions),
    ]
    # Totals rows carry labels, not facets.
    section_rows = [
        [(label, None, kind, totals[kind]) for label, kind in sections[0]],
        [(label, facet, "items", count) for label, facet, count in quality],
        [(label, facet, "items", count) for label, facet, count in classes],
        [(label, facet, "items", count) for label, facet, count in coverage],
        [(label, facet, "sets", count)
         for label, facet, count in professions],
    ]

    status, content_type, body, _ = ctx.server.respond(
        "/stats", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("stats-dashboard", "200 for /stats", f"{status} {body[:200]!r}")
    if content_type != "text/html; charset=utf-8":
        _fail("stats-dashboard", "text/html; charset=utf-8", content_type)
    text = body.decode("utf-8")
    stamp = meta.get("built_at") or ""
    if not stamp or stamp not in text:
        _fail("stats-dashboard", f"the snapshot stamp {stamp!r} printed",
              "not on the page")
    for rows in section_rows:
        last = -1
        for label, facet, kind, count in rows:
            key = figure_key(kind, label)
            link = href(kind, label)
            row_text = needle(label, facet, kind, count)
            position = text.find(row_text)
            if position < 0:
                _fail("stats-dashboard",
                      f"row {label!r} ({count}) linked to {link!r}",
                      "not on the page")
            if position < last:
                _fail("stats-dashboard",
                      f"row {label!r} in count-desc, label-asc order",
                      "out of order")
            last = position
            split = urlsplit(link)
            figure = (parse_qs(split.query).get("figure") or [""])[0]
            if split.path != "/stats" or figure != key:
                _fail("stats-dashboard",
                      f"row {label!r} ({count}) links to its own figure result",
                      f"{link!r} names {figure!r}, not {key!r}")
            probe, _, probe_body, _ = ctx.server.respond(
                split.path, parse_qs(split.query), ctx.read_db, ctx.read_db)
            if probe != 200:
                _fail("stats-dashboard",
                      f"proving result {link!r} answers 200", str(probe))
            figures = (proof_of(probe_body).get("figures") or {})
            result = figures.get(figure)
            if not isinstance(result, dict) or result.get("count") != count:
                _fail("stats-dashboard",
                      f"figure {figure!r} resolves to the recomputed count {count}",
                      f"the linked result returned {result!r}")

    again_status, _, again, _ = ctx.server.respond(
        "/stats", {}, ctx.read_db, ctx.read_db)
    if again_status != status or again != body:
        _fail("stats-dashboard", "the same bytes twice",
              "the page moved between reads")

    # The empty model: every r_* table emptied in a copy of the fixture.
    with tempfile.TemporaryDirectory() as tmp:
        empty_db = Path(tmp) / "read.db"
        shutil.copyfile(ctx.read_db, empty_db)
        econn = sqlite3.connect(str(empty_db))
        try:
            for table in ("r_items", "r_quests", "r_npcs", "r_spells",
                          "r_sets"):
                econn.execute(f"DELETE FROM {table}")
            econn.commit()
        finally:
            econn.close()
        status, _, body, _ = ctx.server.respond(
            "/stats", {}, empty_db, empty_db)
        if status != 200:
            _fail("stats-dashboard", "200 for /stats over an empty model",
                  f"{status} {body[:200]!r}")
        text = body.decode("utf-8")
        if "0 records" not in text:
            _fail("stats-dashboard", "the explicit 0-records state",
                  "not on the page")
        if stamp not in text:
            _fail("stats-dashboard",
                  f"the 0-records state at snapshot {stamp!r}",
                  "the stamp is absent")
        if "Item quality" in text or "Item classes" in text:
            _fail("stats-dashboard",
                  "no facet sections over an empty model",
                  "a facet section is drawn")


def case_view_completeness(ctx):
    for schema in EXPECTED_SCHEMAS:
        if schema not in ctx.view.SCHEMAS:
            _fail("view-completeness", f"schema {schema!r} mapped", "missing")
    conn = ctx.search.connect(ctx.read_db)
    try:
        item = ctx.search.item(conn, GOLDEN_ITEM)
        sources = ctx.search.item_sources(conn, GOLDEN_ITEM)
        npc = ctx.search.npc(conn, 5827)
        counts = ctx.search.counts(conn)
    finally:
        conn.close()
    documents = {
        "search-results": {"term": "thunder", "items": [], "quests": [],
                           "npcs": [], "counts": counts, "built_at": ""},
        "item-page": {"item": item, "sources": sources, "counts": counts,
                      "built_at": ""},
        "item-tooltip": {"item": item},
        "quest-page": ctx.quest.answer(ctx.read_db, GOLDEN_ITEM),
        "npc-page": {"npc": npc, "detail": None, "loot": [], "vendor": [],
                     "quests": [], "name_matches": 1, "counts": counts,
                     "built_at": ""},
        "set-page": {"set": {"set_id": "1", "name": "The Gladiator",
                             "required_skill": "0", "required_skill_rank": "0",
                             "item_ids_json": "[11729]",
                             "required_skill_name": None},
                     "pieces": [{"id": 11729, "name": "Savage Gladiator Helm",
                                 "quality": 3, "item_level": 57, "slot": "Head",
                                 "row": True}],
                     "pieces_status": "ok",
                     "bonuses": [{"threshold": 2, "spell_id": "1301126",
                                  "spell_name": "Resist Fear 08",
                                  "spell_row": True}],
                     "counts": counts, "built_at": ""},
        "spell-page": {"spell": {"spell_id": "1022", "name": "Blessing of Protection",
                                 "subtext": "Rank 1", "description": "for $d",
                                 "duration_ms": "6000", "cooldown_ms": "0",
                                 "base_level": "10", "max_level": "0",
                                 "category_id": "20",
                                 "category_name": "Invulnerability (Other)",
                                 "dispel": "Magic", "mechanic": "invulnerable"},
                       "effects": [{"effect_index": "0", "effect_type": "6",
                                    "effect_item_id": "0", "base_points": "0",
                                    "item": None, "item_row": False}],
                       "grants": [{"set_id": "1", "threshold": "3",
                                   "set_name": "The Gladiator"}],
                       "counts": counts, "built_at": ""},
        "character-page": ctx.character.load("ada-lovelace",
                                           ctx.character_fixture),
        "leveling-plan": {"level": 48, "faction": "Alliance", "character": None,
                          "route": {"status": "refused",
                                    "refused": "quest_state_required", "detail": ""},
                          "quests": {"status": "refused",
                                     "refused": "quest_state_required", "detail": ""},
                          "refusals": [{"code": "quest_state_required",
                                        "text": "no quest log", "detail": ""}],
                          "counts": {}, "built_at": ""},
        "quest-endpoints": {"ids": [3371], "endpoints": [], "unresolved": [],
                            "refusals": [{"code": "ids_required",
                                          "text": "no ids", "detail": ""}],
                            "counts": {}, "built_at": ""},
        "wow-auction-plan/1": plan_fixture.document(ctx.server, ctx.auction),
        "wow-auction-report/1": plan_fixture.document(
            ctx.server, ctx.auction, ctx.server.REPORT_SCRIPT),
        "addon-install": {},
        "about-page": {},
        "thanks-page": ctx.credits.load(),
        "how-page": {},
        "gaps-page": {},
        "roadmap-page": {
            "snapshot": json.loads(
                _roadmap_files(ctx)[1].read_text(encoding="utf-8")),
            "doc": _roadmap_files(ctx)[0].read_text(encoding="utf-8"),
        },
        "stats-dashboard/1": {
            "totals": [{"label": "Items", "facet": None, "kind": "items",
                        "count": 15}],
            "quality": [{"label": "Rare", "facet": "Rare", "kind": "items",
                         "count": 5}],
            "item_classes": [], "coverage": [], "sets_by_profession": [],
            "empty": False, "absent": [], "counts": counts, "built_at": "",
        },
        "chat-page": {"turns": [{"line": "item 868",
                                 "blocks": [{"kind": "notice", "text": "gone"}]}],
                      "cap": 20},
        "not-found": {"what": "item", "id": 999999, "counts": counts,
                      "built_at": ""},
        "unavailable": {"notice": "gone", "counts": {}, "built_at": ""},
    }
    # The refusal shape shares the plan schema, so it is rendered here too: a
    # document with ok=False must still be a page, not an exception. This is the
    # engine's own refusal, produced by dispatching a request it will not take.
    documents["wow-auction-plan/1 (refused)"] = plan_fixture.document(
        ctx.server, ctx.auction,
        query=plan_fixture.visitor_query(character="Not A Slug"))
    for schema, document in documents.items():
        try:
            blocks = ctx.view.blocks(schema.split(" ")[0], document)
            rendered = ctx.html.render(blocks,
                                       fragment=(schema == "item-tooltip"))
        except Exception as exc:
            _fail("view-completeness", f"{schema} renders", repr(exc))
        if not blocks or not rendered:
            _fail("view-completeness", f"{schema} produces blocks", "empty")
    try:
        ctx.view.blocks("no-such-schema", {})
    except KeyError:
        pass
    else:
        _fail("view-completeness", "an unknown schema id raises",
              "it returned blocks")
    try:
        ctx.html.render([{"kind": "no-such-block"}], fragment=True)
    except KeyError:
        pass
    else:
        _fail("view-completeness", "an unknown block kind raises",
              "it rendered")


def case_tooltip(ctx):
    status, _, body, _ = ctx.server.respond(f"/item/{GOLDEN_ITEM}/tooltip", {},
                                         ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("tooltip", "200 for the golden tooltip", str(status))
    if not text.lstrip().startswith('<div class="wow-tooltip"'):
        _fail("tooltip", "a tooltip fragment", text[:200])
    if "<html" in text:
        _fail("tooltip", "no page shell in the fragment", "found <html")
    if "Ardent Custodian" not in text:
        _fail("tooltip", "the item name", text[:200])
    missing, _, _, _ = ctx.server.respond("/item/999999/tooltip", {},
                                       ctx.read_db, ctx.read_db)
    if missing != 404:
        _fail("tooltip", "404 for an unknown item", str(missing))


ABOUT_SYNC = re.compile(r'<p class="about__sync">(.*?)</p>', re.S)


def _about_sync_line(text):
    """The statement the page makes about its portrait, or None."""
    match = ABOUT_SYNC.search(text)
    return None if match is None else match.group(1)


def case_about_page(ctx):
    """/about: one editable source, a cached crop, and no database.

    Five claims. The page answers with both databases absent. Its prose is the
    TOML file verbatim, so the words cannot live in Python and cannot be
    generated at render time. The portrait is the cached crop and a named 404
    when this host has no cache (the page then says so instead of drawing a
    broken frame). The nameplate's level, race and class are the armory
    snapshot's, so the plate cannot say 60 beside a level-51 character. And the
    one line about the render's age is the cache's own `fetched_at` stamp: the
    case re-stamps the sidecar and reads the page again, so a sentence hardcoded
    in Python or in the TOML fails here instead of ageing into a lie.
    """
    missing = ctx.fixture / "about-no-database.db"
    with tempfile.TemporaryDirectory(prefix="about-renders-") as tmp:
        os.environ["NOTTHOTT_RENDERS"] = tmp
        try:
            status, _, body, _ = ctx.server.respond("/about", {}, missing, missing)
            if status != 200:
                _fail("about-page", "200 for /about with no database", str(status))
            text = body.decode("utf-8")
            content = ctx.view.about_content()
            for paragraph in content["paragraphs"]:
                if f"<p>{escape_text(str(paragraph))}</p>" not in text:
                    _fail("about-page",
                          "every paragraph comes from the one content file",
                          f"missing {paragraph[:60]!r}")
            if "about__render" in text:
                _fail("about-page", "no portrait before the cache exists",
                      "the page drew an image element")
            if "not cached on this host" not in text:
                _fail("about-page", "the missing cache is named, not drawn",
                      text[:600])
            # The line under the portrait states the render's age, so a host
            # with no render has nothing to state and must not state a cadence
            # either: an interval here would promise a refresh no job performs.
            if _about_sync_line(text) is not None:
                _fail("about-page", "no portrait age before a cache exists",
                      _about_sync_line(text))
            status, _, _, _ = ctx.server.respond("/about/portrait.png", {},
                                                 missing, missing)
            if status != 404:
                _fail("about-page", "404 for the portrait with no cache",
                      str(status))
            state = ctx.view.character_state.load(content["character"])
            identity = (state or {}).get("identity") or {}
            if identity.get("level") and f"Level {identity['level']}" not in text:
                _fail("about-page",
                      "the nameplate level is the armory snapshot's",
                      text[:600])

            cache = Path(tmp)
            (cache / f"{content['character']}.png").write_bytes(ABOUT_TINY_PNG)
            sidecar = cache / f"{content['character']}.json"
            sidecar.write_text(
                json.dumps({"width": 359, "height": 652,
                            "fetched_at": "2026-01-02T03:04:05+00:00"}),
                encoding="utf-8")
            status, _, body, _ = ctx.server.respond("/about", {}, missing, missing)
            text = body.decode("utf-8")
            if status != 200:
                _fail("about-page", "200 for /about with a cached render", str(status))
            for needle in ('class="about__render"', 'src="/about/portrait.png"',
                           'width="359"', 'height="652"'):
                if needle not in text:
                    _fail("about-page", f"the cached render draws {needle}", text[:600])
            if "not cached on this host" in text:
                _fail("about-page", "a cached render removes the missing note",
                      text[:600])
            # The statement about the portrait is the sidecar's stamp: the cache
            # is the only thing on this host that knows when the picture was
            # taken, and `character_render.refresh` rewrites it on every fetch.
            line = _about_sync_line(text)
            if line is None or "2026-01-02 03:04 UTC" not in line:
                _fail("about-page", "the portrait states its cache's fetch stamp",
                      line or text[:600])
            # Re-stamp the cache and the sentence must move with it. A statement
            # that survives a new sidecar is a claim about this page, not about
            # the render, and would be wrong the moment it was written.
            sidecar.write_text(
                json.dumps({"width": 359, "height": 652,
                            "fetched_at": "2025-11-12T23:45:10+00:00"}),
                encoding="utf-8")
            status, _, body, _ = ctx.server.respond("/about", {}, missing, missing)
            text = body.decode("utf-8")
            line = _about_sync_line(text)
            if line is None or "2025-11-12 23:45 UTC" not in line:
                _fail("about-page", "the portrait line follows the cache's stamp",
                      line or text[:600])
            if "2026-01-02" in text:
                _fail("about-page", "a re-stamped cache replaces the old stamp",
                      text[:600])
            cadence = re.search(r"\b(hourly|daily|weekly|nightly)\b", text, re.I)
            if cadence:
                _fail("about-page", "no cadence claim without a named job",
                      cadence.group(0))
            # A cache with no sidecar has no stamp to state. The page names that
            # absence; borrowing a time would be the same lie in a new shape.
            sidecar.unlink()
            status, _, body, _ = ctx.server.respond("/about", {}, missing, missing)
            text = body.decode("utf-8")
            line = _about_sync_line(text)
            if line is None or "fetch time not recorded" not in line:
                _fail("about-page", "a cache with no stamp states no age",
                      line or text[:600])
            status, content_type, body, _ = ctx.server.respond(
                "/about/portrait.png", {}, missing, missing)
            if status != 200 or content_type != "image/png" or body != ABOUT_TINY_PNG:
                _fail("about-page", "the portrait route serves the cached PNG bytes",
                      f"{status} {content_type} {len(body)} bytes")
        finally:
            os.environ.pop("NOTTHOTT_RENDERS", None)

    css = (ctx.module_dir / "static" / "style.css").read_text(encoding="utf-8")
    for needle, why in (
        # The approved dissolve (owner, 2026-12-04): the gradient starts at 42%
        # and finishes at 82%, inside the transparent padding, so the bust
        # dissolves into the paper instead of ending in a hard line.
        ("mask-image: linear-gradient(to bottom, #000 42%",
         "the portrait dissolves from 42%"),
        ("transparent 82%)", "the fade finishes inside the padding"),
        ("grid-template-columns: minmax(0, 44%) minmax(0, 1fr)",
         "the render/text split"),
        ("@media (max-width: 900px)", "the stack under 900px"),
    ):
        if needle not in css:
            _fail("about-page", why,
                  "missing from static/style.css or static/tokens.css")
    # A token only helps if the portrait still applies a mask at all.
    if "mask-image:" not in css:
        _fail("about-page", "the portrait carries a mask",
              "no mask-image in static/style.css")


# ---------------------------------------------------------------- method pages

# A repository path named in prose. Anchored on a root directory, so a number in
# a sentence ("1,161 tables") is never read as a claim about a file, and the
# punctuation a sentence adds is trimmed before the path is looked up.
REPO_PATH = re.compile(
    r"\b(?:docs|testing|wow-site|wow-sync|wow-auction|wow-leveling|wow-timeline|"
    r"wow-talents|wow-character|wow-learning|wow-assistant|vendor|lab|"
    r"\.github)/[A-Za-z0-9_./-]+")
PROMISE = re.compile(r"\bcoming\s+soon\b", re.I)
NOT_YET_CARD = re.compile(r"\bt_[0-9a-f]{8}\b")


def _claimed_paths(paragraphs, sources=()):
    """Repo paths a written page claims, in the order it names them."""
    found = []
    for text in list(paragraphs) + list(sources):
        for match in REPO_PATH.finditer(str(text)):
            path = match.group(0).rstrip(".,;:)")
            if path not in found:
                found.append(path)
    return found


def _check_claims(case, ctx, sections, text):
    """Every path a written page claims is in the checkout and on the page.

    `sections` is [(paragraphs, sources)] as the content file carries them. A
    claim whose file is gone is the one kind of lie this site cannot afford, so
    the path is both looked up and required in the rendered bytes — a path in
    the TOML that a builder stopped drawing is also a claim the page no longer
    makes and no longer proves.
    """
    checked = 0
    for paragraphs, sources in sections:
        for path in _claimed_paths(paragraphs, sources):
            checked += 1
            if not (ROOT / path).exists():
                _fail(case, f"the path {path!r} this page names is in the "
                            "checkout", "missing")
            if escape_text(path) not in text:
                _fail(case, f"the page draws the path it claims, {path!r}",
                      text[:400])
    if not checked:
        _fail(case, "at least one file or gate named on the page", "none")


def case_prove_page(ctx):
    """Construction only: exact key, named refusals, projected facts and trust."""
    def read(page=None, claim=None):
        query = {}
        if page is not None:
            query["page"] = [page]
        if claim is not None:
            query["claim"] = [claim]
        status, _, body, _ = ctx.server.respond(
            "/prove", query, ctx.read_db, ctx.read_db)
        if status != 200:
            _fail("prove-page", "a readable construction summary", str(status))
        return body.decode("utf-8")
    text = read("/item/19019")
    projection = ctx.receipts.load(ctx.module_dir / "data/receipts.json")
    entry = projection["pages"]["item-page"]
    for value in [entry["module"], *entry["capabilities"],
                  *entry["entry_points"], *entry["gates"]]:
        if escape_text(value, quote=True) not in text:
            _fail("prove-page", f"projected construction value {value}", text[:400])
    if "The page for /item/19019" not in text or "<table" in text:
        _fail("prove-page", "the exact entity before sources, not a table", text[:400])
    for sentence in (
        "Client data is first-party evidence because",
        "The read model is first-party-derived evidence where",
        "The knowledge base is community evidence where",
        "The world dump is first-party-derived evidence because",
    ):
        if sentence not in text:
            _fail("prove-page", sentence, "missing trust explanation")
    for page, claim, reason in (("/nope", None, "unknown_page"),
                                (None, None, "page_required"),
                                ("/item/19019", "damage", "claim_not_supported"),
                                ("https://example.com/item/19019", None, "unknown_page"),
                                ("/item/19019/extra", None, "unknown_page"),
                                ("http://[", None, "unknown_page"),
                                ("/item/not-an-id", None, "unknown_page"),
                                ("/item/19019", "", "claim_not_supported")):
        refused = read(page, claim)
        if reason not in refused or "Pages with construction receipts" not in refused:
            _fail("prove-page", f"{reason} with the provable index", refused[:400])
        if refused.count(">Prove It</a>") != 1:
            _fail("prove-page", "one shell link even when nothing can be proved", refused[:400])
    # The claim is part of the key, never silently replaced by the default.
    if read("/item/19019", "how-made") == read("/item/19019", "damage"):
        _fail("prove-page", "distinct supported and unsupported claims", "identical")
    for route in projection["pages"]["item-page"]["routes"]:
        if not ctx.receipts.proof_document(route).get("receipt"):
            _fail("prove-page", "a usable construction index link", route)
    pending = dict(projection, pending={"parked": {
        "routes": ["/parked"], "state": "not-yet"}})
    if ctx.receipts.proof_document("/parked", projection=pending).get("reason") != "page_not_shipped":
        _fail("prove-page", "a distinct pending-page reason", "wrong reason")
    report = ctx.receipts.proof_document("/plan?report=1")
    if (report.get("receipt") or {}).get("schema") != "wow-auction-report/1":
        _fail("prove-page", "fixed query facets select the report receipt", str(report))
    hostile = read('/<script>alert("x")</script>', '<img src=x onerror=alert(1)>')
    if '<script>alert' in hostile or '<img src=x' in hostile:
        _fail("prove-page", "escaped page and claim input", "raw markup")
    if text != read("/item/19019"):
        _fail("prove-page", "byte-stable construction receipt", "changed")


def case_prove_golden(ctx):
    _check_golden(ctx, "prove-golden")


def case_how_page(ctx):
    """`/how`: the method, and a file or a gate behind every claim.

    The page has no database in front of it, so it answers with both absent.
    Every paragraph is the content file's, verbatim; every repository path the
    prose names exists in the checkout and is drawn in the bytes; and the page
    links the known gaps page, because a method page that does not say where
    the limits are is only half the claim. Two fetches are byte-identical,
    because the page carries no clock and no request input.
    """
    missing = ctx.fixture / "how-no-database.db"
    status, _, body, _ = ctx.server.respond("/how", {}, missing, missing)
    if status != 200:
        _fail("how-page", "200 for /how with no database", str(status))
    text = body.decode("utf-8")
    content = ctx.view.how_content()
    for section in content["sections"]:
        for paragraph in section["paragraphs"]:
            needle = f"<p>{escape_text(ctx.view._paragraph(paragraph))}</p>"
            if needle not in text:
                _fail("how-page", "every paragraph is the content file's, verbatim",
                      f"missing {paragraph[:60]!r}")
    _check_claims("how-page", ctx,
                  [(section["paragraphs"], ()) for section in content["sections"]],
                  text)
    for path in ("testing/no_model_gate.py", "docs/data-precedence.md"):
        if path not in text:
            _fail("how-page", f"the gate or dataset it rests on, {path}", "missing")
    if 'href="/gaps"' not in text:
        _fail("how-page", "a link to the known gaps page", text[:400])
    promise = PROMISE.search(text)
    if promise:
        _fail("how-page", "no promise the gates do not enforce", promise.group(0))
    again_status, _, again, _ = ctx.server.respond("/how", {}, missing, missing)
    if again_status != status or again != body:
        _fail("how-page", "the same bytes twice", "the page moved between reads")


def _manifest_rows(ctx):
    """Every row of the capability matrix, as dicts, read from the file.

    The `not-yet` list and the gaps agreement case both read this, from
    `CAPABILITIES.md` itself rather than from the view that draws it: a view
    that dropped a row would also drop it from any expectation built through
    the view.
    """
    header = ("capability", "module", "entry point", "schema id", "route", "status")
    rows, inside = [], False
    text = (ctx.module_dir / "CAPABILITIES.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            inside = False
            continue
        cells = [cell.strip().strip("`").strip()
                 for cell in stripped.strip("|").split("|")]
        if tuple(cells) == header:
            inside = True
            continue
        if not inside:
            continue
        if all(cell and set(cell) <= {"-", ":"} for cell in cells):
            continue
        if len(cells) != 6:
            continue
        capability, module, entry, schema, route, status = cells
        rows.append({"capability": capability, "module": module,
                     "entry": entry, "schema": schema, "route": route,
                     "status": status})
    return rows


def _manifest_not_yet(ctx):
    """[(capability, reason, card)] for every `not-yet` row, read from the file.

    Read here rather than through `view.not_yet_rows()`: the page's claim is
    that it draws the matrix, so asking the view what the matrix says proves
    nothing — a view that drops a row would also drop it from the expectation.
    The reason is the row's entry-point cell with its backticks and the leading
    dash dropped, exactly as the page renders it.
    """
    found = []
    for row in _manifest_rows(ctx):
        status = row["status"]
        if not status.startswith("not-yet"):
            continue
        card = status[len("not-yet"):].strip()
        reason = " ".join(row["entry"].replace("`", "").split())
        if reason.startswith("\u2014 "):
            reason = reason[2:]
        found.append((row["capability"],
                      reason or "no reason is recorded for this row",
                      card or "no card recorded"))
    return found


def case_gaps_page(ctx):
    """`/gaps`: every `not-yet` row, with its reason and its card.

    The rows are the module's own `CAPABILITIES.md`, parsed twice: once by the
    view that draws them and once here, from the file. A row the page drops, a
    reason it shortens and a card it invents all fail, and so does a gap
    softened into a promise — the one thing the page may not do. Each written
    gap's `Recorded in` line is on the page and each path in it exists.
    """
    missing = ctx.fixture / "gaps-no-database.db"
    # The pinned canary market, not the host's cache: the freshness half of the
    # page is an engine read, so a gate that left it on the host's live data
    # would compare two clocks and prove nothing.
    status, _, body, _ = ctx.server.respond("/gaps", {}, missing, missing,
                                            auction=ctx.auction)
    if status != 200:
        _fail("gaps-page", "200 for /gaps with no database", str(status))
    text = body.decode("utf-8")
    content = ctx.view.gaps_content()
    rows = _manifest_not_yet(ctx)
    if rows:
        for column in ctx.view.GAPS_COLUMNS:
            if escape_text(column) not in text:
                _fail("gaps-page", f"the column {column!r}", "missing")
        for capability, reason, card in rows:
            for field in (capability, reason, card):
                if escape_text(field) not in text:
                    _fail("gaps-page", f"the {field[:40]!r} of {capability[:40]!r}",
                          escape_text(field)[:200])
            if not NOT_YET_CARD.search(card):
                _fail("gaps-page", "a card id on every not-yet row", card)
    elif ctx.view.GAPS_EMPTY not in text:
        _fail("gaps-page", "a matrix with no unbuilt row says so",
              "the page drew neither a row nor the notice")
    _check_claims("gaps-page", ctx,
                  [(section["paragraphs"], section["sources"])
                   for section in content["sections"]], text)
    for section in content["sections"]:
        line = "Recorded in: " + ", ".join(section["sources"])
        if escape_text(line) not in text:
            _fail("gaps-page", f"the evidence line for {section['id']!r}", line)
    promise = PROMISE.search(text)
    if promise:
        _fail("gaps-page", "no gap softened into a promise", promise.group(0))
    again_status, _, again, _ = ctx.server.respond("/gaps", {}, missing, missing,
                                                   auction=ctx.auction)
    if again_status != status or again != body:
        _fail("gaps-page", "the same bytes twice", "the page moved between reads")


# A paragraph that names a capability has to say what its row in the matrix
# carries, because `/gaps` opens with the claim that its list cannot drift from
# `CAPABILITIES.md`. A section opts in by declaring the rows it is about
# (`capabilities = [...]`): a schema id, a route as the matrix prints it, or
# the capability cell verbatim. The declaration is not a bypass: prose that
# names a route or a schema id the section did not declare fails too, so a new
# sentence cannot mention a capability and skip the agreement.
GAP_NOT_YET = re.compile(r"\bnot[\s-]+yet\b")
GAP_SHIPPED = re.compile(r"\bshipped\b")
GAP_MISSING = "\u2014"


def _natural_marker(text):
    """A regex for an identifier in prose, with no word glued to its edges."""
    return re.compile(r"(?<![\w-])" + re.escape(text) + r"(?![\w-])")


def _gap_markers(row):
    """The names a paragraph could use for this row: route, schema id, card."""
    markers = []
    route = row["route"]
    if route and route != GAP_MISSING:
        head = route.split("?", 1)[0].split("{", 1)[0]
        if len(head) >= 4:
            markers.append(("route", head))
    schema = row["schema"]
    if schema and schema != GAP_MISSING:
        markers.append(("schema id", schema))
    if row["status"].startswith("not-yet"):
        card = row["status"][len("not-yet"):].strip()
        if card:
            markers.append(("card id", card))
    return markers


def _gap_names(text, marker):
    kind, token = marker
    if kind == "route" and token.endswith("/"):
        return token in text
    return _natural_marker(token).search(text) is not None


def _gap_state(row):
    """[(what the prose must say, pattern)] for the row's status, or None."""
    if row["status"] == "shipped":
        return [("the word 'shipped'", GAP_SHIPPED)]
    if row["status"].startswith("not-yet"):
        card = row["status"][len("not-yet"):].strip()
        required = [("the words 'not-yet'", GAP_NOT_YET)]
        if card:
            required.append((f"the card {card}", _natural_marker(card)))
        return required
    return None


def case_gaps_matrix_agreement(ctx):
    """`/gaps` prose states the state its capability rows carry.

    The page says its list cannot drift from the capability matrix. That claim
    covers the written sections too: a section declares the matrix rows it is
    about, every declared row is named in at least one of its paragraphs, and
    each paragraph that names it carries its state — `shipped`, or `not-yet`
    and the card id. A paragraph that names a route or a schema id the section
    did not declare fails, so silence is not a way to opt out. The declared
    rows are read from the TOML (never through the view) and the states from
    `CAPABILITIES.md`, so a stale sentence cannot pass by agreeing with itself.
    """
    case = "gaps-matrix-agreement"
    source = ctx.module_dir / "content" / "gaps.toml"
    if not source.is_file():
        _fail(case, "the editable gaps source", _display(source))
    content = tomllib.loads(source.read_text(encoding="utf-8"))
    rows = _manifest_rows(ctx)
    if not rows:
        _fail(case, "a capability matrix to agree with", "no rows")
    checked = 0
    for section in content.get("sections") or []:
        section_id = str(section.get("id") or "?")
        paragraphs = [" ".join(str(paragraph).split())
                      for paragraph in section.get("paragraphs") or []]
        declared = set()
        for name in section.get("capabilities") or []:
            name = str(name)
            hits = [row for row in rows
                    if name in (row["capability"], row["schema"], row["route"])]
            if not hits:
                _fail(case, f"section {section_id!r} names a row that exists: "
                            f"{name!r}", "no capability, schema id or route")
            if len(hits) > 1:
                _fail(case, f"section {section_id!r} names one row for {name!r}",
                      f"{len(hits)} matrix rows match")
            row = hits[0]
            declared.add(id(row))
            required = _gap_state(row)
            if required is None:
                _fail(case, f"{row['capability']!r} carries a state the page "
                            "can restate", row["status"])
            markers = _gap_markers(row)
            if not markers:
                _fail(case, f"{row['capability']!r} can be named in prose",
                      "its row carries no route, schema id or card")
            naming = [text for text in paragraphs
                      if any(_gap_names(text, marker) for marker in markers)]
            if not naming:
                _fail(case, f"section {section_id!r} names {row['capability']!r} "
                            "in its prose", "the declaration names nothing")
            for text in naming:
                for what, pattern in required:
                    if not pattern.search(text):
                        _fail(case, f"section {section_id!r} says "
                                    f"{row['capability']!r} is "
                                    f"{row['status']!r}: {what}", text[:240])
                checked += 1
        for text in paragraphs:
            for row in rows:
                if id(row) in declared:
                    continue
                markers = _gap_markers(row)
                if any(_gap_names(text, marker) for marker in markers):
                    _fail(case, f"section {section_id!r} declares every "
                                f"capability it names, not {row['capability']!r}",
                          text[:240])
    if not checked:
        _fail(case, "a gaps section that names a capability",
              "no section declares one")


# ---------------------------------------------------------------- thanks

# A credit is drawn as `<dt><a href=... rel="noopener noreferrer">name</a></dt>`;
# the gate reads the page back through that one shape so it compares names and
# links, not the section's furniture.
CREDIT_TERM = re.compile(
    r'<dt><a href="([^"]+)" rel="noopener noreferrer">(.*?)</a></dt>')


def _thanks_page_text(ctx):
    """(status, body) for `/thanks` with both databases absent."""
    missing = ctx.fixture / "thanks-no-database.db"
    status, _, body, _ = ctx.server.respond("/thanks", {}, missing, missing)
    return status, body, missing


def _credit_sections(text):
    """[[(href, name)]] — the page's credit sections, in the order it drew them."""
    out = []
    for chunk in text.split('<section class="credits">')[1:]:
        body = chunk.split("</section>")[0]
        out.append(CREDIT_TERM.findall(body))
    return out


def case_thanks_page(ctx):
    """`/thanks`: the ledger's rows, in the ledger's order, from a projection.

    The page needs no database, so it answers with both absent. The committed
    projection is byte-for-byte what the ledger builds today, which is what
    makes the page the ledger's human face instead of a second copy of it. The
    three sections are the ledger's sections in the page's fixed order, and a
    section's rows are that section's rows in file order: nothing is added,
    dropped, reordered or said twice. Deleting a row from the ledger changes the
    page and leaves the rest in order — the canary that gives the first claim
    teeth. No digit on the page comes from anywhere but the ledger or the prose
    file, so a count nobody can check cannot appear.
    """
    status, body, _missing = _thanks_page_text(ctx)
    if status != 200:
        _fail("thanks-page", "200 for /thanks with no database", str(status))
    text = body.decode("utf-8")

    ledger = ROOT / "ATTRIBUTION.md"
    projection = ctx.module_dir / "data" / "credits.json"
    ok, message = ctx.credits.check(projection, ledger)
    if not ok:
        _fail("thanks-page", "the committed projection is what the ledger builds",
              message)
    document = ctx.credits.load(projection)

    drawn = _credit_sections(text)
    if len(drawn) != len(ctx.credits.SECTIONS):
        _fail("thanks-page", f"{len(ctx.credits.SECTIONS)} credit sections",
              f"{len(drawn)} section(s) on the page")
    for section_id, rows in zip(ctx.credits.SECTIONS, drawn):
        expected = [(escape_text(row["href"], quote=True),
                     escape_text(row["name"], quote=True))
                    for row in document["sections"][section_id]]
        if rows != expected:
            _fail("thanks-page",
                  f"{section_id!r} draws the ledger's rows in the ledger's order",
                  f"{rows[:3]}... vs {expected[:3]}...")
    shown = [name for section in drawn for _href, name in section]
    if len(shown) != len(set(shown)):
        _fail("thanks-page", "no credit is drawn twice", str(shown))
    for name in document.get("not_shown") or []:
        # Drawn as a credit term, not merely mentioned: the ledger's other rows
        # name paths, and a mention is not a credit (the `vendor/` row says so
        # in its own words). The page's credits are the `<dt>` terms.
        if escape_text(name, quote=True) in {term for section in drawn
                                             for _href, term in section}:
            _fail("thanks-page", f"{name!r} is ledger-only", "it is drawn as a credit")

    # The page is the projection plus the prose file and nothing else: a second
    # request is the same bytes, and every paragraph in that file is on it.
    _again_status, again, _ = _thanks_page_text(ctx)
    if again != body:
        _fail("thanks-page", "two requests draw the same bytes",
              "the page moved between requests")
    content = ctx.view.thanks_content()
    paragraphs = [content["intro"], content["closing"]]
    paragraphs += [section["intro"] for section in content["sections"]]
    for paragraph in paragraphs:
        line = " ".join(str(paragraph).split())
        if escape_text(line, quote=True) not in text:
            _fail("thanks-page", "every paragraph is the prose file's verbatim",
                  f"missing {line[:70]!r}")
    closing = " ".join(str(content["closing"]).split()).lower()
    for needle in ("gap", "question", "case", "refusal"):
        if needle not in closing:
            _fail("thanks-page", f"the closing says how to get on it ({needle})",
                  closing[:200])

    # A number on the page has to be a number the ledger or the prose gave us.
    prose = " ".join(str(part) for part in
                     [content["title"], content["subhead"], content["intro_title"],
                      content["intro"], content["closing_title"], content["closing"]])
    prose += " ".join(str(section[key]) for section in content["sections"]
                      for key in ("id", "title", "intro"))
    allowed = set(re.findall(r"\d+", ledger.read_text(encoding="utf-8")))
    allowed |= set(re.findall(r"\d+", prose))
    # The footer's release identity is a version string from its own
    # projection, not a number the thanks ledger or its prose gave us. Exclude
    # that one paragraph; every other digit on the page still has to reconcile.
    without_release = re.sub(r'<p class="release">.*?</p>', " ", text, flags=re.S)
    visible = unescape(re.sub(r"<[^>]+>", " ", without_release))
    stray = sorted(set(re.findall(r"\d+", visible)) - allowed)
    if stray:
        _fail("thanks-page", "every number on the page is read from the ledger",
              f"stray {stray}")

    # The canary. Delete one row from a copy of the ledger, build the projection
    # again, draw the page: the row is gone, the rest keep their order, and the
    # bytes are not the page we just checked. A page that did not follow the
    # ledger would be identical here.
    ledger_text = ledger.read_text(encoding="utf-8")
    victim = document["sections"]["data"][3]
    lines = ledger_text.splitlines(keepends=True)
    kept = [line for line in lines if victim["href"] not in line]
    if len(kept) != len(lines) - 1:
        _fail("thanks-page", f"exactly one ledger row names {victim['href']}",
              f"{len(lines) - len(kept)} row(s)")
    trimmed_text = "".join(kept)
    trimmed = ctx.credits.build(trimmed_text)
    trimmed_page = ctx.html.render(ctx.view.blocks("thanks-page", trimmed))
    if trimmed_page == text:
        _fail("thanks-page", "deleting a row from the ledger changes the page",
              "the page is byte-identical")
    if escape_text(victim["name"], quote=True) in trimmed_page:
        _fail("thanks-page", "the deleted row leaves the page", victim["name"])
    survivors = [row["name"] for row in trimmed["sections"]["data"]]
    expected_survivors = [row["name"] for row in document["sections"]["data"]
                          if row["name"] != victim["name"]]
    if survivors != expected_survivors:
        _fail("thanks-page", "the rows after the deleted one keep their order",
              f"{survivors} vs {expected_survivors}")

    # And a ledger edit that was not rebuilt is refused rather than served.
    with tempfile.TemporaryDirectory(prefix="thanks-stale-") as tmp:
        stale_ledger = Path(tmp) / "ATTRIBUTION.md"
        stale_ledger.write_text(trimmed_text, encoding="utf-8")
        stale_projection = Path(tmp) / "credits.json"
        stale_projection.write_text(ctx.credits.projection_text(document),
                                    encoding="utf-8")
        ok, message = ctx.credits.check(stale_projection, stale_ledger)
    if ok:
        _fail("thanks-page", "a stale projection is refused",
              f"check accepted it: {message}")


def case_thanks_golden(ctx):
    """The page is byte-compared: no clock, no order but the ledger's."""
    status, body, _missing = _thanks_page_text(ctx)
    if status != 200:
        _fail("thanks-golden", "200 for /thanks", str(status))
    _compare_golden(ctx, "thanks-golden", body)


def case_http_smoke(ctx):
    server = ctx.server.make_server("127.0.0.1", 0, ctx.read_db, ctx.read_db,
                                    quiet=True,
                                    character_dir=ctx.character_fixture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        for path, expected_status, needle in (
            ("/", 200, b"Search"),
            ("/search?q=custodian", 200, b"Ardent Custodian"),
            ("/about", 200, b"About the webmaster"),
            ("/thanks", 200, b"The data"),
            ("/item/868", 200, b"Dropped by"),
            ("/item/868/tooltip", 200, b"wow-tooltip"),
            ("/quest/868", 200, b"Objectives"),
            ("/quest/999999", 404, b"No quest"),
            ("/character/ada-lovelace", 200, b"Professions and skills"),
            ("/character/grace-hopper", 200, b"The armory has no quest log"),
            ("/character/nobody-here", 404, b"Not found"),
            ("/static/style.css", 200, b"--gold"),
            ("/static/tooltip.js", 200, b"data-item-id"),
            ("/healthz", 200, b"ok"),
            ("/static/../server.py", 404, b""),
            ("/nope", 404, b"Not found"),
            ("/item/999999", 404, b"No item"),
        ):
            status, _, body = _get(port, path)
            if status != expected_status:
                _fail("http-smoke", f"{expected_status} for {path}",
                      f"{status} {body[:160]!r}")
            if needle and needle not in body:
                _fail("http-smoke", f"{needle!r} in {path}", body[:200])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def case_unavailable(ctx):
    missing = ctx.fixture / "does-not-exist.db"
    status, _, body, _ = ctx.server.respond("/search", {"q": ["thunder"]},
                                            missing, missing)
    if status != 503:
        _fail("unavailable", "503 for a missing read model", str(status))
    if b"The read model is unavailable" not in body:
        _fail("unavailable", "a named refusal page", body[:200])
    for path in ("/item/868", "/item/868/tooltip"):
        status, _, body, _ = ctx.server.respond(path, {}, missing, missing)
        if status != 503:
            _fail("unavailable", f"503 for {path} with no database", str(status))
    if missing.exists():
        _fail("unavailable", "a missing database stays missing",
              f"the server created {missing}")
    for path in ("/static/style.css", "/healthz"):
        status, _, _, _ = ctx.server.respond(path, {}, missing, missing)
        if status != 200:
            _fail("unavailable", f"{path} does not need the database", str(status))


# The four committed documents the site indexes directly, and the one field
# each probe removes. The path the reader must name is the document first
# (`timeline:ledger`), and the dotted key the page is told to fix second.
SHAPE_DOCUMENTS = (
    # (document, module attribute to point at a scratch copy, route, extra
    #  respond() keyword, the key whose removal must be reported)
    ("timeline:ledger", "TIMELINE_DOCUMENT", "/timeline", {}, "builds[1].build"),
    ("talents:document", "TALENTS_DIR", "/talents", {}, "tiers[0].rank"),
    ("roadmap:snapshot", "ROADMAP_DOCUMENT", "/roadmap", {}, "items[0].state"),
    ("character:ada-lovelace", None, "/character/ada-lovelace", {}, None),
)


def _notice_text(body):
    """The page's notice paragraph, so two notices can be compared as words."""
    match = re.search(r'<p class="notice">([^<]{1,600})</p>', body.decode("utf-8"))
    return match.group(1) if match else ""


def _shape_scratch(ctx, scratch):
    """One scratch copy per committed dataset, each with a required key removed."""
    copies = {}

    timeline = json.loads(ctx.server.TIMELINE_DOCUMENT.read_text(encoding="utf-8"))
    timeline["builds"][1].pop("build")
    copies["TIMELINE_DOCUMENT"] = scratch / "timeline.json"
    copies["TIMELINE_DOCUMENT"].write_text(json.dumps(timeline), encoding="utf-8")

    talents_source = ctx.server._talents_path()
    if talents_source is None:
        _fail("shape-vs-host", "a committed talent document", "none under TALENTS_DIR")
    talents = json.loads(talents_source.read_text(encoding="utf-8"))
    talents["tiers"][0].pop("rank")
    talents_dir = scratch / "talents"
    talents_dir.mkdir()
    (talents_dir / talents_source.name).write_text(json.dumps(talents), encoding="utf-8")
    copies["TALENTS_DIR"] = talents_dir

    roadmap = json.loads(ctx.server.ROADMAP_DOCUMENT.read_text(encoding="utf-8"))
    roadmap["items"][0].pop("state")
    copies["ROADMAP_DOCUMENT"] = scratch / "roadmap.json"
    copies["ROADMAP_DOCUMENT"].write_text(json.dumps(roadmap), encoding="utf-8")

    state = scratch / "character-state"
    shutil.copytree(ctx.character_fixture, state)
    quests_path = state / "ada-lovelace" / "ada-completed-quests.json"
    if not quests_path.is_file():
        _fail("shape-vs-host", "the fixture character's quest file",
              f"missing at {quests_path}")
    quests = json.loads(quests_path.read_text(encoding="utf-8"))
    quests.pop("quests")
    quests_path.write_text(json.dumps(quests), encoding="utf-8")
    copies["character_dir"] = state
    return copies


def case_shape_vs_host(ctx):
    """A malformed committed document is answered as itself, not as the host.

    Three facts, in the order a request meets them. One document per committed
    dataset (timeline ledger, talents document, roadmap snapshot, character
    folder) loses a required key in a scratch copy: the page must be a 503 that
    names the document and the key, and it must not borrow the read-model
    sentence. The same read model, genuinely unreadable, must still answer
    "The read model is unavailable on this host." — the two diagnoses are
    different sentences, not one sentence with a variable. And every committed
    document in this tree must pass the declaration the reader holds it to, so
    the build gate and the request path cannot disagree about well-shaped.
    """
    scratch = Path(tempfile.mkdtemp(prefix="shape-vs-host-"))
    restore = {}
    # The committed paths, read before any probe points a module at a scratch
    # copy: the build half must check the tree, not the probe.
    originals = {attribute: getattr(ctx.server, attribute)
                 for _, attribute, _, _, _ in SHAPE_DOCUMENTS if attribute is not None}
    try:
        copies = _shape_scratch(ctx, scratch)
        for document, attribute, route, extra, key in SHAPE_DOCUMENTS:
            if attribute is None:
                args = {"character_dir": copies["character_dir"]}
                key = "ada-completed-quests.json.quests"
            else:
                restore.setdefault(attribute, getattr(ctx.server, attribute))
                setattr(ctx.server, attribute, copies[attribute])
                args = {}
            status, _, body, _ = ctx.server.respond(
                route, {}, ctx.read_db, ctx.read_db, **args, **extra)
            text = body.decode("utf-8")
            if status != 503:
                _fail("shape-vs-host", f"503 for a malformed {document}", str(status))
            if document not in text:
                _fail("shape-vs-host", f"the page names {document}", text[:300])
            if key not in text:
                _fail("shape-vs-host", f"the page names the missing key {key}",
                      text[:300])
            if "The read model is unavailable" in text:
                _fail("shape-vs-host",
                      f"a malformed {document} is not reported as an unavailable host",
                      _notice_text(body))

        # The host branch keeps its own words. Same status, different sentence.
        missing = ctx.fixture / "shape-vs-host-missing.db"
        host_notices = []
        for route, query in (("/item/868", {}), ("/search", {"q": ["thunder"]})):
            status, _, body, _ = ctx.server.respond(route, query, missing, missing)
            text = body.decode("utf-8")
            if status != 503:
                _fail("shape-vs-host", f"503 for {route} with no read model", str(status))
            notice = _notice_text(body)
            if notice != "The read model is unavailable on this host.":
                _fail("shape-vs-host", "the read-model sentence, word for word", notice)
            if "well-shaped" in text:
                _fail("shape-vs-host", "the host branch never diagnoses a document",
                      notice)
            host_notices.append(notice)
        if missing.exists():
            _fail("shape-vs-host", "a missing database stays missing",
                  f"the server created {missing}")

        # Every committed document, through the same declaration the reader uses.
        counts = {"timeline": 0, "talents": 0, "roadmap": 0, "character": 0}

        def held(name, path, spec, family):
            try:
                document = json.loads(Path(path).read_text(encoding="utf-8"))
            except ValueError as error:
                _fail("shape-vs-host", f"{_display(path)} parses as JSON", str(error))
            try:
                ctx.shape.check(name, document, spec)
            except ctx.shape.DocumentShapeError as error:
                _fail("shape-vs-host", f"{name} is the shape the reader declares",
                      error.notice())
            counts[family] += 1

        held("timeline:ledger", originals["TIMELINE_DOCUMENT"], ctx.shape.TIMELINE,
             "timeline")
        ledger_dir = Path(originals["TIMELINE_DOCUMENT"]).parent / "timeline"
        for path in sorted(ledger_dir.glob("*.json")):
            spec = (ctx.shape.TIMELINE_SERVER if path.name == "server.json"
                    else ctx.shape.TIMELINE_LEDGER)
            held("timeline:ledger:" + path.stem, path, spec, "timeline")
        for path in sorted(Path(originals["TALENTS_DIR"]).glob("talents-*.json")):
            held("talents:document", path, ctx.shape.TALENTS, "talents")
        held("roadmap:snapshot", originals["ROADMAP_DOCUMENT"], ctx.shape.ROADMAP,
             "roadmap")
        folders = [folder for folder in sorted(Path(ctx.character_fixture).iterdir())
                   if folder.is_dir()]
        committed = Path(ctx.module_dir).resolve().parent / "wow-character"
        if committed.is_dir():
            folders.extend(folder for folder in sorted(committed.iterdir())
                           if folder.is_dir())
        for folder in folders:
            for path in sorted(folder.glob("*.json")):
                if path.name.endswith("-completed-quests.json"):
                    spec = ctx.shape.CHARACTER_QUESTS
                elif path.name.endswith("-reputations.json"):
                    spec = ctx.shape.CHARACTER_REPUTATIONS
                elif path.name.startswith("wow-armory-"):
                    spec = ctx.shape.CHARACTER_ARMORY
                else:
                    continue
                held(f"character:{folder.name}", path, spec, "character")
        for family, count in counts.items():
            if not count:
                _fail("shape-vs-host", f"a committed {family} document in this tree",
                      "none found, so the check is blind")
    finally:
        for attribute, value in restore.items():
            setattr(ctx.server, attribute, value)
        shutil.rmtree(scratch, ignore_errors=True)


def _vendored_modules(ctx):
    """The import names the vendoring manifest allows. Nothing installed."""
    manifest_path = ctx.module_dir.parent / "vendor" / "MANIFEST.json"
    if not manifest_path.is_file():
        return set()
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return set()
    names = set()
    for entry in manifest.get("entries") or []:
        module = str(entry.get("python_module") or "").strip()
        if module:
            names.add(module.split(".")[0])
    return names


def case_imports(ctx):
    allowed = set(sys.stdlib_module_names) | LOCAL_MODULES | _vendored_modules(ctx)
    violations = []
    for path in sorted(ctx.module_dir.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            _fail("imports", f"{path.name} parses", repr(exc))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name.split(".")[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            for name in names:
                if name not in allowed:
                    violations.append(f"{path.relative_to(ctx.module_dir)}:{node.lineno}: {name}")
    if violations:
        _fail("imports", "stdlib, local modules and the vendored manifest only",
              "; ".join(violations))


# ---------------------------------------------------------------- leveling

@contextmanager
def _env(**values):
    """Set env for one request; the leveling CLIs inherit the process env."""
    saved = {key: os.environ.get(key) for key in values}
    try:
        for key, value in values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = str(value)
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _leveling_page(ctx, query=None, **env):
    with _env(**env):
        status, _, body, _ = ctx.server.respond("/plan/leveling", query or {},
                                                ctx.read_db, ctx.read_db)
    return status, body.decode("utf-8")


def _turnins_page(ctx, query=None, **env):
    with _env(**env):
        status, _, body, _ = ctx.server.respond("/plan/turnins", query or {},
                                                ctx.read_db, ctx.read_db)
    return status, body.decode("utf-8")


def case_leveling_route(ctx):
    """A level alone reaches the route; the quest half refuses by name."""
    status, text = _leveling_page(ctx, {"level": ["48"]}, NOTTHOTT_HOME=GPS_CANARY)
    if status != 200:
        _fail("leveling-route", "200 for a level-only plan", f"{status} {text[:300]}")
    for needle in ("Leveling plan", "99-canary", "135,100", "2,054,900",
                   'data-refusal="quest_state_required"'):
        if needle not in text:
            _fail("leveling-route", f"{needle!r} on the level-only page", text[:600])
    # The fixture host holds a dump-backed character named `canary`. A level-only
    # request must not read it: that would answer a stranger with the operator's
    # quest log. Its open quests are the proof the log was not consulted.
    if "900001" in text or "Canary Seeds" in text:
        _fail("leveling-route",
              "no other character's quest log on a level-only request",
              "the fixture character's open quests reached the page")
    if "Traceback" in text:
        _fail("leveling-route", "no traceback", text[:400])


def case_leveling_quests(ctx):
    """A supplied character turns the open-quest list on, from its own file."""
    status, text = _leveling_page(
        ctx, {"level": ["48"], "character": ["canary"]}, NOTTHOTT_HOME=GPS_CANARY)
    if status != 200:
        _fail("leveling-quests", "200 for a plan with a quest log",
              f"{status} {text[:300]}")
    for needle in ("Canary Seeds", "Canary Watch", "900001", "900002",
                   "1 of 3 quests done"):
        if needle not in text:
            _fail("leveling-quests", f"{needle!r} in the open-quest list", text[:600])
    if 'data-refusal="quest_state_required"' in text:
        _fail("leveling-quests", "no state refusal when a character is supplied",
              text[:400])
    # 900003 is the one completed quest; it is done, so it is not open work.
    if "Canary Proof" in text:
        _fail("leveling-quests", "completed work is not listed as open",
              "the completed quest reached the open list")


def case_leveling_refusals(ctx):
    """Every refusal is a named code on a page, never a traceback."""
    cases = [
        ({}, {}, 400, "level_required"),
        ({"level": ["abc"]}, {}, 400, "level_invalid"),
        ({"level": ["0"]}, {}, 400, "level_invalid"),
        ({"level": ["61"]}, {}, 400, "level_invalid"),
        ({"level": ["48"], "faction": ["Neutral"]}, {}, 400, "faction_invalid"),
        ({"level": ["48"], "character": ["../etc"]}, {}, 400, "character_invalid"),
        ({"level": ["48"], "faction": ["Horde"]},
         {"NOTTHOTT_HOME": GPS_CANARY}, 200, "route_faction_unsupported"),
        ({"level": ["48"], "character": ["ghost"]},
         {"NOTTHOTT_HOME": GPS_CANARY}, 200, "no_state_folder"),
    ]
    with tempfile.TemporaryDirectory(prefix="chat-gate-nohome-") as tmp:
        cases.append(({"level": ["48"]}, {"NOTTHOTT_HOME": tmp}, 200, "no_route_levels"))
        for query, env, want_status, code in cases:
            status, text = _leveling_page(ctx, query, **env)
            needle = f'data-refusal="{code}"'
            if status != want_status or needle not in text:
                _fail("leveling-refusals",
                      f"{want_status} and {needle} for {query}",
                      f"{status}; codes on the page: "
                      f"{[part.split(chr(34))[1] for part in text.split('data-refusal=')[1:]]}"
                      f" {text[:200]}")
            if "Traceback" in text:
                _fail("leveling-refusals", f"no traceback for {query}", text[:400])
            # A refusal is the visitor's text. The tools name this host's
            # folders and the operator's environment in their own refusals
            # (`NOTTHOTT_HOME`, `--dump`); the page prints the sentence above
            # instead, and no repo path or operator command reaches the reader.
            for block in re.findall(r'<div class="refusal".*?</div>', text, re.S):
                if REPO_PATH.search(block) or "NOTTHOTT_HOME" in block or "--dump" in block:
                    _fail("leveling-refusals",
                          f"the {code} refusal is visitor text, with no host path "
                          "or operator command", block[:300])


def case_leveling_turnins(ctx):
    """Turn-ins render from end-NPC spawns; bad input is a named refusal."""
    status, text = _turnins_page(
        ctx, {"ids": ["3371,4726"]},
        NOTTHOTT_HOME=GPS_CANARY, WOW_FOREVER_POLESTAR_DATA=QUEST_PACK_CANARY)
    if status != 200:
        _fail("leveling-turnins", "200 for a turn-in lookup", f"{status} {text[:300]}")
    for needle in ("Dwarven Justice", "Broodling Essence", "Curator Thorius",
                   "Dying Archaeologist", "Searing Gorge", "41.14, 25.56"):
        if needle not in text:
            _fail("leveling-turnins", f"{needle!r} on the turn-in page", text[:600])
    if "data-refusal=" in text:
        _fail("leveling-turnins", "no refusal when the pack answers", text[:400])

    for query, want_status, code in (
        ({}, 400, "ids_required"),
        ({"ids": ["abc"]}, 400, "ids_invalid"),
        ({"ids": ["0"]}, 400, "ids_invalid"),
        ({"ids": [",".join(str(value) for value in range(1, 27))]}, 400, "ids_too_many"),
    ):
        status, text = _turnins_page(ctx, query,
                                    WOW_FOREVER_POLESTAR_DATA=QUEST_PACK_CANARY)
        if status != want_status or f'data-refusal="{code}"' not in text:
            _fail("leveling-turnins", f"{want_status} and {code} for {query}",
                  f"{status} {text[:300]}")

    # A pack with quests.json but no npcs.json is the checkout's real failure
    # mode: the tool exits 1 with a message on stderr. It must be a page.
    with tempfile.TemporaryDirectory(prefix="chat-gate-partial-pack-") as tmp:
        pack = Path(tmp) / "wow-sync/databases/polestar/data/forever"
        pack.mkdir(parents=True)
        (pack / "quests.json").write_text("{}", encoding="utf-8")
        status, text = _turnins_page(ctx, {"ids": ["3371"]},
                                    NOTTHOTT_HOME=tmp,
                                    WOW_FOREVER_POLESTAR_DATA=None)
        if status != 200 or 'data-refusal="quest_pack_unavailable"' not in text:
            _fail("leveling-turnins", "200 and quest_pack_unavailable for a "
                                      "pack with no npcs.json",
                  f"{status} {text[:400]}")
        if "Traceback" in text:
            _fail("leveling-turnins", "no traceback for a partial pack", text[:400])


DRAFTED_CANARY = ROOT / "testing" / "fixtures" / "drafted-guide"


def _drafted_page(ctx, slug="canary-drafted", home=None, **env):
    with _env(NOTTHOTT_HOME=home if home is not None else DRAFTED_CANARY, **env):
        status, _, body, _ = ctx.server.respond(f"/plan/guide/{slug}", {},
                                                ctx.read_db, ctx.read_db)
    return status, body.decode("utf-8")


def _drafted_home(tmp, *, polestar=True, folder=False, source=DRAFTED_CANARY):
    """A blank NOTTHOTT_HOME with the pieces a drafted route checks for."""
    home = Path(tmp)
    if polestar:
        (home / "wow-leveling/router/polestar/polestar").mkdir(parents=True)
    if folder:
        target = home / "wow-leveling/out/canary-drafted"
        shutil.copytree(Path(source) / "wow-leveling/out/canary-drafted", target)
    return home


def _refusal_code(text):
    return [part.split(chr(34))[1] for part in text.split("data-refusal=")[1:]]


def case_leveling_drafted(ctx):
    """The drafted folder is served read-only; every missing piece is named."""
    before = _tree_digest(DRAFTED_CANARY)
    status, text = _drafted_page(ctx)
    after = _tree_digest(DRAFTED_CANARY)
    if status != 200:
        _fail("leveling-drafted", "200 for a drafted guide",
              f"{status} {text[:300]}")
    for needle in ("Drafted leveling guide", "canary-drafted", "level 48 Human Mage",
                   "Canary Zone", "Second Canary Zone", "accept 900011",
                   "turnin 900013", "guide canary-drafted/00-canary-zone",
                   "5 quests in 9 steps", "2 completed id(s), 2 known",
                   "1 fail(s) across 2 guide(s)", "00-canary-zone.guide:57",
                   "state carries 1 unresolved id",
                   "On hand, not routed", "Canary Follow-On (900015)"):
        if needle not in text:
            _fail("leveling-drafted", f"{needle!r} on the drafted page", text[:600])
    # plan.md and evidence.guide_files both carry the operator's absolute paths;
    # neither may reach the page. The paths are read from the fixture at run
    # time, so this file holds no home path of its own.
    evidence = json.loads(
        (DRAFTED_CANARY / "wow-leveling/out/canary-drafted/evidence.json")
        .read_text(encoding="utf-8"))
    for leaked in evidence.get("guide_files") or []:
        if leaked in text:
            _fail("leveling-drafted", "no host path on the page",
                  f"the evidence path {leaked!r} reached the visitor")
    if "no model in the loop" in text:
        _fail("leveling-drafted", "plan.md is not served",
              "a sentence from plan.md reached the page")
    if "Traceback" in text:
        _fail("leveling-drafted", "no traceback", text[:400])
    if before != after:
        _fail("leveling-drafted", "the request writes nothing",
              f"the fixture tree changed: {sorted(set(after) - set(before))}")

    # A host that already holds the draft serves it with no Node at all: the
    # dependency gate belongs to drafting, not to reading.
    with tempfile.TemporaryDirectory(prefix="chat-gate-drafted-") as tmp:
        home = _drafted_home(tmp, polestar=False, folder=True)
        status, text = _drafted_page(ctx, home=home, PATH="")
        if status != 200 or "accept 900011" not in text:
            _fail("leveling-drafted", "a drafted folder serves on a host with "
                                      "no Node and no polestar checkout",
                  f"{status} {text[:300]}")
        if "data-refusal=" in text:
            _fail("leveling-drafted", "no refusal when the folder is present",
                  text[:300])

    # Each missing piece refuses by the code that names it, in the order the
    # drafting path needs them: node, then the checkout, then a draft run.
    scenarios = [
        ("node_missing", dict(polestar=True, folder=False), {"PATH": ""}),
        ("polestar_missing", dict(polestar=False, folder=False), {}),
        ("guide_not_drafted", dict(polestar=True, folder=False), {}),
    ]
    for code, pieces, env in scenarios:
        with tempfile.TemporaryDirectory(prefix=f"chat-gate-{code}-") as tmp:
            home = _drafted_home(tmp, **pieces)
            status, text = _drafted_page(ctx, home=home, **env)
            if status != 200 or _refusal_code(text) != [code]:
                _fail("leveling-drafted", f"200 and exactly {code}",
                      f"{status} {_refusal_code(text)} {text[:300]}")
            if "Traceback" in text:
                _fail("leveling-drafted", f"no traceback for {code}", text[:400])

    # A folder whose own validation failed, and one with no evidence at all.
    with tempfile.TemporaryDirectory(prefix="chat-gate-failed-") as tmp:
        home = _drafted_home(tmp, folder=True)
        evidence = (home / "wow-leveling/out/canary-drafted/evidence.json")
        document = json.loads(evidence.read_text(encoding="utf-8"))
        document["ok"] = False
        document["error"] = "unknown_quest_ids_in_guide"
        evidence.write_text(json.dumps(document), encoding="utf-8", newline="")
        status, text = _drafted_page(ctx, home=home)
        if status != 200 or _refusal_code(text) != ["guide_failed"]:
            _fail("leveling-drafted", "guide_failed for a failed draft",
                  f"{status} {_refusal_code(text)}")
        evidence.unlink()
        status, text = _drafted_page(ctx, home=home)
        if status != 200 or _refusal_code(text) != ["guide_unreadable"]:
            _fail("leveling-drafted", "guide_unreadable for no evidence.json",
                  f"{status} {_refusal_code(text)}")

    status, text = _drafted_page(ctx, slug="Not A Slug")
    if status != 400 or _refusal_code(text) != ["character_invalid"]:
        _fail("leveling-drafted", "400 and character_invalid for a bad slug",
              f"{status} {_refusal_code(text)}")

    # A real slug with no folder answers `guide_not_drafted` only on a host that
    # could draft: against the gate's own root there is no polestar checkout, so
    # the honest answer is `polestar_missing`. Give it the same fixture the
    # scenario above uses, or the case asserts the wrong code.
    with tempfile.TemporaryDirectory(prefix="chat-gate-ghost-") as tmp:
        home = _drafted_home(tmp, polestar=True, folder=False)
        status, text = _drafted_page(ctx, slug="ghost", home=home)
        if status != 200 or _refusal_code(text) != ["guide_not_drafted"]:
            _fail("leveling-drafted", "200 and guide_not_drafted for 'ghost'",
                  f"{status} {_refusal_code(text)}")


def case_leveling_golden(ctx):
    """The frozen leveling page, byte for byte."""
    _check_golden(ctx, "leveling-golden")


# ---------------------------------------------------------------- intent layer

def case_ask_manifest(ctx):
    """ask.INTENTS and CAPABILITIES.md are one table, not two.

    The manifest is the source of truth for what a visit can reach; the intent
    table is that list with names and templates on it. A row added, dropped,
    reordered or rerouted in one place and not the other fails here, so the
    dispatcher cannot answer a capability the manifest does not claim or miss
    one it does.
    """
    manifest = ctx.module_dir / "CAPABILITIES.md"
    if not manifest.is_file():
        _fail("ask-manifest", "CAPABILITIES.md beside ask.py", "missing")
    problems = ctx.ask.audit_manifest(manifest.read_text(encoding="utf-8"))
    if problems:
        _fail("ask-manifest", "the intent table matches the manifest",
              "; ".join(problems))


def case_ask_parse(ctx):
    """The three sign-off lines, plus every declared phrasing, on real input."""
    problems = list(ctx.ask.example_problems()) + list(ctx.ask.rule_problems())
    result = ctx.ask.parse("what should I quest next at 43")
    if (result.status, result.intent, result.slots) != ("matched", "leveling",
                                                        {"level": 43}):
        _fail("ask-parse", "leveling with level 43",
              f"{result.status}/{result.intent}/{result.slots}")
    result = ctx.ask.parse("thunderfury")
    if result.status != "ambiguous" or tuple(result.candidates) != ("item", "quest"):
        _fail("ask-parse", "ambiguity between item and quest",
              f"{result.status}/{result.candidates}")
    if result.intent is not None:
        _fail("ask-parse", "ambiguity picks no intent", f"picked {result.intent}")
    result = ctx.ask.parse("zxcvbnm")
    if (result.status, result.intent) != ("menu", "menu"):
        _fail("ask-parse", "the menu for a keyboard mash",
              f"{result.status}/{result.intent}")
    result = ctx.ask.parse("what next")
    if (result.status, result.intent, result.missing) != ("matched", "leveling",
                                                          ("level",)):
        _fail("ask-parse", "a matched intent naming its missing slot",
              f"{result.status}/{result.intent}/{result.missing}")
    for line in ("", "help", "?", "thunderfury"):
        # Determinism, and an unparseable line is always the menu, never None.
        first, second = ctx.ask.parse(line), ctx.ask.parse(line)
        if first != second:
            _fail("ask-parse", f"{line!r} parses the same twice",
                  f"{first} then {second}")
        if first.intent is None and first.status == "menu":
            _fail("ask-parse", f"{line!r} names the menu intent", "intent is None")
    if problems:
        _fail("ask-parse", "every example resolves to its own intent",
              "; ".join(problems))


def case_ask_slots(ctx):
    """Slot values come from the line's grammar and a closed vocabulary.

    A chat surface lies in four places at once, so all four are asserted here:
    the corpus lines this card signs off on must produce their whole verdict,
    the slot vocabulary must be closed and declared by a route, `PROFESSIONS`
    must be the recipe database's own list (the recorded fixture in CI, the live
    table when one is present), and an optional slot must survive to the engine
    argv instead of being dropped at the door.
    """
    import ask_eval

    corpus_path = ROOT / "testing" / "fixtures" / "chat-intent-corpus" / "cases.json"
    try:
        _, cases, _ = ask_eval.load_corpus(ctx.ask, corpus_path)
    except ask_eval.CorpusError as error:
        _fail("ask-slots", "a corpus the harness can read", str(error))
        return
    present = {case["id"] for case in cases}
    absent = sorted(set(SLOT_CASE_IDS) - present)
    if absent:
        _fail("ask-slots", "every slot case this card signs off on is in the corpus",
              f"missing {absent}")

    misses = []
    for case in cases:
        ok, actual, _ = ask_eval.run_case(ctx.ask, case)
        if not ok and not case.get("known_blind"):
            misses.append(f"{case['id']}: {ask_eval.describe_expect(case)} -> "
                          f"{ask_eval.describe_actual(actual)}")
    if misses:
        _fail("ask-slots", "every non-blind corpus case resolves as written",
              "; ".join(misses))

    problems = list(ctx.ask.slot_case_problems()) + list(ctx.ask.slot_problems())
    if problems:
        _fail("ask-slots", "the slot cases and the vocabulary are whole",
              "; ".join(problems))

    recorded = corpus_path.with_name("professions.json")
    if not recorded.is_file():
        _fail("ask-slots", f"the recorded profession list {recorded.name}", "missing")
    try:
        listing = json.loads(recorded.read_text(encoding="utf-8"))
    except ValueError as error:
        _fail("ask-slots", f"{recorded.name} is JSON", str(error))
        return
    listed = sorted(listing.get("professions") or [])
    if listed != sorted(ctx.ask.PROFESSIONS):
        _fail("ask-slots", "PROFESSIONS equals the recipe database's recorded list",
              f"recorded {listed} != module {sorted(ctx.ask.PROFESSIONS)}")

    # The recorded list is a copy, so it is checked against the thing it copies
    # whenever that database is on this host. A stale copy is a red gate, not a
    # note: the slot vocabulary is only closed against the real table.
    live = (ROOT / "wow-sync" / "databases" / "recipes" / "wow-forever-db"
            / "wow_forever.db")
    if live.is_file():
        try:
            conn = sqlite3.connect(f"file:{live}?mode=ro", uri=True)
            try:
                names = sorted(row[0] for row in conn.execute(
                    "SELECT DISTINCT profession FROM recipes"))
            finally:
                conn.close()
        except sqlite3.Error as error:
            _fail("ask-slots", "the live recipes table answers", str(error))
            return
        if names != listed:
            _fail("ask-slots", "the recorded list still matches the live recipes table",
                  f"live {names} != recorded {listed}")

    argv, refusal = ctx.server.auction_argv(
        {"character": ["douglas-falcon"], "race": ["Troll"],
         "professions": ["Alchemy,Herbalism"], "realm": ["the venture co"],
         "budget_g": ["500"], "faction": ["Alliance"]}, ctx.auction)
    if refusal is not None:
        _fail("ask-slots", "a complete plan request reaches the engine",
              str(refusal))
    for token in ("--budget-g=500", "--faction=Alliance", "--realm=the venture co",
                  "Alchemy", "Herbalism"):
        if token not in argv:
            _fail("ask-slots", f"the engine argv carries {token!r}", str(argv))


# ---------------------------------------------------------------- replies

# The menu quotes the manifest, and this tuple is the gate's own copy of it:
# the rows are compared to CAPABILITIES.md below, so a menu that gains, drops,
# reorders or rewords a capability cannot pass by agreeing with itself.
EXPECTED_MENU_ROWS = (
    ("open the conversation", "hold a conversation with history", "/chat"),
    ("search for thunderfury", "search everything the database knows — items, quests, NPCs, spells, sets — and filter by kind", None),
    ("item Ardent Custodian",
     "item detail \u2014 stats, drops, vendors, quests, crafted", None),
    ("tooltip for Ardent Custodian", "item hover card", None),
    ("set The Gladiator", "an item set \u2014 its pieces and what wearing 2/4/6 unlocks",
     None),
    ("spell Fireball", "a spell \u2014 what it does, its ranks, what grants it", None),
    ("repair cost for item Ardent Custodian",
     "repair cost on an item (what a vendor charges to repair it)", None),
    ("quest Thunderbrew", "quest detail \u2014 objectives, rewards, gains (XP and reputation), quest items, description, completion text, sharable and difficulty, chain",
     None),
    ("npc Brontus", "NPC detail \u2014 level, faction, drops, vendor stock, quests",
     None),
    ("map for Brontus", "where this NPC stands, on the map", None),
    ("show the model for item Ardent Custodian",
     "the item's own client model, drawn on its page", None),
    ("show the model for npc Brontus",
     "the NPC's own client model, drawn on its page", None),
    ("what should i quest next at 43", "leveling chain, \"what next at 43\"", None),
    ("Where do I turn in Bitter Rivals", "turn-in locations", None),
    ("open quests at 43 for ada-lovelace", "route and open quests by level", None),
    ("draft my guide for ada-lovelace", "a drafted guide from a character's state",
     None),
    ("what should i craft with 500g",
     "purse plan, \"what should I craft with 500g\"", None),
    ("plan verdict", "plan verdict, and the snapshot it stands on", None),
    ("per-craft margins", "per-craft margins", None),
    ("what professions should i take",
     "which professions pay on this book, and why it is not a tier list",
     "/professions"),
    ("flip scan", "flip scan", "/flip-scan"),
    ("vendor watch", "vendor watch", "/vendor-watch"),
    ("how do i install the addon", "install the Notthott.bot Addon", "/addon"),
    ("what changed in the patch",
     "what changed between two client builds, and when", "/timeline"),
    ("talents for a mage at 40",
     "the talent trees, and what a talent point buys — all nine classes, at any level",
     None),
    ("who made this", "who runs this, and why", "/about"),
    ("who made this possible",
     "who made this possible, and how does something get on that list",
     "/thanks"),
    ("how does this site answer a question", "how an answer is made", "/how"),
    ("prove it", "how this page is made — its construction receipt", "/prove"),
    ("what can't this site answer", "what this site cannot answer, and why",
     "/gaps"),
    ("stats dashboard",
     "a stats dashboard over the read model \u2014 quality mix, item "
     "distribution, class and profession coverage, each number linked to "
     "the page that proves it", "/stats"),
    ("what are you building next",
     "what is being built next, and where each item stands", "/roadmap"),
    ("the pulse",
     "the loop's own record \u2014 what it answered, what it refused, and the "
     "work behind each defect", "/pulse"),
    ("upload my dump", "upload a Notthott.bot Addon dump, see your characters",
     "/upload"),
    ("show character ada-lovelace", "professions, reputations, quest log", None),
)

ASK_PAGE = {"kind": "page", "title": "Ask \u2014 Notthott", "heading": "Ask",
            "subhead": "a question in plain words, answered by a route that "
                       "already exists"}


def _ask_cell(text, href=None):
    """The cell shape `view._cell` builds, so an expected row is exact."""
    return {"text": text, "href": href, "quality": None, "item_id": None}


def _menu_rows(rows=None):
    rows = EXPECTED_MENU_ROWS if rows is None else rows
    return [[_ask_cell(say), _ask_cell(capability, href)]
            for say, capability, href in rows]


def _ask_footer(ctx, state):
    return {"kind": "footer",
            "lines": list(ctx.view.ASK_FOOTER[state])
            + [{"text": ctx.view.SOURCE_TEXT, "href": ctx.view.SOURCE_URL}]}


def _block_diff(expected, blocks):
    """The first place two block lists disagree, in the gate's one-line form."""
    if len(expected) != len(blocks):
        return (f"{len(expected)} block(s) expected, {len(blocks)} rendered: "
                f"{[block.get('kind') for block in blocks]}")
    for index, (want, got) in enumerate(zip(expected, blocks)):
        if want != got:
            return (f"block {index} ({want.get('kind')}): expected {want!r}, "
                    f"got {got!r}")
    return "identical"


def _split_receipt(blocks):
    """(the blocks with the footer's projected fields removed, that receipt).

    Every footer carries the provenance receipt and the projected release
    identity. A case that quotes a page's blocks whole pops both here and holds
    them to their projections separately (`receipt-line`, `release-line`), so a
    chip edit does not have to be re-quoted into every expectation.
    """
    stripped, receipt = [], None
    for block in blocks:
        if isinstance(block, dict) and ("receipt" in block or "release" in block):
            receipt = block.get("receipt")
            block = {key: value for key, value in block.items()
                     if key not in ("receipt", "release")}
        stripped.append(block)
    return stripped, receipt


def _assert_receipt(ctx, label, receipt, schema):
    """The footer's receipt is the projection for that schema."""
    if receipt is None:
        _fail(label, "a receipt in the footer", "absent")
    projection = ctx.receipts.load(ctx.module_dir / "data" / "receipts.json")
    wanted = projection["pages"][schema]
    if [entry["path"] for entry in receipt["scripts"]] != wanted["entry_points"]:
        _fail(label, "the receipt's projected entry points", receipt["scripts"])
    if [entry["path"] for entry in receipt["gates"]] != wanted["gates"]:
        _fail(label, "the receipt's projected gates", receipt["gates"])


def _manifest_routes(ctx):
    """(capability, route) for every routed row of CAPABILITIES.md, in order.

    Routed means a page exists: `shipped`, or `not-yet` with a route (built,
    refusing by name until its data arrives). Read here rather than through
    `ask.audit_manifest`: the menu's claim is about the manifest, so a table
    agreeing with itself proves nothing.
    """
    header = ("capability", "module", "entry point", "schema id", "route", "status")
    rows, inside = [], False
    text = (ctx.module_dir / "CAPABILITIES.md").read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            inside = False
            continue
        cells = [cell.strip().strip("`").strip()
                 for cell in stripped.strip("|").split("|")]
        if tuple(cells) == header:
            inside = True
            continue
        if not inside or (cells and all(set(cell) <= {"-", ":"} for cell in cells)):
            continue
        rows.append(cells)
    return [(cells[0], cells[4]) for cells in rows
            if len(cells) == 6 and cells[4] != "\u2014"
            and (cells[5] == "shipped" or cells[5].startswith("not-yet"))]


def _refusal_expected(ctx):
    """The refusal paragraph as the block the page draws, read from its TOML.

    The expectation is the file's own text, never the view's output: a loader
    that returned the wrong paragraph would otherwise be compared against
    itself. The `voice-copy` canary edits the file and requires that case red.
    """
    content = ctx.view.refusals_content()
    return {"kind": "prose", "title": content["title"],
            "text": _prose_text(content["text"])}


def case_ask_menu(ctx):
    """Unmatched: the menu, and it is exactly the manifest's routed answers.

    The state the design names first — no intent fits, so the answer is the
    menu and never a guess. Three claims hold it down: the blocks are quoted
    below, the rows are the manifest's routed rows less `/ask` itself, and
    every row's phrasing really parses back to that row's intent.
    """
    document = ctx.server.ask_menu_document(ctx.ask.parse("zxcvbnm"))
    blocks, receipt = _split_receipt(ctx.view.blocks("ask-menu", document))
    expected = [
        ASK_PAGE,
        {"kind": "search", "action": "/ask", "name": "q", "value": "zxcvbnm",
         "placeholder": "what next at 43", "submit": "Ask",
         "label": "Ask a question"},
        {"kind": "notice", "text":
         "Nothing here reads \u201czxcvbnm\u201d as a question this site answers."},
        {"kind": "section", "title": "What a visit can reach",
         "columns": ["Say", "Get"], "rows": _menu_rows()},
        _refusal_expected(ctx),
        _ask_footer(ctx, "menu"),
    ]
    if blocks != expected:
        _fail("ask-menu", "the quoted menu blocks for 'zxcvbnm'",
              _block_diff(expected, blocks))
    _assert_receipt(ctx, "ask-menu", receipt, "ask-menu")

    shipped = _manifest_routes(ctx)
    surfaces = [route for _capability, route in shipped
                if route == ctx.ask.SURFACE_ROUTE]
    if len(surfaces) != 1:
        _fail("ask-menu", "one shipped row is the /ask surface",
              f"{len(surfaces)} rows name {ctx.ask.SURFACE_ROUTE}")
    answers = [capability for capability, route in shipped
               if route != ctx.ask.SURFACE_ROUTE]
    quoted = [capability for _say, capability, _href in EXPECTED_MENU_ROWS]
    if quoted != answers:
        _fail("ask-menu", "the quoted rows are the manifest's routed answers",
              f"quoted {quoted} != manifest {answers}")
    listed = [row["capability"] for row in document["intents"]]
    if listed != answers:
        _fail("ask-menu", "the menu lists every shipped answer, and only those",
              f"menu {listed} != manifest {answers}")
    for row in document["intents"]:
        parsed = ctx.ask.parse(row["example"])
        if parsed.intent != row["name"]:
            _fail("ask-menu", f"{row['example']!r} reaches {row['name']}",
                  f"{parsed.status}/{parsed.intent}")


def case_ask_choice(ctx):
    """Ambiguous: both candidates offered as a choice, and neither chosen.

    "thunderfury" is an item and a quest. The page names both, prefers
    neither, dispatches nothing, and offers the search that turns a name into
    an id — because a typed page takes an id and the line did not carry one.
    """
    document = ctx.server.ask_menu_document(ctx.ask.parse("thunderfury"))
    blocks, receipt = _split_receipt(ctx.view.blocks("ask-menu", document))
    expected = [
        ASK_PAGE,
        {"kind": "search", "action": "/ask", "name": "q",
         "value": "thunderfury", "placeholder": "what next at 43",
         "submit": "Ask", "label": "Ask a question"},
        {"kind": "notice", "text":
         "\u201cthunderfury\u201d fits more than one answer (item, quest), and this "
         "page will not pick one for you."},
        {"kind": "section", "title": "Which one?",
         "columns": ["Choice", "Say it like this"],
         "rows": [
             [_ask_cell("item detail \u2014 stats, drops, vendors, quests, crafted"),
              _ask_cell("item <id>")],
             [_ask_cell("quest detail \u2014 objectives, rewards, gains (XP and reputation), quest items, description, completion text, sharable and difficulty, chain"),
              _ask_cell("quest <id>")],
             [_ask_cell("search for \u201cthunderfury\u201d", "/search?q=thunderfury"),
              _ask_cell("search everything the database knows — items, quests, NPCs, spells, sets — and filter by kind")],
         ]},
        _refusal_expected(ctx),
        _ask_footer(ctx, "ambiguous"),
    ]
    if blocks != expected:
        _fail("ask-choice", "the quoted choice blocks for 'thunderfury'",
              _block_diff(expected, blocks))
    _assert_receipt(ctx, "ask-choice", receipt, "ask-menu")
    if document["intent"] is not None:
        _fail("ask-choice", "an ambiguity carries no intent",
              f"{document['intent']}")
    if ctx.server.ask_target(ctx.ask.parse("thunderfury")) is not None:
        _fail("ask-choice", "an ambiguity dispatches nothing", "it dispatched")

    # A bare number is an id, so the same page can offer the pages themselves.
    numeric = ctx.server.ask_menu_document(ctx.ask.parse("3371"))
    hrefs = [row["href"] for row in numeric["candidates"]]
    if hrefs != ["/item/3371", "/quest/3371"]:
        _fail("ask-choice", "an id fills both candidate routes", f"{hrefs}")


def case_ask_missing(ctx):
    """One field missing: named, quotable, and carried into the next line.

    "what next" is the leveling question without a level. The page asks for the
    one field, offers a line that works, and hands the intent forward in the
    form — so "43" completes the question instead of becoming a bare number
    that fits an item and a quest.
    """
    document = ctx.server.ask_menu_document(ctx.ask.parse("what next"))
    blocks, receipt = _split_receipt(ctx.view.blocks("ask-menu", document))
    expected = [
        ASK_PAGE,
        {"kind": "search", "action": "/ask", "name": "q", "value": "",
         "placeholder": "43", "submit": "Ask", "label": "Ask a question",
         "hidden": [{"name": "intent", "value": "leveling"},
                    {"name": "slots", "value": "{}"}],
         "minlength": 1},
        {"kind": "notice", "text":
         "That reads as leveling chain, \"what next at 43\", but it needs Level. "
         "Nothing was filled in to get past it."},
        {"kind": "section", "title": "The missing field",
         "columns": ["Missing", "The route takes", "Say it like this"],
         "rows": [[_ask_cell("Level"), _ask_cell("a whole number from 1 to 60"),
                   _ask_cell("43")]]},
        {"kind": "notice", "text":
         "Say just \u201c43\u201d: the question is kept for the next line, so nothing "
         "has to be repeated."},
        _ask_footer(ctx, "matched"),
    ]
    if blocks != expected:
        _fail("ask-missing", "the quoted missing-field blocks for 'what next'",
              _block_diff(expected, blocks))
    _assert_receipt(ctx, "ask-missing", receipt, "ask-menu")

    # The carry, through the real route: the second line is the field only.
    form = ctx.html.render(blocks)
    for field in ('<input type="hidden" name="intent" value="leveling">',
                  '<input type="hidden" name="slots" value="{}">',
                  'minlength="1"'):
        if field not in form:
            _fail("ask-missing", f"the form carries {field}", form[:300])
    status, _content_type, body, _response = ctx.server.respond(
        "/ask", {"q": ["43"], "intent": ["leveling"], "slots": ["{}"]},
        ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200 or "Leveling plan" not in text:
        _fail("ask-missing", "the carried '43' reaches the leveling page",
              f"{status}, {'Leveling plan' in text}")
    if "level 43" not in text:
        _fail("ask-missing", "the level the carried line supplied", text[:300])

    # Without the carry the same line is a bare number, and the page must say
    # so instead of guessing which page it meant.
    status, _content_type, body, _response = ctx.server.respond(
        "/ask", {"q": ["43"]}, ctx.read_db, ctx.read_db)
    if status != 200 or "Which one?" not in body.decode("utf-8"):
        _fail("ask-missing", "an uncarried '43' is the choice page",
              f"{status}, {body[:200]}")
    # A junk carried slot is dropped, not trusted into a route.
    status, _content_type, body, _response = ctx.server.respond(
        "/ask", {"q": ["43"], "intent": ["leveling"], "slots": ['{"level": 99}']},
        ctx.read_db, ctx.read_db)
    if status != 200 or "Which one?" not in body.decode("utf-8"):
        _fail("ask-missing", "an out-of-range carried slot is dropped",
              f"{status}, {body[:200]}")


# ---------------------------------------------------------------- addon install

# The install page is the one answer that is a copy of another module's
# document: the addon's README owns the procedure, and `portability.py` forbids
# `wow-site` reading a neighbour's `router/` on a request. So the words are
# duplicated in `view.py` deliberately, and this case is what keeps the copy
# honest — every fact below has to be on the page and in the README, and the
# steps have to appear in the README's order.
ADDON_README = ROOT / "wow-character/router/notthott/README.md"
# In the README's own order. The display name is checked apart from these: it
# appears in the page's title, so it cannot also be a position in the procedure.
ADDON_NAME = "Notthott.bot Addon"
ADDON_FACTS = (
    "Close the game",
    "World of Warcraft/_forever_/Interface/AddOns/Notthott",
    "in the addon list at character select",
    "/notthott",
    "World of Warcraft/_forever_/WTF/Account/<YOUR ACCOUNT>/SavedVariables/"
    "Notthott.lua",
    "python3 testing/addon_release.py --build",
    "dist/Notthott.bot-Addon-<version>.zip",
)
ADDON_PHRASINGS = ("how do I install the addon", "where do I download it",
                   "the addon isn't showing up")


def _block_text(value):
    """Every string in a block tree, joined: what the page says, not how.

    The page and the README are compared as text, so an HTML escape
    (`&lt;YOUR ACCOUNT&gt;`) can never make a fact look absent.
    """
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(_block_text(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return " ".join(_block_text(item) for item in value)
    return ""


def _prose_text(text):
    """Collapse whitespace: a README line wraps, a block string does not."""
    return re.sub(r"\s+", " ", text or "").strip()


def _page_copy(blocks):
    """The blocks' own copy, with the provenance and receipt metadata removed.

    A chip's detail and links are attached to a block, not written into it, so
    an order or wording check over the copy must not read a source line's URL
    or stamp as if it were part of the procedure the page copies.
    """
    return [{key: value for key, value in block.items()
             if key not in ("provenance", "receipt")}
            if isinstance(block, dict) else block
            for block in blocks]


def case_ask_addon(ctx):
    """The install question reaches its page, and the page is the README.

    Three phrasings, because this is the one ask the site owes instead of
    refusing: a wording that missed would be a menu in front of the only answer
    we are obliged to give. Then the page is held to the addon's README — the
    facts on it, their order, and no download link that does not exist — so the
    copy cannot drift from the procedure it copies.
    """
    if not ADDON_README.is_file():
        _fail("ask-addon", f"the addon README at {_display(ADDON_README)}",
              "missing; the page has nothing to be held to")
    readme = _prose_text(ADDON_README.read_text(encoding="utf-8"))

    drawn = None
    for line in ADDON_PHRASINGS:
        parsed = ctx.ask.parse(line)
        if (parsed.status, parsed.intent) != ("matched", "addon_install"):
            _fail("ask-addon", f"{line!r} reaches addon_install",
                  f"{parsed.status}/{parsed.intent}")
        status, body, captured = _captured(ctx, "/ask", {"q": [line]})
        if status != 200:
            _fail("ask-addon", f"200 for {line!r}", str(status))
        if [entry["schema"] for entry in captured] != ["addon-install"]:
            _fail("ask-addon", f"{line!r} draws addon-install",
                  f"{[entry['schema'] for entry in captured]}")
        if drawn is None:
            drawn = captured[0]["blocks"]
    if drawn is None:
        _fail("ask-addon", "the install page's blocks", "no document was drawn")

    text = _prose_text(_block_text(_page_copy(drawn)))
    if ADDON_NAME not in text or ADDON_NAME not in readme:
        _fail("ask-addon", f"the addon's display name {ADDON_NAME!r} on the page "
                           "and in the README", text[:400])
    positions = []
    for fact in ADDON_FACTS:
        if fact not in text:
            _fail("ask-addon", f"{fact!r} on the page", text[:800])
        if fact not in readme:
            _fail("ask-addon",
                  f"{fact!r} is still in the addon README the page copies",
                  "the copy has drifted: the README no longer says this")
        positions.append(text.find(fact))
    if positions != sorted(positions):
        _fail("ask-addon", "the steps in the README's order",
              f"page order {positions}")

    steps = [block for block in drawn if block.get("kind") == "steps"]
    if len(steps) != 1 or len(steps[0].get("items") or []) != 5:
        _fail("ask-addon", "one procedure of five steps",
              f"{[len(block.get('items') or []) for block in steps]}")

    failures = [block for block in drawn if block.get("title") ==
                "The two failures worth knowing"]
    if len(failures) != 1 or len(failures[0]["rows"]) != 2:
        _fail("ask-addon", "the two failure modes are on the page",
              f"{len(failures)} block(s)")

    # A page that offered a download would be promising an archive nothing
    # publishes. The command is the README's own; a release URL is not.
    status, body, _ = _captured(ctx, "/addon", {})
    page = body.decode("utf-8")
    if "releases/download" in page or "download the addon" in page.lower():
        _fail("ask-addon", "no download link the site cannot honour",
              page[:600])


def _voice_paragraph(content, key):
    """One TOML paragraph as the renderer draws it: escaped and unwrapped."""
    return f"<p>{escape_text(_prose_text(content[key]))}</p>"


def case_voice_copy(ctx):
    """The owner's four blurbs are files, and the pages read those files.

    The refusal paragraph, the upload page's two paragraphs, the addon page's
    what-and-why and the market screens' caveat and thin-book note each come
    from one TOML file under `content/` and appear on their page verbatim. The
    old system strings are checked as absent, because a copy left in Python
    would let the owner edit a file and see nothing change. `--self-test` edits
    `content/upload.toml` in a copy and requires this case to go red, which is
    what proves the page is reading the file rather than quoting it.
    """
    upload = ctx.view.upload_content()
    addon = ctx.view.addon_content()
    refusals = ctx.view.refusals_content()
    market = ctx.view.market_content()

    status, body, _ = _captured(ctx, "/upload", {})
    if status != 200:
        _fail("voice-copy", "200 for the upload form", str(status))
    form = body.decode("utf-8")
    if _voice_paragraph(upload, "text") not in form:
        _fail("voice-copy", "the upload form carries upload.toml 'text'",
              form[:1500])
    if "The upload is read in memory and dropped" in form:
        _fail("voice-copy", "no system copy of the upload paragraph",
              "the old string is still on the page")

    status, text = _upload(ctx, ctx.dump_fixture.read_bytes())
    if status != 200:
        _fail("voice-copy", "200 for the upload plan", f"{status} {text[:300]}")
    if _voice_paragraph(upload, "not_import") not in text:
        _fail("voice-copy", "the upload plan carries upload.toml 'not_import'",
              text[:1500])

    status, body, _ = _captured(ctx, "/addon", {})
    if status != 200:
        _fail("voice-copy", "200 for /addon", str(status))
    page = body.decode("utf-8")
    for key in ("what", "why"):
        if _voice_paragraph(addon, key) not in page:
            _fail("voice-copy", f"the addon page carries addon.toml {key!r}",
                  page[:1500])
    if "and writes one Lua file to your SavedVariables folder" in page:
        _fail("voice-copy", "no system copy of the addon paragraph",
              "the old string is still on the page")

    status, body, _ = _captured(ctx, "/ask", {"q": ["zxcvbnm"]})
    if status != 200:
        _fail("voice-copy", "200 for the ask menu", str(status))
    page = body.decode("utf-8")
    if _voice_paragraph(refusals, "text") not in page:
        _fail("voice-copy", "the refusal menu carries refusals.toml 'text'",
              page[:1500])

    status, text = _plan_response(ctx)
    if status != 200:
        _fail("voice-copy", "200 for the plan page", f"{status} {text[:300]}")
    for key in ("caveat", "thin"):
        if _voice_paragraph(market, key) not in text:
            _fail("voice-copy", f"the plan page carries market.toml {key!r}",
                  text[:1500])
    if "this figure is one auction house's snapshot priced" in text:
        _fail("voice-copy", "no system copy of the market caveat",
              "the old string is still on the page")


# ---------------------------------------------------------------- /ask dispatch

# One row per visitor intent in `ask.INTENTS`. `line` is what a player would
# type, `schema` is the document `/ask` must draw for it, `needles` are the
# lines on that page that make the answer that answer, and `same` is the route
# the same question reaches directly — the blocks must be identical, or `/ask`
# is a second renderer by another name.
#
# `missing` is set for the three auction screens: their routes take a character,
# race, professions and realm, and no phrasing carries all four, so the honest
# answer is the menu naming those fields. A dispatch that invented values to
# reach the screen would be the guess this module forbids.
ASK_ROWS = (
    {"intent": "search", "line": "search for thunderfury",
     "schema": "search-results",
     "needles": ("Thunderfury, Blessed Blade of the Windseeker",
                 'href="/item/19019"'),
     "same": ("/search", {"q": ["thunderfury"]})},
    # The acquisition question is the search row's question in the verbs a
    # player actually types, and it is its own case because the template can be
    # lost two ways: drop it and the line falls to the menu, point it at another
    # route and the bytes stop matching /search. The comparison against that
    # route is what keeps /ask a dispatcher rather than a second renderer.
    {"intent": "search", "case": "ask-acquire",
     "line": "where do i get thunderfury", "schema": "search-results",
     "needles": ("Thunderfury, Blessed Blade of the Windseeker",
                 'href="/item/19019"'),
     "same": ("/search", {"q": ["thunderfury"]})},
    {"intent": "item", "line": "item 19019", "schema": "item-page",
     "needles": ("Thunderfury, Blessed Blade of the Windseeker",
                 "One-Handed Sword"),
     "same": ("/item/19019", {})},
    {"intent": "item_tooltip", "line": "tooltip for 19019",
     "schema": "item-tooltip", "needles": ("Thunderfury",),
     "same": ("/item/19019/tooltip", {})},
    {"intent": "quest", "line": "quest 868", "schema": "quest-page",
     "needles": ("The Ardent Errand", "Objectives (2)"),
     "same": ("/quest/868", {})},
    {"intent": "npc", "line": "npc 5827", "schema": "npc-page",
     "needles": ("Brontus", "Drops (3)"),
     "same": ("/npc/5827", {})},
    {"intent": "leveling", "line": "what next at 43", "schema": "leveling-plan",
     "needles": ("Leveling plan", 'data-refusal="quest_state_required"'),
     "env": {"NOTTHOTT_HOME": GPS_CANARY},
     "same": ("/plan/leveling", {"level": ["43"]})},
    {"intent": "turnins", "line": "turn in 868", "schema": "quest-endpoints",
     "needles": ("Turn-in locations", 'data-refusal="quest_pack_unavailable"'),
     "env": {"NOTTHOTT_HOME": GPS_CANARY},
     "same": ("/plan/turnins", {"ids": ["868"]})},
    # The slot reaches the engine: the page names the character whose quest log
    # it looked for, and the fixture has no folder for that slug, so the refusal
    # is the tool's own named one rather than a 500.
    {"intent": "open_quests", "line": "open quests at 43 for ada-lovelace",
     "schema": "leveling-plan",
     "needles": ("quest log: ada-lovelace", 'data-refusal="no_state_folder"'),
     "env": {"NOTTHOTT_HOME": GPS_CANARY},
     "same": ("/plan/leveling", {"level": ["43"],
                                 "character": ["ada-lovelace"]})},
    # PATH="" pins the first dependency the drafter checks, so the refusal is
    # the fixture's (`node_missing`) and not this host's.
    {"intent": "drafted_guide", "line": "draft my guide for ada-lovelace",
     "schema": "drafted-guide",
     "needles": ("ada-lovelace", 'data-refusal="node_missing"'),
     "env": {"NOTTHOTT_HOME": GPS_CANARY, "PATH": ""},
     "same": ("/plan/guide/ada-lovelace", {})},
    {"intent": "auction_plan", "line": "what should i craft with 500g",
     "schema": "ask-menu", "needles": ("The missing field", "Character"),
     "missing": ("character", "race", "professions", "realm")},
    {"intent": "auction_report", "line": "plan verdict", "schema": "ask-menu",
     "needles": ("The missing field", "Character"),
     "missing": ("character", "race", "professions", "realm")},
    {"intent": "recipe_flips", "line": "per-craft margins", "schema": "ask-menu",
     "needles": ("The missing field", "Character"),
     "missing": ("character", "race", "professions", "realm")},
    {"intent": "profession_gold", "line": "what professions should i take",
     "schema": "wow-auction-professions/1",
     "needles": ("Which professions pay", "not a tier list",
                 "Professions that clear this book"),
     "same": ("/professions", {})},
    # Both auction screens are one page now, so each intent draws both schemas
    # from one dispatch: the flip section is canonical and the vendor section
    # sits under it, whichever line the visitor typed.
    {"intent": "flip_scan", "line": "flip scan",
     "schemas": ("wow-auction-flip-scan/1", "wow-auction-vendor-watch/1"),
     "needles": ("Flip scan", "No item clears that floor", "Vendor watch",
                 "One snapshot for this page"),
     "same": ("/flip-scan", {})},
    {"intent": "vendor_watch", "line": "vendor watch",
     "schemas": ("wow-auction-flip-scan/1", "wow-auction-vendor-watch/1"),
     "needles": ("Vendor watch", "Vendor stock is finite", "Flip scan",
                 "One snapshot for this page"),
     "same": ("/vendor-watch", {})},
    {"intent": "addon_install", "line": "how do i install the addon",
     "schema": "addon-install",
     "needles": ("Install the Notthott.bot Addon",
                 "World of Warcraft/_forever_/Interface/AddOns/Notthott",
                 "/notthott"),
     "same": ("/addon", {})},
    {"intent": "timeline", "line": "what changed in the patch",
     "schema": "timeline-page", "needles": ("Patch timeline", "1.60.1"),
     "same": ("/timeline", {})},
    {"intent": "about", "line": "who runs notthott",
     "schema": "about-page",
     "needles": ("About the webmaster",
                 "I got tired of a million Wowhead searches."),
     "same": ("/about", {})},
    {"intent": "how", "line": "how is an answer made", "schema": "how-page",
     "needles": ("How an answer is made",
                 "no model anywhere in the loop",
                 "testing/no_model_gate.py"),
     "same": ("/how", {})},
    {"intent": "gaps", "line": "what can't this site answer",
     "schema": "gaps-page",
     "needles": ("What this site cannot answer",
                 "Capabilities that are not built yet",
                 "Why a page refuses instead of guessing"),
     "same": ("/gaps", {})},
    {"intent": "dump_upload", "line": "upload my dump", "schema": "dump-plan",
     "needles": ("Your dump", 'action="/upload"'),
     "same": ("/upload", {})},
    {"intent": "character", "line": "show character ada-lovelace",
     "schema": "character-page",
     "needles": ("Ada Lovelace", "Completed quests"),
     "same": ("/character/ada-lovelace", {})},
)


def _captured(ctx, path, query, env=None):
    """One request, with every (schema id, document, blocks) the renderer drew.

    Patching `view.blocks` is the only honest way to know which schema a page
    used: the HTML does not carry the id, and a case that called the renderer
    itself would test the renderer instead of the dispatcher.
    """
    drawn = []
    original = ctx.view.blocks

    def recorder(schema_id, document):
        blocks = original(schema_id, document)
        drawn.append({"schema": schema_id, "document": document,
                      "blocks": blocks})
        return blocks

    ctx.view.blocks = recorder
    try:
        with _env(**(env or {})):
            status, _, body, _ = ctx.server.respond(
                path, query, ctx.read_db, ctx.read_db, ctx.character_fixture,
                auction=ctx.auction)
    finally:
        ctx.view.blocks = original
    return status, body, drawn


def _first_difference(left, right):
    """The first byte two pages disagree on, for the failure message."""
    for index in range(min(len(left), len(right))):
        if left[index] != right[index]:
            return f"byte {index}"
    return f"byte {min(len(left), len(right))} (length {len(left)} vs {len(right)})"


def _ask_intent_case(row):
    """One case per intent: question in, schema out, and the page's own proof."""
    case = row.get("case") or f"ask-intent:{row['intent']}"

    def check(ctx):
        env = row.get("env") or {}
        status, body, drawn = _captured(ctx, "/ask", {"q": [row["line"]]}, env)
        text = body.decode("utf-8")
        expected = tuple(row.get("schemas") or (row.get("schema"),))
        if len(drawn) != len(expected):
            _fail(case, f"{len(expected)} document(s) for {row['line']!r}",
                  f"{len(drawn)} schema(s) drawn: {[e['schema'] for e in drawn]}",
                  _artifact(body))
        got = tuple(entry["schema"] for entry in drawn)
        if got != expected:
            _fail(case, f"{row['line']!r} draws {', '.join(expected)}",
                  f"{', '.join(got)} drawn (status {status})", _artifact(body))
        # The intent, not only the document: two intents can now draw one
        # composed page, so a phrasing pointed at the wrong intent must still
        # go red even when both routes render the same sections.
        resolved = ctx.server._resume_ask(None, row["line"], ctx.read_db)
        if getattr(resolved, "intent", None) != row["intent"]:
            _fail(case, f"the line resolves to the {row['intent']!r} intent",
                  f"it resolved to {getattr(resolved, 'intent', None)!r}",
                  _artifact(body))
        if status != 200:
            _fail(case, "200 for a question the site answers",
                  f"{status}", _artifact(body))
        for needle in row["needles"]:
            if needle not in text:
                _fail(case, f"{needle!r} on the {', '.join(expected)} page",
                      text[:600], _artifact(body))
        if row.get("schema") == "ask-menu":
            entry = drawn[0]["document"].get("intent") or {}
            if entry.get("name") != row["intent"]:
                _fail(case, f"the page names {row['intent']!r}",
                      f"it named {entry.get('name')!r}", _artifact(body))
            named = [item["slot"]
                     for item in drawn[0]["document"].get("missing") or []]
            if tuple(named) != row["missing"]:
                _fail(case, f"the missing field(s) {row['missing']}", f"{named}",
                      _artifact(body))
        if row.get("same"):
            path, query = row["same"]
            other_status, other_body, other_drawn = _captured(ctx, path, query, env)
            if other_status != status:
                _fail(case, f"{path} answers {status}", f"{other_status}",
                      _artifact(other_body))
            if [e["schema"] for e in other_drawn] != [e["schema"] for e in drawn]:
                _fail(case, f"the schema {path} draws",
                      f"{[e['schema'] for e in other_drawn]}")
            for want, got in zip(other_drawn, drawn):
                if want["blocks"] != got["blocks"]:
                    _fail(case, f"the blocks {path} draws, block for block",
                          _block_diff(want["blocks"], got["blocks"]),
                          _artifact(body))

    check.__name__ = ("case_" + case.replace("-", "_").replace(":", "_")
                      if row.get("case")
                      else "case_ask_intent_" + row["intent"].replace("_", ""))
    return case, check


ASK_CASES = tuple(_ask_intent_case(row) for row in ASK_ROWS)

# The page `/ask` draws for itself: the ambiguity between the item page and the
# quest page. Both candidates, their phrasings, the search that turns a name
# into an id and the menu footer land in these bytes; nothing in them comes from
# a clock, a set or a hash seed.
ASK_GOLDEN_LINE = "thunderfury"
ASK_GOLDEN = "ask-thunderfury.html"


def case_ask_golden(ctx):
    """The `/ask` page is byte-identical to the frozen copy, twice over."""
    status, body, drawn = _captured(ctx, "/ask",
                                    {"q": [ASK_GOLDEN_LINE]},
                                    {"NOTTHOTT_HOME": GPS_CANARY})
    if status != 200 or [entry["schema"] for entry in drawn] != ["ask-menu"]:
        _fail("ask-golden", "200 and ask-menu for the ambiguous line",
              f"{status} {[entry['schema'] for entry in drawn]}")
    _compare_golden(ctx, "ask-golden", body)
    again = _captured(ctx, "/ask", {"q": [ASK_GOLDEN_LINE]},
                      {"NOTTHOTT_HOME": GPS_CANARY})[1]
    if again != body:
        _fail("ask-golden", "the same line draws the same bytes",
              "two renders in one process differ")


# The door's outcome codes live in `wow-site/absence.py`; the gate holds every
# emitted attribute to that set rather than to its own copy of the words.
def _answer_region(body):
    """The opening tag of the one answer region, or "" when none was drawn."""
    match = re.search(r'<div class="answer"([^>]*)>', body)
    return match.group(1) if match else ""


def _answer_reason(body):
    """(reason, slot) the answer region states; ("", "") when it states none."""
    attrs = _answer_region(body)
    reason = re.search(r'data-reason="([^"]*)"', attrs)
    slot = re.search(r'data-slot="([^"]*)"', attrs)
    return ((reason.group(1) if reason else ""),
            (slot.group(1) if slot else ""))


def case_ask_reason(ctx):
    """Every `/ask` outcome states a closed-set code on its answer region.

    Three outcomes, one attribute on the region the door wraps: an answered
    line carries the facets the route filled from its own defaults, a refusal
    names the field it needs (or says the line was not readable), and the
    search fall-through says the door had no route of its own. The codes are
    read back through `absence.ask_reason`, so the set is the module's and not
    the gate's copy, and the prose is the same sentence the answer was read
    from — the code rides beside it and never replaces a word.
    """
    import absence

    cases = (
        # line, reason, slot, a sentence the surface still says
        ("what next at 43", "slot-missing", "character,faction",
         "Leveling plan"),
        ("what next", "slot-missing", "level", "but it needs Level"),
        ("zxcvbnm", "unreadable", "", "Nothing here reads"),
        ("thunderfury", "unreadable", "", "fits more than one answer"),
        ("search for thunderfury", "no-route", "", "Search: thunderfury"),
    )
    for line, reason, slot, prose in cases:
        status, _content_type, body, _response = ctx.server.respond(
            "/ask", {"q": [line]}, ctx.read_db, ctx.read_db,
            ctx.character_fixture)
        text = body.decode("utf-8")
        if status != 200:
            _fail("ask-reason", f"200 for {line!r}", str(status))
        got_reason, got_slot = _answer_reason(text)
        if got_reason != reason:
            _fail("ask-reason", f"{line!r} states data-reason={reason!r}",
                  f"{got_reason!r} on {_answer_region(text)!r}")
        if got_slot != slot:
            _fail("ask-reason", f"{line!r} states data-slot={slot!r}",
                  f"{got_slot!r} on {_answer_region(text)!r}")
        if got_reason not in absence.ASK_REASONS:
            _fail("ask-reason", f"{line!r} names a closed-set reason",
                  f"{got_reason!r} not in {absence.ASK_REASONS}")
        try:
            absence.ask_reason(got_reason)
        except ValueError:
            _fail("ask-reason", f"{line!r} passes the closed-set check",
                  f"ask_reason refused its own code {got_reason!r}")
        if prose not in text:
            _fail("ask-reason", f"{line!r} still says {prose!r}", text[:800])

    # The set is closed: an outcome nobody registered raises rather than
    # shipping as an attribute no tool can name.
    try:
        absence.ask_reason("answered")
    except ValueError:
        pass
    else:
        _fail("ask-reason", "an unregistered outcome raises",
              "absence.ask_reason('answered') returned a code")

    # The attribute is the door's chrome, not the answer's: the same line
    # answered directly is the same words, and that page draws no region at all.
    _s, _ct, asked, _r = ctx.server.respond(
        "/ask", {"q": ["what next at 43"]}, ctx.read_db, ctx.read_db,
        ctx.character_fixture)
    _s, _ct, direct, _r = ctx.server.respond(
        "/plan/leveling", {"level": ["43"]}, ctx.read_db, ctx.read_db,
        ctx.character_fixture)
    spoken = lambda body: " ".join(re.sub(r"<[^>]+>", " ", body.decode("utf-8")).split())
    if spoken(asked) != spoken(direct):
        _fail("ask-reason",
              "the answered page says exactly what its route's own page says",
              "the prose moved with the code")
    if _answer_region(direct.decode("utf-8")):
        _fail("ask-reason", "the direct route draws no answer region",
              "a page that did not come through the door announced one")


# ---------------------------------------------------------------- conversation

# A turn is the question as typed plus the document the existing renderer
# produces. These cases hold the column to the two doors it borrows: the answer
# is the document `/ask` re-routes to, block for block, and the history is the
# question lines alone, so a shared link re-derives the same conversation and
# carries no slot to smuggle across a turn boundary.
CHAT_THREE = ("search for thunderfury", "item 19019",
              "show character ada-lovelace")


def _chat_page(ctx, query, env=None):
    with _env(**(env or {})):
        status, _content_type, body, _response = ctx.server.respond(
            "/chat", query, ctx.read_db, ctx.read_db, ctx.character_fixture)
    return status, body.decode("utf-8")


def _chat_turns(ctx, lines, env=None):
    with _env(**(env or {})):
        document = ctx.server.chat_document(
            list(lines), ctx.read_db, ctx.read_db, ctx.character_fixture)
    return document["turns"]


def _turn_heading(turn):
    """The answer's own heading: the page block the route's document starts with."""
    for block in turn["blocks"]:
        if block.get("kind") == "page":
            return block.get("heading") or ""
    return ""


def case_chat_page(ctx):
    """`/chat` with nothing asked: the column, the one box, no dead control.

    The blocks are quoted, because this page is the column's whole shape. The
    box is a plain GET to `/chat` with no hidden turn in it — the history is the
    URL, and a page with no script still submits one question — and the clear
    control is drawn `hidden`, because the history it clears is the browser's
    and only a script can honour it.
    """
    status, text = _chat_page(ctx, {})
    if status != 200:
        _fail("chat-page", "200 for an empty column", str(status))
    blocks = ctx.view.blocks("chat-page", {"turns": [], "cap": 20})
    footer = blocks[-1] if blocks else {}
    receipt = footer.pop("receipt", None) if isinstance(footer, dict) else None
    if isinstance(footer, dict):
        footer.pop("release", None)  # projected identity, held by release-line
    expected = [
        {"kind": "page", "title": "Chat \u2014 Notthott", "heading": "Chat",
         "subhead": ctx.view.CHAT_SUBHEAD, "scripts": ["/static/chat.js"]},
        {"kind": "chat", "turns": [], "cap": 20, "empty": ctx.view.CHAT_EMPTY,
         "clear": "Clear history"},
        {"kind": "search", "action": "/chat", "name": "q", "value": "",
         "placeholder": "what next at 43", "submit": "Ask",
         "label": "Ask a question", "minlength": 1},
        {"kind": "footer", "lines": list(ctx.view.CHAT_FOOTER)
         + [{"text": ctx.view.SOURCE_TEXT, "href": ctx.view.SOURCE_URL}]},
    ]
    if blocks != expected:
        _fail("chat-page", "the quoted empty column", _block_diff(expected, blocks))
    # The footer's receipt is the projection for this schema, not a literal.
    projection = ctx.receipts.load(ctx.module_dir / "data" / "receipts.json")
    wanted = projection["pages"]["chat-page"]
    if receipt is None:
        _fail("chat-page", "a receipt in the chat footer", "absent")
    if [entry["path"] for entry in receipt["scripts"]] != wanted["entry_points"]:
        _fail("chat-page", "the receipt's projected entry points",
              receipt["scripts"])
    if [entry["path"] for entry in receipt["gates"]] != wanted["gates"]:
        _fail("chat-page", "the receipt's projected gates", receipt["gates"])
    for needle in ('<script src="/static/chat.js" defer></script>',
                   'action="/chat"', 'name="q"', "data-chat-column",
                   "data-chat-empty", 'role="log"', 'minlength="1"'):
        if needle not in text:
            _fail("chat-page", f"{needle!r} on the page", text[:400])
    if 'type="hidden"' in text:
        _fail("chat-page", "the box carries no hidden turn",
              "a hidden field was drawn; the history is the URL's")
    if re.search(r'class="chat__clear"[^>]*\bhidden\b', text) is None:
        _fail("chat-page", "the clear control is drawn hidden",
              "a page with no script would show a button that does nothing")
    if re.search(r'class="chat__empty"[^>]*\bhidden\b', text) is not None:
        _fail("chat-page", "the empty hint is visible with no turns",
              "an empty column drew nothing saying so")


def case_chat_turns(ctx):
    """Three lines, three documents, each the one its own route draws.

    The identity this case exists for: a turn's blocks are the blocks `/ask`
    re-routes to for the same line, less the answer's own question box (the
    column owns the one box). Not similar blocks — the same list. And with no
    history a submission is exactly one turn, which is what the page does when
    the script never runs.
    """
    turns = _chat_turns(ctx, CHAT_THREE)
    if [turn["line"] for turn in turns] != list(CHAT_THREE):
        _fail("chat-turns", "one turn per line, in the order typed",
              f"{[turn['line'] for turn in turns]}")
    for turn in turns:
        _status, _body, drawn = _captured(ctx, "/ask", {"q": [turn["line"]]})
        if not drawn:
            _fail("chat-turns", f"{turn['line']!r} draws a document", "none")
        want = [block for block in drawn[-1]["blocks"]
                if block.get("kind") not in ("search", "comments")]
        if turn["blocks"] != want:
            _fail("chat-turns",
                  f"the blocks {turn['line']!r} draws at its own door",
                  _block_diff(want, turn["blocks"]))
    if any(block.get("kind") == "search" for turn in turns
           for block in turn["blocks"]):
        _fail("chat-turns", "no turn carries a second question box",
              "a search block reached the column")

    status, text = _chat_page(ctx, {"t": ["\n".join(CHAT_THREE)]})
    if status != 200 or text.count('class="turn"') != 3:
        _fail("chat-turns", "three turns on the page a link names",
              f"{status}, {text.count(chr(34) + 'turn' + chr(34))} turn(s)")
    for needle in ('data-line="item 19019"', "Thunderfury, Blessed Blade",
                   "Ada Lovelace"):
        if needle not in text:
            _fail("chat-turns", f"{needle!r} on the shared page", text[:600])

    # No history, one question: the /ask behaviour, unchanged.
    status, text = _chat_page(ctx, {"q": ["item 19019"]})
    if status != 200 or text.count('class="turn"') != 1:
        _fail("chat-turns", "a lone ?q= is exactly one turn",
              f"{status}, {text.count(chr(34) + 'turn' + chr(34))} turn(s)")


def case_chat_share(ctx):
    """A shared link is the conversation, server-rendered and identical.

    Three claims. The `?t=` page answers every line with no script involved.
    The fragment a live append receives for the newest turn is byte-identical to
    that turn inside the shared page, so an appended turn and a restored turn
    are one drawing from one renderer. And the same link draws the same bytes
    twice, because nothing in the column reads a clock.
    """
    query = {"t": ["\n".join(CHAT_THREE)]}
    status, text = _chat_page(ctx, query)
    if status != 200:
        _fail("chat-share", "200 for a conversation link", str(status))
    newest = {"t": ["\n".join(CHAT_THREE[:-1])], "q": [CHAT_THREE[-1]],
              "fragment": ["1"]}
    status, fragment = _chat_page(ctx, newest)
    if status != 200 or not fragment.lstrip().startswith('<section class="turn"'):
        _fail("chat-share", "the newest turn as a fragment",
              f"{status}, {fragment[:160]!r}")
    if "<html" in fragment or "data-chat-column" in fragment:
        _fail("chat-share", "the fragment is a turn, not a page", fragment[:200])
    if fragment.strip() not in text:
        _fail("chat-share", "the appended fragment is the turn the page draws",
              f"differs at {_first_difference(fragment.strip(), text)}")
    if text.count('class="turn"') != 3:
        _fail("chat-share", "the link's three turns", f"{text.count('class=\"turn\"')}")
    again = _chat_page(ctx, query)[1]
    if again != text:
        _fail("chat-share", "the same link draws the same bytes",
              "two renders in one process differ")
    status, _plain = _chat_page(ctx, {"fragment": ["1"]})
    if status != 400:
        _fail("chat-share", "400 for a fragment with no turn", str(status))


def case_chat_boundary(ctx):
    """A turn boundary carries the question, never a slot of its own.

    `ask.resume` completes a pending question with the next line and drops a
    value the route would refuse. Two consequences are asserted, because they
    are what a column gets wrong: a value said once is not inherited by a later
    turn ("43" completes "what next"; the same "43" two turns later is a bare
    number that fits three pages, and the column has to ask), and a follow-up
    value does not leak forward ("what about 44" answers level 44; the next
    question is not a leveling question).
    """
    turns = _chat_turns(ctx, ["what next", "43", "43"])
    if _turn_heading(turns[1]) != "Leveling plan":
        _fail("chat-boundary", "'43' after 'what next' completes the leveling question",
              _turn_heading(turns[1]))
    if "level 43" not in _block_text(turns[1]["blocks"]).lower():
        _fail("chat-boundary", "the level the carried line supplied",
              _block_text(turns[1]["blocks"])[:200])
    if _turn_heading(turns[2]) != "Ask":
        _fail("chat-boundary", "a second '43' is the choice page, not a level",
              f"it drew {_turn_heading(turns[2])!r} with the finished turn's level")
    if "Which one?" not in _block_text(turns[2]["blocks"]):
        _fail("chat-boundary", "the second '43' offers the three pages it fits",
              _block_text(turns[2]["blocks"])[:300])

    turns = _chat_turns(ctx, ["what next", "what about 44", "thunderfury"])
    if _turn_heading(turns[1]) != "Leveling plan":
        _fail("chat-boundary", "'what about 44' completes the leveling question",
              _turn_heading(turns[1]))
    if "level 44" not in _block_text(turns[1]["blocks"]).lower():
        _fail("chat-boundary", "the level the follow-up named",
              _block_text(turns[1]["blocks"])[:200])
    later = _prose_text(_block_text(turns[2]["blocks"])).lower()
    if "level 44" in later:
        _fail("chat-boundary", "the follow-up's level does not leak forward",
              later[:300])
    if _turn_heading(turns[2]) != "Ask" or "which one?" not in later:
        _fail("chat-boundary", "'thunderfury' after a plan is its own question",
              _turn_heading(turns[2]))

    # The cap is the server's too: a link can carry more lines than a column
    # keeps, and the oldest is what goes.
    lines = [f"search for item {number}" for number in range(1, 26)]
    capped = _chat_turns(ctx, lines)
    if len(capped) != ctx.server.CHAT_TURN_CAP:
        _fail("chat-boundary", f"{ctx.server.CHAT_TURN_CAP} turns at most",
              f"{len(capped)}")
    if capped[0]["line"] != lines[-ctx.server.CHAT_TURN_CAP]:
        _fail("chat-boundary", "the oldest turn is the one dropped",
              f"kept from {capped[0]['line']!r}")
    long_line = "x" * (ctx.server.CHAT_LINE_MAX + 260)
    kept = _chat_page(ctx, {"q": [long_line]})[0]
    if kept != 200:
        _fail("chat-boundary", "200 for an over-long line", str(kept))
    if len(ctx.server.chat_lines({"q": [long_line]})[0]) != ctx.server.CHAT_LINE_MAX:
        _fail("chat-boundary",
              f"a line is cut to {ctx.server.CHAT_LINE_MAX} characters",
              str(len(ctx.server.chat_lines({"q": [long_line]})[0])))


def case_chat_media(ctx):
    """Nothing in the column is fetched from a third party; its weight is measured.

    Every `src` and `href` the page loads is the site's own path, the script
    names no other host, and the whole thing — page plus the four files the
    shell loads — is small enough to print as a number and cap. A framework
    bundle or an image in a turn would trip this.
    """
    status, text = _chat_page(ctx, {"t": ["\n".join(CHAT_THREE)]})
    if status != 200:
        _fail("chat-media", "200 for the measured conversation", str(status))
    loaded = re.findall(r'<(?:script|link|img)\b[^>]*?\b(?:src|href)="([^"]+)"',
                        text)
    if not loaded:
        _fail("chat-media", "the page loads its own stylesheet and scripts", "none")
    foreign = [value for value in loaded
               if value.startswith(("http:", "https:", "//"))]
    if foreign:
        _fail("chat-media", "every fetched asset is same-origin", str(foreign))
    for value in loaded:
        if not value.startswith("/"):
            _fail("chat-media", "every fetched asset is a site path", value)
    static = ("style.css", "tooltip.css", "tooltip.js", "chat.js")
    script = ctx.module_dir / "static" / "chat.js"
    if not script.is_file():
        _fail("chat-media", "wow-site/static/chat.js", "missing")
    if re.search(r"https?://", script.read_text(encoding="utf-8")):
        _fail("chat-media", "the column's script names no remote host",
              "a URL is in chat.js")
    page = len(text.encode("utf-8"))
    assets = sum((ctx.module_dir / "static" / name).stat().st_size
                 for name in static)
    print(f"chat: {page:,} B page + {assets:,} B hand-written assets = {page + assets:,} B")
    if page > 64_000:
        _fail("chat-media", "a three-turn page under 64 KB", f"{page:,} B")
    if assets > 64_000:
        _fail("chat-media", "the shell's assets under 64 KB", f"{assets:,} B")

    # The page's whole weight, not just the hand-written four: the vendored
    # stylesheet is the new constant on every page, and it is only honest if the
    # gate both counts it and checks it is the copy the vendor manifest hashes —
    # a stylesheet served from vendor/ and unhashed is the defect this closes.
    vendored = {}
    for value in loaded:
        if not value.startswith("/vendor/"):
            continue
        entry = ctx.server.VENDOR_STATIC.get(value[len("/vendor/"):])
        if entry is None:
            _fail("chat-media", f"{value} is a stylesheet the server serves",
                  "not in server.VENDOR_STATIC")
        _content_type, path = entry
        if not path.is_file():
            _fail("chat-media", f"{value} is a file in the tree", str(path))
        vendored[value] = (path, path.stat().st_size)
    manifest = json.loads((ctx.module_dir.parent / "vendor" / "MANIFEST.json")
                          .read_text(encoding="utf-8"))
    claimed = {item["path"]
               for entry in manifest.get("entries") or []
               for item in entry.get("files") or []}
    for value, (path, size) in vendored.items():
        rel = path.relative_to(ctx.module_dir.parent).as_posix()
        if rel not in claimed:
            _fail("chat-media", f"{rel} is pinned in vendor/MANIFEST.json",
                  "no entry claims it")
        print(f"chat: {value} {size:,} B, pinned by vendor/MANIFEST.json")
    print(f"chat: {page + assets + sum(size for _path, size in vendored.values()):,} B "
          "for the page including the vendored stylesheet")


def case_shell_landmarks(ctx):
    """The shell's two landmarks are in the bytes, on every surface.

    `nav` was the design system's measured gap: no page linked to the doors but
    `/search`, and no page carried a `nav` at all (`docs/design-system.md` §2.1,
    §2.2). This proves the fix from rendered bytes rather than from the CSS a
    card says it wrote — one `nav` landmark labelled `site` on every surface, the
    skip link first inside it, both doors in order, a `main` the skip link can
    land on, and on `/chat` a native `<dialog>` whose behaviour is the platform's:
    `showModal()` in the page's own script, no vendored modal, no polyfill.
    """
    shell = {
        "nav": '<nav class="site__nav" aria-label="site">',
        "skip": '<a class="visually-hidden-focusable" href="#main">',
        "ask": '<a class="nav-link" href="/ask">',
        "search": '<a class="nav-link" href="/search">',
        "main": '<main class="page" id="main" tabindex="-1">',
    }
    for path, query in (
        ("/ask", {"q": ["thunder"]}),
        ("/chat", {"t": ["\n".join(CHAT_THREE)]}),
        (f"/item/{GOLDEN_ITEM}", {}),
    ):
        status, _content_type, body, _response = ctx.server.respond(
            path, query, ctx.read_db, ctx.read_db, ctx.character_fixture)
        if status != 200:
            _fail("shell-landmarks", f"200 for {path}", str(status))
        text = body.decode("utf-8")
        if text.count("<nav") != 1:
            _fail("shell-landmarks", f"one nav landmark on {path}",
                  str(text.count("<nav")))
        for needle in shell.values():
            if needle not in text:
                header = text[text.find("<header"):text.find("</header>")]
                _fail("shell-landmarks", f"{needle!r} on {path}", header[:300])
        interior = text[text.find("<nav"):text.find("</nav>")]
        positions = [interior.find(shell[key]) for key in ("skip", "ask", "search")]
        if -1 in positions or positions != sorted(positions):
            _fail("shell-landmarks",
                  f"skip link, then /ask, then /search, in that order, on {path}",
                  str(positions))

    status, _content_type, body, _response = ctx.server.respond(
        "/chat", {"t": ["\n".join(CHAT_THREE)]}, ctx.read_db, ctx.read_db,
        ctx.character_fixture)
    text = body.decode("utf-8")
    if text.count("<dialog") != 1:
        _fail("shell-landmarks", "one native <dialog> on /chat",
              str(text.count("<dialog")))
    if '<form method="dialog"' not in text:
        _fail("shell-landmarks", 'a method="dialog" form in the confirm', "missing")
    script = (ctx.module_dir / "static" / "chat.js").read_text(encoding="utf-8")
    for needle in ("showModal()", 'addEventListener("close"'):
        if needle not in script:
            _fail("shell-landmarks", f"{needle} in chat.js", "missing")
    if re.search(r'/vendor/[^"]+\.js', text):
        _fail("shell-landmarks", "no vendored script on /chat", "a /vendor/ .js is linked")


# ---------------------------------------------------------------- doc contract

# One entry per canary self_test plants, in the order it plants them. The count
# it prints and the doc contract below both read this tuple, and self_test fails
# if the executed canaries differ. A new canary therefore has to be named here,
# which is what turns a doc that still quotes the old number red.
CANARY_LABELS = (
    "omnibar canary",
    "receipt-date canary",
    "shape-vs-host canary",
    "shape-build canary",
    "search-join canary",
    "item-golden canary",
    "bless-unrecognised canary",
    "bless-in-ci canary",
    "bless-confirm canary",
    "bless-writes canary",
    "view-completeness canary",
    "block-renderer canary",
    "source-order canary",
    "unlisted-kind canary",
    "zero-row-unverified canary",
    "source-attribution canary",
    "one-row-source canary",
    "armory-caveat canary",
    "no-eval canary",
    "no-write canary",
    "depth-bound canary",
    "character-bound canary",
    "reputation-file canary",
    "leveling-refusal canary",
    "quest-id bound canary",
    "drafted-host-gate canary",
    "drafted-path-sanitiser canary",
    "doc-canary-count canary",
    "ask-manifest canary",
    "ask-menu canary",
    "ask-choice canary",
    "ask-missing canary",
    "ask-intent canary",
    "ask-guess canary",
    "ask-render canary",
    "ask-reason canary",
    "ask-addon canary",
    "voice-copy canary",
    "client-refusal canary",
    "zero-vendor canary",
    "item-icon canary",
    "client-block detail canary",
    "client-block reader canary",
    "client-block icon canary",
    "item-description canary",
    "absence-subclass canary",
    "about-page canary",
    "about-page-stamp canary",
    "comments-determinism canary",
    "comments-isolation canary",
    "commenter-provenance canary",
    "cast-bytes cast.json canary",
    "cast-bytes looks canary",
    "cast-bytes tracked-tables canary",
    "comment-vocabulary canary",
    "comments-silent npc canary",
    "comments-silent spell canary",
    "comments-silent set canary",
    "comments-world canary",
    "comments-world transfer canary",
    "comments-world reachable canary",
    "comment-era unpinnable canary",
    "comment-era forever canary",
    "comment-era client canary",
    "comment-era literal canary",
    "chat-page canary",
    "chat-boundary canary",
    "chat-share canary",
    "chat-media canary",
    "quest-facts-source canary",
    "quest-zone-header canary",
    "quest-zone-column canary",
    "possession-claim canary",
    "possession-leak canary",
    "thanks-ledger canary",
    "thanks-copy canary",
    "source-chips canary",
    "availability-badge canary",
    "availability-honesty canary",
    "receipt-line canary",
    "prove-page canary",
    "release-line canary",
    "timeline-page canary",
    "timeline-token-wrap canary",
    "absence-phrases canary",
    "quality-colours canary",
    "quality-paint canary",
    "roadmap-page canary",
    "how-path canary",
    "gaps-row canary",
    "gaps-promise canary",
    "gaps-state canary",
    "gaps-undeclared canary",
    "absence-damage canary",
    "absence-type canary",
    "absence-effect canary",
    "client-markup canary",
    "provenance-agreement canary",
    "provenance-stamp canary",
    "provenance-chip canary",
    "plan-schema canary",
    "traceback canary",
    "plan-no-write canary",
    "screen-machine-mode canary",
    "client-none canary",
    "flag-false canary",
    "suggest-route canary",
    "suggest-rank canary",
    "suggest-ghost canary",
    "suggest-paint canary",
    "pulse-stale canary",
    "wow-site-capability-unregistered canary",
    "wow-site-capability-registered-missing canary",
    "item-model canary",
    "npc-model canary",
    "market-compose canary",
    "flip-reader canary",
)

# The docs that document these two gates. CHANGELOG.md is deliberately out of
# scope: an entry records what shipped at a version, so its numbers are history
# and must not be rewritten — addon_release also plants a different count for
# its own self-test. The wow-site docs currently quote no chat count (#52
# dropped it), so the chat half of this case is dormant until a number returns;
# the capability lines still quote one, and the self-test's own canary proves
# this case fails when a quoted number goes stale.
DOC_CANARY_FILES = ("README.md", "MODULE.md", "AGENTS.md")
DOC_CANARY_TOOLS = {
    "testing/site_gates.py": "site_gates",
    "testing/capability_gate.py": "capability_gate",
}
NUMBER_WORDS: dict[str, int] = dict(zip(
    ("one two three four five six seven eight nine ten eleven twelve thirteen "
     "fourteen fifteen sixteen seventeen eighteen nineteen twenty").split(),
    range(1, 21)))
_NUM = "|".join(NUMBER_WORDS) + r"|\d+"
QUOTED_BEFORE = re.compile(rf"\b({_NUM})\s+planted\s+defects?\b", re.IGNORECASE)
QUOTED_AFTER = re.compile(rf"\bplants?\s+({_NUM})\s+defects?\b", re.IGNORECASE)


def _quoted_count(line):
    """The canary count a doc line quotes, or None when it quotes no number."""
    for pattern in (QUOTED_BEFORE, QUOTED_AFTER):
        match = pattern.search(line)
        if not match:
            continue
        token = match.group(1).lower()
        return int(token) if token.isdigit() else int(NUMBER_WORDS[token])
    return None


def _capability_canary_count():
    """What capability_gate.py --self-test plants, from its own declared list."""
    testing_dir = str(ROOT / "testing")
    sys.path.insert(0, testing_dir)
    try:
        import capability_gate  # noqa: E402
    finally:
        sys.path.remove(testing_dir)
    return len(capability_gate.CANARY_LABELS)


def _display(path):
    """Repo-relative path for a failure message, absolute only outside the repo."""
    try:
        return str(Path(path).relative_to(ROOT))
    except ValueError:
        return str(path)


def case_doc_canary_count(ctx):
    """The docs for these two gates quote the count their tool plants today.

    Scope is the docs that document these gates: the module's README, MODULE
    and AGENTS, plus capability_gate.py's own docstring. A line with no number
    passes, so the wording may drop the count. A line that quotes a number but
    names no tool belongs to the tool named most recently in that file, else to
    the module's own tool, so splitting the count onto its own line does not
    hide it.
    """
    counts = {"site_gates": len(CANARY_LABELS),
              "capability_gate": _capability_canary_count()}
    paths = [ctx.module_dir / name for name in DOC_CANARY_FILES]
    paths.append(ROOT / "testing" / "capability_gate.py")
    violations = []
    for path in paths:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as error:
            violations.append(f"{_display(path)}: {error}")
            continue
        file_tool = ("capability_gate" if path.name == "capability_gate.py"
                     else "site_gates")
        named_earlier = None
        for lineno, line in enumerate(text.splitlines(), 1):
            named = next((name for marker, name in DOC_CANARY_TOOLS.items()
                          if marker in line), None)
            if named is not None:
                named_earlier = named
            quoted = _quoted_count(line)
            if quoted is None:
                continue
            tool = named or named_earlier or file_tool
            if quoted != counts[tool]:
                violations.append(f"{_display(path)}:{lineno}: quotes {quoted} "
                                  f"planted defects, {tool} --self-test plants "
                                  f"{counts[tool]}")
    if violations:
        _fail("doc-canary-count", "every quoted self-test count matches its tool",
              "; ".join(violations))



def _wow_site_census(module_dir):
    """`(drifts, registry)` from process_watchdog, imported not re-stated.

    The census definition lives with the registry it checks
    (`testing/process_watchdog.py`); re-implementing the AST scan here would
    let the two drift apart — the same reason pr_preflight calls
    `process_watchdog.assess` instead of restating it.
    """
    testing_dir = str(ROOT / "testing")
    added = testing_dir not in sys.path
    if added:
        sys.path.insert(0, testing_dir)
    try:
        import process_watchdog  # noqa: E402
    finally:
        if added:
            sys.path.remove(testing_dir)
    return (process_watchdog.wow_site_census_drifts(site_dir=Path(module_dir)),
            process_watchdog.WOW_SITE_CAPABILITIES)


def case_wow_site_capability_census(ctx):
    """The wow-site BINDINGS set is the frozen registry, or the drift is named.

    Cubert verdict C (t_60f733ed): `testing/process_watchdog.py` qualifies a
    `wow-site/*.py` as a capability only through `WOW_SITE_CAPABILITIES`, so
    this case — running in this gate on every wow-site PR, not in a
    self-test alone — AST-scans the module for top-level `BINDINGS`
    declarations and requires the set to equal the registry. A file that
    gains `BINDINGS` without registering, and a registered path that is gone
    or BINDINGS-less, each fail by name.
    """
    drifts, registry = _wow_site_census(ctx.module_dir)
    if drifts:
        _fail("wow-site-capability-census",
              f"wow-site BINDINGS set == WOW_SITE_CAPABILITIES "
              f"{sorted(registry)}",
              "; ".join(drifts))



def case_talents_page(ctx):
    """The talents page: no number without the tier the document gave it.

    The page is `wow-talents`' committed document mapped by this module's one
    view layer. The assertions are the card's claims, not a screenshot: two
    classes at two levels render 200, every talent row carries exactly one tier
    span, a score is only ever the fifth tier at this build while a fact never
    claims to be one, a talent past the chosen level says it is locked, an
    unknown class is a 404, a level the client's table lacks falls back to 60
    and says so, and the same request twice is the same bytes.
    """
    data_dir = Path(ctx.module_dir).resolve().parent / "wow-talents" / "data"
    documents = sorted(data_dir.glob("talents-*.json")) if data_dir.is_dir() else []
    if not documents:
        _fail("talents-page", "a committed talent document", f"missing under {data_dir}")
    document = json.loads(documents[-1].read_text(encoding="utf-8"))
    points = {int(row["level"]): int(row["points"])
              for row in document.get("points_at_level") or []}
    table = re.compile(r'<table class="results talents__table">.*?<tbody>(.*?)</tbody>', re.S)
    row_break = re.compile(r"<tr>(.*?)</tr>", re.S)
    tier_span = '<span class="talents__tier">'
    for slug, level in (("mage", 40), ("warrior", 60)):
        entry = next((item for item in document["classes"]
                      if item["name"].casefold() == slug), None)
        if entry is None:
            _fail("talents-page", f"a {slug!r} tree in the document", "absent")
        status, content_type, body, _ = ctx.server.respond(
            f"/talents/{slug}", {"level": [str(level)]}, ctx.read_db, ctx.read_db)
        if status != 200:
            _fail("talents-page", f"200 for /talents/{slug}?level={level}",
                  f"{status} {body[:200]!r}")
        if content_type != "text/html; charset=utf-8":
            _fail("talents-page", "text/html; charset=utf-8", content_type)
        text = body.decode("utf-8")
        if f"{points[level]} talent point" not in text:
            _fail("talents-page", f"the level {level} point count on the page",
                  "not found")
        found_rows = row_break.findall("".join(table.findall(text)))
        expected = sum(len(tab.get("talents") or []) for tab in entry.get("tabs") or [])
        if len(found_rows) != expected:
            _fail("talents-page", f"{expected} {slug} talent rows",
                  f"{len(found_rows)} found")
        for row in found_rows:
            spans = row.count(tier_span)
            if spans != 1:
                _fail("talents-page", "one tier span per talent row",
                      f"{spans} in {row[:160]!r}")
            if "facts only" not in row and "model, uncalibrated" not in row:
                _fail("talents-page", "a row's tier is one this build can produce",
                      row[:160])
        locked = sum(1 for tab in entry.get("tabs") or []
                     for talent in tab.get("talents") or []
                     if int(talent.get("unlock_points") or 0) > points[level])
        if text.count("<small>locked</small>") != locked:
            _fail("talents-page", f"{locked} locked {slug} rows at level {level}",
                  f"{text.count('<small>locked</small>')} found")
        again = ctx.server.respond(f"/talents/{slug}", {"level": [str(level)]},
                                   ctx.read_db, ctx.read_db)[2]
        if again != body:
            _fail("talents-page", "the same request twice is the same bytes",
                  "the bodies differ")
    status, _, body, _ = ctx.server.respond(
        "/talents/nonexistent", {}, ctx.read_db, ctx.read_db)
    if status != 404:
        _fail("talents-page", "404 for an unknown class", f"{status} {body[:120]!r}")
    status, _, body, _ = ctx.server.respond(
        "/talents/mage", {"level": ["99"]}, ctx.read_db, ctx.read_db)
    text = body.decode("utf-8")
    if status != 200:
        _fail("talents-page", "200 for a level outside the client's table", str(status))
    if "level 60" not in text or "not in the client" not in text:
        _fail("talents-page", "a level-99 request falls back to 60 and says so",
              text[:400])
# ---------------------------------------------------------------- receipts


def _page(ctx, path, query=None):
    status, content_type, body, _ = ctx.server.respond(
        path, query or {}, ctx.read_db, ctx.read_db)
    return status, body.decode("utf-8")


CHIP_LINE = re.compile(r'<p class="provenance">(.*?)</p>', re.S)
RECEIPT_LINE = re.compile(r'<p class="receipt">(.*?)</p>', re.S)
RELEASE_LINE = re.compile(r'<p class="release">(.*?)</p>', re.S)
CHIP_LABEL = re.compile(r'class="provenance__source"[^>]*>([^<]+)</a>')


def case_source_chips(ctx):
    """Every block that carries a number names its tier and its stamp.

    The item page is the mixed-source case: the card and the KB tables are one
    tier, the client table is another, and a pinned dataset is a third. A
    blanket line at the top would hide that; this case requires the client
    section's own line to name the client. The hover fragment and the footer
    are the two places a chip must not appear (a fragment is not a document,
    and the footer carries the receipt instead).
    """
    status, text = _page(ctx, f"/item/{GOLDEN_ITEM}")
    if status != 200:
        _fail("source-chips", "200 for the golden item", str(status))
    labels = CHIP_LABEL.findall(text)
    if "Knowledge base" not in labels:
        _fail("source-chips", "a Knowledge base chip on the item page",
              f"labels were {labels}")
    if "Game client" not in labels:
        _fail("source-chips", "a Game client chip on the item page",
              f"labels were {labels}")
    chips = CHIP_LINE.findall(text)
    if len(chips) < 4:
        _fail("source-chips", "a chip on every data block", f"{len(chips)} chips")
    for chip in chips:
        if "/thanks" not in chip:
            _fail("source-chips", "every chip links /thanks", chip[:200])
        if "docs/data-precedence.md" not in chip:
            _fail("source-chips", "every chip links the precedence order", chip[:200])
    # The client block's own line, not the page default: this is the "per
    # block, not one blanket line" rule. 868's client row is `unknown` (its
    # chunk is TACT-encrypted), so the block is the named-unknown notice; the
    # chip still has to name the client table rather than the page's KB default.
    client_chip = re.search(r'<a class="provenance__source"[^>]*>Game client</a>',
                            text)
    if client_chip is None:
        _fail("source-chips", "a Game client chip", "absent")
    before_client = text[max(0, client_chip.start() - 1600):client_chip.start()]
    if "game client" not in before_client.lower():
        _fail("source-chips", "the client block's own source line",
              before_client[-300:])
    # A pinned dataset names itself, not the knowledge base.
    status, pinned = _page(ctx, f"/item/{QUEST_ONLY_ITEM}")
    pinned_labels = CHIP_LABEL.findall(pinned)
    if status != 200 or not any(label.startswith("polestar")
                                for label in pinned_labels):
        _fail("source-chips", "the pinned dataset named on its own section",
              f"status {status}, labels {pinned_labels}")
    # The page title carries no chip, and the footer carries the receipt instead.
    heading = re.search(r'<h1\b[^>]*>.*?</h1>', text, re.S)
    before_form = heading.group(0) if heading else ""
    heading_chip = CHIP_LINE.search(before_form)
    if heading_chip:
        _fail("source-chips", "no chip on the page heading",
              heading_chip.group(1)[:120])
    footer = text[text.find("<footer"):]
    if CHIP_LINE.search(footer):
        _fail("source-chips", "no chip in the footer", "the footer drew one")
    # The hover card is a fragment: the badge stays, the source line does not.
    status, tip = _page(ctx, f"/item/{GOLDEN_ITEM}/tooltip")
    if status != 200:
        _fail("source-chips", "200 for the tooltip fragment", str(status))
    if CHIP_LINE.search(tip):
        _fail("source-chips", "no chip in a fragment", "the fragment drew one")
    if 'class="item-chip"' not in tip:
        _fail("source-chips", "the availability chip in the fragment", "absent")


# ------------------------------------------------------- provenance agreement

# One fact a page can state twice, and the two wordings that would contradict.
# The page's own copy is matched without any `provenance` or `receipt` key, so a
# chip's words never count as the page's statement; the denial is then looked
# for in the chips alone. This is the page against itself, which is what makes
# it catch a second reader appearing later: the day a descriptor resolves a
# different key, the stamp the notice already printed becomes the evidence.
PROVENANCE_FACTS = (
    ("auction snapshot",
     re.compile(r"auction snapshot\s+([0-9]{8}T[0-9]{6}Z)", re.I),
     re.compile(r"auction snapshot time unrecorded", re.I),
     re.compile(r"auction snapshot\s+([0-9]{8}T[0-9]{6}Z)", re.I)),
    ("read model",
     re.compile(r"\bBuilt\s+([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]+Z)", re.I),
     re.compile(r"(read model built_at unrecorded|no build or read-model stamp "
                r"carried|both build stamps are unrecorded)", re.I),
     re.compile(r"read model built\s+([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]+Z)",
                re.I)),
    ("knowledge base",
     re.compile(r"knowledge base build\s+([0-9][0-9.]*)", re.I),
     re.compile(r"knowledge base build unrecorded", re.I),
     re.compile(r"knowledge base build\s+([0-9][0-9.]*)", re.I)),
    ("game client",
     re.compile(r"game client build\s+([0-9][0-9.]*)", re.I),
     re.compile(r"game client \(build unrecorded\)", re.I),
     re.compile(r"game client build\s+([0-9][0-9.]*)", re.I)),
    ("client export",
     re.compile(r"export fetched\s+([0-9]{4}-[0-9]{2}-[0-9]{2})", re.I),
     re.compile(r"export build and fetch stamp unrecorded", re.I),
     re.compile(r"export fetched\s+([0-9]{4}-[0-9]{2}-[0-9]{2})", re.I)),
)

# Every page that carries a provenance chip, and how this harness draws it.
# The six auction screens are the class the card found; the rest are the pages
# the same descriptor pattern reaches. `screen` means the planted canary market.
PROVENANCE_ROUTES = (
    ("/professions", None, "screen"),
    ("/flips", "visitor", "screen"),
    ("/flip-scan", "visitor", "screen"),
    ("/vendor-watch", "visitor", "screen"),
    ("/plan", "visitor", "screen"),
    ("/plan", "report", "screen"),
    ("/item/868", None, None),
    ("/item/19019", None, None),
    ("/quest/868", None, None),
    ("/npc/5827", None, None),
    ("/timeline", None, None),
    ("/gaps", None, None),
    ("/set/1", None, None),
    ("/spell/1022", None, None),
)


def _drawn_page(ctx, path, query, auction):
    """The status and every (schema, blocks) the dispatcher drew for one request."""
    drawn = []
    original = ctx.view.blocks

    def recorder(schema_id, document):
        blocks = original(schema_id, document)
        drawn.append({"schema": schema_id, "blocks": blocks})
        return blocks

    ctx.view.blocks = recorder
    try:
        response = ctx.server.respond(path, query or {}, ctx.read_db, ctx.read_db,
                                      auction=auction)
    finally:
        ctx.view.blocks = original
    return response.status, drawn


def case_provenance_agreement(ctx):
    """/professions and its neighbours cannot state a stamp and deny it.

    The card's bug was two readers of one document: the age notice found the
    snapshot and the descriptor above it did not, so the page printed the stamp
    and "time unrecorded" three times. Tying this to a field being present would
    pass the moment a third reader appeared; tying it to the page's own words
    does not. Each auction screen must carry the stamp in its copy, so the
    check cannot pass on a fixture that stopped carrying freshness, and no chip
    anywhere on any page may deny a fact that page states.
    """
    screen = _screen_auction(ctx)
    checked = 0
    chips = 0
    auction_pages = 0
    for path, query_kind, auction_kind in PROVENANCE_ROUTES:
        if query_kind == "visitor":
            query = plan_fixture.visitor_query()
        elif query_kind == "report":
            query = plan_fixture.visitor_query(report="1")
        else:
            query = None
        auction = screen if auction_kind == "screen" else None
        status, drawn = _drawn_page(ctx, path, query, auction)
        if status != 200 or not drawn:
            _fail("provenance-agreement", f"200 and one drawing for {path}",
                  f"status {status}, {len(drawn)} drawing(s)")
        copy = " ".join(_block_text(_page_copy(record["blocks"]))
                        for record in drawn)
        details = []
        chip_details = []
        for record in drawn:
            for block in record["blocks"]:
                if not isinstance(block, dict):
                    continue
                provenance = block.get("provenance") or {}
                if provenance.get("detail"):
                    details.append(provenance["detail"])
                    chip_details.append(provenance["detail"])
                # The footer receipt repeats the page default's detail, so a
                # stale receipt is the same contradiction by another name.
                receipt = block.get("receipt") or {}
                data = receipt.get("data") or {}
                if data.get("text"):
                    details.append(data["text"])
        chips += len(details)
        if auction_kind == "screen":
            auction_pages += 1
            label = path + ("?report=1" if query_kind == "report" else "")
            _fact, statement, _denial, chip_stamp = PROVENANCE_FACTS[0]
            stated = {stamp for stamp in statement.findall(copy) if stamp}
            # A fixture that stopped carrying the stamp would let every check
            # below skip; the gate would be green and blind. Each auction
            # screen must still state the stamp its notice promised.
            if not stated:
                _fail("provenance-agreement",
                      f"{path} states the snapshot its notice carries",
                      "the page carries no auction snapshot stamp")
            # A page with every chip dropped passes the detail checks below
            # vacuously — there is no detail to deny the stamp or contradict
            # it — and the footer receipt survives the drop while quoting it.
            # So the chip half must exist on its own, once per auction route.
            if not any(stated.issubset(set(chip_stamp.findall(detail)))
                       for detail in chip_details):
                _fail("provenance-agreement",
                      f"{label} repeats the snapshot stamp in a block chip "
                      f"({', '.join(sorted(stated))})",
                      "; ".join(chip_details) or "no block carried a provenance chip")
        for fact, statement, denial, chip_stamp in PROVENANCE_FACTS:
            stamps = {stamp for stamp in statement.findall(copy) if stamp}
            if not stamps:
                continue
            for detail in details:
                if denial.search(detail):
                    _fail("provenance-agreement",
                          f"{path} states {fact!r} ({sorted(stamps)}) and no "
                          "chip on it denies the same stamp",
                          f"a provenance detail reads {detail!r}")
                for quoted in chip_stamp.findall(detail):
                    if quoted not in stamps:
                        _fail("provenance-agreement",
                              f"{path} states {fact!r} ({sorted(stamps)}) and a "
                              "chip on it quotes one of them",
                              f"a provenance detail quotes {quoted!r}: {detail!r}")
        checked += 1
    if checked != len(PROVENANCE_ROUTES):
        _fail("provenance-agreement", f"{len(PROVENANCE_ROUTES)} pages checked",
              f"{checked} rendered")
    if auction_pages != 6:
        _fail("provenance-agreement", "all six auction screens exercised",
              f"{auction_pages} rendered")
    if chips < 12:
        _fail("provenance-agreement", "a chip on every page that carries one",
              f"{chips} chips across {checked} pages")


AVAILABILITY = re.compile(r'<p class="item-chip"([^>]*)>(.*?)</p>', re.S)


def _badge(ctx, item_id):
    status, text = _page(ctx, f"/item/{item_id}")
    match = AVAILABILITY.search(text)
    if status != 200 or not match:
        _fail("availability-badge", f"a badge on item {item_id}",
              f"status {status}, no chip")
    return match.group(1), match.group(2)


def case_availability_badge(ctx):
    """The item card answers "where can I get this?" before the click.

    The four answers the card promises are each a real fixture row: a vendor and
    drops (868), a quest-only reward (19019), and an empty index (11726).
    A drop rate is the server table's number and says "up to", never "measured";
    the synthesized world-drop aggregate is not counted as an NPC, and a
    missing row names the source, never "unobtainable". The wording is
    `absence.SOURCE_UNRECORDED`, so this case reads it instead of restating it.
    """
    attrs, text = _badge(ctx, GOLDEN_ITEM)
    if "vendor · 2 sellers" not in text:
        _fail("availability-badge", "vendor · 2 sellers", text)
    if "drops · up to 3.5% from 2 NPCs" not in text:
        _fail("availability-badge", "drops · up to 3.5% from 2 NPCs", text)
    if 'data-source="server loot table"' not in attrs:
        _fail("availability-badge", "the server table named on the chip", attrs)
    if "not a measured sample" not in attrs:
        _fail("availability-badge", "the drop rate's source in the title", attrs)
    _, quest_only = _badge(ctx, 19019)
    if quest_only != "quest only":
        _fail("availability-badge", "quest only", quest_only)
    _, none = _badge(ctx, ZERO_ROW_ITEM)
    if none != ctx.view.absence.SOURCE_UNRECORDED:
        _fail("availability-badge", ctx.view.absence.SOURCE_UNRECORDED, none)
    # A synthesized aggregate is one row standing in for sources nobody named,
    # so it is said as an aggregate and never counted as a creature.
    aggregate = ctx.view._availability([{"kind": "drop", "source_id": 0,
                                         "chance": 0.0012}])
    if "aggregate only" not in aggregate["text"]:
        _fail("availability-badge", "the aggregate named as an aggregate",
              aggregate["text"])
    if ctx.view._availability([])["text"] != ctx.view.absence.SOURCE_UNRECORDED:
        _fail("availability-badge", "no rows names the source as unrecorded",
              ctx.view._availability([])["text"])
    # One NPC listed twice is one seller, not two.
    duplicate = ctx.view._availability([
        {"kind": "vendor", "source_id": 7},
        {"kind": "vendor", "source_id": 7}])
    if duplicate["text"] != "vendor · 1 seller":
        _fail("availability-badge", "a duplicate source counted once",
              duplicate["text"])
    # The hover card carries the chip too; it is the same document's rows.
    status, tip = _page(ctx, f"/item/{GOLDEN_ITEM}/tooltip")
    if status != 200 or "vendor · 2 sellers" not in tip:
        _fail("availability-badge", "the badge in the hover card", str(status))


# The sentence the gate expects on its own side. A gate that read the
# renderer's constant and compared it to itself would pass through any reworded
# chip, so the literal lives here once and is compared to
# `absence.SOURCE_UNRECORDED` below; the renderer holds the other copy, and
# neither can drift alone.
PINNED_INDEX_EMPTY = "source not recorded in this build"
OLD_INDEX_EMPTY = "no known source"
UNVERIFIED_NOTICE = "Source is unverified"
AGGREGATE_CHIP = "world drop · aggregate only, no per-source row"


def _sources_fixture(ctx, destination, item_id, rows=()):
    """A fixture copy whose source tables hold exactly `rows` for `item_id`.

    Both tables are cleared, because the page merges the KB's `item_sources`
    with the read model's overlay: emptying one would leave the other drawn and
    the case would answer on the fixture's overlay instead of on the chip.
    """
    fixture = Path(destination)
    shutil.copytree(ctx.fixture, fixture)
    conn = sqlite3.connect(str(fixture / "read.db"))
    try:
        for table in ("item_sources", "item_source_overlay"):
            try:
                conn.execute(f"DELETE FROM {table} WHERE item_id = ?", (item_id,))
            except sqlite3.Error:
                pass
        for row in rows:
            conn.execute(
                "INSERT INTO item_sources (item_id, kind, source_id, name, chance) "
                "VALUES (?, ?, ?, ?, ?)", (item_id, *row))
        conn.commit()
    finally:
        conn.close()
    return fixture / "read.db"


def _one_verdict(case, page, where):
    """One source verdict per page: the empty index or unverified, never both."""
    if OLD_INDEX_EMPTY in page and UNVERIFIED_NOTICE in page:
        _fail(case, f"one source verdict on {where}, not two", page[:600])


def case_availability_honesty(ctx):
    """A page never claims the world knows of no source for an item.

    Zero rows in `item_sources` is a fact about this index: the KB's builder
    discards every quest-only loot row, and the aggregate row often stands in
    for sources nobody named. So the chip names the source and says it is not
    recorded, the page's own unverified notice carries the rest, and the old
    phrase — which contradicted that notice beside it on 11,690 pages — appears
    nowhere. The aggregate-only item keeps the chip and the notice it had.
    """
    if getattr(ctx.view.absence, "SOURCE_UNRECORDED", None) != PINNED_INDEX_EMPTY:
        _fail("availability-honesty",
              f"the renderer's one constant to read {PINNED_INDEX_EMPTY!r}",
              repr(getattr(ctx.view.absence, "SOURCE_UNRECORDED", None)))
    with tempfile.TemporaryDirectory(prefix="chat-gates-availability-") as tmp:
        tmp = Path(tmp)
        # 1. Zero rows: the chip names the source, and the old phrase is gone
        #    from the page and the hover card, not merely from the chip.
        zero = _sources_fixture(ctx, tmp / "zero", ZERO_ROW_ITEM)
        status, _content_type, body, _response = ctx.server.respond(
            f"/item/{ZERO_ROW_ITEM}", {}, zero, zero)
        if status != 200:
            _fail("availability-honesty", "200 for the zero-row item",
                  str(status))
        page = body.decode("utf-8")
        chip = AVAILABILITY.search(page)
        if chip is None:
            _fail("availability-honesty", "a chip on the zero-row item",
                  "the page drew no chip")
        if chip.group(2) != PINNED_INDEX_EMPTY:
            _fail("availability-honesty",
                  f"the chip to read {PINNED_INDEX_EMPTY!r}", chip.group(2))
        if OLD_INDEX_EMPTY in page:
            _fail("availability-honesty",
                  f"no {OLD_INDEX_EMPTY!r} anywhere on the page", page[:600])
        # The notice is the correct half and is not the thing this card changes:
        # the chip must not have been fixed by deleting it.
        if UNVERIFIED_NOTICE not in page or "item_sources" not in page:
            _fail("availability-honesty",
                  "the page's own unverified notice naming the index",
                  page[:600])
        _one_verdict("availability-honesty", page, "the zero-row item page")
        status, _content_type, body, _response = ctx.server.respond(
            f"/item/{ZERO_ROW_ITEM}/tooltip", {}, zero, zero)
        tip = body.decode("utf-8")
        if status != 200 or PINNED_INDEX_EMPTY not in tip:
            _fail("availability-honesty",
                  "the source-unrecorded chip in the hover card", str(status))
        if OLD_INDEX_EMPTY in tip:
            _fail("availability-honesty",
                  f"no {OLD_INDEX_EMPTY!r} in the hover card", tip[:600])

        # 2. Aggregate only: one synthesized row, no per-source row. That chip
        #    already told the truth and must survive this change untouched.
        aggregate = _sources_fixture(
            ctx, tmp / "aggregate", ZERO_ROW_ITEM,
            rows=[("drop", 0, "World drop", 0.0012)])
        status, _content_type, body, _response = ctx.server.respond(
            f"/item/{ZERO_ROW_ITEM}", {}, aggregate, aggregate)
        if status != 200:
            _fail("availability-honesty", "200 for the aggregate-only item",
                  str(status))
        page = body.decode("utf-8")
        chip = AVAILABILITY.search(page)
        if chip is None or chip.group(2) != AGGREGATE_CHIP:
            _fail("availability-honesty", f"the chip to read {AGGREGATE_CHIP!r}",
                  chip.group(2) if chip else "the page drew no chip")
        if "synthesized aggregate" not in page:
            _fail("availability-honesty", "the aggregate notice unchanged",
                  page[:600])
        if UNVERIFIED_NOTICE in page:
            _fail("availability-honesty",
                  "the aggregate item to keep its own notice, not the zero-row one",
                  page[:600])
        if OLD_INDEX_EMPTY in page:
            _fail("availability-honesty",
                  f"no {OLD_INDEX_EMPTY!r} on the aggregate page", page[:600])
        _one_verdict("availability-honesty", page, "the aggregate item page")


def case_release_line(ctx):
    """The footer's release identity is the committed projection, and the
    projection is VERSION + RELEASES/NAMES.md.

    `release.py --check` proves the committed projection matches both sources;
    this case proves every shipped page draws the one sentence that projection
    owns, exactly once. A hand-edited footer or a stale projection goes red here.
    """
    import release  # noqa: E402  (site module, on load_context's sys.path)
    ok, message = release.check(
        ctx.module_dir / "data" / "release.json",
        ROOT / "VERSION", ROOT / "RELEASES" / "NAMES.md")
    if not ok:
        _fail("release-line", "a projection that matches both sources", message)
    line = release.footer_line(release.load(
        ctx.module_dir / "data" / "release.json"))
    for schema, path, query in (
            ("item-page", f"/item/{GOLDEN_ITEM}", None),
            ("about-page", "/about", None),
            ("thanks-page", "/thanks", None),
            ("search-results", "/search", {"q": ["thunder"]})):
        status, text = _page(ctx, path, query or {})
        if status != 200:
            _fail("release-line", f"200 for {schema}", str(status))
        found = RELEASE_LINE.findall(text)
        if len(found) != 1 or found[0] != line:
            _fail("release-line", f"one projected release line on {schema}",
                  str(found)[:300])


def case_receipt_line(ctx):
    """The footer's receipt is the projection, and the projection is the tables.

    `receipts.py --check` proves the committed projection matches
    CAPABILITIES.md and docs/design-system.md; this case proves the page draws
    that projection and nothing beside it. The script and gate links are the
    GitHub paths the two tables name, and the age is the document's own stamp.
    """
    ok, message = ctx.receipts.check(
        ctx.module_dir / "data" / "receipts.json",
        ROOT / "wow-site" / "CAPABILITIES.md",
        ROOT / "docs" / "design-system.md")
    if not ok:
        _fail("receipt-line", "a projection that matches both tables", message)
    projection = ctx.receipts.load(ctx.module_dir / "data" / "receipts.json")
    for schema, path in (
            ("item-page", f"/item/{GOLDEN_ITEM}"),
            ("search-results", None),
            ("about-page", "/about"),
            ("thanks-page", "/thanks")):
        status, text = (_page(ctx, path) if path
                        else _page(ctx, "/search", {"q": ["thunder"]}))
        if status != 200:
            _fail("receipt-line", f"200 for {schema}", str(status))
        receipts = RECEIPT_LINE.findall(text)
        if len(receipts) != 1:
            _fail("receipt-line", f"one receipt on {schema}", f"{len(receipts)}")
        receipt = receipts[0]
        for entry in projection["pages"][schema]["entry_points"]:
            if f"blob/main/{entry}" not in receipt:
                _fail("receipt-line", f"{schema}'s entry point {entry}", receipt[:400])
        for gate in projection["pages"][schema]["gates"]:
            if f"blob/main/{gate}" not in receipt:
                _fail("receipt-line", f"{schema}'s gate {gate}", receipt[:400])
    # The age is a stamp the document carried, on the page that has one.
    status, item_text = _page(ctx, f"/item/{GOLDEN_ITEM}")
    if "read model built 2026-12-02T04:53:37Z" not in RECEIPT_LINE.findall(item_text)[0]:
        _fail("receipt-line", "the item page's data stamp on the receipt",
              RECEIPT_LINE.findall(item_text)[0][:300])
    # A page with no data says so rather than inventing an age.
    status, about = _page(ctx, "/about")
    if "no game data" not in RECEIPT_LINE.findall(about)[0]:
        _fail("receipt-line", "the about page's no-data receipt",
              RECEIPT_LINE.findall(about)[0][:300])


# ------------------------------------------------------------------- links

def case_link_resolution(ctx):
    """Every link a visitor can click resolves, from the fixed seed set.

    The four checks and their planted-defect self-test live in
    `testing/link_gate.py`: they need a served tree and they are the gate the CI
    step names. This case is the pipeline's entry point, run against the same
    fixture server every other case uses, so `site_gates.py` cannot go green
    while a page publishes a dead link.
    """
    import link_gate  # noqa: E402  (testing/ harness)
    server = ctx.server.make_server("127.0.0.1", 0, ctx.read_db, ctx.read_db,
                                    quiet=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        site = link_gate.Site(f"http://127.0.0.1:{port}")
        root = Path(ctx.module_dir).resolve().parent
        for name, check in link_gate.CHECKS:
            problems, _note = check(site, root)
            if problems:
                _fail("link-resolution", f"{name}: every link resolves",
                      f"{len(problems)} problem(s); first: {problems[0]}")
    finally:
        server.shutdown()
        server.server_close()


def case_numbers(ctx):
    """Every number a seeded page prints recomputes from the pinned build.

    `testing/numbers_gate.py` owns the claim table and its four rules (`pin`,
    `claim`, `sum`, `coverage`); this case is the wiring, so a CI run of the
    site's own gate runs the arithmetic too. A finding names the rule, the page
    or the claim id, and what moved, so a red run says which number to look at.
    """
    testing_dir = str(ROOT / "testing")
    sys.path.insert(0, testing_dir)
    try:
        import numbers_gate  # noqa: E402
    finally:
        sys.path.remove(testing_dir)
    findings = numbers_gate.check(ctx)
    if findings:
        rule, where, detail = findings[0]
        more = f" (+{len(findings) - 1} more finding(s))" if len(findings) > 1 else ""
        _fail("numbers", f"every published number recomputes ({rule})",
              f"{where}: {detail}{more}")


def case_mapping_coverage(ctx):
    """Every fixed map covers the pinned build, and an exemption is proved.

    `testing/mapping_gate.py` owns the sweep, the two declared exemptions, the
    quality shield and the client `$X…;` token check; this case is the wiring,
    so a run of the site's own gate — and the census over it — sees the
    finding. A failure names the rule, the map and the value, in that order.
    """
    testing_dir = str(ROOT / "testing")
    sys.path.insert(0, testing_dir)
    try:
        import mapping_gate  # noqa: E402
    finally:
        sys.path.remove(testing_dir)
    findings = mapping_gate.check(ctx)
    if findings:
        rule, subject, detail = findings[0]
        more = (f" (+{len(findings) - 1} more finding(s))"
                if len(findings) > 1 else "")
        _fail("mapping-coverage", f"{rule} — every map covers the build",
              f"{subject}: {detail}{more}")


# Absence probes: documents whose watched field is missing, rendered through the
# live view and HTML renderer. The audit (`t_a555de4e`) listed these six as
# "latent; gate the builder, not the renderer", which means each shape must be
# reachable from a document and must never print the Python repr, a zero-sized
# file or a question mark.
ABSENCE_LITERALS = (
    ("the word None", re.compile(r"\bNone\b")),
    ("a bare NaN", re.compile(r"\bnan\b", re.IGNORECASE)),
    ("a question-mark placeholder", re.compile(r"(?:>|\")\s*\?\s*(?:<|\")")),
    ("the grey fallback disc", re.compile(r"#7a7a7a", re.IGNORECASE)),
)


def _absence_html(ctx, blocks):
    return ctx.html.render(blocks, fragment=True)


def case_absence_literal(ctx):
    """An absent value is named, never printed as a plausible one.

    Six builders, six documents, one renderer: a client export row whose name,
    quality and item level are null; a server log with no digest and no size; a
    quest whose flags are recorded and whose sharable bit is not; a route row
    with no startable flag; a turn-in row with no endpoint name and no
    zone-differs flag; a dump row with no display name; and a roster member with
    no name or no class colour. Each surface says its own judged sentence (the
    client row "does not carry the name", the patch log's source "wrote no
    file", the sharable bit "was never read"), and the page must not contain
    "None", "nan", "sha256 None", a "0 bytes" for an absent size, a "?"
    placeholder or the grey disc.

    The route-row and turn-in probes pass a bare null and a reason-only wrapper
    straight to the view, so they prove the renderer's safety net: an unnamed
    absence still reads as a named phrase, never as "yes" or "no". The
    `absence_gate.py` document probes exercise the builders that emit the judged
    sentences.

    Each site is checked separately and all failures are reported together, so a
    parent commit that leaks three of the six names all three rather than the
    first one.
    """
    problems = []

    LIVE_ABSENCE = (
        ("the word None as a node", re.compile(r">\s*None\s*<")),
        ("a sha256 with no digest", re.compile(r"sha256\s+None\b")),
        ("a question-mark placeholder", re.compile(r"(?:>|\")\s*\?\s*(?:<|\")")),
        ("the grey fallback disc", re.compile(r"#7a7a7a", re.IGNORECASE)),
    )

    def scan(label, text, extra=(), must=(), live=False):
        # Live prose may contain the English word "None" ("None of that is
        # decoration"), so a live page is scanned for the shape an absence
        # takes in markup, not for the word anywhere in a sentence.
        patterns = LIVE_ABSENCE if live else ABSENCE_LITERALS
        for name, pattern in patterns:
            match = pattern.search(text)
            if match:
                start = max(0, match.start() - 80)
                problems.append(f"{label}: {name} in {text[start:match.end() + 80]!r}")
        for needle, why in extra:
            if needle in text:
                problems.append(f"{label}: {why} ({needle!r})")
        for needle in must:
            if needle not in text:
                problems.append(f"{label}: the named absence {needle!r} is missing")
        return text

    # 1. The game client's export row, present with null columns.
    item = {"id": 1, "name": "Absence probe"}
    client = {"status": "resolved", "build": "probe", "icon": {},
              "item": {"name": None, "quality": None, "item_level": None}}
    scan("client", _absence_html(ctx, ctx.view._client_blocks(item, client)),
         must=("the build does not carry the name",
               "the build does not carry the quality",
               "the build does not carry the item level"))

    # 2. The server patch log with no digest and no byte count.
    document = {"builds": [], "hotfixes": {}, "prehistory": [],
                "server": {"available": True,
                           "source": {"dump": "probe.sql", "bytes": None,
                                      "sha256": None},
                           "counts": {"updates": 0, "released": 0},
                           "groups": []}}
    timeline = [block for block in ctx.view.timeline_page(document)
                if block.get("kind") == "timeline"]
    scan("timeline", _absence_html(ctx, timeline),
         extra=(("0 bytes", "a size the source never recorded"),),
         must=("the probe wrote no file", "sha256 was never taken"))

    # 3. Flags recorded, the sharable bit not decoded.
    scan("quest-facts",
         _absence_html(ctx, ctx.view._quest_facts(
             {"facts": {"flags": 8, "sharable": None}})),
         extra=(("Not sharable", "a claim about the game from a missing column"),),
         must=("the sharable bit was never read",))

    # 4. An open-quest row with no startable flag. A bare null and the builder's
    #    wrapper are both probed: the renderer must not turn either into "no".
    for value in (None, {"value": None, "reason": "not_computed",
                         "source": "next_open_quests"}):
        guide = {"quests": {"status": "ok", "guides": [{
            "guide": "Probe", "done": 0, "total": 1,
            "open": [{"title": None, "id": 2, "level": 10,
                      "startable": value}]}]}}
        text = _absence_html(ctx, ctx.view._quest_blocks(guide))
        scan("quest-blocks", text, must=("not recorded in this build",))
        for cell in re.findall(r"<td>(.*?)</td>", text):
            if cell.strip() in ("yes", "no"):
                problems.append(f"quest-blocks: a missing startable rendered {cell!r}")

    # 5. A turn-in row with no endpoint name and no zone-differs flag.
    endpoints = {"endpoints": [{"title": None, "level": 10,
                                "accept": {"name": None, "zone": "Elwynn"},
                                "turnin": None, "zone_differs": None}]}
    text = _absence_html(ctx, ctx.view.quest_endpoints(endpoints))
    scan("endpoints", text, must=("not recorded in this build",))
    for cell in re.findall(r"<td>(.*?)</td>", text):
        if cell.strip() in ("yes", "no"):
            problems.append(f"endpoints: a missing zone_differs rendered {cell!r}")

    # 6. A dump row whose display name is not recorded, with and without a key.
    rows = ctx.view._dump_rows({"characters": [
        {"name": None, "key": "probe-key", "level": 40, "race": "Gnome",
         "class": "Warrior", "realm": "Probe", "completed": None,
         "captured": None},
        {"name": None, "key": None, "level": 40, "race": None,
         "class": None, "realm": None, "completed": None, "captured": None},
    ]})
    scan("dump", _absence_html(ctx, [{"kind": "section", "title": "Dump",
                                      "columns": ["Name", "Level", "Race/class",
                                                  "Realm", "Quests", "Captured"],
                                      "rows": rows}]),
         must=("key probe-key:", "the dump recorded no display name"))

    # 7. A roster member the data lost a name or a class colour for. The
    #    nameless one is not a person and is not drawn; the colourless one gets
    #    a plain disc that says so, never the grey that reads as a class colour.
    original = ctx.server.comments.cast
    ctx.server.comments.cast = lambda: [
        {"id": "probe-a", "name": "Marlow", "race": "Gnome", "class": "Warrior",
         "level": 31, "faction": "Alliance", "colour": "#C79C6E", "guild": "",
         "played_since": "the open beta"},
        {"id": "probe-b", "name": None, "race": "Human", "class": "Mage",
         "level": 40, "faction": "Alliance", "colour": "#69CCF0", "guild": "",
         "played_since": ""},
        {"id": "probe-c", "name": "Vex", "race": "Orc", "class": "Hunter",
         "level": 45, "faction": "Horde", "colour": None, "guild": "",
         "played_since": ""},
    ]
    try:
        block = ctx.server.comments.block(
            "item", 4242, {"name": "Absence probe", "quality_name": "Rare"})
    finally:
        ctx.server.comments.cast = original
    text = _absence_html(ctx, [block] if block else [])
    scan("comments", text, must=('the roster recorded no class colour',))
    if "probe-b" in text or text.count('class="comment__author"') != 2:
        problems.append("comments: a nameless roster member was drawn")
    if "#7a7a7a" in text:
        problems.append("comments: the grey fallback disc was drawn")

    # 8. The live routes that carry these shapes: no literal may reach a page
    #    this site actually serves. A "0 bytes" is only a leak when the size is
    #    absent, so the live scan does not grep for it.
    for path in ("/item/868", "/item/19019", "/quest/868", "/timeline",
                 "/roadmap", "/upload"):
        status, _, body, _ = ctx.server.respond(path, {}, ctx.read_db,
                                                ctx.read_db)
        if status != 200:
            continue
        scan(f"live {path}", body.decode("utf-8"), live=True)

    # 9. Two phrase tables, and no third. `absence.py` owns the site's fact
    #    columns; `view.ABSENT_TEXT` is the auction documents' three codes and
    #    `absence-phrases` holds that table to the engine's own set. The auction
    #    module cannot be imported from here (module boundaries, enforced by
    #    `portability.py`), so the check that stops a third spelling is this
    #    scan rather than an import.
    sanctioned = {"absence.py", "view.py"}
    second_table = re.compile(r"^\s*(ABSENT_TEXT|ABSENCE_TEXT|ABSENT_REASONS)\s*=")
    for path in sorted((ROOT / "wow-site").rglob("*.py")):
        if path.name in sanctioned:
            continue
        for number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), 1):
            if second_table.match(line):
                problems.append(
                    f"vocabulary: {_display(path)}:{number} grows a third "
                    "code->phrase table; `wow-site/absence.py` owns the fact "
                    "columns and `view.ABSENT_TEXT` the auction documents")

    if problems:
        _fail("absence-literal",
              "six absences named, no literal None/nan/?/sha256 None/0 bytes",
              "\n  ".join(problems))


# ---------------------------------------------------------------- goldens
#
# One entry per frozen page: the render `--check` compares, the goldens it
# compares against, and the only changes a blessing may carry. `--bless` draws
# from `render`, so it cannot freeze a page the check never runs; `allows` is
# matched with `fullmatch` against the body of every diff line, so a line that
# merely contains an allowed phrase is still refused. Adding a legitimate
# change means adding its line here — a list a reviewer reads in the diff —
# rather than re-running a command until it stops complaining.

GOLDEN_DIR = "golden"
# The script `/`'s suggest box already loaded. #187 gives it to every page whose
# shell draws the search form, and the line is identical wherever it lands.
COMMENT_TEXT_ITEM_ALLOWS = (
    "<p class=\"comment__text\">I have killed Morgaine the Sly more times than the archive has rows. Neither of us can prove the other happened.</p>",
    "<p class=\"comment__text\">been farming Morgaine the Sly for weeks now, starting to think the drop table is personal</p>",
    "<p class=\"comment__text\">One-Handed Mace is just Weapon with a better publicist.</p>",
    "<p class=\"comment__text\">One-Handed Mace is just Weapon with better marketing</p>",
    "<p class=\"comment__text\">I hit level 59 sometime between 2004 and 2006 and the realm has never had a patch day since. Neither have I.</p>",
    "<p class=\"comment__text\">i hit level 59 sometime between 2004 and 2006 and this was already outdated, still wore it for months</p>",
)
SUGGEST_SCRIPT_LINE = '<script src="/static/suggest.js" defer></script>'
SEAM_LINK_LINE = '<link rel="stylesheet" href="/static/tokens-modern.css">'

# The receipt footer names the module's gates, from receipts.json's projection
# of the design document's module row. t_0396ed2d added `map_gate.py` to that
# row, so every golden page that prints the footer moves by exactly this one
# line: the same receipt with `testing/map_gate.py` inserted before
# `testing/no_model_gate.py`.
RECEIPT_MAP_GATE_LINE = (
    r'<p class="receipt">Built by .*testing/site_gates\.py</a>.*'
    r'testing/map_gate\.py</a>.*testing/no_model_gate\.py</a>.*</p>')
RECEIPT_PLAIN_LINE = (
    r'<p class="receipt">Built by .*testing/site_gates\.py</a>.*'
    r'testing/no_model_gate\.py</a>.*</p>')
# The one line every frozen page gains when the footer starts naming the tree's
# release identity. `re.escape` keeps the versions and lore names literal: a
# VERSION bump changes this sentence, and the blessing then refuses until a
# person declares and reads the new diff. The previous sentence (v0.9.1
# Chronormu → v0.10.0 Norgannon) was declared only long enough to read the
# blessing's removal side; it is gone now, so a page cannot move back to it.
RELEASE_FOOTER_LINE = re.escape(
    '<p class="release">Notthott v0.11.1 — Tribunal of Ages (last tag)'
    ' · next v0.12.0 — Algalon</p>')
# The item page names the model render it could not draw, for the fixture
# display id #191 backfills. One sentence, no number of its own.
MODEL_FIGURE_LINE = 'class="model-render"'
MODEL_ABSENCE_TEXT = ('no model render was backfilled for display 19713: the '
                      'cache holds no row for it')
MODEL_ABSENCE_LINE = f'<p class="notice">{MODEL_ABSENCE_TEXT}</p>'
# The same sentence without the markup, for cases that read the page text
# rather than a golden diff.
MODEL_ABSENCE_LINE_TEXT = MODEL_ABSENCE_TEXT
# t_131008be (D7): the Moonbrook section carries a machine-readable
# non-data marker; both spellings of the one line are declared so the
# blessing reads the change as the marker and nothing else.
COMMENTS_SECTION_LINE = (
    r'<section class="comments"( data-non-data="fictional-simulation")?'
    r' aria-labelledby="comments-title">')
# t_131008be (D3/D4): the set page's one piece with no recorded name, its
# explicit-unknown notice, and the bonus rows gaining their spell links.
SET_PIECE_UNNAMED_LINE = (
    r'<tr><td>item 277117( \(unnamed in this database\)'
    r'| — name not recorded in this build)</td><td></td><td>Shoulder</td></tr>')
SET_UNNAMED_NOTICE_LINE = (
    '<p class="notice">1 of 6 pieces have no name recorded in this build; '
    'they are printed by id with the name field unknown and are not linked. '
    'Where another set row carries this name with named pieces, that row is '
    'the canonical surface for the set; this page invents no names for its '
    'pieces.</p>')
SET_BONUS_LINK_LINE = (
    r'<tr><td>\d+ pieces</td><td>(<a href="/spell/\d+" class="item-link">)?'
    r'[^<]*(</a>)?</td><td>\d+</td></tr>')
# t_131008be (D4): a base-points cell the table marks 0 names the absence
# instead of printing a bare code row; the effect-type cell likewise names
# its code with the absence when no name is recorded for it.
SPELL_BASE_POINTS_LINE = (
    r'<tr><td>[01]</td><td>(6|code 6 not recorded in this build)</td>'
    r'<td>(0|not recorded in this build)</td><td></td></tr>')
# t_131008be (D7 upgrade): the plain-text non-data marker notice printed
# immediately before the Moonbrook section, in addition to its attribute.
COMMENTS_MARKER_LINE = (
    '<p class="notice">NON-DATA: fictional simulation — nothing in the '
    'comments below is game data.</p>')
# t_131008be (D8 upgrade): the damage line carries its unverified note on
# the card itself, beside the range, in either client mode.
DAMAGE_NOTE_LINE = (
    r'<div class="wow-tooltip__damage-note">Damage unverified.*</div>')
DAMAGE_NOTE_19019_LINE = (
    r'<div class="wow-tooltip__damage-note">Damage unverified: ours '
    r'82 - 153 Damage \(knowledge base\) vs 44 - 115 '
    r'\(Wowhead Forever \(2026-12-07 ledger\)\);.*</div>')
# t_131008be (D1 upgrade): KB-only effects labelled beside the card when
# the client table holds no row for the item.
EFFECTS_UNVERIFIED_LINE = (
    r'<p class="notice">Effects unverified against the client:.*</p>')
# t_a230b7de (parity phase C): the item page's repair line — the computed
# bill at full durability, or the named refusal for the missing input.
REPAIR_LINE = (
    r'<p class="notice">(Repair cost unknown:.*|No repair cost .*|'
    r'Repair cost at full durability:.*)</p>')


class Golden(NamedTuple):
    """A frozen page: the case name, the file, its render, its allowed diff.

    A NamedTuple, not a dataclass: `absence_gate.py` loads this file by path
    without registering it in `sys.modules`, and a dataclass's own type
    resolution dereferences `sys.modules[__module__]` on import.
    """

    case: str
    golden: str
    render: Callable[["Context"], tuple[str, bytes]]
    allows: tuple[str, ...] = ()
    why: str = "no change is declared for this page"


def _golden_search(ctx):
    status, content_type, body, _ = ctx.server.respond(
        "/search", {"q": ["thunder"]}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("search-golden", "200 for the golden search",
              f"{status} {body[:200]!r}")
    return content_type, body


def _golden_item(ctx):
    status, content_type, body, _ = ctx.server.respond(
        f"/item/{GOLDEN_ITEM}", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("item-golden", "200 for the golden item", f"{status} {body[:200]!r}")
    return content_type, body


def _golden_flip_item(ctx):
    status, content_type, body, _ = ctx.server.respond(
        f"/item/{FLIP_ITEM}", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("flip-item-golden", "200 for the flipped item",
              f"{status} {body[:200]!r}")
    return content_type, body


def _golden_flip_npc(ctx):
    status, content_type, body, _ = ctx.server.respond(
        f"/npc/{FLIP_NPC}", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("flip-npc-golden", "200 for the flipped NPC",
              f"{status} {body[:200]!r}")
    return content_type, body


def _golden_set(ctx):
    status, content_type, body, _ = ctx.server.respond(
        f"/set/{GOLDEN_SET}", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("set-golden", "200 for the golden set", f"{status} {body[:200]!r}")
    return content_type, body


def _golden_spell(ctx):
    status, content_type, body, _ = ctx.server.respond(
        f"/spell/{GOLDEN_SPELL}", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("spell-golden", "200 for the golden spell",
              f"{status} {body[:200]!r}")
    return content_type, body


def _golden_plan(ctx):
    status, text = _plan_response(ctx)
    if status != 200:
        _fail("plan-golden", "200 for the golden plan", f"{status} {text[:300]}")
    return "text/html; charset=utf-8", text.encode("utf-8")


def _golden_leveling(ctx):
    status, text = _leveling_page(
        ctx, {"level": ["48"], "character": ["canary"], "faction": ["Alliance"]},
        NOTTHOTT_HOME=GPS_CANARY)
    if status != 200:
        _fail("leveling-golden", "200 for the golden leveling page",
              f"{status} {text[:300]}")
    return "text/html; charset=utf-8", text.encode("utf-8")


def _golden_ask(ctx):
    status, body, drawn = _captured(ctx, "/ask", {"q": [ASK_GOLDEN_LINE]},
                                    {"NOTTHOTT_HOME": GPS_CANARY})
    if status != 200 or [entry["schema"] for entry in drawn] != ["ask-menu"]:
        _fail("ask-golden", "200 and ask-menu for the ambiguous line",
              f"{status} {[entry['schema'] for entry in drawn]}")
    return "text/html; charset=utf-8", body


def _golden_thanks(ctx):
    status, body, _missing = _thanks_page_text(ctx)
    if status != 200:
        _fail("thanks-golden", "200 for /thanks", str(status))
    return "text/html; charset=utf-8", body


def _golden_prove(ctx):
    status, content_type, body, _ = ctx.server.respond(
        "/prove", {"page": ["/item/19019"]}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("prove-golden", "200 for the item construction receipt", str(status))
    return content_type, body


def _golden_timeline(ctx):
    status, content_type, body, _ = ctx.server.respond(
        "/timeline", {}, ctx.read_db, ctx.read_db)
    if status != 200:
        _fail("timeline-page", "200 for /timeline", f"{status} {body[:200]!r}")
    return content_type, body


ADDON_RENAME_CREDIT_LINE = (
    r'<dt><a href="https://github\.com/Piekario/wow-mcp" rel="noopener noreferrer">'
    r'(HermesAddon upstream|wow-mcp upstream, forked as the Notthott\.bot Addon)'
    r' \(Piekario/wow-mcp\)</a></dt>')
# t_760b8c2d: the hassil closure vendors three packages and the thanks page
# credits them; one allow-line pair per row, each naming its manifest entry.
HASSIL_CLOSURE_LINES = (
    r'<dt><a href="https://github\.com/OHF-Voice/hassil" rel="noopener noreferrer">'
    r'HassIL \(hassil\) 3\.13\.1 — the Home Assistant intent language parser</a></dt>',
    r'<span class="credits__note">Apache-2\.0, vendor/hassil/LICENSE\.md; pinned byte-exact '
    r'in vendor/MANIFEST\.json \(sha256 per file, upstream tag recorded\)</span>',
    r'<span class="credits__where">the /ask engine&#x27;s template matcher; credited beside '
    r'the engine&#x27;s own proof pages</span>',
    r'<dt><a href="https://github\.com/yaml/pyyaml" rel="noopener noreferrer">'
    r'PyYAML 6\.0\.4 \(vendored closure of hassil\)</a></dt>',
    r'<span class="credits__note">MIT, vendor/yaml/LICENSE; pinned byte-exact '
    r'in vendor/MANIFEST\.json</span>',
    r'<span class="credits__where">the YAML reader for the engine&#x27;s sentence templates, '
    r'part of the hassil closure</span>',
    r'<dt><a href="https://github\.com/rhasspy/unicode-rbnf" rel="noopener noreferrer">'
    r'unicode-rbnf 2\.5\.2 \(vendored closure of hassil\)</a></dt>',
    r'<span class="credits__note">MIT, vendor/unicode_rbnf/LICENSE\.md; pinned byte-exact '
    r'in vendor/MANIFEST\.json</span>',
    r'<span class="credits__where">number-word rules behind the engine&#x27;s template '
    r'matching, part of the hassil closure</span>',
)
# t_760b8c2d: the rows' own dd wrappers — bare lines the diff adds around each
# credit row; they wrap nothing but the three closure entries above.
HASSIL_CLOSURE_DD_LINES = (r'<dd>', r'</dd>', r'<dd>', r'</dd>', r'<dd>', r'</dd>')
ADDON_RENAME_WHERE_LINE = (
    r'<span class="credits__where">wow-character/router/'
    r'(hermes-addon|notthott)/NOTICE</span>')

GOLDEN_CASES = {spec.case: spec for spec in (
    Golden("prove-golden", "prove-item.html", _golden_prove,
           allows=(
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves'),
    Golden("search-golden", SEARCH_GOLDEN, _golden_search,
           allows=(RELEASE_FOOTER_LINE, SEAM_LINK_LINE)
           + (
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="thunder" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="thunder" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="thunder" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="thunder" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
               re.escape('<p class="notice notice--link"><a href="/ask">Ask a question in plain words — “what next at 43”, “item 19019”, “what should i craft with 500g”</a></p>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves'),
    Golden("item-golden", f"item-{GOLDEN_ITEM}.html", _golden_item,
           allows=(RELEASE_FOOTER_LINE, SUGGEST_SCRIPT_LINE, SEAM_LINK_LINE,
                   MODEL_ABSENCE_LINE, MODEL_FIGURE_LINE, RECEIPT_MAP_GATE_LINE,
                   RECEIPT_PLAIN_LINE, COMMENTS_SECTION_LINE,
                   COMMENTS_MARKER_LINE, DAMAGE_NOTE_LINE,
                   EFFECTS_UNVERIFIED_LINE, REPAIR_LINE)
           + COMMENT_TEXT_ITEM_ALLOWS
           + (
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves; '
               "the manners layer loads last after tooltip.css; #187 adds the "
               "suggest script to the shell's search form; #191 names the "
               "model render the fixture has no row for; the figure line "
               "leaves this page in the squash, because #191's view.py also "
               "reverted #102's spell-template fix and the spell wins; "
               "t_131008be (D7/D8 upgrade) prints the plain-text non-data "
               "marker before the comments and the damage line's "
               "unverified note on the card; (D1 upgrade) labels the "
               "KB-only effects beside the card; (t_a230b7de) the repair "
               "line beside the client section computes the bill or names "
               "the missing input"),
    # The flip's evidence pages: the item and NPC pages drawing the index's
    # rows — the server's chance, the derived share, the KB percentage kept as
    # stale, the KB-only pair still drawn. Created with the card that draws
    # them; a later diff is blessed like every other golden.
    Golden("flip-item-golden", "flip-item-13349.html", _golden_flip_item,
           allows=(RELEASE_FOOTER_LINE, SUGGEST_SCRIPT_LINE, SEAM_LINK_LINE,
                   MODEL_ABSENCE_LINE, MODEL_FIGURE_LINE,
                   COMMENTS_SECTION_LINE, COMMENTS_MARKER_LINE,
                   DAMAGE_NOTE_LINE, EFFECTS_UNVERIFIED_LINE)
           + COMMENT_TEXT_ITEM_ALLOWS,
           why='the flip reader card: the frozen page is the flipped item '
               'page itself — server chances, derived shares, the stale '
               'quotation and the KB-only pair the index does not cover; the '
               'shell lines are the ones every frozen page declares'),
    Golden("flip-npc-golden", "flip-npc-99.html", _golden_flip_npc,
           allows=(RELEASE_FOOTER_LINE, SUGGEST_SCRIPT_LINE, SEAM_LINK_LINE,
                   MODEL_ABSENCE_LINE, MODEL_FIGURE_LINE,
                   COMMENTS_SECTION_LINE, COMMENTS_MARKER_LINE),
           why='the flip reader card: the frozen page is the flipped NPC '
               'page itself — the index\'s rows in the creature\'s direction, '
               'the KB-only pair still drawn, the coverage notice naming '
               'both indexes; the shell lines are the ones every frozen page '
               'declares'),
    Golden("set-golden", SET_GOLDEN, _golden_set,
           allows=(RELEASE_FOOTER_LINE, SUGGEST_SCRIPT_LINE, SEAM_LINK_LINE,
                   RECEIPT_MAP_GATE_LINE, RECEIPT_PLAIN_LINE,
                   COMMENTS_SECTION_LINE, COMMENTS_MARKER_LINE,
                   SET_PIECE_UNNAMED_LINE,
                   SET_UNNAMED_NOTICE_LINE, SET_BONUS_LINK_LINE)
           + (
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves; '
               "#187 adds the suggest script to the shell's search form; "
               "t_131008be names the piece with no recorded name as an "
               "explicit unknown, links bonus spells to their pages (D3/D4) "
               "and marks the Moonbrook block non-data (D7) with its "
               "plain-text marker before the section (D7 upgrade)"),
    Golden("spell-golden", SPELL_GOLDEN, _golden_spell,
           allows=(RELEASE_FOOTER_LINE, SUGGEST_SCRIPT_LINE, SEAM_LINK_LINE,
                   RECEIPT_MAP_GATE_LINE, RECEIPT_PLAIN_LINE,
                   COMMENTS_SECTION_LINE, COMMENTS_MARKER_LINE,
                   SPELL_BASE_POINTS_LINE)
           + (
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves; '
               "#187 adds the suggest script to the shell's search form; "
               "t_131008be names a base-points absence instead of a bare 0 "
               "(D4), humanises the effect-type code (D4 upgrade), marks "
               "the Moonbrook block non-data (D7) with its plain-text "
               "marker (D7 upgrade)"),
    Golden("plan-golden", PLAN_GOLDEN, _golden_plan,
           allows=(RELEASE_FOOTER_LINE, SUGGEST_SCRIPT_LINE, SEAM_LINK_LINE,)
           + (
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves; '
               "#187 adds the suggest script to the shell's search form"),
    Golden("leveling-golden", GOLDEN_LEVELING, _golden_leveling,
           allows=(RELEASE_FOOTER_LINE, SEAM_LINK_LINE)
           + (
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves'),
    Golden("ask-golden", ASK_GOLDEN, _golden_ask,
           allows=(RELEASE_FOOTER_LINE, SUGGEST_SCRIPT_LINE, SEAM_LINK_LINE,
                   RECEIPT_MAP_GATE_LINE, RECEIPT_PLAIN_LINE,
                   DAMAGE_NOTE_19019_LINE)
           + (
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="thunderfury" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="thunderfury" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="thunderfury" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="thunderfury" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves; '
               "#187 adds the suggest script to the shell's search form; "
               "t_131008be (D8 upgrade) prints Thunderfury's damage line "
               "with its unverified both-values note on the card"),
    Golden("thanks-golden", THANKS_GOLDEN, _golden_thanks,
           allows=(RELEASE_FOOTER_LINE, RECEIPT_MAP_GATE_LINE, SEAM_LINK_LINE,
                   RECEIPT_PLAIN_LINE, ADDON_RENAME_CREDIT_LINE,
                   ADDON_RENAME_WHERE_LINE)
           + HASSIL_CLOSURE_LINES
           + HASSIL_CLOSURE_DD_LINES
           + (
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves; '
               "t_612b39d3 renames the addon credit row and its NOTICE path "
               "with the package rename; "
               "t_760b8c2d: the hassil closure vendors hassil, PyYAML and "
               "unicode-rbnf, and the thanks page credits all three "
               "(HASSIL_CLOSURE_LINES)"),
    Golden("timeline-page", TIMELINE_GOLDEN, _golden_timeline,
           allows=(RELEASE_FOOTER_LINE, SEAM_LINK_LINE)
           + (
               re.escape('<label class="field-label" for="go-q">Search or ask a question</label>'),
               re.escape('<label class="omnibar-label w-100" for="go-q">Search or ask a question</label>'),
               re.escape('<input type="search" name="q" value="" placeholder="A term runs a search, a question runs /ask" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Find an item, quest or NPC, or ask a question" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in 5538?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<input type="search" name="q" value="" placeholder="Where do I turn in Bitter Rivals?" id="go-q" minlength="0" maxlength="240" autocomplete="off">'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>'),
               re.escape('<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">Fast answers. No menus. No guesswork.</span></a>'),
           ),
           why='name-shaped omnibar: placeholder comes from the SQL-resolvable quest example; t_7b0e1071: permanent promise and example-question omnibar placeholder; t_d613c743: the build receipt lives on the proof pages, so this frozen result-page shell keeps its own receipt and no line moves'),
)}


def _golden_path(ctx, case):
    return ctx.fixture / GOLDEN_DIR / GOLDEN_CASES[case].golden


def _compare_golden(ctx, case, body):
    """The object's bytes are the frozen page's, or the case is red."""
    path = _golden_path(ctx, case)
    if not path.is_file():
        _fail(case, f"a frozen page at {path.name}", "missing")
    expected = path.read_bytes()
    if body != expected:
        _fail(case, f"sha256 {sha256(expected)} ({len(expected)} bytes)",
              f"sha256 {sha256(body)} ({len(body)} bytes)", _artifact(body))


def _check_golden(ctx, case):
    content_type, body = GOLDEN_CASES[case].render(ctx)
    if content_type and content_type != "text/html; charset=utf-8":
        _fail(case, "text/html; charset=utf-8", content_type)
    _compare_golden(ctx, case, body)


def _golden_diff(path, before, after):
    """A unified diff a person reads: both sides, three lines of context."""
    rel = _display(path)
    left = before.decode("utf-8").splitlines(keepends=True)
    right = after.decode("utf-8").splitlines(keepends=True)
    return "".join(difflib.unified_diff(left, right, fromfile=f"a/{rel}",
                                        tofile=f"b/{rel}", n=3))


def _diff_changes(diff):
    """The body of every added or removed line, in the diff's own order."""
    in_hunk = False
    for line in diff.splitlines():
        if line.startswith("@@"):
            in_hunk = True
            continue
        if in_hunk and line[:1] in {"+", "-"}:
            yield line[1:]


def _unrecognised(spec, diff):
    """The change lines this case has not declared, if any."""
    shell_link = (r'<a class="nav-link" data-prove-link '
                  r'href="/prove\?page=[^"<>]*&amp;claim=how-made">Prove It</a>')
    # t_ebceda64: only the shell form moves; no answer/data line is declared.
    omnibar_lines = (
        re.escape('<div class="container">'), re.escape('</div>'),
        r'<form class="search" action="/(search|ask|go)" method="get" role="search">',
        r'<label class="field-label" for="(ask-q|go-q)">(Ask a question|Search or ask a question)</label>',
        r'<input type="search" name="q" value="(thunder|thunderfury)?" placeholder="(Search items, quests, NPCs, spells and sets|what next at 43|A term runs a search, a question runs /ask)" (aria-label="Search items, quests, NPCs, spells and sets"|id="(ask-q|go-q)") minlength="[03]"( maxlength="240")? autocomplete="off">',
        r'<button type="submit">(Search|Ask|Go)</button>',
        re.escape('</form>'), SUGGEST_SCRIPT_LINE,
    )
    return [line for line in _diff_changes(diff)
            if not any(re.fullmatch(pattern, line)
                       for pattern in (*spec.allows, shell_link, *omnibar_lines))]


def bless_golden(ctx, case, confirm_diff=None):
    """Regenerate one frozen page, in two steps, with the diff in between.

    Step one draws the page the check draws, prints the diff and writes it to
    `<case>.diff` (or the path given to `--confirm-diff`), then stops. Step two
    requires the file to hold exactly the diff this render produces — a person
    read that file, or they did not — and only then writes the golden. A diff
    line the case has not declared refuses as `bless-unrecognised` at either
    step, and nothing is written.
    """
    spec = GOLDEN_CASES.get(case)
    if spec is None:
        print(f"bless-unknown-case: {case!r} is not a frozen page; known: "
              + ", ".join(sorted(GOLDEN_CASES)))
        return 2
    path = _golden_path(ctx, case)
    if not path.is_file():
        print(f"bless-no-golden: {_display(path)} is missing; a blessing "
              "updates a frozen page, it does not invent one")
        return 2
    content_type, body = spec.render(ctx)
    if content_type and content_type != "text/html; charset=utf-8":
        print(f"bless-bad-content-type: {content_type}, expected "
              "text/html; charset=utf-8")
        return 1
    before = path.read_bytes()
    diff = _golden_diff(path, before, body)
    if not diff:
        print(f"bless-unchanged: {_display(path)} already matches the render "
              f"(sha256 {sha256(body)})")
        return 0
    print(diff, end="" if diff.endswith("\n") else "\n")
    unexpected = _unrecognised(spec, diff)
    if unexpected:
        print(f"bless-unrecognised: {case} declares {spec.why}; this diff "
              "carries change(s) no declaration covers:")
        for line in unexpected:
            print(f"  {line}")
        print("  add the line to GOLDEN_CASES if it is legitimate; nothing was written")
        return 2
    target = Path(confirm_diff) if confirm_diff else Path.cwd() / f"{case}.diff"
    if confirm_diff is None:
        target.write_text(diff, encoding="utf-8")
        print(f"bless-diff: wrote {target}; read it, then re-run "
              f"--bless {case} --confirm-diff {target}")
        print("bless-confirm-required: the golden is written only after a "
              "person has looked at the diff")
        return 2
    try:
        confirmed = target.read_text(encoding="utf-8")
    except OSError as error:
        print(f"bless-confirm-missing: {target}: {error}")
        return 2
    if confirmed != diff:
        print(f"bless-stale-confirm: {target} is not the diff this render "
              "produces; read the printed diff and write it again")
        return 2
    path.write_bytes(body)
    print(f"blessed {_display(path)}: sha256 {sha256(before)} -> "
          f"{sha256(body)} ({len(body)} bytes)")
    _check_golden(ctx, case)
    print(f"PASS {case}: the frozen page is the page the render draws")
    return 0


CASES = (
    ("search-join", case_search_join),
    ("search-trap", case_search_trap),
    ("search-nameless", case_search_nameless),
    ("search-wire", case_search_wire),
    ("omnibar", case_omnibar),
    ("search-golden", case_search_golden),
    ("search-suggest", case_search_suggest),
    ("item-golden", case_item_golden),
    ("flip-item-golden", case_flip_item_golden),
    ("flip-npc-golden", case_flip_npc_golden),
    ("comments-determinism", case_comments_determinism),
    ("comments-isolation", case_comments_isolation),
    ("commenter-provenance", case_commenter_provenance),
    ("cast-bytes", case_cast_bytes),
    ("avatar-bake-refuses", case_avatar_bake_refuses),
    ("avatar-bake-renders", case_avatar_bake_renders),
    ("comment-vocabulary", case_comment_vocabulary),
    ("comments-silent", case_comments_silent),
    ("comments-world", case_comments_world),
    ("comment-era", case_comment_era),
    ("item-sources", case_item_sources),
    ("item-unverified", case_item_unverified),
    ("item-source-attribution", case_item_source_attribution),
    ("item-models", case_item_models),
    ("item-model", case_item_model),
    ("item-aggregate-comments", case_item_aggregate_comments),
    ("item-client", case_item_client),
    ("item-client-unavailable", case_item_client_unavailable),
    ("repair-cost", case_repair_cost),
    ("wowhead-upgrade", case_wowhead_upgrade),
    ("item-zero-vendor", case_item_zero_vendor),
    ("item-icon", case_item_icon),
    ("client-block", case_client_block),
    ("item-description", case_item_description),
    ("unknown-source-kind", case_unknown_source_kind),
    ("absence-contract", case_absence_contract),
    ("quest-detail", case_quest_detail),
    ("quest-facts-source", case_quest_facts_source),
    ("quest-zone-membership", case_quest_zone_membership),
    ("npc-page", case_npc_page),
    ("flip-item", case_flip_item),
    ("flip-npc", case_flip_npc),
    ("flip-absent", case_flip_absent),
    ("npc-model", case_npc_model),
    ("set-page", case_set_page),
    ("set-golden", case_set_golden),
    ("spell-page", case_spell_page),
    ("spell-golden", case_spell_golden),
    ("client-markup-in-prose", case_client_markup),
    ("character-panel", case_character_panel),
    ("character-armory", case_character_armory),
    ("character-unknown", case_character_unknown),
    ("character-slug", case_character_slug),
    ("character-reputation", case_character_reputation),
    ("character-reputation-file", case_character_reputation_file),
    ("character-possession", case_character_possession),
    ("plan-page", case_plan_page),
    ("plan-golden", case_plan_golden),
    ("plan-refusals", case_plan_refusals),
    ("plan-report", case_plan_report),
    ("plan-crash", case_plan_crash),
    ("plan-readonly", case_plan_readonly),
    ("flips-page", case_flips_page),
    ("flips-refusals", case_flips_refusals),
    ("flip-scan-page", case_flip_scan_page),
    ("vendor-watch-page", case_vendor_watch_page),
    ("absence-phrases", case_absence_phrases),
    ("professions-page", case_professions_page),
    ("screens-readonly", case_screens_readonly),
    ("upload-plan", case_upload_plan),
    ("upload-refusals", case_upload_refusals),
    ("upload-bounds", case_upload_bounds),
    ("upload-no-writes", case_upload_no_writes),
    ("upload-no-exec", case_upload_no_exec),
    ("upload-claim", case_upload_claim),
    ("possession-no-leak", case_possession_no_leak),
    ("leveling-route", case_leveling_route),
    ("leveling-quests", case_leveling_quests),
    ("leveling-refusals", case_leveling_refusals),
    ("leveling-turnins", case_leveling_turnins),
    ("leveling-drafted", case_leveling_drafted),
    ("leveling-golden", case_leveling_golden),
    ("timeline-page", case_timeline_page),
    ("timeline-token-wrap", case_timeline_token_wrap),
    ("quality-colours", case_quality_colours),
    ("quality-paint", case_quality_paint),
    ("roadmap-page", case_roadmap_page),
    ("stats-dashboard", case_stats_dashboard),
    ("pulse-page", case_pulse_page),
    ("talents-page", case_talents_page),
    ("view-completeness", case_view_completeness),
    ("tooltip", case_tooltip),
    ("about-page", case_about_page),
    ("how-page", case_how_page),
    ("gaps-page", case_gaps_page),
    ("gaps-matrix-agreement", case_gaps_matrix_agreement),
    ("thanks-page", case_thanks_page),
    ("thanks-golden", case_thanks_golden),
    ("source-chips", case_source_chips),
    ("provenance-agreement", case_provenance_agreement),
    ("availability-badge", case_availability_badge),
    ("availability-honesty", case_availability_honesty),
    ("receipt-line", case_receipt_line),
    ("prove-page", case_prove_page),
    ("prove-golden", case_prove_golden),
    ("release-line", case_release_line),
    ("absence-literal", case_absence_literal),
    ("numbers", case_numbers),
    ("mapping-coverage", case_mapping_coverage),
    ("http-smoke", case_http_smoke),
    ("link-resolution", case_link_resolution),
    ("unavailable", case_unavailable),
    ("shape-vs-host", case_shape_vs_host),
    ("imports", case_imports),
    ("ask-manifest", case_ask_manifest),
    ("ask-parse", case_ask_parse),
    ("ask-slots", case_ask_slots),
    ("ask-menu", case_ask_menu),
    ("ask-choice", case_ask_choice),
    ("ask-missing", case_ask_missing),
    ("ask-addon", case_ask_addon),
    ("voice-copy", case_voice_copy),
    *ASK_CASES,
    ("ask-golden", case_ask_golden),
    ("ask-reason", case_ask_reason),
    ("chat-page", case_chat_page),
    ("chat-turns", case_chat_turns),
    ("chat-share", case_chat_share),
    ("chat-boundary", case_chat_boundary),
    ("chat-media", case_chat_media),
    ("shell-landmarks", case_shell_landmarks),
    ("doc-canary-count", case_doc_canary_count),
    ("wow-site-capability-census", case_wow_site_capability_census),
)


# ---------------------------------------------------------------- live probe

def live_probe(ctx):
    read_db, kb_db = ctx.server.search.default_paths()
    if not Path(read_db).is_file():
        print(f"live: skipped — no read model at {read_db}")
        return
    conn = ctx.search.connect(read_db)
    try:
        for term in ("thunderfury", "sulfuras", "arcanite"):
            document = ctx.search.search(conn, term, limit=3)
            names = [entry["name"] for entry in document["items"]]
            print(f"live: {term!r} -> {document.get('total', 0)} hit(s); {names}")
        item = ctx.search.item(ctx.search.connect(kb_db), 19019)
        sources = ctx.search.item_sources(ctx.search.connect(kb_db), 19019)
        print(f"live: item 19019 -> {item['name'] if item else None}; "
              f"{len(sources)} source row(s)")
        # The spell description is the client's template. The fixture case
        # proves three rows; this sweeps the class on the host's own KB through
        # the same resolver the page uses, and names the count rather than
        # claiming the three rows generalise.
        kb = ctx.search.connect(kb_db)
        try:
            rows = kb.execute(
                "SELECT spell_id, name, description, duration_ms FROM db2_spells "
                "WHERE description IS NOT NULL AND trim(description) <> ''"
            ).fetchall()
            prose = gaps = leaks = 0
            for row in rows:
                spell = dict(row)
                text, gap_list, _ = ctx.view._spell_text(
                    " ".join(spell["description"].split()), spell,
                    ctx.search.spell_effects(kb, spell["spell_id"]),
                    ctx.search.spell_references(kb, spell["description"]))
                if gap_list:
                    gaps += 1
                else:
                    prose += 1
                    if "$" in text:
                        leaks += 1
                        print(f"live: LEAK spell {spell['spell_id']} -> {text[:120]}")
            print(f"live: spell descriptions -> {len(rows)} row(s), {prose} resolved, "
                  f"{gaps} named as a gap, {leaks} leak(s)")
        finally:
            kb.close()
    finally:
        conn.close()


# ---------------------------------------------------------------- runner

def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--module-dir", default=str(DEFAULT_MODULE))
    parser.add_argument("--fixture", default=str(DEFAULT_FIXTURE))
    parser.add_argument("--character-fixture", default=str(DEFAULT_CHARACTER_FIXTURE),
                        help="character state folders for the character panel")
    parser.add_argument("--client-fixture", default=str(CLIENT_FIXTURE),
                        help="the fixture client build the item and looks cases read")
    parser.add_argument("--only", default="", help="comma-separated case names")
    parser.add_argument("--write-golden", action="store_true",
                        help="retired; an unconditional dump is not a blessing")
    parser.add_argument("--bless", metavar="CASE", default=None,
                        help="regenerate one frozen page: prints the diff, then "
                             "requires --confirm-diff with the file that holds it")
    parser.add_argument("--confirm-diff", metavar="PATH", default=None,
                        help="the diff a person read; the only way --bless writes")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def load_context(module_dir, fixture, character_fixture=None, client_fixture=None):
    module_dir = Path(module_dir).resolve()
    fixture = Path(fixture).resolve()
    # The flip index the fixture commits: the gates run with the index the
    # site would read, so a scanned page that the slice does not cover also
    # proves the flip leaves it byte-identical. A fixture without the file is
    # absence, and the readers answer the knowledge base's rows.
    os.environ["NOTTHOTT_FLIP_INDEX"] = str(fixture / "flip-index.json")
    client_fixture = Path(client_fixture or CLIENT_FIXTURE).resolve()
    character_fixture = (Path(character_fixture).resolve() if character_fixture
                         else DEFAULT_CHARACTER_FIXTURE)
    sys.path.insert(0, str(module_dir))
    vendor_dir = module_dir.parent / "vendor"
    if vendor_dir.is_dir():
        sys.path.insert(0, str(vendor_dir))
    import ask  # noqa: E402
    import character  # noqa: E402
    import credits  # noqa: E402
    import dump  # noqa: E402
    import lua  # noqa: E402
    import quest  # noqa: E402
    import receipts  # noqa: E402
    import server  # noqa: E402
    import shape  # noqa: E402
    import view  # noqa: E402
    import search  # noqa: E402
    from render import html as html_render  # noqa: E402
    # The plan cases dispatch the real engine over a pinned fixture market. It
    # is built once per process: the document is deterministic, so one build
    # serves every case.
    auction = plan_fixture.build(server)
    return Context(module_dir, fixture, server, view, search, html_render,
                   character_fixture=character_fixture, character=character,
                   dump=dump, lua=lua, auction=auction, quest=quest, ask=ask,
                   credits=credits, client_fixture=client_fixture,
                   receipts=receipts, shape=shape)


def case_results(ctx, only):
    """One record per case: the same run `run_cases` prints, as data.

    `testing/census.py` is the second entry point into these checks, so it reads
    this list instead of re-running anything its own way. The case name is the
    stable subject a census fingerprint is built from.
    """
    selected = {name.strip() for name in only.split(",") if name.strip()}
    records = []
    for name, function in CASES:
        if selected and name not in selected:
            continue
        try:
            function(ctx)
        except CaseFailure as failure:
            records.append({"case": failure.case, "outcome": "fail",
                            "expected": str(failure.expected),
                            "got": str(failure.got),
                            "artifact": failure.artifact, "traceback": ""})
        except Exception:
            records.append({"case": name, "outcome": "error", "expected": "",
                            "got": "unexpected exception", "artifact": None,
                            "traceback": traceback.format_exc()})
        else:
            records.append({"case": name, "outcome": "pass", "expected": "",
                            "got": "", "artifact": None, "traceback": ""})
    return records


def run_cases(ctx, only):
    failures = 0
    for result in case_results(ctx, only):
        if result["outcome"] == "pass":
            print(f"PASS {result['case']}")
            continue
        failures += 1
        if result["outcome"] == "error":
            print(f"FAIL {result['case']} (unexpected exception)")
            print(result["traceback"], end="")
            continue
        print(f"FAIL {result['case']}")
        print(f"  expected: {result['expected']}")
        print(f"  got:      {result['got']}")
        if result["artifact"]:
            print(f"  artifact: {result['artifact']}")
    return failures


def fingerprint(ctx):
    fixture_sha = sha256(ctx.read_db.read_bytes()) if ctx.read_db.is_file() else "missing"
    golden = ctx.fixture / "golden" / f"item-{GOLDEN_ITEM}.html"
    golden_sha = sha256(golden.read_bytes()) if golden.is_file() else "missing"
    plan_golden = ctx.fixture / "golden" / PLAN_GOLDEN
    plan_sha = sha256(plan_golden.read_bytes()) if plan_golden.is_file() else "missing"
    ask_golden = ctx.fixture / "golden" / ASK_GOLDEN
    ask_sha = sha256(ask_golden.read_bytes()) if ask_golden.is_file() else "missing"
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True, check=False).stdout.strip()
    except OSError:
        commit = "no-git"
    print(f"fingerprint: commit {commit or 'no-git'} · read model {fixture_sha} · "
          f"golden {golden_sha} · plan golden {plan_sha} · ask golden {ask_sha} · "
          f"python {sys.version.split()[0]}")


def run_gate(module_dir, fixture, only):
    ctx = load_context(module_dir, fixture)
    return run_cases(ctx, only)


# ---------------------------------------------------------------- self-test

def _run_child(module_dir, fixture, case, character_fixture=None,
               client_fixture=None):
    command = [sys.executable, str(Path(__file__).resolve()),
               "--module-dir", str(module_dir), "--fixture", str(fixture),
               "--only", case]
    if character_fixture:
        command += ["--character-fixture", str(character_fixture)]
    if client_fixture:
        command += ["--client-fixture", str(client_fixture)]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def _run_bless(module_dir, fixture, args, cwd, env=None):
    """One `--bless` child, with CI cleared unless the canary sets it.

    `cwd` is the temporary directory the default `<case>.diff` lands in, so a
    self-test never drops a diff into the checkout it is testing.
    """
    command = [sys.executable, str(Path(__file__).resolve()),
               "--module-dir", str(module_dir), "--fixture", str(fixture),
               "--bless", *args]
    child_env = dict(os.environ)
    child_env.pop("CI", None)
    child_env.update(env or {})
    result = subprocess.run(command, cwd=str(cwd), capture_output=True,
                            text=True, env=child_env)
    return result.returncode, result.stdout + result.stderr


def _expect_refusal(label, code, output, token, canaries):
    """A named refusal: exit 2 and the name, not merely a non-zero exit."""
    canaries.append(label)
    if code != 2:
        print(f"FAIL {label}: exit {code}, expected the named refusal (2)")
        print(output.strip()[:600])
        return 1
    if token not in output:
        print(f"FAIL {label}: exit 2 but the refusal is not named {token}")
        print(output.strip()[:600])
        return 1
    print(f"PASS {label}: {token}")
    return 0


def _plant(module_copy, filename, old, new):
    path = Path(module_copy) / filename
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"self-test: cannot plant defect, {filename} changed: {old!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8", newline="")


def self_test(module_dir, fixture, character_fixture=None):
    """Copy the module, plant one defect per critical case, require a red case."""
    module_dir = Path(module_dir).resolve()
    fixture = Path(fixture).resolve()
    failures = 0
    canaries = []

    def expect_red(label, code, output, case):
        canaries.append(label)
        return _expect_red(label, code, output, case)

    with tempfile.TemporaryDirectory(prefix="chat-gates-selftest-") as tmp:
        tmp = Path(tmp)
        # The timeline route reads the committed ledger beside the module. Every
        # copy in this test lives in this temp root, so one plant serves them all.
        timeline_source = ROOT / "wow-timeline" / "data" / "timeline.json"
        planted_timeline = tmp / "wow-timeline" / "data" / "timeline.json"
        planted_timeline.parent.mkdir(parents=True, exist_ok=True)
        planted_timeline.write_bytes(timeline_source.read_bytes())
        # The roadmap page reads the doc one level above the module and the
        # snapshot inside it, so one doc copy in this temp root serves every
        # module copy below.
        roadmap_doc = tmp / "docs" / "roadmap.md"
        roadmap_doc.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / "docs" / "roadmap.md", roadmap_doc)

        module_copy = tmp / "module-omnibar-menu"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               'return _redirect("/search?" + urlencode({"q": line}))',
               'return _redirect("/ask?" + urlencode({"q": line}))')
        code, output = _run_child(module_copy, fixture, "omnibar")
        failures += expect_red("omnibar canary", code, output, "omnibar")

        # 0c. Print a date the read-model file does not carry: the front-door
        #     case must name the mismatch instead of silently agreeing with a
        #     hardcoded receipt stamp.
        module_copy = tmp / "module-receipt-date"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '            f"read model built {built}" if built\n',
               '            f"read model built 1999-01-01T00:00:00Z" if built\n')
        code, output = _run_child(module_copy, fixture, "omnibar")
        failures += expect_red("receipt-date canary", code, output, "omnibar")

        # 0a. Answer a malformed document with the host's sentence: the case must
        #     go red on the diagnosis, not merely on the status code — the whole
        #     point is that a document defect and an unreadable database are two
        #     messages.
        module_copy = tmp / "module-shape-as-host"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               "        response = unavailable_response(error.document, notice=error.notice())\n",
               "        response = unavailable_response(\"database\")\n")
        code, output = _run_child(module_copy, fixture, "shape-vs-host",
                                  character_fixture)
        failures += expect_red("shape-vs-host canary", code, output, "shape-vs-host")

        # 0b. Break a committed document instead of the reader: the build half
        #     of the case must go red, so a tree that ships a malformed document
        #     cannot pass because the request path was never asked.
        module_copy = tmp / "module-shape-committed"
        shutil.copytree(module_dir, module_copy)
        committed = module_copy / "data" / "roadmap.json"
        broken = json.loads(committed.read_text(encoding="utf-8"))
        broken["items"][0].pop("state")
        committed.write_text(json.dumps(broken), encoding="utf-8")
        code, output = _run_child(module_copy, fixture, "shape-vs-host",
                                  character_fixture)
        failures += expect_red("shape-build canary", code, output, "shape-vs-host")

        # 1. Drop the rowid join's name: search-join must go red.
        module_copy = tmp / "module-nojoin"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "search.py",
               'ITEM_SEARCH_COLUMNS = """r.id AS id, r.name AS name,'
               ' r.item_class AS item_class,',
               'ITEM_SEARCH_COLUMNS = """r.id AS id, NULL AS name,'
               ' r.item_class AS item_class,')
        code, output = _run_child(module_copy, fixture, "search-join")
        failures += expect_red("search-join canary", code, output, "search-join")

        # 2. Tamper with the golden item: item-golden must go red.
        fixture_copy = tmp / "fixture-tampered"
        shutil.copytree(fixture, fixture_copy)
        conn = sqlite3.connect(str(fixture_copy / "read.db"))
        try:
            conn.execute("UPDATE items SET name = 'Tampered Custodian' WHERE id = ?",
                         (GOLDEN_ITEM,))
            conn.commit()
        finally:
            conn.close()
        code, output = _run_child(module_dir, fixture_copy, "item-golden")
        failures += expect_red("item-golden canary", code, output, "item-golden")

        # 2a. Bless a page whose diff carries a line the case never declared:
        #     a renamed item changes a heading the golden froze, and a blessing
        #     that wrote it would let a golden absorb a fact change. The golden
        #     must be refused by name and left exactly as it was.
        fixture_copy = tmp / "fixture-bless-unrecognised"
        shutil.copytree(fixture, fixture_copy)
        conn = sqlite3.connect(str(fixture_copy / "read.db"))
        try:
            conn.execute("UPDATE items SET name = 'Tampered Custodian' WHERE id = ?",
                         (GOLDEN_ITEM,))
            conn.commit()
        finally:
            conn.close()
        golden = fixture_copy / "golden" / f"item-{GOLDEN_ITEM}.html"
        untouched = golden.read_bytes()
        bless_cwd = tmp / "bless-unrecognised"
        bless_cwd.mkdir()
        code, output = _run_bless(module_dir, fixture_copy, ["item-golden"],
                                  bless_cwd)
        failures += _expect_refusal("bless-unrecognised canary", code, output,
                                    "bless-unrecognised", canaries)
        if golden.read_bytes() != untouched:
            print("FAIL bless-unrecognised canary: the golden changed anyway")
            failures += 1

        # 2b. `--bless` under CI: the runner has no person to read the diff, so
        #     the developer path is refused by name before anything loads.
        code, output = _run_bless(module_dir, fixture, ["item-golden"], tmp,
                                  env={"CI": "true"})
        failures += _expect_refusal("bless-in-ci canary", code, output,
                                    "bless-in-ci", canaries)

        # 2c. The sanctioned path itself: two steps, a diff between them, then
        #     the check that compared the old page passes against the new one.
        #     The planted line is one the case declares, so this canary dies if
        #     the allow-list stops admitting the change it exists for.
        fixture_copy = tmp / "fixture-bless-writes"
        shutil.copytree(fixture, fixture_copy)
        golden = fixture_copy / "golden" / f"item-{GOLDEN_ITEM}.html"
        golden.write_bytes(golden.read_bytes()
                           + SUGGEST_SCRIPT_LINE.encode("utf-8") + b"\n")
        bless_cwd = tmp / "bless-writes"
        bless_cwd.mkdir()
        code, output = _run_bless(module_dir, fixture_copy, ["item-golden"],
                                  bless_cwd)
        failures += _expect_refusal("bless-confirm canary", code, output,
                                    "bless-confirm-required", canaries)
        diff_file = bless_cwd / "item-golden.diff"
        if not diff_file.is_file():
            print("FAIL bless-confirm canary: no diff was written to read")
            failures += 1
        code, output = _run_bless(
            module_dir, fixture_copy,
            ["item-golden", "--confirm-diff", str(diff_file)], bless_cwd)
        canaries.append("bless-writes canary")
        if code != 0:
            print(f"FAIL bless-writes canary: exit {code}, the bless did not write")
            print(output.strip()[:600])
            failures += 1
        else:
            code, output = _run_child(module_dir, fixture_copy, "item-golden")
            if code != 0:
                print("FAIL bless-writes canary: item-golden still red after the bless")
                print(output.strip()[:600])
                failures += 1
            else:
                print("PASS bless-writes canary: the blessed page is the check's page")

        # 3. Drop a schema id: view-completeness must go red.
        module_copy = tmp / "module-noschema"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py", '    "not-found": not_found,\n', "")
        code, output = _run_child(module_copy, fixture, "view-completeness")
        failures += expect_red("view-completeness canary", code, output,
                                "view-completeness")

        # 4. Drop a block renderer: view-completeness must go red as well.
        module_copy = tmp / "module-noblock"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "render/html.py", '    "notice": _notice,\n', "")
        code, output = _run_child(module_copy, fixture, "view-completeness")
        failures += expect_red("block-renderer canary", code, output,
                                "view-completeness")

        # 5. Return sources in storage order: item-sources must go red.
        module_copy = tmp / "module-nosort"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "search.py",
               '        "ORDER BY kind, "\n'
               '        "CASE WHEN kind = \'drop\' AND chance IS NOT NULL THEN 0 ELSE 1 END, "\n'
               '        "CASE WHEN kind = \'drop\' THEN chance END DESC, "\n'
               '        "name COLLATE NOCASE, source_id",',
               '        "ORDER BY rowid",')
        code, output = _run_child(module_copy, fixture, "item-sources")
        failures += expect_red("source-order canary", code, output,
                                "item-sources")

        # 6. Drop the unlisted-kind notice: unknown-source-kind must go red.
        module_copy = tmp / "module-nokind"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               "    if unlisted:\n", "    if False:\n")
        code, output = _run_child(module_copy, fixture, "unknown-source-kind")
        failures += expect_red("unlisted-kind canary", code, output,
                                "unknown-source-kind")

        # 6b. Put the old negative claim back on zero rows: the page would
        #     assert the item has no source when the index holding the rows is
        #     what it never checked, so item-unverified must go red.
        module_copy = tmp / "module-zeroclaim"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '"text": ("Source is unverified for this item: " + checked',
               '"text": ("No drop, vendor or other source is recorded for '
               'this " + checked')
        code, output = _run_child(module_copy, fixture, "item-unverified")
        failures += expect_red("zero-row-unverified canary", code, output,
                               "item-unverified")
        # 6b. Draw a pinned dataset's row under the knowledge base's heading: the
        # attribution case must go red. A label that never appears is the defect
        # the case exists for — the page would credit the KB with a row it lost.
        module_copy = tmp / "module-nolabel"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '                    "title": (f"{heading} ({len(group)})" if not label\n'
               '                              else f"{heading} ({len(group)}) · {label}"),',
               '                    "title": f"{heading} ({len(group)})",')
        code, output = _run_child(module_copy, fixture, "item-source-attribution")
        failures += expect_red("source-attribution canary", code, output,
                                "item-source-attribution")
        # 6c. Draw the table over a single row again: one row is one fact, and
        #     the case must go red when the count gate is removed.
        module_copy = tmp / "module-onerow"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '            if len(group) == 1:',
               '            if False:')
        code, output = _run_child(module_copy, fixture, "item-sources")
        failures += expect_red("one-row-source canary", code, output,
                               "item-sources")

        # 7. Drop the armory caveat: an armory-only folder must stop reading as
        # "unknown source" and the character-armory case must go red, because
        # the page would then be free to render an empty quest list as a zero.
        module_copy = tmp / "module-nocaveat"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "character.py",
               '    if source == "armory":', '    if False:')
        code, output = _run_child(module_copy, fixture, "character-armory",
                                  character_fixture)
        failures += expect_red("armory-caveat canary", code, output,
                                "character-armory")

        # 8. Reach for eval in the dump reader: upload-no-exec must go red.
        module_copy = tmp / "module-eval"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "dump.py", 'def plan(body, content_type=""):',
               'def _unsafe(text):\n    return eval(text)\n\n\n'
               'def plan(body, content_type=""):')
        code, output = _run_child(module_copy, fixture, "upload-no-exec",
                                  character_fixture)
        failures += expect_red("no-eval canary", code, output, "upload-no-exec")

        # 9. Write a file in the request path: upload-no-writes must go red.
        module_copy = tmp / "module-spill"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "dump.py", 'def plan(body, content_type=""):',
               'def _spill(text):\n    open("spill.lua", "w").write(text)\n\n\n'
               'def plan(body, content_type=""):')
        code, output = _run_child(module_copy, fixture, "upload-no-writes",
                                  character_fixture)
        failures += expect_red("no-write canary", code, output, "upload-no-writes")

        # 10. Remove the nesting bound: upload-bounds must go red on 10,000 deep.
        module_copy = tmp / "module-nodeep"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "lua.py",
               "                    if depth > self.limits.max_depth:",
               "                    if False:")
        code, output = _run_child(module_copy, fixture, "upload-bounds",
                                  character_fixture)
        failures += expect_red("depth-bound canary", code, output, "upload-bounds")

        # 11. Remove the character-count bound: upload-bounds must go red.
        module_copy = tmp / "module-nocap"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "dump.py",
               "    if len(characters) > MAX_CHARACTERS:", "    if False:")
        code, output = _run_child(module_copy, fixture, "upload-bounds",
                                  character_fixture)
        failures += expect_red("character-bound canary", code, output,
                                "upload-bounds")
        # 12. Ignore the dump's own reputation file: character-reputation-file
        # must go red, or the page could show an armory key while the table the
        # dump persisted sits unread beside it.
        module_copy = tmp / "module-norepfile"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "character.py",
               '    reputations = _document(folder / f"{slug.split(\'-\')[0]}-reputations.json",\n'
               '                            slug, shape.CHARACTER_REPUTATIONS)',
               "    reputations = None")
        code, output = _run_child(module_copy, fixture, "character-reputation-file",
                                  character_fixture)
        failures += expect_red("reputation-file canary", code, output,
                               "character-reputation-file")


        # 13. Drop the refusal blocks from the leveling page: a refusal must be
        #     a named code on the page, so leveling-route must go red when the
        #     `quest_state_required` notice disappears.
        module_copy = tmp / "module-norefusal"
        shutil.copytree(module_dir, module_copy)
        # The copy needs the wow-leveling CLIs beside it: leveling.py resolves
        # them from the checkout that ships wow-site, and the canaries run them.
        (module_copy / "wow-leveling").symlink_to(ROOT / "wow-leveling",
                                                  target_is_directory=True)
        _plant(module_copy, "view.py",
               '    for refusal in document.get("refusals") or []:\n'
               '        blocks.append({"kind": "refusal", "code": refusal.get("code"),',
               '    for refusal in ():\n'
               '        blocks.append({"kind": "refusal", "code": refusal.get("code"),')
        code, output = _run_child(module_copy, fixture, "leveling-route",
                                  character_fixture)
        failures += expect_red("leveling-refusal canary", code, output,
                               "leveling-route")

        # 14. Drop the quest-id bound: leveling-turnins must go red, or a visitor
        #     could hand the subprocess an unbounded id list.
        module_copy = tmp / "module-noidcap"
        shutil.copytree(module_dir, module_copy)
        (module_copy / "wow-leveling").symlink_to(ROOT / "wow-leveling",
                                                  target_is_directory=True)
        _plant(module_copy, "server.py",
               "    if len(ids) > leveling.MAX_QUEST_IDS:", "    if False:")
        code, output = _run_child(module_copy, fixture, "leveling-turnins",
                                  character_fixture)
        failures += expect_red("quest-id bound canary", code, output,
                               "leveling-turnins")

        # 15. Drop the host-dependency gate: leveling-drafted must go red. A
        #     host with no Node that answers `guide_not_drafted` tells the
        #     operator to run a batch job it cannot run, which is the exact
        #     confusion the named dependency codes exist to prevent.
        module_copy = tmp / "module-nonode"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "drafted.py",
               '    if shutil.which("node") is None:', "    if False:")
        code, output = _run_child(module_copy, fixture, "leveling-drafted",
                                  character_fixture)
        failures += expect_red("drafted-host-gate canary", code, output,
                               "leveling-drafted")

        # 16. Return servable text unsanitised: leveling-drafted must go red.
        #     Playtest lines quote absolute guide paths, so a page that keeps
        #     them leaks the operator's filesystem.
        module_copy = tmp / "module-nosanitise"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "drafted.py",
               '    return ABS_PREFIX.sub("", str(text))', "    return str(text)")
        code, output = _run_child(module_copy, fixture, "leveling-drafted",
                                  character_fixture)
        failures += expect_red("drafted-path-sanitiser canary", code, output,
                               "leveling-drafted")

        # 17. Quote a stale count in a doc: doc-canary-count must go red and
        # name the stale file and line, or the contract keeping the prose true
        # is itself unproven.
        module_copy = tmp / "module-staledoc"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "README.md",
               "# every planted defect must fail",
               "# eleven planted defects must fail")
        code, output = _run_child(module_copy, fixture, "doc-canary-count")
        failures += expect_red("doc-canary-count canary", code, output,
                               "doc-canary-count")
        if "README.md:" not in output:
            print("FAIL doc-canary-count canary: red without naming the stale doc")
            failures += 1

        # 18. Reroute one intent away from the manifest: ask-manifest must go
        # red, or the table a dispatcher reads could answer a route the
        # capability manifest does not claim.
        module_copy = tmp / "module-askroute"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "ask.py", 'route="/flip-scan"',
               'route="/flip-scan-typo"')
        code, output = _run_child(module_copy, fixture, "ask-manifest")
        failures += expect_red("ask-manifest canary", code, output, "ask-manifest")

        # 19. Drop a row from the menu: ask-menu must go red, or the page could
        # offer fourteen capabilities while the manifest ships fifteen and no
        # visitor would ever know which one went missing.
        module_copy = tmp / "module-shortmenu"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '                for row in document.get("intents") or []]',
               '                for row in (document.get("intents") or [])[:-1]]')
        code, output = _run_child(module_copy, fixture, "ask-menu")
        failures += expect_red("ask-menu canary", code, output, "ask-menu")

        # 20. Collapse the ambiguity to one candidate: ask-choice must go red,
        # because a tie answered by silently taking the first is a guess
        # wearing a tie.
        module_copy = tmp / "module-onetie"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "ask.py",
               '    return ("item", "quest")\n\n\ndef _resolve',
               '    return ("item",)\n\n\ndef _resolve')
        code, output = _run_child(module_copy, fixture, "ask-choice")
        failures += expect_red("ask-choice canary", code, output, "ask-choice")

        # 21. Drop the carried turn: ask-missing must go red, or "43" would be
        # a bare number and the leveling question would have to be repeated.
        module_copy = tmp / "module-nocarry"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "ask.py",
               "    return _completion(pending, result.text) or result",
               "    return result")
        code, output = _run_child(module_copy, fixture, "ask-missing")
        failures += expect_red("ask-missing canary", code, output, "ask-missing")

        # 22. Point one phrasing at another intent: ask-intent:vendor_watch must
        # go red, or a question about vendors could answer the flip scan.
        module_copy = tmp / "module-askwrongintent"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "ask.py",
               '    _rule("vendor_watch", r"\\bvendor\\s*watch\\b", 80),',
               '    _rule("flip_scan", r"\\bvendor\\s*watch\\b", 80),')
        code, output = _run_child(module_copy, fixture, "ask-intent:vendor_watch")
        failures += expect_red("ask-intent canary", code, output,
                               "ask-intent:vendor_watch")

        # 23. Let an unmatched line become a search: ask-parse must go red, or a
        # keyboard mash would be answered as a guess instead of the menu.
        module_copy = tmp / "module-askguess"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "ask.py",
               '    return Result("menu", MENU, {}, (), text)',
               '    return Result("matched", "search", {"q": text}, (), text)')
        code, output = _run_child(module_copy, fixture, "ask-parse")
        failures += expect_red("ask-guess canary", code, output, "ask-parse")

        # 24. Dispatch the right route and draw a different page: the item case
        # must go red, because the visitor would be reading a schema the
        # dispatcher did not choose.
        module_copy = tmp / "module-askwrongrender"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               "            return _route(path, parse_qs(urlencode(pairs), "
               "keep_blank_values=True),\n"
               "                          read_db, kb_db, character_dir, "
               "auction=auction)",
               '            return _route("/search", {"q": [result.text]},\n'
               "                          read_db, kb_db, character_dir, "
               "auction=auction)")
        code, output = _run_child(module_copy, fixture, "ask-intent:item")
        failures += expect_red("ask-render canary", code, output,
                               "ask-intent:item")

        # 24b. Drop the code from one surface: the refusal page would then state
        #      no outcome at all, and ask-reason must go red on that surface —
        #      a code that only ever appears on the answered page proves
        #      nothing about the page a defect is actually reported from.
        module_copy = tmp / "module-asknoreason"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '        return absence.ask_reason("unreadable"), ""',
               '        return "", ""')
        code, output = _run_child(module_copy, fixture, "ask-reason")
        failures += expect_red("ask-reason canary", code, output, "ask-reason")

        # 25. Age the install page's copy of the addon's path: ask-addon must go
        #     red, because the page would then be telling a visitor to put the
        #     folder somewhere the addon's README never names.
        module_copy = tmp / "module-addonpath"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '"World of Warcraft/_forever_/Interface/AddOns/Notthott"',
               '"World of Warcraft/_retail_/Interface/AddOns/Notthott"')
        code, output = _run_child(module_copy, fixture, "ask-addon")
        failures += expect_red("ask-addon canary", code, output, "ask-addon")

        # 25b. Answer the upload page from a string in Python instead of the
        #      content file: the owner could edit upload.toml and watch the page
        #      not change, so voice-copy must go red.
        module_copy = tmp / "module-voicecopy"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               'return _voice_content("upload", ("title", "text", "not_import"), '
               'path)',
               'return {"title": "What this page does", "text": "The upload is '
               'read in memory and dropped.", "not_import": "This is a reading, '
               'not an import."}')
        code, output = _run_child(module_copy, fixture, "voice-copy")
        failures += expect_red("voice-copy canary", code, output, "voice-copy")

        # 26. Treat an unreadable client table as "the client has no row": the
        #     page would then say the install cannot answer for an item when
        #     the truth is that this host cannot read the install. The copy
        #     keeps the checkout's shape — `wow-site` beside `wow-sync` —
        #     because clientdata.py reaches its neighbour through its own parent
        #     directory, not through the module dir the other canaries scan.
        repo_copy = tmp / "repo-noclientrefusal"
        repo_copy.mkdir()
        module_copy = repo_copy / "wow-site"
        shutil.copytree(module_dir, module_copy)
        (repo_copy / "wow-sync").symlink_to(ROOT / "wow-sync",
                                            target_is_directory=True)
        _plant(module_copy, "clientdata.py",
               '    if not document.get("ok"):', '    if False:')
        code, output = _run_child(module_copy, fixture, "item-client-unavailable")
        failures += expect_red("client-refusal canary", code, output,
                               "item-client-unavailable")

        # 27. Quote a zero vendor price as money: the item page would then tell
        #     a visitor a vendor pays 0c for an item no vendor takes, which is
        #     the reading AH-CONTRACT.md rules out for both surfaces.
        module_copy = tmp / "module-zeroquote"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               "    return value if value > 0 else None",
               "    return value if value >= 0 else None")
        code, output = _run_child(module_copy, fixture, "item-zero-vendor")
        failures += expect_red("zero-vendor canary", code, output,
                               "item-zero-vendor")

        # 28. Drop the icon element from the item card: the page would then name
        #     the client's icon file id and draw nothing, which is the state this
        #     card exists to end. The case must go red.
        module_copy = tmp / "module-noicon"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "render/html.py",
               "    icon = block.get(\"icon\")\n    if not icon:\n",
               "    icon = block.get(\"icon\")\n    if True:\n")
        code, output = _run_child(module_copy, fixture, "item-icon")
        failures += expect_red("item-icon canary", code, output, "item-icon")

        # 28a. Put the exception back on the item page: the visitor would read
        #      the directory the reader looked in. `client-block` sweeps for it
        #      and must go red. The copy keeps the checkout's shape so the page
        #      still renders with a working reader and only the text is wrong.
        repo_copy = tmp / "repo-clientblock-detail"
        repo_copy.mkdir()
        module_copy = repo_copy / "wow-site"
        shutil.copytree(module_dir, module_copy)
        (repo_copy / "wow-sync").symlink_to(ROOT / "wow-sync",
                                            target_is_directory=True)
        _plant(module_copy, "view.py",
               '        "text": ("The game client\'s item table is unavailable here, so this "',
               '        "text": (str(client.get("detail") or "") +\n'
               '                 "The game client\'s item table is unavailable here, so this "')
        code, output = _run_child(module_copy, fixture, "client-block")
        failures += expect_red("client-block detail canary", code, output,
                               "client-block")

        # 28b. Rename the SQLite the reader opens, and only the reader: the
        #      producer still writes `client_items.sqlite3`, while the page asks
        #      for another name. The cache-only shape must then go red — the
        #      disagreement between reader and producer, not a missing table.
        repo_copy = tmp / "repo-clientblock-reader"
        repo_copy.mkdir()
        module_copy = repo_copy / "wow-site"
        shutil.copytree(module_dir, module_copy)
        scripts = repo_copy / "wow-sync" / "router" / "scripts"
        scripts.mkdir(parents=True)
        shutil.copy2(CLIENT_ITEMS, scripts / "client_items.py")
        _plant(repo_copy, "wow-sync/router/scripts/client_items.py",
               'CACHE_NAME = "client_items.sqlite3"',
               'CACHE_NAME = "client_items-v2.sqlite3"')
        code, output = _run_child(module_copy, fixture, "client-block")
        failures += expect_red("client-block reader canary", code, output,
                               "client-block")

        # 28c. Draw the empty-card state for an item whose icon is on disk: the
        #      page would owe a visitor a picture and show a placeholder. The
        #      case must go red naming the icon, not the layout.
        repo_copy = tmp / "repo-clientblock-icon"
        repo_copy.mkdir()
        module_copy = repo_copy / "wow-site"
        shutil.copytree(module_dir, module_copy)
        (repo_copy / "wow-sync").symlink_to(ROOT / "wow-sync",
                                            target_is_directory=True)
        _plant(module_copy, "view.py",
               '        return {"fdid": int(icon["icon_file_data_id"])}',
               '        return {"none": "unreadable"}')
        code, output = _run_child(module_copy, fixture, "client-block")
        failures += expect_red("client-block icon canary", code, output,
                               "client-block")

        # 28d. Stop drawing the description block: the page would then carry the
        #     card and none of the item's own words, which is the state 232454's
        #     page shipped in. The case must go red.
        module_copy = tmp / "module-nodesc"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    description = _item_effects_text(\n'
               '        {"effects": (item.get("description") or "").strip(),\n'
               '         "spell_ref_texts": item.get("spell_ref_texts") or {},\n'
               '         "item_ref_texts": item.get("item_ref_texts") or {}})\n'
               "    if description:\n",
               '    description = _item_effects_text(\n'
               '        {"effects": (item.get("description") or "").strip(),\n'
               '         "spell_ref_texts": item.get("spell_ref_texts") or {},\n'
               '         "item_ref_texts": item.get("item_ref_texts") or {}})\n'
               "    if False:\n")
        code, output = _run_child(module_copy, fixture, "item-description")
        failures += expect_red("item-description canary", code, output,
                               "item-description")

        # 28e. Put the class back in the type slot: a blank subclass would print
        #      the item's class as if it were the type, which is the substitution
        #      this case exists to end. The case must go red.
        module_copy = tmp / "module-typetoken"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '        part for part in (item.get("slot"),\n'
               '                          item.get("subclass") or absence.TYPE_UNRECORDED)',
               '        part for part in (item.get("slot"),\n'
               '                          item.get("subclass") or item.get("item_class"))')
        code, output = _run_child(module_copy, fixture, "absence-contract")
        failures += expect_red("absence-subclass canary", code, output,
                               "absence-contract")

        # 29. Route /about somewhere else: the page would 404 with no database,
        #     which is the one promise the about row makes. The case must go red.
        module_copy = tmp / "module-about404"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py", 'if path == "/about":',
               'if path == "/about-typo":')
        code, output = _run_child(module_copy, fixture, "about-page")
        failures += expect_red("about-page canary", code, output, "about-page")

        # 30. Hard-code the portrait's stamp: the page would then state a fetch
        #     time the cache never recorded, which is the same invented age the
        #     card that added this case found in "refreshed hourly". The about
        #     case must go red on the re-stamped sidecar.
        module_copy = tmp / "module-aboutstamp"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               'f"fetched {fetched}" if fetched else "fetch time " + ABOUT_FETCH_UNKNOWN)',
               '"fetched 2020-01-01 00:00 UTC")')
        code, output = _run_child(module_copy, fixture, "about-page")
        failures += expect_red("about-page-stamp canary", code, output,
                               "about-page")

        # Plant a clock in the seed: the same page must stop being byte-identical
        # to itself, so comments-determinism goes red.
        module_copy = tmp / "module-commentclock"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "comments.py",
               '    return int.from_bytes(digest[:8], "big")',
               '    return int.from_bytes(digest[:8], "big")'
               ' + __import__("time").time_ns() % 7')
        code, output = _run_child(module_copy, fixture, "comments-determinism")
        failures += expect_red("comments-determinism canary", code, output,
                               "comments-determinism")

        # Let the fiction into the answer fragment: the tooltip must stop being
        # a document a comment can become a fact in, so isolation goes red.
        module_copy = tmp / "module-commentleak"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    return [_item_card(document["item"], compact=True,\n'
               '                       availability=_availability(document.get("sources")))]',
               '    return [{"kind": "notice", "text": "The Moonbrook Archive"},\n'
               '            _item_card(document["item"], compact=True,\n'
               '                       availability=_availability(document.get("sources")))]')
        code, output = _run_child(module_copy, fixture, "comments-isolation")
        failures += expect_red("comments-isolation canary", code, output,
                               "comments-isolation")

        # A commenter built from a real player's character. The provenance case
        # reads across modules, so this canary builds a tree shaped like the
        # repository instead of copying one directory, proves the clean copy is
        # green first (a copy that was red anyway would prove nothing), then puts
        # the characters database in a commenter module's code and requires the
        # case to name it.
        provenance = tmp / "repo-provenance"
        module_copy = provenance / "wow-site"
        shutil.copytree(module_dir, module_copy)
        producer = provenance / "wow-sync" / "router" / "scripts" / "avatars"
        producer.mkdir(parents=True)
        shutil.copy2(ROOT / "wow-sync" / "router" / "scripts" / "avatars" / "looks.py",
                     producer / "looks.py")
        recipes = provenance / "wow-sync" / "router" / "recipes"
        recipes.mkdir(parents=True)
        shutil.copy2(ROOT / "wow-sync" / "router" / "recipes"
                     / "character-avatars.md", recipes / "character-avatars.md")
        code, output = _run_child(module_copy, fixture, "commenter-provenance")
        if code != 0:
            print("FAIL commenter-provenance canary: the clean copy is already red")
            print((output or "").strip()[:600])
            failures += 1
        _plant(module_copy, "comments.py", "def _number(*parts):",
               'CHARACTERS = "wow-sync/databases/characters"\n\n\n'
               'def _number(*parts):')
        code, output = _run_child(module_copy, fixture, "commenter-provenance")
        failures += expect_red("commenter-provenance canary", code, output,
                               "commenter-provenance")

        # Edit one member of the committed roster: it is no longer the bytes
        # make_cast.py emits, so cast-bytes must go red naming the member.
        module_copy = tmp / "module-castbyte"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "data/comments/cast.json",
               '"gear": "levelling"', '"gear": "tier"     ')
        code, output = _run_child(module_copy, fixture, "cast-bytes")
        failures += expect_red("cast-bytes cast.json canary", code, output,
                               "cast-bytes")

        # Edit the fixture looks' own source block — a field make_cast.py never
        # embeds, so the roster check still passes and only looks.py --check can
        # see the edit. The looks are rebuilt from the fixture build, so the
        # plant goes into a copy of that fixture and the child is pointed at it.
        client_copy = tmp / "client-fixture-looksbyte"
        shutil.copytree(CLIENT_FIXTURE, client_copy)
        _plant(client_copy, "looks/character_looks.json",
               '"build": "1.60.1.71139"', '"build": "1.60.1.71140"')
        module_copy = tmp / "module-looksbyte"
        shutil.copytree(module_dir, module_copy)
        code, output = _run_child(module_copy, fixture, "cast-bytes",
                                  client_fixture=client_copy)
        failures += expect_red("cast-bytes looks canary", code, output,
                               "cast-bytes")

        # And the premise canary: a client-table CSV left tracked in the copy
        # must turn the case red. The copy is a checkout, so git answers.
        module_copy = tmp / "module-trackedtables"
        shutil.copytree(module_dir, module_copy)
        subprocess.run(["git", "-C", str(module_copy), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(module_copy), "-c", "user.name=chat-gate",
                        "-c", "user.email=chat-gate@example.invalid",
                        "commit", "-q", "--allow-empty", "-m", "base"], check=True)
        table = (Path(module_copy) / "wow-sync/databases/polestar/data/sources"
                 / "client-tables/1.60.1.71139/ItemSparse.csv")
        table.parent.mkdir(parents=True, exist_ok=True)
        table.write_text("ID,Display_lang\n1,Copper Cog\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(module_copy), "add", "--",
                        "wow-sync/databases/polestar/data/sources/client-tables"],
                       check=True)
        code, output = _run_child(module_copy, fixture, "cast-bytes")
        failures += expect_red("cast-bytes tracked-tables canary", code, output,
                               "cast-bytes")

        # Spell a fact wrong in one template: it would be filtered out of every
        # page in silence, so comment-vocabulary must go red naming the typo.
        module_copy = tmp / "module-vocabulary"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "data/comments/item.json",
               '"requires": ["name"]', '"requires": ["item-nam"]')
        code, output = _run_child(module_copy, fixture, "comment-vocabulary")
        failures += expect_red("comment-vocabulary canary", code, output,
                               "comment-vocabulary")

        # A template that needs nothing from the page would draw a voice on a
        # document the archive knows nothing about. One plant per authored kind,
        # so comments-silent must go red on the kind whose file was opened.
        for kind, anchor, template_id in (
                ("npc", '    {"id": "npc-poste",', "npc-silent-canary"),
                ("spell", '    {"id": "spell-page",', "spell-silent-canary"),
                ("set", '    {"id": "set-page",', "set-silent-canary")):
            module_copy = tmp / f"module-silent-{kind}"
            shutil.copytree(module_dir, module_copy)
            _plant(module_copy, f"data/comments/{kind}.json", anchor,
                   '{"id": "%s", "requires": [], "text": '
                   '"A page with no facts still gets a voice."},\n    %s'
                   % (template_id, anchor.strip()))
            code, output = _run_child(module_copy, fixture, "comments-silent")
            failures += expect_red(f"comments-silent {kind} canary", code,
                                   output, "comments-silent")

        # A guild-bank sentence with no world declaration: the container exists
        # in this server, so the binding rule is what must catch it. The old
        # sentence, put back, is the shape.
        module_copy = tmp / "module-worldguildbank"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "data/comments/item.json",
               '{"id": "alliance-trade",',
               '{"id": "world-guildbank", "requires": ["name"], "text": '
               '"Somebody left one of these in the guild bank."},\n    '
               '{"id": "alliance-trade",')
        code, output = _run_child(module_copy, fixture, "comments-world")
        failures += expect_red("comments-world canary", code, output,
                               "comments-world")

        # Stop reading the binding declaration: a BoP item becomes eligible for
        # the bank-alt sentence, so the sweep must name the item and the
        # container rather than trusting the file rules alone.
        module_copy = tmp / "module-worldtransfer"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "comments.py",
               '    allowed = entry.get("binds")',
               '    return True\n    allowed = entry.get("binds")')
        code, output = _run_child(module_copy, fixture, "comments-world")
        failures += expect_red("comments-world transfer canary", code, output,
                               "comments-world")

        # A template no fixture item can satisfy: well-declared, and dead. The
        # gate must name it, because a line nobody will ever read is a claim
        # nobody will ever check.
        module_copy = tmp / "module-worldunreachable"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "data/comments/item.json",
               '{"id": "alliance-trade",',
               '{"id": "world-unreachable", "requires": ["quest_name"], '
               '"binds": ["unbound"], "text": "Never fires on a fixture item."},\n'
               '    {"id": "alliance-trade",')
        code, output = _run_child(module_copy, fixture, "comments-world")
        failures += expect_red("comments-world reachable canary", code, output,
                               "comments-world")

        # A page whose origin cannot be pinned must carry no year. Widen the
        # Forever rule to every merge row: the seasonal id in the middle band
        # starts speaking from 2026, and comment-era must go red on the page
        # that should have said nothing.
        module_copy = tmp / "module-eraunpinned"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "comments.py",
               '        if source == "quests.json" and ident >= QUEST_FOREVER_MIN_ID:',
               '        if source == "quests.json":')
        code, output = _run_child(module_copy, fixture, "comment-era")
        failures += expect_red("comment-era unpinnable canary", code, output,
                               "comment-era")

        # A Forever-added page must speak from 2026. Stop the rule recognising
        # the custom quest range and the page loses its era line entirely.
        module_copy = tmp / "module-eraforever"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "comments.py",
               '        if source == "quests.json" and ident >= QUEST_FOREVER_MIN_ID:\n'
               '            return "forever"',
               '        if False:\n'
               '            return "forever"')
        code, output = _run_child(module_copy, fixture, "comment-era")
        failures += expect_red("comment-era forever canary", code, output,
                               "comment-era")

        # A client-era page must speak from its own window. Make the low-id
        # branch claim Forever and quest 1 renders 2026.
        module_copy = tmp / "module-eraclient"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "comments.py",
               '        if source == "wow_forever.db" or ident < QUEST_CLIENT_MAX_ID:\n'
               '            return "client"',
               '        if source == "wow_forever.db" or ident < QUEST_CLIENT_MAX_ID:\n'
               '            return "forever"')
        code, output = _run_child(module_copy, fixture, "comment-era")
        failures += expect_red("comment-era client canary", code, output,
                               "comment-era")

        # A template that spells a year: the loader must refuse it by name, so
        # "2007" cannot come back through a copy-paste. Located by structure,
        # never by the corpus's prose: pinning the literal made this canary die
        # when the comment work reworded the template, which proves nothing
        # about the gate.
        module_copy = tmp / "module-eraliteral"
        shutil.copytree(module_dir, module_copy)
        items_path = module_copy / "data" / "comments" / "item.json"
        doc = json.loads(items_path.read_text(encoding="utf-8"))
        doc["templates"][0]["text"] += " in 2007"
        items_path.write_text(json.dumps(doc), encoding="utf-8")
        code, output = _run_child(module_copy, fixture, "comment-era")
        failures += expect_red("comment-era literal canary", code, output,
                               "comment-era")
        if "era-literal" not in output:
            print("FAIL comment-era literal canary: the refusal does not name "
                  "era-literal")
            print((output or "").strip()[:600])
            failures += 1

        # Point the composer at the one-shot door: /chat with no script would
        # leave the column instead of answering in it, so chat-page goes red.
        module_copy = tmp / "module-chatform"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               'blocks.append(_ask_form("", placeholder="what next at 43", '
               'action="/chat"))',
               'blocks.append(_ask_form("", placeholder="what next at 43"))')
        code, output = _run_child(module_copy, fixture, "chat-page")
        failures += expect_red("chat-page canary", code, output, "chat-page")

        # Carry a finished turn forward: a second "43" would answer with the
        # first turn's level instead of asking, which is the slot smuggling the
        # turn boundary exists to prevent. chat-boundary must go red.
        module_copy = tmp / "module-chatreuse"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               "    result = _resume_ask(_turn_carry(previous), line, read_db)",
               "    result = _resume_ask(_turn_carry(previous), line, read_db)\n"
               "    if previous is not None and not result.matched:\n"
               "        result = ask.Result(\"matched\", previous.intent,\n"
               "                            dict(previous.slots), (), line)")
        code, output = _run_child(module_copy, fixture, "chat-boundary")
        failures += expect_red("chat-boundary canary", code, output,
                               "chat-boundary")

        # Keep only the newest line of a shared link: the conversation would
        # then arrive as one turn, so chat-share must go red.
        module_copy = tmp / "module-chattrim"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               "    for line in list(lines)[-CHAT_TURN_CAP:]:",
               "    for line in list(lines)[-1:]:")
        code, output = _run_child(module_copy, fixture, "chat-share")
        failures += expect_red("chat-share canary", code, output, "chat-share")

        # Load one asset from another host: the column would fetch from a third
        # party, so chat-media must go red.
        module_copy = tmp / "module-chatcdn"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py", '"scripts": ["/static/chat.js"]',
               '"scripts": ["https://cdn.example.com/chat.js"]')
        code, output = _run_child(module_copy, fixture, "chat-media")
        failures += expect_red("chat-media canary", code, output, "chat-media")

        # Stop naming the record's source: the footer would fall back to "no
        # record for this quest" while the prose is still drawn, so
        # quest-facts-source must go red.
        module_copy = tmp / "module-factssource"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               'if source.startswith("client/"):',
               'if source.startswith("client-nope/"):')
        code, output = _run_child(module_copy, fixture, "quest-facts-source")
        failures += expect_red("quest-facts-source canary", code, output,
                               "quest-facts-source")

        # The quest header draws the QuestSort word again: the place is the
        # thing under test, so the header half must go red.
        module_copy = tmp / "module-questzone-header"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py", 'core.get("place") or "",',
               'core.get("zone") or "",')
        code, output = _run_child(module_copy, fixture, "quest-zone-membership")
        failures += expect_red("quest-zone-header canary", code, output,
                               "quest-zone-membership")

        # The reward sentence draws the QuestSort word where the place belongs:
        # a non-zone under a place word, which is the membership half.
        module_copy = tmp / "module-questzone-column"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py", 'f"in {entry[\'place\']}"',
               'f"in {entry[\'zone\']}"')
        code, output = _run_child(module_copy, fixture, "quest-zone-membership")
        failures += expect_red("quest-zone-column canary", code, output,
                               "quest-zone-membership")
        # 31. Never believe the claim: every character would read as a public
        #     profile and the owned/claim branch would never draw. The case must
        #     go red, or "your character" is a branch nothing tests.
        module_copy = tmp / "module-noclaim"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "character.py",
               "    yours = possession.matches(install, claim)", "    yours = False")
        code, output = _run_child(module_copy, fixture, "character-possession")
        failures += expect_red("possession-claim canary", code, output,
                               "character-possession")

        # 32. Leak the id into a rendered line: the footer prints a capture
        #     source, so a document that carried the id there would put it on
        #     the page. possession-no-leak must go red.
        module_copy = tmp / "module-idleak"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "character.py",
               '        "armory_url": armory.get("source") or "",',
               '        "armory_url": install or armory.get("source") or "",')
        code, output = _run_child(module_copy, fixture, "possession-no-leak")
        failures += expect_red("possession-leak canary", code, output,
                               "possession-no-leak")

        # 32. Stop drawing one ledger section: /thanks must go red, because a
        #     page that quietly lost the design debts still looks complete.
        module_copy = tmp / "module-thanksections"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               "    for section_id in credits.SECTIONS:",
               "    for section_id in credits.SECTIONS[:2]:")
        code, output = _run_child(module_copy, fixture, "thanks-page")
        failures += expect_red("thanks-ledger canary", code, output, "thanks-page")

        # 33. Hardcode a name in the view instead of reading the projection: the
        #     page would then be a second copy of the ledger, so it must go red.
        module_copy = tmp / "module-thankstext"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '"rows": [{"name": row["name"], "href": row["href"],',
               '"rows": [{"name": "pfQuest", "href": "https://github.com/shagu/pfQuest",')
        code, output = _run_child(module_copy, fixture, "thanks-page")
        failures += expect_red("thanks-copy canary", code, output, "thanks-page")

        # 34. Draw no source line at all: every block would lose the tier it
        #     just showed, so source-chips must go red on the first missing chip.
        module_copy = tmp / "module-nochips"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    if schema_id != "item-tooltip":',
               '    if False and schema_id != "item-tooltip":')
        code, output = _run_child(module_copy, fixture, "source-chips")
        failures += expect_red("source-chips canary", code, output, "source-chips")

        # 35. Call the drop rate measured: the card would present the server
        #     table's number as a sample, so availability-badge must go red.
        module_copy = tmp / "module-measured"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               'f"drops · up to {rate} from "',
               'f"drops · measured at {rate} from "')
        code, output = _run_child(module_copy, fixture, "availability-badge")
        failures += expect_red("availability-badge canary", code, output,
                               "availability-badge")

        # 35b. Put the old falsehood back on the chip: zero rows would read as a
        #      claim about the world again, beside the page's own unverified
        #      notice. availability-honesty must go red naming the chip.
        module_copy = tmp / "module-availabilitylie"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "absence.py",
               'SOURCE_UNRECORDED = "source " + phrase("not_recorded")',
               'SOURCE_UNRECORDED = "no known source"')
        code, output = _run_child(module_copy, fixture, "availability-honesty")
        failures += expect_red("availability-honesty canary", code, output,
                               "availability-honesty")

        # 36. Hand-write one receipt script: the footer would name a file the
        #     two tables do not, so receipt-line must go red.
        module_copy = tmp / "module-receipthard"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '        "scripts": [{"path": path, "href": _github(path)}\n'
               '                    for path in page["entry_points"]],',
               '        "scripts": [{"path": "wow-site/typo.py",\n'
               '                     "href": _github("wow-site/typo.py")}],')
        code, output = _run_child(module_copy, fixture, "receipt-line")
        failures += expect_red("receipt-line canary", code, output, "receipt-line")

        module_copy = tmp / "module-prove-claim"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "receipts.py", 'elif claim != "how-made":',
               'elif False and claim != "how-made":')
        code, output = _run_child(module_copy, fixture, "prove-page")
        failures += expect_red("prove-page canary", code, output, "prove-page")

        # 36b. Hand-write a lore name into the committed projection: the footer
        #      would name a release the two sources do not, so release-line must
        #      go red rather than bless a stale projection. The name is read
        #      from the file, so a release bump renames what the canary plants;
        #      a literal here would blind the self-test the moment the tag moves.
        module_copy = tmp / "module-releasehand"
        shutil.copytree(module_dir, module_copy)
        projection = json.loads(
            (module_copy / "data" / "release.json").read_text(encoding="utf-8"))
        current_name = '"{}"'.format(projection["current"]["name"])
        _plant(module_copy, "data/release.json", current_name, '"Wrongname"')
        code, output = _run_child(module_copy, fixture, "release-line")
        failures += expect_red("release-line canary", code, output, "release-line")

        # Draw only the first row of every table: the page would still be a
        # timeline, and every row the card promised would be missing from the
        # static HTML. timeline-page must go red.
        module_copy = tmp / "module-timelinerows"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "render/html.py",
               '            for row in group["rows"]:',
               '            for row in group["rows"][:1]:')
        code, output = _run_child(module_copy, fixture, "timeline-page")
        failures += expect_red("timeline-page canary", code, output, "timeline-page")

        # Drop the break rule the /timeline note needs: the page still renders,
        # every row is still there, and the sha256 it prints can no longer fold
        # inside the column. timeline-token-wrap must go red naming the token,
        # not merely exit 1.
        module_copy = tmp / "module-tokenwrap"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "static/style.css",
               ".timeline__reason,\n.timeline__note {",
               ".timeline__reason,\n.timeline__note-unbroken {")
        code, output = _run_child(module_copy, fixture, "timeline-token-wrap")
        failures += expect_red("timeline-token-wrap canary", code, output,
                               "timeline-token-wrap")

        # Let the renderer default a missing count to zero: the page would say
        # "0 recipes in scope" for a document that never counted them, so
        # absence-phrases must go red on the first plausible number.
        module_copy = tmp / "module-zerocount"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               "        bits = [f\"recipes in scope: {_absent(index, 'scoped_recipes')}\"]",
               "        bits = [\"0 recipes in scope\"]")
        code, output = _run_child(module_copy, fixture, "absence-phrases")
        failures += expect_red("absence-phrases canary", code, output,
                               "absence-phrases")

        # Restore the two defects t_fca78319 found: one tooltip rule for epic
        # and legendary, and the theme token aliased to epic's purple. The case
        # must go red naming all three checks — the merged selector, the
        # duplicate hue and the aliased tokens — or one of them could be
        # deleted and the gate would stay green.
        module_copy = tmp / "module-qualitycolours"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "static/tooltip.css",
               ".wow-tooltip .q-epic { color: #bd7bff; }\n"
               ".wow-tooltip .q-legendary { color: #ff9d3a; }",
               ".wow-tooltip .q-epic,\n"
               ".wow-tooltip .q-legendary { color: #bd7bff; }")
        _plant(module_copy, "static/theme-2006.css",
               "  --legendary: #a8560f;", "  --legendary: #8f2bd6;")
        code, output = _run_child(module_copy, fixture, "quality-colours")
        failures += expect_red("quality-colours canary", code, output,
                               "quality-colours")
        for needle in ("selects epic and legendary at once",
                       "epic and legendary both paint #bd7bff",
                       "--legendary and --epic both resolve to #8f2bd6"):
            if needle not in output:
                failures += 1
                print(f"FAIL quality-colours canary: the case did not name "
                      f"{needle!r}")

        # Restore the two halves of the unrecorded-quality defect: the helper
        # borrowing tier 1, and a renderer growing its own class literal for a
        # cell. The case must go red naming the helper, the painted tooltip and
        # the stray literal, or one half could be deleted and stay green.
        module_copy = tmp / "module-qualitypaint"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    return QUALITY_CLASS.get(value, "")',
               '    return QUALITY_CLASS.get(value, "common")')
        _plant(module_copy, "render/html.py",
               "    classes = _quality_class(quality)",
               '    classes = _quality_class(quality) or "q-common"')
        code, output = _run_child(module_copy, fixture, "quality-paint")
        failures += expect_red("quality-paint canary", code, output,
                               "quality-paint")
        for needle in ("quality_class(None) is 'common'",
                       "tooltip paints q-common for quality=None",
                       "spells a quality class outside"):
            if needle not in output:
                failures += 1
                print(f"FAIL quality-paint canary: the case did not name "
                      f"{needle!r}")

        # A snapshot item marked shipped with no route: the page must not draw a
        # shipped item it cannot point at. The case has to go red naming that
        # item — an exit code alone would not prove the route rule fired.
        module_copy = tmp / "module-roadmaproute"
        shutil.copytree(module_dir, module_copy)
        snapshot_path = module_copy / "data" / "roadmap.json"
        snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
        snapshot["items"].append({"capability": ROADMAP_CANARY,
                                  "theme": "know-what-is-true",
                                  "state": "shipped", "route": None, "card": None})
        snapshot_path.write_text(
            json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8", newline="")
        code, output = _run_child(module_copy, fixture, "roadmap-page")
        failures += expect_red("roadmap-page canary", code, output, "roadmap-page")
        if ROADMAP_CANARY not in output:
            failures += 1
            print(f"FAIL roadmap-page canary: the case did not name "
                  f"{ROADMAP_CANARY!r}")

        # The method page's whole claim: a path it names is in the checkout.
        # Rename the precedence document in a copy of the content file and
        # how-page must go red, because the sentence would then point at nothing.
        module_copy = tmp / "module-howpath"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "content/how.toml",
               "field by field in docs/data-precedence.md",
               "field by field in docs/no-such-precedence.md")
        code, output = _run_child(module_copy, fixture, "how-page")
        failures += expect_red("how-path canary", code, output, "how-page")

        # A `not-yet` row the page stops drawing: gaps-page must go red, because
        # a gap list that quietly lost a row still reads as the whole list.
        module_copy = tmp / "module-gapsdrop"
        shutil.copytree(module_dir, module_copy)
        # The defect constructs its own fixture (done-means-verified): with zero
        # live `not-yet` rows, emptying the list is a no-op and the canary is a
        # green run over nothing, so plant a synthetic row in this copy's matrix
        # first. The page draws exactly the matrix's rows, so the live render
        # then carries it and the emptied one must go red.
        _plant(module_copy, "CAPABILITIES.md",
               "|---|---|---|---|---|---|\n",
               "|---|---|---|---|---|---|\n"
               "| a synthetic gap row the self-test plants and the copy "
               "deletes | wow-site | nothing answers this class; the row "
               "exists only for the self-test's planted defect | — | — | "
               "not-yet owned by t_gapsrow |\n")
        _plant(module_copy, "view.py",
               "        rows = not_yet_rows()\n",
               "        rows = not_yet_rows()[:0]\n")
        code, output = _run_child(module_copy, fixture, "gaps-page")
        failures += expect_red("gaps-row canary", code, output, "gaps-page")

        # A gap softened into a promise: gaps-page must go red. "Coming soon" is
        # the one sentence the page may not say, because nothing is coming that
        # a card does not build.
        module_copy = tmp / "module-gapspromise"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "content/gaps.toml",
               'closing = "A gap is closed by',
               'closing = "Coming soon. A gap is closed by')
        code, output = _run_child(module_copy, fixture, "gaps-page")
        failures += expect_red("gaps-promise canary", code, output, "gaps-page")

        # A page that names a shipped capability and still calls it unbuilt:
        # gaps-matrix-agreement must go red, because the prose and the row
        # would then disagree on the one word the page opens by promising.
        module_copy = tmp / "module-gapsstate"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "content/gaps.toml",
               "so the matrix records that page as shipped; the gap that "
               "remains is the grant, not the tree.",
               "but no surface reads it yet, so it is a not-yet row in the "
               "matrix.")
        code, output = _run_child(module_copy, fixture, "gaps-matrix-agreement")
        failures += expect_red("gaps-state canary", code, output,
                               "gaps-matrix-agreement")

        # A paragraph that names a capability's route without declaring the
        # row: the agreement case must go red, because silence about a name is
        # how the page's claim would quietly stop covering a sentence.
        module_copy = tmp / "module-gapsundeclared"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "content/gaps.toml",
               'capabilities = [\n  "talents-page",\n]\n', "")
        code, output = _run_child(module_copy, fixture, "gaps-matrix-agreement")
        failures += expect_red("gaps-undeclared canary", code, output,
                               "gaps-matrix-agreement")

        # The absence contract, one cell per canary, because the case's three
        # claims fail independently (t_c25d54d4).
        # A. The parent's `or 0` low end: the damage cell must go red saying it
        #    found a "0 - " range again.
        module_copy = tmp / "module-damagezero"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    if not low:\n        return f"{high} Damage"',
               '    if not low:\n        return f"{low or 0} - {high} Damage"')
        code, output = _run_child(module_copy, fixture, "absence-contract")
        failures += expect_red("absence-damage canary", code, output,
                               "absence-contract")

        # B. A drop's Type rendered empty again: the case must go red on the
        #    blank fact cell, not on the damage claim above.
        module_copy = tmp / "module-typenul"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '                _cell(absence.named(entry.get("extra"), '
               'absence.TYPE_UNRECORDED)),',
               '                _cell(entry.get("extra")),')
        code, output = _run_child(module_copy, fixture, "absence-contract")
        failures += expect_red("absence-type canary", code, output,
                               "absence-contract")

        # C. The reward's Effect rendered empty again: the case must go red on
        #    the phrase the page and the CLI are supposed to share.
        module_copy = tmp / "module-effectnul"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '                      _cell(absence.named(row.get("effect"),\n'
               '                                          absence.EFFECT_UNRECORDED))] '
               'for row in rewards],',
               '                      _cell(row.get("effect") or "")] '
               'for row in rewards],')
        code, output = _run_child(module_copy, fixture, "absence-contract")
        failures += expect_red("absence-effect canary", code, output,
                               "absence-contract")

        # The defect this gate exists for: a template the resolver cannot fill
        # printed as prose, `$o2` and all. A half-filled sentence is the same
        # bug with better manners, so the case must go red naming the page and
        # the token rather than merely exiting non-zero.
        module_copy = tmp / "module-rawtemplate"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '        if gaps:\n'
               '            # The description field exists on this page either way: rendered\n'
               '            # when every construct the template asks for is a row this page\n'
               '            # holds, and withheld by name when it is not — never a bare\n'
               '            # notice that leaves the field itself missing.\n'
               '            blocks.append({"kind": "prose", "title": "What it does",\n'
               '                           "text": "Template withheld. "\n'
               '                                   + _spell_template_notice(gaps)})',
               '        if gaps:\n'
               '            blocks.append({"kind": "prose", "title": "What it does",\n'
               '                           "text": description})')
        code, output = _run_child(module_copy, fixture, "client-markup-in-prose")
        failures += expect_red("client-markup canary", code, output,
                               "client-markup-in-prose")
        for needle in ("/spell/133", "$o"):
            if needle not in output:
                failures += 1
                print(f"FAIL client-markup canary: the case did not name "
                      f"{needle!r}")


        # A descriptor that reads a different key from the age notice: the
        # professions document carries its freshness at the top level, so the
        # old `as_of`/`snapshot.freshness` reader finds nothing and the chip
        # denies the stamp the notice on the same page just printed. This is
        # the regression the case exists for — a second reader, not a missing
        # field.
        module_copy = tmp / "module-secondreader"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               'def _auction_detail(document):\n'
               '    freshness = _auction_freshness(document)',
               'def _auction_detail(document):\n'
               '    freshness = document.get("as_of") or '
               '(document.get("snapshot") or {}).get("freshness") or {}')
        code, output = _run_child(module_copy, fixture, "provenance-agreement")
        failures += expect_red("provenance-agreement canary", code, output,
                               "provenance-agreement")

        # A chip that quotes a different stamp from the notice above it: the
        # page states one snapshot and the descriptor names another, which the
        # wording check alone would pass. This is the equality half of the
        # case, and it must go red on the quote, not on a denial.
        module_copy = tmp / "module-wrongstamp"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               'retrieved = freshness.get("retrieved_at") or ""',
               'retrieved = "20200101T000000Z"')
        code, output = _run_child(module_copy, fixture, "provenance-agreement")
        failures += expect_red("provenance-stamp canary", code, output,
                               "provenance-agreement")

        # Every chip dropped from an auction page. "No chip denies the stamp"
        # and "every chip agrees" both pass vacuously on a page that draws no
        # chip, and the footer receipt survives the drop while quoting the
        # stamp, so the per-route chip requirement is what catches this.
        module_copy = tmp / "module-auctionnochip"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    if schema_id != "item-tooltip":\n',
               '    if schema_id != "item-tooltip" and not schema_id.startswith("wow-auction-"):\n')
        code, output = _run_child(module_copy, fixture, "provenance-agreement")
        failures += expect_red("provenance-chip canary", code, output,
                               "provenance-agreement")
        if "repeats the snapshot stamp in a block chip" not in output:
            failures += 1
            print("FAIL provenance-chip canary: the case did not name the missing chip")
        # 12. Drop the plan schema from the map: /plan must stop rendering and
        # the case must go red. This is the "unmapped schema id" defect — the
        # page cannot fall back to a raw JSON dump or a generic block.
        module_copy = tmp / "module-noplanschema"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    "wow-auction-plan/1": auction_plan_page,\n', "")
        code, output = _run_child(module_copy, fixture, "plan-page")
        failures += expect_red("plan-schema canary", code, output, "plan-page")

        # 13. Put the engine's stderr on the page: the crash case must go red,
        # because the visitor would then be reading a traceback.
        module_copy = tmp / "module-leaktrace"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               '        notice or "The plan engine could not answer this request. Nothing is "\n'
               '                  "priced here rather than showing a stale or guessed plan.")',
               '        notice or ("The plan engine could not answer this request: " + detail))')
        code, output = _run_child(module_copy, fixture, "plan-crash")
        failures += expect_red("traceback canary", code, output, "plan-crash")

        # 14. Let the engine write its document file: the read-only case must go
        # red, because a request would then have a side effect.
        module_copy = tmp / "module-writesout"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               '        command.extend(["--out", os.devnull])',
               '        command.extend(["--out", os.path.join(os.getcwd(), "plan.json")])')
        code, output = _run_child(module_copy, fixture, "plan-readonly")
        failures += expect_red("plan-no-write canary", code, output, "plan-readonly")

        # 16. Drop the machine mode from the dispatch: every screen beyond the
        # plan must go red, because a text-mode engine answers something that
        # is not the screen's schema. The dispatch grew a `json_mode` switch
        # (#82), so the plant closes that branch instead of editing a literal
        # that no longer exists.
        module_copy = tmp / "module-nojson"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               '        command.append("--json")\n',
               '        pass\n')
        code, output = _run_child(module_copy, fixture, "flip-scan-page")
        failures += expect_red("screen-machine-mode canary", code, output,
                                "flip-scan-page")

        # 17. Print the export's null as the Python repr: the client section
        #     would read `<td>None</td>`, which is the exact string the audit
        #     found. absence-literal must go red naming the client shape.
        module_copy = tmp / "module-clientnone"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    if key not in row or row.get(key) is None:\n',
               '    if key not in row:\n')
        code, output = _run_child(module_copy, fixture, "absence-literal")
        failures += expect_red("client-none canary", code, output, "absence-literal")

        # 18. Coerce a missing flag to False again: a route with no startable
        #     bit would print "no", a claim about the game. absence-literal must
        #     go red naming the boolean shape, not merely exit non-zero.
        module_copy = tmp / "module-flagfalse"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    if absence.is_missing(value):\n'
               '        return _absent_cell(value)\n'
               '    if value is None:\n'
               '        return _absent_cell(absence.unnamed())\n'
               '    return _cell(true_text if value else false_text)',
               '    return _cell(true_text if value else false_text)')
        code, output = _run_child(module_copy, fixture, "absence-literal")
        failures += expect_red("flag-false canary", code, output, "absence-literal")
        if "a missing startable" not in output and "a missing zone_differs" not in output:
            failures += 1
            print("FAIL flag-false canary: the case did not name the boolean it "
                  "rendered as a claim")

        # 19. Unroute the box's suggestions: the route must go red by name, so a
        #     tree whose `/suggest` answers 404 cannot ship a script that draws
        #     nothing.
        module_copy = tmp / "module-nosuggest-route"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               '    if path == "/suggest":\n',
               '    if path == "/suggest-broken":\n')
        code, output = _run_child(module_copy, fixture, "search-suggest")
        failures += expect_red("suggest-route canary", code, output, "search-suggest")

        # 20. Keep every match in the "rest" tier: exact and prefix stop
        #     outranking a contains match, so the ranking assertion must go red.
        module_copy = tmp / "module-notier"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               "    if folded == wanted:\n        return 0\n",
               "    if folded == wanted:\n        return 2\n")
        code, output = _run_child(module_copy, fixture, "search-suggest")
        failures += expect_red("suggest-rank canary", code, output, "search-suggest")

        # 21. Offer an id the read model does not hold: the suggestion is a dead
        #     link, and the case must say so by name.
        module_copy = tmp / "module-ghostrow"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '                "id": entity_id,\n',
               '                "id": entity_id + 1000000,\n')
        code, output = _run_child(module_copy, fixture, "search-suggest")
        failures += expect_red("suggest-ghost canary", code, output, "search-suggest")

        # 21a. Strike the box's paint at both ends: the row stops carrying the
        #     tier class and the script stops wearing it. quality-paint must go
        #     red naming both halves, or one could be deleted and stay green.
        module_copy = tmp / "module-suggestpaint"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '                "class": quality_class(best.get("quality")),\n',
               '                "class": "",\n')
        _plant(module_copy, "static/suggest.js",
               '      if (typeof row.class === "string" && row.class !== "") {\n'
               '        name.classList.add("q-" + row.class);\n'
               '      }\n',
               '      /* the box no longer wears the tier */\n')
        code, output = _run_child(module_copy, fixture, "quality-paint")
        failures += expect_red("suggest-paint canary", code, output,
                               "quality-paint")
        for needle in ("the suggest box's row for quality=5 wears '', not "
                       "'legendary'",
                       "the suggest box's script does not wear"):
            if needle not in output:
                failures += 1
                print(f"FAIL suggest-paint canary: the case did not name "
                      f"{needle!r}")

        # 22. Age the artefact out: the page still renders perfectly, and the
        #     case must go red naming the age. A gate that cannot see a stale
        #     record would serve last week's numbers forever.
        module_copy = tmp / "module-pulsestale"
        shutil.copytree(module_dir, module_copy)
        pulse_path = module_copy / "data" / "loop.json"
        stale = json.loads(pulse_path.read_text(encoding="utf-8"))
        stale["generated_at"] = "2020-01-01T00:00:00Z"
        pulse_path.write_text(json.dumps(stale, indent=1), encoding="utf-8")
        code, output = _run_child(module_copy, fixture, "pulse-page")
        failures += expect_red("pulse-stale canary", code, output, "pulse-page")

        # 23. Give an unregistered wow-site module a top-level BINDINGS: the
        #     census must go red naming the unregistered-BINDINGS drift, or a
        #     capability could declare itself into the proof regime (or dodge
        #     the frozen registry) on a wow-site PR with no gate noticing.
        module_copy = tmp / "module-unregistered-bindings"
        shutil.copytree(module_dir, module_copy)
        view_path = module_copy / "view.py"
        # Appended, not prepended: a module-level assignment anywhere at top
        # level is the declaration, and prepending would break view.py's
        # `from __future__` and go red for the wrong reason.
        view_path.write_text(view_path.read_text(encoding="utf-8")
                             + "\nBINDINGS = {}\n", encoding="utf-8")
        code, output = _run_child(module_copy, fixture,
                                  "wow-site-capability-census")
        failures += expect_red("wow-site-capability-unregistered canary",
                               code, output, "wow-site-capability-census")
        if "unregistered-BINDINGS wow-site/view.py" not in output:
            print("FAIL wow-site-capability-unregistered canary: red without "
                  "naming the unregistered-BINDINGS drift")
            failures += 1

        # 24. Strip BINDINGS from the registered script: the census must go
        #     red naming the registered-but-gone/BINDINGS-less drift, or
        #     removing the declaration could quietly unregister a capability
        #     the frozen registry still demands proof for.
        module_copy = tmp / "module-registered-no-bindings"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "drop_heatmap.py", "BINDINGS = {",
               "NOT_BINDINGS = {")
        code, output = _run_child(module_copy, fixture,
                                  "wow-site-capability-census")
        failures += expect_red(
            "wow-site-capability-registered-missing canary", code, output,
            "wow-site-capability-census")
        if ("registered-but-gone/BINDINGS-less "
                "wow-site/drop_heatmap.py") not in output:
            print("FAIL wow-site-capability-registered-missing canary: red "
                  "without naming the registered-but-gone/BINDINGS-less drift")
            failures += 1

        # 25a. Draw the absence sentence over a cached render: the page would
        #      owe a visitor the model the cache holds and show the hole
        #      instead. `item-model` must go red.
        module_copy = tmp / "module-noitemmodel"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "view.py",
               '    if render.get("status") != "rendered":\n',
               '    if True:\n')
        code, output = _run_child(module_copy, fixture, "item-model")
        failures += expect_red("item-model canary", code, output, "item-model")

        # 25b. Stop asking the cache for the creature's render: the NPC page
        #      would carry no model block for a cached display. `npc-model`
        #      must go red.
        module_copy = tmp / "module-nonpcmodel"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               '    document["render"] = model_renders.npc_answer(npc_id)\n',
               '    document["render"] = None\n')
        code, output = _run_child(module_copy, fixture, "npc-model")
        failures += expect_red("npc-model canary", code, output, "npc-model")

        # 25. Blank the market view on one refused engine: the composed page's
        #     whole point is that a vendor-price refusal leaves the flip section
        #     drawn at 200. One refused section turning the page into a 409 is
        #     the old single-engine behaviour creeping back.
        module_copy = tmp / "module-market-blank"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "server.py",
               '    status = HTTPStatus.CONFLICT if refused == len(sections) '
               'else HTTPStatus.OK',
               '    status = HTTPStatus.CONFLICT if refused else HTTPStatus.OK')
        code, output = _run_child(module_copy, fixture, "vendor-watch-page")
        failures += expect_red("market-compose canary", code, output,
                               "vendor-watch-page")

        # 26. Blind the item-side flip merge: the flipped item page falls back
        #     to the knowledge base's rows and `flip-item` must go red on the
        #     server's percentage it no longer draws. The reader being able to
        #     answer is not enough; it has to be load-bearing.
        module_copy = tmp / "module-flip-reader"
        shutil.copytree(module_dir, module_copy)
        _plant(module_copy, "search.py",
               "    flip = _flip_item_entries(kb_conn, item_id, "
               "load_flip_index())\n",
               "    flip = []\n")
        code, output = _run_child(module_copy, fixture, "flip-item")
        failures += expect_red("flip-reader canary", code, output, "flip-item")

    # The declared list is the doc contract's count, so compare after every
    # plant has run. It sat before the plants above once, which silently made
    # them conditional on the comparison failing: they executed only when the
    # list was already wrong.
    if tuple(canaries) != CANARY_LABELS:
        print("FAIL self-test: planted canaries do not match CANARY_LABELS")
        print(f"  executed: {canaries}")
        print(f"  declared: {list(CANARY_LABELS)}")
        failures += 1

    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print(f"PASS self-test: every planted defect failed its case ({len(canaries)})")
    return 0


def _expect_red(label, code, output, case):
    if code == 0:
        print(f"FAIL {label}: exit 0, the gate did not catch it")
        print(output.strip()[:600])
        return 1
    if f"FAIL {case}" not in output:
        print(f"FAIL {label}: red for the wrong reason")
        print(output.strip()[:600])
        return 1
    print(f"PASS {label}: {case} went red")
    return 0


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test(args.module_dir, args.fixture, args.character_fixture)
    if args.bless:
        # A blessing is a developer step, never a runner's: CI has no person to
        # read the diff, so the path is refused by name before anything loads.
        if os.environ.get("CI"):
            print("bless-in-ci: a golden is blessed by a developer reading the "
                  "diff, never by a runner; CI runs --self-test and the plain "
                  "check and never this")
            return 2
        if args.write_golden:
            print("bless-usage: --bless and --write-golden are two different "
                  "commands; run one")
            return 2
        ctx = load_context(args.module_dir, args.fixture, args.character_fixture,
                           args.client_fixture)
        return _with_fixture_home(_bless_run, ctx, args.bless, args.confirm_diff)
    if args.write_golden:
        print("write-golden-retired: an unconditional dump is the trap a golden "
              "exists to catch; run --bless <case>, read the diff, then "
              "--bless <case> --confirm-diff <path>")
        return 2
    ctx = load_context(args.module_dir, args.fixture, args.character_fixture,
                       args.client_fixture)
    return _with_fixture_home(_gate_run, ctx, args)


def _bless_run(ctx, case, confirm_diff):
    """`bless_golden`, with the render's own refusal printed like a case."""
    try:
        return bless_golden(ctx, case, confirm_diff)
    except CaseFailure as failure:
        print(f"FAIL {failure.case}")
        print(f"  expected: {failure.expected}")
        print(f"  got:      {failure.got}")
        if failure.artifact:
            print(f"  artifact: {failure.artifact}")
        return 1


def _with_fixture_home(run, *args):
    """Run a pass against the fixture home, and the empty avatar cache.

    The item page asks `client_items.py` for the client's facts and the import
    reads the forever dump; both resolve those from `NOTTHOTT_HOME`, and this
    tree carries neither. So a pass that is not told otherwise runs against a
    home composed from the committed fixtures (`_fixture_home`) — the same
    export on a runner and on an operator's box. `--live` pops it for its one
    probe so the live read model is still the live one.

    The goldens are drawn cold too: a host that has rendered the cast holds
    PNGs in the default avatar cache (or in whatever NOTTHOTT_AVATARS names),
    and the frozen /item/<golden> page carries the class-coloured disc, not an
    <img>. `comments-isolation` still swaps in its own cache for the warm
    branch, then restores this empty one.
    """
    pinned_home = os.environ.get("NOTTHOTT_HOME")
    pinned_avatars = os.environ.get("NOTTHOTT_AVATARS")
    pinned_models = os.environ.get("NOTTHOTT_MODEL_RENDERS")
    root = tempfile.mkdtemp(prefix="chat-gates-home-")
    cold = tempfile.mkdtemp(prefix="chat-gates-cold-avatars-")
    # The model render cache is display material a host either has or has not;
    # a golden page that read the operator's own backfill would freeze that
    # host's state into the checkout. Every pass reads an empty cache unless a
    # case swaps in one it builds itself.
    cold_models = tempfile.mkdtemp(prefix="chat-gates-cold-models-")
    client_fixture = getattr(args[0], "client_fixture", None) if args else None
    os.environ["NOTTHOTT_HOME"] = str(_fixture_home(Path(root), client_fixture))
    os.environ["NOTTHOTT_AVATARS"] = cold
    os.environ["NOTTHOTT_MODEL_RENDERS"] = cold_models
    try:
        return run(*args)
    finally:
        for key, pinned in (("NOTTHOTT_HOME", pinned_home),
                            ("NOTTHOTT_AVATARS", pinned_avatars),
                            ("NOTTHOTT_MODEL_RENDERS", pinned_models)):
            if pinned is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = pinned
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(cold, ignore_errors=True)
        shutil.rmtree(cold_models, ignore_errors=True)


def _gate_run(ctx, args):
    failures = run_cases(ctx, args.only)
    if args.live:
        with _env(NOTTHOTT_HOME=None):
            live_probe(ctx)
    if failures:
        print(f"FAIL — {failures} case(s) failed")
        return 1
    fingerprint(ctx)
    print("PASS — all chat gates green")
    return 0


if __name__ == "__main__":
    sys.exit(main())
