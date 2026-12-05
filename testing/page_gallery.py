#!/usr/bin/env python3
"""page_gallery.py — one page that links every surface the manifest names.

    python3 testing/serve.py                  # terminal one
    python3 testing/page_gallery.py           # terminal two, then open the URL

The page is built from `wow-chat/CAPABILITIES.md` through
`testing/capability_gate.py`'s own parser and probe table. There is no second
route list here: a row the manifest does not carry cannot appear, and a row it
carries cannot be dropped.

Every matrix row is listed, whether or not it has a visitor surface. A row with
a route gets a link with the manifest's placeholders (`{id}`, `{q}`, ...)
replaced by the gate's probe values; a row with no route says what the manifest
says it is (CLI-first, or `not-yet` with the card that will build it). Rows that
read a configured market or a character folder carry that prerequisite beside
them, in the manifest's own terms.

`--json` prints the same document and writes nothing. Its `counts.routes` is
the number of manifest rows that carry a route, so a planted row with a
placeholder the probe table cannot fill exits 2 instead of producing a dead
link.

Exit 0 clean, 1 on a self-test failure, 2 on a named refusal.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTING = ROOT / "testing"
MANIFEST = ROOT / "wow-chat" / "CAPABILITIES.md"
DEFAULT_OUT = ROOT / "lab" / "chat" / "gallery" / "out" / "index.html"
DEFAULT_BASE = "http://127.0.0.1:8765"

sys.path.insert(0, str(TESTING))
import capability_gate as capability  # noqa: E402

SCHEMA = "notthott-page-gallery/1"


class Refusal(Exception):
    """A named reason the page cannot be built, and what would fix it."""

    def __init__(self, code, detail, hint=""):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
        self.hint = hint


# ---------------------------------------------------------------- manifest

def manifest_rows(path):
    """The capability matrix, parsed by the gate that owns the manifest."""
    if not path.is_file():
        raise Refusal("manifest_missing", str(path),
                      "the manifest is the source of truth for this page")
    try:
        tables = capability.parse_tables(path.read_text(encoding="utf-8"))
        matrix = capability.find_table(tables, capability.MATRIX_HEADER,
                                       "capability matrix")
    except SystemExit as exc:
        raise Refusal("manifest_unparseable", str(exc)) from exc
    if not matrix:
        raise Refusal("manifest_empty", "no capability row in the matrix",
                      "a page of nothing is not a gallery")
    return matrix


def probes_for(route):
    """The gate's probe values for this route, including its family overlay."""
    probes = dict(capability.PROBES)
    for prefix, overlay in capability.ROUTE_PROBES.items():
        if route.startswith(prefix):
            probes.update(overlay)
    return probes


def fill(route, probes):
    """Substitute the probe values, or refuse the placeholder nobody can fill."""
    unknown = sorted({name for name in capability.PLACEHOLDER.findall(route)
                      if name not in probes})
    if unknown:
        raise Refusal(
            "probe_missing",
            f"{route!r} names {unknown}; testing/capability_gate.py has no probe "
            "for it",
            "add the value to PROBES (or a ROUTE_PROBES overlay) — the manifest "
            "names the placeholder, the gate names the value")
    for name, value in probes.items():
        route = route.replace("{" + name + "}", value)
    return route


def host_slug(gate_slug, notes):
    """Prefer a real state folder when the gate's fixture slug is not here.

    The manifest keeps printing `/character/{slug}`; only the page's probe
    changes, and `probe_notes` records it. A fixture slug that exists always
    wins, so pointing the gallery at `testing/fixtures/character-state` is
    still the gate's answer.
    """
    try:
        if str(ROOT / "wow-chat") not in sys.path:
            sys.path.insert(0, str(ROOT / "wow-chat"))
        import character  # noqa: E402
        root = character.default_root()
        if root.is_dir() and (root / gate_slug).is_dir():
            notes["slug"] = (f"gate fixture {gate_slug!r} "
                             "(its state folder is present)")
            return gate_slug
        names = sorted(path.name for path in root.iterdir()
                       if path.is_dir() and character.valid_slug(path.name)
                       and character.load(path.name, root) is not None) \
            if root.is_dir() else []
        if names:
            notes["slug"] = (f"host state folder {names[0]!r}; the gate fixture "
                             f"{gate_slug!r} has none here")
            return names[0]
    except (ImportError, OSError):
        pass
    notes["slug"] = (f"gate fixture {gate_slug!r}; no readable state folder on "
                     "this host, so character rows will 404")
    return gate_slug


def prerequisite(row):
    """The dependency the manifest's notes attach to this row's fields."""
    _name, module, _entry, _schema, route, status = row
    if status != "shipped" or route == capability.NO_ROUTE:
        return []
    tags = []
    if module == "wow-auction":
        tags.append("configured market: house, ruleset and cut come from the "
                    "auction settings, and a snapshot past 180 minutes draws "
                    "stale_snapshot")
    if "{slug}" in route or "character=" in route:
        tags.append("character folder: a readable state folder under "
                    "wow-character/")
    return tags


