#!/usr/bin/env python3
"""design_gate.py — the design system cannot rot.

`docs/design-system.md` is the contract a rendering card is judged against.
Prose that nothing checks is prose that is already wrong, so every rule the
document states in a table is checked here:

  bootstrap-variables  every `--bs-` name the mapping table uses exists in the
                       vendored Bootstrap release. A typo in that column is
                       otherwise invisible until a page looks wrong. **SKIP**
                       (printed, not passed silently) until the release is
                       vendored: `t_efd2d237` owns that registry and the
                       implementation card owns the pin.
  contrast             the AA table's pairs are recomputed here from their two
                       hex values (WCAG 2.x relative luminance). The document's
                       prose is not trusted and carries no ratio column.
  components           every component in the contract is either `shipped` with
                       an evidence token that exists in the markup or the CSS, or
                       `not-yet` naming a card, mirroring `CAPABILITIES.md`. The
                       `not-yet (no card)` form is allowed so debt can be
                       recorded honestly instead of an id being invented; the
                       count is printed on every run.
  surface-map          the document's surface table and the router agree in both
                       directions: every schema `view.SCHEMAS` can draw is a row,
                       every row's schema is one `SCHEMAS` has, and every shipped
                       capability row's route answers the schema the document
                       claims for it.
  theme-important      no `!important` in the site's CSS unless the same line
                       names the Bootstrap rule it defeats. Overriding a
                       framework by selector is the thing the variable mapping
                       exists to avoid, so the exceptions must be visible.

`--self-test` plants one defect per rule in a throwaway tree — a `--bs-` name the
release does not have, a pair under its minimum, evidence that is not in the
markup, a `not-yet` row with neither a card nor the no-card form, a dropped
surface row, a schema id `SCHEMAS` does not have, and a bare `!important` — and
requires each to turn the gate red, beside a clean tree that must pass and a run
with no vendored release that must print SKIP.

Documents and CSS come from `--root` (so a canary can plant a defect); the schema
set comes from this checkout's `wow-site/view.py`, which `capability_gate.py`
already polices.

Exit 0 clean, 1 on any failure.

Run: python3 testing/design_gate.py
     python3 testing/design_gate.py --self-test
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import capability_gate as cg

ROOT = Path(__file__).resolve().parents[1]
DOC = "docs/design-system.md"
STATIC = "wow-site/static"
RENDER = "wow-site/render/html.py"
MANIFEST = "wow-site/CAPABILITIES.md"
SURFACE_HEADER = ("surface", "route", "schema id", "module", "golden")
COMPONENT_HEADER = ("component", "surfaces", "evidence", "status")
CONTRAST_HEADER = ("pair", "foreground", "background", "minimum")
# Schemas the router draws for any path or any module failure. They are error
# states, not surfaces; section 4 owns them as a component.
INFRASTRUCTURE_SCHEMAS = {"not-found", "unavailable"}
CARD_ID = re.compile(r"\bt_[0-9a-f]{8}\b")
BS_DEFINITION = re.compile(r"(--bs-[a-z0-9-]+)\s*:")
BS_REFERENCE = re.compile(r"--bs-[a-z0-9-]+")
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
NO_CARD = "(no card)"
# The sources an evidence token may live in. A token is a selector or a marker
# string the renderer emits; a file path is accepted too.
EVIDENCE_SOURCES = (RENDER, "wow-site/view.py")


# ---------------------------------------------------------------- colour

def _luminance(hex_text):
    body = hex_text.lstrip("#")
    channels = [int(body[i:i + 2], 16) / 255 for i in (0, 2, 4)]

    def linear(value):
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(foreground, background):
    first, second = _luminance(foreground), _luminance(background)
    lighter, darker = max(first, second), min(first, second)
    return (lighter + 0.05) / (darker + 0.05)


# ---------------------------------------------------------------- checks

def check_contrast(ctx):
    failures = []
    rows = cg.find_table(ctx["tables"], CONTRAST_HEADER, "contrast")
    if not rows:
        return ["the contrast table is empty"]
    for row in rows:
        if len(row) != len(CONTRAST_HEADER):
            failures.append(f"{row[:1]!r} has {len(row)} cells, expected "
                            f"{len(CONTRAST_HEADER)}")
            continue
        label, foreground, background, minimum = row
        if not (HEX.match(foreground) and HEX.match(background)):
            failures.append(f"{label!r}: {foreground!r} on {background!r} is not "
                            "a pair of six-digit hex values")
            continue
        try:
            floor = float(minimum)
        except ValueError:
            failures.append(f"{label!r}: minimum {minimum!r} is not a number")
            continue
        ratio = contrast_ratio(foreground, background)
        if ratio < floor:
            failures.append(f"{label!r}: {foreground} on {background} computes "
                            f"{ratio:.2f}:1, under {floor:g}:1")
    ctx["counts"]["contrast"] = len(rows)
    return failures


def _evidence_text(ctx):
    """The markup and CSS an evidence token must appear in, as one string."""
    if "evidence" not in ctx:
        parts = []
        for rel in EVIDENCE_SOURCES:
            path = ctx["root"] / rel
            if path.is_file():
                parts.append(path.read_text(encoding="utf-8", errors="replace"))
        for path in sorted((ctx["root"] / STATIC).glob("*.css")):
            parts.append(path.read_text(encoding="utf-8", errors="replace"))
        ctx["evidence"] = "\n".join(parts)
    return ctx["evidence"]


def check_components(ctx):
    failures = []
    rows = cg.find_table(ctx["tables"], COMPONENT_HEADER, "component contract")
    if not rows:
        return ["the component table is empty"]
    shipped = pending = naked = 0
    markup = _evidence_text(ctx)
    for row in rows:
        if len(row) != len(COMPONENT_HEADER):
            failures.append(f"{row[:1]!r} has {len(row)} cells, expected "
                            f"{len(COMPONENT_HEADER)}")
            continue
        name, _surfaces, evidence, status = row
        if status == "shipped":
            shipped += 1
            if not evidence or evidence == "—":
                failures.append(f"component {name!r} is shipped with no evidence")
            elif not (ctx["root"] / evidence).exists() and evidence not in markup:
                failures.append(f"component {name!r} claims evidence {evidence!r}, "
                                "which is neither a file in the tree nor a token "
                                "in the markup or CSS")
        elif status.startswith("not-yet"):
            if CARD_ID.search(status):
                pending += 1
            elif NO_CARD in status:
                naked += 1
            else:
                failures.append(f"component {name!r} is {status!r}: neither a card "
                                f"id nor {NO_CARD!r}, so nothing will ever build it")
        else:
            failures.append(f"component {name!r} status {status!r} is neither "
                            "shipped nor not-yet")
    ctx["counts"]["components"] = len(rows)
    ctx["counts"]["not-yet"] = pending
    ctx["counts"]["no-card"] = naked
    return failures


def check_surface_map(ctx):
    failures = []
    rows = cg.find_table(ctx["tables"], SURFACE_HEADER, "surface")
    documented = {}
    for row in rows:
        if len(row) != len(SURFACE_HEADER):
            failures.append(f"surface row {row[:1]!r} has {len(row)} cells, "
                            f"expected {len(SURFACE_HEADER)}")
            continue
        surface, route, schema_id, _module, _golden = row
        documented.setdefault(schema_id, []).append((surface, route))

    for schema_id in sorted(documented):
        if schema_id not in ctx["schemas"]:
            failures.append(f"surface {documented[schema_id][0][0]!r} names schema "
                            f"{schema_id!r}, which view.SCHEMAS cannot draw")

    missing = sorted(set(ctx["schemas"]) - INFRASTRUCTURE_SCHEMAS - set(documented))
    for schema_id in missing:
        failures.append(f"schema {schema_id!r} is in view.SCHEMAS with no row in "
                        "the surface table")

    # The manifest is the route table of record; every shipped row must agree
    # with the document about which schema its route answers. A CLI-first row
    # has no route and no surface, so it is not in this agreement.
    manifest = (ctx["root"] / MANIFEST)
    if manifest.is_file():
        tables = cg.parse_tables(manifest.read_text(encoding="utf-8"))
        for row in cg.find_table(tables, cg.MATRIX_HEADER, "capability matrix"):
            if len(row) != len(cg.MATRIX_HEADER) or row[5] != "shipped":
                continue
            capability, _module, _entry, schema_id, route, _status = row
            if route == cg.NO_ROUTE:
                continue
            pairs = documented.get(schema_id, [])
            if not any(pair_route == route for _surface, pair_route in pairs):
                failures.append(f"capability {capability[:40]!r} answers {route!r} "
                                f"with {schema_id!r}; the surface table does not "
                                "say so")
    ctx["counts"]["surfaces"] = len(rows)
    return failures


def _bootstrap_css(ctx):
    explicit = ctx.get("bootstrap")
    if explicit:
        path = Path(explicit)
        return path if path.is_file() else None
    vendor = ctx["root"] / "vendor"
    if not vendor.is_dir():
        return None
    candidates = sorted(vendor.rglob("bootstrap*.css"))
    candidates = [path for path in candidates if not path.name.endswith(".map")]
    return candidates[0] if candidates else None


def check_bootstrap_variables(ctx):
    css = _bootstrap_css(ctx)
    if css is None:
        ctx["counts"]["bootstrap"] = "skip"
        return []
    defined = set(BS_DEFINITION.findall(css.read_text(encoding="utf-8",
                                                      errors="replace")))
    text = ctx["doc_text"]
    references = sorted(set(BS_REFERENCE.findall(text)))
    failures = [f"{name} is not a variable in {css.name} ({len(defined)} defined)"
                for name in references if name not in defined]
    ctx["counts"]["bootstrap"] = len(references)
    ctx["counts"]["bootstrap_css"] = str(css)
    return failures


def check_theme_important(ctx):
    failures = []
    total = 0
    for path in sorted((ctx["root"] / STATIC).glob("*.css")):
        for number, line in enumerate(path.read_text(encoding="utf-8",
                                                     errors="replace").splitlines(), 1):
            if "!important" not in line:
                continue
            total += 1
            comment = line.split("/*", 1)
            named = len(comment) == 2 and ("--bs-" in comment[1] or "." in comment[1])
            if not named:
                failures.append(f"{path.relative_to(ctx['root'])}:{number}: "
                                "!important with no comment naming the Bootstrap "
                                "rule it defeats")
    ctx["counts"]["important"] = total
    return failures


def run_checks(ctx):
    return (
        ("bootstrap-variables", check_bootstrap_variables(ctx)),
        ("contrast", check_contrast(ctx)),
        ("components", check_components(ctx)),
        ("surface-map", check_surface_map(ctx)),
        ("theme-important", check_theme_important(ctx)),
    )


# ---------------------------------------------------------------- context

def load_context(root, bootstrap=None):
    root = Path(root).resolve()
    doc = root / DOC
    text = doc.read_text(encoding="utf-8")
    sys.path.insert(0, str(ROOT / "wow-site"))
    import view  # noqa: E402
    return {
        "root": root,
        "doc_text": text,
        "tables": cg.parse_tables(text),
        "schemas": set(view.SCHEMAS),
        "bootstrap": bootstrap,
        "counts": {},
    }


# ---------------------------------------------------------------- self-test

def _build_tree(base, doc_source=None):
    root = base / "root"
    (root / "wow-site").mkdir(parents=True, exist_ok=True)
    (root / "docs").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(doc_source or (ROOT / DOC), root / DOC)
    shutil.copytree(ROOT / STATIC, root / STATIC,
                    ignore=shutil.ignore_patterns("__pycache__"))
    (root / RENDER).parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / RENDER, root / RENDER)
    shutil.copyfile(ROOT / "wow-site" / "view.py", root / "wow-site" / "view.py")
    shutil.copyfile(ROOT / MANIFEST, root / MANIFEST)
    return root


def _plant(root, filename, old, new, count=1):
    path = root / filename
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"self-test: cannot plant defect, {filename} has no {old!r}")
    path.write_text(text.replace(old, new, count), encoding="utf-8", newline="")


def _drop_line(root, filename, needle):
    path = root / filename
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    kept = [line for line in lines if needle not in line]
    if len(kept) == len(lines):
        raise SystemExit(f"self-test: cannot plant defect, no line matching {needle!r}")
    path.write_text("".join(kept), encoding="utf-8", newline="")


def _append_component_row(root, filename, row):
    """Add a row to the component table of a copy, so a canary can break it.

    The canary must not borrow a live row: the card that pays off the last
    unpaid component deletes the anchor, and the self-test then fails for a
    reason that has nothing to do with the rule it exists to prove. Here the
    canary carries its own debt and breaks that instead.
    """
    path = root / filename
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    header = "| " + " | ".join(COMPONENT_HEADER) + " |"
    for index, line in enumerate(lines):
        if line.strip() == header:
            # header, separator row, then the first data row.
            lines.insert(index + 2, row + "\n")
            path.write_text("".join(lines), encoding="utf-8", newline="")
            return
    raise SystemExit(f"self-test: cannot plant defect, {filename} has no "
                     f"component table header {header!r}")


def _fake_release(root, path):
    """A synthetic Bootstrap release that defines exactly the names the doc uses.

    The pin and the trimming are the implementation card's; what this canary
    proves is that a name the release does not define turns the gate red, which
    is the whole job of rule 1.
    """
    doc_text = (root / DOC).read_text(encoding="utf-8")
    names = sorted(set(BS_REFERENCE.findall(doc_text)))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(":root {\n" + "".join(f"  {name}: initial;\n" for name in names)
                    + "}\n", encoding="utf-8", newline="")
    return names


def _run_child(root, bootstrap=None):
    command = [sys.executable, str(Path(__file__).resolve()), "--root", str(root)]
    if bootstrap:
        command += ["--bootstrap", str(bootstrap)]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    return result.returncode, result.stdout + result.stderr


def _expect_red(label, root, case, bootstrap=None):
    code, output = _run_child(root, bootstrap)
    if code == 0:
        print(f"FAIL {label}: exit 0, the gate did not catch it")
        print(output.strip()[:800])
        return 1
    if f"FAIL {case}" not in output:
        print(f"FAIL {label}: red for the wrong reason, {case!r} did not fail")
        print(output.strip()[:800])
        return 1
    print(f"PASS {label}: {case} went red")
    return 0


CANARY_LABELS = ("bootstrap-skip", "clean-tree", "bootstrap-typo-canary",
                 "contrast-canary", "evidence-canary", "no-card-canary",
                 "surface-drop-canary", "surface-phantom-canary",
                 "important-canary")


def self_test():
    failures = 0
    canaries = []

    def expect_red(label, root, case, bootstrap=None):
        canaries.append(label)
        return _expect_red(label, root, case, bootstrap)

    with tempfile.TemporaryDirectory(prefix="design-gate-selftest-") as tmp:
        tmp = Path(tmp)

        # The clean tree, with no vendored release: it must pass and rule 1 must
        # say SKIP out loud rather than pass quietly.
        canaries.append("bootstrap-skip")
        clean = _build_tree(tmp / "clean")
        code, output = _run_child(clean)
        if code != 0:
            print("FAIL clean-tree: the unmodified documents do not pass")
            print(output.strip()[:800])
            failures += 1
        elif "SKIP bootstrap-variables" not in output:
            print("FAIL bootstrap-skip: no vendored release and the gate did not "
                  "print SKIP")
            print(output.strip()[:800])
            failures += 1
        else:
            canaries.append("clean-tree")
            print("PASS clean-tree: the unmodified documents pass, and rule 1 "
                  "skips without a vendored release")

        # 1. A --bs- name the release does not define.
        root = _build_tree(tmp / "bootstrap")
        release = _fake_release(root, tmp / "release" / "bootstrap.css")
        _plant(root, DOC, release[-1], release[-1] + "-typo")
        failures += expect_red("bootstrap-typo-canary", root, "bootstrap-variables",
                               tmp / "release" / "bootstrap.css")

        # 2. A pair under its minimum.
        root = _build_tree(tmp / "contrast")
        _plant(root, DOC, "| poor on page | `#6b6b6b` |", "| poor on page | `#9d9d9d` |")
        failures += expect_red("contrast-canary", root, "contrast")

        # 3a. Evidence that is in neither the markup nor the CSS.
        root = _build_tree(tmp / "evidence")
        _plant(root, DOC, "| `table.results` | shipped |",
               "| `table.results--nope` | shipped |")
        failures += expect_red("evidence-canary", root, "components")

        # 3b. A not-yet row with neither a card nor the no-card form. The row is
        # synthetic: whether the document still carries unpaid components is not
        # this canary's business, and depending on one made the self-test fail
        # the moment a card paid the last of them off.
        root = _build_tree(tmp / "no-card")
        naked_row = "| `canary-widget` | — | — | not-yet (no card) |"
        _append_component_row(root, DOC, naked_row)
        _plant(root, DOC, naked_row, "| `canary-widget` | — | — | not-yet |")
        failures += expect_red("no-card-canary", root, "components")

        # 4a. A surface row dropped: the router draws a schema the map lacks.
        root = _build_tree(tmp / "surface")
        _drop_line(root, DOC, "| quest detail | `/quest/{id}` |")
        failures += expect_red("surface-drop-canary", root, "surface-map")

        # 4b. A schema id SCHEMAS does not have.
        root = _build_tree(tmp / "phantom")
        _plant(root, DOC, "| `npc-page` |", "| `npc-page-typo` |")
        failures += expect_red("surface-phantom-canary", root, "surface-map")

        # 5. A bare !important in the site's CSS.
        root = _build_tree(tmp / "important")
        with open(root / STATIC / "theme-2006.css", "a", encoding="utf-8") as handle:
            handle.write("\nbody { color: red !important; }\n")
        failures += expect_red("important-canary", root, "theme-important")

    if tuple(canaries) != CANARY_LABELS:
        print("FAIL self-test: planted canaries do not match CANARY_LABELS")
        print(f"  executed: {canaries}")
        print(f"  declared: {list(CANARY_LABELS)}")
        failures += 1

    if failures:
        print(f"FAIL self-test: {failures} canary/canaries not caught")
        return 1
    print("PASS self-test: every planted defect turned the gate red "
          f"({len(canaries)})")
    return 0


# ---------------------------------------------------------------- runner

def parse_args(argv):
    parser = argparse.ArgumentParser(description="Gate the design system.")
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--bootstrap", default="",
                        help="the vendored Bootstrap CSS to check the mapping "
                             "table against; default: the first under <root>/vendor")
    parser.add_argument("--self-test", action="store_true")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.self_test:
        return self_test()
    ctx = load_context(args.root, args.bootstrap or None)

    failures = 0
    for case, problems in run_checks(ctx):
        counts = ctx["counts"]
        note = ""
        if case == "bootstrap-variables" and counts.get("bootstrap") == "skip":
            print("SKIP bootstrap-variables: no Bootstrap release is vendored yet "
                  "(the pin lands in the implementation card)")
        if problems:
            failures += len(problems)
            for problem in problems:
                print(f"FAIL {case}: {problem}")
        else:
            if case == "contrast":
                note = f" ({counts.get('contrast', 0)} pairs recomputed)"
            elif case == "components":
                note = (f" ({counts.get('components', 0)} components: "
                        f"{counts.get('not-yet', 0)} not-yet with a card, "
                        f"{counts.get('no-card', 0)} not-yet with no card)")
            elif case == "surface-map":
                note = f" ({counts.get('surfaces', 0)} surfaces)"
            elif case == "bootstrap-variables":
                note = f" ({counts.get('bootstrap')} names checked against " \
                       f"{Path(counts.get('bootstrap_css', '')).name})"
            elif case == "theme-important":
                note = f" ({counts.get('important', 0)} !important in the site's CSS)"
            if case != "bootstrap-variables" or counts.get("bootstrap") != "skip":
                print(f"PASS {case}{note}")
    if failures:
        print(f"FAIL — {failures} design system problem(s)")
        return 1
    print(f"PASS — the design system, its tokens and the router agree "
          f"({DOC})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
