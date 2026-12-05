#!/usr/bin/env python3
"""addon_release.py — the Notthott.bot Addon release gate.

Two jobs, one source of truth:

1. **Check.** The TOC is the addon's manifest. Every file it lists must exist,
   every file shipped in the addon folder must be listed (or be a file the
   client reads by name, like `Bindings.xml`), the version in Core.lua must
   match the TOC, and the GPL attribution Piekasz's licence requires must be
   intact in the TOC, the NOTICE, the README and every source header.

2. **Build.** With `--build`, write `dist/Notthott.bot-Addon-<version>.zip`
   whose member set is exactly the TOC's files plus the archive-root documents.
   The client rejects an addon archive with loose files at the root, so the
   addon folder is the only directory in the zip.

Why the "exactly" is spelled out in two sets: inside `HermesAddon/` the payload
is the TOC and the files it lists, and nothing else — that is the check that
catches a section file added to the tree but never registered. At the archive
root sit `NOTICE`, `LICENSE`, `README.md` and `DUMP-FORMAT.md`, because GPL
distribution requires the licence and the notice to travel with the payload.
Any other member — a stray `.DS_Store`, an editor backup, a test file — fails.

Run from anywhere:

    python3 testing/addon_release.py              # checks only
    python3 testing/addon_release.py --build      # checks, then the zip
    python3 testing/addon_release.py --self-test  # prove the checks catch defects

Exit 0 clean, 1 on any failure.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORK = ROOT / "wow-character" / "router" / "hermes-addon"
ADDON_DIR = FORK / "HermesAddon"
TOC_NAME = "HermesAddon.toc"
SAVEDVARS = "HermesAddonDB"

# Documents at the archive root, beside the addon folder. GPL distribution
# requires the licence and notice to travel with the payload.
ROOT_DOCS = ("NOTICE", "LICENSE", "README.md", "DUMP-FORMAT.md")


def doc_path(root: Path, fork: Path, name: str) -> Path:
    """Where a root document lives. The licence is the repository's, not a copy."""
    if name == "LICENSE":
        return root / "LICENSE"
    return fork / name

# Files the client reads by their fixed name, so the TOC never lists them.
IMPLICIT_FILES = {"Bindings.xml"}

UPSTREAM_AUTHOR = "Piekasz"
UPSTREAM_HANDLE = "Piekario"
UPSTREAM_URL = "github.com/Piekario/wow-mcp"
LICENCE_ID = "GPL-3.0-or-later"
TITLE = "Notthott.bot Addon"
COMMAND = "/notthott"

SPDX_LINE = "SPDX-License-Identifier: " + LICENCE_ID


# ------------------------------------------------------------------ TOC parsing

def read_toc(toc: Path):
    """Return (directives, files) from a TOC.

    Directives are the `## Key: value` lines, keyed without the leading `## `.
    Files are the payload lines in load order, with backslashes normalised —
    the TOC writes Windows separators and the tree does not.
    """
    text = toc.read_text(encoding="utf-8")
    directives, files = {}, []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") and not line.startswith("##"):
            continue
        if line.startswith("##"):
            key, _, value = line[2:].partition(":")
            directives[key.strip()] = value.strip()
        elif not line.startswith("#"):
            files.append(line.replace("\\", "/"))
    return directives, files


def lua_interpreter():
    """A Lua 5.1 compiler, or None. WoW's parser is 5.1-derived."""
    for name in ("luac5.1", "luac5.4", "luac", "luajit"):
        found = shutil.which(name)
        if found:
            return found
    return None


def lua_runner():
    """A Lua interpreter, or None. `luac` compiles; it cannot run the check."""
    for name in ("lua5.1", "lua", "luajit"):
        found = shutil.which(name)
        if found:
            return found
    return None


INSTALL_ID_SCRIPT = ROOT / "testing" / "addon_install_id.lua"
SPAWN_PINS_SCRIPT = ROOT / "testing" / "addon_spawn_pins.lua"


