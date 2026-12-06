#!/usr/bin/env python3
"""build_mockups.py — one body, three directions, six pages.

The seam this card proposes is a line, not a redraw: structure and chrome stay
2006, interaction and accessibility go modern. A comparison only means something
if the content under the chrome is identical, so the pages are generated from one
body and differ in exactly two things:

  * the direction's own stylesheet, inline in the head, which stands in for the
    two hand-written sheets (`style.css`, `theme-2006.css`) that a mockup may
    not load — the card allows three stylesheets and those two are not among
    them;
  * the wrappers that direction re-lays: `archive-2026` puts the body in
    Bootstrap's container/grid and its `.table` component, the other two do not.

Everything else — the words, the numbers, the markup order — is one string.

The mockup's avatar is the class-coloured disc, not the cached render: the
renders under `wow-sync/databases/comment-avatars/` are client-derived art and
are gitignored, so a page that linked them would be broken on a clean checkout.
`avatars.py` draws this disc itself when the cache is cold, so the mockup is
previewing a real state of the real page, not a stand-in invented for it.

Run: python3 lab/design/build_mockups.py
     python3 lab/design/build_mockups.py --check   (fail if a page is stale)
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MOCKUPS = HERE / "mockups"
# mockups/<direction>/<page>.html, so the tree root is four levels up.
ROOT = "../../../.."

DIRECTIONS = ("restored", "archive-2026", "cosplay")

# ------------------------------------------------------------------ the chrome

# Every value here comes from `style.css` and `theme-2006.css`; the literals
# those two sheets hardcode (`#efebe0` for the shell, `#e9e9e9` for the button
# face) are lifted onto the token that already carries the same colour, so the
# dark block in `tokens-modern.css` can reach them. That lift is the migration
# cost the README prices; the look in light mode is identical.
COMMON_CSS = """
* { box-sizing: border-box; }
html { background: var(--nt-paper); -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: var(--nt-paper);
  color: var(--nt-ink);
  font: var(--nt-type-base)/var(--nt-leading) var(--nt-font-sans);
}
img { max-width: 100%; height: auto; }
a { color: var(--nt-link); text-decoration: none; }
a:visited { color: var(--nt-link-visited); }
a:hover, a:focus { color: var(--nt-link-hover); text-decoration: underline; }
h1, h2, h3 { font-family: var(--nt-font-sans); line-height: 1.25; }
h1 { font-size: var(--nt-type-h1); margin: 0 0 3px; }
h2 {
  font-size: var(--nt-type-h2);
  margin: var(--nt-space-9) 0 var(--nt-space-3);
  padding-bottom: 3px;
  border-bottom: var(--nt-border) solid var(--nt-rule);
}
h3 { font-size: var(--nt-type-h3); margin: 0 0 2px; }
p { margin: 0 0 var(--nt-space-4); }
small { font-size: var(--nt-type-small); color: var(--nt-ink-muted); }
code, kbd, samp { font-family: var(--nt-font-mono); }

header.site {
  background: var(--nt-shell);
  border-bottom: var(--nt-border) solid var(--nt-rule);
  padding: 9px var(--nt-gutter);
  text-align: center;
}
.brand { display: inline-block; text-decoration: none; }
.wordmark {
  font: 700 var(--nt-type-wordmark)/1 var(--nt-font-sans);
  letter-spacing: .02em;
  color: var(--nt-wordmark);
}
.tagline {
  display: inline-block;
  margin-left: var(--nt-space-4);
  font-size: 10px;
  letter-spacing: .12em;
  text-transform: uppercase;
  color: var(--nt-ink-muted);
}
nav.site__nav {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: center;
  margin-top: var(--nt-space-2);
}
nav.site__nav .nav-link {
  padding: var(--nt-space-1) var(--nt-space-4);
  font-size: var(--nt-type-small);
  color: var(--nt-link);
  text-decoration: none;
}
nav.site__nav .nav-link:hover, nav.site__nav .nav-link:focus { text-decoration: underline; }

main.page {
  max-width: var(--nt-page);
  margin: 0 auto;
  padding: var(--nt-space-9) var(--nt-gutter) 48px;
}

