#!/usr/bin/env python3
"""style_gate.py — the cascade, checked without a browser.

The purple autocomplete was invisible to every gate this repository owns: the
page rendered, the markup was right, the JS ran, and `getComputedStyle` in a
headless browser reports the *unvisited* colour on purpose (the browser masks
`:visited` so a page cannot read a visitor's history). A colour that only the
cascade can see needs a check that only reads the cascade.

Cascade rules, plus source contracts for the era/modern seam:

  colour-literals  every colour literal is a token value from `tokens.css`.
                   `tokens.css` may carry a hex only as a custom-property value;
                   the two sheets it does not own may reference a token's value,
                   and anything else must be declared in `LITERAL_EXEMPTIONS`
                   (with the reason) or be owned wholesale by a sheet the
                   design system records as owning its own inside. A declared
                   exemption that no longer occurs is a finding, so the table
                   cannot rot into a licence.
  visited-optout   a component that paints its own text must keep that colour
                   in the visited state. `.suggest__row { color: var(--ink) }`
                   is `(0,1,0)` and `a:visited { color: var(--link-visited) }`
                   is `(0,1,1)`, so the component loses and a visited
                   suggestion turns purple. The gate resolves resting and
                   visited for each anchor the renderer emits and fails unless
                   the component wins in both, or a `:visited` rule restates its
                   own colour.
  visited-scope    a `:visited` rule may not repaint a component: an opt-out
                   that sets a *different* colour is a finding, and the base
                   `a:visited` rule may only live in the two sheets that
                   document it (`tokens.css`, `theme-2006.css`). A component
                   root like `.suggest` is not a visited link.
  seam-layer       the modern token layer is shipped, linked last and maps dark
                   values into the era sheet's parallel palette.
  interaction-seam controls consume radius/target tokens, chrome remains square,
                   focus uses its scheme token, and no local radius shadows root.
                   This is a source contract; Chromium proves computed results.

The component set is derived, not listed: `<a>` markup in `wow-site/render/html.py`
and `wow-site/static/suggest.js` yields the class sets the renderer emits, and a
set is only checked once a rule in these sheets gives it a `color`. An anchor
with no colour of its own is an ordinary link and may take the visited colour —
that is what a link is for. Nothing here names a component, so a new one is
checked the first time it paints text.

Specificity is counted as CSS 2.1 does — (ids, classes/attributes/pseudo-classes,
elements), a `:not()` argument counts and the pseudo-class itself does not — and
ties go to source order across the documented load order (tokens, style,
theme-2006, tooltip). Ancestor selectors are not modelled: a rule whose rightmost
compound names the class counts as applying to it. That can only ever make the
gate quieter about a scoped rule, never louder.

Exit 0 clean, 1 findings, 2 a named gap (a sheet is missing, so the gate refuses
to pass on a tree it cannot read).

Run: python3 testing/style_gate.py
     python3 testing/style_gate.py --self-test
     python3 testing/style_gate.py --probe suggest__row
     python3 testing/style_gate.py --json
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "notthott-style-gate/1"
STATIC = "wow-site/static"
# The load order `render/html.py` emits. Source order only decides a tie.
SHEETS = ("tokens.css", "style.css", "theme-2006.css", "tooltip.css")
TOKENS = "tokens.css"
# The two sheets `docs/design-system.md` names as the one place the base
# visited-link rule may live (§3.5 records it; theme-2006 carries the flavour).
BASE_VISITED_SHEETS = {"tokens.css", "theme-2006.css"}
# A sheet that owns its own inside, recorded by the design system (§3.6 lists
# its seven tooltip pairs and §3.7 says no variable carries them). Its literals
# are counted on every run rather than listed, so the exemption is visible.
OWNER_SHEETS = {
    "tooltip.css": "the design system records tooltip.css as owning the "
                   "tooltip's inside: its seven quality colours are contrast "
                   "pairs in §3.6 and §3.7 says no variable carries them",
}
# Literals that are not a token value and are not owned by a sheet. Each is a
# debt with the reason it is still here; an entry that stops occurring is a
# finding, so paying one off removes the line.
LITERAL_EXEMPTIONS = {
    ("style.css", "#1f1c18"): "the /about surface, which is deliberately not the "
                              "2006 skin (Georgia serif on its own paper) and has "
                              "no token in the design system's §3.3 table",
    ("style.css", "#2b2721"): "the /about surface's body prose, same reason",
    ("style.css", "#6b6154"): "the /about surface's signature line, same reason",
    ("theme-2006.css", "#ddd6c4"): "the comment avatar's placeholder disc; no "
                                   "--nt token carries a disc fill",
    ("theme-2006.css", "#b9b2a0"): "the comment avatar's disc border, same reason",
    ("theme-2006.css", "#b9c9b9"): "the comment rate box's border; the box is a "
                                   "control face with no token",
    ("theme-2006.css", "#eef4ea"): "the comment rate box's fill, same reason",
}
# Properties whose literal is geometry, not paint: a mask is an alpha channel,
# so its black is not a colour a visitor sees.
NOT_PAINT = {"mask-image", "-webkit-mask-image", "mask"}
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")
ANCHOR_LINE = re.compile(r'<a[^\n]{0,160}class="([^"]+)"')
ANCHOR_ATTRS = re.compile(r"attrs \+= f?' class=\"([^\"]+)\"")
JS_ANCHOR = re.compile(r'createElement\("a"\)(.{0,240}?)className = "([^"]+)"', re.S)
STATEFUL = re.compile(r":(?!not\b)[a-z-]+")
VISITED = re.compile(r":visited\b")

CASES = ("colour-literals", "visited-optout", "visited-scope", "seam-layer",
         "interaction-seam")
CANARY_LABELS = ("clean-tree", "leak-canary", "optin-canary", "literal-canary",
                 "base-canary", "seam-canary", "seam-alias-canary",
                 "control-radius-canary", "control-local-token-canary",
                 "chrome-radius-canary", "focus-token-canary", "gap-canary")


class Gap(Exception):
    """The tree the gate was asked to read cannot answer it."""


# ------------------------------------------------------------------ parsing

def strip_comments(text):
    """Blank a comment without moving a line: line numbers stay true."""
    return re.sub(r"/\*.*?\*/",
                  lambda m: "\n" * m.group(0).count("\n"),
                  text, flags=re.S)


def _skip_string(text, i):
    quote = text[i]
    i += 1
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == quote:
            return i + 1
        i += 1
    return i


def _match_brace(text, i):
    depth = 0
    while i < len(text):
        ch = text[i]
        if ch in "\"'":
            i = _skip_string(text, i)
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise Gap("an unclosed block in a stylesheet")


def walk_blocks(text, start, end):
    """Yield (prelude, prelude_start, body_start, body_end) for every block."""
    i, marker = start, start
    while i < end:
        ch = text[i]
        if ch in "\"'":
            i = _skip_string(text, i)
            continue
        if ch == "{":
            close = _match_brace(text, i)
            yield text[marker:i], marker, i + 1, close
            i = marker = close + 1
            continue
        if ch in "};":
            i += 1
            marker = i
            continue
        i += 1


def split_top(text, sep):
    parts, depth, start, i = [], 0, 0, 0
    while i < len(text):
        ch = text[i]
        if ch in "\"'":
            i = _skip_string(text, i)
            continue
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
        i += 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def parse_decls(body):
    out = {}
    for part in split_top(body, ";"):
        prop, colon, value = part.partition(":")
        if not colon:
            continue
        prop = prop.strip().lower()
        if not prop:
            continue
        out[prop] = " ".join(value.split())
    return out


def last_compound(selector):
    compound, depth, start, i = "", 0, 0, 0
    while i < len(selector):
        ch = selector[i]
        if ch in "\"'":
            i = _skip_string(selector, i)
            continue
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        elif ch in " >+~" and depth == 0:
            if selector[start:i].strip():
                compound = selector[start:i].strip()
            start = i + 1
        i += 1
    if selector[start:].strip():
        compound = selector[start:].strip()
    return compound


def spec(selector):
    """(ids, classes/attributes/pseudo-classes, elements) — CSS 2.1."""
    ids = len(re.findall(r"#[-\w]+", selector))
    body = re.sub(r"::[-\w]+", "", selector)
    classes = len(re.findall(r"\.[-\w]+", body)) + len(re.findall(r"\[[^\]]*\]", body))
    elements = 0
    pseudo_ids = pseudo_classes = 0
    for name, arg in re.findall(r":(?!:)([-\w]+)(\([^)]*\))?", body):
        if name == "not" and arg:
            inner = spec(arg[1:-1])
            ids += inner[0]
            classes += inner[1]
            elements += inner[2]
        elif name in ("before", "after", "first-line", "first-letter",
                      "selection", "placeholder"):
            elements += 1
        else:
            pseudo_classes += 1
    for part in re.split(r"[ >+~]+", body):
        if re.match(r"[a-zA-Z][-\w]*", part):
            elements += 1
    return (ids, classes + pseudo_classes, elements)


def fmt_spec(value):
    return ",".join(str(n) for n in value)


def parse_sheet(text, filename, sheet_order, start=0, end=None):
    """Every style rule in one sheet, at-rules unwrapped, order preserved."""
    rules = []
    end = len(text) if end is None else end
    for prelude, pstart, bstart, bend in walk_blocks(text, start, end):
        head = prelude.strip()
        if head.startswith("@"):
            name = head.split()[0].lower()
            if name in ("@media", "@supports", "@layer", "@container"):
                rules.extend(parse_sheet(text, filename, sheet_order, bstart, bend))
            continue
        if not head:
            continue
        line = text.count("\n", 0, pstart) + 1
        decls = parse_decls(text[bstart:bend])
        for selector in split_top(head, ","):
            compound = last_compound(selector)
            tag = re.match(r"[a-zA-Z][-\w]*", compound)
            rules.append({
                "file": filename,
                "line": line,
                "selector": selector,
                "compound": compound,
                "spec": spec(selector),
                "sheet": sheet_order,
                "decls": decls,
                "color": decls.get("color"),
                "classes": frozenset(re.findall(r"\.([-\w]+)", compound)),
                "tag": tag.group(0).lower() if tag else None,
                "has_state": bool(STATEFUL.search(VISITED.sub("", compound))) or "[" in compound,
                "visited": bool(VISITED.search(compound)),
            })
    for index, rule in enumerate(rules):
        rule["order"] = index
    return rules


def load_rules(root):
    sheets, order = {}, 0
    rules = []
    for name in SHEETS:
        path = Path(root) / STATIC / name
        if not path.is_file():
            raise Gap(f"stylesheet missing: {path}")
        text = strip_comments(path.read_text(encoding="utf-8"))
        if "\r\n" in text:
            raise Gap(f"{path} has CRLF line endings; the gate compares bytes")
        sheets[name] = text
        rules.extend(parse_sheet(text, name, order))
        order += 1
    for source in ("wow-site/render/html.py", "wow-site/static/suggest.js"):
        path = Path(root) / source
        if not path.is_file():
            raise Gap(f"markup source missing: {path}")
    return sheets, rules


# ------------------------------------------------------------- components

def anchor_sets(root):
    """The distinct static class sets the renderer emits on an `<a>`."""
    found = set()
    for source in ("wow-site/render/html.py", "wow-site/static/suggest.js"):
        text = (Path(root) / source).read_text(encoding="utf-8")
        groups = [m.group(1) for m in ANCHOR_LINE.finditer(text)]
        groups += [m.group(1) for m in ANCHOR_ATTRS.finditer(text)]
        groups += [m.group(2) for m in JS_ANCHOR.finditer(text)]
        for group in groups:
            tokens = [t for t in group.split() if "{" not in t and "}" not in t]
            if tokens:
                found.add(frozenset(tokens))
    return sorted(found, key=lambda s: (len(s), sorted(s)))


def _applies(rule, classes, visited):
    if rule["classes"]:
        if not rule["classes"] <= classes:
            return False
    elif rule["selector"].strip() != rule["compound"]:
        # An ancestor-scoped rule that names no class of the component paints
        # some anchor somewhere; ancestry is not modelled, so it is not
        # attributable to this component.
        return False
    if rule["tag"] not in (None, "a", "*"):
        return False
    if visited:
        return not rule["has_state"] or rule["visited"]
    return not rule["has_state"] and not rule["visited"]


def _winner(rules):
    return max(rules, key=lambda r: (r["spec"], r["sheet"], r["order"]))


def _norm_colour(value):
    return " ".join((value or "").split()).lower()


BASE_SELECTOR = "a"


def resolve(rules, classes):
    """The resting and visited winner for one anchor class set."""
    plain = [r for r in rules if _applies(r, classes, visited=False) and r["color"]]
    if not plain:
        return None
    resting = _winner(plain)
    visited_candidates = [r for r in rules if _applies(r, classes, visited=True) and r["color"]]
    visited = _winner(visited_candidates)
    return {
        "resting": resting,
        "visited": visited,
        "own": resting["selector"].strip() not in (BASE_SELECTOR, "*"),
        "same": _norm_colour(resting["color"]) == _norm_colour(visited["color"]),
    }


# ------------------------------------------------------------------- rules

def check_literals(sheets, rules):
    findings, counts = [], {"literal": 0, "token": 0, "exempt": 0, "owned": 0}
    token_values = set()
    for rule in rules:
        if rule["file"] != TOKENS:
            continue
        for prop, value in rule["decls"].items():
            if prop.startswith("--"):
                for literal in HEX.findall(value):
                    token_values.add(normalise_hex(literal))
    used = set()
    for rule in rules:
        for prop, value in rule["decls"].items():
            if prop in NOT_PAINT:
                continue
            literals = HEX.findall(value)
            counts["literal"] += len(literals)
            for literal in literals:
                norm = normalise_hex(literal)
                if rule["file"] == TOKENS:
                    if not prop.startswith("--"):
                        findings.append(_finding(
                            "colour-literals", rule,
                            f"{prop}: {literal} is a literal in tokens.css outside a "
                            f"custom property; the token layer may declare a hex, no "
                            f"rule may paint one"))
                        continue
                    counts["token"] += 1
                    continue
                if norm in token_values:
                    counts["token"] += 1
                    continue
                if rule["file"] in OWNER_SHEETS:
                    counts["owned"] += 1
                    continue
                key = (rule["file"], norm)
                if key in LITERAL_EXEMPTIONS:
                    used.add(key)
                    counts["exempt"] += 1
                    continue
                findings.append(_finding(
                    "colour-literals", rule,
                    f"{literal} is not a value any custom property in tokens.css "
                    f"declares, and it is not a declared exemption"))
    for key in sorted(set(LITERAL_EXEMPTIONS) - used):
        findings.append({
            "case": "colour-literals", "file": key[0], "line": 0, "selector": "",
            "message": f"declared exemption {key[1]} in {key[0]} no longer occurs; "
                       f"delete the line or restore the colour",
        })
    counts["token_values"] = len(token_values)
    counts["exemptions"] = len(LITERAL_EXEMPTIONS)
    return findings, counts


def normalise_hex(literal):
    body = literal.lstrip("#").lower()
    if len(body) == 3:
        body = "".join(ch * 2 for ch in body)
    return "#" + body


def check_components(rules, components):
    findings, rows = [], []
    checked = ordinary = 0
    for classes in components:
        result = resolve(rules, classes)
        if result is None:
            continue
        if not result["own"]:
            ordinary += 1
            continue
        checked += 1
        resting, visited = result["resting"], result["visited"]
        row = {
            "classes": sorted(classes),
            "resting": f"{resting['selector']} {{ color: {resting['color']} }} "
                       f"({fmt_spec(resting['spec'])})",
            "visited": f"{visited['selector']} {{ color: {visited['color']} }} "
                       f"({fmt_spec(visited['spec'])})",
            "ok": True,
        }
        if visited["selector"] == resting["selector"]:
            pass
        elif visited["classes"] and visited["visited"]:
            if not result["same"]:
                row["ok"] = False
                findings.append(_finding(
                    "visited-scope", visited,
                    f"{_name(classes)} declares {resting['color']} but its visited "
                    f"rule sets {visited['color']}; a visited rule may restate a "
                    f"component's colour, never change it"))
        else:
            row["ok"] = False
            findings.append(_finding(
                "visited-optout", visited,
                f"{_name(classes)} paints {resting['color']} at "
                f"({fmt_spec(resting['spec'])}) but {visited['selector']} "
                f"({fmt_spec(visited['spec'])}) wins in the visited state with "
                f"{visited['color']}; give the component a :visited rule that "
                f"restates its own colour"))
        rows.append(row)
    return findings, {"components": checked, "ordinary": ordinary, "rows": rows}


def check_scope(rules):
    findings, allowed = [], 0
    for rule in rules:
        if not rule["visited"]:
            continue
        if rule["compound"] == "a:visited" or rule["selector"] == "a:visited":
            if rule["file"] in BASE_VISITED_SHEETS:
                allowed += 1
                continue
            findings.append(_finding(
                "visited-scope", rule,
                f"the base visited-link rule lives in {rule['file']}, but the "
                f"design system documents it in tokens.css and theme-2006.css only"))
            continue
        if not rule["classes"]:
            # `a:visited:hover`, `*:visited`: reach without a component class.
            if rule["file"] not in BASE_VISITED_SHEETS:
                findings.append(_finding(
                    "visited-scope", rule,
                    "a :visited rule with no component class is a second base "
                    "rule; the design system has one"))
            continue
        allowed += 1
    return findings, {"visited_rules": allowed}


def _name(classes):
    return "." + ".".join(sorted(classes))


def _finding(case, rule, message):
    return {
        "case": case,
        "file": rule["file"],
        "line": rule["line"],
        "selector": rule["selector"],
        "message": message,
    }


# The manners layer, and the file that links it. The case checks the wiring,
# not the cascade: the layer is variables-first and migrates no surface, so it
# is deliberately not part of the cascade the other three cases reason about.
SEAM = "tokens-modern.css"
SEAM_LINK = "wow-site/render/html.py"


def _root_vars(css):
    """{name: value} for every custom property declared in a :root block."""
    out = {}
    for block in re.findall(r":root\s*\{([^}]*)\}", css, re.S):
        for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;]+);", block):
            out[m.group(1)] = m.group(2).strip()
    return out


def _used_vars(css):
    return set(re.findall(r"var\((--[\w-]+)", css))


def _is_color(value):
    return bool(re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(|color-mix\(", value))


def _media_block(text, media):
    """The body of the first @media (media) block, braces balanced."""
    m = re.search(r"@media\s*\(\s*" + re.escape(media) + r"\s*\)\s*\{", text)
    if not m:
        return ""
    depth, i = 1, m.end()
    while i < len(text) and depth:
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
        i += 1
    return text[m.end():i - 1]


def check_seam(root):
    root = Path(root)
    seam = root / STATIC / SEAM
    if not seam.is_file():
        return ([{"file": SEAM, "line": 0, "case": "seam-layer", "selector": "*",
                  "message": "the manners layer is not shipped"}],
                {"seam": 0})
    text = seam.read_text(encoding="utf-8")
    findings = []
    if "!important" in text:
        findings.append({"file": SEAM, "line": 0, "case": "seam-layer",
                         "selector": "*",
                         "message": "the layer carries an important flag; it "
                                    "must win by being last, not by flag"})
    if not re.search(r"--nt-radius:\s*4px", text):
        findings.append({"file": SEAM, "line": 0, "case": "seam-layer",
                         "selector": "*",
                         "message": "the layer no longer sets --nt-radius: 4px; "
                                    "the radius scale is its one geometric claim"})
    if not re.search(r"@media\s*\(prefers-color-scheme:\s*dark\)", text):
        findings.append({"file": SEAM, "line": 0, "case": "seam-layer",
                         "selector": "*",
                         "message": "no prefers-color-scheme: dark map; the "
                                    "scheme row of the seam table is unimplemented"})
    html = (root / SEAM_LINK).read_text(encoding="utf-8")
    link = html.find(f"/static/{SEAM}")
    if link == -1:
        findings.append({"file": SEAM_LINK, "line": 0, "case": "seam-layer",
                         "selector": "*",
                         "message": f"the layer is not linked from the page"})
    else:
        tooltip = html.find("/static/tooltip.css")
        if tooltip == -1 or link < tooltip:
            findings.append({"file": SEAM_LINK, "line": 0, "case": "seam-layer",
                             "selector": "*",
                             "message": "the layer must load after the sheets "
                                        "it overrules"})

    # The scheme must reach the platform and the skin, not just the --nt- set.
    server_path = root / "wow-site" / "server.py"
    if server_path.is_file():
        server = server_path.read_text(encoding="utf-8")
        if not re.search(rf'["\']{re.escape(SEAM)}["\']\s*:', server):
            findings.append({"file": "wow-site/server.py", "line": 0,
                             "case": "seam-layer", "selector": "*",
                             "message": "the layer is linked but not registered in the "
                                        "server's static map; it would 404 for every visitor"})
    if not re.search(r"color-scheme:\s*light\s+dark", text):
        findings.append({"file": SEAM, "line": 0, "case": "seam-layer",
                         "selector": "*",
                         "message": "no color-scheme: light dark; the visitor's "
                                    "scheme is not declared to the platform"})
    for decl in ("--bs-border-radius-sm: 3px",
                 "--bs-border-radius: var(--nt-radius)",
                 "--bs-border-radius-lg: 6px",
                 "--bs-border-radius-xl: 6px",
                 "--bs-border-radius-xxl: 6px"):
        if decl not in text:
            findings.append({"file": SEAM, "line": 0, "case": "seam-layer",
                             "selector": "*",
                             "message": f"the radius scale is incomplete: {decl}"})

    lab = root / "lab" / "design" / SEAM
    if lab.is_file() and lab.read_text(encoding="utf-8") != text:
        findings.append({"file": SEAM, "line": 0, "case": "seam-layer",
                         "selector": "*",
                         "message": "the lab copy and the shipped copy differ; "
                                    "they are one design and one ship"})

    # The defect this layer must not repeat: a scheme that maps only --nt-
    # leaves the skin's own palette on its light values. Every colour the skin
    # defines and consumes must be remapped inside the dark block, or the page
    # stays cream with dark components on it.
    skin, used = {}, set()
    for sheet in ("theme-2006.css", "style.css"):
        path = root / STATIC / sheet
        if not path.is_file():
            continue
        css = path.read_text(encoding="utf-8")
        skin.update(_root_vars(css))
        used |= _used_vars(css)
    dark = _media_block(text, "prefers-color-scheme: dark")
    for name in sorted(n for n, v in skin.items()
                       if n in used and _is_color(v)
                       and not re.search(rf"--{re.escape(n[2:])}\s*:", dark)):
        findings.append({"file": SEAM, "line": 0, "case": "seam-layer",
                         "selector": "*",
                         "message": f"the dark block does not remap the skin's "
                                    f"{name}; the scheme leaves that surface on its "
                                    f"light value (the cream-page defect)"})
    return findings, {"seam": 1 if not findings else 0}


# This is a source contract, not a browser substitute: hold the era sheet's
# control/chrome split and reject local knobs that shadow the last-loaded root.
# Runtime acceptance still uses Chromium for both schemes and keyboard focus.
CONTROL_SELECTORS = ("button", ".btn", "input", "select", "textarea", "dialog",
                     '[role="button"]', "button.btn-close")
CHROME_SELECTORS = ("table", "th", "td", ".card", ".comments", ".comment",
                    ".banner", ".notice", ".alert")


def check_interaction_seam(rules):
    findings = []
    for selectors, prop, expected in (
            (CONTROL_SELECTORS, "border-radius", "var(--nt-radius)"),
            (CONTROL_SELECTORS, "min-block-size", "var(--nt-hit)"),
            (CHROME_SELECTORS, "border-radius", "0"),
            (("a:focus-visible", "input:focus-visible", "button:focus-visible",
              "[tabindex]:focus-visible", '[role="button"]:focus-visible'),
             "outline", "var(--nt-focus-width) solid var(--nt-focus)")):
        for selector in selectors:
            candidates = [r for r in rules if r["selector"] == selector
                          and prop in r["decls"]]
            if not candidates or _winner(candidates)["decls"][prop] != expected:
                findings.append({
                    "case": "interaction-seam", "file": "theme-2006.css",
                    "line": 0, "selector": selector,
                    "message": f"{prop} must read {expected}; interaction goes "
                               "modern, chrome stays square",
                })
    for rule in rules:
        if "--nt-radius" in rule["decls"] and rule["selector"] != ":root":
            findings.append(_finding("interaction-seam", rule,
                                     "a local --nt-radius shadows the modern root knob"))
    return findings, {"interaction_contracts": len(CONTROL_SELECTORS) + len(CHROME_SELECTORS)}


def run_checks(root):
    sheets, rules = load_rules(root)
    components = anchor_sets(root)
    findings = []
    counts = {}
    for check in (lambda: check_literals(sheets, rules),
                  lambda: check_components(rules, components),
                  lambda: check_scope(rules),
                  lambda: check_seam(root),
                  lambda: check_interaction_seam(rules)):
        found, extra = check()
        findings.extend(found)
        counts.update({k: v for k, v in extra.items() if k != "rows"})
        counts.setdefault("rows", []).extend(extra.get("rows", []))
    findings.sort(key=lambda f: (f["file"], f["line"], f["case"], f["message"]))
    return findings, counts, rules


def probe(root, name):
    sheets, rules = load_rules(root)
    classes = frozenset(name.lstrip(".").split("."))
    result = resolve(rules, classes)
    if result is None:
        print(f"GAP probe: no rule in these sheets paints .{name} text")
        return 2
    for state in ("resting", "visited"):
        rule = result[state]
        print(f"{state}: {rule['selector']} {{ color: {rule['color']} }} "
              f"({fmt_spec(rule['spec'])}, {rule['file']}:{rule['line']})")
    if not result["own"]:
        print("verdict: PASS — an ordinary link; the visited colour is the point "
              "of a link")
        return 0
    print("verdict: " + ("PASS — the component keeps its colour"
                         if result["visited"]["selector"] == result["resting"]["selector"]
                         or (result["visited"]["visited"] and result["same"])
                         else "FAIL — the visited state repaints it"))
    return 0


# ---------------------------------------------------------------- runner

def report(findings, counts, as_json, root):
    if as_json:
        print(json.dumps({
            "schema": SCHEMA,
            "root": str(root),
            "counts": {k: v for k, v in counts.items() if k != "rows"},
            "components": counts.get("rows", []),
            "findings": findings,
            "ok": not findings,
        }, indent=2, sort_keys=True))
        return 1 if findings else 0
    failures = 0
    for case in CASES:
        problems = [f for f in findings if f["case"] == case]
        if problems:
            failures += len(problems)
            for problem in problems:
                where = f"{problem['file']}:{problem['line']}"
                print(f"FAIL {case}: {where} {problem['selector']} — {problem['message']}")
        elif case == "colour-literals":
            print(f"PASS {case} ({counts.get('literal', 0)} literals: "
                  f"{counts.get('token', 0)} token values, "
                  f"{counts.get('exempt', 0)} declared, "
                  f"{counts.get('owned', 0)} owned by tooltip.css)")
        elif case == "visited-optout":
            print(f"PASS {case} ({counts.get('components', 0)} anchor components "
                  f"paint their own text and keep it; "
                  f"{counts.get('ordinary', 0)} other anchors are ordinary links)")
        elif case == "interaction-seam":
            print(f"PASS {case} ({counts.get('interaction_contracts', 0)} control/chrome "
                  "selectors, root radius knob and focus tokens)")
        elif case == "seam-layer":
            print(f"PASS {case} (wired last after the sheets, no important "
                  f"flag, radius scale and dark map present)")
        else:
            print(f"PASS {case} ({counts.get('visited_rules', 0)} :visited rule(s) "
                  f"allowed: the base rule in tokens.css/theme-2006.css and "
                  f"component opt-outs that restate their colour)")
    if failures:
        print(f"FAIL — {failures} cascade problem(s)")
        return 1
    print("PASS — the cascade, the tokens and the rendered components agree")
    return 0


def _copy_tree(dest):
    for name in SHEETS:
        source = ROOT / STATIC / name
        if not source.is_file():
            raise Gap(f"cannot build a canary tree: {source} is missing")
        target = dest / STATIC / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    for source in ("wow-site/render/html.py", "wow-site/static/suggest.js"):
        target = dest / source
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / source, target)
    seam = ROOT / STATIC / SEAM
    if seam.is_file():
        target = dest / STATIC / SEAM
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(seam, target)
    return dest


def _run_child(root, *extra):
    return subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--root", str(root), *extra],
        capture_output=True, text=True, timeout=120)


def _expect_red(label, root, case, needle=""):
    result = _run_child(root)
    if result.returncode == 0:
        print(f"FAIL {label}: exit 0, the gate did not catch it")
        print(result.stdout.strip()[:600])
        return 1
    if f"FAIL {case}" not in result.stdout:
        print(f"FAIL {label}: red for the wrong reason, {case!r} did not fail")
        print(result.stdout.strip()[:600])
        return 1
    if needle and needle not in result.stdout:
        print(f"FAIL {label}: the finding does not name {needle!r}")
        print(result.stdout.strip()[:600])
        return 1
    print(f"PASS {label}: {case} went red" + (f" and named {needle}" if needle else ""))
    return 0


def _plant(path, pattern, replacement, what):
    text = path.read_text(encoding="utf-8")
    if not re.search(pattern, text, flags=re.M):
        print(f"FAIL canary: {what} is not in {path.relative_to(path.parents[2])}; "
              f"the planted defect cannot be written")
        return False
    path.write_text(re.sub(pattern, replacement, text, count=1, flags=re.M),
                    encoding="utf-8")
    return True


def self_test():
    failures = 0
    canaries = []
    with tempfile.TemporaryDirectory(prefix="style-gate-selftest-") as tmp:
        tmp = Path(tmp)
        clean = _copy_tree(tmp / "clean")
        canaries.append("clean-tree")
        result = _run_child(clean)
        if result.returncode != 0:
            failures += 1
            print("FAIL clean-tree: the unmodified sheets do not pass")
            print(result.stdout.strip()[:900])
        else:
            print("PASS clean-tree: the shipped sheets pass all three rules")

        # 1. The bug this gate exists for: the opt-out is gone, so a:visited
        #    (0,1,1) beats `.suggest__row` (0,1,0) and a visited row is purple.
        leak = _copy_tree(tmp / "leak")
        if _plant(leak / STATIC / "theme-2006.css",
                  r"^\.suggest__row:visited\s*\{[^}]*\}\n", "",
                  "`.suggest__row:visited`"):
            canaries.append("leak-canary")
            failures += _expect_red("leak-canary", leak, "visited-optout",
                                    ".suggest__row")
        else:
            failures += 1

        # 2. An opt-out that changes the component's colour instead of
        #    restating it: the same purple, written on purpose.
        optin = _copy_tree(tmp / "optin")
        with open(optin / STATIC / "theme-2006.css", "a", encoding="utf-8") as handle:
            handle.write("\n.suggest__row:visited { color: var(--link-visited); }\n")
        canaries.append("optin-canary")
        failures += _expect_red("optin-canary", optin, "visited-scope")

        # 3. A colour literal nobody declared.
        literal = _copy_tree(tmp / "literal")
        with open(literal / STATIC / "style.css", "a", encoding="utf-8") as handle:
            handle.write("\n.canary-widget { color: #123456; }\n")
        canaries.append("literal-canary")
        failures += _expect_red("literal-canary", literal, "colour-literals")

        # 4. The base visited rule moved into the layout sheet.
        base = _copy_tree(tmp / "base")
        with open(base / STATIC / "style.css", "a", encoding="utf-8") as handle:
            handle.write("\na:visited { color: var(--link-visited); }\n")
        canaries.append("base-canary")
        failures += _expect_red("base-canary", base, "visited-scope")

        # 6. The layer's one geometric claim: with --nt-radius gone, the
        #    seam case must fail and name it.
        seam_tree = _copy_tree(tmp / "seam")
        if _plant(seam_tree / STATIC / SEAM,
                  r"--nt-radius:\s*4px;",
                  "/* canary: the radius scale is gone */",
                  "the `--nt-radius: 4px` declaration"):
            canaries.append("seam-canary")
            failures += _expect_red("seam-canary", seam_tree, "seam-layer",
                                    "--nt-radius")
        else:
            failures += 1

        # 7. The scheme must reach the skin's own names: with the --paper
        #    alias gone from the layer, the seam case must fail on the
        #    legacy-coverage rule, not on a colour.
        alias = _copy_tree(tmp / "alias")
        if _plant(alias / STATIC / SEAM,
                  r"--paper:\s*var\(--nt-paper\);",
                  "/* canary: the paper alias is gone */",
                  "the `--paper` alias"):
            canaries.append("seam-alias-canary")
            failures += _expect_red("seam-alias-canary", alias, "seam-layer",
                                    "--paper")
        else:
            failures += 1

        # The source split must bite: dead control radius, shadowed root knob,
        # rounded era chrome and the old link-coloured dark focus regression.
        for label, css in (
                ("control-radius-canary", "input { border-radius: 0; }"),
                ("control-local-token-canary", "input { --nt-radius: 0; }"),
                ("chrome-radius-canary", ".comment { border-radius: var(--nt-radius); }"),
                ("focus-token-canary", "a:focus-visible { outline: 2px solid var(--link); }")):
            mutated = _copy_tree(tmp / label)
            with open(mutated / STATIC / "theme-2006.css", "a", encoding="utf-8") as handle:
                handle.write("\n" + css + "\n")
            canaries.append(label)
            failures += _expect_red(label, mutated, "interaction-seam")

        # 5. A tree with no sheets: the gate must name the gap, not pass.
        empty = tmp / "empty"
        empty.mkdir()
        canaries.append("gap-canary")
        result = _run_child(empty)
        if result.returncode != 2 or "GAP" not in result.stdout:
            failures += 1
            print(f"FAIL gap-canary: exit {result.returncode}, expected 2 and a "
                  f"named GAP")
        else:
            print("PASS gap-canary: a tree with no sheets exits 2 and names the gap")

    if tuple(canaries) != CANARY_LABELS:
        failures += 1
        print("FAIL self-test: planted canaries do not match CANARY_LABELS")
        print(f"  executed: {canaries}")
        print(f"  declared: {list(CANARY_LABELS)}")
    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print(f"PASS self-test: every planted defect turned the gate red "
          f"({len(canaries)} cases)")
    return 0


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Audit the CSS cascade without a browser.")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--probe", default="", metavar="CLASS",
                        help="print the resting and visited winner for one class")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        if args.probe:
            return probe(args.root, args.probe)
        findings, counts, _rules = run_checks(args.root)
    except Gap as gap:
        print(f"GAP style_gate: {gap}")
        return 2
    return report(findings, counts, args.json, args.root)


if __name__ == "__main__":
    sys.exit(main())
