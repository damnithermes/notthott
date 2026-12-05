#!/usr/bin/env python3
"""Render the framework-decision mockup, twice.

    python3 build.py

Emits `item-2006.html` (hand-rolled theme, the recommendation) and
`item-2006-pico.html` (the same theme over Pico 2, the comparison). Both are
byte-stable: no clock, no random, no database read. The item facts are copied
from the live `/item/19019` render; the comments and the chat history are
mockup content, labelled as such on the page.

The item icon is referenced as `/icon/<fdid>.png` — the route wow-chat serves it
on. Serve this directory with a `/icon` mapping when taking screenshots; opening
the file directly shows the alt text instead.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent
ITEM_CARD = """<div class="wow-tooltip wow-tooltip--page" data-quality="Legendary">
<div class="wow-tooltip__icon">
<img src="/icon/135349.png" alt="Thunderfury icon" width="64" height="64" loading="lazy" decoding="async">
</div>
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
<p class="wow-tooltip__effects">Chance on hit: Blasts your enemy with lightning, dealing 300 Nature damage and then jumping to additional nearby enemies. Each jump reduces that victim&#x27;s Nature resistance by 25. Affects 5 targets. Your primary target is also consumed by a cyclone, slowing its attack speed by 20% for 12 sec.</p>
<div class="wow-tooltip__sell">Sell Price: 25g 53s 55c</div>
</div>"""

HOVER_CARD = """<div class="tooltip-layer" role="tooltip">
<div class="wow-tooltip__name q-legendary">Thunderfury, Blessed Blade of the Windseeker</div>
<div class="wow-tooltip__meta">Legendary · Binds when picked up</div>
<div class="wow-tooltip__meta">One-Hand · One-Handed Sword</div>
<div class="wow-tooltip__meta">Item Level 80 · Requires Level 60</div>
<div class="wow-tooltip__damage"><span class="wow-tooltip__damage-value">82 - 153 Damage</span> <span>Speed 1.90</span></div>
<ul class="wow-tooltip__stats">
<li>+5 Agility</li>
<li>+8 Stamina</li>
<li>+8 Fire Resistance</li>
<li>+9 Nature Resistance</li>
</ul>
<p class="wow-tooltip__effects">Chance on hit: Blasts your enemy with lightning for 300 Nature damage.</p>
<div class="wow-tooltip__sell">Sell Price: 25g 53s 55c</div>
<a class="wow-tooltip__link" href="#">Wowhead</a>
</div>"""

COMMENTS = """<section class="comments">
<h2>The Moonbrook Archive <span class="count">18 comments</span></h2>
<p class="archive-note">Simulated players from a realm that does not exist. Ratings and avatars stand in for the comment block every page will carry.</p>
<article class="comment">
  <header>
    <span class="avatar avatar--warrior" aria-hidden="true">G</span>
    <div class="comment-who"><a href="#">Grimmar</a><small>60 Warrior · Bloodhoof</small></div>
    <span class="rating">+18</span>
  </header>
  <p>Bindings dropped on my 3rd Garr kill. My guild still hates me. Ask me anything.</p>
  <footer>2 hours ago · <a href="#">Reply</a> · <a href="#">Report</a></footer>
</article>
<article class="comment">
  <header>
    <span class="avatar avatar--priest" aria-hidden="true">A</span>
    <div class="comment-who"><a href="#">Alenya</a><small>58 Priest · Bloodhoof</small></div>
    <span class="rating">+41</span>
  </header>
  <p>To the six people whispering me about the Vessel of Rebirth: read the page. It is literally the third paragraph. The <a href="#">Vessel of Rebirth</a> line sits right above the drop table.</p>
  <footer>yesterday · <a href="#">Reply</a> · <a href="#">Report</a></footer>
</article>
<article class="comment">
  <header>
    <span class="avatar avatar--rogue" aria-hidden="true">T</span>
    <div class="comment-who"><a href="#">Thokk</a><small>60 Rogue · Bloodhoof</small></div>
    <span class="rating">+7</span>
  </header>
  <p>&ldquo;chance on hit&rdquo;, &ldquo;5 targets&rdquo;, &ldquo;slows attack speed&rdquo; &mdash; and yet it spends most of the raid proccing on the one mob that is already dead.</p>
  <footer>3 days ago · <a href="#">Reply</a> · <a href="#">Report</a></footer>
