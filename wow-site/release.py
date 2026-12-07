"""release.py — the footer's release identity, projected once from two files.

The footer names the release this tree declares: the last tag and the pinned
next one. Neither is typed into the renderer. `VERSION` owns the number and
`RELEASES/NAMES.md` owns the lore names; this module joins them to
`data/release.json`, which is committed. The page reads the projection and
nothing else: a request never parses markdown, and a version line cannot be
hand-written beside the files it claims to render. `--check` refuses a
projection that has drifted from either source, and `testing/site_gates.py`
runs it, so a VERSION bump that forgets the rebuild is a red gate rather than a
footer that quietly disagrees with the release.

The pinned next release is the one row in NAMES.md whose rationale opens with
"Pinned, not yet tagged." The word is checked, not inferred from position: a
registry with two pinned rows, no pinned row, or a pinned row that is not newer
than the current tag is refused with the reason.

Run:

    python3 wow-site/release.py --check       # projection matches both sources
    python3 wow-site/release.py --write       # rebuild it (a deliberate edit)
    python3 wow-site/release.py --self-test   # planted defects refuse
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parent
ROOT = MODULE_DIR.parent
VERSION = ROOT / "VERSION"
NAMES = ROOT / "RELEASES" / "NAMES.md"
PROJECTION = MODULE_DIR / "data" / "release.json"

VERSION_KEY = "VERSION"
NAMES_KEY = "RELEASES/NAMES.md"
SCHEMA = "notthott-release/1"
PINNED = "Pinned, not yet tagged."
VERSION_RE = re.compile(r"\d+\.\d+\.\d+")
TAG_RE = re.compile(r"v\d+\.\d+\.\d+")


class ReleaseError(ValueError):
    """A source the projection cannot be built from, named by its file."""


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _plain(cell):
    text = cell.strip()
    while len(text) > 1 and text[0] == text[-1] and text[0] in "`*_ ":
        text = text[1:-1].strip()
    return text.replace("`", "")


def _rows(names_text, source):
    """The registry table as {tag: {name, pinned}} — four cells, tagged rows."""
    rows = {}
    for line in names_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) != 4 or all(set(cell) <= set("-: ") for cell in cells):
            continue
        tag = _plain(cells[0])
        if not TAG_RE.fullmatch(tag):
            continue
        name = _plain(cells[1])
        if not name:
            raise ReleaseError(f"{source}: {tag} names no release")
        if tag in rows:
            raise ReleaseError(f"{source}: {tag} appears twice")
        rows[tag] = {"name": name, "pinned": cells[3].startswith(PINNED)}
    if not rows:
        raise ReleaseError(f"{source}: no tagged release rows in the registry")
    return rows


def _key(tag):
    return tuple(int(part) for part in tag[1:].split("."))


def build(version_text, names_text):
    """The projection document for the two sources. Pure: same text, same bytes.

    The source keys are fixed: a projection built from a copied module tree
    still names the same two files it was derived from, so `--check` cannot
    pass on one tree and refuse on another for a reason that is only a path.
    """
    version = version_text.strip()
    if not VERSION_RE.fullmatch(version):
        raise ReleaseError(f"{VERSION_KEY}: {version!r} is not X.Y.Z")
    rows = _rows(names_text, NAMES_KEY)
    tag = "v" + version
    if tag not in rows:
        raise ReleaseError(f"{NAMES_KEY}: no name for the current tag {tag}")
    if rows[tag]["pinned"]:
        raise ReleaseError(
            f"{NAMES_KEY}: {tag} is marked pinned, not the current tag")
    pinned = [candidate for candidate, row in rows.items() if row["pinned"]]
    if len(pinned) != 1:
        raise ReleaseError(
            f"{NAMES_KEY}: expected exactly one pinned next release, found "
            f"{len(pinned)}: {', '.join(sorted(pinned))}")
    if _key(pinned[0]) <= _key(tag):
        raise ReleaseError(
            f"{NAMES_KEY}: pinned {pinned[0]} is not newer than {tag}")
    return {
        "schema": SCHEMA,
        "current": {"version": tag, "name": rows[tag]["name"]},
        "next": {"version": pinned[0], "name": rows[pinned[0]]["name"]},
        "sources": {VERSION_KEY: _sha(version_text),
                    NAMES_KEY: _sha(names_text)},
    }


def footer_line(document):
    """The one sentence the footer draws, from the projection alone."""
    current, following = document["current"], document["next"]
    return (f"Notthott {current['version']} — {current['name']} (last tag)"
            f" · next {following['version']} — {following['name']}")


def projection_text(document):
    return json.dumps(document, indent=2, ensure_ascii=False) + "\n"


def load(path=None):
    """The committed projection, read once per process."""
    source = Path(path) if path is not None else PROJECTION
    document = json.loads(source.read_text(encoding="utf-8"))
    if document.get("schema") != SCHEMA:
        raise ValueError(f"{source}: not a {SCHEMA} projection")
    return document


def check(path=None, version=None, names=None):
    """(ok, message): the committed projection against both sources as they are."""
    projection = Path(path) if path is not None else PROJECTION
    version_path = Path(version) if version is not None else VERSION
    names_path = Path(names) if names is not None else NAMES
    try:
        version_text = version_path.read_text(encoding="utf-8")
        names_text = names_path.read_text(encoding="utf-8")
        expected = projection_text(build(version_text, names_text))
    except (OSError, ReleaseError) as error:
        return False, str(error)
    if not projection.is_file():
        return False, f"no projection at {projection}; run release.py --write"
    committed = projection.read_text(encoding="utf-8")
    if committed == expected:
        return True, "projection matches VERSION and RELEASES/NAMES.md"
    stale = (json.loads(committed).get("sources")
             != json.loads(expected)["sources"]) if committed.strip() else True
    return False, ("the projection is stale" if stale
                   else "the projection does not match what the sources build") + \
        "; run python3 wow-site/release.py --write"


SELF_VERSIONS = ("0.9.1", "0.9.1\n", "0.9", "0.10.0")
SELF_NAMES = """\
# Release names

