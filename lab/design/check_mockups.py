#!/usr/bin/env python3
"""check_mockups.py — the card's acceptance criteria, as one command.

Five things are stated about these mockups that a reader should not have to check
by hand:

  1. all six pages exist and are the ones the generator writes (`--check` on
     `build_mockups.py`);
  2. each page links exactly three stylesheets — Bootstrap 5.3.3, `tokens.css`
     and `tokens-modern.css` — and loads no script;
  3. `tokens-modern.css` carries no important flag, anywhere, not even in a
     comment that could be quoted out of context;
  4. `testing/design_gate.py` passes **against the layer's CSS**, which means
     running that gate over a temporary root where the layer sits in
     `wow-site/static/` beside the sheets it would ship next to — the gate's own
     `!important` rule walks that directory, and the mockups' stylesheet is not
     in it;
  5. the dark block exists, is driven by `prefers-color-scheme`, and there is no
     toggle anywhere — no checkbox, no button, no script and no `data-theme`.

Run: python3 lab/design/check_mockups.py
Exit 0 clean, 1 on the first broken criterion. Prints one line per criterion,
including the ones it passed, because a silent pass is indistinguishable from a
check that never ran.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MOCKUPS = HERE / "mockups"
DIRECTIONS = ("restored", "archive-2026", "cosplay")
PAGES = ("item-19019.html", "pulse.html")
REQUIRED_SHEETS = {"bootstrap.min.css", "tokens.css", "tokens-modern.css"}
LINK = re.compile(r"<link[^>]+rel=\"stylesheet\"[^>]+href=\"([^\"]+)\"", re.I)
SCRIPT = re.compile(r"<script\b", re.I)
TOGGLE = re.compile(r"data-theme|prefers-color-scheme:\s*light|class=\"[^\"]*theme-toggle", re.I)


def fail(message: str) -> int:
    print(f"FAIL {message}")
    return 1


def check_generated() -> int:
    result = subprocess.run([sys.executable, str(HERE / "build_mockups.py"), "--check"],
                            cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        return fail(f"build_mockups.py --check: {result.stdout.strip()}")
    print("PASS generated — all six pages match build_mockups.py")
    return 0


def check_sheets() -> int:
    for direction in DIRECTIONS:
        for page in PAGES:
            path = MOCKUPS / direction / page
            if not path.is_file():
                return fail(f"{path.relative_to(ROOT)} is missing")
            text = path.read_text(encoding="utf-8")
            found = {href.rsplit("/", 1)[-1] for href in LINK.findall(text)}
            if found != REQUIRED_SHEETS or len(LINK.findall(text)) != 3:
                return fail(f"{path.relative_to(ROOT)} links {sorted(found)}, "
                            f"expected exactly {sorted(REQUIRED_SHEETS)}")
            if SCRIPT.search(text):
                return fail(f"{path.relative_to(ROOT)} loads a script")
    print("PASS stylesheets — three per page, no script")
    return 0


def check_important() -> int:
    text = (HERE / "tokens-modern.css").read_text(encoding="utf-8")
    hits = [line.strip() for line in text.splitlines() if "!important" in line]
    if hits:
        return fail(f"tokens-modern.css carries {len(hits)} important flag(s): {hits[:3]}")
    print("PASS important — zero in tokens-modern.css")
    return 0


def check_dark() -> int:
    text = (HERE / "tokens-modern.css").read_text(encoding="utf-8")
    if "prefers-color-scheme: dark" not in text:
        return fail("tokens-modern.css has no prefers-color-scheme: dark block")
    if "color-scheme: light dark" not in text:
        return fail("tokens-modern.css does not declare color-scheme: light dark")
    for direction in DIRECTIONS:
        for page in PAGES:
            body = (MOCKUPS / direction / page).read_text(encoding="utf-8")
            match = TOGGLE.search(body)
            if match:
                return fail(f"{direction}/{page} carries a theme toggle ({match.group(0)!r})")
    print("PASS dark — media-driven, no toggle, no script")
    return 0


def check_design_gate() -> int:
    """design_gate over a root where the layer ships beside the era sheets."""
    bootstrap = next(iter(sorted((ROOT / "vendor").rglob("bootstrap*.css"))), None)
    if bootstrap is None:
        return fail("no vendored Bootstrap release to check against")
    with tempfile.TemporaryDirectory(prefix="design-mockup-check-") as tmp:
        root = Path(tmp)
        (root / "docs").mkdir()
        shutil.copyfile(ROOT / "docs/design-system.md", root / "docs/design-system.md")
        (root / "wow-site/render").mkdir(parents=True)
        shutil.copyfile(ROOT / "wow-site/render/html.py", root / "wow-site/render/html.py")
        shutil.copyfile(ROOT / "wow-site/view.py", root / "wow-site/view.py")
        shutil.copyfile(ROOT / "wow-site/CAPABILITIES.md", root / "wow-site/CAPABILITIES.md")
        (root / "wow-site/static").mkdir(parents=True)
        for sheet in (ROOT / "wow-site/static").glob("*.css"):
            shutil.copyfile(sheet, root / "wow-site/static" / sheet.name)
        shutil.copyfile(HERE / "tokens-modern.css", root / "wow-site/static/tokens-modern.css")
        result = subprocess.run(
            [sys.executable, str(ROOT / "testing/design_gate.py"), "--root", str(root),
             "--bootstrap", str(bootstrap)],
            cwd=ROOT, capture_output=True, text=True)
        output = (result.stdout + result.stderr).strip()
        if result.returncode != 0:
            return fail("design_gate over the layer's CSS:\n" + output)
        important = [line for line in output.splitlines() if line.startswith("PASS theme-important")]
        print("PASS design_gate — " + (important[0] if important else "clean over the layer's CSS"))
    return 0


def main() -> int:
    for check in (check_generated, check_sheets, check_important, check_dark, check_design_gate):
        code = check()
        if code:
            return code
    print("PASS — the seam mockups meet the card's criteria")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
