"""lua.py — read the Lua table literal a dump is, as data, under hard bounds.

A dump arrives from a stranger's game client, so this reader has one job and no
power: it turns `{ ["key"] = value, ... }` into Python dicts, scalars and lists
of both. Nothing here can execute a line of Lua — there is no `eval`, no
`compile`, no `lupa` and no interpreter — so the threat it is built for is a
file that is expensive to read, not a file that runs code.

Bounds, all enforced while reading rather than checked afterwards:

* `max_chars`    the raw text size (the request also caps the body bytes)
* `max_depth`    table nesting; the reader is iterative, so deep input cannot
                 exhaust the Python stack
* `max_nodes`    every stored value, so a dense file cannot exhaust memory
* `max_entries`  entries in any one table
* `wall_seconds` checked as the reader goes, so a pathological file cannot hold
                 a request open

Each bound raises `Refusal` with one of the `CODES` below. A caller renders the
code; it never has to guess from a message, and a refusal is never a traceback.

The format itself is documented in the addon's `DUMP-FORMAT.md`; this reader is
an independent conforming implementation of that contract, deliberately not an
import of the importer's parser (a module never reaches into another module's
`router/`). `testing/chat_gates.py` holds the two readers to the same fixture.
"""
from __future__ import annotations

import re
import time

# Refusal codes. A page renders the code, so it is part of the contract.
TOO_LARGE = "dump_too_large"
TOO_MANY_CHARACTERS = "dump_too_many_characters"
TOO_DEEP = "dump_too_deep"
TOO_SLOW = "dump_too_slow"
UNPARSEABLE = "dump_unparseable"
NOT_A_TABLE = "dump_not_a_table"
NO_CHARACTERS = "dump_no_characters"

CODES = (TOO_LARGE, TOO_MANY_CHARACTERS, TOO_DEEP, TOO_SLOW, UNPARSEABLE,
         NOT_A_TABLE, NO_CHARACTERS)


class Refusal(Exception):
    """A named refusal: `code` is the contract, `detail` says what was seen."""

    def __init__(self, code, detail):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


class Limits:
    """The caps one read runs under."""

    __slots__ = ("max_chars", "max_depth", "max_nodes", "max_entries",
                 "wall_seconds")

    def __init__(self, max_chars=8 * 1024 * 1024, max_depth=64,
                 max_nodes=200_000, max_entries=100_000, wall_seconds=2.0):
        self.max_chars = max_chars
        self.max_depth = max_depth
        self.max_nodes = max_nodes
        self.max_entries = max_entries
        self.wall_seconds = wall_seconds


ASSIGNMENT = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)[ \t\r\n]*=")
WORD = re.compile(r"(true|false|nil)(?![A-Za-z0-9_])")
NUMBER = re.compile(r"[+-]?(?:0[xX][0-9a-fA-F]+|(?:[0-9]+\.?[0-9]*|\.[0-9]+)"
                    r"(?:[eE][+-]?[0-9]+)?)")
HEX = "0123456789abcdefABCDEF"
SIMPLE_ESCAPES = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r",
                  "t": "\t", "v": "\v", "\\": "\\", '"': '"', "'": "'"}

_ITEM = 0
_SEP = 1
_NO_KEY = object()


class _Frame:
    """One open table: its contents, its auto index, and the key it returns as."""

    __slots__ = ("table", "auto", "state", "key", "pending")

    def __init__(self, key=None):
        self.table = {}
        self.auto = 1
        self.state = _ITEM
        self.key = key        # the key this table is stored under in its parent
        self.pending = None   # the key of the value being read right now


