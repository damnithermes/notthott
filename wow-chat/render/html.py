"""Blocks -> HTML. The only renderer that exists today.

Every block kind has one renderer and an unknown kind raises: a page that dumps
raw JSON is the failure mode this seam prevents. The same blocks feed the
item-page fragment endpoint, so the tooltip and the big card cannot drift.
"""
from __future__ import annotations

from html import escape

import view


def _esc(text):
    return escape("" if text is None else str(text), quote=True)


def _quality_class(quality):
    return "q-" + view.quality_class(quality)


def _cell(cell):
    text = _esc(cell.get("text"))
    quality = cell.get("quality")
    classes = _quality_class(quality) if quality is not None else ""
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
    if quality is not None:
        classes += " " + _quality_class(quality)
    out.append(f'<h1 class="{classes}">{_esc(heading)}</h1>')
    if subhead:
        out.append(f'<p class="page-subhead">{_esc(subhead)}</p>')


def _field_id(block):
    """A form-stable id from the route, so one page can hold two boxes.

    No counter and no random suffix: `/ask` is `ask-q` on every render, which
    is what makes a `<label for>` deterministic and the page byte-comparable.
    """
    stem = "".join(ch if ch.isalnum() else "-"
                   for ch in str(block.get("action") or "")).strip("-")
    return f"{stem or 'page'}-{block.get('name')}"


def _search(block, out):
    """One box. `label` is optional, and its absence keeps the old bytes.

    A visible label is the accessible name: where the block carries one the
    input names itself through `<label for>`, and the duplicate aria-label is
    dropped rather than left to override it. The pages that shipped without a
    label (the item page is a golden) render exactly as they did.
    """
    label = block.get("label")
    field_id = block.get("id") or _field_id(block)
    out.append('<form class="search" action="' + _esc(block["action"]) + '" method="get" role="search">')
    # A carried turn: the reply page hands the intent it asked about forward as
    # a hidden field, so the next line completes it instead of starting over.
    for field in block.get("hidden") or []:
        out.append(f'<input type="hidden" name="{_esc(field.get("name"))}" '
                   f'value="{_esc(field.get("value"))}">')
    if label:
        out.append(f'<label class="field-label" for="{_esc(field_id)}">{_esc(label)}</label>')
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
    parts.append('autocomplete="off"')
    out.append("<input " + " ".join(parts) + ">")
    out.append(f'<button type="submit">{_esc(block.get("submit") or "Search")}</button>')
    out.append("</form>")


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
    label = "Icon not read" if icon.get("none") == "unreadable" else "No icon recorded"
    out.append('<div class="wow-tooltip__icon wow-tooltip__icon--none">')
    out.append(f"<span>{_esc(label)}</span>")
    out.append("</div>")


def _item_tooltip(block, out):
    classes = "wow-tooltip" if block.get("compact") else "wow-tooltip wow-tooltip--page"
    quality = _quality_class(block.get("quality"))
    out.append(f'<div class="{classes}" data-quality="{_esc(block.get("quality_name"))}">')
    _tooltip_icon(block, out)
    out.append(f'<div class="wow-tooltip__name {quality}">{_esc(block.get("name"))}</div>')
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
    out.append('<section class="comments" aria-labelledby="comments-title">')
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
            out.append(f'<img class="comment__avatar" src="{_esc(entry["avatar"])}"'
                       ' width="44" height="44" alt="">')
        else:
            out.append(
                f'<span class="comment__avatar" style="background:{_esc(entry.get("colour"))};'
                f'color:{_esc(entry.get("ink"))}"><b>{_esc(entry.get("initial"))}</b></span>')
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
    out.append('<div class="refusal" data-refusal="' + _esc(block.get("code")) + '">')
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
            if block.get("quality") is not None:
                classes += " " + _quality_class(block["quality"])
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
    out.append('<div class="chat__column" role="log" aria-live="polite" '
               'aria-relevant="additions" data-chat-column>')
    for turn in turns:
        _turn(turn, out)
    out.append('</div>')
    out.append('<p class="chat__empty" data-chat-empty'
               + (" hidden" if turns else "") + ">" + _esc(block.get("empty"))
               + '</p>')
    out.append('</section>')


def _footer(block, out):
    out.append('<footer class="site">')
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


RENDERERS = {
    "page": _page,
    "about": _about,
    "search": _search,
    "notice": _notice,
    "prose": _prose,
    "steps": _steps,
    "section": _section,
    "credits": _credits,
    "guide": _guide,
    "item-tooltip": _item_tooltip,
    "chat": _chat,
    "turn": _turn,
    "comments": _comments,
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
    return "\n".join(out)


def render(blocks, fragment=False, announce=False):
    """Render blocks; a fragment is returned without the page shell.

    `announce` wraps the answer in a status region: `/ask` is a page a visitor
    typed a question into, so the answer it came back with is what a screen
    reader should hear next. The heading stays outside the region, because the
    page is named by its heading and the region is the answer. A fragment is
    never announced — it has no page to sit in.
    """
    if fragment:
        if announce:
            raise ValueError("a fragment has no page to announce")
        return "\n".join(_render_block(block) for block in blocks)
    if not blocks or blocks[0].get("kind") != "page":
        raise ValueError("a full page starts with a page block")
    page = blocks[0]
    rest = blocks[1:]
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
        body = ('<div class="answer" role="status" aria-live="polite" '
                'aria-atomic="true">\n' + body + "\n</div>")
    if aside:
        body += "\n" + aside
    title = _esc(page.get("title") or "Notthott")
    scripts = "".join(f'<script src="{_esc(src)}" defer></script>\n'
                      for src in page.get("scripts") or ())
    return "".join((
        "<!DOCTYPE html>\n",
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n',
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n',
        f"<title>{title}</title>\n",
        '<link rel="stylesheet" href="/static/style.css">\n',
        '<link rel="stylesheet" href="/static/theme-2006.css">\n',
        '<link rel="stylesheet" href="/static/tooltip.css">\n',
        '<script src="/static/tooltip.js" defer></script>\n',
        scripts,
        "</head>\n<body>\n",
        '<header class="site">\n<a class="brand" href="/">'
        '<span class="wordmark">NOTTHOTT</span>'
        '<span class="tagline">World of Warcraft: Forever Database</span></a>\n</header>\n',
        '<main class="page">\n',
        _render_block(page) + "\n" if page.get("heading") else "",
        body,
        "\n</main>\n",
        footer,
        "\n</body>\n</html>\n",
    ))
