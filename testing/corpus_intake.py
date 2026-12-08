#!/usr/bin/env python3
"""Mine Ian's in-game WoW questions out of Hermes sessions into corpus candidates.

Reads ~/.hermes/state.db read-only, selects user messages from sessions tied to
this repository (cwd under the repo) or carrying WoW: Forever vocabulary in the
session title or the message itself, keeps the question-shaped lines, and
appends the ones not already represented to

    lab/chat/question-corpus/candidates.jsonl

as {text, session_id, message_ts, source: "hermes-session"}. A watermark file
beside it records the newest message timestamp processed, so a second run over
the same history yields nothing.

Candidates are NOT corpus. testing/question_gate.py reads
testing/fixtures/question-corpus/questions.json and this script never touches
it: rows are promoted only by a reviewed PR (see changelog.d
t_89404c0f-corpus-intake.md for the review card template).

Deterministic: stdlib only, no clock in the mining logic (the default window is
a --since-days lookback against the newest message in the database, not
wall-clock now), no model calls, fixed ordering.

    python3 testing/corpus_intake.py --self-test   # planted fixture, no real db
    python3 testing/corpus_intake.py               # mine since the watermark
    python3 testing/corpus_intake.py --since-days 7 --reset   # re-mine a window
"""

import argparse
import json
import re
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = Path.home() / ".hermes" / "state.db"
DEFAULT_OUT_DIR = ROOT / "lab" / "chat" / "question-corpus"
CORPUS = ROOT / "testing" / "fixtures" / "question-corpus" / "questions.json"
CANDIDATES_NAME = "candidates.jsonl"
WATERMARK_NAME = "candidates.watermark.json"

# Lines that are the harness talking, not Ian asking.
NOISE_PREFIX = ("[kanban]", "[out-of-band", "[cron", "cronjob response", "[system note")

# Question scaffolding, after wow-site/search.py strip_scaffold's precedent:
# peeling the head/tail is how a sentence reduces to the entity it asks about,
# and the peeled form is also the dedupe key, so "where does X drop" and "X
# drop" land on one candidate.
SCAFFOLD_HEAD = (
    "where do i ", "where does ", "where can i ", "where is ", "where are ",
    "where's ", "wheres ", "how do i ", "how do you ", "how much ", "how many ",
    "what level ", "what is ", "what's ", "which ", "who sells ", "who drops ",
    "who has ", "is there ", "can i ", "could i ", "do i ", "does ", "did ",
    "why is ", "why does ", "tell me ", "anyone know ", "quick question ",
    "got both quests ", "so ",
)
SCAFFOLD_TAIL = (
    " drop", " drops", " spawn", " spawns", " come from", " sell", " sells",
    " located", " please", " pls", " thanks", " thank you", " again",
)

# Card-body echoes and engineering meta are not player questions. Pasted card
# text carries markdown and code markers a spoken question never has; meta
# words name the workshop, not the game, and none of them collide with the
# game vocabulary above ("vendor" stays game-side and is not listed here).
HARD_NOISE = ("`", "http", "**", "://")
META_NOISE = (
    "kanban", "worktree", "cron", "qml", "rpc", "proto", "changelog",
    "fixture", "sqlite", "determinism", "merge", "branch", "commit",
    "pull request", "module", "skill", " repo", "database", "gate",
    "card", "workflow", "lesson",
)

# A lookup head followed by a capitalised name is a game question even with no
# vocabulary hit: "Where is Arcane Runes?" asks about a quest by name.
NAME_LOOKUP = re.compile(r"^(where|who) (is|are) [A-Z]")


# A line is question-shaped when it ends in a question mark or opens with one
# of these interrogative / imperative look-up heads.
QUESTION_HEAD = re.compile(
    r"^(where|wheres|where's|how (much|many|do)|what|which|who|can i|could i|"
    r"is there|are there|do i|does|did|any good|anyone know|show me|tell me|"
    r"find me|got .*\bwhere\b)",
    re.IGNORECASE,
)

