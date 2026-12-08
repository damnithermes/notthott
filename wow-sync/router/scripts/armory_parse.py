#!/usr/bin/env python3
"""Parse a WoW Forever armory character page into a state snapshot.

The armory embeds the whole character payload in the page as
`var characterProfileInitialState = {...}`. No browser or JS engine needed:
extract the object literal, json.loads it, map the fields the importer stores.

Public API:
    fetch_html(url) -> str
    extract_initial_state(html) -> dict
    build_snapshot(state, slug, now) -> dict   # same shape as the dump importer
    snapshot_for(name_or_url, now) -> (snapshot, url, page_sha256)

Notes:
- The armory carries identity, gear, professions, specs and stats. It does NOT
  carry a completed-quest log; quest state only comes from a Notthott.lua dump.
- Two-word names must be requested by slug ("saint-durgen"), not by name with a
  space; the site 404s on the encoded space.

Deterministic proof (t_ee7497ce): extraction and snapshot mapping are pure
over a recorded page, so --self-test / --replay / --check-bindings run offline
over a hand-written page fixture and never fetch. The live fetch path
(snapshot_for) still needs the network and names its failures ArmoryError.

  python3 armory_parse.py --self-test
  python3 armory_parse.py --replay testing/fixtures/armory-parse/expected.json
  python3 armory_parse.py --check-bindings
  python3 armory_parse.py --header
"""

import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def et_zone():
    """US Eastern, with a bundled tzfile for hosts that ship no zone database.

    Windows has no /usr/share/zoneinfo and Python only reads the system one
    unless the `tzdata` package is installed. Shipping the single zone we need
    keeps the toolchain dependency-free on every platform, DST included.
    """
    try:
        return ZoneInfo("America/New_York")
    except ZoneInfoNotFoundError:
        tzif = Path(__file__).resolve().parents[1] / "data/tzif/America_New_York"
        return ZoneInfo.from_file(tzif.open("rb"), key="America/New_York")


ET = et_zone()
ARMORY_ROOT = "https://worldofwarcraft.blizzard.com/en-us/forever/us/armory/character"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
MARKER = "var characterProfileInitialState"

SCHEMA = "armory-parse/1"
# Hand-check date of the committed replay fixture, not a clock read. A real
# snapshot's age is its armory lastUpdated plus captured_at_et at fetch time;
# --header fetches nothing, so the capture age there is unrecorded.
CHECKED_AT = "2026-12-08T00:00:00Z"

BINDINGS = {
    "reads": {
        "page_state": {"kind": "source", "varies": True,
                       "why": "the characterProfileInitialState object extracted from the armory page"},
        "slug": {"kind": "request", "varies": True,
                 "why": "the requested character slug the page must match"},
        "now": {"kind": "request", "varies": True,
                "why": "the injected capture instant rendered as captured_at_et (never an ambient clock in proof modes)"},
    },
    "writes": ["captured_at_et", "source", "source_kind", "armory", "identity",
               "specs", "gear", "professions", "stats", "render"],
}


class ArmoryError(Exception):
    pass


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def slug_for(name_or_url):
    """Accept a display name, a slug, or a full armory URL."""
    text = (name_or_url or "").strip()
    if not text:
        raise ArmoryError("empty character name")
    if text.startswith("http://") or text.startswith("https://"):
        m = re.search(r"/armory/character/([^/?#]+)", text)
        if not m:
            raise ArmoryError(f"not an armory character URL: {text}")
        return m.group(1).strip("/")
    return slugify(text)


def fetch_html(url, attempts=3, timeout=30):
    last = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):
                raise ArmoryError(f"no such character on the armory: {url} (HTTP {exc.code})")
            if exc.code >= 500 and attempt + 1 == attempts:
                raise ArmoryError(
                    f"armory did not serve {url} (HTTP {exc.code}); unknown character "
                    "or page error — check the name against the armory in a browser")
            last = exc
        except Exception as exc:  # network hiccups only
            last = exc
        if attempt + 1 < attempts:
            time.sleep(2 ** attempt)
    raise ArmoryError(f"fetch failed after {attempts} tries: {last}")


def _braced_object(text, start):
    """Return the balanced {...} substring starting at text[start] == '{'.

    String-aware so braces inside JSON strings do not end the object.
    """
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
    raise ArmoryError("unbalanced character state object in armory page")