def note_for(row):
    """What the manifest itself says about a row with no visitor surface."""
    _name, _module, entry, schema, route, status = row
    if route != capability.NO_ROUTE:
        return ""
    if status.startswith("not-yet"):
        return f"{status} — no visitor surface yet"
    return (f"CLI-first: the manifest names {schema!r} and no route; "
            f"its entry point is {_first_script(entry)}")


def _first_script(entry):
    scripts = capability.PY_PATH.findall(entry)
    return scripts[0] if scripts else "the entry point"


def build_document(manifest, base_url, probes_notes=None):
    matrix = manifest_rows(manifest)
    notes = probes_notes if probes_notes is not None else {
        "source": "testing/capability_gate.py PROBES and ROUTE_PROBES"}
    gate_slug = notes.get("slug") or host_slug(probes_for("/character/{slug}")["slug"],
                                               notes)
    rows = []
    for row in matrix:
        if len(row) != len(capability.MATRIX_HEADER):
            raise Refusal(
                "manifest_shape",
                f"row {row[:2]!r} has {len(row)} cells, expected "
                f"{len(capability.MATRIX_HEADER)}",
                "the manifest gate names the same defect; fix the row")
        name, module, entry, schema, route, status = row
        filled = ""
        if route != capability.NO_ROUTE:
            probes = probes_for(route)
            if "slug" in capability.PLACEHOLDER.findall(route):
                probes["slug"] = gate_slug
            filled = fill(route, probes)
        rows.append({
            "capability": name,
            "module": module,
            "entry_point": entry,
            "schema_id": schema,
            "route": route,
            "status": status,
            "url": filled,
            "link": (base_url.rstrip("/") + filled) if filled else "",
            "prerequisite": prerequisite(row),
            "note": note_for(row),
        })
    routed = sum(1 for row in rows if row["url"])
    return {
        "schema": SCHEMA,
        "manifest": _relative(manifest),
        "base_url": base_url.rstrip("/"),
        "probe_source": notes.get("source", ""),
        "probe_notes": {key: value for key, value in notes.items()
                        if key != "source"},
        "rows": rows,
        "counts": {"rows": len(rows), "routes": routed,
                   "without_route": len(rows) - routed},
    }


def _relative(path):
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


# ---------------------------------------------------------------- rendering

STYLE = """
:root { color-scheme: light dark; --ink: #1d1c19; --muted: #5b5852;
        --line: #d8d3c6; --paper: #fbf8ef; --accent: #7a4b12; }
* { box-sizing: border-box; }
body { margin: 0; padding: 2rem clamp(1rem, 4vw, 3rem);
       font: 15px/1.5 system-ui, sans-serif; color: var(--ink);
       background: var(--paper); }
h1 { margin: 0 0 .25rem; font-size: 1.6rem; }
p.meta { margin: 0 0 1.5rem; color: var(--muted); }
code { font-size: .92em; }
table { width: 100%; border-collapse: collapse; }
th, td { padding: .55rem .6rem; border-top: 1px solid var(--line);
         text-align: left; vertical-align: top; }
th { font-size: .78rem; text-transform: uppercase; letter-spacing: .04em;
     color: var(--muted); }
td.name { min-width: 18rem; }
a { color: var(--accent); }
.tag { display: inline-block; margin: .1rem .3rem .1rem 0; padding: .05rem .45rem;
       border: 1px solid var(--line); border-radius: 999px; font-size: .78rem;
       color: var(--muted); white-space: nowrap; }
.none { color: var(--muted); }
@media (prefers-color-scheme: dark) {
  :root { --ink: #ece7d9; --muted: #a9a294; --line: #3b3830;
          --paper: #171613; --accent: #e0a45a; }
}
""".strip()