footer.site {
  border-top: var(--nt-border) solid var(--nt-rule);
  background: var(--nt-shell);
  margin-top: var(--nt-space-10);
  padding: 12px var(--nt-gutter) 16px;
  font-size: var(--nt-type-small);
  color: var(--nt-ink-muted);
  text-align: center;
}
footer.site p { margin: 0 0 3px; }
footer.site a.source { color: var(--nt-link); }

.page-title { margin-bottom: 2px; }
.page-subhead { margin: 0 0 var(--nt-space-5); color: var(--nt-ink-muted); font-size: 12px; }

input, textarea, button, select { font: inherit; color: inherit; }
input[type="search"] {
  width: 100%;
  max-width: 100%;
  background: var(--nt-fill);
  border: var(--nt-border) solid var(--nt-control-border);
  border-radius: var(--nt-radius);
  padding: 3px 5px;
}
button[type="submit"] {
  background: var(--nt-band);
  border: var(--nt-border) solid var(--nt-control-border);
  border-radius: var(--nt-radius);
  padding: 3px 12px;
  cursor: pointer;
  white-space: nowrap;
  color: var(--nt-ink);
}
button[type="submit"]:hover { background: var(--nt-row-hover); }

form.search { display: flex; flex-wrap: wrap; gap: var(--nt-space-2); margin: var(--nt-space-5) 0 var(--nt-space-7); }
form.search input { flex: 1; min-width: 0; }

.notice {
  margin: 0 0 var(--nt-space-5);
  padding: 5px var(--nt-space-4);
  border: var(--nt-border) solid var(--nt-rule);
  border-left: var(--nt-accent) solid var(--nt-gold);
  background: var(--nt-panel);
}
.notice--link a { text-decoration: underline; }
.dim { color: var(--nt-ink-muted); font-size: var(--nt-type-small); }

.table-scroll { overflow-x: auto; margin: 0 0 var(--nt-space-6); }
table.results { width: 100%; border-collapse: collapse; margin: 0; font-size: var(--nt-type-table); }
table.results th, table.results td {
  border: var(--nt-border) solid var(--nt-cell);
  padding: var(--nt-cell-pad);
  text-align: left;
  vertical-align: top;
  overflow-wrap: break-word;
}
table.results th {
  background: var(--nt-band);
  font-size: var(--nt-type-th);
  font-weight: 700;
  letter-spacing: .05em;
  text-transform: uppercase;
  color: var(--nt-ink-th);
  white-space: nowrap;
}
table.results tbody tr:nth-child(even) td { background: var(--nt-zebra); }
table.results tbody tr:hover td { background: var(--nt-row-hover); }

p.provenance {
  margin: 0 0 var(--nt-space-3);
  font-size: var(--nt-type-small);
  color: var(--nt-ink-muted);
}
.provenance__source { color: var(--nt-link); }

/* the item card: tooltip.css owns this on the live page, and the mockup carries
   the same card at page size so the seam can be compared around it */
