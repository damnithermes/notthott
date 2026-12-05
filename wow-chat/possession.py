"""possession.py — the visitor's claim, kept out of every answer.

An addon build from `0.25.0` up names its installation once, in the dump's
top level (`NotthottInstall`, 32 lowercase hex characters). The importer copies
that id into the character folder as `.install-id` (`STATE-CONTRACT.md`). This
module is the only code either side of the site shares for it.

A *claim* is the sha256 of that id. The browser keeps the digest in its own
cookie; the server keeps nothing. Comparing a folder's id to a held claim
therefore says the browser possesses a dump written by that installation —
possession of a file, not ownership of an account, which is why the page says
"possession" and never "verified owner". A copy of someone else's dump carries
the same claim, and the copy on the page says so.

Two rules fall out of that and are deliberate:

* the id itself never enters a document, a block or a page. Callers pass the
  digest around, and `digest()` is the only function that is handed an id.
* a dump without the key stays first-class. `digest()` of nothing is `""`, no
  cookie is set, and the character reads as a public profile like any other.
"""
from __future__ import annotations

import hashlib
import hmac
import re

# `.install-id` in a character folder, written only by the importer.
INSTALL_FILE = ".install-id"
# Lowercase hex, exactly as the addon writes it. Anything else is not an id and
# is treated as absent rather than repaired or truncated.
INSTALL = re.compile(r"[0-9a-f]{32}")
# A claim is a sha256 digest and nothing else.
CLAIM = re.compile(r"[0-9a-f]{64}")
COOKIE = "notthott_claim"
# One year. The claim is not a session and survives a browser restart on
# purpose: it is the only thing a returning visitor does not have to redo.
MAX_AGE = 31536000


def read_id(value):
    """An install id as the addon writes it, or "" when the value is not one."""
    if not isinstance(value, str):
        return ""
    text = value.strip().lower()
    return text if INSTALL.fullmatch(text) else ""


def digest(install):
    """The claim for an install id; "" in, "" out, so absence stays absent."""
    install = read_id(install)
    if not install:
        return ""
    return hashlib.sha256(install.encode("ascii")).hexdigest()


def read_claim(value):
    """A cookie value as a claim, or "" when it is not shaped like one."""
    if not isinstance(value, str):
        return ""
    text = value.strip().lower()
    return text if CLAIM.fullmatch(text) else ""


def matches(install, held):
    """True when the folder's id answers to the claim the browser holds."""
    expected = digest(install)
    held = read_claim(held)
    return bool(expected) and bool(held) and hmac.compare_digest(expected, held)
