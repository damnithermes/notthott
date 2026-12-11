"""Blocks -> HTML. The only renderer that exists today.

Every block kind has one renderer and an unknown kind raises: a page that dumps
raw JSON is the failure mode this seam prevents. The same blocks feed the
item-page fragment endpoint, so the tooltip and the big card cannot drift.
"""
from __future__ import annotations

from html import escape

import absence
import ask
import view


def _esc(text):
    return escape("" if text is None else str(text), quote=True)


def _quality_class(quality):
    """`q-<tier>`, or "" when the tier is not recorded — never a neighbour.

    The one place the site spells a quality class. `_quality_class(None)` is
    empty because an unrecorded tier has no class to wear; concatenating
    unconditionally would emit a bare `q-`, which is a class no sheet paints.
    """
    tier = view.quality_class(quality)
    return f"q-{tier}" if tier else ""


def _cell(cell):
    absent = cell.get("absent")
    if absent is not None:
        # A builder's absence wrapper, looked up by the sentence its surface
        # judged (or the fallback phrase for its reason). The words are owned by
        # `absence.py`, never by this renderer, and the source rides in the title
        # so a reviewer can see which index has no record.
        source = absence.source_of(absent)
        attrs = f' title="source: {_esc(source)}"' if source else ""
        return (f'<span class="absent"{attrs}>{_esc(absence.sentence_of(absent))}'
                "</span>")
    text = _esc(cell.get("text"))
    quality = cell.get("quality")
    classes = _quality_class(quality)
    href = cell.get("href")
    item_id = cell.get("item_id")
    if href:
        attrs = f' href="{_esc(href)}"'
        if item_id is not None:
            attrs += f' data-item-id="{int(item_id)}"'
        if classes:
            attrs += f' class="{classes} item-link"'
        else:
            attrs += ' class="item-link"'
        return f"<a{attrs}>{text}</a>"
    if classes:
        return f'<span class="{classes}">{text}</span>'
    return text


def _about(block, out):
    """The about page: a framed armory portrait and the operator's own words.

    One block rather than a generic grid: the frame, the nameplate and the
    portrait's fade are one composition, and splitting them into prose and image
    blocks would let a page draw the frame without the thing it frames.
    """
    out.append('<section class="about">')
    out.append('<div class="about__left">')
    out.append('<figure class="about__frame">')
    portrait = block.get("portrait")
    if portrait:
        src = _esc(portrait.get("src"))
        alt = _esc(portrait.get("alt") or "")
        attrs = [f'src="{src}"', f'alt="{alt}"']
        if portrait.get("width"):
            width = int(portrait["width"])
            attrs.append(f'width="{width}"')
        if portrait.get("height"):
            height = int(portrait["height"])
            attrs.append(f'height="{height}"')
        attrs.append('loading="eager"')
        attrs.append('decoding="async"')
        out.append('<div class="about__art">')
        out.append('<img class="about__render" ' + " ".join(attrs) + ">")
        out.append("</div>")
    else:
        out.append('<div class="about__art about__art--missing">')
        out.append(f'<p>{_esc(block.get("render_note"))}</p>')
        out.append("</div>")
    out.append('<figcaption class="about__plate">')
    out.append(_esc(block.get("nameplate")))
    if block.get("nameplate_detail"):
        out.append(f'<span>{_esc(block["nameplate_detail"])}</span>')
    out.append("</figcaption>")
    out.append("</figure>")
    if block.get("sync"):
        out.append(f'<p class="about__sync">{_esc(block["sync"])}</p>')
    out.append("</div>")
    out.append('<div class="about__copy">')
    if block.get("kicker"):
        out.append(f'<p class="about__kicker">{_esc(block["kicker"])}</p>')
    if block.get("headline"):
        out.append(f'<h1 class="about__headline">{_esc(block["headline"])}</h1>')
    out.append('<div class="about__prose">')
    for text in block.get("paragraphs") or []:
        out.append(f"<p>{_esc(text)}</p>")
    out.append("</div>")
    out.append('<p class="about__sig">')
    out.append(_esc(block.get("signature")))
    for link in block.get("links") or []:
        out.append(' · <a href="' + _esc(link.get("href")) + '" rel="noopener noreferrer">'
                   + _esc(link.get("text")) + "</a>")
    out.append("</p>")
    out.append("</div>")
    out.append("</section>")


def _page(block, out):
    heading = block.get("heading")
    subhead = block.get("subhead")
    if not heading:
        return
    quality = block.get("quality")
    classes = "page-title"
    tier = _quality_class(quality)
    if tier:
        classes += " " + tier
    out.append(f'<h1 class="{classes}">{_esc(heading)}</h1>')
    if subhead:
        out.append(f'<p class="page-subhead">{_esc(subhead)}</p>')


def _field_id(block):
    """A form-stable id from the route, including the conversation composer.

    No counter and no random suffix: `/ask` is `ask-q` on every render, which
    is what makes a `<label for>` deterministic and the page byte-comparable.
    """
    stem = "".join(ch if ch.isalnum() else "-"
                   for ch in str(block.get("action") or "")).strip("-")
    return f"{stem or 'page'}-{block.get('name')}"


def _search(block, out):
    """One labelled form, drawn in the shell or as a conversation composer."""
    label = block.get("label")
    field_id = block.get("id") or _field_id(block)
    role = ' role="search"' if block.get("landmark", True) else ""
    out.append('<form class="search" action="' + _esc(block["action"]) + '" method="get"' + role + '>')
    # A carried turn: the reply page hands the intent it asked about forward as
    # a hidden field, so the next line completes it instead of starting over.
    for field in block.get("hidden") or []:
        out.append(f'<input type="hidden" name="{_esc(field.get("name"))}" '
                   f'value="{_esc(field.get("value"))}">')
    if label:
        label_class = block.get("label_class") or "field-label"
        out.append(f'<label class="{_esc(label_class)}" for="{_esc(field_id)}">{_esc(label)}</label>')
    parts = [
        'type="search"',
        f'name="{_esc(block["name"])}"',
        f'value="{_esc(block.get("value"))}"',
        f'placeholder="{_esc(block.get("placeholder"))}"',
    ]
    if label:
        parts.append(f'id="{_esc(field_id)}"')
    else:
        parts.append(f'aria-label="{_esc(block.get("placeholder"))}"')
    parts.append(f'minlength="{int(block.get("minlength", 3))}"')
    if block.get("maxlength"):
        parts.append(f'maxlength="{int(block["maxlength"])}"')
    parts.append('autocomplete="off"')
    out.append("<input " + " ".join(parts) + ">")
    if not block.get("field_only"):
        out.append(f'<button type="submit">{_esc(block.get("submit") or "Search")}</button>')
    out.append("</form>")


def _figure(block, out):
    """One drawn model beside the facts it belongs to.

    `width`/`height` are the intrinsic size, so the space is reserved before the
    bytes arrive and the fact table does not jump. The caption is the
    attribution the `client` origin class requires: the build the art was drawn
    from and the page that names its terms. A figure with no caption is still
    drawn — the element is the render, not the credit.
    """
    out.append('<figure class="model-render">')
    out.append(f'<img src="{_esc(block.get("src"))}" alt="{_esc(block.get("alt"))}" '
               f'width="{int(block.get("width") or 256)}" '
               f'height="{int(block.get("height") or 256)}" '
               'loading="lazy" decoding="async">')
    if block.get("caption"):
        out.append(f'<figcaption>{_esc(block["caption"])}</figcaption>')
    out.append("</figure>")


