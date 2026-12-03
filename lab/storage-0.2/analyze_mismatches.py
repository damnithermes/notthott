"""Evidence tool: group reference disagreements by table and field.

Runs the comparison with the volatile fields still included (tooltips, spell
icons, node descriptions) to show why they were excluded from the reference
tables. `run_lab.py` compares only the fields that are facts.

    python3 analyze_mismatches.py
"""
import collections
import sys
from pathlib import Path

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))

from wowlab import dumpio, refbuild  # noqa: E402
from run_lab import dump_order  # noqa: E402

VOLATILE = {
    "items": ["tooltip", "name", "quality", "sell_price", "stats"],
    "spells": ["icon", "name"],
    "talents": ["description", "name", "pos_x", "max_rank"],
    "legacy": ["description", "name", "max_rank"],
    "activities": ["name", "max_players"],
}


def main() -> int:
    paths = sorted(dumpio.dumps(), key=dump_order)
    tables, _ = refbuild.build(paths)
    result = refbuild.verify_against(tables, paths, VOLATILE)
    counts = collections.Counter((m["table"], m["field"]) for m in result["mismatches"])
    print(f"checked {result['checked']}  absent {result['absent']}  mismatches {len(result['mismatches'])}")
    for (table, field), n in counts.most_common():
        print(f"{n:6d}  {table}.{field}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