def check_install_id(addon_dir: Path):
    """Run the installation-id contract in a real Lua interpreter.

    The client is not here, so the script stubs the two globals the generator
    reads (`time`, `GetTime`); everything else is the shipped Store.lua. It
    proves the first run writes one 32-hex id into SavedVariables, every later
    call returns it, and two installations do not collide.
    """
    runner = lua_runner()
    if runner is None:
        print("install id: skipped (no Lua interpreter on PATH)", file=sys.stderr)
        return []
    proc = subprocess.run([runner, str(INSTALL_ID_SCRIPT), str(addon_dir)],
                          capture_output=True, text=True, timeout=120)
    if proc.returncode == 0:
        return []
    failed = [line for line in proc.stdout.splitlines() if line.startswith("FAIL")]
    detail = "; ".join(failed) or (proc.stderr or proc.stdout).strip().splitlines()[-1:]
    return [f"install id: {detail}"]


def check_spawn_pins(addon_dir: Path):
    """Run the spawn pin layer against a stubbed client.

    The pins are placed by client geometry no offline check can see, so this is
    the only place the shipped SpawnData.lua and SpawnPins.lua are executed: it
    proves a point lands on the map it was recorded on, follows the map to its
    ancestors, puts a known NPC where the game puts it, and that a creature with
    no recorded spawn draws nothing.
    """
    runner = lua_runner()
    if runner is None:
        print("spawn pins: skipped (no Lua interpreter on PATH)", file=sys.stderr)
        return []
    proc = subprocess.run([runner, str(SPAWN_PINS_SCRIPT), str(addon_dir)],
                          capture_output=True, text=True, timeout=300)
    if proc.returncode == 0:
        return []
    failed = [line for line in proc.stdout.splitlines() if line.startswith("FAIL")]
    detail = "; ".join(failed) or ((proc.stderr or proc.stdout).strip().splitlines() or [""])[-1]
    return [f"spawn pins: {detail}"]


# Magic numbers of the art this addon must never carry: the client draws its own
# maps, and redistributing a BLP or a screenshot of one is a licence problem, not
# a packaging detail.
IMAGE_MAGIC = (
    (b"BLP1", "BLP texture"),
    (b"BLP2", "BLP texture"),
    (b"\x89PNG\r\n\x1a\n", "PNG image"),
    (b"\xff\xd8\xff", "JPEG image"),
    (b"GIF87a", "GIF image"),
    (b"GIF89a", "GIF image"),
    (b"DDS ", "DDS texture"),
    (b"BM", "BMP image"),
)
IMAGE_SUFFIXES = {".blp", ".png", ".jpg", ".jpeg", ".gif", ".tga", ".dds", ".bmp", ".tiff"}


def check_no_media(addon_dir: Path, files):
    """The payload is facts and code: no map art, no client-extracted bytes.

    Every shipped file is either a TOC-listed Lua source or an archive-root
    document, so an image can only arrive by being listed. This refuses one by
    suffix and by content, and refuses a file that carries binary bytes at all —
    which is what an exported client table would look like.
    """
    fails = []
    for rel in list(files) + sorted(IMPLICIT_FILES):
        path = addon_dir / rel
        if not path.is_file():
            continue
        if path.suffix.lower() in IMAGE_SUFFIXES:
            fails.append(f"{rel}: ships an image ({path.suffix}); the client draws its own maps")
            continue
        raw = path.read_bytes()
        head = raw[:16]
        for magic, kind in IMAGE_MAGIC:
            if head.startswith(magic):
                fails.append(f"{rel}: ships a {kind}; the client draws its own maps")
                break
        else:
            if b"\x00" in raw:
                fails.append(f"{rel}: carries binary bytes; the payload is Lua source and text")
    return fails


def check_lua_syntax(addon_dir: Path, files, require=True):
    """Parse every TOC-listed .lua with a real Lua compiler.

    A release gate that cannot see a syntax error ships a broken addon, so a
    missing interpreter fails closed and says how to fix it.
    """
    compiler = lua_interpreter()
    if compiler is None:
        if require:
            return ["no Lua compiler on PATH: install lua5.1 (or pass --no-lua) — "
                    "a release cannot be checked without one"]
        print("lua syntax: skipped (no compiler on PATH)", file=sys.stderr)
        return []

    flag = "-p" if "luac" in Path(compiler).name else "-bl"
    fails = []
    for rel in files:
        if not rel.endswith(".lua"):
            continue
        path = addon_dir / rel
        if not path.is_file():
            continue
        proc = subprocess.run([compiler, flag, str(path)], capture_output=True, text=True)
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout).strip().splitlines()
            fails.append(f"{rel}: does not parse — {detail[0] if detail else 'unknown error'}")
    return fails