def extract_initial_state(html):
    idx = html.find(MARKER)
    if idx < 0:
        raise ArmoryError("armory page has no characterProfileInitialState (wrong URL or bot wall)")
    brace = html.find("{", idx)
    if brace < 0:
        raise ArmoryError("characterProfileInitialState marker without an object")
    raw = _braced_object(html, brace)
    try:
        state = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ArmoryError(f"character state is not valid JSON: {exc}") from exc
    if not isinstance(state, dict) or not state.get("character"):
        raise ArmoryError("character state is empty")
    return state


def _num(value):
    """Armory wraps numbers as {"type": "...", "value": N} in places."""
    if isinstance(value, dict):
        return value.get("value")
    return value


def _stats(character):
    stats = character.get("stats") or {}
    out = {}
    for row in stats.get("overview") or []:
        slug = row.get("slug")
        if slug:
            out[slug] = _num(row.get("value"))
    return {"overview": out, "basic": stats.get("basic") or {}}


def _gear(character):
    gear = {}
    for slot, item in (character.get("gear") or {}).items():
        if not isinstance(item, dict):
            continue
        quality = item.get("quality") or {}
        gear[slot] = {
            "id": item.get("id"),
            "name": item.get("name"),
            "quality": quality.get("name") if isinstance(quality, dict) else quality,
            "slotName": (item.get("slot") or {}).get("name")
            if isinstance(item.get("slot"), dict) else item.get("slot"),
        }
    return gear


def _professions(character):
    profs = {}
    block = character.get("professions") or {}
    for group in ("primaries", "secondaries"):
        for prof in block.get(group) or []:
            if not isinstance(prof, dict) or not prof.get("name"):
                continue
            tiers = prof.get("tiers") or []
            rank = max((t.get("skillPoints") or 0) for t in tiers) if tiers else None
            max_rank = None
            for tier in tiers:
                if (tier.get("skillPoints") or 0) == rank:
                    max_rank = tier.get("maxSkillPoints")
            profs[prof["name"]] = {
                "skillID": prof.get("id"),
                "rank": rank,
                "maxRank": max_rank,
                "group": group,
            }
    return profs


# `character.render` is the armory's own 3D render: `foreground` is the
# full-body canvas (1600x1200 on Forever, mostly transparent), `foregroundSd`
# the small one. Older payloads carried the same files under `media`; read both
# so a payload shape change does not silently drop the render. The site fetches
# from this URL at import time and caches the cropped PNG; the URL is a fact
# about the snapshot, not something the page hardcodes.
def _render(character):
    render = character.get("render") or {}
    media = character.get("media") or {}

    def url(block, fallback):
        return ((block or {}).get("url") or (media.get(fallback) or {}).get("url"))

    return {
        "main": url(render.get("foreground"), "main-raw"),
        "small": url(render.get("foregroundSd"), "main-sd-raw"),
        "avatar": ((character.get("avatar") or {}).get("url")
                   or (media.get("avatar") or {}).get("url")),
    }


def build_snapshot(state, slug, now=None):
    """Map the armory payload onto the importer's armory-doc shape."""
    now = now or datetime.now(timezone.utc)
    character = state.get("character") or {}
    name = " ".join(p for p in (character.get("name"), character.get("surname")) if p).strip()
    page_slug = character.get("slug") or slug
    if page_slug != slug:
        raise ArmoryError(f"page slug {page_slug!r} does not match requested {slug!r}")

    specs = [s for s in (character.get("specs") or []) if isinstance(s, dict) and s.get("name")]
    specs_by_points = sorted(
        ({"name": s["name"], "points": s.get("spentPoints") or 0} for s in specs),
        key=lambda s: -s["points"],
    )
    guild = character.get("guild") or {}
    last_updated = (character.get("lastUpdatedTimestamp") or {}).get("iso8601")

    snapshot = {
        "captured_at_et": now.astimezone(ET).isoformat(timespec="seconds"),
        "source": f"{ARMORY_ROOT}/{slug}",
        "source_kind": "armory-page",
        "armory": {
            "url": character.get("url"),
            "lastUpdated": last_updated,
            "isOutdated": bool(character.get("isOutdated")),
            "ruleset": (character.get("ruleset") or {}).get("name"),
            "region": character.get("region"),
            "avatar": ((character.get("avatar") or {}).get("url")),
        },
        "identity": {
            "name": name,
            "slug": slug,
            "level": character.get("level"),
            "class": (character.get("class") or {}).get("name"),
            "race": (character.get("race") or {}).get("name"),
            "faction": (character.get("faction") or {}).get("name"),
            "guild": guild.get("name"),
            "region": character.get("region") or "us",
            "ruleset": (character.get("ruleset") or {}).get("name") or "Normal",
            "specsByPoints": specs_by_points,
            "isOutdated": bool(character.get("isOutdated")),
            "lastUpdated": last_updated,
        },
        "specs": [
            {
                "name": s["name"],
                "points": s.get("spentPoints") or 0,
                "blizzardActiveFlag": bool(s.get("active")),
                "talents": [t.get("name") for t in (s.get("talents") or []) if isinstance(t, dict)],
            }
            for s in specs
        ],
        "gear": _gear(character),
        "professions": _professions(character),
        "stats": _stats(character),
        "render": _render(character),
    }
    if list(snapshot) != BINDINGS["writes"]:
        raise ArmoryError(f"snapshot fields drifted from BINDINGS: {list(snapshot)}")
    return snapshot