def _map(block, out):
    """One zone survey chart, with this creature's pins laid over it.

    The image is the cached chart `wow-site/map_render.py` drew from the spawn
    rows; the pins are the same document's points, placed by percentage so the
    overlay rides whatever size the image renders at. Both the alt text and the
    caption say it is our chart of the data, not the in-game map — the caption
    is the attribution the `client` origin class requires, and the words are
    the page's own promise that no traced map art is behind the pixels.
    """
    out.append('<figure class="map-frame">')
    if block.get("heading"):
        out.append(f'<h3 class="map-frame__heading">{_esc(block["heading"])}</h3>')
    out.append(f'<div class="map-frame__canvas">')
    out.append(f'<img src="{_esc(block.get("src"))}" alt="{_esc(block.get("alt"))}" '
               f'width="{int(block.get("width") or 256)}" '
               f'height="{int(block.get("height") or 256)}" '
               'loading="lazy" decoding="async">')
    for pin in block.get("pins") or []:
        out.append(f'<span class="map-frame__pin" '
                   f'style="left:{float(pin["left"]):.1f}%;'
                   f'top:{float(pin["top"]):.1f}%">'
                   f'<span class="visually-hidden">'
                   f'{_esc(pin.get("label"))}</span></span>')
    out.append('</div>')
    if block.get("caption"):
        out.append(f'<figcaption>{_esc(block["caption"])}</figcaption>')
    out.append("</figure>")


def _notice(block, out):
    """A plain line, or a line that is a link to the page that answers it.

    `href` is optional so an existing notice keeps its bytes; where it is
    present the sentence is the link, which is how the search page offers the
    menu a visitor can type into rather than only producing it on a miss.
    """
    text = _esc(block.get("text"))
    href = block.get("href")
    if href:
        out.append(f'<p class="notice notice--link"><a href="{_esc(href)}">{text}</a></p>')
    else:
        out.append(f'<p class="notice">{text}</p>')


def _kinds(block, out):
    """The search page's kind filter: one link per kind, and every kind.

    A navigation landmark rather than a table: the links narrow the same query,
    so the current kind is marked `aria-current` and the rest remain reachable.
    """
    out.append('<p class="kinds">')
    if block.get("label"):
        out.append('<span class="kinds__label">' + _esc(block["label"]) + ':</span> ')
    parts = []
    for link in block.get("links") or []:
        attrs = f' href="{_esc(link.get("href"))}"'
        if link.get("active"):
            attrs += ' class="kinds__active" aria-current="true"'
        parts.append(f'<a{attrs}>{_esc(link.get("text"))}</a>')
    out.append(" · ".join(parts))
    out.append("</p>")


def _prose(block, out):
    out.append('<section class="prose">')
    if block.get("title"):
        out.append(f'<h2>{_esc(block["title"])}</h2>')
    out.append(f'<p>{_esc(block.get("text"))}</p>')
    # A command or a path the prose just told the visitor to use. It is a block
    # of its own so it is selectable and stays unwrapped rather than being
    # quoted inside a sentence a phone will reflow.
    if block.get("code"):
        out.append(f'<pre class="command"><code>{_esc(block["code"])}</code></pre>')
    out.append("</section>")


def _steps(block, out):
    """A procedure: numbered by the document order, never by a counter.

    The number is CSS, so the block stays renderer-neutral: a terminal renderer
    can print `1.` from the list index and the page gets the same order. A step
    carries its own command and its own caveat, because the caveat belongs to
    the step it can break.
    """
    out.append('<section class="prose">')
    if block.get("title"):
        out.append(f'<h2>{_esc(block["title"])}</h2>')
    out.append('<ol class="steps">')
    for item in block.get("items") or []:
        out.append("<li>")
        out.append(f'<p class="step">{_esc(item.get("text"))}</p>')
        if item.get("code"):
            out.append(f'<pre class="command"><code>{_esc(item["code"])}</code></pre>')
        if item.get("detail"):
            out.append(f'<p class="step-detail">{_esc(item["detail"])}</p>')
        out.append("</li>")
    out.append("</ol>")
    out.append("</section>")


def _stats_proof(block, out):
    """The `/stats` figures as a JSON data island, not executable script.

    `view.stats_page` projects this island from the very rows the tables draw,
    so each figure's `?figure=` link resolves to a result that returns its
    own count instead of a 50-capped name search. The gate parses the island
    and holds every figure to its own raw-SQL recompute. It carries no
    `src`, so the shell loads nothing for it and a visitor reads it as data.
    """
    out.append('<script type="application/json" id="stats-proof">')
    out.append(block.get("json") or "{}")
    out.append("</script>")


def _section(block, out):
    out.append('<section class="results-block">')
    out.append(f'<h2>{_esc(block.get("title"))}</h2>')
    columns = block.get("columns") or []
    # Dense tables are the point of the site; on a phone they scroll in their
    # own box instead of pushing the page sideways.
    out.append('<div class="table-scroll">')
    out.append('<table class="results">')
    out.append("<thead><tr>" + "".join(f"<th>{_esc(c)}</th>" for c in columns) + "</tr></thead>")
    out.append("<tbody>")
    for row in block.get("rows") or []:
        out.append("<tr>" + "".join(f"<td>{_cell(cell)}</td>" for cell in row) + "</tr>")
    out.append("</tbody></table>")
    out.append("</div>")
    out.append("</section>")


def _tooltip_icon(block, out):
    """The client's icon beside the card's name, or the named placeholder.

    Only the item page carries an icon answer. A hover tooltip is drawn from the
    knowledge base's document and has no such answer, so it renders no icon
    element at all and its bytes do not change.
    """
    icon = block.get("icon")
    if not icon:
        return
    fdid = icon.get("fdid")
    if fdid is not None:
        out.append('<div class="wow-tooltip__icon">')
        out.append(f'<img src="/icon/{int(fdid)}.png" alt="" width="64" height="64" '
                   'loading="lazy" decoding="async">')
        out.append("</div>")
        return
    label = absence.phrase("not_recorded")
    out.append('<div class="wow-tooltip__icon wow-tooltip__icon--none">')
    out.append(f"<span>{_esc(label)}</span>")
    out.append("</div>")


def _item_tooltip(block, out):
    classes = "wow-tooltip" if block.get("compact") else "wow-tooltip wow-tooltip--page"
    quality = _quality_class(block.get("quality"))
    out.append(f'<div class="{classes}" data-quality="{_esc(block.get("quality_name"))}">')
    _tooltip_icon(block, out)
    name_classes = "wow-tooltip__name"
    if quality:
        name_classes += " " + quality
    out.append(f'<div class="{name_classes}">{_esc(block.get("name"))}</div>')
    for line in block.get("meta") or []:
        out.append(f'<div class="wow-tooltip__meta">{_esc(line)}</div>')
    damage = block.get("damage")
    speed = block.get("speed")
    dps = block.get("dps")
    if damage or speed or dps:
        parts = []
        if damage:
            parts.append(f'<span class="wow-tooltip__damage-value">{_esc(damage)}</span>')
        if speed:
            parts.append(f"<span>{_esc(speed)}</span>")
        if dps:
            parts.append(f'<span class="dim">{_esc(dps)}</span>')
        out.append('<div class="wow-tooltip__damage">' + "".join(parts) + "</div>")
    if block.get("damage_note"):
        # Beside the damage line, in both card modes: the note is part of
        # the line's claim, not a client section a tooltip never draws.
        out.append('<div class="wow-tooltip__damage-note">'
                   + _esc(block["damage_note"]) + "</div>")
    stats = block.get("stats") or []
    if stats:
        out.append('<ul class="wow-tooltip__stats">')
        for stat in stats:
            out.append(f"<li>{_esc(stat)}</li>")
        out.append("</ul>")
    if block.get("effects"):
        out.append(f'<p class="wow-tooltip__effects">{_esc(block["effects"])}</p>')
    if block.get("source"):
        out.append(f'<p class="wow-tooltip__source">{_esc(block["source"])}</p>')
    if block.get("sell"):
        out.append(f'<div class="wow-tooltip__sell">Sell Price: {_esc(block["sell"])}</div>')
    availability = block.get("availability")
    if availability:
        # The chip answers "where can I get this?" before the click. The source
        # note travels in `data-source`, and a drop rate carries a title that
        # says whose number it is: the server loot table's, not a measurement.
        source = availability.get("source") or ""
        attrs = f' data-source="{_esc(source)}"'
        if availability.get("chance"):
            attrs += (f' title="The drop rate is the {_esc(source)}\'s number, '
                      'not a measured sample."')
        out.append(f'<p class="item-chip"{attrs}>{_esc(availability.get("text"))}</p>')
    if block.get("wowhead"):
        out.append(
            f'<a class="wow-tooltip__link" href="{_esc(block["wowhead"])}" '
            'target="_blank" rel="noopener noreferrer">Wowhead</a>'
        )
    out.append("</div>")