.wow-tooltip {
  width: min(360px, 100%);
  margin: 0 0 var(--nt-space-6);
  padding: var(--nt-space-3);
  background: #080e28;
  border: 1px solid #8a6d3b;
  border-radius: var(--nt-radius);
  color: #e6eafb;
  font-size: 12px;
  line-height: 1.4;
}
.wow-tooltip__name { font-size: 14px; font-weight: 700; }
.wow-tooltip__meta { color: #c8cde0; }
.wow-tooltip__damage { margin: 3px 0; }
.wow-tooltip__damage-value { color: #fff; }
.wow-tooltip__stats { margin: var(--nt-space-2) 0; padding-left: 18px; }
.wow-tooltip__effects { color: #d8dcf0; margin: var(--nt-space-2) 0; }
.wow-tooltip__source { color: #c8cde0; font-style: italic; }
.wow-tooltip__sell { color: #ffd100; }
.wow-tooltip__link { color: #7fb2e0; }
.wow-tooltip .dim { color: #a8aec4; }

.item-chip {
  display: inline-block;
  margin: 0;
  padding: 1px var(--nt-space-3);
  border: var(--nt-border) solid var(--nt-rule);
  border-radius: var(--nt-radius);
  background: var(--nt-panel);
  color: var(--nt-ink-muted);
  font-size: var(--nt-type-th);
  text-transform: uppercase;
  letter-spacing: .05em;
}

.comments {
  margin: var(--nt-space-11) 0 0;
  background: var(--nt-panel);
  border: var(--nt-border) solid var(--nt-rule);
  border-radius: var(--nt-radius);
  color: var(--nt-ink);
}
.comments__banner {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  align-items: baseline;
  padding: 5px var(--nt-space-5);
  background: var(--nt-band);
  border-bottom: var(--nt-border) solid var(--nt-rule);
}
.comments__name {
  font-size: var(--nt-type-small);
  font-weight: 700;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--nt-gold);
}
.comments__note, .comments__count { color: var(--nt-ink-muted); font-size: var(--nt-type-small); }
.comments__count { margin-left: auto; }
.comments__list { list-style: none; margin: 0; padding: 0; }
.comment {
  display: grid;
  grid-template-columns: 210px minmax(0, 1fr);
  gap: var(--nt-space-6);
  padding: var(--nt-space-4) var(--nt-space-5);
  border-bottom: var(--nt-border) solid var(--nt-hair);
}
.comment:last-child { border-bottom: 0; }
.comment__who { display: flex; gap: var(--nt-space-4); align-items: flex-start; min-width: 0; }
span.comment__avatar {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border: 1px solid rgba(0, 0, 0, .45);
  border-radius: var(--nt-radius);
}
span.comment__avatar b { font: 700 16px/1 var(--nt-font-sans); }
.comment__ident { display: flex; flex-direction: column; min-width: 0; }
.comment__author { color: var(--nt-link); font-weight: 700; }
.comment__meta { color: var(--nt-ink-muted); font-size: 10.5px; line-height: 1.35; }
.comment__body { position: relative; min-width: 0; }
.comment__rate {
  float: right;
  margin: 0 0 var(--nt-space-3) var(--nt-space-6);
  padding: 2px var(--nt-space-3);
  text-align: center;
  border: 1px solid color-mix(in srgb, var(--nt-good) 35%, var(--nt-panel));
  border-radius: var(--nt-radius);
  background: color-mix(in srgb, var(--nt-good) 12%, var(--nt-panel));
}
.comment__score { display: block; color: var(--nt-good); font-size: 14px; font-weight: 700; line-height: 1.2; }
.comment__label { font-size: 9px; letter-spacing: .08em; text-transform: uppercase; color: var(--nt-ink-muted); }
.comment__text { margin: 2px 0 var(--nt-space-3); }
.comment__meta--footer { color: var(--nt-ink-muted); }
.comment__action { color: var(--nt-ink-muted); }

.q-poor { color: var(--nt-q-poor); }
.q-common { color: var(--nt-q-common); }
.q-uncommon { color: var(--nt-q-uncommon); }
.q-rare { color: var(--nt-q-rare); }
.q-epic { color: var(--nt-q-epic); }
.q-legendary { color: var(--nt-q-legendary); }
.q-artifact { color: var(--nt-q-artifact); }
.q-heirloom { color: var(--nt-q-heirloom); }
a.item-link { color: inherit; }

/* the mockup's own label: which direction this is, stated on the page */
.mock-tag {
  display: block;
  margin: 0 0 var(--nt-space-6);
  padding: 4px var(--nt-space-4);
  border: var(--nt-border) dashed var(--nt-rule);
  border-radius: var(--nt-radius);
  color: var(--nt-ink-muted);
  font-size: var(--nt-type-small);
  letter-spacing: .04em;
}

@media (max-width: 640px) {
  body { font-size: var(--nt-type-mobile); }
  h1 { font-size: 17px; }
  table.results { font-size: 11px; }
  table.results th, table.results td { padding: var(--nt-cell-pad-mobile); }
  .comment { grid-template-columns: minmax(0, 1fr); gap: var(--nt-space-3); }
  .comments__count { margin-left: 0; }
  .comment__rate { float: none; display: inline-block; margin: 0 0 var(--nt-space-3); }
  .tagline { display: block; margin: 3px 0 0; }
}
"""

# The control: deliberately one notch too 2006. Bevels, a pixel-ish mono face,
# a gradient banner, square corners — every one of them a thing the era sheet
# left out on purpose or the brief forbids. It is here to be rejected on sight.
COSPLAY_CSS = """
:root {
  --nt-font-sans: "Courier New", Courier, monospace;
  --nt-type-base: 12px;
}
/* Square, everywhere. The layer's radius is a token it owns; a direction that
   declines it does so on its own elements rather than at the token, which is
   also the honest picture: a page that wants 2006 corners has to say so on
   every block it draws. */
header.site, h2, table.results th, table.results td, .comments,
span.comment__avatar, .comment__rate, button[type="submit"], input[type="search"],
.notice, .item-chip, .mock-tag, .pulse__cell, .wow-tooltip, .notice__close {
  border-radius: 0;
}
body { font-family: var(--nt-font-sans); }
header.site {
  background: linear-gradient(#2b3a67, #101a38 60%, #2b3a67);
  border-bottom: 3px double #8a6d3b;
  padding: 12px var(--nt-gutter);
}
.wordmark { color: #ffd100; text-shadow: 2px 2px 0 #000; letter-spacing: .08em; }
.tagline { color: #c9d3ee; letter-spacing: .18em; }
nav.site__nav .nav-link { color: #ffd100; text-decoration: underline; text-transform: uppercase; font-size: 10px; }
h1 { font-size: 18px; text-transform: uppercase; border-bottom: 3px double #8a6d3b; padding-bottom: 2px; }
h2 {
  background: #2b3a67;
  color: #ffd100;
  border: 2px outset #6f7fa8;
  padding: 2px 6px;
  text-transform: uppercase;
  letter-spacing: .06em;
}
table.results th, table.results td { border: 2px outset #b5ad99; }
table.results th { background: #2b3a67; color: #ffd100; }
table.results tbody tr:nth-child(even) td { background: #fffbd6; }
.comments { border: 3px double #8a6d3b; }
.comments__banner { background: #2b3a67; border-bottom: 2px outset #6f7fa8; }
.comments__name { color: #ffd100; }
span.comment__avatar { border: 2px outset #8a8a8a; }
button[type="submit"] { border: 2px outset #b5ad99; background: #e9e9e9; text-transform: uppercase; font-size: 10px; }
.notice { border: 2px inset #b5ad99; border-left: 4px solid #8a5a2b; }
.mock-tag { border-style: ridge; border-width: 3px; }
"""

# The middle direction: era banner and headings, body re-laid in Bootstrap's own
# container, grid and type scale, in the era's colours. Everything below the
# headings gets Bootstrap's 16px/1.5 body and 8px table padding; the banner,
# the wordmark and the heading rules stay exactly as they are today.
ARCHIVE_CSS = """
:root {
  --nt-type-base: 16px;
  --nt-leading: 1.5;
  --nt-type-h1: 20px;
  --nt-type-h2: 13px;
  --nt-type-table: 15px;
  --nt-cell-pad: 8px;
}
body { font-size: var(--nt-type-base); }
main.page { max-width: 1140px; padding-top: 28px; }
main.page .row { justify-content: center; }
h1 { font-size: 20px; }
h2 {
  font-size: 13px;
  letter-spacing: .04em;
  text-transform: uppercase;
  border-bottom: var(--nt-border) solid var(--nt-rule);
}
.page-subhead { font-size: 15px; }
table.results th { font-size: 11px; }
table.results td { font-size: 15px; }
.comment__text { font-size: 15px; }
.comment__meta { font-size: 12px; }
p.provenance { font-size: 12px; }
.mock-tag { border-style: solid; }
"""

DIRECTION_CSS = {
    "restored": "",
    "archive-2026": ARCHIVE_CSS,
    "cosplay": COSPLAY_CSS,
}

DIRECTION_LABEL = {
    "restored": ("restored", "era palette and chrome untouched; modern geometry and "
                              "affordances underneath. The recommended direction."),
    "archive-2026": ("archive-2026", "era banner and headings over a body re-laid in "
                                      "Bootstrap's grid and type scale, in the era's colour."),
    "cosplay": ("cosplay", "deliberately one notch too 2006: bevels, a pixel face, square "
                            "edges, a gradient banner. The control, to be rejected on sight."),
}

# ------------------------------------------------------------------ the bodies

CAST = (
    ("L", "#c79c6e", "Leda", "60 Human Warrior · Moonbrook",
     "Tuesday Is Raid Night · played since a free trial in 2006", 42,
     "The effect is the whole item. The rest is a handle for the effect.",
     "37 minutes ago"),
    ("A", "#fff569", "Ada", "60 Night Elf Rogue · Moonbrook",
     "Late Shift · played since a free trial in 2006", 33,
     "Binds when picked up, item level 80, and still the most argued-about loot call in the guild.",
     "4 hours ago"),
    ("S", "#c79c6e", "Sekki", "60 Troll Warrior · Moonbrook",
     "played since October 2004", 14,
     "Item level 80 is not the point. The point is that the raid leader says it is, and the raid leader decides who stands in the good spot.",
     "yesterday"),
)

PROVENANCE = (
    '<p class="provenance"><a class="provenance__source" href="/thanks">Knowledge base</a>'
    ' · knowledge base build 1.60.1.71139 · read model built 2026-12-05T18:03:37Z · '
    '<a class="provenance__order" href="#">precedence</a></p>'
)
PROVENANCE_CLIENT = (
    '<p class="provenance"><a class="provenance__source" href="/thanks">Game client</a>'
    ' · game client build 1.60.1.71139 · '
    '<a class="provenance__order" href="#">precedence</a></p>'
)
# The pulse page's source is the loop's receipt file, not a site database.
PULSE_PROV = (
    '<p class="provenance"><a class="provenance__source" href="#">Loop receipts</a>'
    ' · ~/.hermes/cron/output/torture/last-receipt.json · read 2026-12-05T22:34:12Z · '
    '<a class="provenance__order" href="#">schema loop-receipt/1</a></p>'
)


def comments() -> str:
    rows = []
    for initial, colour, name, who, since, score, text, when in CAST:
        rows.append(f"""
<li class="comment">
<div class="comment__who">
<span class="comment__avatar" style="background:{colour}"><b>{initial}</b></span>
<div class="comment__ident">
<span class="comment__author">{name}</span>
<span class="comment__meta">{who}</span>
<span class="comment__meta">{since}</span>
</div>
</div>
<div class="comment__body">
<div class="comment__rate"><span class="comment__score">+{score}</span><span class="comment__label">helpful</span></div>
<p class="comment__text">{text}</p>
<p class="comment__meta comment__meta--footer">{when} · <span class="comment__action">reply</span> · <span class="comment__action">report</span></p>
</div>
</li>""")
    return "".join(rows)


ITEM_BODY = """
<h1 class="page-title q-legendary">Thunderfury, Blessed Blade of the Windseeker</h1>
<p class="page-subhead">Legendary · One-Handed Sword</p>
<form class="search" action="/search" method="get" role="search">
<label class="visually-hidden" for="q">Search items, quests, NPCs, spells and sets</label>
<input id="q" type="search" name="q" value="" placeholder="Search items, quests, NPCs, spells and sets" minlength="3" autocomplete="off">
<button type="submit">Search</button>
</form>
<div class="wow-tooltip wow-tooltip--page" data-quality="Legendary">
<div class="wow-tooltip__name q-legendary">Thunderfury, Blessed Blade of the Windseeker</div>
<div class="wow-tooltip__meta">Legendary · Binds when picked up</div>
<div class="wow-tooltip__meta">Unique</div>
<div class="wow-tooltip__meta">One-Hand · One-Handed Sword</div>
<div class="wow-tooltip__meta">Item Level 80 · Requires Level 60</div>
<div class="wow-tooltip__damage"><span class="wow-tooltip__damage-value">82 - 153 Damage</span> <span>Speed 1.90</span> <span class="dim">(61.84 damage per second, approximate)</span></div>
<ul class="wow-tooltip__stats">
<li>+5 Agility</li>
<li>+8 Stamina</li>
<li>+8 Fire Resistance</li>
<li>+9 Nature Resistance</li>
</ul>
<p class="wow-tooltip__effects">Chance on hit: Blasts your enemy with lightning, dealing 300 Nature damage and then jumping to additional nearby enemies. Each jump reduces that victim's Nature resistance by 25. Affects 5 targets. Your primary target is also consumed by a cyclone, slowing its attack speed by 20% for 12 sec.</p>
<p class="wow-tooltip__source">Quest: Rise, Thunderfury! (lvl 60, Legendary, Both; from the item Dormant Wind Kissed Blade)</p>
<div class="wow-tooltip__sell">Sell Price: 25g 53s 55c</div>
<p class="item-chip" data-source="knowledge base">quest only</p>
<a class="wow-tooltip__link" href="https://www.wowhead.com/forever/item=19019" target="_blank" rel="noopener noreferrer">Wowhead</a>
</div>
{knowledge}
<section class="results-block">
<h2>From the game client (1.60.1.71139)</h2>
<div class="table-scroll">
<table class="results">
<thead><tr><th scope="col">Fact</th><th scope="col">Client</th></tr></thead>
<tbody>
<tr><td>Name</td><td>Thunderfury, Blessed Blade of the Windseeker</td></tr>
<tr><td>Quality</td><td>Legendary</td></tr>
<tr><td>Item level</td><td class="num">80</td></tr>
<tr><td>Vendor pays</td><td class="num">25g 53s 55c</td></tr>
<tr><td>Vendor charges</td><td class="num">127g 67s 77c</td></tr>
<tr><td>Icon</td><td class="num">file id 135349, drawn on the card above</td></tr>
</tbody></table>
</div>
</section>
{client}
<section class="prose">
<h2>Where it comes from</h2>
<p>Quest: Rise, Thunderfury! (lvl 60, Legendary, Both; from the item Dormant Wind Kissed Blade)</p>
</section>
{knowledge}
<section class="prose">
<h2>Rewarded by</h2>
<p>Rise, Thunderfury! rewards it, at level 60, Both, in Silithus, Legendary.</p>
</section>
{knowledge}
<section class="results-block">
<h2>Same model as (3)</h2>
<div class="table-scroll">
<table class="results">
<thead><tr><th scope="col">Item</th><th scope="col">Quality</th><th scope="col">Item level</th></tr></thead>
<tbody>
<tr><td><a href="/item/289294" class="q-legendary item-link">Thunderfury, Blessed Blade of the Windseeker</a></td><td>Legendary</td><td class="num">Item level 45</td></tr>
</tbody></table>
</div>
</section>
{client}
<p class="notice">Showing 1 of the 1 items with this model the knowledge base holds; the client names 3.</p>
{client}
<section class="comments" aria-labelledby="comments-title">
<div class="comments__banner">
<span class="comments__name" id="comments-title">The Moonbrook Archive</span>
<span class="comments__note">Simulated players from a realm that does not exist. Nothing below is data.</span>
<span class="comments__count">3 comments · page last updated 14 June 2007</span>
</div>
<ol class="comments__list">{comments}
</ol>
</section>
"""

PULSE_BODY = """
<h1 class="page-title">Pulse</h1>
<p class="page-subhead">The loop's own record. One honest grid, not a dashboard.</p>
<p class="notice notice--link notice--closable">Fixture data for a design comparison. The page itself is
<code>t_d719d13e</code>'s; the fields and their words are the receipt seam fixed in
<code>docs/qa/autonomy/WATCHDOG.md</code> §2 and §5.
<button type="button" class="notice__close" aria-label="Dismiss this notice">×</button></p>
<p class="pulse__line"><strong>last receipt</strong>
<span class="num">2026-12-05T22:34:09Z</span> · canary <strong>present</strong> ·
<span class="num">4</span>/<span class="num">63</span> answered</p>
<section class="results-block">
<h2>The four silences</h2>
<div class="pulse__grid">
<div class="pulse__cell" data-state="ok">
<span class="pulse__name">Scheduler</span>
<span class="pulse__value">ticking</span>
<span class="pulse__note">heartbeat <span class="num">41s</span> old</span>
</div>
<div class="pulse__cell" data-state="ok">
<span class="pulse__name">Worker</span>
<span class="pulse__value">ran</span>
<span class="pulse__note">finished <span class="num">17s</span> after it started</span>
</div>
<div class="pulse__cell" data-state="ok">
<span class="pulse__name">Detector</span>
<span class="pulse__value">sighted</span>
<span class="pulse__note"><span class="num">2</span>/<span class="num">2</span> canaries present</span>
</div>
<div class="pulse__cell" data-state="ok">
<span class="pulse__name">Channel</span>
<span class="pulse__value">delivered</span>
<span class="pulse__note">last send <span class="num">6h</span> ago</span>
</div>
</div>
</section>
{client}
<section class="results-block">
<h2>Last receipts</h2>
<div class="table-scroll">
<table class="results">
<thead><tr><th scope="col">Run at</th><th scope="col">Finished</th><th scope="col">Attempted</th><th scope="col">Outcomes</th><th scope="col">Canary</th><th scope="col">Exit</th></tr></thead>
<tbody>
<tr><td class="num">2026-12-05T22:33:52Z</td><td class="num">22:34:09Z</td><td class="num">63/63</td><td class="num">58 refused · 4 answered · 1 searched</td><td>present</td><td class="num">0</td></tr>
<tr><td class="num">2026-12-05T21:33:49Z</td><td class="num">21:34:06Z</td><td class="num">63/63</td><td class="num">58 refused · 4 answered · 1 searched</td><td>present</td><td class="num">0</td></tr>
<tr><td class="num">2026-12-05T20:33:51Z</td><td class="num">20:34:08Z</td><td class="num">63/63</td><td class="num">59 refused · 4 answered</td><td>present</td><td class="num">0</td></tr>
<tr><td class="num">2026-12-05T19:33:47Z</td><td class="num">19:34:04Z</td><td class="num">62/63</td><td class="num">58 refused · 4 answered</td><td>present</td><td class="num">0</td></tr>
<tr><td class="num">2026-12-05T18:33:50Z</td><td class="num">—</td><td class="num">0/63</td><td class="num">nothing read</td><td>absent</td><td class="num">3</td></tr>
</tbody></table>
</div>
</section>
{knowledge}
<section class="results-block">
<h2>What this cannot see</h2>
<p class="dim">A dead host, a dead network, a dead bot account and a
<code>hermes send</code> that lies all defeat the watchdog. The external check —
a second machine polling a heartbeat — is out of scope and named, not pretended
covered.</p>
</section>
"""

# The pulse page's grid is the one custom component this card adds a preview for.
PULSE_CSS = """
.pulse__line { margin: 0 0 var(--nt-space-5); font-size: 14px; }
.pulse__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: var(--nt-space-4);
  margin: 0 0 var(--nt-space-6);
}
.pulse__cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--nt-space-4) var(--nt-space-5);
  border: var(--nt-border) solid var(--nt-rule);
  border-radius: var(--nt-radius);
  background: var(--nt-panel);
}
.pulse__cell[data-state="alarm"] { border-left: var(--nt-accent) solid var(--nt-bad); }
.pulse__name {
  font-size: var(--nt-type-th);
  letter-spacing: .08em;
  text-transform: uppercase;
  color: var(--nt-ink-muted);
}
.pulse__value { font-size: 18px; font-weight: 700; color: var(--nt-good); }
.pulse__cell[data-state="alarm"] .pulse__value { color: var(--nt-bad); }
.pulse__note { font-size: var(--nt-type-small); color: var(--nt-ink-muted); }
.notice--closable { position: relative; padding-right: 52px; }
.notice__close {
  position: absolute;
  top: 2px;
  right: 2px;
  width: var(--nt-hit);
  height: var(--nt-hit);
  padding: 0;
  border: var(--nt-border) solid transparent;
  border-radius: var(--nt-radius);
  background: transparent;
  color: var(--nt-ink-muted);
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
}
.notice__close:hover { background: var(--nt-row-hover); color: var(--nt-ink); }
"""


def shell(direction: str, title: str, body: str, extra_css: str = "") -> str:
    """The one page frame every direction and both surfaces share."""
    label, blurb = DIRECTION_LABEL[direction]
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} — Notthott ({label} mockup)</title>
<!-- This page loads exactly three stylesheets, and opens from disk with no
     server: the vendored framework, the era tokens, and the proposed modern
     layer. The two hand-written sheets it deliberately does not load are
     reproduced in the inline block below, and it sits where those two sit on a
     real page — after `tokens.css` and before the modern layer. That order is
     the proposal: the era sheet keeps its chrome, and the layer wins the few
     properties the era sheet stops declaring. -->
<link rel="stylesheet" href="{ROOT}/vendor/bootstrap/bootstrap.min.css">
<link rel="stylesheet" href="{ROOT}/wow-site/static/tokens.css">
<style>{COMMON_CSS}{PULSE_CSS}{DIRECTION_CSS[direction]}{extra_css}</style>
<link rel="stylesheet" href="../../tokens-modern.css">
</head>
<body>
<header class="site">
<a class="brand" href="#"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft: Forever Database</span></a>
<nav class="site__nav" aria-label="site">
<a class="visually-hidden-focusable" href="#main">Skip to content</a>
<a class="nav-link" href="#">Ask</a>
<a class="nav-link" href="#">Search</a>
<a class="nav-link" href="#">Pulse</a>
<a class="nav-link" href="#">Roadmap</a>
</nav>
</header>
<main class="page" id="main" tabindex="-1">
<p class="mock-tag">Mockup · {label} · {blurb}</p>
{body}
</main>
<footer class="site">
<p class="receipt">Mockup for the era/modern seam card. Static HTML, no server, no script.</p>
<p>Read model: 32,011 items · 6,142 quests · 10,118 NPCs</p>
<p>Data from the WoW Forever database. Not affiliated with Blizzard Entertainment.</p>
<p><a class="source" href="https://github.com/damnithermes/notthott">Source, issues and suggestions: github.com/damnithermes/notthott</a></p>
</footer>
</body>
</html>
"""


def item_page(direction: str) -> str:
    body = ITEM_BODY.format(knowledge=PROVENANCE, client=PROVENANCE_CLIENT,
                            comments=comments())
    if direction == "archive-2026":
        body = ('<div class="container-fluid"><div class="row"><div class="col-lg-9 col-xl-8">'
                + body + "</div></div></div>")
    return shell(direction, "Thunderfury, Blessed Blade of the Windseeker", body)


def pulse_page(direction: str) -> str:
    body = PULSE_BODY.format(client="", knowledge=PULSE_PROV)
    if direction == "archive-2026":
        body = ('<div class="container-fluid"><div class="row"><div class="col-lg-9 col-xl-8">'
                + body + "</div></div></div>")
    return shell(direction, "Pulse", body)


PAGES = {
    "item-19019.html": item_page,
    "pulse.html": pulse_page,
}


def render() -> dict[Path, str]:
    out = {}
    for direction in DIRECTIONS:
        for name, builder in PAGES.items():
            out[MOCKUPS / direction / name] = builder(direction)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build the seam mockups.")
    parser.add_argument("--check", action="store_true",
                        help="exit 1 if a checked-in page differs from the build")
    args = parser.parse_args(argv)
    stale = []
    for path, text in render().items():
        if args.check:
            current = path.read_text(encoding="utf-8") if path.exists() else ""
            if current != text:
                stale.append(str(path.relative_to(HERE)))
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
        print(f"wrote {path.relative_to(HERE)}")
    if args.check:
        if stale:
            print("STALE: " + ", ".join(stale))
            return 1
        print("PASS — all six mockups match the generator")
    return 0


if __name__ == "__main__":
    sys.exit(main())