# ---------------------------------------------------------------------- checks

def payload_files(addon_dir: Path):
    """Every file the zip would carry for the addon, relative, slash-separated."""
    return sorted(
        p.relative_to(addon_dir).as_posix()
        for p in addon_dir.rglob("*")
        if p.is_file() and not p.name.startswith(".")
    )


def check(root: Path, fork: Path, require_lua=True):
    """Return a list of human-readable failures. Empty means the release is sound."""
    addon_dir = fork / "HermesAddon"
    fails = []
    toc = addon_dir / TOC_NAME

    if not toc.is_file():
        return [f"missing TOC: {toc}"]

    directives, files = read_toc(toc)

    # --- identity -----------------------------------------------------------
    if directives.get("Title") != TITLE:
        fails.append(f"TOC Title is {directives.get('Title')!r}, expected {TITLE!r}")
    if not directives.get("Version"):
        fails.append("TOC has no ## Version")
    if directives.get("SavedVariables") != SAVEDVARS:
        fails.append(
            f"TOC SavedVariables is {directives.get('SavedVariables')!r}, expected "
            f"{SAVEDVARS!r} (renaming invalidates every existing dump and state folder)"
        )

    # --- attribution in the TOC --------------------------------------------
    if directives.get("Author") != f"{UPSTREAM_AUTHOR} (GitHub: {UPSTREAM_HANDLE})":
        fails.append(
            "TOC ## Author must stay "
            f"\"{UPSTREAM_AUTHOR} (GitHub: {UPSTREAM_HANDLE})\" — attribution, not decoration"
        )
    if LICENCE_ID not in directives.get("X-License", ""):
        fails.append(f"TOC ## X-License must name {LICENCE_ID}")

    # --- TOC file list versus the tree -------------------------------------
    for rel in files:
        if not (addon_dir / rel).is_file():
            fails.append(f"TOC lists a file that does not exist: {rel}")

    listed = {TOC_NAME} | set(files) | IMPLICIT_FILES
    orphan = [rel for rel in payload_files(addon_dir) if rel not in listed]
    if orphan:
        fails.append("shipped but not in the TOC (or an implicit file): " + ", ".join(orphan))

    # --- the payload must parse --------------------------------------------
    fails.extend(check_lua_syntax(addon_dir, files, require=require_lua))
    fails.extend(check_install_id(addon_dir))
    fails.extend(check_spawn_pins(addon_dir))

    # --- the payload carries facts, never art ------------------------------
    fails.extend(check_no_media(addon_dir, files))

    # --- version agreement --------------------------------------------------
    core = addon_dir / "Core.lua"
    toc_version = directives.get("Version")
    if core.is_file() and toc_version:
        match = re.search(r'ADDON_VERSION\s*=\s*"([^"]+)"', core.read_text(encoding="utf-8"))
        if not match:
            fails.append("Core.lua has no ADDON_VERSION literal")
        elif match.group(1) != toc_version:
            fails.append(
                f"version drift: TOC says {toc_version}, Core.lua says {match.group(1)}"
            )

    # --- attribution in every source header --------------------------------
    for rel in files:
        if not rel.endswith(".lua"):
            continue
        path = addon_dir / rel
        if not path.is_file():
            continue
        head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:6])
        if SPDX_LINE not in head:
            fails.append(f"{rel}: missing the {SPDX_LINE} header")
        if UPSTREAM_AUTHOR not in head:
            fails.append(f"{rel}: missing the upstream copyright line")

    # --- root documents -----------------------------------------------------
    docs = {}
    for name in ROOT_DOCS:
        path = doc_path(root, fork, name)
        if not path.is_file():
            fails.append(f"missing archive-root document: {name}")
            continue
        docs[name] = path.read_text(encoding="utf-8")

    notice = docs.get("NOTICE", "")
    for needle, why in ((UPSTREAM_AUTHOR, "the upstream author"),
                        (UPSTREAM_HANDLE, "the upstream GitHub handle"),
                        (UPSTREAM_URL, "the upstream repository URL"),
                        (LICENCE_ID, "the licence")):
        if needle not in notice:
            fails.append(f"NOTICE does not name {why} ({needle!r})")

    readme = docs.get("README.md", "")
    for needle, why in ((UPSTREAM_AUTHOR, "the upstream author"),
                        (LICENCE_ID, "the licence"),
                        (COMMAND, "the slash command"),
                        (SAVEDVARS, "the SavedVariables root"),
                        ("Interface/AddOns", "the install path")):
        if needle not in readme:
            fails.append(f"README does not mention {why} ({needle!r})")

    # --- the dump contract is documented ------------------------------------
    spec = docs.get("DUMP-FORMAT.md", "")
    for needle in (SAVEDVARS, "characters", "last", "SavedVariables", "nameFull"):
        if needle not in spec:
            fails.append(f"DUMP-FORMAT.md does not document {needle!r}")

    return fails


