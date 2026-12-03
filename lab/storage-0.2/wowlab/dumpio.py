"""Load HermesAddon dumps.

Reuses the production parser in wow-sync/router/scripts/wow_character_sync.py
rather than writing a second one: one dump format, one parser, one place to fix.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any

LAB = Path(__file__).resolve().parent.parent
WORKSPACE = LAB.parent.parent
IMPORTER = WORKSPACE / "wow-sync" / "router" / "scripts" / "wow_character_sync.py"
POLESTAR = WORKSPACE / "wow-sync" / "databases" / "polestar" / "data" / "forever" / "quests.json"


def _load_importer():
    spec = importlib.util.spec_from_file_location("wsync", IMPORTER)
    assert spec is not None and spec.loader is not None, f"cannot load {IMPORTER}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wsync = _load_importer()


def parse_dump(path: Path) -> tuple[dict, dict]:
    return wsync.parse_dump(path)


def quest_db() -> dict[str, Any]:
    return json.loads(POLESTAR.read_text(encoding="utf-8"))


def dumps() -> list[Path]:
    return sorted((LAB / "fixtures" / "dumps").glob("HermesAddon*.lua"))


def as_list(value) -> list:
    if isinstance(value, dict):
        return list(value.values())
    if isinstance(value, list):
        return value
    return []


def num(value, default=None):
    if isinstance(value, bool) or value is None:
        return default
    if isinstance(value, (int, float)):
        return value
    return default


def text(value):
    return value if isinstance(value, str) else None
