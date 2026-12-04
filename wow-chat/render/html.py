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


def _search(block, out):
    out.append('<form class="search" action="' + _esc(block["action"]) + '" method="get" role="search">')
    out.append(
        f'<input type="search" name="{_esc(block["name"])}" '
        f'value="{_esc(block.get("value"))}" placeholder="{_esc(block.get("placeholder"))}" '
        f'aria-label="{_esc(block.get("placeholder"))}" minlength="3" autocomplete="off">'
    )
    out.append(f'<button type="submit">{_esc(block.get("submit") or "Search")}</button>')
    out.append("</form>")


def _notice(block, out):
    out.append(f'<p class="notice">{_esc(block.get("text"))}</p>')


def _prose(block, out):
    out.append('<section class="prose">')
    if block.get("title"):
        out.append(f'<h2>{_esc(block["title"])}</h2>')
    out.append(f'<p>{_esc(block.get("text"))}</p>')
    out.append("</section>")


def _section(block, out):
    out.append('<section class="results-block">')
    out.append(f'<h2>{_esc(block.get("title"))}</h2>')
    columns = block.get("columns") or []
    out.append('<table class="results">')
    out.append("<thead><tr>" + "".join(f"<th>{_esc(c)}</th>" for c in columns) + "</tr></thead>")
    out.append("<tbody>")
    for row in block.get("rows") or []:
        out.append("<tr>" + "".join(f"<td>{_cell(cell)}</td>" for cell in row) + "</tr>")
    out.append("</tbody></table>")
    out.append("</section>")


def _item_tooltip(block, out):
    classes = "wow-tooltip" if block.get("compact") else "wow-tooltip wow-tooltip--page"
    quality = _quality_class(block.get("quality"))
    out.append(f'<div class="{classes}" data-quality="{_esc(block.get("quality_name"))}">')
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


def _guide(block, out):
    """A drafted .guide verbatim: its indentation is the step structure."""
    out.append('<section class="prose">')
    if block.get("title"):
        out.append(f'<h2>{_esc(block["title"])}</h2>')
    out.append(f'<pre class="guide">{_esc(block.get("text"))}</pre>')
    out.append("</section>")


RENDERERS = {
    "page": _page,
    "search": _search,
    "notice": _notice,
    "prose": _prose,
    "section": _section,
    "guide": _guide,
    "item-tooltip": _item_tooltip,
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


def render(blocks, fragment=False):
    """Render blocks; a fragment is returned without the page shell."""
    if fragment:
        return "\n".join(_render_block(block) for block in blocks)
    if not blocks or blocks[0].get("kind") != "page":
        raise ValueError("a full page starts with a page block")
    page = blocks[0]
    rest = blocks[1:]
    footer = ""
    if rest and rest[-1].get("kind") == "footer":
        footer = _render_block(rest[-1])
        rest = rest[:-1]
    body = "\n".join(_render_block(block) for block in rest)
    title = _esc(page.get("title") or "Notthott")
    return "".join((
        "<!DOCTYPE html>\n",
        '<html lang="en">\n<head>\n<meta charset="utf-8">\n',
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n',
        f"<title>{title}</title>\n",
        '<link rel="stylesheet" href="/static/style.css">\n',
        '<link rel="stylesheet" href="/static/tooltip.css">\n',
        '<script src="/static/tooltip.js" defer></script>\n',
        "</head>\n<body>\n",
        '<header class="site">\n<a class="brand" href="/">'
        '<span class="wordmark">NOTTHOTT</span>'
        '<span class="tagline">World of Warcraft Database</span></a>\n</header>\n',
        '<main class="page">\n',
        _render_block(page) + "\n" if page.get("heading") else "",
        body,
        "\n</main>\n",
        footer,
        "\n</body>\n</html>\n",
    ))