# ------------------------------------------------------------------ contract

def lua_blocks(markdown: str):
    """Every ```lua fenced block in a markdown document, in order.

    Only Lua-tagged fences count: a sketch written as ```text is illustration,
    not something a reader is told to paste.
    """
    blocks, current, inside = [], [], False
    for line in markdown.splitlines():
        if line.strip().startswith("```"):
            if inside:
                blocks.append("\n".join(current))
                current, inside = [], False
            else:
                language = line.strip()[3:].strip().lower()
                current, inside = [], language == "lua"
            continue
        if inside:
            current.append(line)
    return blocks


def check_contract(root: Path, fork: Path, keep: bool = False):
    """Prove the documented minimal exporter is enough for the real importer.

    The example in DUMP-FORMAT.md is not decoration: it is extracted from the
    document and fed to the importer exactly as written. If a stranger follows
    the doc and the importer rejects the result, the doc is wrong and this fails.
    """
    importer = root / "wow-sync" / "router" / "scripts" / "wow_character_sync.py"
    doc = fork / "DUMP-FORMAT.md"
    if not importer.is_file():
        return [f"contract check needs the importer at {importer.relative_to(root)}"]
    if not doc.is_file():
        return ["contract check needs DUMP-FORMAT.md"]

    blocks = lua_blocks(doc.read_text(encoding="utf-8"))
    example = next((b for b in blocks if "HermesAddonDB" in b), None)
    if example is None:
        return ["DUMP-FORMAT.md has no HermesAddonDB example block for a stranger to follow"]

    sandbox = Path(tempfile.mkdtemp(prefix="addon-contract-"))
    try:
        state = sandbox / "wow-sync" / "state"
        state.mkdir(parents=True)
        dump = sandbox / "HermesAddon.lua"
        dump.write_text(example + "\n", encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(importer), "--dump", str(dump),
             "--root", str(sandbox), "--no-render", "--force"],
            capture_output=True, text=True, timeout=300,
        )
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout).strip().splitlines()[-3:]
            return [f"DUMP-FORMAT.md's own example does not import: {' | '.join(tail)}"]
        folders = sorted(p.name for p in (sandbox / "wow-character").iterdir()
                         if p.is_dir()) if (sandbox / "wow-character").is_dir() else []
        if not folders:
            return ["DUMP-FORMAT.md's example imported but produced no character folder"]
        # The example names an installation: the importer must record it as the
        # folder's `.install-id`, and nothing else may carry the value.
        install = sandbox / "wow-character" / folders[0] / ".install-id"
        recorded = install.read_text(encoding="utf-8").strip() if install.is_file() else ""
        if recorded != "9f2c41d7b0a85e63c1d4f7a20b93e685":
            return ["DUMP-FORMAT.md's example names an installation but the importer "
                    f"recorded {recorded!r} in .install-id"]
        print(f"contract: the example in DUMP-FORMAT.md imports as {', '.join(folders)}")
        return []
    finally:
        if not keep:
            shutil.rmtree(sandbox, ignore_errors=True)


# ----------------------------------------------------------------------- build

def expected_members(toc_files):
    members = {f"HermesAddon/{TOC_NAME}"}
    members |= {f"HermesAddon/{rel}" for rel in toc_files}
    members |= {f"HermesAddon/{rel}" for rel in IMPLICIT_FILES}
    members |= set(ROOT_DOCS)
    return members