# WoW: Forever vocabulary. One hit makes a line WoW-bearing when the session is
# already tied to the repo or the game; two hits (or a zone name) make the line
# stand on its own, which is how a game question asked in an unrelated session
# still counts as a transcript match.
WOW_VOCAB = (
    "quest", "drop", "vendor", "trainer", "train ", " xp", "kill xp", "gold",
    "auction house", " ah ", "disenchant", "transmute", "recipe", "profession",
    "reputation", " rep ", "mount", "dungeon", "raid", "attune", "farm",
    "spawn", "turn in", "turn-in", "flight path", "herb", "ore ", "vein",
    "level", "zone", "chain", "giver", "carcass", "eggs", "blueprint",
    "enchant", "alchemy", "blacksmith", "leatherwork", "tailor", "engineer",
    "cooking", "fishing", "lockpick", "respec", "talent", "glyph", "rune",
    "horde", "alliance", "dual spec", "layer", "ony", "molten core",
)

# Forever's world, both continents. A zone name in a question line is the
# strongest single signal that the question is about the game.
ZONES = (
    "dun morogh", "loch modan", "elwynn", "westfall", "redridge", "duskwood",
    "wetlands", "stranglethorn", "stv", "barrens", "durotar", "mulgore",
    "teldrassil", "darkshore", "ashenvale", "stonetalon", "desolace",
    "feralas", "tanaris", "ungoro", "un'goro", "felwood", "winterspring",
    "moonglade", "azshara", "silithus", "searing gorge", "burning steppes",
    "badlands", "hinterlands", "arathi", "hillsbrad", "alterac", "silverpine",
    "tirisfal", "westfall", "plaguelands", "deadwind", "blasted lands",
    "swamp of sorrows", "dustwallow", "thousand needles", "feralas",
    "blackrock", "scholomance", "stratholme", "dire maul", "zul'farrak",
    "maraudon", "sunken temple", "brd", "ubrs", "lbrs", "deadmines",
    "wailing caverns", "shadowfang", "stockade", "gnomeregan", "razorfen",
    "scarlet monastery", "uldaman", "zul'gurub", "ahn'qiraj", "naxxramas",
    "hyjal", "barrow deeps", "alcaz",
)