def _comments(block, out):
    """The Moonbrook Archive: fiction, labelled at the block, drawn last.

    Nothing here is an answer. The banner names the realm as simulation before a
    visitor reads a single comment, and the date is the block's own fixed anchor
    rather than the clock. `reply` and `report` are labels, not links: the site
    stores no visitor content, so there is nowhere for them to go.

    The treatment is the owner's house style: plain, dense, beige, 13px
    Verdana — a 2007 thread, not a card list. The avatar is the cached 3D render
    when the host holds one, and the class-coloured disc when the render cache
    is cold. Neither is committed art.
    """
    count = block.get("count") or 0
    noun = "comment" if count == 1 else "comments"
    out.append('<section class="comments" data-non-data="fictional-simulation" '
               'aria-labelledby="comments-title">')
    out.append('<div class="comments__banner">')
    out.append(f'<span class="comments__name" id="comments-title">{_esc(block.get("title"))}</span>')
    out.append(f'<span class="comments__note">{_esc(block.get("fiction"))}</span>')
    out.append(f'<span class="comments__count">{int(count)} {noun}'
               + (f' · page last updated {_esc(block["anchor"])}' if block.get("anchor") else "")
               + "</span>")
    out.append("</div>")
    out.append('<ol class="comments__list">')
    for entry in block.get("items") or []:
        out.append('<li class="comment">')
        out.append('<div class="comment__who">')
        if entry.get("avatar"):
            srcset = ""
            if entry.get("avatar2x"):
                srcset = (f' srcset="{_esc(entry["avatar"])} 1x,'
                          f' {_esc(entry["avatar2x"])} 2x"')
            out.append(f'<img class="comment__avatar" src="{_esc(entry["avatar"])}"{srcset}'
                       ' width="44" height="44" alt="">')
        else:
            colour = entry.get("colour")
            if colour:
                out.append(
                    f'<span class="comment__avatar" style="background:{_esc(colour)};'
                    f'color:{_esc(entry.get("ink"))}"><b>{_esc(entry.get("initial"))}</b></span>')
            else:
                # No class colour is recorded. The CSS grey disc would read as a
                # real class colour, so the plain variant names the absence
                # instead of painting one.
                out.append(
                    '<span class="comment__avatar comment__avatar--plain" '
                    'title="' + _esc(absence.CLASS_COLOUR_UNRECORDED)
                    + '"><b>' + f'{_esc(entry.get("initial"))}' + '</b></span>')
        out.append('<div class="comment__ident">')
        out.append(f'<span class="comment__author">{_esc(entry.get("name"))}</span>')
        out.append('<span class="comment__meta">'
                   + _esc(f'{entry.get("level")} {entry.get("race")} {entry.get("class")}'
                          f' · {entry.get("realm")}') + "</span>")
        extra = " · ".join(part for part in (
            entry.get("guild"),
            f'played since {entry["played_since"]}' if entry.get("played_since") else "",
        ) if part)
        if extra:
            out.append(f'<span class="comment__meta comment__meta--dim">{_esc(extra)}</span>')
        out.append("</div>")
        out.append("</div>")
        out.append('<div class="comment__body">')
        out.append('<div class="comment__rate">'
                   f'<span class="comment__score">+{int(entry.get("score"))}</span>'
                   '<span class="comment__label">helpful</span></div>')
        out.append(f'<p class="comment__text">{_esc(entry.get("body"))}</p>')
        out.append('<p class="comment__meta comment__meta--footer">'
                   + _esc(entry.get("age"))
                   + ' · <span class="comment__action">reply</span>'
                   ' · <span class="comment__action">report</span></p>')
        out.append("</div>")
        out.append("</li>")
    out.append("</ol>")
    out.append("</section>")


def _upload_form(block, out):
    out.append('<form class="upload" action="' + _esc(block.get("action")) +
               '" method="post" enctype="multipart/form-data">')
    out.append('<label for="dump-file">' + _esc(block.get("label")) + "</label>")
    out.append('<input id="dump-file" type="file" name="' + _esc(block.get("name")) +
               '" accept="' + _esc(block.get("accept")) + '" required>')
    out.append('<button type="submit">' + _esc(block.get("submit")) + "</button>")
    out.append("</form>")


def _refusal(block, out):
    # `data-section` names the route a composed page's refusal answers, so a
    # monitor reading one route is not handed the other section's sentence.
    section = block.get("section")
    scope = (' data-section="' + _esc(section) + '"') if section else ""
    out.append('<div class="refusal" data-refusal="' + _esc(block.get("code")) + '"' + scope + '>')
    out.append('<p class="notice">' + _esc(block.get("text")) + '</p>')
    if block.get("detail"):
        out.append('<p class="dim">Reader detail: ' + _esc(block.get("detail")) + '</p>')
    out.append("</div>")


def _answer(blocks, out):
    """The answer document's blocks, drawn inside a turn.

    The answer's own `page` block is its title, so it is drawn as the turn's
    heading rather than a second `<h1>` in the column; every other block is the
    one renderer's, unchanged. A nested block kind that has no renderer still
    raises, because `_render_block` is the only way a block becomes HTML.
    """
    for block in blocks:
        if block.get("kind") == "page":
            heading = block.get("heading")
            if not heading:
                continue
            classes = "turn__title"
            tier = _quality_class(block.get("quality"))
            if tier:
                classes += " " + tier
            out.append(f'<h3 class="{classes}">{_esc(heading)}</h3>')
            if block.get("subhead"):
                out.append(f'<p class="turn__subhead">{_esc(block["subhead"])}</p>')
            continue
        out.append(_render_block(block))


def _turn(block, out):
    """One turn: the line a visitor typed, then the document it resolved to."""
    line = block.get("line") or ""
    out.append('<section class="turn" data-line="' + _esc(line) + '">')
    out.append('<p class="turn__question"><span class="turn__who">You asked</span> '
               f'<q>{_esc(line)}</q></p>')
    out.append('<div class="turn__answer">')
    _answer(block.get("blocks") or [], out)
    out.append("</div>")
    out.append("</section>")