</article>
</section>"""

CHAT = """<aside class="chat" aria-label="Ask Notthott">
<h2>Ask Notthott</h2>
<ol class="chat-log">
  <li class="msg msg--user"><p>What&rsquo;s the fastest 40&ndash;50 on Horde?</p></li>
  <li class="msg msg--answer">
    <div class="doc">
      <h3>40&ndash;50, Horde, no dungeon runs</h3>
      <p class="doc-sub">Five zones, 112 quests, priced from the installed 1.60.1.71139 client.</p>
      <div class="metrics"><span><b>112</b>quests</span><span><b>6.4 h</b>projected</span><span><b>340g</b>vendor loot</span></div>
      <table class="results">
        <thead><tr><th>Zone</th><th>Band</th><th>Quests</th><th>Hours</th></tr></thead>
        <tbody>
          <tr><td>Stranglethorn Vale</td><td>40&ndash;45</td><td>38</td><td>2.1</td></tr>
          <tr><td>Tanaris</td><td>44&ndash;48</td><td>31</td><td>1.8</td></tr>
          <tr><td>Feralas</td><td>45&ndash;49</td><td>22</td><td>1.4</td></tr>
        </tbody>
      </table>
      <p class="doc-foot"><a href="#">Open the full plan</a> · source: quest cache, 2026-12-04</p>
    </div>
  </li>
  <li class="msg msg--user"><p>and with 200g?</p></li>
  <li class="msg msg--answer"><div class="doc"><p>Same route. 200g buys the 40&ndash;44 flight points only; the Tanaris leg still walks. <a href="#">Show the budget line</a>.</p></div></li>
</ol>
<form class="composer" action="/ask" method="post">
  <label for="ask-q">Your question</label>
  <textarea id="ask-q" name="q" rows="2" placeholder="Ask about items, quests, prices or leveling"></textarea>
  <div class="composer-actions"><button type="submit">Ask</button><small>Deterministic answers.<br>No model in the loop.</small></div>