class _Reader:
    def __init__(self, text, limits, clock):
        self.text = text
        self.n = len(text)
        self.i = 0
        self.limits = limits
        self.clock = clock
        self.started = clock()
        self.nodes = 0
        self.steps = 0

    # ------------------------------------------------------------ guards

    def refuse(self, code, detail):
        raise Refusal(code, detail)

    def tick(self):
        self.steps += 1
        if self.steps % 4096 == 0 and self.clock() - self.started > self.limits.wall_seconds:
            self.refuse(TOO_SLOW, f"reading passed the {self.limits.wall_seconds:g}s limit")

    def node(self):
        self.nodes += 1
        if self.nodes > self.limits.max_nodes:
            self.refuse(TOO_LARGE,
                        f"the file holds more than {self.limits.max_nodes:,} values")

    def peek(self):
        if self.i >= self.n:
            self.refuse(UNPARSEABLE, "the file ends in the middle of a value")
        return self.text[self.i]

    # -------------------------------------------------------------- gaps

    def skip_ws(self):
        text, n = self.text, self.n
        while self.i < n:
            char = text[self.i]
            if char in " \t\r\n":
                self.i += 1
            elif text.startswith("--", self.i):
                if text.startswith("--[[", self.i):
                    end = text.find("]]", self.i + 4)
                    if end < 0:
                        self.refuse(UNPARSEABLE, "a block comment is never closed")
                    self.i = end + 2
                else:
                    end = text.find("\n", self.i)
                    self.i = n if end < 0 else end + 1
            else:
                return

    # -------------------------------------------------------------- entry

    def parse(self):
        """The file's one value, with an optional `Name =` in front of it."""
        self.skip_ws()
        match = ASSIGNMENT.match(self.text, self.i)
        if match:
            self.i = match.end()
            self.skip_ws()
        value = self.read_value()
        self.skip_ws()
        if self.i != self.n:
            self.refuse(UNPARSEABLE,
                        f"the file continues past the dump table at offset {self.i}")
        return value

    # -------------------------------------------------------------- values

    def read_value(self):
        """A scalar, or a table driven iteratively so nesting cannot recurse."""
        if self.peek() != "{":
            return self.read_scalar()
        self.i += 1
        stack = [_Frame()]
        while stack:
            self.tick()
            self.skip_ws()
            frame = stack[-1]
            if frame.state == _SEP:
                char = self.peek()
                if char in ",;":
                    self.i += 1
                    frame.state = _ITEM
                    continue
                if char != "}":
                    self.refuse(UNPARSEABLE,
                                f"expected ',' or '}}' at offset {self.i}")
            else:
                char = self.peek()
                if char == "}":
                    self.i += 1
                    stack.pop()
                    if not stack:
                        return frame.table
                    parent = stack[-1]
                    self.store(parent, frame.key, frame.table)
                    parent.state = _SEP
                    continue
                frame.pending = None
                key = self.read_key()
                if key is not _NO_KEY:
                    frame.pending = key
                self.skip_ws()
                if self.peek() == "{":
                    depth = len(stack) + 1
                    if depth > self.limits.max_depth:
                        self.refuse(TOO_DEEP,
                                    f"tables nest deeper than {self.limits.max_depth}")
                    self.i += 1
                    stack.append(_Frame(frame.pending))
                    continue
                self.store(frame, frame.pending, self.read_scalar())
                frame.state = _SEP
                continue
            # Two paths land here with the closing brace unconsumed: an empty
            # table (`{`) and a separator that turned out to be `}`.
            self.i += 1
            stack.pop()
            if not stack:
                return frame.table
            parent = stack[-1]
            self.store(parent, frame.key, frame.table)
            parent.state = _SEP
        raise AssertionError("unreachable")

    def read_key(self):
        """The key in front of a value, or `_NO_KEY` for a positional entry."""
        if self.peek() == "[":
            self.i += 1
            self.skip_ws()
            char = self.peek()
            if char in "\"'":
                key = self.read_string()
            elif self.text.startswith("[[", self.i):
                key = self.read_long_string()
            else:
                match = NUMBER.match(self.text, self.i)
                if not match:
                    self.refuse(UNPARSEABLE,
                                f"a table key at offset {self.i} is not a string or a number")
                key = self.number(match)
                self.i = match.end()
            self.skip_ws()
            if self.peek() != "]":
                self.refuse(UNPARSEABLE, f"expected ']' at offset {self.i}")
            self.i += 1
            self.skip_ws()
            if self.peek() != "=":
                self.refuse(UNPARSEABLE, f"expected '=' after a table key at offset {self.i}")
            self.i += 1
            return key
        match = ASSIGNMENT.match(self.text, self.i)
        if match:
            self.i = match.end()
            return match.group(1)
        return _NO_KEY

    def store(self, frame, key, value):
        if key is None:
            key = frame.auto
            frame.auto += 1
        frame.table[key] = value
        self.node()
        if len(frame.table) > self.limits.max_entries:
            self.refuse(TOO_LARGE,
                        f"a table holds more than {self.limits.max_entries:,} entries")

    def read_scalar(self):
        char = self.peek()
        if char in "\"'":
            return self.read_string()
        if self.text.startswith("[[", self.i):
            return self.read_long_string()
        match = WORD.match(self.text, self.i)
        if match:
            self.i = match.end()
            return {"true": True, "false": False, "nil": None}[match.group(1)]
        match = NUMBER.match(self.text, self.i)
        if not match:
            self.refuse(UNPARSEABLE,
                        f"unexpected text at offset {self.i}: "
                        f"{self.text[self.i:self.i + 24]!r}")
        self.i = match.end()
        return self.number(match)

    def number(self, match):
        raw = match.group(0)
        if raw.lstrip("+-").lower().startswith("0x"):
            try:
                return int(raw, 16)
            except ValueError:
                self.refuse(UNPARSEABLE, f"bad hexadecimal number {raw!r}")
        try:
            value = float(raw)
        except ValueError:
            self.refuse(UNPARSEABLE, f"bad number {raw!r}")
        if value.is_integer() and "." not in raw and "e" not in raw.lower():
            return int(value)
        return value

    def read_string(self):
        quote = self.text[self.i]
        self.i += 1
        out = []
        text, n = self.text, self.n
        while self.i < n:
            char = text[self.i]
            if char == quote:
                self.i += 1
                return "".join(out)
            if char != "\\":
                out.append(char)
                self.i += 1
                continue
            self.i += 1
            if self.i >= n:
                self.refuse(UNPARSEABLE, "a string ends with a lone backslash")
            escape = text[self.i]
            if escape in SIMPLE_ESCAPES:
                out.append(SIMPLE_ESCAPES[escape])
                self.i += 1
            elif escape == "x":
                digits = text[self.i + 1:self.i + 3]
                if len(digits) != 2 or any(digit not in HEX for digit in digits):
                    self.refuse(UNPARSEABLE,
                                f"a string escape at offset {self.i} is not two hex digits")
                out.append(chr(int(digits, 16)))
                self.i += 3
            elif escape == "z":
                self.i += 1
                while self.i < n and text[self.i] in " \t\r\n":
                    self.i += 1
            elif escape.isdigit():
                digits = ""
                while self.i < n and text[self.i].isdigit() and len(digits) < 3:
                    digits += text[self.i]
                    self.i += 1
                code = int(digits)
                if code > 255:
                    self.refuse(UNPARSEABLE, f"a string escape \\{digits} is beyond one byte")
                out.append(chr(code))
            else:
                out.append(escape)
                self.i += 1
        self.refuse(UNPARSEABLE, "a string is never closed")

    def read_long_string(self):
        end = self.text.find("]]", self.i + 2)
        if end < 0:
            self.refuse(UNPARSEABLE, "a long string is never closed")
        value = self.text[self.i + 2:end]
        self.i = end + 2
        return value


def parse(text, limits=None, clock=time.monotonic):
    """`text` -> dicts, lists of dicts, scalars. Raises `Refusal` on any cap."""
    limits = limits or Limits()
    if len(text) > limits.max_chars:
        raise Refusal(TOO_LARGE,
                      f"the file holds {len(text):,} characters, over the "
                      f"{limits.max_chars:,} this reader takes")
    return _Reader(text, limits, clock).parse()