def _chat(block, out):
    """The conversation column: turns, then the one box the page feeds.

    The column is a live region, so a turn a script appends is announced once
    and the turns already on the page are not re-read. The cap is data, not a
    promise of this renderer: the server trims the history it is given and the
    script trims the history it keeps, and the number travels so neither has to
    know the other's.

    Clearing the column destroys something a visitor cannot get back, so it asks
    first — in a native `<dialog>`. The platform supplies the whole behaviour
    (`showModal()` traps focus and inerts the page, Esc closes, `::backdrop` is
    styled from a token, focus returns to the trigger). No modal JS, no
    polyfill: 5.3.3 has no dialog component and its modal needs a bundle this
    page does not ship. The form is `method="dialog"`, so the buttons close it
    themselves and the script only reads `returnValue`.
    """
    turns = block.get("turns") or []
    cap = int(block.get("cap") or 20)
    out.append(f'<section class="chat" data-chat data-cap="{cap}">')
    out.append('<div class="chat__head">')
    out.append('<h2 class="chat__title">The conversation</h2>')
    out.append('<p class="chat__note">Every turn is the page its line names. '
               'Nothing here is fetched from another site.</p>')
    out.append('<button type="button" class="chat__clear" data-chat-clear hidden>'
               + _esc(block.get("clear") or "Clear history") + '</button>')
    out.append('</div>')
    out.append('<dialog class="chat__clear-dialog" id="chat-clear-dialog" '
               'data-chat-confirm aria-labelledby="chat-clear-title">')
    out.append('<h2 class="chat__clear-title" id="chat-clear-title">'
               'Clear this conversation?</h2>')
    out.append('<p class="chat__clear-note">Every question in this column is kept '
               'in this browser and nowhere else. Clearing removes them from this '
               'browser; a link you sent keeps its own copy.</p>')
    out.append('<form method="dialog" class="chat__clear-actions">')
    out.append('<button class="chat__keep" value="keep" autofocus>Keep it</button>')
    out.append('<button class="chat__confirm" value="clear">Clear the history</button>')
    out.append('</form>')
    out.append('</dialog>')
    out.append('<div class="chat__column" role="log" aria-live="polite" '
               'aria-relevant="additions" data-chat-column>')
    for turn in turns:
        _turn(turn, out)
    out.append('</div>')
    out.append('<p class="chat__empty" data-chat-empty'
               + (" hidden" if turns else "") + ">" + _esc(block.get("empty"))
               + '</p>')
    out.append('</section>')


def _provenance(prov):
    """One block's source line: the tier, its stamps, and the way to check it."""
    parts = []
    label = prov.get("label")
    if label:
        if prov.get("credits"):
            parts.append('<a class="provenance__source" href="'
                         + _esc(prov["credits"]) + '">' + _esc(label) + "</a>")
        else:
            parts.append(_esc(label))
    if prov.get("detail"):
        parts.append(_esc(prov["detail"]))
    if prov.get("precedence"):
        parts.append('<a class="provenance__order" href="'
                     + _esc(prov["precedence"])
                     + '" rel="noopener noreferrer">precedence</a>')
    return '<p class="provenance">' + " · ".join(parts) + "</p>"


def _links(entries):
    return ", ".join(
        f'<a href="{_esc(entry["href"])}" rel="noopener noreferrer">'
        + _esc(entry["path"]) + "</a>"
        for entry in entries or [])


def _receipt(receipt):
    """The footer's receipt: built by, checked by, and the data's own age.

    Every path is a link to the file on GitHub, and none of the three is written
    here: `receipts.py` joined CAPABILITIES.md's entry-point column to the
    design system's gate table, and the age came off the document.
    """
    parts = []
    scripts = receipt.get("scripts") or []
    if scripts:
        text = "Built by " + _links(scripts)
        if receipt.get("truncated"):
            text += f" and {int(receipt['truncated'])} more"
        parts.append(text)
    gates = receipt.get("gates") or []
    if gates:
        parts.append("checked by " + _links(gates))
    data = receipt.get("data")
    if data and data.get("text"):
        parts.append('data <a href="' + _esc(data.get("href")) + '" '
                     'rel="noopener noreferrer">' + _esc(data["text"]) + "</a>")
    if not parts:
        return ""
    return '<p class="receipt">' + " · ".join(parts) + "</p>"


def _footer(block, out):
    out.append('<footer class="site">')
    # A quiet front-door footer draws only the lines it was given. The
    # projected receipt and release identity are the proof pages' job, so the
    # renderer refuses them here even if an annotator ever attaches one.
    if not block.get("quiet"):
        release = block.get("release") or {}
        if release.get("line"):
            out.append('<p class="release">' + _esc(release["line"]) + '</p>')
        receipt = block.get("receipt")
        if receipt:
            receipt_html = _receipt(receipt)
            if receipt_html:
                out.append(receipt_html)
    for line in block.get("lines") or []:
        if isinstance(line, dict):
            text = line.get("text")
            href = line.get("href")
            if not isinstance(text, str):
                raise ValueError(f"footer line without text: {line!r}")
            if href:
                out.append(
                    f'<p><a class="source" href="{_esc(href)}" '
                    'rel="noopener noreferrer">' + _esc(text) + "</a></p>"
                )
            else:
                out.append(f"<p>{_esc(text)}</p>")
        else:
            out.append(f"<p>{_esc(line)}</p>")
    out.append("</footer>")


def _credits(block, out):
    """One section of the credit ledger: a name, what we owe it, where it shows.

    A definition list, because a credit is a term and a debt, not a table row.
    The names come from the committed projection of `ATTRIBUTION.md`, so this
    renderer never learns one: it draws the rows it is given, in the order it is
    given them, and an empty section is the view's error to raise, not a
    heading this draws over nothing.
    """
    out.append('<section class="credits">')
    out.append(f'<h2>{_esc(block.get("title"))}</h2>')
    if block.get("intro"):
        out.append(f'<p class="credits__intro">{_esc(block["intro"])}</p>')
    out.append('<dl class="credits__list">')
    for row in block.get("rows") or []:
        name = _esc(row.get("name"))
        href = row.get("href")
        if href:
            out.append(f'<dt><a href="{_esc(href)}" rel="noopener noreferrer">'
                       f'{name}</a></dt>')
        else:
            out.append(f"<dt>{name}</dt>")
        out.append("<dd>")
        if row.get("note"):
            out.append(f'<span class="credits__note">{_esc(row["note"])}</span>')
        if row.get("where"):
            out.append(f'<span class="credits__where">{_esc(row["where"])}</span>')
        out.append("</dd>")
    out.append("</dl>")
    out.append("</section>")


def _guide(block, out):
    """A drafted .guide verbatim: its indentation is the step structure."""
    out.append('<section class="prose">')
    if block.get("title"):
        out.append(f'<h2>{_esc(block["title"])}</h2>')
    out.append(f'<pre class="guide">{_esc(block.get("text"))}</pre>')
    out.append("</section>")


def _number(value):
    return f"{value:,}" if isinstance(value, int) else f"{_esc(value)}"


# The words a row with no page says out loud. The gate pins the reasons and
# requires the phrase to be visible text, because a silent absence reads as an
# oversight rather than as the build's own answer.
TIMELINE_DEAD = {"removed": "removed in this build",
                 "not-served": "no page in this database"}


