#!/usr/bin/env python3
"""layout_gate.py — the box-tree half of a design review, computed.

`docs/design-system.md` section 6 states the seam: **structure and chrome stay
era; interaction and accessibility go modern.** This gate is what makes the
"chrome stays era" half checkable, because a rule nothing can check is not a
rule.

It reads probe documents produced by `testing/design_capture.py` — one per
surface per viewport — and judges only what a box tree can answer:

  era-radius        a chrome element is rounded; 2006 chrome had square corners
  era-shadow        a chrome element carries a blurred drop shadow; era chrome
                    used a hard edge, not a glow
  era-alpha-border  a chrome border is translucent; era borders were opaque
  overflow-x        content escapes its container horizontally
  broken-image      an <img> that did not load

What it does NOT judge: hierarchy, density, whether a page "feels" 2006. Those
flip with text meaning and player scan priority, so they stay a human or oracle
call with the frame attached. A gate that pretends to judge taste is a gate that
gets switched off.

Modes:
    python3 testing/layout_gate.py --probes DIR        # judge captured probes
    python3 testing/layout_gate.py --self-test         # plant each defect, go red
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

# Elements the capture marks as chrome. The capture decides what is chrome —
# it knows the selector; this gate only holds chrome to the era rules.
ERA = "era"

ALPHA = re.compile(r"(rgba|hsla)\(\s*[^)]*?,\s*([0-9.]+)\s*\)", re.I)


def alpha_of(color: str) -> float:
    """Alpha of a CSS colour, 1.0 when it is opaque or unparseable."""
    text = (color or "").strip().lower()
    if text in {"", "none", "transparent"}:
        return 0.0 if text == "transparent" else 1.0
    match = ALPHA.search(text)
    if match:
        try:
            return float(match.group(2))
        except ValueError:
            return 1.0
    return 1.0


def radius_of(value: str) -> float:
    """The largest corner radius in px; `50%` counts as round."""
    text = (value or "").strip().lower()
    if not text or text in {"0", "0px", "none"}:
        return 0.0
    if text.endswith("%"):
        return 1.0 if float(text[:-1] or 0) > 0 else 0.0
    numbers = [float(n) for n in re.findall(r"-?[0-9.]+", text) or [0.0]]
    return max(numbers) if numbers else 0.0


def shadow_blur(value: str) -> float:
    """Blur radius of a box-shadow, 0 for none or a hard 0-blur ring.

    A `0 0 0 1px` outline is a hard edge and era-legal; `0 10px 26px` is a glow.
    Colours are stripped first — `rgba(0, 0, 0, 0.6)` contains four numbers of its
    own, and reading those as offsets reported a glow as hard.
    """
    text = (value or "").strip()
    if not text or text.lower() == "none":
        return 0.0
    without_colours = re.sub(r"(?:rgba?|hsla?)\([^)]*\)", " ", text)
    blur = 0.0
    for layer in without_colours.split(","):
        numbers = re.findall(r"-?[0-9.]+", layer)
        # offset-x offset-y blur [spread] — the third length is the blur
        if len(numbers) >= 3:
            blur = max(blur, float(numbers[2]))
    return blur


def judge(probe: dict) -> list[dict]:
    """Findings for one probe document. Empty means the box tree is clean."""
    found: list[dict] = []
    surface = probe.get("surface") or "unknown"
    viewport = probe.get("viewport") or "?"
    for element in probe.get("elements") or []:
        sel = element.get("selector") or "?"
        where = f"{surface}@{viewport} {sel}"
        if element.get("era"):
            radius = radius_of(element.get("borderRadius", ""))
            if radius > 0.5:
                found.append({"name": "era-radius", "surface": surface, "selector": sel,
                              "detail": f"{where} is rounded ({element.get('borderRadius')}); "
                                        f"2006 chrome had square corners"})
            blur = shadow_blur(element.get("boxShadow", ""))
            if blur > 0.5:
                found.append({"name": "era-shadow", "surface": surface, "selector": sel,
                              "detail": f"{where} carries a {blur:g}px blurred shadow; "
                                        f"era chrome used a hard edge"})
            for side in ("borderTopColor", "borderLeftColor"):
                colour = element.get(side)
                if colour and 0 < alpha_of(colour) < 0.99:
                    found.append({"name": "era-alpha-border", "surface": surface,
                                  "selector": sel,
                                  "detail": f"{where} has a translucent border "
                                            f"({colour}); era borders were opaque"})
                    break
        # A focusable-but-hidden affordance (the skip link) is collapsed on
        # purpose: 99px of content in a 1px box is the pattern working, not
        # overflow. Interaction going modern is the other half of the seam, so
        # the gate would be wrong to call it a defect.
        if element.get("overflowX") and int(element.get("clientWidth") or 0) > 2:
            found.append({"name": "overflow-x", "surface": surface, "selector": sel,
                          "detail": f"{where} scrolls horizontally "
                                    f"({element.get('scrollWidth')}px content in "
                                    f"{element.get('clientWidth')}px)"})
        if element.get("brokenImage"):
            found.append({"name": "broken-image", "surface": surface, "selector": sel,
                          "detail": f"{where} did not load ({element.get('src')})"})
    return found


def judge_dir(path: Path) -> list[dict]:
    found: list[dict] = []
    for probe_path in sorted(path.glob("**/*.probe.json")):
        try:
            probe = json.loads(probe_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            found.append({"name": "probe-unreadable", "surface": probe_path.name,
                          "selector": "-", "detail": f"{probe_path}: {exc}"})
            continue
        found.extend(judge(probe))
    return found


def run_gap() -> int:
    """main() on a directory holding no probes: must be the named gap, not 0."""
    with tempfile.TemporaryDirectory() as empty:
        return main(["--probes", empty])


def self_test(quiet: bool = False) -> int:
    checks: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        checks.append((name, ok, detail))

    def probe(**element) -> dict:
        return {"surface": "item-868", "viewport": "1280x800",
                "elements": [dict({"selector": ".wow-tooltip"}, **element)]}

    # Clean chrome: square, hard edge, opaque border.
    clean = probe(era=True, borderRadius="0px", boxShadow="none",
                  borderTopColor="rgb(210, 160, 37)", borderLeftColor="rgb(210, 160, 37)")
    check("clean era chrome passes", judge(clean) == [], str(judge(clean)))

    # Each defect, planted one at a time. Every canary must be able to fail.
    for name, element, expected in (
        ("a rounded chrome corner is named", {"borderRadius": "4px"}, "era-radius"),
        ("a blurred chrome shadow is named", {"boxShadow": "rgba(0, 0, 0, 0.6) 0px 10px 26px 0px"},
         "era-shadow"),
        ("a translucent chrome border is named",
         {"borderTopColor": "rgba(210, 160, 37, 0.65)"}, "era-alpha-border"),
        ("horizontal overflow is named", {"overflowX": True, "scrollWidth": 900, "clientWidth": 600},
         "overflow-x"),
        ("an image that did not load is named", {"brokenImage": True}, "broken-image"),
    ):
        base = {"era": True, "borderRadius": "0px", "boxShadow": "none",
                "borderTopColor": "rgb(210, 160, 37)"}
        base.update(element)
        found = judge(probe(**base))
        check(name, any(f["name"] == expected for f in found), str(found))

    # A collapsed focusable element is not overflow: the skip link holds 99px of
    # text in a 1px box on purpose, and calling that a defect is how a gate
    # teaches people to ignore it.
    hidden = probe(era=False, borderRadius="0px", boxShadow="none",
                   borderTopColor="rgb(0, 0, 0)", overflowX=True,
                   scrollWidth=99, clientWidth=1)
    check("an empty probe directory is a gap, not a pass", run_gap() == 2, "")
    check("a collapsed focusable element is not overflow", judge(hidden) == [], str(judge(hidden)))

    # A modern element is allowed to be modern: the seam is per element, not
    # per page. Interaction going modern is the other half of the ruling.
    modern = probe(era=False, borderRadius="6px",
                   boxShadow="rgba(0,0,0,.4) 0px 8px 20px",
                   borderTopColor="rgba(0,0,0,0.2)")
    check("a modern element may be rounded and glowing", judge(modern) == [], str(judge(modern)))

    # A hard 1px ring is era-legal even though it is a box-shadow.
    ring = probe(era=True, borderRadius="0px", boxShadow="rgb(0, 0, 0) 0px 0px 0px 1px",
                 borderTopColor="rgb(210, 160, 37)")
    check("a 0-blur ring is not a glow", judge(ring) == [], str(judge(ring)))

    failed = [(n, d) for n, ok, d in checks if not ok]
    if not quiet:
        for name, ok, detail in checks:
            print(f"{'PASS' if ok else 'FAIL'} {name}" + (f" ({detail[:200]})" if detail and not ok else ""))
        print(f"\nself-test: {len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--probes", help="directory of *.probe.json documents")
    parser.add_argument("--json", action="store_true", help="machine-readable findings")
    parser.add_argument("--self-test", action="store_true", help="plant each defect")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.probes:
        print("layout_gate: no --probes directory; nothing judged", file=sys.stderr)
        return 2
    path = Path(args.probes)
    if not path.is_dir():
        print(f"layout_gate: {path} is not a directory", file=sys.stderr)
        return 2
    probes = sorted(path.glob("*.probe.json"))
    if not probes:
        # A directory with no probes is not a page that passed; it is an
        # instrument that never ran. Reporting "0 findings" here is how a gate
        # teaches people to trust silence.
        print(f"layout_gate: no *.probe.json under {path}; the capture step did "
              f"not run, so nothing was judged", file=sys.stderr)
        return 2
    found = judge_dir(path)
    if args.json:
        print(json.dumps({"findings": found}, indent=2))
    else:
        for item in found:
            print(f"{item['name']}: {item['detail']}")
        print(f"layout_gate: {len(found)} finding(s) across {path}")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