def render_html(document):
    counts = document["counts"]
    lines = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<title>Notthott — every surface</title>",
        f"<style>{STYLE}</style>",
        "</head><body>",
        "<h1>Every surface</h1>",
        f'<p class="meta">Manifest <code>{html.escape(document["manifest"])}</code>'
        f" · {counts['rows']} rows · {counts['routes']} with a route"
        f" · site <code>{html.escape(document['base_url'])}</code>"
        f" · probes from <code>{html.escape(document['probe_source'])}</code></p>",
    ]
    if document["probe_notes"]:
        lines.append('<p class="meta">' + " · ".join(
            html.escape(f"{key}: {value}")
            for key, value in document["probe_notes"].items()) + "</p>")
    lines += [
        "<table>",
        "<thead><tr><th>capability (manifest words)</th><th>module</th>"
        "<th>route</th><th>prerequisite</th></tr></thead>",
        "<tbody>",
    ]
    for row in document["rows"]:
        name = html.escape(row["capability"])
        if row["url"]:
            label = (f'<a href="{html.escape(row["link"], quote=True)}">'
                     f"{name}</a>")
        else:
            label = f"{name}<br><span class=\"none\">" \
                    f"{html.escape(row['note'])}</span>"
        route_cell = (f'<code>{html.escape(row["route"])}</code><br>'
                      f'<span class="none">{html.escape(row["url"] or "—")}</span>')
        tags = "".join(f'<span class="tag">{html.escape(tag)}</span>'
                       for tag in row["prerequisite"]) or '<span class="none">—</span>'
        lines.append(
            f'<tr><td class="name">{label}</td>'
            f"<td>{html.escape(row['module'])}</td>"
            f"<td>{route_cell}</td><td>{tags}</td></tr>")
    lines += ["</tbody></table>",
              '<p class="meta">Rows without a route are in the manifest too: '
              "they are the record of what a visit cannot reach yet.</p>",
              "</body></html>", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------- self-test

PLANTED = ("| a planted surface | wow-chat | — | `item-page` | "
           "`/planted/{bogus}` | shipped |")


def _planted_manifest():
    text = MANIFEST.read_text(encoding="utf-8")
    lines = text.splitlines()
    header = capability.MATRIX_HEADER[0]
    index = next(i for i, line in enumerate(lines)
                 if line.startswith("|") and line.split("|")[1].strip() == header)
    end = index
    while end + 1 < len(lines) and lines[end + 1].startswith("|"):
        end += 1
    lines.insert(end + 1, PLANTED)
    return "\n".join(lines) + "\n"


def self_test():
    failures = 0

    def check(label, ok, detail=""):
        nonlocal failures
        if ok:
            print(f"PASS {label}")
        else:
            failures += 1
            print(f"FAIL {label}{': ' + detail if detail else ''}")

    matrix = manifest_rows(MANIFEST)
    expected_routes = sum(1 for row in matrix
                          if len(row) == len(capability.MATRIX_HEADER)
                          and row[4] != capability.NO_ROUTE)
    document = build_document(MANIFEST, DEFAULT_BASE)
    check("the clean manifest lists every row",
          document["counts"]["rows"] == len(matrix),
          f"{document['counts']['rows']} != {len(matrix)}")
    check("the route count is the rows that carry a route",
          document["counts"]["routes"] == expected_routes,
          f"{document['counts']['routes']} != {expected_routes}")
    page = render_html(document)
    missing = [row["capability"] for row in document["rows"]
               if html.escape(row["capability"]) not in page]
    check("the page draws every row", not missing, f"missing {missing[:3]}")

    with tempfile.TemporaryDirectory(prefix="page-gallery-selftest-") as tmp:
        planted = Path(tmp) / "CAPABILITIES.md"
        planted.write_text(_planted_manifest(), encoding="utf-8")
        command = [sys.executable, str(Path(__file__).resolve()),
                   "--json", "--manifest", str(planted)]
        done = subprocess.run(command, cwd=str(ROOT), capture_output=True,
                              text=True)
        output = done.stdout + done.stderr
        check("a row with a placeholder and no probe is red",
              done.returncode != 0 and "probe_missing" in output,
              f"exit {done.returncode}: {output.strip()[:200]}")

    if failures:
        print(f"FAIL self-test: {failures} check(s) failed")
        return 1
    print("PASS self-test: every row listed, route count from the manifest, "
          "an unfillable probe refused")
    return 0


# ---------------------------------------------------------------- runner

def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="One page that links every capability the manifest names.")
    parser.add_argument("--json", action="store_true",
                        help="print the document and write nothing")
    parser.add_argument("--out", default=str(DEFAULT_OUT),
                        help="where to write the page (default: the ignored "
                             "lab/chat/gallery/out/index.html)")
    parser.add_argument("--base-url", default=DEFAULT_BASE,
                        help="the running site serve.py printed")
    parser.add_argument("--manifest", default=str(MANIFEST))
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        document = build_document(Path(args.manifest), args.base_url)
    except Refusal as refusal:
        print(f"REFUSED {refusal.code}: {refusal.detail}", file=sys.stderr)
        if refusal.hint:
            print(f"  {refusal.hint}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(document, indent=2, ensure_ascii=False))
        return 0

    out = Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(document), encoding="utf-8", newline="\n")
    counts = document["counts"]
    print(f"Page  : {out.as_uri()}")
    print(f"Rows  : {counts['rows']} manifest rows, {counts['routes']} with a route")
    print(f"Site  : {document['base_url']}")
    print(f"Probes: {document['probe_source']}")
    for key, value in document["probe_notes"].items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