def _timeline_row(row, out):
    kind = row.get("kind")
    classes = f"timeline__row timeline__row--{_esc(kind)}"
    out.append(f'<li class="{classes}" data-timeline-row tabindex="0">')
    if row.get("href"):
        out.append(f'<a class="timeline__row-id" href="{_esc(row["href"])}" '
                   'rel="noopener noreferrer">' + _esc(row.get("what")) + "</a>")
    else:
        # A row with no page says so inside the marked element: the reason is
        # visible text, not a title a phone never shows.
        reason = TIMELINE_DEAD.get(row.get("dead") or "")
        marker = (f' data-dead="{_esc(row["dead"])}"' if reason else "")
        out.append(f'<span class="timeline__row-id"{marker}>'
                   + _esc(row.get("what"))
                   + (f' <span class="timeline__dead">{_esc(reason)}</span>'
                      if reason else "")
                   + "</span>")
    if kind == "changed" and row.get("rename"):
        out.append('<span class="timeline__row-change">'
                   f'<span class="timeline__before">{_esc(row.get("before"))}</span>'
                   '<span class="timeline__arrow"> → </span>'
                   f'<span class="timeline__after">{_esc(row.get("after"))}</span></span>')
    else:
        out.append('<span class="timeline__row-change">'
                   f'{_esc(row.get("summary"))}</span>')
    out.append('<div class="timeline__card">')
    out.append(f'<h4>{_esc(row.get("title"))}</h4>')
    out.append('<table class="timeline__card-table">')
    out.append(f'<tr><th>table</th><td>{_esc(row.get("table"))}</td></tr>')
    if row.get("label"):
        out.append(f'<tr><th>name</th><td>{_esc(row.get("label"))}</td></tr>')
    for column in row.get("columns") or []:
        out.append(f'<tr><th>{_esc(column.get("column"))}</th>'
                   f'<td><span class="timeline__before">{_esc(column.get("before"))}</span>'
                   ' → '
                   f'<span class="timeline__after">{_esc(column.get("after"))}</span></td></tr>')
    if kind == "changed":
        out.append(f'<tr><th>columns moved</th><td>{_number(row.get("columns_moved"))}</td></tr>')
    out.append(f'<tr><th>source</th><td>{_esc(row.get("source"))}</td></tr>')
    out.append("</table>")
    if row.get("href"):
        out.append('<p class="timeline__card-more">'
                   f'<a href="{_esc(row["href"])}" rel="noopener noreferrer">'
                   'open the item page →</a></p>')
    out.append("</div>")
    out.append("</li>")


def _timeline_node(node, out):
    kind = node.get("kind") or "patch"
    out.append(f'<li class="timeline__node timeline__node--{_esc(kind)}" '
               f'id="{_esc(node.get("id"))}" data-timeline-node '
               f'data-version="{_esc(node.get("version"))}" '
               f'data-build="{_esc(node.get("build_id"))}" '
               f'data-stamp="{_esc(node.get("stamp"))}" '
               f'data-stamp-iso="{_esc(node.get("stamp_iso"))}" '
               f'data-when="{_esc(node.get("when"))}">')
    out.append('<span class="timeline__mark" aria-hidden="true"></span>')
    out.append('<div class="timeline__body">')
    out.append(f'<p class="timeline__when">{_esc(node.get("when"))}</p>')
    headline = _esc(node.get("headline"))
    tagline = node.get("tagline")
    out.append(f'<h2 class="timeline__headline">{headline}'
               + (f' <small>{_esc(tagline)}</small>' if tagline else "") + "</h2>")
    if node.get("mark"):
        out.append(f'<p class="timeline__mark-tag" data-mark="{_esc(node["mark"])}">'
                   f'{_esc(node["mark"])}'
                   + (f' · {_esc(node["source"])}' if node.get("source") else "")
                   + "</p>")
    if node.get("lede"):
        out.append(f'<p class="timeline__lede">{_esc(node.get("lede"))}</p>')
    if node.get("patch_notes"):
        out.append('<section class="timeline__patch" data-timeline-patch>')
        out.append('<h3 class="timeline__group-title">Patch notes — what a player '
                   'would notice</h3>')
        out.append('<ul class="timeline__patch-list">')
        for group in node["patch_notes"]:
            out.append(f'<li data-patch-group="{_esc(group.get("key"))}">'
                       f'<b>{_esc(group.get("title"))}</b>'
                       '<ul class="timeline__patch-lines">')
            for line in group.get("lines") or []:
                out.append(f"<li>{_esc(line)}</li>")
            out.append("</ul></li>")
        out.append("</ul>")
        out.append("</section>")
    if node.get("measured"):
        out.append(f'<p class="timeline__measured">{_esc(node.get("measured"))}</p>')
    if node.get("reason"):
        out.append(f'<p class="timeline__reason">{_esc(node.get("reason"))}</p>')
    if node.get("aggregates"):
        out.append('<table class="timeline__table timeline__aggregates">')
        out.append('<caption>What moved, by table</caption>')
        out.append("<thead><tr><th>table</th><th>added</th><th>removed</th>"
                   "<th>changed</th></tr></thead><tbody>")
        for row in node["aggregates"]:
            out.append(f'<tr><td>{_esc(row["table"])}</td>'
                       f'<td class="timeline__num">{_number(row["added"])}</td>'
                       f'<td class="timeline__num">{_number(row["removed"])}</td>'
                       f'<td class="timeline__num">{_number(row["changed"])}</td></tr>')
        out.append("</tbody></table>")
    for group in node.get("groups") or []:
        out.append('<section class="timeline__group">')
        out.append(f'<h3 class="timeline__group-title">{_esc(group.get("table"))}</h3>')
        out.append(f'<p class="timeline__cap">{_esc(group.get("cap_line"))}</p>')
        if group.get("columns_added"):
            out.append('<p class="timeline__columns">columns added in this build: '
                       + _esc(", ".join(group["columns_added"])) + "</p>")
        if group.get("columns_removed"):
            out.append('<p class="timeline__columns">columns removed in this build: '
                       + _esc(", ".join(group["columns_removed"])) + "</p>")
        if group.get("rows"):
            out.append('<ol class="timeline__rows">')
            for row in group["rows"]:
                _timeline_row(row, out)
            out.append("</ol>")
        out.append("</section>")
    if node.get("changes"):
        out.append('<ul class="timeline__hotfix-rows">')
        for change in node["changes"]:
            if isinstance(change, dict):
                text = change.get("text") or change.get("summary") or ""
                if not text:
                    text = " · ".join(f"{key}: {value}" for key, value in sorted(change.items()))
            else:
                text = str(change)
            out.append(f"<li>{_esc(text)}</li>")
        out.append("</ul>")
    for note in node.get("notes") or []:
        out.append(f'<p class="timeline__note">{_esc(note)}</p>')
    out.append("</div>")
    out.append("</li>")


def _roadmap(block, out):
    """The roadmap: a section per theme, then what is not being done.

    An item is the capability matrix's own words with its public state as a word.
    Only a shipped item carries its route, and the route is drawn exactly as the
    matrix spells it — a template with braces stays a template, because a filled
    one would be a value the page invented. No card id, no date and no count is
    drawn here: the page's contract refuses all three.
    """
    for theme in block.get("themes") or []:
        out.append('<section class="roadmap__theme" data-roadmap-theme="'
                   + _esc(theme.get("key")) + '">')
        out.append(f'<h2 class="roadmap__title">{_esc(theme.get("title"))}</h2>')
        for paragraph in theme.get("paragraphs") or []:
            out.append(f'<p class="roadmap__outcome">{_esc(paragraph)}</p>')
        out.append('<ul class="roadmap__items">')
        for item in theme.get("items") or []:
            state = str(item.get("state") or "")
            out.append('<li class="roadmap__item" data-roadmap-state="'
                       + _esc(state) + '">')
            out.append('<span class="roadmap__capability">'
                       + _esc(item.get("capability")) + '</span>')
            out.append(f'<span class="roadmap__state">{_esc(state)}</span>')
            if state == "shipped" and item.get("route"):
                route = item["route"]
                if item.get("href"):
                    out.append(f'<a class="roadmap__route" href="{_esc(item["href"])}">'
                               f'{_esc(route)}</a>')
                else:
                    # A template, the CLI-first em dash, or a market screen's
                    # route: named exactly as the matrix spells it, and never a
                    # link the page cannot stand behind.
                    out.append(f'<span class="roadmap__route">{_esc(route)}</span>')
                    if item.get("condition"):
                        out.append('<span class="roadmap__condition">'
                                   + _esc(item["condition"]) + "</span>")
            if item.get("note"):
                out.append('<span class="roadmap__note">'
                           + _esc(item["note"]) + '</span>')
            out.append("</li>")
        out.append("</ul>")
        out.append("</section>")
    not_doing = block.get("not_doing") or []
    if not_doing:
        title = block.get("not_doing_title") or "Not doing"
        out.append('<section class="roadmap__not-doing">')
        out.append(f'<h2 class="roadmap__title">{_esc(title)}</h2>')
        out.append('<dl class="roadmap__reasons">')
        for entry in not_doing:
            out.append(f'<dt>{_esc(entry.get("name"))}</dt>')
            out.append(f'<dd>{_esc(entry.get("reason"))}</dd>')
        out.append("</dl>")
        out.append("</section>")