| Version | Name | Source | Why this release |
|---|---|---|---|
| `v0.9.1` | **Chronormu** | https://example.invalid/Chronormu | The data release. |
| `v0.10.0` | **Norgannon** | https://example.invalid/Norgannon | Pinned, not yet tagged. The inventory work. |
"""


def self_test():
    """Planted defects refuse, for the reason each one names."""
    failures = 0

    def red(label, version_text, names_text, needle):
        nonlocal failures
        try:
            build(version_text, names_text)
        except ReleaseError as error:
            if needle in str(error):
                print(f"PASS {label}: {error}")
            else:
                print(f"FAIL {label}: refused for the wrong reason: {error}")
                failures += 1
        else:
            print(f"FAIL {label}: a planted defect built a projection")
            failures += 1

    good = build(SELF_VERSIONS[1], SELF_NAMES)
    if footer_line(good) != ("Notthott v0.9.1 — Chronormu (last tag)"
                             " · next v0.10.0 — Norgannon"):
        print(f"FAIL footer-line: {footer_line(good)}")
        failures += 1
    else:
        print("PASS footer-line: the projection draws one sentence")

    red("bad-version", SELF_VERSIONS[2], SELF_NAMES, "is not X.Y.Z")
    red("missing-current", SELF_VERSIONS[0],
        SELF_NAMES.replace("| `v0.9.1`", "| `v0.8.0`"), "no name for the current tag")
    red("no-pinned", SELF_VERSIONS[0],
        SELF_NAMES.replace("Pinned, not yet tagged. ", ""), "exactly one pinned")
    red("pinned-not-newer", SELF_VERSIONS[0],
        SELF_NAMES.replace("| `v0.10.0`", "| `v0.9.0`"), "is not newer")
    red("pinned-current", SELF_VERSIONS[0],
        SELF_NAMES.replace("The data release.", "Pinned, not yet tagged. The data release."),
        "is marked pinned")

    # Drift: a projection written from an older registry is refused by --check.
    drifted = SELF_NAMES.replace("Chronormu", "Wrongname")
    expected = projection_text(build(SELF_VERSIONS[1], SELF_NAMES))
    stale = projection_text(build(SELF_VERSIONS[1], drifted))
    if expected == stale:
        print("FAIL drift-canary: a renamed release did not change the projection")
        failures += 1
    else:
        print("PASS drift-canary: a renamed release changes the projection")

    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print("PASS self-test: every planted defect refused (6 canaries)")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--self-test" in argv:
        return self_test()
    if "--write" in argv:
        document = build(VERSION.read_text(encoding="utf-8"),
                         NAMES.read_text(encoding="utf-8"))
        PROJECTION.parent.mkdir(parents=True, exist_ok=True)
        PROJECTION.write_text(projection_text(document), encoding="utf-8")
        print(f"wrote {PROJECTION}: {footer_line(document)}")
        return 0
    ok, message = check()
    print(("PASS - " if ok else "FAIL - ") + message)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