def snapshot_for(name_or_url, now=None):
    slug = slug_for(name_or_url)
    url = f"{ARMORY_ROOT}/{slug}"
    html = fetch_html(url)
    sha = hashlib.sha256(html.encode("utf-8")).hexdigest()
    snapshot = build_snapshot(extract_initial_state(html), slug, now)
    return snapshot, url, sha


# --- deterministic proof (t_ee7497ce) ---------------------------------------
# Offline over a hand-written page. The fixed instant is injected, never read
# from a clock: 2026-12-08T00:00:00Z is 2026-12-07T19:00:00-05:00 in ET (EST).

FIXED_NOW = datetime(2026, 12, 8, tzinfo=timezone.utc)


def _synthetic_state():
    return {"character": {
        "name": "Test", "surname": "Falcon", "slug": "test-falcon", "level": 50,
        "class": {"name": "Mage"}, "race": {"name": "Human"},
        "faction": {"name": "Alliance"}, "guild": {"name": "Test Guild"},
        "region": "us", "ruleset": {"name": "Normal"},
        "url": "https://example.invalid/test-falcon",
        "lastUpdatedTimestamp": {"iso8601": "2026-12-01T00:00:00Z"},
        "isOutdated": False,
        "specs": [
            {"name": "Fire", "spentPoints": 30, "active": True,
             "talents": [{"name": "Fireball"}]},
            {"name": "Frost", "spentPoints": 10, "talents": []},
        ],
        "gear": {"mainHand": {"id": 123, "name": "Test Staff",
                              "quality": {"name": "Epic"},
                              "slot": {"name": "Main Hand"}}},
        "professions": {"primaries": [
            {"id": 164, "name": "Alchemy",
             "tiers": [{"skillPoints": 300, "maxSkillPoints": 300}]}],
            "secondaries": []},
        "stats": {"overview": [{"slug": "intellect",
                                "value": {"type": "number", "value": 200}}],
                  "basic": {}},
        "render": {"foreground": {"url": "https://example.invalid/img.png"}},
        "avatar": {"url": "https://example.invalid/av.png"},
    }}


def _synthetic_html(state=None):
    state = state if state is not None else _synthetic_state()
    return ("<html><script>var characterProfileInitialState = "
            + json.dumps(state) + ";</script></html>")


def header():
    return {"header": {
        "source": ARMORY_ROOT,
        "build": SCHEMA,
        "generated_at": CHECKED_AT,
        "content_checked_at": CHECKED_AT,
        "capture_age": "unrecorded-without-a-page",
        "age_basis": ("a fetched snapshot carries armory lastUpdatedTimestamp as "
                      "lastUpdated and captured_at_et as the fetch instant; "
                      "--header fetches nothing and invents no age"),
        "bindings": {"reads": {k: v["varies"] for k, v in BINDINGS["reads"].items()},
                     "writes": list(BINDINGS["writes"])},
    }}