def open_readonly(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def normalise(text):
    return " ".join((text or "").split())


def strip_scaffold(text):
    text = normalise(text).rstrip(" ?.!,")
    changed = True
    while changed and text:
        changed = False
        low = text.lower()
        for head in SCAFFOLD_HEAD:
            if low.startswith(head.strip()):
                text = text[len(head.strip()):].strip()
                changed = True
                break
        if changed:
            continue
        for tail in SCAFFOLD_TAIL:
            if low.endswith(tail.strip()):
                text = text[:-len(tail.strip())].strip()
                changed = True
                break
    return normalise(text)


def dedupe_key(text):
    return re.sub(r"[^a-z0-9 ]", "", strip_scaffold(text).lower()).strip()


def vocab_hits(low):
    return sum(1 for term in WOW_VOCAB if term in low)


def zone_hit(low):
    return any(zone in low for zone in ZONES)


def is_noise(line):
    low = line.strip().lower()
    return any(low.startswith(prefix) for prefix in NOISE_PREFIX)


def is_question_shaped(line):
    line = line.strip()
    if not (8 <= len(line) <= 300):
        return False
    if line.endswith("?"):
        return True
    return bool(QUESTION_HEAD.match(line))


def split_lines(content):
    """Question lines inside a user message; one message can hold several."""
    for raw in (content or "").splitlines():
        line = raw.strip().strip('"').strip()
        # Numbered lists ("1. ...") and dashes are still the user's words.
        line = re.sub(r"^[-*\d.)\s>]+", "", line).strip()
        # A question is a sentence: pasted API dumps leave single CamelCase
        # tokens behind ('DoesQuestAwardReputationWithFaction",') that match
        # the question heads by accident.
        if line and len(line.split()) >= 4:
            yield line


def session_is_repo(cwd, repo):
    if not cwd:
        return False
    try:
        return Path(cwd).resolve().is_relative_to(Path(repo).resolve())
    except OSError:
        return False


def session_is_wow(title):
    low = f" {(title or '').lower()} "
    return vocab_hits(low) > 0 or zone_hit(low)


def candidate_lines(content, repo_session, wow_session):
    """Yield question lines from a message that pass the WoW gate.

    A line needs the game in it: one vocabulary hit inside a WoW-tied session,
    two hits (or a zone name) to stand alone anywhere else.
    """
    for line in split_lines(content):
        if is_noise(line) or not is_question_shaped(line):
            continue
        if any(marker in line for marker in HARD_NOISE):
            continue
        low = f" {line.lower()} "
        strong = zone_hit(low) or vocab_hits(low) >= 2 or bool(NAME_LOOKUP.match(line))
        if not strong and any(word in low for word in META_NOISE):
            continue
        if strong or ((repo_session or wow_session) and vocab_hits(low) >= 1):
            yield line


def load_known_keys(corpus_path, candidates_path):
    keys = set()
    if Path(corpus_path).is_file():
        data = json.loads(Path(corpus_path).read_text())
        for row in data.get("questions", []):
            for field in ("quote", "title"):
                key = dedupe_key(row.get(field, ""))
                if key:
                    keys.add(key)
    if Path(candidates_path).is_file():
        for raw in Path(candidates_path).read_text().splitlines():
            try:
                key = dedupe_key(json.loads(raw).get("text", ""))
            except json.JSONDecodeError:
                continue
            if key:
                keys.add(key)
    return keys


def read_watermark(path):
    path = Path(path)
    if not path.is_file():
        return None
    try:
        return float(json.loads(path.read_text())["watermark"])
    except (ValueError, KeyError, json.JSONDecodeError):
        return None


def write_watermark(path, watermark, scanned, found):
    Path(path).write_text(json.dumps(
        {"watermark": watermark, "scanned": scanned, "candidates": found},
        indent=1) + "\n")


def newest_message_ts(conn):
    row = conn.execute("SELECT MAX(timestamp) AS ts FROM messages").fetchone()
    return row["ts"] or 0.0


def mine(db_path, repo, out_dir, since_days=7, reset=False):
    conn = open_readonly(db_path)
    out_dir = Path(out_dir)
    candidates_path = out_dir / CANDIDATES_NAME
    watermark_path = out_dir / WATERMARK_NAME

    watermark = None if reset else read_watermark(watermark_path)
    if watermark is None:
        # Anchor the lookback to the data, not the wall clock, so the same
        # database always mines the same window.
        watermark = newest_message_ts(conn) - since_days * 86400

    rows = conn.execute(
        """
        SELECT m.session_id AS session_id, m.timestamp AS ts, m.content AS content,
               s.cwd AS cwd, s.title AS title
        FROM messages m JOIN sessions s ON s.id = m.session_id
        WHERE m.role = 'user' AND m.timestamp > ? AND m.content IS NOT NULL
        ORDER BY m.timestamp, m.id
        """,
        (watermark,),
    )

    known = load_known_keys(CORPUS, candidates_path)
    found, scanned, max_ts = [], 0, watermark
    for row in rows:
        scanned += 1
        max_ts = max(max_ts, row["ts"])
        repo_session = session_is_repo(row["cwd"], repo)
        wow_session = session_is_wow(row["title"])
        for line in candidate_lines(row["content"], repo_session, wow_session):
            key = dedupe_key(line)
            if not key or key in known:
                continue
            known.add(key)
            found.append({
                "text": normalise(line),
                "session_id": row["session_id"],
                "message_ts": row["ts"],
                "source": "hermes-session",
            })

    out_dir.mkdir(parents=True, exist_ok=True)
    if found:
        with candidates_path.open("a") as fh:
            for item in found:
                fh.write(json.dumps(item) + "\n")
    write_watermark(watermark_path, max_ts, scanned, len(found))
    return found, scanned


def self_test():
    """Plant a session fixture; the WoW question is mined, the rest are not."""
    tmp = Path(tempfile.mkdtemp(prefix="corpus-intake-selftest-"))
    db = tmp / "state.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, cwd TEXT, title TEXT)")
    conn.execute(
        "CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT,"
        " role TEXT, content TEXT, timestamp REAL)")
    home = str(Path.home())
    conn.execute(
        "INSERT INTO sessions VALUES ('wow-session', ?, 'Route to 50')",
        (f"{home}/wow-forever",))
    conn.execute(
        "INSERT INTO sessions VALUES ('foreign-session', ?, 'Qt buttons')",
        (f"{home}/src/240-MP",))
    planted_question = "Where is the Threshadon carcass in Un'Goro?"
    planted = [
        ("wow-session", "user", planted_question, 1000.0),                     # mined
        ("wow-session", "user", "Run the route build again and commit it.", 1001.0),  # not a question
        ("wow-session", "user", "where is the orphan-worktree cleanup path?", 1002.0),  # no game in it
        ("foreign-session", "user", "how do I bind the QML signal?", 1003.0),  # foreign, no game
        ("foreign-session", "user", "what dropped?", 1004.0),                  # weak, foreign: not mined
        ("wow-session", "assistant", planted_question, 1005.0),                # not a user line
        ("wow-session", "user", "Any good disenchanting flips on the auction house right now?", 1006.0),  # mined
        ("wow-session", "user", planted_question, 1007.0),                     # dup of the first
    ]
    conn.executemany(
        "INSERT INTO messages (session_id, role, content, timestamp) VALUES (?,?,?,?)",
        planted)
    conn.commit()
    conn.close()

    out_dir = tmp / "out"
    found, scanned = mine(db, ROOT, out_dir, since_days=9999)
    texts = [item["text"] for item in found]
    failures = []
    if planted_question not in texts:
        failures.append("planted WoW question was not mined")
    if texts.count(planted_question) != 1:
        failures.append("planted WoW question mined more than once (dedupe)")
    if "Any good disenchanting flips on the auction house right now?" not in texts:
        failures.append("planted look-up phrasing without '?' was not mined")
    for banned in ("Run the route build again and commit it.",
                   "where is the orphan-worktree cleanup path?",
                   "how do I bind the QML signal?",
                   "what dropped?"):
        if banned in texts:
            failures.append(f"non-candidate mined: {banned!r}")

    # Watermark: a second run over the same fixture yields nothing.
    again, _ = mine(db, ROOT, out_dir, since_days=9999)
    if again:
        failures.append(f"watermark failed: second run mined {len(again)}")

    # Corpus dedupe: plant a line whose stripped form matches a corpus quote.
    corpus = json.loads(CORPUS.read_text())
    quote = next(q["quote"] for q in corpus["questions"] if q.get("quote"))
    conn = sqlite3.connect(db)
    conn.execute(
        "INSERT INTO messages (session_id, role, content, timestamp) VALUES ('wow-session','user',?,2000.0)",
        (f"So {quote}",))
    conn.commit()
    conn.close()
    third, _ = mine(db, ROOT, out_dir, since_days=9999)
    if any(item["text"].endswith(quote) for item in third):
        failures.append("corpus duplicate was mined as a candidate")

    if failures:
        for failure in failures:
            print(f"FAIL {failure}")
        return 1
    print(f"self-test ok: {len(found)} planted candidates mined, watermark and dedupe hold "
          f"({scanned} rows scanned)")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Mine in-game WoW questions from Hermes sessions into corpus candidates.")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="state.db path (read-only)")
    parser.add_argument("--repo", default=str(ROOT), help="repository root for cwd matching")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR),
                        help="where candidates.jsonl and the watermark live")
    parser.add_argument("--since-days", type=float, default=7,
                        help="lookback window when no watermark exists (default 7)")
    parser.add_argument("--reset", action="store_true",
                        help="ignore the watermark and re-mine the --since-days window")
    parser.add_argument("--self-test", action="store_true", help="run the planted fixture")
    parser.add_argument("--json", action="store_true", help="print candidates as JSON lines")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    try:
        found, scanned = mine(args.db, args.repo, args.out_dir,
                              since_days=args.since_days, reset=args.reset)
    except FileNotFoundError as exc:
        print(f"error: database not found: {exc}", file=sys.stderr)
        return 1

    if args.json:
        for item in found:
            print(json.dumps(item))
    else:
        for item in found:
            print(f"- {item['text']}  (session {item['session_id'][:12]}…, ts {item['message_ts']:.0f})")
    print(f"corpus-intake: {len(found)} new candidate(s) from {scanned} user message(s)",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