def _timeline(block, out):
    """The patch ledger's page: one spine, three densities, no script required.

    Everything a reader needs is in this HTML: the event line, the aggregate
    table, every listed row with its before → after, and each row's card. The
    enhancement script (`static/timeline.js`) only dims, reveals and moves the
    readout — the gate renders this function with no script and requires every
    row to be present.
    """
    nodes = block.get("nodes") or []
    readout = block.get("readout") or {}
    meta = " · ".join(bit for bit in (
        f"build {readout['build']}" if readout.get("build") else "",
        f"export fetched {readout['stamp']}" if readout.get("stamp") else "",
    ) if bit)
    out.append('<section class="timeline" data-timeline aria-labelledby="timeline-readout">')
    out.append('<div class="timeline__bar">')
    out.append('<p class="timeline__readout" id="timeline-readout">'
               '<span class="timeline__readout-label">showing</span> '
               f'<b class="timeline__readout-version" data-timeline-version>{_esc(readout.get("version"))}</b> '
               f'<span class="timeline__readout-meta" data-timeline-meta>{_esc(meta)}</span></p>')
    out.append('<p class="timeline__readout-note">The readout follows the patch '
               'nearest the middle of the frame. With scripting off it names the '
               'newest build, and every row below is still on this page.</p>')
    out.append("</div>")
    if block.get("empty"):
        out.append(f'<p class="timeline__empty">{_esc(block["empty"])}</p>')
    if nodes:
        out.append('<ol class="timeline__spine" data-timeline-spine>')
        for node in nodes:
            _timeline_node(node, out)
        out.append("</ol>")
    server = block.get("server") or {}
    out.append('<section class="timeline__server" data-timeline-server>')
    out.append('<h2>Server patch log</h2>')
    if not server.get("available"):
        out.append(f'<p class="timeline__note">{_esc(server.get("note"))}</p>')
    else:
        out.append(f'<p class="timeline__lede">{_esc(server.get("lede"))}</p>')
        if server.get("rows"):
            out.append('<table class="timeline__table">')
            out.append('<caption>Applied server updates, by what a player would notice</caption>')
            out.append("<thead><tr><th>subject</th>"
                       "<th class=\"timeline__num\">released</th>"
                       "<th class=\"timeline__num\">all applied</th></tr></thead><tbody>")
            for row in server["rows"]:
                out.append(f'<tr><td>{_esc(row.get("label"))}</td>'
                           f'<td class="timeline__num">{_number(row.get("released"))}</td>'
                           f'<td class="timeline__num">{_number(row.get("updates"))}</td></tr>')
            out.append("</tbody></table>")
        if server.get("recent"):
            out.append('<h3 class="timeline__group-title">Newest released updates</h3>')
            out.append('<ul class="timeline__server-list">')
            for row in server["recent"]:
                out.append(f'<li><span class="timeline__server-date">{_esc(row.get("date"))}</span> '
                           f'<span class="timeline__server-group">{_esc(row.get("label"))}</span> '
                           f'<span class="timeline__server-name">{_esc(row.get("name"))}</span></li>')
            out.append("</ul>")
        if server.get("source_line"):
            out.append(f'<p class="timeline__note">{_esc(server["source_line"])}</p>')
        for note in server.get("notes") or []:
            out.append(f'<p class="timeline__note">{_esc(note)}</p>')
    out.append("</section>")
    if block.get("hotfix_note"):
        out.append(f'<p class="timeline__note timeline__note--hotfix">'
                   f'{_esc(block["hotfix_note"])}</p>')
    if block.get("prehistory_note"):
        out.append(f'<p class="timeline__note timeline__note--prehistory">'
                   f'{_esc(block["prehistory_note"])}</p>')
    out.append("</section>")


def _talents(block, out):
    """The talent trees: one table per tree, no number without its tier.

    Every value cell prints the tier the document gave the number, beside the
    number. A fact row says `facts only`; a scored row names the fifth tier. The
    renderer never decides which one a row is.
    """
    out.append('<section class="talents" aria-label="Talent trees">')
    for entry in block.get("classes") or []:
        out.append(f'<h2 class="talents__class">{_esc(entry.get("name"))}</h2>')
        for tab in entry.get("tabs") or []:
            out.append('<section class="talents__tree">')
            out.append(f'<h3 class="talents__tree-name">{_esc(tab.get("name"))}</h3>')
            if tab.get("verdict"):
                out.append(f'<p class="talents__verdict">{_esc(tab["verdict"])}</p>')
            rollup = tab.get("rollup") or []
            if rollup:
                out.append('<div class="table-scroll">')
                out.append('<table class="results talents__rollup">')
                out.append('<caption>What the tree states, counted — no percents are '
                           'added across talents</caption>')
                out.append('<thead><tr><th>outcome</th><th>talents</th>'
                           '<th>unit</th><th>tier</th></tr></thead><tbody>')
                for bucket in rollup:
                    out.append(f'<tr><td>{_esc(bucket["outcome"])}</td>'
                               f'<td>{int(bucket["talents"])}</td>'
                               f'<td>{_esc(bucket["unit"])}</td>'
                               f'<td><span class="talents__tier">{_esc(bucket["tier"])}</span></td></tr>')
                out.append('</tbody></table></div>')
            out.append('<div class="table-scroll">')
            out.append('<table class="results talents__table">')
            out.append('<thead><tr><th>talent</th><th>tier</th><th>column</th>'
                       '<th>ranks</th><th>opens at</th><th>value</th></tr></thead><tbody>')
            for row in tab.get("rows") or []:
                display = row.get("display") or {}
                out.append('<tr>')
                out.append(f'<td><b>{_esc(row.get("name"))}</b>'
                           + (f'<br><span class="talents__desc">{_esc(row["description"])}</span>'
                              if row.get("description") else '')
                           + "".join(
                               f'<br><span class="talents__rank">{_esc(entry["text"])}</span>'
                               for entry in row.get("rank_texts") or [])
                           + '</td>')
                out.append(f'<td>{_esc(row.get("tier"))}</td>')
                out.append(f'<td>{_esc(row.get("column"))}</td>')
                out.append(f'<td>{_esc(row.get("ranks"))}</td>')
                out.append(f'<td>{_esc(row.get("unlock"))} points'
                           + ('' if row.get("reachable") else '<br><small>locked</small>')
                           + '</td>')
                out.append('<td>' + _esc(display.get("value"))
                           + (f' <small>{_esc(display["outcome"])}</small>'
                              if display.get("outcome") else '')
                           + f'<br><span class="talents__tier">{_esc(display.get("tier"))}</span>'
                           + (f'<br><small class="talents__basis">{_esc(display["basis"])}</small>'
                              if display.get("basis") else '')
                           + '</td>')
                out.append('</tr>')
            out.append('</tbody></table></div>')
            out.append('</section>')
    out.append('</section>')