def self_test():
    import copy
    checks = 0
    state = extract_initial_state(_synthetic_html())
    assert state == _synthetic_state(), "extraction did not return the page object"
    checks += 1
    snap = build_snapshot(state, "test-falcon", FIXED_NOW)
    ident = snap["identity"]
    assert (ident["name"], ident["level"], ident["class"], ident["faction"]) == \
        ("Test Falcon", 50, "Mage", "Alliance"), ident
    assert ident["specsByPoints"] == [{"name": "Fire", "points": 30},
                                      {"name": "Frost", "points": 10}], ident
    assert snap["gear"]["mainHand"] == {"id": 123, "name": "Test Staff",
                                        "quality": "Epic", "slotName": "Main Hand"}, snap["gear"]
    assert snap["professions"]["Alchemy"] == {"skillID": 164, "rank": 300,
                                              "maxRank": 300, "group": "primaries"}, snap["professions"]
    assert snap["stats"]["overview"] == {"intellect": 200}, snap["stats"]
    assert snap["render"]["main"] == "https://example.invalid/img.png", snap["render"]
    assert snap["captured_at_et"] == "2026-12-07T19:00:00-05:00", snap["captured_at_et"]
    checks += 7
    # Refusals name themselves: slug mismatch and a page with no marker.
    try:
        build_snapshot(state, "other-slug", FIXED_NOW)
        raise AssertionError("slug mismatch did not refuse")
    except ArmoryError:
        pass
    try:
        extract_initial_state("<html>no marker here</html>")
        raise AssertionError("markerless page did not refuse")
    except ArmoryError:
        pass
    checks += 2
    # Planted defect: change the level in the page state. The snapshot must
    # follow; a frozen identity would keep answering 50.
    moved = copy.deepcopy(state)
    moved["character"]["level"] = 51
    assert build_snapshot(moved, "test-falcon", FIXED_NOW)["identity"]["level"] == 51, \
        "planted defect did not reach the answer (frozen identity)"
    checks += 1
    print(f"self-test: {checks} checks passed; 1 planted defect died "
          f"(page level change reached the snapshot)")
    return 0


def replay(path):
    try:
        exp = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"replay: cannot read expectation {path}: {exc}", file=sys.stderr)
        return 2
    if not str(exp.get("source") or "").strip():
        print("replay: expectation carries no source", file=sys.stderr)
        return 2
    now = datetime.fromisoformat(exp["now"].replace("Z", "+00:00"))
    try:
        got = build_snapshot(extract_initial_state(exp["html"]), exp["slug"], now)
    except ArmoryError as exc:
        print(f"replay: {exc}", file=sys.stderr)
        return 1
    want = exp["expected_snapshot"]
    if got != want:
        for key in sorted(set(got) | set(want)):
            if got.get(key) != want.get(key):
                print(f"replay: field {key!r} differs:\n got {got.get(key)!r}\n"
                      f"want {want.get(key)!r}", file=sys.stderr)
        return 1
    print(f"replay: PASS 1 hand-checked snapshot ({len(want)} fields) for {exp['slug']}")
    return 0


def check_bindings():
    import copy
    state = _synthetic_state()
    base = build_snapshot(state, "test-falcon", FIXED_NOW)
    # Payload fields only, per read: a whole-document compare could pass on an
    # unrelated frozen field moving.
    other = copy.deepcopy(state)
    other["character"]["slug"] = "other-falcon"
    moved_slug = build_snapshot(other, "other-falcon", FIXED_NOW)
    assert (base["source"], base["identity"]["slug"]) != \
        (moved_slug["source"], moved_slug["identity"]["slug"]), \
        "slug (request) is bound to a constant"
    leveled = copy.deepcopy(state)
    leveled["character"]["level"] = 51
    assert base["identity"]["level"] != \
        build_snapshot(leveled, "test-falcon", FIXED_NOW)["identity"]["level"], \
        "page_state (source) is bound to a constant"
    later = datetime(2026, 12, 9, tzinfo=timezone.utc)
    assert base["captured_at_et"] != \
        build_snapshot(state, "test-falcon", later)["captured_at_et"], \
        "now (request) is bound to a constant"
    print("check-bindings: PASS 3 varying read(s) reach the answer")
    return 0


def main(argv=None):
    import argparse
    import sys
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("name_or_url", nargs="?",
                    help="armory character name, slug, or page URL (fetches; proof modes are offline)")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--replay", metavar="EXPECTED",
                    help="compare against a hand-checked recorded-page expectation JSON")
    ap.add_argument("--check-bindings", action="store_true")
    ap.add_argument("--header", action="store_true", help="print the provenance header as JSON")
    args = ap.parse_args(argv)

    if args.self_test:
        return self_test()
    if args.check_bindings:
        return check_bindings()
    if args.replay:
        return replay(args.replay)
    if args.header:
        print(json.dumps(header(), sort_keys=True))
        return 0
    if not args.name_or_url:
        ap.error("NAME_OR_URL is required (or a proof mode)")
    try:
        snap, url, sha = snapshot_for(args.name_or_url)
    except ArmoryError as exc:
        print(f"armory_parse: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"url": url, "sha256": sha, "identity": snap["identity"],
                      "gear": len(snap["gear"]), "professions": list(snap["professions"])}, indent=2))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
