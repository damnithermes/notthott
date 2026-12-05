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
  carry a completed-quest log; quest state only comes from a HermesAddon.lua dump.
- Two-word names must be requested by slug ("saint-durgen"), not by name with a
  space; the site 404s on the encoded space.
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

    return {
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


def snapshot_for(name_or_url, now=None):
    slug = slug_for(name_or_url)
    url = f"{ARMORY_ROOT}/{slug}"
    html = fetch_html(url)
    sha = hashlib.sha256(html.encode("utf-8")).hexdigest()
    snapshot = build_snapshot(extract_initial_state(html), slug, now)
    return snapshot, url, sha


if __name__ == "__main__":  # tiny manual check
    import sys
    snap, url, sha = snapshot_for(sys.argv[1])
    print(json.dumps({"url": url, "sha256": sha, "identity": snap["identity"],
                      "gear": len(snap["gear"]), "professions": list(snap["professions"])}, indent=2))