def build(root: Path, fork: Path, out_dir: Path):
    """Write the release zip and return its path, after verifying its members."""
    toc = fork / "HermesAddon" / TOC_NAME
    directives, files = read_toc(toc)
    version = directives["Version"]
    target = out_dir / f"Notthott.bot-Addon-{version}.zip"
    out_dir.mkdir(parents=True, exist_ok=True)

    wanted = expected_members(files)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in sorted(files) + sorted(IMPLICIT_FILES) + [TOC_NAME]:
            src = fork / "HermesAddon" / rel
            zf.write(src, f"HermesAddon/{rel}")
        for name in ROOT_DOCS:
            zf.write(doc_path(root, fork, name), name)

    # Verify what landed, not what we intended to write.
    with zipfile.ZipFile(target) as zf:
        actual = {i.filename for i in zf.infolist() if not i.is_dir()}
    missing = sorted(wanted - actual)
    extra = sorted(actual - wanted)
    if missing or extra:
        target.unlink()
        raise SystemExit(
            f"release zip does not match the TOC: missing={missing} extra={extra}"
        )
    return target, version, len(actual)


# ------------------------------------------------------------------- self-test

def self_test():
    """Plant one defect per class of check and require each to be caught."""
    failures = []

    def fresh():
        tmp = Path(tempfile.mkdtemp(prefix="addon-release-"))
        dst = tmp / "fork"
        shutil.copytree(FORK, dst, ignore=shutil.ignore_patterns("dist", "__pycache__"))
        return dst

    def expect_caught(label, mutate):
        dst = fresh()
        try:
            mutate(dst)
            got = check(ROOT, dst)
            if not got:
                failures.append(f"self-test missed: {label}")
        finally:
            shutil.rmtree(dst.parent, ignore_errors=True)

    def drop_a_listed_file(dst):
        (dst / "HermesAddon" / "Waypoints.lua").unlink()

    def add_an_unlisted_file(dst):
        (dst / "HermesAddon" / "Extra.lua").write_text("-- stray\n", encoding="utf-8")

    def strip_a_header(dst):
        p = dst / "HermesAddon" / "Items.lua"
        lines = p.read_text(encoding="utf-8").splitlines()
        p.write_text("\n".join(lines[2:]) + "\n", encoding="utf-8")

    def drop_credit(dst):
        p = dst / "NOTICE"
        p.write_text(p.read_text(encoding="utf-8").replace("Piekasz", "Anonymous"),
                     encoding="utf-8")

    def break_author(dst):
        p = dst / "HermesAddon" / TOC_NAME
        p.write_text(p.read_text(encoding="utf-8").replace(
            "## Author: Piekasz (GitHub: Piekario)", "## Author: Notthott.bot"),
            encoding="utf-8")

    def drift_version(dst):
        # Read the version the file actually declares instead of pinning a
        # literal: a release bump used to make this mutation a no-op, so the
        # canary silently stopped testing anything.
        p = dst / "HermesAddon" / "Core.lua"
        text = p.read_text(encoding="utf-8")
        current = re.search(r'ADDON_VERSION = "([^"]+)"', text)
        if not current:
            raise AssertionError("Core.lua no longer declares ADDON_VERSION")
        bumped = "9.9.9" if current.group(1) != "9.9.9" else "9.9.8"
        p.write_text(text.replace(current.group(0),
                                  f'ADDON_VERSION = "{bumped}"', 1),
                     encoding="utf-8")

    def lose_contract(dst):
        (dst / "DUMP-FORMAT.md").write_text("# todo\n", encoding="utf-8")

    def break_syntax(dst):
        p = dst / "HermesAddon" / "Timing.lua"
        p.write_text(p.read_text(encoding="utf-8") + "\nlocal broken = {\n", encoding="utf-8")

    def regenerate_every_call(dst):
        p = dst / "HermesAddon" / "Store.lua"
        p.write_text(p.read_text(encoding="utf-8").replace(
            "if isInstallId(saved) then", "if false then"), encoding="utf-8")

    def transpose_the_zone_map(dst):
        # The pins read their fractions off the data; flipping u is the defect that
        # puts every zone pin in the wrong place while still drawing something.
        p = dst / "HermesAddon" / "SpawnPins.lua"
        text = p.read_text(encoding="utf-8")
        needle = "return function(u, v) return u, v end"
        if needle not in text:
            raise AssertionError("SpawnPins.lua no longer has the identity placer")
        p.write_text(text.replace(needle, "return function(u, v) return 1 - u, v end", 1),
                     encoding="utf-8")

    def drop_the_ancestor_walk(dst):
        # A zone pin must follow the map to its continent; without the common
        # ancestor the layer draws nothing rather than something misplaced.
        p = dst / "HermesAddon" / "SpawnPins.lua"
        text = p.read_text(encoding="utf-8")
        needle = "local common = commonAncestor(frameMap, displayMap)"
        if needle not in text:
            raise AssertionError("SpawnPins.lua no longer composes through a common ancestor")
        p.write_text(text.replace(needle, "local common = frameMap", 1), encoding="utf-8")

    def guess_a_pin_without_data(dst):
        # A creature the dump never placed must answer "no recorded spawn", never a
        # pin at a guessed spot.
        p = dst / "HermesAddon" / "SpawnPins.lua"
        text = p.read_text(encoding="utf-8")
        needle = "if not counts then"
        if needle not in text:
            raise AssertionError("SpawnPins.show no longer refuses a creature with no points")
        p.write_text(text.replace(needle, "if false then", 1), encoding="utf-8")

    def ship_map_art(dst):
        # Plant a BLP listed in the TOC: the only rule that can catch it is the one
        # that looks at what a shipped file is made of.
        (dst / "HermesAddon" / "MapArt.blp").write_bytes(b"BLP2" + b"\x00" * 64)
        p = dst / "HermesAddon" / TOC_NAME
        p.write_text(p.read_text(encoding="utf-8").replace(
            "SpawnPins.lua\n", "SpawnPins.lua\nMapArt.blp\n", 1), encoding="utf-8")

    cases = [
        ("a TOC entry with no file", drop_a_listed_file),
        ("a shipped file missing from the TOC", add_an_unlisted_file),
        ("a source header stripped of SPDX", strip_a_header),
        ("NOTICE losing the upstream author", drop_credit),
        ("the TOC Author line rewritten", break_author),
        ("Core.lua version drift", drift_version),
        ("the dump contract gutted", lose_contract),
        ("a file that does not parse", break_syntax),
        ("an install id regenerated on every run", regenerate_every_call),
        ("spawn pins with the zone axes transposed", transpose_the_zone_map),
        ("spawn pins that cannot walk to the continent", drop_the_ancestor_walk),
        ("a creature with no spawn drawing a pin", guess_a_pin_without_data),
        ("map art shipped in the addon", ship_map_art),
    ]
    for label, mutate in cases:
        expect_caught(label, mutate)

    # A clean copy must pass, or every "caught" above is meaningless.
    dst = fresh()
    try:
        clean = check(ROOT, dst)
        if clean:
            failures.append("self-test: a clean copy fails the gate: " + "; ".join(clean))
    finally:
        shutil.rmtree(dst.parent, ignore_errors=True)

    if failures:
        for line in failures:
            print("FAIL", line, file=sys.stderr)
        return 1
    print(f"self-test: {len(cases)} planted defects caught, clean tree passes")
    return 0


# ------------------------------------------------------------------------ main

def main():
    ap = argparse.ArgumentParser(description="Notthott.bot Addon release gate and zip builder")
    ap.add_argument("--build", action="store_true", help="write dist/*.zip after the checks")
    ap.add_argument("--out", default=str(FORK / "dist"), help="output directory for --build")
    ap.add_argument("--self-test", action="store_true", help="plant defects and require each to fail")
    ap.add_argument("--no-lua", action="store_true", help="skip the Lua parse check")
    ap.add_argument("--contract", action="store_true",
                    help="also import DUMP-FORMAT.md's own example through the real importer")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    fails = check(ROOT, FORK, require_lua=not args.no_lua)
    if args.contract and not fails:
        fails.extend(check_contract(ROOT, FORK))
    if fails:
        for line in fails:
            print("FAIL", line, file=sys.stderr)
        print(f"{len(fails)} check(s) failed", file=sys.stderr)
        return 1

    directives, files = read_toc(ADDON_DIR / TOC_NAME)
    print(f"checks passed: {len(files)} TOC entries, version {directives['Version']}")

    if not args.build:
        return 0

    target, version, count = build(ROOT, FORK, Path(args.out))
    print(f"built {target} ({count} members, addon {version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