def _pulse(block, out):
    """The loop's own record: one grid of runs, one line per defect class.

    Every mark carries its word in text beside it, so the two panels survive a
    reader who cannot see the hue: a cell's glyph *and* the visible count in its
    row say what the colour says, and the legend repeats the corpus totals.
    Nothing here is scripted, animated or computed at render time — the numbers
    are the artefact's, and a page drawn twice is the same bytes.
    """
    grid = block.get("grid") or {}
    labour = block.get("labour") or {}
    columns = grid.get("columns") or []
    counts = grid.get("counts") or {}
    marks = {"answered": "●", "refused": "○", "searched": "◐",
             "crashed": "✗", "missing": "·"}
    words = {"answered": "answered", "refused": "refused",
             "searched": "searched", "crashed": "crashed",
             "missing": "not reported"}
    span = len(columns) + 2

    out.append('<section class="pulse" data-pulse>')
    out.append('<p class="pulse__stamp">'
               '<span class="pulse__stamp-key">generated</span> '
               f'{_esc(block.get("generated_at"))} · '
               '<span class="pulse__stamp-key">sha256</span> '
               f'<code>{_esc(str(block.get("digest"))[:16])}…</code> · '
               '<span class="pulse__stamp-key">witness</span> '
               f'{_esc(grid.get("expected"))} probes × '
               f'{_esc(grid.get("runs"))} runs</p>')
    out.append(f'<p class="pulse__receipt">{_esc(block.get("receipt_line"))}</p>')

    out.append('<h2 class="pulse__title" id="pulse-grid">'
               'The corpus, one row per question</h2>')
    out.append('<p class="pulse__lede">Each column is one scheduled run; each '
               'cell is what that run did with that question. A cell carries '
               'its outcome as a word and a shape, and the colour repeats it, '
               'so the hue is never the only signal. The counts below are the '
               'ledger\'s own last run, not a sum over the columns.</p>')
    out.append('<ul class="pulse__legend">')
    out.append(f'<li class="pulse__legend-run">'
               f'the ledger\'s last run: {_esc(grid.get("expected"))} probes, '
               f'{_esc(counts.get("answered"))} answered '
               f'({_esc(grid.get("rate"))})</li>')
    for name in ("answered", "refused", "searched", "crashed"):
        out.append(f'<li><span class="pulse__mark pulse__mark--{name}" '
                   f'aria-hidden="true">{marks[name]}</span> '
                   f'{_esc(words[name])} — {_esc(counts.get(name))} of '
                   f'{_esc(grid.get("expected"))}</li>')
    out.append('<li><span class="pulse__mark pulse__mark--missing" '
               'aria-hidden="true">·</span> not reported — a run that did not '
               'carry the probe, never an answer</li>')
    out.append('</ul>')

    out.append('<div class="pulse__scroll">')
    out.append('<table class="pulse__grid">')
    out.append('<caption>One row per corpus question, one column per run; '
               'the row\'s count says how many runs answered it.</caption>')
    out.append('<thead><tr><th scope="col">question</th>'
               '<th scope="col">answered</th>')
    for column in columns:
        marker = "*" if column.get("ledger") else ""
        out.append(f'<th scope="col" class="pulse__col" '
                   f'title="{_esc(column.get("stamp"))}">'
                   f'{_esc(column.get("label"))}{marker}</th>')
    out.append('</tr></thead>')
    for group in grid.get("groups") or []:
        out.append('<tbody>')
        out.append(f'<tr class="pulse__group"><th colspan="{span}" '
                   f'scope="rowgroup">{_esc(group.get("family"))} · '
                   f'{_esc(group.get("probes"))} questions · '
                   f'{_esc(group.get("answered"))} answered</th></tr>')
        for row in group.get("rows") or []:
            kind = "answers" if row.get("ever") else "noanswer"
            out.append(f'<tr class="pulse__row pulse__row--{kind}">')
            out.append(f'<th scope="row" class="pulse__q">'
                       f'<span class="pulse__id">{_esc(row.get("id"))}</span> '
                       f'{_esc(row.get("title"))}</th>')
            out.append(f'<td class="pulse__count">{_esc(row.get("answered"))}'
                       f'/{_esc(len(columns))}</td>')
            for cell in row.get("cells") or []:
                name = cell.get("outcome") or "missing"
                out.append(
                    f'<td class="pulse__cell pulse__cell--{name}">'
                    f'<span class="pulse__mark pulse__mark--{name}" '
                    f'aria-hidden="true">{marks.get(name, "·")}</span>'
                    f'<span class="visually-hidden">{_esc(words.get(name, name))}'
                    '</span></td>')
            out.append('</tr>')
        out.append('</tbody>')
    out.append('<tfoot><tr><th colspan="2" scope="row">per run</th>')
    for column in columns:
        out.append(f'<td class="pulse__count">{_esc(column.get("answered"))}'
                   f'/{_esc(grid.get("expected"))}</td>')
    out.append('</tr></tfoot>')
    out.append('</table></div>')
    if grid.get("ledger_columns"):
        out.append('<p class="pulse__note">* the committed ledger\'s own run; '
                   'every other column is a run file beside it. A column is '
                   'admitted only when every question it carries matches the '
                   'corpus by probe key and question hash.</p>')

    out.append(f'<p class="pulse__honesty">{_esc(block.get("honesty"))}</p>')
    out.append(f'<p class="pulse__blind">{_esc(block.get("blind_spot"))}</p>')

    out.append('<h2 class="pulse__title" id="pulse-labour">'
               'Labour, one line per defect class</h2>')
    out.append('<p class="pulse__lede">'
               f'{_esc(labour.get("classes"))} classes · '
               f'{_esc(labour.get("sightings"))} sightings over '
               f'{_esc(grid.get("expected"))} probes · '
               f'carded {_esc(labour.get("carded"))} · '
               f'fixed {_esc(labour.get("fixed"))} · '
               f'verified {_esc(labour.get("verified"))}. A tick is a run that '
               'reported the class; the three segments after it are the work '
               'the ledger records.</p>')
    out.append('<table class="pulse__labour">')
    out.append('<caption>Each class, its sightings on the run line, and the '
               'card, fix and verification the ledger states.</caption>')
    out.append('<thead><tr><th scope="col">defect class</th>'
               '<th scope="col">sightings</th><th scope="col">runs</th>'
               '<th scope="col">carded → fixed → verified</th>'
               '<th scope="col">ledger state</th></tr></thead><tbody>')
    for defect in labour.get("defects") or []:
        out.append('<tr class="pulse__defect">')
        out.append(f'<th scope="row" class="pulse__key">'
                   f'{_esc(defect.get("key"))}</th>')
        out.append(f'<td class="pulse__count">{_esc(defect.get("sightings"))} '
                   f'over {_esc(defect.get("probes"))} probe'
                   f'{"s" if defect.get("probes") != 1 else ""}</td>')
        out.append('<td class="pulse__track">')
        for position, tick in enumerate(defect.get("ticks") or []):
            state = "on" if tick else "off"
            out.append(f'<span class="pulse__tick pulse__tick--{state}" '
                       'aria-hidden="true"></span>')
        seen = sum(1 for tick in defect.get("ticks") or [] if tick)
        out.append(f'<span class="pulse__track-text">seen in {seen} of '
                   f'{len(defect.get("ticks") or [])} runs</span>')
        out.append('</td>')
        out.append('<td class="pulse__segments">')
        for segment in defect.get("segments") or []:
            filled = "filled" if segment.get("filled") else "empty"
            detail = segment.get("at") or "not yet"
            out.append(f'<span class="pulse__seg pulse__seg--{filled}">'
                       f'{_esc(segment.get("name"))} · {_esc(detail)}</span>')
        out.append('</td>')
        out.append(f'<td class="pulse__state">{_esc(defect.get("state"))}</td>')
        out.append('</tr>')
    out.append('</tbody></table>')
    out.append('</section>')