</form>
<p class="history-note"><a href="#">23 earlier questions</a> in this session</p>
</aside>"""

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Thunderfury, Blessed Blade of the Windseeker — Notthott</title>
__HEAD__
</head>
<body>
<header class="site">
<a class="brand" href="/"><span class="wordmark">NOTTHOTT</span><span class="tagline">World of Warcraft Database</span></a>
</header>
<div class="layout">
<main class="page">
<h1 class="page-title q-legendary">Thunderfury, Blessed Blade of the Windseeker</h1>
<p class="page-subhead">Legendary · One-Handed Sword</p>
<form class="search" action="/search" method="get" role="search">
<input type="search" name="q" value="" placeholder="Search items, quests and NPCs" aria-label="Search items, quests and NPCs" minlength="3" autocomplete="off">
<button type="submit">Search</button>
</form>
__ITEM__
<div class="hover-demo hover-demo--static">
<p>Drops from <a class="item-link" data-item-id="19019" href="/item/19019">Thunderfury, Blessed Blade of the Windseeker</a> in Molten Core. Hover any item link for this card.</p>
__HOVER__
</div>
<section class="results-block">
<h2>From the game client (1.60.1.71139)</h2>
<table class="results">
<thead><tr><th>Fact</th><th>Client</th></tr></thead>
<tbody>
<tr><td>Name</td><td>Thunderfury, Blessed Blade of the Windseeker</td></tr>
<tr><td>Quality</td><td>Legendary</td></tr>
<tr><td>Item level</td><td>80</td></tr>
<tr><td>Vendor pays</td><td>25g 53s 55c</td></tr>
<tr><td>Vendor charges</td><td>127g 67s 77c</td></tr>
<tr><td>Icon</td><td>file id 135349, drawn on the card above</td></tr>
</tbody>
</table>
</section>
<section class="prose">
<h2>Where it comes from</h2>
<p>Quest: Rise, Thunderfury! (lvl 60, Legendary, Both; from the item Dormant Wind Kissed Blade)</p>
<figure class="zone-map">
<div class="zone-map__frame">zone map slot &mdash; client tiles arrive with the artwork card</div>
<figcaption>Molten Core, Blackrock Mountain. The map box is part of the surface now; the tiles are not.</figcaption>
</figure>
</section>
<section class="results-block">
<h2>Rewarded by (1)</h2>
<table class="results">
<thead><tr><th>Quest</th><th>Level</th><th>Faction</th><th>Zone</th></tr></thead>
<tbody>
<tr><td>Rise, Thunderfury!</td><td>60</td><td>Both</td><td>Legendary</td></tr>
</tbody>
</table>
</section>
<section class="results-block auction">
<h2>Black Lotus &mdash; last 10 sightings</h2>
<div class="table-scroll">
<table class="results">
<thead><tr><th>Item</th><th>Level</th><th>Bid</th><th>Buyout</th><th>House</th><th>Seen</th></tr></thead>
<tbody>
<tr><td>Black Lotus</td><td>60</td><td>42g 00s</td><td>48g 50s</td><td>Alliance</td><td>12 min ago</td></tr>
<tr><td>Black Lotus</td><td>60</td><td>44g 10s</td><td>49g 00s</td><td>Horde</td><td>31 min ago</td></tr>
<tr><td>Arcanite Bar</td><td>55</td><td>18g 20s</td><td>21g 00s</td><td>Alliance</td><td>44 min ago</td></tr>
<tr><td>Arcanite Bar</td><td>55</td><td>19g 00s</td><td>22g 10s</td><td>Alliance</td><td>1 hr ago</td></tr>
<tr><td>Mooncloth</td><td>50</td><td>11g 40s</td><td>13g 00s</td><td>Horde</td><td>1 hr ago</td></tr>
<tr><td>Righteous Orb</td><td>60</td><td>9g 10s</td><td>10g 50s</td><td>Alliance</td><td>2 hr ago</td></tr>
<tr><td>Righteous Orb</td><td>60</td><td>9g 80s</td><td>11g 00s</td><td>Horde</td><td>2 hr ago</td></tr>
<tr><td>Large Brilliant Shard</td><td>55</td><td>3g 40s</td><td>4g 00s</td><td>Alliance</td><td>3 hr ago</td></tr>
<tr><td>Large Brilliant Shard</td><td>55</td><td>3g 55s</td><td>4g 10s</td><td>Horde</td><td>3 hr ago</td></tr>
<tr><td>Felcloth</td><td>50</td><td>2g 10s</td><td>2g 60s</td><td>Alliance</td><td>4 hr ago</td></tr>
</tbody>
</table>
</div>
</section>
</main>
__CHAT__
__COMMENTS__
</div>
<footer class="site">
<p>Read model: 32,011 items · 6,142 quests · 10,118 NPCs</p>
<p>Data from the WoW Forever database. Not affiliated with Blizzard Entertainment.</p>
</footer>
</body>
</html>
"""

HAND = '<link rel="stylesheet" href="theme-2006.css">'
PICO_HEAD = ('<link rel="stylesheet" href="pico-2.1.1.min.css">\n'
             '<link rel="stylesheet" href="theme-2006.css">\n'
             '<link rel="stylesheet" href="pico-bridge.css">')

def render(head):
    return (PAGE
            .replace("__HEAD__", head)
            .replace("__ITEM__", ITEM_CARD)
            .replace("__HOVER__", HOVER_CARD)
            .replace("__CHAT__", CHAT)
            .replace("__COMMENTS__", COMMENTS))


(HERE / "item-2006.html").write_text(render(HAND))
(HERE / "item-2006-pico.html").write_text(render(PICO_HEAD))

# Pico's comparison copy is pinned in this directory, with its MIT licence text.
# Nothing is fetched at build time.
assert (HERE / "pico-2.1.1.min.css").is_file(), "pico-2.1.1.min.css is missing"
print("wrote item-2006.html, item-2006-pico.html")