RENDERERS = {
    "page": _page,
    "about": _about,
    "search": _search,
    "kinds": _kinds,
    "notice": _notice,
    "prose": _prose,
    "steps": _steps,
    "figure": _figure,
    "map": _map,
    "section": _section,
    "stats-proof": _stats_proof,
    "credits": _credits,
    "guide": _guide,
    "item-tooltip": _item_tooltip,
    "chat": _chat,
    "turn": _turn,
    "comments": _comments,
    "timeline": _timeline,
    "roadmap": _roadmap,
    "talents": _talents,
    "pulse": _pulse,
    "upload-form": _upload_form,
    "refusal": _refusal,
    "footer": _footer,
}


def _render_block(block):
    kind = block.get("kind")
    renderer = RENDERERS.get(kind)
    if renderer is None:
        raise KeyError(f"unmapped block kind: {kind!r}")
    out = []
    renderer(block, out)
    # The source line belongs to the block it qualifies, so it is drawn by the
    # one seam every block passes through. A block with no provenance (the page
    # title, the footer, a chat turn) draws none.
    provenance = block.get("provenance")
    if provenance:
        out.append(_provenance(provenance))
    return "\n".join(out)


def _answer_attrs(announce):
    """The `data-reason`/`data-slot` pair an answer region states.

    `announce` is the ask door's own outcome — the code and facet
    `view.answer_reason` chose. The code is held to `absence.ASK_REASONS`, so an
    outcome nobody registered raises here instead of shipping as an attribute
    no tool can read. A non-mapping (the pre-code `True`) or an empty reason
    draws the region with no attributes: the region is the door's, the code is
    the door's outcome, and a page that did not come through the door states
    neither.
    """
    if not isinstance(announce, dict):
        return ""
    reason = announce.get("reason")
    if not reason:
        return ""
    attrs = ' data-reason="' + _esc(absence.ask_reason(reason)) + '"'
    slot = announce.get("slot")
    if slot:
        attrs += ' data-slot="' + _esc(slot) + '"'
    return attrs


def render(blocks, fragment=False, announce: bool | dict | None = False):
    """Render blocks; a fragment is returned without the page shell.

    `announce` wraps the answer in a status region: `/ask` is a page a visitor
    typed a question into, so the answer it came back with is what a screen
    reader should hear next. The heading stays outside the region, because the
    page is named by its heading and the region is the answer. The mapping's
    `reason`/`slot` ride on the region as `data-reason`/`data-slot`; a fragment
    is never announced — it has no page to sit in.
    """
    if fragment:
        if announce:
            raise ValueError("a fragment has no page to announce")
        return "\n".join(_render_block(block) for block in blocks)
    if not blocks or blocks[0].get("kind") != "page":
        raise ValueError("a full page starts with a page block")
    page = blocks[0]
    front_door = page.get("front_door", False)
    rest = blocks[1:]
    forms = [block for block in rest if block.get("kind") == "search"]
    rest = [dict(block, landmark=False) if block.get("action") == "/chat" else block
            for block in rest if block.get("kind") != "search"
            or block.get("action") == "/chat"]
    omnibar = dict(forms[0]) if forms else {}
    omnibar.update(kind="search", action="/go", name="q",
                   minlength=1 if omnibar.get("hidden") else 0,
                   maxlength=240, label="Search or ask a question",
                   label_class="omnibar-label w-100",
                   placeholder=ask.BY_NAME["turnins"].examples[0] + "?",
                   submit="Go")
    # The conversation composer is not a second site-search landmark.
    composers = [form for form in forms if form.get("action") == "/chat"]
    if composers:
        omnibar["value"] = ""
        omnibar.pop("hidden", None)
    if front_door:
        omnibar["label_class"] = "visually-hidden"
        omnibar["field_only"] = True
    shell_form = _render_block(omnibar)
    if not front_door:
        shell_form = '<div class="container">\n' + shell_form + "\n</div>"
    footer = ""
    if rest and rest[-1].get("kind") == "footer":
        footer = _render_block(rest[-1])
        rest = rest[:-1]
    # The comments block is fiction and sits below the answer. It is drawn
    # outside the announced region on purpose: a screen reader that hears it
    # after an `/ask` answer must hear it as an aside, never as the answer.
    aside = ""
    if rest and rest[-1].get("kind") == "comments":
        aside = _render_block(rest[-1])
        rest = rest[:-1]
    body = "\n".join(_render_block(block) for block in rest)
    if announce:
        body = ('<div class="answer" role="status"' + _answer_attrs(announce)
                + ' aria-live="polite" aria-atomic="true">\n' + body + "\n</div>")
    if aside:
        body += "\n" + aside
    title = _esc(page.get("title") or "Notthott")
    # The box and the script that fills it are one feature. Every page whose
    # shell draws the search form needs `/static/suggest.js`, or the input sits
    # there offering nothing until the visitor submits it — which is what
    # /item, /quest and /npc did: the script was attached to the search page's
    # own block and to no other, so the dropdown worked on `/` and was dead
    # everywhere a visitor actually landed from a search result.
    wanted: list[str] = list(page.get("scripts") or ())
    if "/static/suggest.js" not in wanted:
        wanted.append("/static/suggest.js")
    scripts = "".join(f'<script src="{_esc(src)}" defer></script>\n'
                      for src in wanted)

    # The shell. Load order is the skin's rule: the vendored release first, the
    # token layer second, the two sheets that still own the other 22 surfaces
    # last — a later sheet wins a tie, which is why a migrated surface reads the
    # variables and an unmigrated one keeps its own rules.
    #
    # The nav is a landmark, not decoration: docs/design-system.md §2.1 measured
    # every one of the 23 shipped routes and found no link to the doors from any
    # page but `/search`. Two links and a skip link are the whole site's
    # structure, the platform supplies the behaviour, and `nav-link` supplies the
    # chrome (themed by variable in tokens.css).
    return "".join((
        "<!DOCTYPE html>\n",
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n',
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n',
        f"<title>{title}</title>\n",
        '<link rel="stylesheet" href="/vendor/bootstrap.min.css">\n',
        '<link rel="stylesheet" href="/static/tokens.css">\n',
        '<link rel="stylesheet" href="/static/style.css">\n',
        '<link rel="stylesheet" href="/static/theme-2006.css">\n',
        '<link rel="stylesheet" href="/static/tooltip.css">\n',
        '<link rel="stylesheet" href="/static/tokens-modern.css">\n',
        '<script src="/static/tooltip.js" defer></script>\n',
        scripts,
        "</head>\n",
        '<body class="front-door">\n' if front_door else "<body>\n",
        '<header class="site">\n<a class="brand" href="/">'
        '<span class="wordmark">NOTTHOTT</span>'
        '<span class="tagline">Fast answers. No menus. No guesswork.</span></a>\n',
        "" if front_door else ('<nav class="site__nav" aria-label="site">\n'
        '<a class="visually-hidden-focusable" href="#main">Skip to content</a>\n'
        '<a class="nav-link" href="/ask">Ask</a>\n'
        '<a class="nav-link" href="/search">Search</a>\n'
        '<a class="nav-link" href="/roadmap">Roadmap</a>\n'
        '<a class="nav-link" data-prove-link href="/prove?page=&amp;claim=how-made">Prove It</a>\n'
        "</nav>\n"),
        shell_form,
        "\n</header>\n",
        '<main class="page" id="main" tabindex="-1">\n',
        _render_block(page) + "\n" if page.get("heading") else "",
        body,
        "\n</main>\n",
        footer,
        "\n</body>\n</html>\n",
    ))
